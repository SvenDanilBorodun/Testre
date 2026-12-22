#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Named pipes with the calls ``code_rpc`` makes on a unix socket (spec C, C6-02).

CPython has no ``AF_UNIX`` on Windows and a sandboxed student process has no network, so there the
code RPC runs over named pipes: byte-mode pipes behind ``recv_into``, ``sendall``, ``settimeout``,
``shutdown``, ``close`` and ``accept``, with a socket's meaning — a timeout raises
``socket.timeout`` and takes no byte with it, a closed peer reads as the end after everything it had
written, a close from another thread ends a call that waits. ``code_rpc``'s framing, budget and
validation never learn which transport carries them.

**The overlapped I/O is CPython's own.** ``_winapi`` (what ``multiprocessing`` runs its Windows pipes on)
starts, cancels and ends every operation; its ``Overlapped`` object owns the OVERLAPPED, the event and
the buffer until the kernel has let go of them. ``ctypes`` makes only the synchronous security calls
below, each with its declared types. The rules that remain are this module's:

* an operation that ran out of time is cancelled and then WAITED for: what it moved before the cancel
  reached it counts, so a read cannot lose the bytes that came in its last moment;
* the handle is closed by whoever leaves last, never while an operation runs on it: a closed handle's
  number is given to the next object the process opens;
* a ``sendall`` that timed out leaves a cut frame, as on a socket: the caller closes the connection.

**Two pipes, two descriptors** (``test_code_transport.py`` reads them back). A run's DATA pipe
(``listen_for_run``) lives in the named-object folder of the sandbox's container, where Microsoft puts
a container's pipes (the student process opens it as ``\\\\.\\pipe\\LOCAL\\<name>``), under a random name
nobody held before, and admits the user and the container's package SID, so every contained process
of the account: the run token stays the gate in front of every call. The CONTROL pipe lies outside
that folder, under a name the station makes up for the broker and the robot tier alone, and admits the
user alone. Neither takes a remote client, and no integrity label is set: the container needs none, and
a low one would admit every low-integrity process of the user. Both name their owner, because a name can
change hands: only a pipe of our own account is spoken to (``connect``) or served (``PipeListener``).

