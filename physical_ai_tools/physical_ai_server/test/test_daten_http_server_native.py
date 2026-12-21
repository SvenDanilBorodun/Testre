#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Daten sidecar's native mode (spec C, C4-05c; Appendix 4 B1.1 and B2).

``http_server.main()`` takes ``--host`` (default ``0.0.0.0``), ``--port`` (default ``contract.HTTP_PORT``) and
``--native``: the internal secret as the first line of stdin, the link-token secret as the second
(``test_daten_link_secret.py``) and ``READY <port>`` as the first stdout line. A
sidecar built with ``internal_secret`` answers a request whose ``X-EduBotics-Internal`` header is missing or wrong
404 JSON before it reads a link token, and on Windows the listener is exclusive (``SO_EXCLUSIVEADDRUSE`` before
``bind``, never ``SO_REUSEADDR``). Without ``--native`` every byte of today's behaviour stays.

The tests that need the sidecar's heavy half (``library`` and ``hub_reads``, which import ``hub_sync`` and its
POSIX-only ``fcntl``) are the one ``platform_skips.json`` entry on Windows until C5-05; every other test here runs
on every platform, the real exclusive listener on the Windows leg included.
"""

from __future__ import annotations

import ast
import http.client
import io
import json
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading

import pytest

from child_path import with_path
from physical_ai_server.daten import contract as C
from physical_ai_server.daten import http_server as HS
from physical_ai_server.daten import link_tokens as LT

TEST_DIR = Path(__file__).resolve().parent
PKG_PARENT = TEST_DIR.parent
SECRET = b'z' * 32                          # the link-token HMAC secret (``secret=``)
LINK_LINE = LT.secret_line(SECRET)          # the link-token secret as the tier hands it, the second stdin line
INTERNAL = secrets.token_urlsafe(32)        # the internal secret, as the station mints it (43 characters)
HEADER = 'X-EduBotics-Internal'
CHILD_TIMEOUT_S = 120                       # a sidecar child reached READY in 0.6 s on a workstation
WINDOWS_EXCLUSIVEADDRUSE = ~4               # winsock2.h: ``#define SO_EXCLUSIVEADDRUSE ((int)(~SO_REUSEADDR))``


# ── stand-ins for the heavy half (no pyarrow, PyAV or hub_sync: these run on Windows too) ────────────────────

class _Untouched:
    """A library or hub that no refused request may reach: every attribute read is recorded."""

    robot_type = 'v1_studio'

    def __init__(self):
        self.touched = []

    def __getattr__(self, name):
        self.touched.append(name)
        raise AssertionError(f'{name} was reached')


class _FakeLibrary:
    def __init__(self, robot_type=None):
        self.robot_type = robot_type
        self.started = []

    def start_hint_worker(self):
        self.started.append('hint')

    def start_remember_worker(self):
        self.started.append('remember')


class _FakeModules:
    """``load_modules()``'s pair: a library module and a hub module that record what ``main`` does with them."""

    def __init__(self):
        self.factory = []
        modules = self

        class Library(_FakeLibrary):
            pass

        class HubReads:
            def __init__(self, robot_type=None):
                self.robot_type = robot_type

        self.library = type('library', (), {'Library': Library})
        self.hub = type('hub_reads', (), {'HubReads': HubReads,
                                          'install_client_factory': staticmethod(modules.factory.append)})

    def load(self):
        return self.library, self.hub


class _RecordingServer:
    """The injected server class of acceptance (1): it binds nothing and records what ``make_server`` gave it."""

    built = []

    def __init__(self, address, sidecar, max_connections=C.MAX_CONNECTIONS):
        self.server_address = address
        self.sidecar = sidecar
        self.calls = []
        _RecordingServer.built.append(self)

    def serve_forever(self, poll_interval=0.5):
        self.calls.append(('serve_forever', poll_interval))

    def server_close(self):
        self.calls.append(('server_close',))


class _NoStdin:
    """A stdin that must not be read."""

    def readline(self, *args):
        raise AssertionError('stdin was read')

    read = readline


def _main(monkeypatch, argv, stdin, server=None):
    """``HS.main(argv)`` (``HS.main()`` for ``None``) with the stand-in modules, a fixed link-token secret, ``stdin``
    and ``server`` as the server class (``None``: the real one); answers ``(exit code, modules)``."""
    modules = _FakeModules()
    monkeypatch.setattr(HS, 'load_modules', modules.load)
    monkeypatch.setattr(HS.LT, 'load_or_create_secret', lambda: SECRET)
    monkeypatch.setattr(sys, 'stdin', stdin)
    if server is not None:
        monkeypatch.setattr(HS, 'Server', server)
    return (HS.main() if argv is None else HS.main(argv)), modules


