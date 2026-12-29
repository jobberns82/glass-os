"""HTTP-server: routes, sessie, Origin-controle en statische bestanden."""
import hashlib
import json
import mimetypes
import re
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit
from ..core import log, paths
from ..core.errors import Fout
from ..system import auth, terminal

ROUTES = []
COOKIE = "glassos"
MAX_BODY = 5 * 1024 * 1024


def route(method, pattern, public=False, limit=MAX_BODY):
    def register(function):
        ROUTES.append((method, re.compile(pattern + "$"), function, public, limit))
        return function
    return register


class Request:
    def __init__(self, handler, groups, query, body):
        self.handler, self.args, self.query, self.body = handler, groups, query, body
        self.user = auth.user(handler.token())
        self.address = handler.client_address[0]
        self.cookie = None

    def get(self, key, default=None):
        return self.body.get(key, default)

    def text(self, key, default=""):
        return str(self.body.get(key, default) or "")


class Raw:
    """Antwoord dat geen JSON is. keep: het adres verandert mee met de inhoud, dus de browser mag het bewaren."""

    def __init__(self, data, content_type, filename=None, keep=False):
        self.data, self.content_type, self.filename, self.keep = data, content_type, filename, keep


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "glassOS"
    sys_version = ""
    timeout = 120

    def log_message(self, *args):
        pass

    def token(self):
        """Het sessiekoekje. Zelf gezocht: SimpleCookie stopt bij een ongewoon koekje van een andere app op hetzelfde adres."""
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE:
                return value
        return ""

    def same_origin(self):
        origin = urlsplit(self.headers.get("Origin", "")).netloc
        hosts = {self.headers.get("Host"), self.headers.get("X-Forwarded-Host")}
        return bool(origin) and origin in hosts

    def send(self, status, data, content_type="application/json", headers=(), cache="no-store"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if status != 304:  # een 304 heeft geen inhoud en mag dus geen lengte 0 melden
            self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def json(self, status, value, headers=()):
        self.send(status, json.dumps(value).encode(), headers=headers)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/ws/terminal":
            return self.websocket(parse_qs(url.query))
        if url.path.startswith("/api/"):
            return self.api("GET", url, {})
        return self.static(url.path)

    def do_POST(self):
        url = urlsplit(self.path)
        if not self.same_origin():
            self.close_connection = True
            return self.json(403, {"error": "Verzoek van een andere herkomst geweigerd"})
        limit = max((r[4] for r in ROUTES if r[0] == "POST" and r[1].match(url.path)), default=MAX_BODY)
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            self.close_connection = True
            return self.json(400, {"error": "Ongeldig verzoek"})
        if length > limit:
            self.close_connection = True
            return self.json(413, {"error": "Dit bestand is te groot"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return self.json(400, {"error": "Ongeldig verzoek"})
        self.api("POST", url, body)

    def api(self, method, url, body):
        for verb, pattern, function, public, _ in ROUTES:
            match = pattern.match(url.path)
            if verb != method or not match:
                continue
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            request = Request(self, [unquote(g) for g in match.groups()], query, body)
            if not public and not request.user:
                return self.json(401, {"error": "Niet ingelogd"})
            try:
                result = function(request)
            except Fout as error:
                return self.json(error.status, {"error": str(error), **error.data})
            except Exception as error:
                log.error("fout", f"{url.path}: {error!r}")
                return self.json(500, {"error": "Er ging iets mis. Zie het logboek."})
            if isinstance(result, Raw):
                headers = [("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")]
                if result.filename:
                    headers.append(("Content-Disposition", f'attachment; filename="{result.filename}"'))
                return self.send(200, result.data, result.content_type, headers,
                                 "private, max-age=31536000, immutable" if result.keep else "no-store")
            headers = [("Set-Cookie", request.cookie)] if request.cookie else []
            return self.json(200, result if result is not None else {"ok": True}, headers)
        self.json(404, {"error": "Niet gevonden"})

    def static(self, path):
        root = paths.web().resolve()
        target = (root / (unquote(path).lstrip("/") or "index.html")).resolve()
        if root not in target.parents or not target.is_file():
            return self.send(404, b"Niet gevonden", "text/plain")
        kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        kind = {".js": "text/javascript", ".webmanifest": "application/manifest+json"}.get(target.suffix, kind)
        # De browser vraagt elke keer of het bestand nog hetzelfde is; zo ja, dan hoeft het niet opnieuw over de lijn.
        data = target.read_bytes()
        tag = f'"{hashlib.sha256(data).hexdigest()[:20]}"'
        same = self.headers.get("If-None-Match") == tag
        self.send(304 if same else 200, b"" if same else data, kind, [("ETag", tag)], "no-cache")

    def websocket(self, query):
        user = auth.user(self.token())
        key = self.headers.get("Sec-WebSocket-Key")
        if not user or not key or not self.same_origin():
            self.close_connection = True
            return self.json(403, {"error": "Geweigerd"})
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", terminal.accept_key(key))
        self.end_headers()
        self.close_connection = True
        self.connection.settimeout(None)
        try:
            terminal.serve(self, user, query.get("container", [""])[0])
        except (Fout, OSError, ValueError):
            pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        """Een browser die de verbinding verbreekt (pagina dicht, telefoon op slot) is geen fout."""
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


class DualStack(Server):
    address_family = socket.AF_INET6

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


def create(port, host=None):
    from . import routes_apps, routes_disks, routes_system  # noqa: F401  (registreert de routes)
    if host is None:
        try:
            return DualStack(("::", port), Handler)
        except OSError:
            host = "0.0.0.0"
    return Server((host, port), Handler)
