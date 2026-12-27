# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""CPython's own Windows event loop, unchanged, off Windows: ``asyncio/windows_events.py`` imported over a stand-in for
the three C modules it needs (``_overlapped``, ``_winapi``, ``msvcrt``).

The stand-in is an I/O completion port over ``poll``: an operation is started, stays pending, and completes later out of
``GetQueuedCompletionStatus``, as on Windows. What matters here is ``AcceptEx``: the loop keeps ONE outstanding, a
connection that arrives meanwhile waits in the listen queue, and one its client resets there fails the accept that takes
it with ``ERROR_NETNAME_DELETED`` (64), the error CPython's gh-93821 is about. ``loop_types()`` answers CPython's
``ProactorEventLoop`` and the engine's own ``listening_loop.new_event_loop``, both as Windows makes them; on Windows they
are the real ones.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import importlib.util
import itertools
import os
from pathlib import Path
import select
import socket
import struct
import sys
import threading
import types

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from edubotics_proc import listening_loop  # noqa: E402

NETNAME_DELETED, OPERATION_ABORTED, NOT_A_SOCKET = 64, 995, 10038
_addresses = itertools.count(0x1000)


def _failed(code: int) -> OSError:
    error = OSError(22, f"[WinError {code}] emulated")
    error.winerror = code
    return error


class _Port:
    """A completion port: the operations started on its sockets, and the finished ones nobody has read."""

    def __init__(self) -> None:
        self.pending: list = []
        self.finished: list = []


_port_of: dict[int, _Port] = {}              # a socket's descriptor -> the port it was last associated with


class _Overlapped:
    def __init__(self, event) -> None:
        self.address = next(_addresses)
        self.pending = False
        self._value, self._error = None, None

    def _start(self, fd: int, events: int, attempt) -> None:
        self.fd, self.events, self._attempt, self.pending = fd, events, attempt, True
        if fd not in _port_of:                                # closed before the operation starts
            raise _failed(NOT_A_SOCKET)
        self._port = _port_of[fd]
        self._port.pending.append(self)

    def _finish(self, value=None, error=None) -> None:
        self._value, self._error, self.pending = value, error, False
        self._port.pending.remove(self)
        self._port.finished.append((0, 0, 0, self.address))

    def try_again(self) -> None:
        try:
            value = self._attempt()
        except (BlockingIOError, InterruptedError):
            return
        except ConnectionRefusedError as error:
            error.winerror = 1225
            self._finish(error=error)
        except OSError:                                       # its peer is gone
            self._finish(error=_failed(NETNAME_DELETED))
        else:
            self._finish(value)

    def getresult(self, wait=False):
        if self._error is not None:
            raise self._error
        return self._value

    def cancel(self) -> None:
        if self.pending:
            self._finish(error=_failed(OPERATION_ABORTED))

    # the operations ``IocpProactor`` starts
    def AcceptEx(self, listener: int, accepted: int) -> None:  # noqa: N802
        def attempt():
            with _borrowed(listener) as queue:
                taken, _ = queue.accept()
            with taken:
                taken.setblocking(False)
                taken.getpeername()                           # refused for one reset while it waited in the queue
                if taken.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR):              # Linux says it here
                    raise ConnectionResetError
                os.dup2(taken.fileno(), accepted, inheritable=False)
            return 0
        self._start(listener, select.POLLIN, attempt)

    def WSARecv(self, fd: int, size: int, flags=0) -> None:  # noqa: N802
        self._start(fd, select.POLLIN, lambda: _call(fd, "recv", size))

    def WSARecvInto(self, fd: int, buffer, flags=0) -> None:  # noqa: N802
        self._start(fd, select.POLLIN, lambda: _call(fd, "recv_into", buffer))

    def WSASend(self, fd: int, data, flags=0) -> None:  # noqa: N802
        left = [memoryview(bytes(data))]

        def attempt():                                        # it completes once the system has taken all of it
            while left[0]:
                left[0] = left[0][_call(fd, "send", left[0]):]
            return len(data)
        self._start(fd, select.POLLOUT, attempt)

    def TransmitFile(self, fd, file, low, high, count, per_send, flags) -> None:  # noqa: N802
        self.WSASend(fd, os.pread(file, count, low + (high << 32)))

    def ConnectEx(self, fd: int, address) -> None:  # noqa: N802
        with contextlib.suppress(BlockingIOError):
            _call(fd, "connect", address)

        def attempt():
            code = _call(fd, "getsockopt", socket.SOL_SOCKET, socket.SO_ERROR)
            if code:
                raise ConnectionRefusedError(code, os.strerror(code))
        self._start(fd, select.POLLOUT, attempt)


@contextlib.contextmanager
def _borrowed(fd: int):
    """``fd`` as a socket object that does not own it."""
    sock = socket.socket(fileno=fd)
    try:
        yield sock
    finally:
        sock.detach()


def _call(fd: int, method: str, *args):
    with _borrowed(fd) as sock:
        return getattr(sock, method)(*args)


def _create_port(handle, existing, key, threads):
    if existing:
        _port_of[handle] = existing
        return existing
    return _Port()


