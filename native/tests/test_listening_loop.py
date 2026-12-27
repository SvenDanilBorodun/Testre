# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A listener outlives whatever happens to one connection, a connection that ends is closed at once, and a process
outlives its listener's end by seconds only (spec C, C4-07; CPython gh-93821, gh-109564, gh-160429, gh-163645).

On Windows, asyncio closes the LISTENING socket when one accept fails: in the pinned Python for a client that resets its
connection while it waits in the listen queue, which any account of the PC can do, and in every Python for each other
error of one connection. The reset is upstream's ``test_accept_connection_reset``, against both real servers; the other
errors are put into the accept where Windows may answer them (``_fail_once``). On Windows the tests run on the real
completion port; elsewhere CPython's own Windows loop runs unchanged over an emulated one (``tools/emulated_iocp.py``).
``test_asyncios_own_loop_still_loses_its_listener`` holds the condition under which ``listening_loop.py`` goes again.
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
import time
import types
import warnings

import pytest

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent / "engine"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(HERE / "tools"))
from station_rig import NoChildren  # noqa: E402
from edubotics_proc import listening_loop, net  # noqa: E402
import emulated_iocp  # noqa: E402
from test_front_local_zone import ANSWER_S, INDEX, Answer, RunningFront, exchange, write_web  # noqa: E402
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


def _connects_until(failed: threading.Event, port: int) -> None:
    """An accept comes with a connection, and none with one to a listener that is already gone."""
    end = time.monotonic() + ANSWER_S
    while not failed.wait(0.02):
        assert time.monotonic() < end, "no connection came to the accept that was to fail"
        _answers(port)


def _end_the_listener(loop, port: int, what: str) -> None:
    """The accept that follows a connection fails as ``what`` of ``OF_THE_LISTENER``. That may be the one after the last
    connection already, when the loop had not begun it: then the listener is gone before another one comes."""
    _connects_until(_fail_once(loop, *OF_THE_LISTENER[what]), port)


def _windows_error(code: int) -> OSError:
    error = OSError(errno.EINVAL, f"error {code}", None, code)
    if sys.platform != "win32":
        error.winerror = code
    return error


# What may happen to ONE connection: where in the accept, and what Windows answers there. Each time a new error: one kept
# here would keep its last traceback, and through it that test's loop and every socket it left open.
OF_ONE_CONNECTION = {
    "reset in the queue": ("completion", lambda: _windows_error(64)),
    "aborted by this PC": ("completion", lambda: _windows_error(1236)),
    "timed out": ("completion", lambda: _windows_error(121)),
    "no buffers": ("completion", lambda: _windows_error(10055)),
    "refused by the accept context": ("setsockopt", lambda: _windows_error(10057)),
    "without a peer": ("getpeername", lambda: _windows_error(10057)),
    "reset as the accept starts": ("start", lambda: ConnectionResetError(errno.ECONNRESET, "reset"))}
OF_THE_LISTENER = {"no socket for the next one": ("socket", lambda: _windows_error(10024)),
                   "no accept can start": ("start", lambda: _windows_error(10055))}


def _fail_once(loop, where: str, error) -> threading.Event:
    """The accept that ``loop`` starts next fails ``where`` it says with what ``error()`` makes, once; the event says that it did.
    The one that is pending already takes one more connection."""
    done, proactor, listeners = threading.Event(), loop._proactor, list(loop._accept_futures)

    def fail(*args):
        done.set()
        raise error()
    if where == "completion":
        register = proactor._register

        def registered(ov, obj, callback):
            if getattr(obj, "fileno", int)() not in listeners:
                return register(ov, obj, callback)
            proactor._register = register
            failed = types.SimpleNamespace(getresult=fail)
            return register(ov, obj, lambda transferred, key, ov: callback(transferred, key, failed))
        proactor._register = registered
    elif where == "start":
        overlapped = type(proactor).accept.__globals__["_overlapped"]
        real = overlapped.Overlapped

        class CannotStart:
            def __init__(self, event) -> None:
                self._real = real(event)

            def __getattr__(self, name):
                return getattr(self._real, name)

            def AcceptEx(self, *args) -> None:  # noqa: N802
                overlapped.Overlapped = real
                fail()
        overlapped.Overlapped = CannotStart
    else:
        made = proactor._get_accept_socket

        def accept_socket(family):
            proactor._get_accept_socket = made
            if where == "socket":
                fail()
            with made(family) as plain:
                kind = type(plain)
            sock = type("Failing", (kind,), {where: fail})(family)
            sock.settimeout(0)
            return sock
        proactor._get_accept_socket = accept_socket
    return done


