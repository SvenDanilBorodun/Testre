# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""S4's spike-only pipe adapter: a socket-shaped object over named pipes (spec B, B05; appendix proofs
§3.3 S4).

CPython's Windows ``_socket`` has no ``AF_UNIX``. ``install()`` gives the ``socket`` module one, and
``socket.socket(AF_UNIX, SOCK_STREAM)`` / ``socket.socketpair(AF_UNIX, …)`` then return a ``PipeSocket``:
exactly the subset the code RPC and its tests use — ``bind`` / ``listen`` / ``accept`` / ``connect``,
``recv`` / ``recv_into`` / ``send`` / ``sendall`` under ``settimeout`` (a timeout raises ``socket.timeout``;
``sendall``'s timeout bounds the whole call, as CPython's), ``shutdown`` (it wakes a reader blocked in
another thread, which then reads end of file), ``close``. ``bind`` leaves a marker FILE at the socket
path (so ``os.chmod``, ``os.path.isfile`` and ``os.unlink`` behave as for an AF_UNIX socket file); the
pipe's name is a hash of that path. What a pipe cannot be is refused, never faked: ``fileno`` (no
``select``), ``setsockopt`` / ``getsockopt``. Every other family goes to the real ``socket.socket``.

Two backends: ``WindowsPipeBackend`` (``pipes.py``: overlapped I/O, the first instance created with
``FILE_FLAG_FIRST_PIPE_INSTANCE``, remote clients rejected, a user-only security descriptor — spec C's
``CONTROL_PIPE_SDDL`` — because S4 runs outside any container), and ``PosixEmulationBackend``, which
serves the same calls over real AF_UNIX sockets so the adapter's SOCKET semantics are tested off
Windows (``test_native_spikes_sandbox.py``). The listener pre-accepts up to the backlog (one waiting
instance per worker thread), as a kernel backlog does. Spike code: spec C's ``code_transport.py``
(C6-02) is the product's.
"""

from __future__ import annotations

import errno
import hashlib
import os
import queue
import socket as _socket_module
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

AF_UNIX = getattr(_socket_module, "AF_UNIX", 1)
SOCK_STREAM = _socket_module.SOCK_STREAM
SHUT_RD, SHUT_WR, SHUT_RDWR = 0, 1, 2
MAX_LISTEN_WORKERS = 16
CONNECT_DEFAULT_S = 10.0          # a blocking connect still gives up (a pipe has no kernel backlog)
REFUSED_GRACE_S = 0.2             # how long a socket file without an answering instance is retried
_ORIGINAL = {}


def pipe_name(path):
    """The pipe name of an AF_UNIX path: a hash of the normalised absolute path."""
    norm = os.path.normcase(os.path.abspath(path))
    return "eb-s4-" + hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24]


# ---------------------------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------------------------

class PosixEmulationBackend:
    """The adapter's backend over real AF_UNIX sockets (off Windows: tests and the S4 subset's
    derivation). Names live in one short private directory (AF_UNIX paths are short)."""

    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="ebp")
        self._real = _ORIGINAL.get("socket", _socket_module.socket)
        self._pair = _ORIGINAL.get("socketpair", _socket_module.socketpair)

    def _path(self, name):
        return os.path.join(self.dir, name[-24:])

    def listen(self, name, backlog):
        path = self._path(name)
        if os.path.exists(path):
            os.unlink(path)
        sock = self._real(AF_UNIX, SOCK_STREAM)
        sock.bind(path)
        sock.listen(backlog)
        return _PosixListener(sock, path)

    def connect(self, name, timeout_s):
        sock = self._real(AF_UNIX, SOCK_STREAM)
        sock.settimeout(timeout_s)
        try:
            sock.connect(self._path(name))
        except (FileNotFoundError, ConnectionRefusedError):
            sock.close()
            raise FileNotFoundError(errno.ENOENT, "no such pipe", name) from None
        return _PosixConn(sock)

    def pair(self):
        a, b = self._pair(AF_UNIX, SOCK_STREAM)
        return _PosixConn(a), _PosixConn(b)


class _PosixListener:
    def __init__(self, sock, path):
        self.sock, self.path = sock, path

    def accept(self, timeout_s):
        self.sock.settimeout(timeout_s)
        conn, _ = self.sock.accept()
        return _PosixConn(conn)

    def close(self):
        self.sock.close()
        try:
            os.unlink(self.path)
        except OSError:
            pass


class _PosixConn:
    def __init__(self, sock):
        self.sock = sock

    def read_into(self, view, timeout_s):
        self.sock.settimeout(timeout_s)
        try:
            return self.sock.recv_into(view, len(view))
        except (ConnectionResetError, BrokenPipeError):
            return 0

    def write(self, data, timeout_s):
        self.sock.settimeout(timeout_s)
        return self.sock.send(data)

    def shutdown(self):
        try:
            self.sock.shutdown(SHUT_RDWR)
        except OSError:
            pass

    def close(self):
        self.sock.close()


class WindowsPipeBackend:  # pragma: no cover - Windows only
    """Named pipes through ``pipes.py``."""

    def __init__(self):
        import pipes
        import win32
        self.pipes = pipes
        self.sddl = pipes.control_pipe_sddl(win32.current_user_sid())

    def listen(self, name, backlog):
        return _WinListener(self, self.pipes.global_path(name), max(1, min(int(backlog or 1), MAX_LISTEN_WORKERS)))

    def connect(self, name, timeout_s):
        end = self.pipes.open_client(self.pipes.global_path(name),
                                     CONNECT_DEFAULT_S if timeout_s is None else max(timeout_s, 0.001))
        return _WinConn(end)

    def pair(self):
        name = self.pipes.unique_name("eb-s4-pair")
        server = self.pipes.create_server(self.pipes.global_path(name), self.sddl, first=True, max_instances=1)
        result = {}
        t = threading.Thread(target=lambda: result.setdefault("ok", server.wait_connected(10.0)), daemon=True)
        t.start()
        client = self.pipes.open_client(self.pipes.global_path(name), 10.0)
        t.join(11.0)
        if not result.get("ok"):
            client.close()
            server.close()
            raise OSError("the pipe pair did not connect")
        return _WinConn(server), _WinConn(client)


class _WinListener:  # pragma: no cover - Windows only
    """``workers`` instances, each waiting for a client in a thread of its own; a connected instance
    is queued for ``accept`` and its worker opens the next instance."""

    def __init__(self, backend, path, workers):
        self.backend, self.path = backend, path
        self.ready = queue.Queue()
        self.closed = threading.Event()
        self.lock = threading.Lock()
        self.waiting = set()
        first = backend.pipes.create_server(path, backend.sddl, first=True)
        instances = [first] + [backend.pipes.create_server(path, backend.sddl, first=False)
                               for _ in range(workers - 1)]
        self.threads = [threading.Thread(target=self._work, args=(inst,), daemon=True) for inst in instances]
        for t in self.threads:
            t.start()

    def _work(self, instance):
        try:
            while True:
                with self.lock:
                    if self.closed.is_set():
                        return
                    self.waiting.add(instance)
                try:
                    connected = instance.wait_connected(None)
                except Exception:  # noqa: BLE001 - closed under us: this worker ends
                    connected = False
                with self.lock:
                    self.waiting.discard(instance)
                    if self.closed.is_set() or not connected:
                        return
                    self.ready.put(_WinConn(instance))       # never after close() drained the queue
                    instance = None
                try:
                    instance = self.backend.pipes.create_server(self.path, self.backend.sddl, first=False)
                except OSError:
                    return
        finally:
            if instance is not None:
                instance.close()

    def accept(self, timeout_s):
        if self.closed.is_set():
            raise OSError(errno.EBADF, "the listener is closed")
        try:
            return self.ready.get(timeout=timeout_s)
        except queue.Empty:
            raise TimeoutError("timed out") from None

    def close(self):
        with self.lock:
            self.closed.set()
            waiting = list(self.waiting)
        for inst in waiting:
            inst.close()
        for t in self.threads:
            t.join(2.0)
        while True:
            try:
                self.ready.get_nowait().close()
            except queue.Empty:
                return


class _WinConn:  # pragma: no cover - Windows only
    def __init__(self, end):
        self.end = end

    def read_into(self, view, timeout_s):
        import pipes
        try:
            return self.end.read_into(view, timeout_s)
        except pipes.PipeTimeout:
            raise TimeoutError("timed out") from None

    def write(self, data, timeout_s):
        import pipes
        try:
            return self.end.write(data, timeout_s)
        except pipes.PipeTimeout:
            raise TimeoutError("timed out") from None

    def shutdown(self):
        self.end.shutdown()

    def close(self):
        self.end.close()


# ---------------------------------------------------------------------------------------------
# The socket-shaped object
# ---------------------------------------------------------------------------------------------

_BACKEND = None


def backend():
    global _BACKEND
    if _BACKEND is None:
        _BACKEND = WindowsPipeBackend() if sys.platform == "win32" else PosixEmulationBackend()
    return _BACKEND


class PipeSocket:
    """An AF_UNIX stream socket made of a pipe end (or a listener)."""

    def __init__(self, family=AF_UNIX, type=SOCK_STREAM, proto=0, *, _conn=None, _backend=None):
        if family != AF_UNIX or (type & 0xF) != SOCK_STREAM:
            raise OSError(errno.EPROTONOSUPPORT, "the pipe adapter is AF_UNIX stream only")
        self.family, self.type, self.proto = family, SOCK_STREAM, proto
        self._backend = _backend or backend()
        self._conn = _conn
        self._listener = None
        self._path = None
        self._timeout = _socket_module.getdefaulttimeout()
        self._rd_shut = self._wr_shut = False
        self._closed = False

    # -- the timeout ----------------------------------------------------------------------------
    def settimeout(self, value):
        if value is not None:
            value = float(value)
            if value < 0:
                raise ValueError("Timeout value out of range")
        self._timeout = value

    def _wait(self):
        return self._timeout

    def _timed_out(self):
        if self._timeout == 0.0:
            return BlockingIOError(errno.EWOULDBLOCK, "the operation would block")
        return _socket_module.timeout("timed out")

    def _alive(self):
        if self._closed:
            raise OSError(errno.EBADF, "Bad file descriptor")

    # -- the server side ------------------------------------------------------------------------
    def bind(self, path):
        self._alive()
        path = os.fspath(path)
        if os.path.exists(path):
            raise OSError(errno.EADDRINUSE, "Address already in use", path)
        with open(path, "x", encoding="utf-8") as fh:            # the socket file stand-in
            fh.write("")
        self._path = path

    def listen(self, backlog=MAX_LISTEN_WORKERS):
        self._alive()
        if self._path is None:
            raise OSError(errno.EINVAL, "listen before bind")
        self._listener = self._backend.listen(pipe_name(self._path), backlog)

    def accept(self):
        self._alive()
        if self._listener is None:
            raise OSError(errno.EINVAL, "accept before listen")
        try:
            conn = self._listener.accept(self._wait())
        except TimeoutError:
            raise self._timed_out() from None
        return PipeSocket(self.family, self.type, self.proto, _conn=conn, _backend=self._backend), ""

    # -- the client side ------------------------------------------------------------------------
    def connect(self, path):
        self._alive()
        path = os.fspath(path)
        deadline = time.monotonic() + (CONNECT_DEFAULT_S if self._timeout is None else max(self._timeout, 0.001))
        refused_since = None
        while True:
            try:
                self._conn = self._backend.connect(pipe_name(path), max(0.001, deadline - time.monotonic()))
                return
            except FileNotFoundError:
                if not os.path.exists(path):
                    raise FileNotFoundError(errno.ENOENT, "No such file or directory", path) from None
                # The socket file exists and no instance answers: a listener between two instances
                # (try again briefly) or none at all (refused, as AF_UNIX refuses a stale socket file).
                now = time.monotonic()
                refused_since = refused_since or now
                if now - refused_since >= REFUSED_GRACE_S or now >= deadline:
                    raise ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused", path) from None
                time.sleep(0.01)
            except TimeoutError:
                raise self._timed_out() from None


    # -- data -----------------------------------------------------------------------------------
    def recv_into(self, buffer, nbytes=0, flags=0):
        self._alive()
        if flags:
            raise OSError(errno.EOPNOTSUPP, "flags are not supported on a pipe")
        if self._conn is None:
            raise OSError(errno.ENOTCONN, "Transport endpoint is not connected")
        view = memoryview(buffer).cast("B")
        n = len(view) if not nbytes else min(nbytes, len(view))
        if self._rd_shut or n == 0:
            return 0
        try:
            return self._conn.read_into(view[:n], self._wait())
        except TimeoutError:
            if self._rd_shut:
                return 0
            raise self._timed_out() from None

    def recv(self, bufsize, flags=0):
        buf = bytearray(bufsize)
        n = self.recv_into(buf, bufsize, flags)
        return bytes(buf[:n])

    def send(self, data, flags=0):
        self._alive()
        if flags:
            raise OSError(errno.EOPNOTSUPP, "flags are not supported on a pipe")
        if self._conn is None:
            raise OSError(errno.ENOTCONN, "Transport endpoint is not connected")
        if self._wr_shut:
            raise BrokenPipeError(errno.EPIPE, "Broken pipe")
        try:
            return self._conn.write(bytes(memoryview(data).cast("B")), self._wait())
        except TimeoutError:
            raise self._timed_out() from None

    def sendall(self, data, flags=0):
        """All of ``data``; the timeout bounds the whole call (CPython >= 3.5)."""
        view = memoryview(data).cast("B")
        saved = self._timeout
        deadline = None if saved is None else time.monotonic() + saved
        try:
            sent = 0
            while sent < len(view):
                if deadline is not None:
                    left = deadline - time.monotonic()
                    if left <= 0 and saved != 0.0:
                        raise _socket_module.timeout("timed out")
                    self._timeout = max(left, 0.0) if saved != 0.0 else 0.0
                sent += self.send(view[sent:], flags)
        finally:
            self._timeout = saved

    # -- ending ---------------------------------------------------------------------------------
    def shutdown(self, how):
        self._alive()
        if how not in (SHUT_RD, SHUT_WR, SHUT_RDWR):
            raise ValueError("invalid shutdown mode")
        if self._conn is None:
            raise OSError(errno.ENOTCONN, "Transport endpoint is not connected")
        if how == SHUT_WR:
            raise OSError(errno.EOPNOTSUPP, "a pipe cannot half-close its write side")
        self._rd_shut = True
        if how == SHUT_RDWR:
            self._wr_shut = True
        self._conn.shutdown()

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self._listener is not None:
            self._listener.close()
        if self._conn is not None:
            self._conn.close()

    def fileno(self):
        raise OSError(errno.ENOTSOCK, "a named pipe has no socket descriptor (select is not supported)")

    def setsockopt(self, *args):
        raise OSError(errno.ENOPROTOOPT, "socket options do not exist on a pipe")

    def getsockopt(self, *args):
        raise OSError(errno.ENOPROTOOPT, "socket options do not exist on a pipe")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def __repr__(self):
        state = "closed" if self._closed else ("listening" if self._listener else "connected" if self._conn else "new")
        return f"<PipeSocket {state} {self._path or ''}>"


def socketpair(family=None, type=SOCK_STREAM, proto=0):
    """``socket.socketpair``: AF_UNIX (also the default where the real one would be AF_UNIX) gives a
    pipe pair; any other family goes to the real function."""
    real = _ORIGINAL.get("socketpair", _socket_module.socketpair)
    if family is None:
        family = AF_UNIX if sys.platform != "win32" else _socket_module.AF_INET
    if family != AF_UNIX:
        return real(family, type, proto)
    a, b = backend().pair()
    return (PipeSocket(AF_UNIX, type, proto, _conn=a), PipeSocket(AF_UNIX, type, proto, _conn=b))


def install(the_backend=None, force=False):
    """Give the ``socket`` module its AF_UNIX through pipes (Windows; ``force`` elsewhere, for tests).
    Idempotent; ``uninstall`` restores the module."""
    global _BACKEND
    if _ORIGINAL:
        return
    if the_backend is not None:
        _BACKEND = the_backend
    if sys.platform != "win32" and not force:
        return
    real = _socket_module.socket
    _ORIGINAL.update(socket=real, socketpair=_socket_module.socketpair,
                     had_af_unix=hasattr(_socket_module, "AF_UNIX"))

    class _Socket(real):
        def __new__(cls, family=-1, type=-1, proto=-1, fileno=None):
            if family == AF_UNIX and fileno is None:
                return PipeSocket(AF_UNIX, SOCK_STREAM if type == -1 else type, 0 if proto == -1 else proto)
            return super().__new__(cls, family, type, proto, fileno)

    _Socket.__name__ = _Socket.__qualname__ = "socket"
    _Socket.__module__ = "socket"
    _socket_module.AF_UNIX = AF_UNIX
    _socket_module.socket = _Socket
    _socket_module.socketpair = socketpair


def uninstall():
    if not _ORIGINAL:
        return
    _socket_module.socket = _ORIGINAL["socket"]
    _socket_module.socketpair = _ORIGINAL["socketpair"]
    if not _ORIGINAL["had_af_unix"]:
        del _socket_module.AF_UNIX
    _ORIGINAL.clear()
