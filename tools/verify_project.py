#!/usr/bin/env python3
"""Check the current HTML and its exports. Add --manifest for the original package hashes."""
import argparse
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from export_materials import ROOT, BOOK, read_data, lesson_texts, module_lessons, module_anki


def check(condition, message):
    if not condition:
        raise ValueError(message)


class Structure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.anchors, self.assets = [], [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if tag == 'a' and attrs.get('href', '').startswith('#'):
            self.anchors.append(attrs['href'][1:])
        if tag in ('script', 'img') and attrs.get('src'):
            self.assets.append(attrs['src'])
        if tag == 'link' and attrs.get('rel') == 'stylesheet' and attrs.get('href'):
            self.assets.append(attrs['href'])


def verify(manifest=False):
    source, data = read_data()
    lessons, exports, modules = (data[key] for key in ('LESSONS', 'ANKI_EXPORTS', 'MODULES'))
    check(len(lessons) == len(exports), 'LESSONS/ANKI_EXPORTS length mismatch')
    check(len({x['id'] for x in lessons}) == len(lessons), 'Duplicate lesson ID')
    numbers = [item['number'] for module in modules for item in module['lessons']]
    check(numbers == [str(n) for n in range(1, 52)], 'Expected the 51 numbered curriculum lessons in order')
    check(len(modules) == 8, 'Expected 8 modules')
    for key, filename in [('LESSONS', 'lessons.json'), ('SOURCE_NOTES', 'source_notes.json'),
                          ('ANKI_EXPORTS', 'anki_exports.json'), ('MODULES', 'modules.json')]:
        check(json.loads((ROOT / 'data' / filename).read_text(encoding='utf-8')) == data[key], f'Stale {filename}')
    count = 0
    valid_keys = set()
    for lesson, item in zip(lessons, exports):
        number = int(lesson['id'][7:])
        texts = lesson_texts(lesson)
        check(item['filename'] == f'keratoconus_lesson_{number:02d}_cloze.txt', 'Anki lesson order mismatch')
        check((ROOT / 'anki' / item['filename']).read_bytes() == item['text'].encode('utf-8'), f'Stale {item["filename"]}')
        lines = item['text'].splitlines()
        check('#separator:Tab' in lines and '#html:true' in lines and '#tags column:3' in lines, 'Missing import headers')
        check('#columns:Основной текст\tДополнительный текст\tTags' in lines, 'Wrong lesson field names')
        rows = [line for line in lines if line.strip() and not line.startswith('#')]
        check(len(rows) == item['count'] == len(texts), f'Count mismatch in {lesson["id"]}')
        for row in rows:
            fields = row.split('\t')
            check(len(fields) == 3, f'Wrong number of fields in {lesson["id"]}')
            check(set(fields[2].split()) == {'keratoconus', f'lesson{number:02d}'}, f'Wrong tags in {lesson["id"]}')
            check(bool(re.search(r'\{\{c[1-9]\d*::.+?\}\}', fields[0])), f'No Cloze deletion in {lesson["id"]}')
        expected = '\n'.join(texts) + '\n'
        check((ROOT / 'theses' / f'keratoconus_lesson_{number:02d}_theses.txt').read_text(encoding='utf-8') == expected, 'Stale lesson theses')
        for ext in ('html', 'md'):
            check((ROOT / 'lessons' / f'keratoconus_lesson_{number:02d}.{ext}').is_file(), 'Missing full lesson export')
        article = (ROOT / 'lessons' / f'keratoconus_lesson_{number:02d}.html').read_text(encoding='utf-8')
        check(bool(re.search(r'<article\b(?=[^>]*\bid="read-' + lesson['id'] + r'")', article)), 'Wrong standalone lesson ID')
        check(not re.search(r'<article\b[^>]*\shidden(?:\s|>)', article), 'Standalone lesson is hidden')
        md = (ROOT / 'lessons' / f'keratoconus_lesson_{number:02d}.md').read_text(encoding='utf-8')
        md_ids = set(re.findall(r'\bid="([^"]+)"', md))
        md_targets = set(re.findall(r'\]\(#([^)]*)\)', md))
        check(md_targets.issubset(md_ids), f'Broken Markdown anchor in lesson {number}')
        check('KERATOCONUSANCHOR' not in md, 'Unconverted Markdown anchor marker')
        valid_keys.update(f'{number}.{n:02d}' for n in range(1, len(texts) + 1))
        count += len(texts)
    check(set(data['SOURCE_NOTES']).issubset(valid_keys), 'Source key points to a nonexistent thesis')
    ready_modules = 0
    for module in modules:
        prepared = module_lessons(module, lessons)
        if not prepared:
            continue
        ready_modules += 1
        expected = module_anki(module, lessons, exports)
        file = ROOT / 'anki' / f'keratoconus_module_{module["number"]:02d}_cloze.txt'
        check(file.read_text(encoding='utf-8') == expected, f'Stale module Anki export {module["number"]}')
        texts = [text for lesson in prepared for text in lesson_texts(lesson)]
        file = ROOT / 'theses' / f'keratoconus_module_{module["number"]:02d}_theses.txt'
        check(file.read_text(encoding='utf-8') == '\n'.join(texts) + '\n', 'Stale module theses')
    all_texts = [text for lesson in lessons for text in lesson_texts(lesson)]
    check((ROOT / 'theses' / 'keratoconus_all_theses.txt').read_text(encoding='utf-8') == '\n'.join(all_texts) + '\n', 'Stale all-theses export')
    structure = Structure(); structure.feed(source)
    check(len(structure.ids) == len(set(structure.ids)), 'Duplicate static HTML ID')
    known = set(structure.ids) | {m['id'] for m in modules} | {x['id'] for x in lessons}
    check(all(anchor in known for anchor in structure.anchors if anchor), 'Broken internal HTML link')
    check(not structure.assets, 'Unexpected external/linked script, stylesheet or image: ' + str(structure.assets))
    check('detail.append(summary, createModuleExports(module), list)' in source, 'Check module export panel placement')
    check('const detail = document.createElement("section")' in source, 'Module export panel must not be inside closed details')
    check('view.list.hidden = !open' in source, 'Check module collapse behaviour')
    check('только новые' not in source.lower(), 'Unwanted additions button/text')
    check('monkeytype' not in source.lower(), 'Unwanted Monkeytype function')
    pdf = ROOT / 'sources' / 'GomesHafeziAmbrosio2ndglobalconsensus1.pdf'
    check(pdf.read_bytes().startswith(b'%PDF-'), 'Missing or invalid consensus PDF')
    check((ROOT / 'sources' / 'ScanSys_manual_ru.pdf').read_bytes().startswith(b'%PDF-'), 'Missing or invalid ScanSys manual')
    for name in ('README.md', 'HANDOFF.md', 'AGENTS.md', 'keratoconus_curriculum.md'):
        check((ROOT / name).is_file(), 'Missing ' + name)
    if manifest:
        package = json.loads((ROOT / 'PROJECT_MANIFEST.json').read_text(encoding='utf-8'))
        for item in package['files']:
            path = ROOT / item['path']
            check(path.is_file(), 'Missing manifest file: ' + item['path'])
            check(hashlib.sha256(path.read_bytes()).hexdigest() == item['sha256'], 'Hash mismatch: ' + item['path'])
    return {'lessons': len(lessons), 'theses_and_notes': count, 'ready_modules': ready_modules,
            'planned_lessons': len(numbers), 'source_notes': len(data['SOURCE_NOTES']),
            'module_notes': {str(m['number']): sum(len(lesson_texts(x)) for x in module_lessons(m, lessons)) for m in modules},
            'manifest_checked': manifest}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', action='store_true')
    try:
        result = verify(parser.parse_args().manifest)
    except (ValueError, OSError, KeyError, StopIteration) as error:
        print('VERIFY FAILED:', error, file=sys.stderr)
        raise SystemExit(1)
    print('VERIFY OK')
    print(json.dumps(result, ensure_ascii=False, indent=2))
