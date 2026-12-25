# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The station front's local zone (spec C, C4-07 acceptance 2, 3, 4, 9, 11; Appendix 4 B2, B3).

A real ``Front`` on a real exclusive socket (``RunningFront``, also the harness of the other front tests), asked with
raw bytes, so nothing between the test and the server adds, joins or drops a header. The header and cache rules are
read from the Windows product's ``nginx.conf``, the reference, never typed twice.
``test_each_rule_alone_stops_an_attack`` takes ONE rule at a time out of the real code and shows that the attack it
stops then succeeds while every other rule still stands.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import types

import pytest

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "native" / "engine"
MANAGER = REPO / "physical_ai_tools" / "physical_ai_manager"
sys.path[:0] = [str(ENGINE), str(Path(__file__).resolve().parent / "tools")]
from edubotics_proc import listening_loop, net  # noqa: E402
import product_path  # noqa: E402

pytestmark = pytest.mark.stack

ANSWER_S = 10.0          # an answer on loopback came within 5 ms on a workstation
EXCHANGE_S = 120.0       # a whole answer, however large
CHILD_TIMEOUT_S = 120    # a child that imports aiohttp ended within 1 s on a workstation
INDEX = b"<!doctype html><title>the app</title>"
OUTSIDE = b"OUTSIDE-THE-MANIFEST"
WEB_FILES = {"index.html": INDEX, "version.json": b'{"buildId":"b1"}', "static/js/app-1a2b.js": b"export {};",
             "static/css/app-1a2b.css": b"body{}", "fonts/a.woff2": b"wOF2", "robots/v1.webp": b"RIFF",
             "omx-urdf/base.STL": b"solid", "third-party-licenses.txt": "Größe".encode("utf-8")}


def write_web(root: Path, files=None, listed=None) -> Path:
    """A student build under ``root``: ``files``, a file its manifest does not list, one beside the build, and
    ``web-manifest.json`` naming ``listed`` (every file of ``files``)."""
    files = WEB_FILES if files is None else files
    web = root / "web"
    for name, data in {**files, "static/secret": OUTSIDE}.items():
        path = web / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (root / "secret").write_bytes(OUTSIDE)
    (web / "web-manifest.json").write_text(json.dumps(
        {"files": sorted(files) if listed is None else listed}), encoding="utf-8")
    return web


class Answer:
    """One raw HTTP answer: ``status`` ``None`` when the connection was closed without a byte."""

    def __init__(self, raw: bytes) -> None:
        self.raw = raw
        head, _, self.body = raw.partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        self.status = int(lines[0].split()[1]) if raw else None
        self.headers = [tuple(part.strip() for part in line.split(":", 1)) for line in lines[1:]]

    def all(self, name: str) -> list[str]:
        return [value for key, value in self.headers if key.lower() == name.lower()]

    def one(self, name: str):
        (value,) = self.all(name) or [None]
        return value