# ── (1) without --native: today's server and today's line ───────────────────────────────────────────────────

def test_without_native_main_builds_today_s_server_and_prints_today_s_line(monkeypatch, capsys):
    """Acceptance (1), with an injected server class: host ``0.0.0.0``, port 8095, the link-token secret from its
    file, no internal secret, stdin never read, both library workers started, every hub call bounded, and on
    stdout exactly today's line."""
    _RecordingServer.built.clear()
    code, modules = _main(monkeypatch, [], _NoStdin(), server=_RecordingServer)
    out = capsys.readouterr()
    assert code == 0
    assert out.out == '[daten-sidecar] listening on 0.0.0.0:8095\n'
    assert out.out.encode('utf-8') == b'[daten-sidecar] listening on 0.0.0.0:' + str(C.HTTP_PORT).encode() + b'\n'
    (server,) = _RecordingServer.built
    assert server.server_address == ('0.0.0.0', 8095) == ('0.0.0.0', C.HTTP_PORT)
    assert server.sidecar.secret == SECRET and server.sidecar.internal_secret is None
    assert server.sidecar.library.started == ['hint', 'remember']
    assert modules.factory == [C.HUB_CALL_TIMEOUT_S]
    assert server.calls == [('serve_forever', 0.5), ('server_close',)]


class _BareServer:
    """A server with nothing but what today's ``main`` touches (``tests/test_daten_http_range.py``'s shape)."""

    def __init__(self, *args, **kwargs):
        self.sidecar = type('S', (), {'library': _FakeLibrary()})()

    def serve_forever(self, poll_interval=0.5):
        raise KeyboardInterrupt

    def server_close(self):
        pass


def test_main_without_arguments_ignores_the_command_line_as_today(monkeypatch, capsys):
    """``main()`` called with no argument parses nothing, whatever ``sys.argv`` holds (a test runner's, a launch's),
    and touches nothing of the server but what today's ``main`` did; only ``python -m`` hands it ``sys.argv[1:]``."""
    monkeypatch.setattr(sys, 'argv', ['runner', '-m', 'unittest', 'discover', '-s', 'tests', '--native'])
    monkeypatch.setattr(HS, 'make_server', lambda *args, **kwargs: _BareServer())
    code, _ = _main(monkeypatch, None, _NoStdin())
    assert code == 0
    assert capsys.readouterr().out == '[daten-sidecar] listening on 0.0.0.0:8095\n'


def test_python_dash_m_hands_main_its_command_line():
    """``python -m physical_ai_server.daten.http_server --native`` reaches ``main`` with its arguments: a stdin
    without a usable secret is refused with exit 2 before any import of the heavy half (so also on Windows)."""
    result = subprocess.run([sys.executable, '-X', 'utf8', '-I', '-c', with_path(
        'import runpy; runpy.run_module("physical_ai_server.daten.http_server", run_name="__main__", alter_sys=True)',
        PKG_PARENT), '--host', '127.0.0.1', '--port', '0', '--native'], input='no secret\n', capture_output=True,
        text=True, timeout=CHILD_TIMEOUT_S)
    assert (result.returncode, result.stdout) == (2, ''), result.stderr
    assert result.stderr.startswith('[daten-sidecar] refusing to start: --native needs the internal secret')


# ── (2) --native: the secret from stdin, loopback, an ephemeral port, READY first ────────────────────────────

class _BoundOnce(HS.Server):
    """The real server class; ``serve_forever`` returns at once (as after a stop)."""

    served = []

    def serve_forever(self, poll_interval=0.5):
        _BoundOnce.served.append((self.server_address, self.sidecar.internal_secret))


def test_native_main_reads_the_secret_and_says_ready_first(monkeypatch, capsys):
    """Acceptance (2) in this process (the real server class, the stand-in heavy half): the internal secret is the
    first stdin line, the listener is bound to 127.0.0.1 on a port the system chose, and stdout holds exactly
    ``READY <port>``."""
    _BoundOnce.served.clear()
    monkeypatch.setattr(LT, '_process_secret', None)
    stdin = io.StringIO(INTERNAL + '\n' + LINK_LINE + '\n' + 'a third line nobody reads\n')
    code, _ = _main(monkeypatch, ['--host', '127.0.0.1', '--port', '0', '--native'], stdin, server=_BoundOnce)
    out = capsys.readouterr()
    assert code == 0
    ((address, internal),) = _BoundOnce.served
    assert address[0] == '127.0.0.1' and address[1] not in (0, C.HTTP_PORT)
    assert out.out == f'READY {address[1]}\n'
    assert internal == INTERNAL.encode('ascii')
    assert LT._process_secret == SECRET                            # the second line, set as the process secret
    assert stdin.readline() == 'a third line nobody reads\n'        # TWO lines were read