Standard library only: the sandbox broker (C6-03) loads this file by itself.
"""

from __future__ import annotations

import contextlib
import ctypes
import errno
import functools
import math
import secrets
import socket
import sys
import threading
import time

if sys.platform == 'win32':
    import _winapi
else:
    _winapi = None            # test/fake_win_pipes.py stands in for it

PIPE_PREFIX = '\\\\.\\pipe\\'
LOCAL_PREFIX = PIPE_PREFIX + 'LOCAL\\'
# What the station hands the robot tier: the package SID of the sandbox's container, and the control
# pipe's address, random per start, which it hands the sandbox broker too.
PACKAGE_SID_ENV = 'CODE_PACKAGE_SID'
CONTROL_PIPE_ENV = 'CODE_CONTROL_PIPE'
# O: the owner; GA: everything; 0x12019b: read and write, without the right to make instances of the
# pipe that GRGW holds (FILE_CREATE_PIPE_INSTANCE).
DATA_PIPE_SDDL = 'O:{user}D:P(A;;GA;;;{user})(A;;0x12019b;;;{package})'
CONTROL_PIPE_SDDL = 'O:{user}D:P(A;;GA;;;{user})'
# What a pipe takes unread before a write waits (nOutBufferSize, nInBufferSize): one largest data frame.
PIPE_BUFFER_BYTES = 65536

# Win32 values _winapi does not name.
_PIPE_REJECT_REMOTE_CLIENTS = 0x8
_ANONYMOUS = 0x00100000               # SECURITY_SQOS_PRESENT | SECURITY_ANONYMOUS: no server acts as us
_INFINITE = 0xFFFFFFFF
_SDDL_REVISION_1 = 1
_SE_KERNEL_OBJECT = 6
_OWNER_SECURITY_INFORMATION = 1
_TOKEN_QUERY = 0x0008
_TOKEN_USER = 1

_HANDLE = _POINTER = ctypes.c_void_p
_BOOL = ctypes.c_int32
_DWORD = ctypes.c_uint32              # never c_ulong, 64 bits wide off Windows, where the tests run
_TEXT = ctypes.c_wchar_p
_OUT = ctypes.POINTER
_PROTOTYPES = {
    'kernel32': {
        'GetCurrentProcess': (_HANDLE, ()),
        'GetCurrentProcessId': (_DWORD, ()),
        'ProcessIdToSessionId': (_BOOL, (_DWORD, _OUT(_DWORD))),
        'CloseHandle': (_BOOL, (_HANDLE,)),
        'LocalFree': (_POINTER, (_POINTER,)),
        'GetAppContainerNamedObjectPath': (_BOOL, (_HANDLE, _POINTER, _DWORD, _TEXT, _OUT(_DWORD))),
    },
    'advapi32': {
        'OpenProcessToken': (_BOOL, (_HANDLE, _DWORD, _OUT(_HANDLE))),
        'GetTokenInformation': (_BOOL, (_HANDLE, ctypes.c_int, _POINTER, _DWORD, _OUT(_DWORD))),
        'ConvertSidToStringSidW': (_BOOL, (_POINTER, _OUT(_POINTER))),
        'ConvertStringSidToSidW': (_BOOL, (_TEXT, _OUT(_POINTER))),
        'ConvertStringSecurityDescriptorToSecurityDescriptorW': (
            _BOOL, (_TEXT, _DWORD, _OUT(_POINTER), _OUT(_DWORD))),
        'GetSecurityInfo': (_DWORD, (_HANDLE, ctypes.c_int, _DWORD, _OUT(_POINTER), _OUT(_POINTER),
                                     _OUT(_POINTER), _OUT(_POINTER), _OUT(_POINTER))),
    },
}


class _SecurityAttributes(ctypes.Structure):
    _fields_ = [('nLength', _DWORD), ('lpSecurityDescriptor', _POINTER), ('bInheritHandle', _BOOL)]


# ══════════════════════════════════════════════════════════════════════════
# Connections
# ══════════════════════════════════════════════════════════════════════════

class PipeConnection:
    """One connected end of a pipe. Reads and writes may run in two threads at once, and any thread may
    end it."""

    def __init__(self, handle: int) -> None:
        self._handle: int | None = handle
        self._timeout: float | None = None
        self._lock = threading.Lock()
        self._running: set = set()    # the operations in flight on the handle
        self._ended = False

    def settimeout(self, seconds: float | None) -> None:
        self._timeout = seconds

    def recv_into(self, buffer, nbytes: int) -> int:
        """At most ``nbytes`` of what is there; 0 once either end is closed."""
        try:
            operation, moved = self._transfer(_winapi.ReadFile, nbytes)
        except BrokenPipeError:       # ERROR_BROKEN_PIPE, or this end was closed
            return 0
        buffer[:moved] = operation.getbuffer()
        return moved

    def sendall(self, data: bytes) -> None:
        """All of ``data`` within the timeout. (A pipe completes a write once the reader has taken
        all of it but what the buffer holds.)"""
        self._transfer(_winapi.WriteFile, data)

    def _transfer(self, start, argument):
        """Run one overlapped operation: ``(the operation, the bytes it moved)``."""
        with self._lock:              # started before an end is marked, or not at all
            if self._ended:
                raise BrokenPipeError(errno.EPIPE, 'this end of the pipe is closed')
            operation, error = start(self._handle, argument, overlapped=True)
            self._running.add(operation)
        try:
            if error == _winapi.ERROR_IO_PENDING and not _signalled(operation, self._timeout):
                operation.cancel()
            moved, error = operation.GetOverlappedResult(True)
        finally:
            with self._lock:
                self._running.discard(operation)
                self._close_when_idle()
        if error == _winapi.ERROR_OPERATION_ABORTED:
            if self._ended:
                raise BrokenPipeError(errno.EPIPE, 'this end of the pipe was closed')
            raise socket.timeout('timed out')
        return operation, moved

    def shutdown(self, _how: int) -> None:
        """The end of both directions; a pipe has no half of it."""
        self.close()

    def close(self) -> None:
        """End the connection at once, whoever waits on it. What was written stays readable for the
        peer (DisconnectNamedPipe would discard it)."""
        with self._lock:
            self._ended = True
            for operation in self._running:
                operation.cancel()    # its thread wakes, leaves, and the last one closes the handle
            self._close_when_idle()

    def _close_when_idle(self) -> None:
        if self._ended and not self._running and self._handle is not None:
            handle, self._handle = self._handle, None     # once: the number is somebody else's next
            _winapi.CloseHandle(handle)


def _signalled(operation, timeout: float | None) -> bool:
    """Wait for ``operation``'s event; False when the time is up. Rounded up, as a socket's timeout."""
    milliseconds = _INFINITE if timeout is None else math.ceil(timeout * 1000)
    return _winapi.WaitForSingleObject(operation.event, milliseconds) != _winapi.WAIT_TIMEOUT


def connect(address: str, timeout_s: float):
    """A client's connection to ``address`` within ``timeout_s``: a pipe's name opens the pipe, any
    other address is a unix socket's path. ``OSError`` when nobody answers there."""
    if not address.startswith(PIPE_PREFIX):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(timeout_s)
        sock.connect(address)
        return sock
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            handle = _winapi.CreateFile(
                address, _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, 0, _winapi.NULL, _winapi.OPEN_EXISTING,
                _winapi.FILE_FLAG_OVERLAPPED | _ANONYMOUS, _winapi.NULL)
            break
        except OSError as exc:
            left = deadline - time.monotonic()
            if exc.winerror != _winapi.ERROR_PIPE_BUSY or left <= 0:
                raise
        with contextlib.suppress(OSError):     # too late, or the pipe is gone: the next open says which
            _winapi.WaitNamedPipe(address, math.ceil(left * 1000))
    connection = PipeConnection(handle)
    connection.settimeout(timeout_s)
    try:
        _check_owner(handle, address)
    except BaseException:
        connection.close()
        raise
    return connection


