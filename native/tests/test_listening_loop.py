# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A listener outlives the clients that leave before they are accepted (spec C, C4-07; CPython gh-93821).

On Windows, asyncio of the pinned Python closes the LISTENING socket when one client resets its connection while it waits
in the listen queue: a few bare connects of any account of the PC then end the station, or the robot tier's own server,
for good. The tests are upstream's ``test_accept_connection_reset`` against both real servers. On Windows they run on the
real completion port; elsewhere CPython's own Windows loop runs unchanged over an emulated one
(``tools/emulated_iocp.py``). ``test_the_pinned_python_still_needs_it`` holds the condition under which
``listening_loop.py`` goes again.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import errno
import gc
from pathlib import Path
import secrets
import socket
import sys
import threading
import warnings

import pytest

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent / "engine"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(HERE / "tools"))
from edubotics_proc import listening_loop, net  # noqa: E402
import emulated_iocp  # noqa: E402
from test_front_local_zone import ANSWER_S, INDEX, Answer, RunningFront, exchange  # noqa: E402
from test_front_no_token_in_logs import station_log  # noqa: E402,F401  (a fixture)

pytestmark = pytest.mark.stack

BURST = 60               # connections reset in one listen queue (asyncio's backlog is 100)


@pytest.fixture(scope="module")
def loops():
    """CPython's Windows loop and the engine's, real on Windows, over an emulated completion port elsewhere."""
    return emulated_iocp.loop_types()


def _answers(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=ANSWER_S).close()
    except OSError:
        return False
    return True


@contextlib.contextmanager
def _bare_server(loop, listener):
    """An asyncio server on ``loop`` in a thread of its own: its port, and the errors the loop reported."""
    reported: list = []
    loop.set_exception_handler(lambda loop, context: reported.append(context))
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()

    async def serve():
        return await asyncio.start_server(lambda reader, writer: writer.close(), sock=listener)
    server = asyncio.run_coroutine_threadsafe(serve(), loop).result(ANSWER_S)
    try:
        yield listener.getsockname()[1], reported
    finally:
        loop.call_soon_threadsafe(server.close)
        asyncio.run_coroutine_threadsafe(asyncio.sleep(0.05), loop).result(ANSWER_S)
        loop.call_soon_threadsafe(loop.stop)
        thread.join(ANSWER_S)
        loop.close()


def test_the_pinned_python_still_needs_it(loops):
    """The condition for ``listening_loop.py`` to go again: this fails once the pinned Python carries gh-93821 (merged
    2026-11-04 into 3.16, 3.15 and 3.14, never into 3.13). Then delete the module, its uses and this file."""
    cpythons, _ = loops
    loop = cpythons()
    with _bare_server(loop, net.listen_exclusive()) as (port, reported):
        assert _answers(port)
        with emulated_iocp.reset_in_the_queue(loop.call_soon_threadsafe, port):
            asyncio.run_coroutine_threadsafe(asyncio.sleep(0.3), loop).result(ANSWER_S)
            assert not _answers(port), "this Python keeps the listener by itself: listening_loop.py is not needed"
    assert any(context["message"] == "Accept failed on a socket" for context in reported)


@pytest.mark.parametrize("first_too", [False, True])
def test_our_loop_keeps_accepting_quietly_and_leaks_nothing(loops, first_too):
    """The queue's reset connections cost nothing: the next one is accepted, no error is reported, and the socket made
    for a failed accept is closed there, not when the garbage collector finds it."""
    _, ours = loops
    loop = ours()
    gc.collect()
    with warnings.catch_warnings(record=True) as warned, \
            _bare_server(loop, net.listen_exclusive()) as (port, reported):
        warnings.simplefilter("always")
        for resets in (1, 1, BURST):
            with emulated_iocp.reset_in_the_queue(loop.call_soon_threadsafe, port, resets, first_too):
                assert _answers(port)
        gc.collect()
        said = [context["message"] for context in reported]   # a transport may stumble over its own connection's reset
        assert [message for message in said if not message.startswith("Exception in callback")] == []
        assert [str(warning.message) for warning in warned if warning.category is ResourceWarning] == []


