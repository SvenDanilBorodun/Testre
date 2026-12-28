#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""AF_UNIX for the server suite on Windows, over the product's own pipes (spec C, C6-02).

The code-RPC tests build unix sockets themselves and run unedited on both platforms. CPython has no
``socket.AF_UNIX`` on Windows, so for each test of ``MODULES`` the fixture ``af_unix_over_pipes``
(which ``conftest.py`` imports there) gives the ``socket`` module one: ``socket.socket(AF_UNIX)`` and
``socket.socketpair(AF_UNIX)`` are then a ``PipeSocket``, which only names things — every byte, wait,
cancel and close under it is ``workflow/code_transport.py``. Every other test, and every other
family in these, keeps the real module. ``bind`` leaves an empty file at the socket's path (the tests
look at it, chmod and unlink it) and the pipe's name is a hash of that path. ``CodeRpcServer(path)``
so runs as on POSIX, one shared listener; the product's pipe per run is
``test_code_transport.py``'s.

Two of a socket's features the tests use are answered from what a pipe has: SO_SNDBUF is the
buffer the pipe was created with (a pipe's cannot be changed, and the one test that shrinks it
only needs it smaller than its frame), and ``select`` for readable pipes peeks at them. Every
other option, flag or family's behaviour is refused, never faked.
"""

from __future__ import annotations

import hashlib
import os
import select
import socket
import time

import pytest

from physical_ai_server.workflow import code_transport

# The test modules that build unix sockets, themselves or through what they test.
MODULES = frozenset({
    'test_code_program_stop', 'test_code_rpc', 'test_code_rpc_register_object', 'test_code_rpc_stub_client',
    'test_code_rpc_zeige_vars', 'test_ordinary_lesson', 'test_robot_api_generated', 'test_workflow_manager_code_route',
})
AF_UNIX = getattr(socket, 'AF_UNIX', 1)
# A socket's connect waits in the listener's backlog; a pipe's for a free instance, at most this long
# where the test set no timeout.
_CONNECT_S = 10.0
_real_socket, _real_socketpair, _real_select = socket.socket, socket.socketpair, select.select


def _sddl() -> str:
    return code_transport.CONTROL_PIPE_SDDL.format(user=code_transport.current_user_sid())


def _address(path) -> str:
    path = os.path.normcase(os.path.abspath(path))
    return code_transport.PIPE_PREFIX + 'edubotics-test-' + hashlib.sha256(path.encode()).hexdigest()[:32]


class PipeSocket:
    """An AF_UNIX stream socket over ``code_transport``: a listener or a connection."""

    def __init__(self, end=None):
        self._end = end
        self._path = None
        self._timeout = None

    def bind(self, path):
        with open(path, 'x'):
            self._path = path

    def listen(self, _backlog=0):
        self._end = code_transport.PipeListener(_address(self._path), _sddl(), 255)

    def accept(self):
        self._end.settimeout(self._timeout)
        connection, address = self._end.accept()
        return PipeSocket(connection), address

    def connect(self, path):
        if not os.path.exists(path):
            raise FileNotFoundError(2, 'No such file or directory', path)
        try:
            self._end = code_transport.connect(_address(path), self._timeout or _CONNECT_S)
        except FileNotFoundError:
            raise ConnectionRefusedError(111, 'Connection refused', path) from None

    def settimeout(self, seconds):
        self._timeout = seconds

    def _ready(self):
        if self._end is None:
            raise OSError(107, 'Transport endpoint is not connected')
        self._end.settimeout(self._timeout)
        return self._end

    def recv_into(self, buffer, nbytes=0):
        return self._ready().recv_into(memoryview(buffer), nbytes or len(buffer))

    def recv(self, size):
        buffer = bytearray(size)
        return bytes(buffer[:self.recv_into(buffer, size)])

    def sendall(self, data):
        self._ready().sendall(data)

    def getsockopt(self, level, option):
        if (level, option) != (socket.SOL_SOCKET, socket.SO_SNDBUF):
            raise OSError(92, 'Protocol not available')
        return code_transport.PIPE_BUFFER_BYTES

    def setsockopt(self, level, option, _value):
        self.getsockopt(level, option)

    def shutdown(self, how):
        self._ready().shutdown(how)

    def close(self):
        if self._end is not None:
            self._end.close()

    def readable(self) -> bool:
        """Something to read, or the end."""
        try:
            return code_transport._winapi.PeekNamedPipe(self._end._handle)[0] > 0
        except OSError:
            return True


def _socketpair(family=None, type=socket.SOCK_STREAM, proto=0):  # noqa: A002 - socket.socketpair's own name
    if family != AF_UNIX:
        return _real_socketpair() if family is None else _real_socketpair(family, type, proto)
    listener = code_transport.PipeListener(_address(os.urandom(16).hex()), _sddl(), 1)
    client = code_transport.connect(listener.address, _CONNECT_S)
    server, _ = listener.accept()
    listener.close()
    return PipeSocket(server), PipeSocket(client)


def _select(readers, writers, errors, timeout=None):
    if not readers or not all(isinstance(r, PipeSocket) for r in readers):
        return _real_select(readers, writers, errors, timeout)
    assert not writers and not errors and timeout is not None
    deadline = time.monotonic() + timeout
    while not (ready := [r for r in readers if r.readable()]) and time.monotonic() < deadline:
        time.sleep(0.01)
    return ready, [], []


class _Socket(_real_socket):
    def __new__(cls, family=-1, type=-1, proto=-1, fileno=None):  # noqa: A002
        if family == AF_UNIX and fileno is None:
            return PipeSocket()                # no instance of this class, so its __init__ never runs
        return super().__new__(cls, family, type, proto, fileno)


@pytest.fixture(autouse=True)
def af_unix_over_pipes(request):
    if request.module.__name__ not in MODULES:
        yield
        return
    with pytest.MonkeyPatch.context() as patch:   # its own: a test may undo the shared one
        patch.setattr(socket, 'AF_UNIX', AF_UNIX, raising=False)
        patch.setattr(socket, 'socket', _Socket)
        patch.setattr(socket, 'socketpair', _socketpair)
        patch.setattr(select, 'select', _select)
        yield