def _outlives(loop, where: str, error) -> tuple:
    """Whether a bare server on ``loop`` still answers after one such accept, and what the loop reported."""
    with _bare_server(loop, net.listen_exclusive()) as (port, reported):
        assert _answers(port)
        _connects_until(_fail_once(loop, where, error), port)
        asyncio.run_coroutine_threadsafe(asyncio.sleep(0.02), loop).result(ANSWER_S)     # what follows from it is done
        return _answers(port), [context["message"] for context in reported]


def test_asyncios_own_loop_still_loses_its_listener(loops):
    """The condition for ``listening_loop.py`` to go again: a pinned Python whose own loop outlives EVERY error of one
    connection. The reset in the queue alone is not enough: gh-93821 (merged 2026-11-04 into 3.16, 3.15 and 3.14, never
    into 3.13) cures that one, and CPython keeps the end of the listener for the others. When this fails, delete the
    module, its uses and what this file tests of it."""
    cpythons, _ = loops
    loses = [what for what, (where, error) in OF_ONE_CONNECTION.items() if not _outlives(cpythons(), where, error)[0]]
    assert loses, "asyncio's own loop keeps its listener by itself: listening_loop.py is not needed any more"


@pytest.mark.parametrize("what", OF_ONE_CONNECTION)
def test_an_error_of_one_connection_costs_that_connection(loops, what):
    """As libuv does it: whatever the system says about one connection, the next one is accepted. A client that left is
    nobody's error; everything else is reported."""
    alive, reported = _outlives(loops[1](), *OF_ONE_CONNECTION[what])
    assert alive
    assert reported == ([] if "reset" in what else ["A connection was lost while it was accepted"])


@pytest.mark.parametrize("what", OF_THE_LISTENER)
def test_a_listener_that_cannot_accept_any_more_ends(loops, what):
    """Where no socket can be made or no accept can start, no next connection will come either: it ends, and says so."""
    alive, reported = _outlives(loops[1](), *OF_THE_LISTENER[what])
    assert not alive and reported == ["Accept failed on a socket"]


def test_a_closed_listener_is_no_lost_connection(loops):
    """Whoever closes the listener aborts the accept that waits on it (Windows: 995). No connection was lost, so nothing is
    reported: seen on the proof's Windows leg as an error with a traceback in the log of a tier that ended itself."""
    loop, listener = loops[1](), net.listen_exclusive()
    with _bare_server(loop, listener) as (port, reported):
        assert _answers(port)
        asyncio.run_coroutine_threadsafe(asyncio.sleep(0.1), loop).result(ANSWER_S)      # the next accept is pending
        loop.call_soon_threadsafe(listener.close)
        asyncio.run_coroutine_threadsafe(asyncio.sleep(0.3), loop).result(ANSWER_S)
        assert not _answers(port) and [context["message"] for context in reported] == []


def test_accepts_that_fail_at_once_do_not_spin(loops):
    """A network stack that refuses every accept at once: tried again after 10 ms, then twice as long each time up to
    50 ms, and the first one that works starts anew."""
    loop, listener, tried = loops[1](), net.listen_exclusive(), []
    register = loop._proactor._register

    def refused(ov, obj, callback):
        future = register(ov, obj, callback)
        if obj is listener:
            tried.append(time.monotonic())
            future.cancel()
            future = loop.create_future()
            future.set_exception(_windows_error(10050))
        return future
    loop._proactor._register = refused
    with _bare_server(loop, listener) as (port, reported):
        time.sleep(1.0)
        loop._proactor._register = register
        assert 8 <= len(tried) <= 24, len(tried)       # 21 on time; fewer where a timer is late (Windows: 16 ms)
        assert _answers(port) and len(reported) == len(tried)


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
        assert [(context["message"], context.get("exception")) for context in reported] == []
        assert [str(warning.message) for warning in warned if warning.category is ResourceWarning] == []