@pytest.mark.parametrize("error, goes_on", [(ConnectionResetError(), True), (ConnectionAbortedError(), True),
                                            (OSError(errno.ENOBUFS, "no buffers"), False)])
def test_only_a_client_that_left_is_passed_over(loops, error, goes_on):
    """An accept that failed for another reason ends the server and is reported, as asyncio does it: tried again it
    could fail for ever."""
    _, ours = loops
    loop, listener = ours(), net.listen_exclusive()
    register = loop._proactor._register

    def failed(*completed):
        raise error
    loop._proactor._register = lambda ov, obj, callback: register(ov, obj, failed if obj is listener else callback)
    with _bare_server(loop, listener) as (port, reported):
        loop._proactor._register = register
        assert _answers(port)                                 # taken by the accept that fails
        asyncio.run_coroutine_threadsafe(asyncio.sleep(0.05), loop).result(ANSWER_S)
        assert _answers(port) is goes_on
        assert [context["message"] for context in reported] == ([] if goes_on else ["Accept failed on a socket"])


@pytest.mark.parametrize("first_too", [False, True])
def test_the_station_outlives_a_reset_in_its_queue(tmp_path, loops, monkeypatch, station_log, first_too):  # noqa: F811
    """Two bare connects without a cookie, one of them reset or both: the page is still served, the account's port is
    still held and no failed accept is logged."""
    monkeypatch.setattr(listening_loop, "new_event_loop", loops[1])
    lines, _ = station_log
    with RunningFront(tmp_path) as front:
        assert front.ask("/").body == INDEX
        for resets in (1, BURST):
            with emulated_iocp.reset_in_the_queue(front.loop.call_soon_threadsafe, front.port, resets, first_too):
                assert front.ask("/").body == INDEX
        with pytest.raises(OSError):
            net.listen_exclusive(port=front.port)
    assert not [line for line in lines if "windows_events.py" in line], lines


@pytest.mark.parametrize("first_too", [False, True])
def test_the_robot_tier_outlives_a_reset_in_its_queue(loops, monkeypatch, first_too):
    """The internal HTTP server's own loop, the same connects from any account of the PC."""
    from edubotics_robot import internal_http

    monkeypatch.setattr(listening_loop, "new_event_loop", loops[1])
    secret = secrets.token_urlsafe(32)
    server = internal_http.InternalServer(secret, bus_of=lambda: None)
    port = server.start()
    asked = f"GET /rosbridge HTTP/1.1\r\nHost: x\r\nConnection: close\r\n{internal_http.HEADER}: {secret}\r\n\r\n"
    try:
        assert Answer(exchange(port, asked.encode())).status == 503
        with emulated_iocp.reset_in_the_queue(server.loop.call_soon_threadsafe, port, 1, first_too):
            assert Answer(exchange(port, asked.encode())).status == 503
    finally:
        server.stop()


def test_every_listening_loop_of_the_engine_is_this_one():
    """Every module of ``native/engine`` that makes an event loop makes it with ``listening_loop.new_event_loop``."""
    others = []
    for path in sorted(ENGINE.rglob("*.py")):
        if path == ENGINE / "edubotics_proc" / "listening_loop.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                called = ast.unparse(node.func)
                given = {keyword.arg: ast.unparse(keyword.value) for keyword in node.keywords}
                if called in ("asyncio.run", "asyncio.Runner"):
                    if given.get("loop_factory") != "listening_loop.new_event_loop":
                        others.append(f"{path.relative_to(ENGINE)}:{node.lineno} {called}")
                elif called.startswith("asyncio.") and called.endswith("EventLoop") or called == "asyncio.new_event_loop":
                    others.append(f"{path.relative_to(ENGINE)}:{node.lineno} {called}")
    assert not others, others
