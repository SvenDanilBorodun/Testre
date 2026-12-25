# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Which process a file means (spec C, C4-08a; Appendix 4 B1.3). The standard library only.

A process id alone names nobody for long: Windows gives it to the next process. Together with the moment that process was
made and the program it runs it names exactly one. The station writes its own into ``<user root>\\run\\station.lock`` at
its start and takes the file away at its end; one that is left was a station that died or hangs, and the next HOST ends
that process, and only when all three still match (C4-12: ``named_in``). A station never ends one.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import signal
import sys
import time

QUERY, SYNCHRONIZE, TERMINATE = 0x1000, 0x00100000, 0x0001                # PROCESS_QUERY_LIMITED_INFORMATION and two more
WAIT_TIMEOUT = 0x102
POLL_S = 0.05


def of(pid: int) -> dict:
    """``{pid, created, image}`` of a living process; ``OSError`` for none, or one this account may not ask. ``created`` is
    Windows' own number (a FILETIME: 100 ns since 1601), ``None`` elsewhere, which is development only."""
    if sys.platform != "win32":
        os.kill(pid, 0)
        return {"pid": pid, "created": None, "image": sys.executable}
    kernel32 = _kernel32()
    process = _must(kernel32.OpenProcess(QUERY, False, pid))
    try:
        return _of(kernel32, process, pid)
    finally:
        kernel32.CloseHandle(process)


def _kernel32():
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    for name, restype, *argtypes in (
            ("OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD),
            ("GetProcessTimes", wintypes.BOOL, wintypes.HANDLE, *[ctypes.c_void_p] * 4),
            ("QueryFullProcessImageNameW", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p),
            ("WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD),
            ("TerminateProcess", wintypes.BOOL, wintypes.HANDLE, wintypes.UINT),
            ("CloseHandle", wintypes.BOOL, wintypes.HANDLE)):
        function = getattr(kernel32, name)
        function.restype, function.argtypes = restype, argtypes
    return kernel32


def _must(done):
    if not done:
        import ctypes

        raise ctypes.WinError(ctypes.get_last_error())
    return done


def _of(kernel32, process, pid: int) -> dict:
    import ctypes
    from ctypes import wintypes

    times = [ctypes.c_uint64() for _ in range(4)]                         # created, ended, kernel, user: a FILETIME each
    _must(kernel32.GetProcessTimes(process, *map(ctypes.byref, times)))
    image, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
    _must(kernel32.QueryFullProcessImageNameW(process, 0, image, ctypes.byref(size)))
    return {"pid": pid, "created": times[0].value, "image": image.value}


class Named:
    """The living process a mark names, held by ONE handle from the moment it was compared: what is waited for and ended is that
    process, whoever has its number by then. Elsewhere than on Windows (development) the number is all there is."""

    def __init__(self, pid: int, process) -> None:
        self.pid, self._process = pid, process

    def ended_within(self, seconds: float) -> bool:
        if self._process is not None:
            return _kernel32().WaitForSingleObject(self._process, int(seconds * 1000)) != WAIT_TIMEOUT
        end = time.monotonic() + seconds
        while _lives(self.pid):
            if time.monotonic() >= end:
                return False
            time.sleep(POLL_S)
        return True

    def end(self) -> None:
        """``OSError`` where Windows refuses it: it is ending already."""
        if self._process is not None:
            _must(_kernel32().TerminateProcess(self._process, 1))
        elif _lives(self.pid):
            os.kill(self.pid, signal.SIGKILL)

    def close(self) -> None:
        if self._process is not None:
            _kernel32().CloseHandle(self._process)


def _lives(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def named_in(path: Path):
    """The process ``OwnMark`` wrote into ``path``, a ``Named``; ``None`` when there is none any more, and for a file that says
    anything else: a number alone names nobody, and nobody else's process is ever waited for or ended."""
    try:
        said = json.loads(path.read_bytes())
        pid = said["pid"]
        if type(pid) is not int or not 0 < pid < 2 ** 32 or pid == os.getpid():
            return None
        if sys.platform != "win32":
            return Named(pid, None) if of(pid) == said else None
        kernel32 = _kernel32()
        process = _must(kernel32.OpenProcess(QUERY | SYNCHRONIZE | TERMINATE, False, pid))
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None
    try:
        if _of(kernel32, process, pid) == said and kernel32.WaitForSingleObject(process, 0) == WAIT_TIMEOUT:
            named, process = Named(pid, process), None
            return named
        return None
    except OSError:
        return None
    finally:
        if process is not None:
            kernel32.CloseHandle(process)


class OwnMark:
    """This process, written into a file for as long as it runs."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._mine = b""

    def write(self) -> None:
        """``OSError`` when it cannot be; the file is there whole or not at all."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._mine = json.dumps(of(os.getpid())).encode("ascii")
        new = self._path.with_name(self._path.name + ".new")
        new.write_bytes(self._mine)
        os.replace(new, self._path)

    def remove(self) -> None:
        """At an orderly end. A file another process wrote since is that one's."""
        with contextlib.suppress(OSError):
            if self._path.read_bytes() == self._mine:
                self._path.unlink()
