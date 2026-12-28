# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``pipe://<name>`` for pyserial on Windows: a named pipe under pyserial's own Windows port (dev/CI only, never shipped).

pyserial looks for a URL's class in ``protocol_<scheme>`` of the packages it is told (``protocol_handler_packages``), so
the product's opener reaches this unchanged. The class is ``serialwin32.Serial`` itself, and every call it makes that a
pipe can answer is Windows': CreateFile, ReadFile, WriteFile, GetOverlappedResult, CancelIoEx, their events. A pipe is no
communications device, so ``_Calls`` answers the rest for a pipe's handle, as a serial driver does:

* the settings are taken; the bytes waiting (``ClearCommError``) are the pipe's; a purge throws them away;
* COMMTIMEOUTS: a request that runs out of time is a success with the bytes there were, none;
* a pipe whose one instance is taken refuses a second opener as a held port does, with „access denied“ (as COM2 of
  GitHub's runner answered on 2026-12-24).

``FarEnd`` is the device's end."""

from __future__ import annotations

import ctypes
import os
import secrets

import _winapi
import serial
from serial import serialwin32

PREFIX = "\\\\.\\pipe\\"
BUFFER = 65536
FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
PIPE_REJECT_REMOTE_CLIENTS = 0x8
ERROR_ACCESS_DENIED, ERROR_PIPE_BUSY = 5, 231
GONE = {_winapi.ERROR_BROKEN_PIPE, 232, 233}       # broken, being closed, nobody at the other end
_KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)       # as ``transport.keep_the_last_error`` has pyserial's calls
_KERNEL32.PeekNamedPipe.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p,
                                    ctypes.c_void_p]
_KERNEL32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
_KERNEL32.CancelIoEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_KERNEL32.GetOverlappedResult.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]


def _struct(argument):
    """The structure behind a ``byref``, or itself: pyserial passes both."""
    return getattr(argument, "_obj", argument)


class _Calls:
    """``serial.win32`` as ``serialwin32`` calls it, with the answers a pipe cannot give for the handles of pipes."""

    def __init__(self, real):
        self._real = real
        self._timeouts = {}                # a pipe's handle -> (read ms, write ms), 0: none

    def __getattr__(self, name):
        return getattr(self._real, name)

    def CreateFile(self, name, *rest):
        handle = self._real.CreateFile(name, *rest)
        if name.startswith(PREFIX):
            if handle != self._real.INVALID_HANDLE_VALUE:
                self._timeouts[handle] = (0, 0)
            elif self._real.GetLastError() == ERROR_PIPE_BUSY:
                ctypes.set_last_error(ERROR_ACCESS_DENIED)
        return handle

    def CloseHandle(self, handle):
        self._timeouts.pop(handle, None)
        return self._real.CloseHandle(handle)

    def _taken(name):  # noqa: N805 - makes the methods below
        def call(self, handle, *rest):
            return 1 if handle in self._timeouts else getattr(self._real, name)(handle, *rest)
        return call

    SetupComm, SetCommMask, SetCommState = _taken("SetupComm"), _taken("SetCommMask"), _taken("SetCommState")
    GetCommState, GetCommTimeouts = _taken("GetCommState"), _taken("GetCommTimeouts")
    EscapeCommFunction = _taken("EscapeCommFunction")
    del _taken

    def SetCommTimeouts(self, handle, timeouts):
        if handle not in self._timeouts:
            return self._real.SetCommTimeouts(handle, timeouts)
        said = _struct(timeouts)
        self._timeouts[handle] = (said.ReadTotalTimeoutConstant, said.WriteTotalTimeoutConstant)
        return 1

    def _waiting(self, handle):
        """How many bytes wait, or None: the other end is gone (Windows' error stands)."""
        count = ctypes.c_uint32()
        return count.value if _KERNEL32.PeekNamedPipe(handle, None, 0, None, ctypes.byref(count), None) else None

    def ClearCommError(self, handle, errors, status):
        if handle not in self._timeouts:
            return self._real.ClearCommError(handle, errors, status)
        waiting = self._waiting(handle)
        if waiting is None:
            return 0
        _struct(status).cbInQue = waiting
        return 1

    def PurgeComm(self, handle, what):
        if handle not in self._timeouts:
            return self._real.PurgeComm(handle, what)
        if what & self._real.PURGE_RXCLEAR and self._waiting(handle):
            _winapi.ReadFile(handle, BUFFER, True)[0].GetOverlappedResult(True)
        return 1

    def ReadFile(self, handle, buffer, size, got, overlapped):
        if handle in self._timeouts:
            _struct(overlapped).reads = True
        return self._real.ReadFile(handle, buffer, size, got, overlapped)

    def GetOverlappedResult(self, handle, overlapped, got, wait):
        real = self._real
        if handle not in self._timeouts or not wait:
            return real.GetOverlappedResult(handle, overlapped, got, wait)
        operation = _struct(overlapped)
        limit = self._timeouts[handle][0 if getattr(operation, "reads", False) else 1]
        if not limit or _KERNEL32.WaitForSingleObject(operation.hEvent, limit) != _winapi.WAIT_TIMEOUT:
            return real.GetOverlappedResult(handle, overlapped, got, True)
        # Its own two calls: whoever leaves pyserial's as they are, to see what they do, must not find this one's gap.
        _KERNEL32.CancelIoEx(handle, ctypes.byref(operation))
        done = _KERNEL32.GetOverlappedResult(handle, ctypes.byref(operation), ctypes.byref(_struct(got)), True)
        if not done and ctypes.get_last_error() == real.ERROR_OPERATION_ABORTED:
            _struct(got).value = 0
            ctypes.set_last_error(0)
            return 1
        return done