def _check_owner(handle: int, address: str) -> None:
    if _owner_sid(handle) != current_user_sid():
        raise PermissionError(errno.EACCES, 'the pipe belongs to another account', address)


# ══════════════════════════════════════════════════════════════════════════
# Listeners
# ══════════════════════════════════════════════════════════════════════════

class PipeListener:
    """The server side of one pipe name: one instance always listens, unless ``max_instances`` are in
    use (one counts until both its ends are closed). ``OSError`` when somebody holds the name.

    When all of them end at once the name is gone until the next ``accept``, and a stranger may take it
    meanwhile: a later instance is kept only on a pipe of our own account."""

    def __init__(self, address: str, sddl: str, max_instances: int) -> None:
        self.address = address
        self._sddl = sddl
        self._max_instances = max_instances
        self._timeout: float | None = None
        self._lock = threading.Lock()
        self._closed = False
        self._waiting = self._listen(_winapi.FILE_FLAG_FIRST_PIPE_INSTANCE)

    def _listen(self, first: int = 0):
        """A new instance and the wait for its client: ``(handle, operation)``."""
        with _security_attributes(self._sddl) as attributes:
            handle = _winapi.CreateNamedPipe(
                self.address, _winapi.PIPE_ACCESS_DUPLEX | _winapi.FILE_FLAG_OVERLAPPED | first,
                _winapi.PIPE_WAIT | _PIPE_REJECT_REMOTE_CLIENTS, self._max_instances,
                PIPE_BUFFER_BYTES, PIPE_BUFFER_BYTES, 0, attributes)
        try:
            if not first:
                _check_owner(handle, self.address)
            return handle, _await_client(handle)
        except OSError:
            _winapi.CloseHandle(handle)
            raise

    def settimeout(self, seconds: float | None) -> None:
        self._timeout = seconds

    def accept(self) -> tuple[PipeConnection, None]:
        """The next client, within the timeout; ``OSError`` once closed, while every instance is in use
        and while a stranger holds the name. One thread accepts."""
        while True:
            with self._lock:
                self._refuse_if_closed()
                if self._waiting is None:
                    self._waiting = self._listen()
                handle, operation = self._waiting
            if operation is not None and not _signalled(operation, self._timeout):
                raise socket.timeout('timed out')
            with self._lock:
                self._refuse_if_closed()
                if (operation is not None
                        and operation.GetOverlappedResult(True)[1] == _winapi.ERROR_OPERATION_ABORTED):
                    # Windows ends a wait with the thread that began it: this one waits on.
                    self._waiting = handle, _await_client(handle)
                    continue
                self._waiting = None
                with contextlib.suppress(OSError):     # none to be had: the next accept tries again
                    self._waiting = self._listen()
            return PipeConnection(handle), None

    def _refuse_if_closed(self) -> None:
        if self._closed:
            raise OSError(errno.EBADF, 'the pipe listener is closed')

    def close(self) -> None:
        """Give the name up; accepted connections live on. Wakes a waiting ``accept``."""
        with self._lock:
            self._closed = True
            if self._waiting is None:
                return
            (handle, operation), self._waiting = self._waiting, None
            if operation is not None:
                operation.cancel()
                operation.GetOverlappedResult(True)
            _winapi.CloseHandle(handle)