# What the last ``shutdown`` of a connection may answer, and whether it is somebody's error.
AT_THE_END = {"reset": (errno.ECONNRESET, False), "aborted": (errno.ECONNABORTED, False),
              "not connected": (errno.ENOTCONN, False), "anything else": (errno.ENETDOWN, True)}


@pytest.mark.parametrize("what", AT_THE_END)
def test_a_refused_shutdown_is_only_heard_when_it_is_an_error(loops, monkeypatch, what):
    """The fault is put in below the engine's own socket, once for every answer of Windows. Where the other end is gone the
    connection is closed at once, its server lets go of it and nobody hears of it; any other answer stays an error."""
    code, is_heard = AT_THE_END[what]
    loop, reported, shut = loops[1](), [], []
    loop.set_exception_handler(lambda loop, context: reported.append(context))

    def refused(self, how) -> None:
        shut.append(how)
        raise OSError(code, what)                             # Python makes the kind of it, as for the system's own

    async def lose_one() -> int:
        writers = loop.create_future()
        server = await asyncio.start_server(lambda reader, writer: writers.set_result(writer), sock=net.listen_exclusive())
        with socket.create_connection(server.sockets[0].getsockname(), timeout=ANSWER_S):
            writer = await asyncio.wait_for(writers, ANSWER_S)
            monkeypatch.setattr(socket.socket, "shutdown", refused)
            writer.close()
            await asyncio.sleep(0.05)
            monkeypatch.undo()
        server.close()
        if not is_heard:
            await asyncio.wait_for(server.wait_closed(), ANSWER_S)
        await asyncio.sleep(0.05)
        return writer.get_extra_info("socket").fileno()
    try:
        still_open = loop.run_until_complete(lose_one()) != -1
    finally:
        loop.close()
    assert shut == [socket.SHUT_RDWR], "the fault was never put in"
    assert len(reported) == is_heard and (is_heard or not still_open)


def test_a_peer_that_ends_and_then_resets_is_closed_at_once(loops, monkeypatch):
    """CPython's recipe (its PR 160909), with real sockets: an answer the client never reads, the client's end, then its
    reset. Windows refuses the ``shutdown`` then, every time (WinError 10054: 200 of 200 in run 51777760321)."""
    loop, refused, reported = loops[1](), [], []
    loop.set_exception_handler(lambda loop, context: reported.append(context["message"]))
    real = socket.socket.shutdown                             # below the engine's own socket

    def told(self, how) -> None:
        try:
            real(self, how)
        except OSError as error:
            refused.append(error)
            raise

    async def serve(writers, reader, writer) -> None:
        writer.write(b"x" * 1000)
        await reader.read()                                   # until the client's end
        await asyncio.sleep(0.05)                             # its reset is here by now
        monkeypatch.setattr(socket.socket, "shutdown", told)
        writer.close()
        await asyncio.sleep(0.05)
        monkeypatch.undo()
        writers.set_result(writer)

    async def lose_one() -> int:
        writers = loop.create_future()
        server = await asyncio.start_server(lambda *both: serve(writers, *both), sock=net.listen_exclusive())
        with socket.create_connection(server.sockets[0].getsockname(), timeout=ANSWER_S) as client:
            await asyncio.sleep(0.05)
            client.shutdown(socket.SHUT_WR)
            await asyncio.sleep(0.01)
        writer = await asyncio.wait_for(writers, ANSWER_S)
        server.close()
        await asyncio.wait_for(server.wait_closed(), ANSWER_S)
        await asyncio.sleep(0.05)
        return writer.get_extra_info("socket").fileno()
    try:
        assert loop.run_until_complete(lose_one()) == -1, "its socket is still open"
    finally:
        loop.close()
    assert len(refused) == 1, "this system does not refuse it any more: is the engine's own socket still needed?"
    assert reported == []