class Serial(serialwin32.Serial):
    """pyserial's own port."""


def serial_class_for_url(url):
    if not isinstance(serialwin32.win32, _Calls):
        serialwin32.win32 = _Calls(serialwin32.win32)
    scheme, _, name = url.partition("://")
    if scheme != "pipe" or not name:
        raise serial.SerialException(f"expected pipe://<name>, not {url!r}")
    return PREFIX + name, Serial


class FarEnd:
    """The device's end of ``port``: one instance of the pipe, there for one opener after the other."""

    def __init__(self):
        name = f"edubotics-line-{os.getpid()}-{secrets.token_hex(8)}"
        self.port, self._path = "pipe://" + name, PREFIX + name
        self._handle = self._asked = None
        self.plug()

    def plug(self):
        self._handle = _winapi.CreateNamedPipe(
            self._path, _winapi.PIPE_ACCESS_DUPLEX | _winapi.FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE,
            PIPE_REJECT_REMOTE_CLIENTS, 1, BUFFER, BUFFER, 0, _winapi.NULL)
        self._listen()

    def _listen(self):
        self._open = False
        self._asked = _winapi.ConnectNamedPipe(self._handle, overlapped=True)

    def _somebody_there(self) -> bool:
        if not self._open and _winapi.WaitForSingleObject(self._asked.event, 0) == _winapi.WAIT_OBJECT_0:
            if self._asked.GetOverlappedResult(True)[1] == _winapi.ERROR_OPERATION_ABORTED:
                self._listen()              # nobody came: the thread that waited has ended, and Windows ended its waiting with it
            else:
                self._open = True
        return self._open

    def _nobody_any_more(self, error):
        """The opener closed the port: the next one may come."""
        if error.winerror not in GONE:
            raise error
        _KERNEL32.DisconnectNamedPipe(ctypes.c_void_p(self._handle))
        self._listen()

    def read(self) -> bytes:
        if not self._somebody_there():
            return b""
        try:
            waiting = _winapi.PeekNamedPipe(self._handle)[0]
            if not waiting:
                return b""
            asked, _error = _winapi.ReadFile(self._handle, waiting, True)
            asked.GetOverlappedResult(True)
            return bytes(asked.getbuffer())
        except OSError as error:
            self._nobody_any_more(error)
            return b""

    def write(self, data: bytes) -> int:
        """All of it is taken, or lost: the pipe has room for six seconds of a board."""
        if not self._somebody_there():
            return len(data)
        try:
            asked, _error = _winapi.WriteFile(self._handle, data, True)
            if _winapi.WaitForSingleObject(asked.event, 1000) != _winapi.WAIT_OBJECT_0:
                asked.cancel()              # nobody reads: a serial line loses it
            asked.GetOverlappedResult(True)
        except OSError as error:
            self._nobody_any_more(error)
        return len(data)

    def pull(self):
        handle, self._handle = self._handle, None
        if not self._open:
            self._asked.cancel()
        _KERNEL32.DisconnectNamedPipe(ctypes.c_void_p(handle))
        _winapi.CloseHandle(handle)

    def close(self):
        if self._handle is not None:
            self.pull()