class RunningFront:
    """A ``Front`` as the station runs it, on an event loop of its own thread, with a fresh one-time key and, unless
    ``session`` is false, the window's cookie already exchanged for it."""

    def __init__(self, root: Path, session: bool = True, files=None) -> None:
        self.web = write_web(root, files)
        self.key = secrets.token_urlsafe(32)
        self.cookie = None
        self._session = session
        self.loop = listening_loop.new_event_loop()
        self._thread = threading.Thread(target=self.loop.run_forever, daemon=True, name="test-front")

    def run(self, coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(ANSWER_S)

    def __enter__(self) -> "RunningFront":
        from edubotics_station.front import Front

        self._thread.start()
        listener = net.listen_exclusive()
        self.port = listener.getsockname()[1]
        self.host = f"127.0.0.1:{self.port}"
        self.origin = f"http://{self.host}"

        async def start():
            self.front = Front(self.web, self.key)
            await self.front.serve(listener)
        self.run(start())
        self.hops = self.front.hops
        if self._session:
            answer = self.ask(f"/__session?k={self.key}&next=%2F", cookie=None)
            self.cookie = (answer.one("Set-Cookie") or "none=").split(";")[0]
        return self

    def __exit__(self, *exc) -> None:
        with contextlib.suppress(Exception):
            self.run(self.front.stop())
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(ANSWER_S)
        self.loop.close()

    def head(self, path: str, method: str = "GET", host="ours", cookie="ours", origin=None, headers=()) -> bytes:
        """The bytes of one request; ``None`` leaves a header out, a list sends it more than once."""
        lines = [f"{method} {path} HTTP/1.1"]
        for name, value, ours in (("Host", host, self.host), ("Cookie", cookie, self.cookie),
                                  ("Origin", origin, self.origin)):
            for one in value if isinstance(value, list) else [value]:
                if one is not None:
                    lines.append(f"{name}: {ours if one == 'ours' else one}")
        return "\r\n".join([*lines, *headers, "", ""]).encode("latin-1")

    def ask(self, path: str, **request) -> Answer:
        headers = ["Connection: close", *request.pop("headers", ())]
        return Answer(exchange(self.port, self.head(path, headers=headers, **request)))


def exchange(port: int, data: bytes, quiet_s=None) -> bytes:
    """Every byte the server answers to ``data`` until it closes the connection; with ``quiet_s`` also until nothing
    came for so long, else a connection it leaves open fails (``TimeoutError``)."""
    got, end = bytearray(), time.monotonic() + EXCHANGE_S
    ended = (ConnectionError,) if quiet_s is None else (ConnectionError, TimeoutError)
    with socket.create_connection(("127.0.0.1", port), timeout=ANSWER_S if quiet_s is None else quiet_s) as client:
        client.sendall(data)
        with contextlib.suppress(*ended):
            while chunk := client.recv(65536):
                got += chunk
                assert time.monotonic() < end, f"{len(got)} bytes, and it does not end"
    return bytes(got)


UPGRADE = ("Connection: Upgrade", "Upgrade: websocket", "Sec-WebSocket-Version: 13",
           "Sec-WebSocket-Key: " + base64.b64encode(b"k" * 16).decode())


def upgrade(front: RunningFront, path: str = "/rosbridge", **request) -> Answer:
    """The head a WebSocket handshake is answered with (the connection is closed once it came)."""
    with socket.create_connection(("127.0.0.1", front.port), timeout=ANSWER_S) as client:
        client.sendall(front.head(path, headers=UPGRADE, **request))
        got = b""
        with contextlib.suppress(ConnectionError):
            while b"\r\n\r\n" not in got and (chunk := client.recv(65536)):
                got += chunk
    return Answer(got)


class StandInHop:
    """A robot tier's internal port on real sockets: ``serve(reader, writer, head)`` answers each connection, and
    every head it read is in ``heads``."""

    def __init__(self, serve) -> None:
        self._serve = serve
        self.heads: list[str] = []

    async def _connection(self, reader, writer) -> None:
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
            self.heads.append(head)
            await self._serve(reader, writer, head)
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()

    async def start(self) -> int:
        self._server = await asyncio.start_server(self._connection, "127.0.0.1", 0)
        return self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        self._server.close()


def answer_handshake(writer, head: str) -> None:
    """A hop's 101 to any handshake."""
    from aiohttp.http import WS_KEY

    key = re.search(r"(?im)^sec-websocket-key: *(\S+)", head).group(1)
    accept = base64.b64encode(hashlib.sha1(key.encode() + WS_KEY).digest()).decode()
    writer.write((f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())


async def accept_websocket(reader, writer, head: str) -> None:
    """A hop that accepts any handshake and then only waits for the end."""
    answer_handshake(writer, head)
    await reader.read()


@pytest.fixture(scope="module")
def front(tmp_path_factory):
    with RunningFront(tmp_path_factory.mktemp("front")) as running:
        yield running


# ── the reference: the Windows product's nginx.conf ──────────────────────────────────────────────────────────

def nginx_headers(location=None) -> dict:
    """The ``add_header`` lines of the student server, or of one of its locations, as ``{name: [values]}``; an
    ``expires 1y`` is its ``max-age``."""
    text = (MANAGER / "nginx.conf").read_text(encoding="utf-8")
    server = text[text.rindex("\nserver {"):]
    if location is None:
        lines = [line for line in server.splitlines() if re.match(r" {4}\S", line)]
    else:
        block = server[server.index(f"\n    location {location} {{"):]
        lines = block[:block.index("\n    }")].splitlines()
    found: dict = {}
    for line in lines:
        line = line.strip()
        if match := re.fullmatch(r'add_header (\S+) "([^"]*)" always;', line):
            found.setdefault(match[1], []).append(match[2])
        elif line == "expires 1y;":
            found.setdefault("Cache-Control", []).append("max-age=31536000")
    return found


SECURITY = {name: values[0] for name, values in nginx_headers().items()}


def directives(values) -> set[str]:
    return {part.strip() for value in values for part in value.split(",")}


def test_the_reference_is_read():
    assert SECURITY == {"X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
                        "Referrer-Policy": "strict-origin-when-cross-origin",
                        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()"}
    assert directives(nginx_headers("/static/")["Cache-Control"]) == {"public", "immutable", "max-age=31536000"}
    assert "no-store" in directives(nginx_headers("= /index.html")["Cache-Control"])


# ── acceptance 2: the cookie ─────────────────────────────────────────────────────────────────────────────────

EVERY_PATH = ("/", "/index.html", "/static/js/app-1a2b.js", "/version.json", "/pi-mode.json", "/rosbridge",
              "/video/stream?type=ros_compressed&topic=/scene/image_raw", "/daten-api/x", "/api/system/status",
              "/pair/abc", "/nowhere", "/__session/", "/__sessionx?k=1", "//__session")


@pytest.mark.parametrize("cookie", [None, "", "edubotics_host_session=", "edubotics_host_session=" + "x" * 43,
                                    "other=1", "wrong name", "Ä=ö"])
def test_every_path_needs_the_host_cookie(front, cookie):
    """Acceptance 2: 401 with no body, so nothing names a route, on every path and method; the window's own cookie
    is let through on each of them."""
    named = f"wrong_{front.cookie}" if cookie == "wrong name" else cookie
    for path in EVERY_PATH:
        for method in ("GET", "HEAD", "POST", "DELETE", "OPTIONS"):
            answer = front.ask(path, method=method, cookie=named, origin="ours")
            assert (answer.status, answer.body) == (401, b""), (path, method)
        assert upgrade(front, path, cookie=named, origin="ours").status == 401, path
        assert front.ask(path, method="POST", cookie=named, origin="http://evil.example").status == 401, path
        assert front.ask(path).status != 401, path


def test_the_cookie_is_found_among_others(front):
    for sent in (f"a=1; {front.cookie}; b=2", f"edubotics_host_session=stale; {front.cookie}", ["a=1", front.cookie],
                 f"broken;;{front.cookie}"):
        assert front.ask("/", cookie=sent).status == 200, sent


# ── acceptance 9: the one-time key ───────────────────────────────────────────────────────────────────────────

NEXT = "%2F%3F_v%3D3.1.0%26fresh%3Dn0nce"


def test_the_one_time_key_opens_one_session(tmp_path):
    """The key the host handed the station is exchanged once for the cookie: 303 to ``next``, ``no-referrer``,
    ``no-store``; a wrong key is 403 and spends nothing, a used one is 403."""
    with RunningFront(tmp_path, session=False) as front:
        for wrong in ("k=" + "x" * 43, "k=", "", f"K={front.key}", f"k={front.key[:-1]}", f"k={front.key}x",
                      f"k={front.key}&k={front.key}", "k=%C3%A4"):
            refused = front.ask(f"/__session?{wrong}&next={NEXT}", cookie=None)
            assert (refused.status, refused.body, refused.all("Set-Cookie")) == (403, b"", []), wrong
        for method in ("POST", "HEAD"):
            assert front.ask(f"/__session?k={front.key}&next={NEXT}", method=method, origin="ours").status == 405
        opened = front.ask(f"/__session?k={front.key}&next={NEXT}", cookie=None)
        assert opened.status == 303 and opened.body == b""
        assert opened.one("Location") == f"{front.origin}/?_v=3.1.0&fresh=n0nce"
        assert (opened.one("Referrer-Policy"), opened.one("Cache-Control")) == ("no-referrer", "no-store")
        value, *attributes = opened.one("Set-Cookie").split("; ")
        assert sorted(attributes) == ["HttpOnly", "Path=/", "SameSite=Strict"]
        assert re.fullmatch(r"edubotics_host_session=[A-Za-z0-9_-]{43}", value) and front.key not in value
        assert front.ask("/", cookie=value).body == INDEX
        again = front.ask(f"/__session?k={front.key}&next={NEXT}", cookie=None)
        assert (again.status, again.all("Set-Cookie")) == (403, [])
        assert front.ask("/", cookie=value).status == 200


@pytest.mark.parametrize("query", [
    "", "next=", "next=index.html", "next=%2F%2Fevil.example", "next=//evil.example", "next=http://evil.example/",
    "next=http%3A%2F%2Fevil.example%2F", "next=%2F%5Cevil.example", "next=/\\evil.example", "next=%5C%5Cevil.example",
    "next=%2F%09%2Fevil.example", "next=%2F%0A%2Fevil.example", "next=%2F%0D%0ASet-Cookie:%20a=1", "next=%2F%00",
    "next=%2F%20", "next=%2F%C3%A4", "next=%2F&next=%2F", "next=@evil.example"])
def test_next_is_a_path_of_this_origin(tmp_path, query):
    """Decoded once and a path of this origin, else 400 - which spends no key."""
    with RunningFront(tmp_path, session=False) as front:
        refused = front.ask(f"/__session?k={front.key}&{query}", cookie=None)
        assert (refused.status, refused.body, refused.all("Location")) == (400, b"", [])
        assert front.ask(f"/__session?k={front.key}&next=%2F%252F%252Fx", cookie=None).one("Location") \
            == f"{front.origin}/%2F%2Fx"


# ── acceptance 3: the Origin ─────────────────────────────────────────────────────────────────────────────────

FOREIGN_ORIGINS = (None, "", "null", "http://evil.example", "http://127.0.0.1:8888", "http://127.0.0.1",
                   "https://127.0.0.1:{port}", "http://localhost:{port}", "http://127.0.0.1:{port}/",
                   "http://127.0.0.1:{port}.evil.example", "HTTP://127.0.0.1:{port}")


def test_a_websocket_needs_our_own_origin_before_the_relay_opens(tmp_path):
    """Acceptance 3: with the window's cookie, an absent or foreign ``Origin`` is 403 and the hop hears nothing; our
    own opens the relay."""
    async def scenario(front):
        hop = StandInHop(accept_websocket)
        front.hops.open("s" * 43)
        front.hops.tier_event({"event": "ready", "internal_port": await hop.start(), "ingest_port": None})
        return hop
    with RunningFront(tmp_path) as front:
        hop = front.run(scenario(front))
        origins = [o if o is None else o.format(port=front.port) for o in FOREIGN_ORIGINS]
        for origin in [*origins, [front.origin, "http://evil.example"], ["http://evil.example", front.origin]]:
            answer = upgrade(front, origin=origin)
            assert (answer.status, answer.body) == (403, b""), origin
            assert front.ask("/rosbridge", origin=origin).status == 403, origin       # the path is the control plane
            for path in ("/", "/daten-api/x", "/api/system/x"):                       # and a handshake anywhere is one
                assert upgrade(front, path, origin=origin).status == 403, (path, origin)
                other = front.ask(path, headers=("Upgrade: h2c",), origin=origin)         # and any other upgrade
                assert other.status == 403, (path, origin)
        assert hop.heads == []
        assert upgrade(front, origin="ours").status == 101
        assert len(hop.heads) == 1
        front.run(hop.stop())


def test_a_state_changing_request_of_a_foreign_page_is_refused(front):
    """B2's defence in depth: any method but GET and HEAD whose ``Origin`` is present and not ours is 403; an absent
    one (no browser: every browser sends it) and our own pass."""
    for method in ("POST", "PUT", "DELETE", "PATCH"):
        for origin in ("http://evil.example", "http://127.0.0.1:8888", "null", ""):
            answer = front.ask("/api/system/status", method=method, origin=origin)
            assert (answer.status, answer.body) == (403, b""), (method, origin)
        for origin in (None, "ours"):
            assert front.ask("/api/system/status", method=method, origin=origin).status == 404, (method, origin)


# ── acceptance 4: the headers of every answer ────────────────────────────────────────────────────────────────

def test_the_page_may_speak_to_the_station_and_the_cloud_and_to_nobody_else_on_this_pc(front):
    """C4-12's checker, F5: a cookie knows no port, so what the page loads from another one of 127.0.0.1 brings the window's session along.
    What a real browser makes of it: ``test_host_on_windows.py``."""
    policy = front.ask("/").one("Content-Security-Policy")
    says = {name: set(sources) for name, *sources in (part.split() for part in policy.split(";"))}
    assert says["default-src"] == {"'self'"} and says["connect-src"] == {"'self'", "https:", "wss:"}
    assert says["img-src"] == {"'self'", "data:", "blob:"} and says["style-src"] == {"'self'", "'unsafe-inline'"}
    assert all(says[name] == {"'none'"} for name in ("frame-src", "object-src", "base-uri", "form-action", "frame-ancestors")) and len(says) == 9
    assert front.ask("/nowhere").one("Content-Security-Policy") == policy, "the page under any other path"
    for path in ("/static/js/app-1a2b.js", "/version.json", "/pi-mode.json"):
        assert front.ask(path).one("Content-Security-Policy") is None, "it is the page's"


def test_the_four_security_headers_on_every_response(tmp_path):
    """Every status the front answers, the HTTP parser's own 400, the 101 and the relayed answers included; the Daten
    paths and the one-time key's answer say ``no-referrer``."""
    async def scenario(front):
        async def answer(reader, writer, head):
            if "Upgrade" in head:
                await accept_websocket(reader, writer, head)
                return
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nX-Frame-Options: ALLOWALL\r\n"
                         b"Access-Control-Allow-Origin: *\r\nSet-Cookie: a=1\r\n\r\nok")
        hop = StandInHop(answer)
        port = await hop.start()
        front.hops.open("s" * 43)
        front.hops.tier_event({"event": "ready", "internal_port": port, "ingest_port": None})
        front.hops.tier_event({"event": "port", "name": "daten", "port": port, "code": None})
        return hop
    with RunningFront(tmp_path) as front:
        etag = front.ask("/robots/v1.webp").one("ETag")
        down = front.ask("/daten-api/v1/health")
        hop = front.run(scenario(front))
        answers = {
            "a file": (200, front.ask("/robots/v1.webp")),
            "not modified": (304, front.ask("/robots/v1.webp", headers=[f"If-None-Match: {etag}"])),
            "the fallback": (200, front.ask("/nowhere")),
            "the marker": (200, front.ask("/pi-mode.json")),
            "no cookie": (401, front.ask("/", cookie=None)),
            "a foreign origin": (403, upgrade(front, origin="http://evil.example")),
            "no such route": (404, front.ask("/api/system/status")),
            "a method no file has": (405, front.ask("/", method="POST", origin="ours")),
            "the parser's refusal": (400, Answer(exchange(front.port, b"GET / HTTP/1.1\r\nbroken\r\n\r\n"))),
            "a relayed stream": (200, front.ask("/video/stream?type=ros_compressed&topic=/x")),
            "the relayed socket": (101, upgrade(front, origin="ours")),
            "a used key": (403, front.ask(f"/__session?k={front.key}&next=%2F")),
            "relayed Daten": (200, front.ask("/daten-api/v1/health")),
            "Daten down": (502, down),
            "Daten without a cookie": (401, front.ask("/daten-api/v1/health", cookie=None)),
        }
        front.run(hop.stop())
    for what, (status, answer) in answers.items():
        assert answer.status == status, what
        for name, value in SECURITY.items():
            if name == "Referrer-Policy" and ("Daten" in what or "key" in what):
                value = "no-referrer"
            assert answer.all(name) == [value], (what, name)
        assert not answer.all("Access-Control-Allow-Origin") and not answer.all("Set-Cookie"), what


def test_the_cache_rules_follow_the_file_that_is_served(front):
    """nginx's rules by the FILE: ``no-store`` for the page and the build id, a year for the hashed bundles, and
    revalidation for the rest. A hashed name that is gone gets the page, so it gets the page's rule: kept for a year
    it would stay broken."""
    page = directives(nginx_headers("= /index.html")["Cache-Control"])
    assert page == directives(nginx_headers("= /version.json")["Cache-Control"])
    for path in ("/", "/index.html", "/version.json", "/nowhere", "/static/js/app-gone.js", "/static/"):
        assert directives(front.ask(path).all("Cache-Control")) == page, path
    for path in ("/static/js/app-1a2b.js", "/static/css/app-1a2b.css"):
        assert directives(front.ask(path).all("Cache-Control")) \
            == directives(nginx_headers("/static/")["Cache-Control"]), path
    for path in ("/fonts/a.woff2", "/robots/v1.webp", "/third-party-licenses.txt"):
        assert front.ask(path).all("Cache-Control") == ["no-cache"], path
        assert front.ask(path, headers=[f"If-None-Match: {front.ask(path).one('ETag')}"]).status == 304
    for path in ("/pi-mode.json", "/api/system/status", "/daten-api/x"):
        assert front.ask(path).all("Cache-Control") == ["no-store"], path


# ── acceptance 11: only what the manifest names ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("path", [
    "/../secret", "/static/..%2f..%2fsecret", "/static/%2e%2e/%2e%2e/secret", "/static/secret", "/%2e%2e%2fsecret",
    "/web-manifest.json", "/static", "/static/js", "/..\\secret", "/%5c..%5csecret", "//secret", "/index.html/",
    "/INDEX.HTML", "/static/js/app-1a2b.js%00", "/con", "/nul", "/C:/Windows/win.ini", "/index.html::$DATA",
    "/index.html.", "/daten-api", "/__session/", "/rosbridge/", "/video/stream/", "/video/stream_viewer?topic=/x",
    "/DATEN-API/v1/health"])