def _await_client(handle: int):
    """Begin the wait for an instance's client; None when one came and left already (its connection
    reads as ended)."""
    try:
        return _winapi.ConnectNamedPipe(handle, overlapped=True)
    except OSError as exc:
        if exc.winerror != _winapi.ERROR_NO_DATA:
            raise
        return None


def listen_for_run(package_sid: str, max_instances: int) -> tuple[PipeListener, str]:
    """A new run's data pipe: its listener, and the name the container ``package_sid`` opens it by."""
    # Random, never the run's id: a killed run's last handle may still hold that name.
    name = 'edubotics-rpc-' + secrets.token_hex(16)
    folder = _container_folder(package_sid).strip('\\')
    if not folder.lower().startswith('sessions\\'):
        folder = f'Sessions\\{_session_id()}\\{folder}'
    sddl = DATA_PIPE_SDDL.format(user=current_user_sid(), package=package_sid)
    return PipeListener(f'{PIPE_PREFIX}{folder}\\{name}', sddl, max_instances), LOCAL_PREFIX + name


# ══════════════════════════════════════════════════════════════════════════
# Security calls
# ══════════════════════════════════════════════════════════════════════════

@functools.cache
def _api():
    api = type('Win32', (), {})()
    for library, functions in _PROTOTYPES.items():
        dll = ctypes.WinDLL(library, use_last_error=True)
        for name, (restype, argtypes) in functions.items():
            function = getattr(dll, name)
            function.restype, function.argtypes = restype, argtypes
            setattr(api, name, function)
    return api


def _check(ok: int, what: str) -> None:
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error(), f'{what} failed')


@contextlib.contextmanager
def _security_attributes(sddl: str):
    """The address of a SECURITY_ATTRIBUTES with ``sddl``'s descriptor, for a handle no child inherits."""
    descriptor = _POINTER()
    _check(_api().ConvertStringSecurityDescriptorToSecurityDescriptorW(
        sddl, _SDDL_REVISION_1, ctypes.byref(descriptor), None), 'the security descriptor')
    try:
        attributes = _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), descriptor, 0)
        yield ctypes.addressof(attributes)
    finally:
        _api().LocalFree(descriptor)


def _sid_text(sid: _POINTER) -> str:
    text = _POINTER()
    _check(_api().ConvertSidToStringSidW(sid, ctypes.byref(text)), 'ConvertSidToStringSidW')
    try:
        return ctypes.wstring_at(text.value)
    finally:
        _api().LocalFree(text)


def current_user_sid() -> str:
    """``S-1-5-21-…`` of the account this process runs as."""
    api, token, size = _api(), _HANDLE(), _DWORD()
    _check(api.OpenProcessToken(api.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)), 'OpenProcessToken')
    try:
        api.GetTokenInformation(token, _TOKEN_USER, None, 0, ctypes.byref(size))
        user = ctypes.create_string_buffer(size.value)
        _check(api.GetTokenInformation(token, _TOKEN_USER, user, size, ctypes.byref(size)), 'GetTokenInformation')
        return _sid_text(_POINTER.from_buffer(user))     # TOKEN_USER begins with the pointer to the SID
    finally:
        api.CloseHandle(token)


def _owner_sid(handle: int) -> str:
    owner, descriptor = _POINTER(), _POINTER()
    error = _api().GetSecurityInfo(handle, _SE_KERNEL_OBJECT, _OWNER_SECURITY_INFORMATION, ctypes.byref(owner),
                                   None, None, None, ctypes.byref(descriptor))
    if error:
        raise ctypes.WinError(error, 'GetSecurityInfo failed')
    try:
        return _sid_text(owner)
    finally:
        _api().LocalFree(descriptor)


def _session_id() -> int:
    session = _DWORD()
    _check(_api().ProcessIdToSessionId(_api().GetCurrentProcessId(), ctypes.byref(session)), 'ProcessIdToSessionId')
    return session.value


def _container_folder(package_sid: str) -> str:
    """``GetAppContainerNamedObjectPath``: ``AppContainerNamedObjects\\<package SID>``; ``OSError`` for
    what is no SID."""
    api, sid, length = _api(), _POINTER(), _DWORD()
    _check(api.ConvertStringSidToSidW(package_sid, ctypes.byref(sid)), 'the package SID')
    try:
        api.GetAppContainerNamedObjectPath(None, sid, 0, None, ctypes.byref(length))
        path = ctypes.create_unicode_buffer(length.value)
        _check(api.GetAppContainerNamedObjectPath(None, sid, length, path, ctypes.byref(length)),
               'GetAppContainerNamedObjectPath')
        return path.value
    finally:
        api.LocalFree(sid)
