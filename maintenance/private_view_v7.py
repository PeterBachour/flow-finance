"""Optional single-use loopback display for an existing SSH local forward."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import secrets
from time import monotonic
from urllib.parse import parse_qs

from app.cashflow_v7_sqlite import ReviewRequired


LOGIN = """<!doctype html><html lang="fr"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Flow · Accès local</title>
<style>body{font:17px system-ui;color:#191932;background:#f5f6fb;padding:8vw}
main{max-width:380px;margin:6vh auto}input,button{box-sizing:border-box;width:100%;
font:inherit;padding:15px;margin-top:12px;border:0;border-radius:12px}
button{color:white;background:#5141d9}</style>
<main><h1>Flow · Lecture seule</h1><p>Accès temporaire depuis ton terminal SSH.</p>
<form method="post" action="/" autocomplete="off">
<label>Code à usage unique<input name="code" type="password" inputmode="numeric"
pattern="[0-9]{8}" maxlength="8" required autocomplete="off"></label>
<button>Ouvrir la projection</button></form></main></html>"""


class _View(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def _send(self, status, text):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                         "style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def _valid(self):
        return self.path == "/" and self.headers.get("Host") == self.server.address

    def do_GET(self):
        if self._valid():
            self._send(200, LOGIN)
        else:
            self._send(404, "")

    def do_POST(self):
        if (not self._valid() or self.headers.get("Origin") != "http://" + self.server.address
                or self.headers.get_content_type() != "application/x-www-form-urlencoded"
                or self.headers.get("Transfer-Encoding")):
            return self._send(403, "")
        length = self.headers.get("Content-Length", "")
        if not (length.isascii() and length.isdecimal() and len(length) <= 2 and 0 < int(length) <= 64):
            return self._send(400, "")
        form = parse_qs(self.rfile.read(int(length)).decode("ascii", "replace"))
        self.server.attempts -= 1
        if (self.server.used or monotonic() >= self.server.deadline
                or self.server.attempts < 0 or len(form.get("code", [])) != 1
                or not secrets.compare_digest(form["code"][0].encode(), self.server.code.encode())):
            return self._send(403, "Accès refusé.")
        self.server.used = True
        self._send(200, self.server.page)


class _LocalServer(HTTPServer):
    def __init__(self, page, port=8012):
        super().__init__(("127.0.0.1", port), _View)
        self.address = f"127.0.0.1:{self.server_port}"
        self.code = f"{secrets.randbelow(100_000_000):08d}"
        self.page = page
        self.deadline = monotonic() + 120
        self.timeout = 1
        self.attempts = 5
        self.used = False

    def handle_error(self, request, client_address):
        self.attempts = 0


def serve_once(page, say):
    with _LocalServer(page) as server:
        say(f"Tunnel SSH local requis. Safari http://{server.address}/")
        say(f"Code privé valable deux minutes  {server.code}")
        while not server.used and server.attempts > 0 and monotonic() < server.deadline:
            server.handle_request()
        if not server.used:
            raise ReviewRequired("private_view_expired")