def test_a_path_the_manifest_does_not_name_is_the_page_and_never_read(front, path, monkeypatch):
    """B3: the fallback ``index.html``, and no other file is opened for it."""
    from edubotics_station import static

    opened = []
    real = static._ListedFile
    monkeypatch.setattr(static, "_ListedFile", lambda path, **kw: opened.append(Path(path)) or real(path, **kw))
    answer = front.ask(path)
    assert (answer.status, answer.body) == (200, INDEX)
    assert opened == [], "the page was read at the start, with who serves it written into it"


def test_a_compressed_copy_nobody_listed_is_never_served(tmp_path):
    """aiohttp serves ``index.html.gz`` for ``index.html`` to a browser that takes gzip. The manifest names every file
    of the build, so such a copy is a leftover of another one."""
    with RunningFront(tmp_path) as front:
        for suffix in (".gz", ".br"):
            for name in ("index.html", "static/js/app-1a2b.js"):
                (front.web / (name + suffix)).write_bytes(b"another build")
        for path in ("/", "/static/js/app-1a2b.js", "/nowhere"):
            answer = front.ask(path, headers=["Accept-Encoding: gzip, deflate, br"])
            assert answer.status == 200 and answer.body == WEB_FILES.get(path[1:], INDEX), path
            assert answer.one("Content-Encoding") is None and answer.one("Vary") is None