@pytest.mark.parametrize("tier_is", ["quiet", "late"])
def test_a_front_that_lets_go_of_its_hop_leaves_nothing_at_the_tier(loops, monkeypatch, record_property, tier_is):
    """The hop of a camera's stream, as ``proxy.py::Hops`` makes it: when the page leaves, the front ends the connection and
    closes it right behind, with bytes unread. A tier whose camera is quiet, or that looks only 15 ms later, may find the
    end and the reset together. Whether Windows refuses a ``shutdown`` here is counted, not asked for; nothing stays open
    and nobody hears of it either way."""
    import aiohttp
    from aiohttp import web

    tier, front, reported, kept, refused = loops[1](), loops[1](), [], [], []
    tier.set_exception_handler(lambda loop, context: reported.append((context["message"], context.get("exception"))))
    make, shutdown = tier._proactor._get_accept_socket, socket.socket.shutdown

    def accept_socket(family):
        kept.append(make(family))                             # held here: no collector closes one
        return kept[-1]

    def told(self, how) -> None:
        try:
            shutdown(self, how)
        except OSError as error:
            refused.append((threading.current_thread().name, error.errno))
            raise
    tier._proactor._get_accept_socket = accept_socket
    monkeypatch.setattr(socket.socket, "shutdown", told)

    async def handle(request):
        stream = web.StreamResponse()
        stream.force_close()
        await stream.prepare(request)
        for _ in range(3 if tier_is == "quiet" else 10_000):
            await stream.write(b"x" * 200_000)
            await asyncio.sleep(0.002)
        await asyncio.sleep(ANSWER_S)

    def look_late() -> None:
        time.sleep(0.015)
        tier.call_later(0.005, look_late)

    async def serve(listener):
        runner = web.ServerRunner(web.Server(handle, access_log=None, handler_cancellation=True), handle_signals=False)
        await runner.setup()
        await web.SockSite(runner, listener).start()
        if tier_is == "late":
            tier.call_soon(look_late)
        return runner

    async def let_go(port: int) -> None:
        async def hop(session) -> None:
            async with session.get(f"http://127.0.0.1:{port}/") as answer:
                await answer.content.readany()
                left.set()
                await asyncio.sleep(ANSWER_S)                 # nobody reads what comes
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(force_close=True, limit=0)) as session:
            for number in range(20):
                left = asyncio.Event()
                task = asyncio.ensure_future(hop(session))
                await asyncio.wait_for(left.wait(), ANSWER_S)
                await asyncio.sleep(0.01 + number / 1000)
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    threads = [threading.Thread(target=loop.run_forever, name=name, daemon=True) for loop, name in ((tier, "tier"), (front, "front"))]
    for thread in threads:
        thread.start()
    try:
        listener = net.listen_exclusive()
        runner = asyncio.run_coroutine_threadsafe(serve(listener), tier).result(ANSWER_S)
        asyncio.run_coroutine_threadsafe(let_go(listener.getsockname()[1]), front).result(60)
        end = time.monotonic() + ANSWER_S
        while len(still := [sock for sock in kept if sock.fileno() != -1]) > 1 and time.monotonic() < end:
            time.sleep(0.02)
        assert len(kept) > 20 and len(still) == 1, "open beside the one that waits for the next connection"
        asyncio.run_coroutine_threadsafe(runner.cleanup(), tier).result(60)
    finally:
        for loop, thread in zip((tier, front), threads):
            asyncio.run_coroutine_threadsafe(asyncio.sleep(0.05), loop).result(ANSWER_S)
            loop.call_soon_threadsafe(loop.stop)
            thread.join(ANSWER_S)
            loop.close()
    record_property("shutdowns refused", f"{len(refused)}: {sorted(set(refused))}")
    assert reported == []


def test_a_connection_accepted_as_its_server_closes_is_closed_too(loops):
    """The server closes between an accept and its transport, as at every end of a station somebody is just asking.
    Python 3.13 breaks off there: an ``AssertionError`` in the log, and the client waits for an answer until the process
    is gone."""
    loop, reported, made, begun = loops[1](), [], [], []
    loop.set_exception_handler(lambda loop, context: reported.append(context))

    class Protocol(asyncio.Protocol):
        def __init__(self) -> None:
            made.append(self)

        def connection_made(self, transport) -> None:
            begun.append(transport)

    async def close_in_between(client) -> bytes:
        listener = net.listen_exclusive()
        server = await loop.create_server(Protocol, sock=listener)
        await asyncio.sleep(0.05)                             # the first accept is pending
        (accept,), end = loop._accept_futures.values(), time.monotonic() + ANSWER_S
        client.connect(listener.getsockname())
        while not accept.done():
            assert time.monotonic() < end, "nothing was accepted"
            await asyncio.sleep(0)
        assert not made, "its transport is made already"
        server.close()
        client.setblocking(False)
        try:
            return await asyncio.wait_for(loop.sock_recv(client, 1), ANSWER_S)
        except ConnectionError:
            return b""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
            assert loop.run_until_complete(close_in_between(client)) == b""
    finally:
        loop.close()
    assert len(made) == 1 and not begun, "the server did not close in between"
    assert [(context["message"], context.get("exception")) for context in reported] == []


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