@pytest.mark.parametrize('line', ['', '\n', 'short\n', INTERNAL[:42] + '\n', INTERNAL + ' \n', INTERNAL + '=\n',
                                  'ä' * 43 + '\n', 'x' * 129 + '\n'],
                         ids=['eof', 'empty', 'short', '42', 'space', 'padding', 'umlaut', '129'])
def test_a_native_start_without_a_usable_secret_refuses_before_any_work(monkeypatch, capsys, line):
    """No secret, or one that is no URL-safe line of 43-128 characters: exit 2 with one English line on stderr
    that never echoes the line, before the heavy half is imported or anything is bound; nothing on stdout."""
    def refused():
        raise AssertionError('the heavy half was loaded')
    monkeypatch.setattr(HS, 'load_modules', refused)
    monkeypatch.setattr(sys, 'stdin', io.StringIO(line))
    assert HS.main(['--host', '127.0.0.1', '--port', '0', '--native']) == 2
    out = capsys.readouterr()
    assert out.out == ''
    assert out.err == ('[daten-sidecar] refusing to start: --native needs the internal secret as the first line of '
                       'stdin (43 to 128 characters of A-Z, a-z, 0-9, - and _)\n')


def test_the_secret_rule_takes_what_the_station_mints():
    """``secrets.token_urlsafe(32)`` (43 characters) and the hex of 32 bytes (64) pass; the rule is anchored."""
    for _ in range(200):
        assert HS.INTERNAL_SECRET_RE.fullmatch(secrets.token_urlsafe(32))
        assert HS.INTERNAL_SECRET_RE.fullmatch(secrets.token_hex(32))
    assert not HS.INTERNAL_SECRET_RE.fullmatch('a' * 43 + '\n')


def _first_line(stream, timeout_s):
    """The first line of a child's binary ``stream`` without its end (``\\n``, then a ``\\r``), or None."""
    got = []
    reader = threading.Thread(target=lambda: got.append(stream.readline()), daemon=True)
    reader.start()
    reader.join(timeout_s)
    if not got:
        return None
    return got[0].decode('utf-8', 'replace').removesuffix('\n').removesuffix('\r')


def _lan_addresses():
    """This machine's own IPv4 address on its default route, or none (a UDP ``connect`` sends nothing)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(('192.0.2.1', 9))                   # TEST-NET-1: never answers, never needs to
        address = probe.getsockname()[0]
    except OSError:
        return []
    finally:
        probe.close()
    return [] if address.startswith('127.') or address == '0.0.0.0' else [address]


# The real ``main`` in a fresh interpreter with the real heavy half. The link-token secret's directory is the one
# thing redirected, to a path that must stay absent: native mode takes the secret from stdin and writes no file
# (``/run/edubotics-daten`` is root's on Linux and absent on macOS, E2E-14).
REAL_CHILD = """
import json, sys
for _stream in (sys.stdout, sys.stderr):    # Windows' line ends on every platform (CPython's create_stdio)
    _stream.reconfigure(newline="\\r\\n")
secret_dir = sys.argv.pop(1)
from physical_ai_server.daten import http_server as HS, link_tokens as LT
LT.load_or_create_secret.__defaults__ = (secret_dir,)
real_make_server = HS.make_server
def reporting_make_server(*args, **kwargs):
    server = real_make_server(*args, **kwargs)
    print("@@bound@@ " + json.dumps(list(server.server_address[:2])), file=sys.stderr, flush=True)
    return server