def test_each_listed_file_with_its_own_type(front):
    """Types from the front's own table: Python's ``mimetypes`` reads the Windows registry, where a school PC may say
    ``.js`` is ``text/plain`` - with ``nosniff`` no script of the app would then run."""
    wanted = {"index.html": "text/html; charset=utf-8", "version.json": "application/json",
              "static/js/app-1a2b.js": "text/javascript; charset=utf-8",
              "static/css/app-1a2b.css": "text/css; charset=utf-8", "fonts/a.woff2": "font/woff2",
              "robots/v1.webp": "image/webp", "omx-urdf/base.STL": "model/stl",
              "third-party-licenses.txt": "text/plain; charset=utf-8"}
    assert set(wanted) == set(WEB_FILES)
    for name, kind in wanted.items():
        for path in (f"/{name}", f"/{name}?v=1", "/" + name.replace(".", "%2E")):
            answer = front.ask(path)
            assert (answer.status, answer.body, answer.one("Content-Type")) == (200, WEB_FILES[name], kind), path
        answer = front.ask(f"/{name}", method="HEAD")
        assert (answer.status, answer.body, answer.one("Content-Length")) == (200, b"", str(len(WEB_FILES[name])))
        part = front.ask(f"/{name}", headers=["Range: bytes=1-2"]).body            # the page is made on its way out: whole
        assert part == (WEB_FILES[name] if name == "index.html" else WEB_FILES[name][1:3])
        assert front.ask(f"/{name}", method="POST").status == 405