@pytest.mark.parametrize("what", OF_ONE_CONNECTION)
def test_the_station_outlives_every_error_of_one_connection(tmp_path, loops, monkeypatch, station_log, what):  # noqa: F811
    """The checker's attack: one such error, once, and the page was refused for good."""
    monkeypatch.setattr(listening_loop, "new_event_loop", loops[1])
    lines, _ = station_log
    with RunningFront(tmp_path) as front:
        _connects_until(_fail_once(front.loop, *OF_ONE_CONNECTION[what]), front.port)
        assert front.ask("/").body == INDEX
    lost = [line for line in lines if "listening_loop.py" in line or "test_listening_loop.py" in line]
    assert len(lost) == (0 if "reset" in what else 1), lines
    number = getattr(OF_ONE_CONNECTION[what][1](), "winerror", None)
    assert all(line.startswith("[ERROR] [edubotics_station]: asyncio: ") and f"OSError {number} at" in line
               for line in lost), lost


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


def test_a_station_whose_listener_ended_ends_itself(tmp_path, loops, station_log):  # noqa: F811
    """It said ``ready`` and nobody can reach it: exit code 5 and one line, so that the host starts it again. A listener
    that only lost a connection is none of this."""
    from edubotics_proc import channel
    from edubotics_station import __main__ as station
    from edubotics_station.front import Front

    made, codes = [], []

    def factory():
        made.append(loops[1]())
        return made[-1]
    host, end = channel.pair()
    front, children = Front(write_web(tmp_path), "k" * 43), NoChildren()
    running = threading.Thread(daemon=True, target=lambda: codes.append(asyncio.run(station._run(
        channel.Channel(end._connection), front, "S-1", tmp_path / "settings.json", children, children),
        loop_factory=factory)))
    running.start()
    port = host.receive(ANSWER_S)["port"]
    assert host.receive(ANSWER_S) == {"event": "ready"}
    _connects_until(_fail_once(made[0], *OF_ONE_CONNECTION["timed out"]), port)
    time.sleep(1.5)
    assert running.is_alive() and _answers(port)
    _end_the_listener(made[0], port, "no socket for the next one")
    running.join(ANSWER_S)
    assert not running.is_alive(), "it still says ready"
    assert codes == [station.EXIT_NOT_REACHABLE] == [5]
    assert children.told == ["start", "arm", ("leave", False)], (
        "nobody can stop the robot from the page any more: the station does, and is gone in time however that hangs")
    said = [line for line in station_log[0] if line.startswith("[ERROR] [edubotics_station]: the listener")]
    assert len(said) == 1, station_log[0]
    host.close()


def test_a_robot_tier_nobody_can_reach_is_told_so(loops, monkeypatch):
    """The internal server's half: once its listener ended it says so and asks for the tier's end, again until there is
    a tier to end; its own stop is no such end."""
    from edubotics_robot import internal_http

    monkeypatch.setattr(listening_loop, "new_event_loop", loops[1])
    asked: list = []

    def end_tier() -> bool:
        asked.append(time.monotonic())
        return len(asked) > 1
    stopped = internal_http.InternalServer("a" * 43, bus_of=lambda: None, end_tier=end_tier)
    with monkeypatch.context() as watching:
        watching.setattr(listening_loop, "WATCH_S", 0)        # its stop closes the listener too, and may take a while
        stopped.start()
        stopped.stop()
    assert not asked
    server = internal_http.InternalServer("a" * 43, bus_of=lambda: None, end_tier=end_tier)
    port = server.start()
    try:
        assert not server.not_reachable
        _end_the_listener(server.loop, port, "no accept can start")
        end = time.monotonic() + ANSWER_S
        while len(asked) < 2 and time.monotonic() < end:
            time.sleep(0.02)
        time.sleep(1.2)
        assert len(asked) == 2 and server.not_reachable and not stopped.not_reachable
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
