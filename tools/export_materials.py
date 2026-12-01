#!/usr/bin/env python3
"""Regenerate portable exports from the authoritative HTML. Python 3.10+, stdlib.
Use --markdown to additionally regenerate Markdown lessons with Pandoc.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parents[1]
BOOK = ROOT / 'keratoconus_theses.html'


def read_data(source=None):
    source = BOOK.read_text(encoding='utf-8') if source is None else source
    result = {}
    for name in ('LESSONS', 'SOURCE_NOTES', 'ANKI_EXPORTS', 'MODULES'):
        match = re.search(r'\bconst\s+' + name + r'\s*=\s*', source)
        if not match:
            raise ValueError(f'Missing {name}')
        result[name] = json.JSONDecoder().raw_decode(source[match.end():])[0]
    return source, result


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8', newline='\n')


def lesson_texts(lesson):
    return [raw[0] if isinstance(raw, list) else raw
            for _, items in lesson['groups'] for raw in items]


def module_lessons(module, lessons):
    mapping = {lesson['id']: lesson for lesson in lessons}
    return [mapping['lesson-' + entry['number']] for entry in module['lessons']
            if 'lesson-' + entry['number'] in mapping]


def module_anki(module, lessons, exports):
    by_id = {lesson['id']: item for lesson, item in zip(lessons, exports)}
    rows = []
    for lesson in module_lessons(module, lessons):
        lines = by_id[lesson['id']]['text'].lstrip('\ufeff').splitlines()
        deck = next(line[6:] for line in lines if line.startswith('#deck:'))
        for line in lines:
            if not line.strip() or line.startswith('#'):
                continue
            if len(line.split('\t')) != 3:
                raise ValueError(f'Invalid TSV in {lesson["id"]}')
            rows.append(line + '\t' + deck)
    if not rows:
        return None
    return '\n'.join([
        '#separator:Tab', '#html:true', '#tags column:3', '#deck column:4',
        '#columns:Основной текст\tДополнительный текст\tTags\tDeck', *rows
    ]) + '\n'


class LinkCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = set()

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            href = dict(attrs).get('href', '')
            if href.startswith(('http://', 'https://')):
                self.urls.add(href)


def export(markdown=False):
    if markdown and not shutil.which('pandoc'):
        raise SystemExit('Pandoc is required only for --markdown. Existing Markdown files are left untouched.')
    source, data = read_data()
    lessons, exports, modules = (data[key] for key in ('LESSONS', 'ANKI_EXPORTS', 'MODULES'))
    if len(lessons) != len(exports):
        raise ValueError('LESSONS and ANKI_EXPORTS must have the same order and length')
    for key, filename in [('LESSONS', 'lessons.json'), ('SOURCE_NOTES', 'source_notes.json'),
                          ('ANKI_EXPORTS', 'anki_exports.json'), ('MODULES', 'modules.json')]:
        write(ROOT / 'data' / filename, json.dumps(data[key], ensure_ascii=False, indent=2) + '\n')
    all_texts = []
    for lesson, item in zip(lessons, exports):
        number = int(lesson['id'][7:])
        lines = lesson_texts(lesson)
        all_texts.extend(lines)
        write(ROOT / 'anki' / item['filename'], item['text'])
        write(ROOT / 'theses' / f'keratoconus_lesson_{number:02d}_theses.txt', '\n'.join(lines) + '\n')
    for module in modules:
        ready = module_lessons(module, lessons)
        if not ready:
            continue
        text = [line for lesson in ready for line in lesson_texts(lesson)]
        write(ROOT / 'theses' / f'keratoconus_module_{module["number"]:02d}_theses.txt', '\n'.join(text) + '\n')
        write(ROOT / 'anki' / f'keratoconus_module_{module["number"]:02d}_cloze.txt', module_anki(module, lessons, exports))
    write(ROOT / 'theses' / 'keratoconus_all_theses.txt', '\n'.join(all_texts) + '\n')
    # Exact article content is kept; only book-navigation targets and the root hidden attribute change.
    styles = '\n'.join(re.findall(r'<style\b[^>]*>([\s\S]*?)</style>', source, re.I))
    theme_script = re.search(r'<script id="book-theme">[\s\S]*?</script>', source).group()
    for lesson in lessons:
        number = int(lesson['id'][7:])
        article = re.search(r'<article\b(?=[^>]*\bid="read-' + re.escape(lesson['id']) + r'")[\s\S]*?</article>', source).group()
        article = re.sub(r'^(<article\b[^>]*?)\s+hidden(?=[\s>])', r'\1', article, count=1)
        links = LinkCollector()
        links.feed(article)
        def route(match):
            anchor = match.group(1)
            if anchor.startswith('read-' + lesson['id'] + '--'):
                return match.group()
            return 'href="../keratoconus_theses.html#' + anchor + '"'
        article = re.sub(r'href="#([^"]*)"', route, article)
        standalone = ('<!doctype html><html lang="ru"><head><meta charset="utf-8">'
                      '<meta name="viewport" content="width=device-width, initial-scale=1">'
                      '<title>Кератоконус — урок ' + str(number) + '</title><style>' + styles +
                      '</style>' + theme_script + '</head><body><main class="wrap">' + article + '</main></body></html>')
        filename = ROOT / 'lessons' / f'keratoconus_lesson_{number:02d}.html'
        write(filename, standalone)
        if markdown:
            # Include explicit anchors: Markdown previews differ in their generated heading IDs.
            anchor_tokens = {}
            def anchor_marker(match):
                token = f'KERATOCONUSANCHOR{len(anchor_tokens):04d}END'
                anchor_tokens[token] = match[3]
                return '<' + match[1] + match[2] + match[4] + '>' + token
            markdown_article = re.sub(r'<(h[1-6]|li)\b([^>]*?)\s+id="([^"]+)"([^>]*)>', anchor_marker, article)
            converted = subprocess.run(['pandoc', '--from=html', '--to=gfm', '--wrap=none'],
                                       input=markdown_article, text=True, encoding='utf-8', capture_output=True, check=True).stdout
            for token, anchor in anchor_tokens.items():
                converted = converted.replace(token, '<a id="' + anchor + '"></a>')
            note = '> Выгрузка полного текста из актуальной HTML-книги. Главный рабочий файл — `../keratoconus_theses.html`. Содержимое не проходило новой медицинской ревизии при экспорте.\n\n'
            write(filename.with_suffix('.md'), note + converted)
    groups = collections.defaultdict(list)
    for key, item in data['SOURCE_NOTES'].items():
        groups[item['url']].append((key, item))
    registry = ['# Источники в текущей книге', '',
        'Реестр извлечён из HTML. Сохранение ссылки не означает повторную проверку оригинала. '
        'Локально включён предоставленный PDF второго консенсуса: `GomesHafeziAmbrosio2ndglobalconsensus1.pdf` (21 страница). '
        'Также включено русское руководство ScanSys: `ScanSys_manual_ru.pdf` (141 страница). '
        'Остальные публикации доступны по ссылкам; их полные тексты в комплект не включены.', '',
        '| Источник / короткие названия | Тезисы | Ссылка |', '| --- | --- | --- |']
    for url, entries in sorted(groups.items()):
        labels = '; '.join(sorted({x['source'] for _, x in entries})).replace('|', '\\|')
        ids = ', '.join(key for key, _ in entries)
        registry.append(f'| {labels} | {ids} | <{url}> |')
    registry += ['', '## Ссылки из полных текстов уроков', '', 'Полный набор внешних ссылок из текстов; аннотации и ограничения доступа см. в самих уроках.', '']
    for lesson in lessons:
        article = re.search(r'<article\b(?=[^>]*\bid="read-' + re.escape(lesson['id']) + r'")[\s\S]*?</article>', source).group()
        collector = LinkCollector(); collector.feed(article)
        registry += [f'### Урок {lesson["id"][7:]}', ''] + ['- <' + url + '>' for url in sorted(collector.urls)] + ['']
    write(ROOT / 'sources' / 'SOURCE_INDEX.md', '\n'.join(registry))
    print(f'Exported {len(lessons)} lessons, {len(all_texts)} theses/notes, {sum(bool(module_lessons(m, lessons)) for m in modules)} prepared modules.')
    if not markdown:
        print('Markdown lessons were not regenerated; use --markdown when Pandoc is installed.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--markdown', action='store_true')
    export(parser.parse_args().markdown)