def test_every_kind_of_file_of_the_student_build_has_a_type():
    """``public/`` is copied into the build as it is, and vite adds ``index.html``, ``.js`` and ``.css``."""
    from edubotics_station import static

    kinds = {path.suffix.lower() for path in (MANAGER / "public").rglob("*") if path.is_file()}
    assert kinds | {".html", ".js", ".css"} <= set(static.CONTENT_TYPES)


@pytest.mark.parametrize("listed", [
    None, [], ["version.json"], ["index.html", "../secret"], ["index.html", "/etc/passwd"], ["index.html", "a//b"],
    ["index.html", "a\\b"], ["index.html", "C:x"], ["index.html", "./x"], ["index.html", ""], ["index.html", 1],
    "index.html", {"index.html": 1}])
def test_a_manifest_that_is_none_refuses_the_start(tmp_path, listed):
    """No manifest, one without the page, or one naming anything but files of the build: the station never serves."""
    from edubotics_station import static

    web = write_web(tmp_path, listed=["x"] if listed is None else listed)
    if listed is None:
        (web / "web-manifest.json").unlink()
    with pytest.raises(static.BadManifest):
        static.StaticFiles(web)


def test_a_listed_file_that_is_missing_is_the_page_and_the_rest_is_served(tmp_path, monkeypatch):
    """One lost picture never stops the app, and the log names it; the lost page itself does."""
    from edubotics_runtime.logger import SINK
    from edubotics_station import static
    from edubotics_station.front import Front

    web = write_web(tmp_path)
    (web / "robots" / "v1.webp").unlink()
    files = static.StaticFiles(web)
    assert files.missing == ["robots/v1.webp"] and "/fonts/a.woff2" in files.files
    assert "/robots/v1.webp" not in files.files
    lines: list[str] = []
    monkeypatch.setattr(SINK, "emit", lines.append)
    Front(web, "k" * 43)
    assert len(lines) == 1 and lines[0].startswith("[ERROR]") and "robots/v1.webp" in lines[0]
    (web / "index.html").unlink()
    with pytest.raises(static.BadManifest):
        static.StaticFiles(web)