HS.make_server = reporting_make_server
sys.exit(HS.main(sys.argv[1:]))
"""


def test_the_real_sidecar_says_ready_first_and_serves_loopback_behind_the_header(tmp_path):
    """Acceptance (2) and (7) with the real heavy half in a child interpreter: ``READY <port>`` is the first
    stdout line, the port is the one bound on 127.0.0.1 and not 8095, ``/health`` answers 200 with the internal
    header and 404 without it, and the machine's LAN address is refused on that port."""
    child = subprocess.Popen([sys.executable, '-X', 'utf8', '-I', '-c', with_path(REAL_CHILD, PKG_PARENT),
                              str(tmp_path / 'daten-secret'), '--host', '127.0.0.1', '--port', '0', '--native'],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        child.stdin.write(INTERNAL.encode('ascii') + b'\n' + LINK_LINE.encode('ascii') + b'\n')
        child.stdin.close()
        first = _first_line(child.stdout, CHILD_TIMEOUT_S)
        assert first is not None and first.startswith('READY '), (first, child.poll())
        port = int(first.split(' ', 1)[1])
        bound = []
        for raw in iter(child.stderr.readline, b''):
            text = raw.decode('utf-8', 'replace').removesuffix('\n').removesuffix('\r')
            if text.startswith('@@bound@@ '):
                bound = json.loads(text[len('@@bound@@ '):])
                break
        assert bound == ['127.0.0.1', port] and port != C.HTTP_PORT
        for headers, expected in (({HEADER: INTERNAL}, (200, {'v': C.SCHEMA_VERSION})),
                                  ({}, (404, {'error': 'not_found'}))):
            conn = http.client.HTTPConnection('127.0.0.1', port, timeout=CHILD_TIMEOUT_S)
            try:
                conn.request('GET', f'{C.API_PREFIX}/health', headers=headers)
                response = conn.getresponse()
                assert (response.status, json.loads(response.read())) == expected, headers
            finally:
                conn.close()
        for address in _lan_addresses():
            with pytest.raises(OSError):
                socket.create_connection((address, port), timeout=10).close()
        assert not (tmp_path / 'daten-secret').exists()
    finally:
        child.kill()
        child.wait(CHILD_TIMEOUT_S)
        child.stdout.close()
        child.stderr.close()


# ── (3) the internal header is checked first, constant-time, and refuses as an unknown route does ───────────

def _request(port, method, path, header_lines=(), version='HTTP/1.1'):
    """One raw request (so a header can carry bytes no client library sends); answers status, headers and body."""
    head = f'{method} {path} {version}\r\nHost: 127.0.0.1\r\nConnection: close\r\n'.encode('ascii')
    head += b''.join(line + b'\r\n' for line in header_lines) + b'\r\n'
    with socket.create_connection(('127.0.0.1', port), timeout=30) as conn:
        conn.sendall(head)
        data = b''
        while True:
            chunk = conn.recv(65536)
            if not chunk:
                break
            data += chunk
    top, _, body = data.partition(b'\r\n\r\n')
    lines = top.decode('latin-1').split('\r\n')
    headers = {k.strip().lower(): v.strip() for k, _, v in (line.partition(':') for line in lines[1:])}
    return int(lines[0].split(' ')[1]), headers, body


class _Serving:
    """The real ``Server`` and ``Sidecar`` on 127.0.0.1:0 with the stand-in library and hub (no heavy half)."""

    def __init__(self, internal_secret):
        self.library, self.hub = _Untouched(), _Untouched()
        self.sidecar = HS.Sidecar(SECRET, self.library, self.hub, internal_secret=internal_secret)
        self.server = HS.Server(('127.0.0.1', 0), self.sidecar)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(30)


def test_no_header_is_refused_before_any_token_is_parsed(monkeypatch, capfd):
    """Acceptance (3): with an internal secret set, a request without ``X-EduBotics-Internal``, or with a wrong
    one (another value, another length, empty, non-ASCII bytes), is answered 404 JSON on every route, GET and
    HEAD, and neither the link-token verifier (a spy on ``read_scope``) nor the library or the hub is reached;
    nothing is written to stderr. The refusal is the bytes an unknown route gets with the right header, so it
    tells nothing. With the right header (any case of its name) ``/health`` answers 200 and a token route reaches
    the verifier."""
    calls = []
    real_read_scope = HS.LT.read_scope
    monkeypatch.setattr(HS.LT, 'read_scope', lambda *a, **k: calls.append(a) or real_read_scope(*a, **k))
    lib_token = LT.mint(SECRET, LT.LIB_SCOPE)
    ds_token = LT.mint(SECRET, LT.dataset_scope('lena-schmidt/omx_f_ok'))
    paths = [f'{C.API_PREFIX}/health', f'{C.API_PREFIX}/lib/{lib_token}/library?ns=lena-schmidt',
             f'{C.API_PREFIX}/lib/{lib_token}/hub/probe?repo=lena-schmidt/x']
    paths += [f'{C.API_PREFIX}/ds/{ds_token}/{route}' for route in
              ('summary', 'hubstate', 'episode/0/data', 'episode/0/video/0.mp4', 'thumb.jpg')]
    paths += [f'{C.API_PREFIX}/nothing', '/']
    wrong = [(), (b'X-EduBotics-Internal: ' + INTERNAL[:-1].encode() + (b'A' if INTERNAL[-1] != 'A' else b'B'),),
             (b'X-EduBotics-Internal: ' + INTERNAL[:-1].encode(),),
             (b'X-EduBotics-Internal: ' + INTERNAL.encode() + b'x',),
             (b'X-EduBotics-Internal:',), (b'X-EduBotics-Internal: \xe9' + INTERNAL[1:].encode(),),
             (b'X-EduBotics-Other: ' + INTERNAL.encode(),)]
    served = _Serving(INTERNAL.encode('ascii'))
    try:
        refusals = set()
        for path in paths:
            for header_lines in wrong:
                for method in ('GET', 'HEAD'):
                    status, headers, body = _request(served.port, method, path, header_lines)
                    assert status == 404, (method, path, header_lines)
                    assert headers['content-type'] == 'application/json; charset=utf-8'
                    assert headers['x-content-type-options'] == 'nosniff'
                    assert body == (b'{"error":"not_found"}' if method == 'GET' else b'')
                    refusals.add((status, headers['content-type'], headers['content-length'], body))
        assert calls == [] and served.library.touched == [] and served.hub.touched == []
        assert capfd.readouterr().err == ''                 # nothing logged, the path least of all
        right = (b'x-edubotics-internal: ' + INTERNAL.encode(),)
        assert _request(served.port, 'GET', f'{C.API_PREFIX}/nothing', right)[::2] == (404, b'{"error":"not_found"}')
        status, headers, body = _request(served.port, 'GET', f'{C.API_PREFIX}/nothing', right)
        assert (status, headers['content-type'], headers['content-length'], body) in refusals
        assert _request(served.port, 'GET', f'{C.API_PREFIX}/health', right)[::2] == (200, b'{"v":1}')
        assert calls == []
        status, _, body = _request(served.port, 'GET', f'{C.API_PREFIX}/lib/{lib_token}/hub/probe?repo=a/b', right)
        assert len(calls) == 1 and served.hub.touched                  # the right header reaches the verifier
    finally:
        served.close()


# What a client may send that the sidecar does not serve, each ``(method, path, version)``: every other method and
# an unknown one (their headers are read), and two request lines the parser refuses before it reads any header.
OTHER_METHODS = [('POST', '/daten-api/v1/health', 'HTTP/1.1'), ('PUT', '/daten-api/v1/health', 'HTTP/1.1'),
                 ('PATCH', '/daten-api/v1/health', 'HTTP/1.1'), ('DELETE', '/daten-api/v1/health', 'HTTP/1.1'),
                 ('OPTIONS', '*', 'HTTP/1.1'), ('TRACE', '/daten-api/v1/health', 'HTTP/1.1'),
                 ('CONNECT', '127.0.0.1:443', 'HTTP/1.1'), ('FROBNICATE', '/daten-api/v1/health', 'HTTP/1.1')]
MALFORMED = [('GET', '/daten-api/v1/health', 'HTTP/9.9'), ('GET', '/daten-api/v1/health HTTP/1.1 x', 'HTTP/1.1')]
REFUSAL = (404, 'application/json; charset=utf-8', '21', b'{"error":"not_found"}')


def test_every_method_and_every_malformed_request_without_the_header_gets_the_same_404(monkeypatch, capfd):
    """Fix round, finding 1: without the internal header nothing the sidecar answers says what it is - not a 405
    with its ``Allow``, not a 400 or a 505: every method (POST, OPTIONS, an unknown one ...) and every request line
    the parser refuses is answered with the bytes of an unknown route's 404. With the header a method's answer is
    today's (405 with ``Allow: GET, HEAD``), as without a secret; a request line refused before any header was read
    stays a 404, since its header was never seen (without a secret it is today's 400 or 505)."""
    calls = []
    real_read_scope = HS.LT.read_scope
    monkeypatch.setattr(HS.LT, 'read_scope', lambda *a, **k: calls.append(a) or real_read_scope(*a, **k))
    right = (b'X-EduBotics-Internal: ' + INTERNAL.encode(),)
    guarded, open_ = _Serving(INTERNAL.encode('ascii')), _Serving(None)
    try:
        for method, path, version in OTHER_METHODS + MALFORMED:
            for header_lines in ((), (b'X-EduBotics-Internal: ' + b'y' * 43,)):
                status, headers, body = _request(guarded.port, method, path, header_lines, version)
                assert (status, headers['content-type'], headers['content-length'], body) == REFUSAL, \
                    (method, version, header_lines)
                assert 'allow' not in headers
            today = _request(open_.port, method, path, (), version)
            guarded_right = _request(guarded.port, method, path, right, version)
            if (method, path, version) in MALFORMED:
                assert today[0] in (400, 505) and guarded_right[::2] == REFUSAL[::3], (method, version, today[0])
            else:
                assert today[0] == 405 and guarded_right[::2] == today[::2], (method, today[0])
                assert guarded_right[1]['allow'] == today[1]['allow'] == 'GET, HEAD'
        assert calls == [] and guarded.library.touched == [] and guarded.hub.touched == []
    finally:
        guarded.close()
        open_.close()
    assert capfd.readouterr().err == ''


def test_an_http_0_9_request_carries_no_header_and_is_refused_quietly(capfd):
    """``GET <path>`` without a version is HTTP/0.9: it has no headers (CPython 3.13's parser hands the handler a
    plain ``dict`` for them), so it can never carry the internal header. It is refused like any request without it -
    the 404 body alone, since HTTP/0.9 has no status line - and nothing raises into the server's log."""
    served = _Serving(INTERNAL.encode('ascii'))
    try:
        with socket.create_connection(('127.0.0.1', served.port), timeout=30) as conn:
            # the empty line ends the headers CPython 3.12 still reads for it; 3.13 reads none
            conn.sendall(f'GET {C.API_PREFIX}/health\r\n\r\n'.encode('ascii'))
            data = b''
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                data += chunk
        assert data == b'{"error":"not_found"}'
    finally:
        served.close()
    assert capfd.readouterr().err == ''


@pytest.mark.parametrize('header_lines', [
    (b'X-EduBotics-Internal: ' + INTERNAL.encode(), b'X-EduBotics-Internal: ' + b'y' * 43),
    (b'X-EduBotics-Internal: ' + b'y' * 43, b'X-EduBotics-Internal: ' + INTERNAL.encode()),
    (b'X-EduBotics-Internal: ' + INTERNAL.encode(), b'x-edubotics-internal: ' + INTERNAL.encode())],
    ids=['right_then_wrong', 'wrong_then_right', 'right_twice'])
def test_a_request_carrying_the_header_more_than_once_is_refused(header_lines):
    """Fix round, the coordinator's decision: the internal header counts only when it occurs exactly once, so the
    order of two copies (a proxy that appended its own to a client's, say) never decides: right then wrong, wrong
    then right and right twice are all 404; once, the same request is served."""
    served = _Serving(INTERNAL.encode('ascii'))
    try:
        assert _request(served.port, 'GET', f'{C.API_PREFIX}/health', header_lines)[::2] == REFUSAL[::3]
        once = (b'X-EduBotics-Internal: ' + INTERNAL.encode(),)
        assert _request(served.port, 'GET', f'{C.API_PREFIX}/health', once)[::2] == (200, b'{"v":1}')
    finally:
        served.close()


def test_the_header_is_the_first_statement_and_compared_in_constant_time():
    """``Sidecar.handle`` checks the header as its FIRST statement (nothing before it reads the request) through
    ``Sidecar.admits``, which compares it with ``hmac.compare_digest`` on bytes (on ``str`` it raises for a
    non-ASCII value), takes every copy of it (``get_all``) and passes everything when no secret is set."""
    tree = ast.parse(Path(HS.__file__).read_text(encoding='utf-8'))
    sidecar = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Sidecar')
    methods = {n.name: n for n in sidecar.body if isinstance(n, ast.FunctionDef)}
    first = methods['handle'].body[0]
    assert isinstance(first, ast.If), ast.unparse(first)
    assert ast.unparse(first.test) == 'not self.admits(headers)'
    assert [ast.unparse(statement) for statement in first.body] == ["return error_reply('not_found')"]
    admits = methods['admits']
    assert 'if self.internal_secret is None:\n        return True' in ast.unparse(admits)
    text = ast.unparse(admits)
    assert "getattr(headers, 'get_all', None)" in text and 'get_all(INTERNAL_HEADER)' in text
    digests = [n for n in ast.walk(admits) if isinstance(n, ast.Call) and ast.unparse(n.func) == 'hmac.compare_digest']
    assert len(digests) == 1 and ast.unparse(digests[0].args[0]) == 'self.internal_secret'
    for node in ast.walk(admits):                        # the secret is never compared any other way
        if isinstance(node, ast.Compare) and 'self.internal_secret' in ast.unparse(node):
            assert ast.unparse(node) == 'self.internal_secret is None', ast.unparse(node)


def test_without_an_internal_secret_the_sidecar_answers_as_today():
    served = _Serving(None)
    try:
        assert _request(served.port, 'GET', f'{C.API_PREFIX}/health')[::2] == (200, b'{"v":1}')
        assert _request(served.port, 'GET', f'{C.API_PREFIX}/nothing')[::2] == (404, b'{"error":"not_found"}')
    finally:
        served.close()


@pytest.mark.parametrize('internal_secret', [b'', '', INTERNAL, bytearray(INTERNAL.encode())],
                         ids=['empty_bytes', 'empty_str', 'str', 'bytearray'])
def test_an_internal_secret_that_is_no_non_empty_bytes_is_refused(internal_secret):
    """An empty secret would let an empty header through (``compare_digest(b'', b'')`` is True)."""
    with pytest.raises(ValueError):
        HS.Sidecar(SECRET, _Untouched(), _Untouched(), internal_secret=internal_secret)


def test_make_server_hands_the_internal_secret_to_the_sidecar(monkeypatch):
    modules = _FakeModules()
    monkeypatch.setattr(HS, 'load_modules', modules.load)
    _RecordingServer.built.clear()
    monkeypatch.setattr(HS, 'Server', _RecordingServer)
    server = HS.make_server('127.0.0.1', 0, secret=SECRET, internal_secret=INTERNAL.encode())
    assert server.sidecar.internal_secret == INTERNAL.encode() and server.sidecar.secret == SECRET
    assert HS.make_server('127.0.0.1', 0, secret=SECRET).sidecar.internal_secret is None


# Every test of ``test_daten_http_server.py``, unchanged, in a child pytest whose every server carries an internal
# secret and whose every request the header: ``make_server`` and ``Running.get`` are wrapped before collection.
ROUTES_CHILD = """
import json, sys
import pytest
from physical_ai_server.daten import contract as C, http_server as HS
import test_daten_http_server as base
internal = sys.argv[1].encode("ascii")
seen = {"built": [], "handled": [], "outcomes": []}
real_make_server = HS.make_server
def make_server(*args, **kwargs):
    kwargs.setdefault("internal_secret", internal)
    server = real_make_server(*args, **kwargs)
    seen["built"].append(server.sidecar.internal_secret == internal)
    return server
HS.make_server = make_server
real_handle = HS.Sidecar.handle
def handle(self, raw_path, headers):
    seen["handled"].append((headers.get("X-EduBotics-Internal") or "").encode("ascii") == internal)
    return real_handle(self, raw_path, headers)
HS.Sidecar.handle = handle
real_get = base.Running.get
def get(self, path, headers=None, method="GET", timeout=30):
    return real_get(self, path, dict(headers or {}, **{"X-EduBotics-Internal": internal.decode()}), method, timeout)
base.Running.get = get
class Outcomes:
    def pytest_runtest_logreport(self, report):
        if report.when == "call" or report.outcome != "passed":
            seen["outcomes"].append([report.nodeid.rsplit("::", 1)[-1], report.when, report.outcome])
code = pytest.main([base.__file__, "-q", "-p", "no:cacheprovider", "-p", "no:xdist", "-o", "addopts="],
                   plugins=[Outcomes()])
tests_handled = list(seen["handled"])              # the tests' requests; the probe below carries no header
probe = base.Running.__new__(base.Running)
library = base.L.Library(root=sys.argv[2], robot_type="omx_f", clip_tmp_dir=sys.argv[3])
server = HS.make_server("127.0.0.1", 0, library=library, hub=base.make_hub(base.FakeApi())[0], secret=base.SECRET)
import threading
threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
probe.port, probe.bodies = server.server_address[1], []
seen["headerless"] = real_get(probe, C.API_PREFIX + "/health")[0]
server.shutdown()
server.server_close()
print("@@routes@@ " + json.dumps({"code": int(code), **seen, "handled": tests_handled}), flush=True)
"""


def test_every_existing_sidecar_route_test_passes_with_the_header(tmp_path):
    """Acceptance (3), second half: with the header every existing sidecar test passes unchanged. The tests of
    ``test_daten_http_server.py`` run in a child pytest whose servers carry an internal secret and whose requests
    carry the header; each one passes (none skips), every server it built had the secret, every request the
    sidecar handled carried it, and a header-less request to such a server is refused (the run had teeth)."""
    import os
    env = {k: v for k, v in os.environ.items()
           if k not in ('EDUBOTICS_NATIVE_STACK', 'EDUBOTICS_PROOF_DIAGNOSTICS', 'PYTEST_XDIST_WORKER',
                        'PYTEST_XDIST_WORKER_COUNT', 'PYTEST_ADDOPTS')}
    (tmp_path / 'root').mkdir()
    result = subprocess.run([sys.executable, '-X', 'utf8', '-I', '-c', with_path(ROUTES_CHILD, TEST_DIR, PKG_PARENT),
                             INTERNAL, str(tmp_path / 'root'), str(tmp_path / 'clips')],
                            capture_output=True, text=True, encoding='utf-8', timeout=600, cwd=str(TEST_DIR),
                            env=env, stdin=subprocess.DEVNULL)
    lines = [line for line in result.stdout.splitlines() if line.startswith('@@routes@@ ')]
    assert lines, result.stdout[-4000:] + result.stderr[-4000:]
    report = json.loads(lines[-1][len('@@routes@@ '):])
    tree = ast.parse((TEST_DIR / 'test_daten_http_server.py').read_text(encoding='utf-8'))
    expected = sorted(n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith('test_'))
    assert report['code'] == 0, result.stdout[-4000:]
    assert sorted({name.split('[')[0] for name, _, _ in report['outcomes']}) == expected
    assert {(when, outcome) for _, when, outcome in report['outcomes']} == {('call', 'passed')}
    assert report['built'] and all(report['built'])
    assert len(report['handled']) > 30 and all(report['handled'])
    assert report['headerless'] == 404


# ── (4) the listener: exclusive on Windows, today's option elsewhere ────────────────────────────────────────

class _SysAs:
    """``sys`` as ``http_server`` sees it, with another ``platform`` (nothing else in this process changes)."""

    def __init__(self, platform):
        self.platform = platform

    def __getattr__(self, name):
        return getattr(sys, name)


class _RecordingSocket(socket.socket):
    """A real socket that records every option set and the bind, in order; Windows' exclusive option, which
    POSIX does not know, is recorded only."""

    __slots__ = ('record',)

    def setsockopt(self, level, option, value, *rest):
        self.record.append(('setsockopt', level, option, value))
        if not (level == socket.SOL_SOCKET and option == WINDOWS_EXCLUSIVEADDRUSE and sys.platform != 'win32'):
            super().setsockopt(level, option, value, *rest)

    def bind(self, address):
        self.record.append(('bind', address))
        super().bind(address)


def _bind_recorded(monkeypatch, platform):
    """``Server.server_bind`` on a recording socket, as ``platform`` (the real one when ``None``)."""
    if platform is not None:
        monkeypatch.setattr(HS, 'sys', _SysAs(platform))
        monkeypatch.setattr(socket, 'SO_EXCLUSIVEADDRUSE', WINDOWS_EXCLUSIVEADDRUSE, raising=False)
    server = HS.Server.__new__(HS.Server)
    server.socket = _RecordingSocket(socket.AF_INET, socket.SOCK_STREAM)
    server.socket.record = []
    server.server_address = ('127.0.0.1', 0)
    try:
        server.server_bind()
        return server.socket.record
    finally:
        server.socket.close()


def test_the_listener_is_exclusive_on_windows_and_never_reuses_the_address(monkeypatch):
    """Acceptance (4), the patched platform: as ``win32`` the listening socket gets ``SO_EXCLUSIVEADDRUSE``
    before its ``bind`` and never ``SO_REUSEADDR``."""
    record = _bind_recorded(monkeypatch, 'win32')
    assert record == [('setsockopt', socket.SOL_SOCKET, WINDOWS_EXCLUSIVEADDRUSE, 1), ('bind', ('127.0.0.1', 0))]


@pytest.mark.parametrize('platform', ['linux', 'darwin'])
def test_on_posix_the_listener_sets_today_s_option(monkeypatch, platform):
    """Acceptance (4), POSIX as today: ``SO_REUSEADDR`` before ``bind``, nothing else."""
    record = _bind_recorded(monkeypatch, platform)
    assert record == [('setsockopt', socket.SOL_SOCKET, socket.SO_REUSEADDR, 1), ('bind', ('127.0.0.1', 0))]


def test_the_real_listener_of_this_platform(monkeypatch):
    """Acceptance (4) on the real platform: on Windows the bound socket reports ``SO_EXCLUSIVEADDRUSE`` and not
    ``SO_REUSEADDR``, and a second socket cannot take its address even with ``SO_REUSEADDR``; elsewhere it
    reports ``SO_REUSEADDR`` as today."""
    record = _bind_recorded(monkeypatch, None)
    option = WINDOWS_EXCLUSIVEADDRUSE if sys.platform == 'win32' else socket.SO_REUSEADDR
    assert record == [('setsockopt', socket.SOL_SOCKET, option, 1), ('bind', ('127.0.0.1', 0))]
    served = _Serving(None)
    try:
        listener = served.server.socket
        if sys.platform == 'win32':
            assert listener.getsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE) == 1
            assert listener.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) == 0
            intruder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                intruder.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                with pytest.raises(OSError):
                    intruder.bind(('127.0.0.1', served.port))
            finally:
                intruder.close()
        else:
            assert listener.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) != 0
    finally:
        served.close()

