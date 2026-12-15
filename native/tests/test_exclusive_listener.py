# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every listener of the native engine is our own exclusive socket (spec C, C4-06 acceptance 7; Appendix 4 B2).

``edubotics_proc.net.listen_exclusive`` makes the one listening socket a server is handed (aiohttp ``SockSite``): on
Windows ``SO_EXCLUSIVEADDRUSE`` is set before ``bind`` and ``SO_REUSEADDR`` never (Microsoft, "Using SO_REUSEADDR and
SO_EXCLUSIVEADDRUSE": with ``SO_REUSEADDR`` another socket may bind the same address and port). A recording socket
shows the order on every platform; a real second bind of the port fails here and on the Windows leg, with and
without ``SO_REUSEADDR``. The AST fence finds no other place in ``native/engine`` that binds, listens or lets a
server create its own listening socket.
"""

from __future__ import annotations

import ast
from pathlib import Path
import socket
import sys

import pytest

ENGINE = Path(__file__).resolve().parents[1] / "engine"
sys.path.insert(0, str(ENGINE))
from edubotics_proc import net  # noqa: E402

NET = ENGINE / "edubotics_proc" / "net.py"
# Every name that binds or listens, or makes a server that binds its own socket, wherever it is reached: socket's
# ``bind``/``listen``; asyncio's servers and endpoints; aiohttp's sites but ``SockSite`` (which takes our socket) and
# ``run_app``; the standard library's socket servers (``socketserver``, ``http.server``, ``wsgiref``,
# ``xmlrpc.server``) and ``multiprocessing.connection.Listener``.
LISTENING = frozenset({
    "bind", "listen",
    "create_server", "create_unix_server", "start_server", "start_unix_server", "create_datagram_endpoint",
    "TCPSite", "UnixSite", "NamedPipeSite", "run_app",
    "TCPServer", "UDPServer", "ThreadingTCPServer", "ThreadingUDPServer", "ForkingTCPServer", "ForkingUDPServer",
    "UnixStreamServer", "UnixDatagramServer", "ThreadingUnixStreamServer", "ThreadingUnixDatagramServer",
    "HTTPServer", "ThreadingHTTPServer", "make_server", "SimpleXMLRPCServer", "DocXMLRPCServer", "Listener",
})


class _RecordingSocket:
    """Stands in for ``socket.socket``: records every call in order."""

    calls: list = []

    def __init__(self, family=-1, kind=-1, *args, **kwargs) -> None:
        _RecordingSocket.calls.append(("socket", family, kind))

    def setsockopt(self, level, option, value) -> None:
        _RecordingSocket.calls.append(("setsockopt", level, option, value))

    def bind(self, address) -> None:
        _RecordingSocket.calls.append(("bind", address))

    def listen(self, backlog=None) -> None:
        _RecordingSocket.calls.append(("listen", backlog))

    def close(self) -> None:
        _RecordingSocket.calls.append(("close",))


def _recorded(monkeypatch, platform: str, host: str = "127.0.0.1", port: int = 0) -> list:
    _RecordingSocket.calls = []
    monkeypatch.setattr(net.sys, "platform", platform)
    monkeypatch.setattr(net.socket, "socket", _RecordingSocket)
    if platform == "win32":
        monkeypatch.setattr(net.socket, "SO_EXCLUSIVEADDRUSE", ~4, raising=False)   # Windows: ~SO_REUSEADDR
    net.listen_exclusive(host, port)
    return list(_RecordingSocket.calls)


@pytest.mark.depsfree
def test_on_windows_exclusive_is_set_before_bind_and_reuse_never(monkeypatch):
    calls = _recorded(monkeypatch, "win32")
    assert calls == [("socket", socket.AF_INET, socket.SOCK_STREAM),
                     ("setsockopt", socket.SOL_SOCKET, ~4, 1),
                     ("bind", ("127.0.0.1", 0)),
                     ("listen", net.BACKLOG)]


@pytest.mark.depsfree
def test_elsewhere_no_option_is_set(monkeypatch):
    for platform in ("linux", "darwin"):
        assert _recorded(monkeypatch, platform, port=4711) == [
            ("socket", socket.AF_INET, socket.SOCK_STREAM), ("bind", ("127.0.0.1", 4711)), ("listen", net.BACKLOG)]


@pytest.mark.depsfree
def test_only_an_ipv4_address_is_taken(monkeypatch):
    for host in ("localhost", "::1", "", "127.0.0.1 ", "evil.example"):
        _RecordingSocket.calls = []
        monkeypatch.setattr(net.socket, "socket", _RecordingSocket)
        with pytest.raises(ValueError):
            net.listen_exclusive(host, 0)
        assert _RecordingSocket.calls == [], host
    assert _recorded(monkeypatch, "linux", host="0.0.0.0")[1] == ("bind", ("0.0.0.0", 0))


@pytest.mark.depsfree
def test_a_failed_bind_closes_the_socket(monkeypatch):
    class Refusing(_RecordingSocket):
        def bind(self, address):
            raise OSError(98, "Address already in use")
    _RecordingSocket.calls = []
    monkeypatch.setattr(net.sys, "platform", "linux")
    monkeypatch.setattr(net.socket, "socket", Refusing)
    with pytest.raises(OSError):
        net.listen_exclusive("127.0.0.1", 4711)
    assert _RecordingSocket.calls[-1] == ("close",)


@pytest.mark.depsfree
def test_the_socket_listens_on_the_loopback_and_is_not_inherited():
    listener = net.listen_exclusive()
    try:
        host, port = listener.getsockname()
        assert host == "127.0.0.1" and port > 0
        assert listener.family == socket.AF_INET and listener.type == socket.SOCK_STREAM
        assert listener.get_inheritable() is False
        client = socket.create_connection(("127.0.0.1", port), timeout=5)
        client.close()
    finally:
        listener.close()


@pytest.mark.depsfree
def test_a_second_bind_of_the_port_fails_also_with_reuseaddr():
    """Real sockets, on every leg (the Windows leg is acceptance 7's: the same account, ``SO_REUSEADDR`` or not)."""
    listener = net.listen_exclusive()
    try:
        port = listener.getsockname()[1]
        for reuse in (False, True):
            other = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                if reuse:
                    other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                with pytest.raises(OSError):
                    other.bind(("127.0.0.1", port))
            finally:
                other.close()
    finally:
        listener.close()


def _literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _signature_bind(node: ast.Attribute) -> bool:
    """``inspect.signature(<callable>).bind(...)``: a call signature's ``bind``, no socket (``entities.py``)."""
    value = node.value
    return (node.attr == "bind" and isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
            and value.func.attr == "signature" and isinstance(value.func.value, ast.Name)
            and value.func.value.id == "inspect")


def listening_forms(tree: ast.AST) -> list[tuple[int, str]]:
    """``(line, name)`` of every reference to a name of ``LISTENING``: an attribute or a name (called, handed on or
    subclassed), an import of it, a ``getattr``/``hasattr`` with its literal name, a literal key of ``__dict__``,
    ``vars()`` or ``sys.modules``. Unseen by construction: a computed name (``getattr(sock, name)``)."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in LISTENING and not _signature_bind(node):
            found.append((node.lineno, node.attr))
        elif isinstance(node, ast.Name) and node.id in LISTENING:
            found.append((node.lineno, node.id))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            found += [(node.lineno, alias.name) for alias in node.names
                      if alias.name.rpartition(".")[2] in LISTENING or (alias.asname or "") in LISTENING]
        elif isinstance(node, ast.Call) and len(node.args) >= 2 and _literal(node.args[1]) in LISTENING:
            found.append((node.lineno, _literal(node.args[1])))
        elif isinstance(node, ast.Subscript) and _literal(node.slice) in LISTENING:
            found.append((node.lineno, _literal(node.slice)))
    return found


@pytest.mark.depsfree
def test_no_engine_module_listens_outside_net():
    found = []
    for path in sorted(ENGINE.rglob("*.py")):
        if path == NET:
            continue
        found += [f"{path.relative_to(ENGINE)}:{line} {name}"
                  for line, name in listening_forms(ast.parse(path.read_text(encoding="utf-8")))]
    assert not found, "a listener is created outside edubotics_proc/net.py::listen_exclusive:\n" + "\n".join(found)


@pytest.mark.depsfree
def test_the_listener_fence_sees_every_form():
    seen = [
        "s.bind(('127.0.0.1', 0))", "s.listen()", "loop.create_server(f, '0.0.0.0', 80)",
        "asyncio.start_server(f, port=1)", "web.TCPSite(runner, '0.0.0.0', 80)", "web.run_app(app)",
        "from aiohttp.web import TCPSite as Site", "import socketserver; socketserver.TCPServer(a, h)",
        "from http.server import HTTPServer", "getattr(s, 'bind')(a)", "f = s.listen", "web.__dict__['TCPSite']",
        "class S(socketserver.ThreadingTCPServer): pass", "from multiprocessing.connection import Listener",
        "loop.create_datagram_endpoint(f)", "wsgiref.simple_server.make_server('', 80, app)",
        "inspect.signature(f).listen()", "signature(f).bind(x)", "x.signature(f).bind(y)",
    ]
    for source in seen:
        assert listening_forms(ast.parse(source)), source
    for source in ("inspect.signature(f).bind(object())", "web.SockSite(runner, sock)",
                   "net.listen_exclusive()", "s.connect(a)", "getattr(s, name)"):
        assert not listening_forms(ast.parse(source)), source