# ── B3: what the station itself answers ──────────────────────────────────────────────────────────────────────

def test_the_local_window_is_told_it_is_no_pi(front):
    answer = front.ask("/pi-mode.json")
    assert answer.one("Content-Type") == "application/json; charset=utf-8"
    assert json.loads(answer.body) == {"pi": False, "station": "windows"}


PAGE = b"""<!DOCTYPE html>
<html lang="de">
  <head>
    <meta charset="utf-8" />
    <link rel="icon" href="/icon.svg" />
    <link rel="manifest" href="/manifest.json" />
    <title>EduBotics</title>
  </head>
  <body><div id="root"></div></body>
</html>
"""


def host_block(page: bytes) -> list:
    """What each data block of the page says of its host, as ``utils/piMode.js`` finds it."""
    return [json.loads(said) for said in re.findall(
        rb'<script type="application/json" id="edubotics-host">(.*?)</script>', page, re.S)]


def test_the_served_page_says_who_serves_it(tmp_path):
    """C4-08b: the page need not ask, so it can neither take itself for another host's nor wait for the answer; and its web
    manifest is fetched with the window's cookie. The file of the build stays as it is: other hosts serve it too."""
    with RunningFront(tmp_path, files={**WEB_FILES, "index.html": PAGE}) as front:
        marker = json.loads(front.ask("/pi-mode.json").body)
        for path in ("/", "/index.html", "/nowhere", "/?_v=3.1.0&fresh=n0nce"):
            answer = front.ask(path)
            assert answer.status == 200 and host_block(answer.body) == [marker] == [{"pi": False, "station": "windows"}], path
            assert answer.body.index(b"edubotics-host") < answer.body.index(b"</head>")
            assert answer.body.count(b'<link crossorigin="use-credentials" rel="manifest" href="/manifest.json" />') == 1
            assert answer.body.count(b"crossorigin") == 1
            assert answer.one("Content-Type") == "text/html; charset=utf-8" and "no-store" in answer.one("Cache-Control")
        head = front.ask("/", method="HEAD")
        assert (head.status, head.body, head.one("Content-Length")) == (200, b"", str(len(front.ask("/").body)))
        assert (front.web / "index.html").read_bytes() == PAGE


def test_what_the_page_is_told_cannot_end_its_block():
    from edubotics_station import static

    page = static.with_host(PAGE, {"station": "</script><script>alert(1)</script><!--"})
    assert host_block(page) == [{"station": "</script><script>alert(1)</script><!--"}] and page.count(b"</script>") == 1
    assert b"<!--" not in page


