#!/usr/bin/env python3
"""Serve the book locally and reload the open HTML page after each save."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import os
from pathlib import Path
from urllib.parse import urlsplit
import webbrowser


ROOT = Path(__file__).resolve().parents[1]
BOOK = 'keratoconus_theses.html'

RELOAD_SCRIPT = b"""
<script>
(() => {
    const initialVersion = '__VERSION__';
    async function checkVersion() {
        try {
            const response = await fetch(location.href, {method: 'HEAD', cache: 'no-store'});
            if (response.ok && response.headers.get('ETag') !== initialVersion) {
                location.reload();
                return;
            }
        } catch {
            // Resume polling when the development server is available again.
        }
        setTimeout(checkVersion, 1000);
    }
    setTimeout(checkVersion, 1000);
})();
</script>
"""


class BookHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        if urlsplit(self.path).path == '/':
            self.path = '/' + BOOK
        path = Path(self.translate_path(self.path))
        if any(part.startswith('.') for part in path.relative_to(self.directory).parts):
            self.send_error(404)
            return None
        if path.suffix.lower() != '.html':
            return super().send_head()

        try:
            with path.open('rb') as html:
                stat = os.fstat(html.fileno())
                version = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"'
                script = RELOAD_SCRIPT.replace(b'__VERSION__', version.encode('ascii'))
                if self.command == 'GET':
                    contents = html.read()
                    before, closing, after = contents.rpartition(b'</body>')
                    page = before + script + closing + after if closing else contents + script
        except (FileNotFoundError, IsADirectoryError, PermissionError):
            self.send_error(404)
            return None

        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('ETag', version)
        self.send_header('Content-Length', str(stat.st_size + len(script)))
        self.end_headers()
        if self.command == 'GET':
            return BytesIO(page)
        return None

    def log_request(self, code='-', size='-'):
        if self.command != 'HEAD' or code != 200:
            super().log_request(code, size)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    try:
        server = ThreadingHTTPServer(('127.0.0.1', args.port), partial(BookHandler, directory=str(ROOT)))
    except OSError as error:
        raise SystemExit(f'Cannot start local server: {error}')
    url = f'http://127.0.0.1:{server.server_port}/{BOOK}'
    print(url, '\nCtrl+C to stop.', flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
