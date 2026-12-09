"""Serve ONLY docintel.html on http://127.0.0.1:<port> (default 8765).

The project folder also holds .env files with secrets, so it must never be served as a whole (python -m http.server
would list and serve them). This server answers /docintel.html (and redirects / to it) and returns 404 for anything
else. The page is read from disk on every request, so edits show up on reload.

Usage:  python serve-docintel.py [port]
        DOCINTEL_HOST=0.0.0.0 python serve-docintel.py 8765   (inside the "page" container of docker-compose.yml)
"""

import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = Path(__file__).resolve().parent / "docintel.html"


class Handler(BaseHTTPRequestHandler):
    server_version = "DocIntel"
    sys_version = ""

    def _send(self, code: int, body: bytes, ctype: str = "text/plain; charset=utf-8", extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        if path in ("/", "/index.html"):
            return self._send(302, b"", extra={"Location": "/docintel.html"})
        if path == "/docintel.html":
            try:
                return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            except OSError:
                return self._send(500, b"docintel.html could not be read")
        if path == "/favicon.ico":
            return self._send(204, b"")
        return self._send(404, b"Not found")

    do_HEAD = do_GET

    def log_message(self, fmt: str, *args) -> None:  # quiet console; errors still go to stderr
        if args and str(args[1] if len(args) > 1 else "").startswith(("4", "5")):
            super().log_message(fmt, *args)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    host = os.environ.get("DOCINTEL_HOST", "127.0.0.1")  # loopback only unless a container publishes it
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"Serving {PAGE.name} on http://localhost:{port}/docintel.html (only this file)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