def test_the_page_of_the_app_takes_both(monkeypatch):
    """The app's own ``index.html``: a head that is written otherwise one day is red here, and the log says so in a school,
    where the page then asks for the marker as before."""
    from edubotics_runtime.logger import SINK
    from edubotics_station import static

    lines: list[str] = []
    monkeypatch.setattr(SINK, "emit", lines.append)
    page = static.with_host((MANAGER / "index.html").read_bytes(), {"pi": False, "station": "windows"})
    assert host_block(page) == [{"pi": False, "station": "windows"}] and not lines
    assert re.findall(rb"<link[^>]*rel=.manifest.[^>]*>", page) == [
        b'<link crossorigin="use-credentials" rel="manifest" href="/manifest.json" />']
    assert static.with_host(INDEX, {"pi": False}) == INDEX and len(lines) == 1 and lines[0].startswith("[ERROR]")


# ── a new session (C4-12: the window's browser process died) ─────────────────────────────────────────────────

def test_a_new_session_replaces_the_old_one(tmp_path):
    """The old cookie is 401 and the unspent old key 403 from then on, what the old window still had open is closed, and the
    robot tier behind it stays where it was; only the new key opens the next session."""
    async def scenario(front):
        async def answer(reader, writer, head):
            if "Upgrade" in head:
                await accept_websocket(reader, writer, head)
                return
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: multipart/x-mixed-replace;boundary=b\r\n\r\n--b\r\n")
            await writer.drain()
            await reader.read()                                       # a picture never ends by itself
        hop = StandInHop(answer)
        front.hops.open("s" * 43)
        front.hops.tier_event({"event": "ready", "internal_port": await hop.start(), "ingest_port": None})
        return hop
    with RunningFront(tmp_path) as front:
        hop, old, new = front.run(scenario(front)), front.cookie, secrets.token_urlsafe(32)
        with contextlib.ExitStack() as opened:
            waiting = []
            for head in (front.head("/rosbridge", headers=UPGRADE, origin="ours"),
                         front.head("/video/stream?type=ros_compressed&topic=/x"), front.head("/")):
                client = opened.enter_context(socket.create_connection(("127.0.0.1", front.port), timeout=ANSWER_S))
                client.sendall(head)
                assert client.recv(65536).startswith((b"HTTP/1.1 101", b"HTTP/1.1 200"))
                waiting.append(client)
            assert len(hop.heads) == 2

            async def replace(key):
                return front.front.new_session(key)
            for shape in ("short", "", None, 7, "x" * 42 + "/", ["k" * 43], "k" * 129):
                assert front.run(replace(shape)) is False
            assert front.ask("/").status == 200, "a key of another shape changes nothing"
            assert front.run(replace(new)) is True
            for client in waiting:
                with contextlib.suppress(ConnectionError):
                    while client.recv(65536):                         # TimeoutError: it is still open
                        pass
        assert front.ask("/", cookie=old).status == 401
        assert front.ask(f"/__session?k={front.key}&next=%2F", cookie=None).status == 403
        opened = front.ask(f"/__session?k={new}&next={NEXT}", cookie=None)
        assert opened.status == 303 and opened.one("Set-Cookie").split(";")[0] != old
        front.cookie = opened.one("Set-Cookie").split(";")[0]
        assert front.ask("/").status == 200 and front.ask("/", cookie=old).status == 401
        assert front.ask(f"/__session?k={new}&next=%2F", cookie=None).status == 403
        assert upgrade(front, origin="ours").status == 101, "the robot tier is where it was"
        front.run(hop.stop())


def test_a_key_nobody_used_yet_is_no_key_after_a_new_session(tmp_path):
    with RunningFront(tmp_path, session=False) as front:
        async def replace():
            return front.front.new_session("n" * 43)
        assert front.run(replace()) is True
        assert front.ask(f"/__session?k={front.key}&next=%2F", cookie=None).status == 403
        assert front.ask(f"/__session?k={'n' * 43}&next=%2F", cookie=None).status == 303


def test_the_pairing_link_and_an_unknown_system_route_are_no_page(front):
    """Both are the station's own and unknown to this zone: 404, never the page a JSON client cannot read."""
    for path in ("/pair/abc", "/api/system/status", "/api/system/"):
        answer = front.ask(path)
        assert (answer.status, json.loads(answer.body)) == (404, {"error": "not_found"}), path


def test_a_request_target_that_is_no_path_is_refused(front):
    for target in (f"http://{front.host}/", "*", "http://evil.example/"):
        assert front.ask(target).status == 400, target


# ── every rule is needed: the architect's table, on the real code ────────────────────────────────────────────

def _host_rule(monkeypatch):
    from edubotics_station import zones
    monkeypatch.setattr(zones.LocalZone, "is_ours", lambda self, headers: True)


def _cookie_rule(monkeypatch):
    from edubotics_station import session
    monkeypatch.setattr(session.HostSession, "holds", lambda self, headers: True)


def _origin_rule(monkeypatch):
    from edubotics_station import zones
    monkeypatch.setattr(zones.LocalZone, "admits_origin", lambda self, *request: True)