def _next_completion(port: _Port, ms: int):
    if not port.finished:
        poll = select.poll()
        wanted: dict[int, int] = {}
        for operation in port.pending:
            wanted[operation.fd] = wanted.get(operation.fd, 0) | operation.events
        for fd, events in wanted.items():
            poll.register(fd, events)
        ready = dict(poll.poll(None if ms == 0xFFFFFFFF else ms))
        for operation in list(port.pending):
            seen = ready.get(operation.fd, 0)
            if seen & select.POLLNVAL:                        # its socket was closed under it
                operation._finish(error=_failed(OPERATION_ABORTED))
            elif seen & (operation.events | select.POLLHUP | select.POLLERR):
                operation.try_again()
    return port.finished.pop(0) if port.finished else None


class _Anything(types.ModuleType):
    """A module whose every other name is a number (flags and codes of what the servers never use)."""

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)
        return 0


def _modules() -> dict:
    overlapped, winapi, msvcrt = _Anything("_overlapped"), _Anything("_winapi"), _Anything("msvcrt")
    overlapped.__dict__.update(
        Overlapped=_Overlapped, INVALID_HANDLE_VALUE=-1, ERROR_NETNAME_DELETED=NETNAME_DELETED,
        ERROR_OPERATION_ABORTED=OPERATION_ABORTED, ERROR_IO_PENDING=997, ERROR_PORT_UNREACHABLE=1234,
        CreateIoCompletionPort=_create_port, GetQueuedCompletionStatus=_next_completion,
        BindLocal=lambda fd, family: None,
        SO_UPDATE_ACCEPT_CONTEXT=socket.SO_KEEPALIVE, SO_UPDATE_CONNECT_CONTEXT=socket.SO_KEEPALIVE)   # harmless ones
    winapi.__dict__.update(NULL=0, INFINITE=0xFFFFFFFF, CloseHandle=lambda handle: None)
    msvcrt.__dict__.update(get_osfhandle=lambda fd: fd)
    return {"_overlapped": overlapped, "_winapi": winapi, "msvcrt": msvcrt}


class _Accepted(socket.socket):
    """The socket of an accepted connection. This system answers these two with an error once the peer has reset the
    connection. Windows does not: on the proof's leg (run 51045558720, Windows Server 2025) a connection that was reset
    after its accept passed both in both servers, when any error of them still ended the listener. So they are quiet here
    too. An error Windows answers for another reason cannot be known here: a test puts it in itself
    (``test_listening_loop.py::_fail_once``). ``shutdown`` is NOT quiet: Windows may refuse it after a reset (CPython
    gh-160429), and this system does so every time."""

    def getpeername(self):
        with contextlib.suppress(OSError):
            return super().getpeername()
        return ("127.0.0.1", 0)

    def setsockopt(self, *args) -> None:
        with contextlib.suppress(OSError):
            super().setsockopt(*args)


def _accept_socket(self, family) -> socket.socket:
    sock = _Accepted(family)
    sock.settimeout(0)
    return sock


def loop_types() -> tuple:
    """``(CPython's ProactorEventLoop, listening_loop.new_event_loop as Windows makes it)``."""
    if sys.platform == "win32":
        return asyncio.ProactorEventLoop, listening_loop.new_event_loop
    windows_asyncio = types.ModuleType("asyncio")
    platform = sys.platform
    before = {name: sys.modules.pop(name, None)
              for name in (*_modules(), "asyncio.windows_events", "asyncio.windows_utils")}
    try:
        sys.modules.update(_modules())
        sys.platform = "win32"
        windows_events = importlib.import_module("asyncio.windows_events")
        windows_events.IocpProactor._get_accept_socket = _accept_socket
        windows_asyncio.__dict__.update(vars(asyncio), ProactorEventLoop=windows_events.ProactorEventLoop,
                                        IocpProactor=windows_events.IocpProactor)
        sys.modules["asyncio"] = windows_asyncio
        quiet = types.ModuleType("socket")                    # what the engine's own accepted sockets are made of here
        quiet.__dict__.update(vars(socket), socket=_Accepted)
        sys.modules["socket"] = quiet
        ours = importlib.util.module_from_spec(listening_loop.__spec__)
        listening_loop.__spec__.loader.exec_module(ours)
    finally:
        sys.platform = platform
        sys.modules["asyncio"], sys.modules["socket"] = asyncio, socket
        for name, module in before.items():
            sys.modules.pop(name, None)
            if module is not None:
                sys.modules[name] = module
    return windows_events.ProactorEventLoop, ours.new_event_loop


def reset_in_the_queue(call_in_loop, port: int, resets: int = 1, first_too: bool = False) -> socket.socket:
    """CPython's ``test_accept_connection_reset``: connections reach ``port`` while its loop is busy. The pending accept
    takes the first (answered here), ``resets`` more wait in the listen queue and are reset there; with ``first_too``
    the first is reset as well, after Windows accepted it and before the loop heard of it."""
    busy, done = threading.Event(), threading.Event()
    call_in_loop(lambda: (busy.set(), done.wait(10)))
    try:
        assert busy.wait(10)
        first, *waiting = [socket.create_connection(("127.0.0.1", port), timeout=10) for _ in range(resets + 1)]
        for leaving in [*waiting, first] if first_too else waiting:
            linger = struct.pack("HH", 1, 0) if sys.platform == "win32" else struct.pack("ii", 1, 0)
            leaving.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
            leaving.close()                                   # with an RST
    finally:
        done.set()
    return first