def _manifest_rule(monkeypatch):
    from edubotics_station import static

    class Anything(dict):
        def __init__(self, root, files):
            super().__init__(files)
            self.root = root

        def get(self, path, default=None):
            found = super().get(path)
            candidate = Path(str(self.root) + path)
            return found or ((candidate, {}) if candidate.is_file() else default)
    real = static.StaticFiles.__init__

    def looking(self, root):
        real(self, root)
        self.files = Anything(root, self.files)
    monkeypatch.setattr(static.StaticFiles, "__init__", looking)


# rule -> (how to take it out, the attack, what the attacker gets with every rule, what without this one)
ATTACKS = {
    "Host (a page whose name was re-pointed at 127.0.0.1, in a browser that holds the cookie)": (
        _host_rule, lambda f: f.ask("/version.json", host=f"evil.example:{f.port}").status, None, 200),
    "cookie (another account of the PC)": (
        _cookie_rule, lambda f: f.ask("/version.json", cookie=None).status, 401, 200),
    "Origin (a page on another port of 127.0.0.1: the cookie travels, ports are one site)": (
        _origin_rule, lambda f: upgrade(f, origin="http://127.0.0.1:8888").status, 403, 101),
    "Origin (the same page's form)": (
        _origin_rule, lambda f: f.ask("/api/system/status", method="POST", origin="http://127.0.0.1:8888").status,
        403, 404),
    "manifest (a file beside the build, by an encoded path)": (
        _manifest_rule, lambda f: OUTSIDE in f.ask("/static/..%2f..%2fsecret").body, False, True),
}


@pytest.mark.parametrize("rule", ATTACKS)
def test_each_rule_alone_stops_an_attack(tmp_path, monkeypatch, rule):
    """With every rule the attack fails; with this ONE rule taken out of the code, and every other in place, it
    succeeds. So no rule is a duplicate of another."""
    take_out, attack, stopped, open_ = ATTACKS[rule]

    def run(root):
        async def hop(front):
            stand_in = StandInHop(accept_websocket)
            front.hops.open("s" * 43)
            front.hops.tier_event({"event": "ready", "internal_port": await stand_in.start(), "ingest_port": None})
            return stand_in
        with RunningFront(root) as front:
            stand_in = front.run(hop(front))
            try:
                return attack(front)
            finally:
                front.run(stand_in.stop())
    assert run(tmp_path / "all") == stopped
    take_out(monkeypatch)
    assert run(tmp_path / "without") == open_


def test_the_internal_secret_alone_keeps_other_accounts_from_the_robot(monkeypatch):
    """The front's rules guard the front; the robot tier's own port is as open to every account of the PC, and the
    secret alone closes it. (The last rule, the exclusive listener, has its attack on Windows only: a second socket
    takes the port, ``test_exclusive_listener.py::test_a_second_bind_of_the_port_fails_also_with_reuseaddr``.)"""
    from edubotics_robot import internal_http

    server = internal_http.InternalServer(secrets.token_urlsafe(32), bus_of=lambda: None)
    port = server.start()
    try:
        asked = f"GET /rosbridge HTTP/1.1\r\nHost: x\r\nConnection: close\r\n{internal_http.HEADER}: guess\r\n\r\n"
        assert exchange(port, asked.encode()) == b""
        monkeypatch.setattr(internal_http, "hmac", types.SimpleNamespace(compare_digest=lambda *given: True))
        assert Answer(exchange(port, asked.encode())).status == 503         # inside: only the robot is not up here
    finally:
        server.stop()


# ── the process ──────────────────────────────────────────────────────────────────────────────────────────────

def test_the_station_loads_nothing_of_the_robot():
    """The System page must come up when the robot's stack does not (a damaged numpy or torch DLL): the front's
    imports hold no module of the robot tier, no message builder and no numpy. And importing the entry point loads no
    aiohttp, which makes its TLS contexts at import: ``main()`` can put Windows' certificate store in first (P17)."""
    probe = (product_path.CODE + "import json\n"
             "import edubotics_station.__main__\nearly = sorted(sys.modules)\n"
             "import edubotics_station.front\nprint(json.dumps([early, sorted(sys.modules)]))")
    result = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", probe], capture_output=True, text=True,
                            timeout=CHILD_TIMEOUT_S, stdin=subprocess.DEVNULL)
    assert result.returncode == 0, result.stderr
    early, everything = json.loads(result.stdout)
    assert "edubotics_station.__main__" in early and "aiohttp" not in early
    assert "edubotics_station.proxy" in everything
    loaded = {name.split(".")[0] for name in everything}
    assert not loaded & {"numpy", "cv2", "torch", "rclpy", "edubotics_robot", "edubotics_idl", "physical_ai_server"}


def test_a_request_that_never_ends_its_head_holds_nothing_up(front):
    with socket.create_connection(("127.0.0.1", front.port), timeout=ANSWER_S) as silent:
        silent.sendall(b"GET / HTTP/1.1\r\nHost: ")
        started = time.monotonic()
        assert front.ask("/").status == 200
        assert time.monotonic() - started < ANSWER_S
