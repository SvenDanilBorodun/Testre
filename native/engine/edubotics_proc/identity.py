# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Which process a file means (spec C, C4-08a; Appendix 4 B1.3). The standard library only.

A process id alone names nobody for long: Windows gives it to the next process. Together with the moment that process was
made and the program it runs it names exactly one. The station writes its own into ``<user root>\\run\\station.lock`` at
its start and takes the file away at its end; one that is left was a station that died or hangs, and the next HOST ends
that process, and only when all three still match (C4-12). A station never ends one.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import sys
import time
from typing import Optional


def of(pid: int) -> dict:
    """``{pid, created, image}`` of a living process; ``OSError`` for none, or one this account may not ask. ``created`` is
    Windows' own number (a FILETIME: 100 ns since 1601), ``None`` elsewhere, which is development only."""
    if sys.platform != "win32":
        if pid != os.getpid():
            raise OSError(f"process {pid} is not this one")
        return {"pid": pid, "created": None, "image": sys.executable}
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    for name, restype, *argtypes in (
            ("OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD),
            ("GetProcessTimes", wintypes.BOOL, wintypes.HANDLE, *[ctypes.c_void_p] * 4),
            ("QueryFullProcessImageNameW", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p),
            ("CloseHandle", wintypes.BOOL, wintypes.HANDLE)):
        function = getattr(kernel32, name)
        function.restype, function.argtypes = restype, argtypes

    def must(done):
        if not done:
            raise ctypes.WinError(ctypes.get_last_error())
        return done
    process = must(kernel32.OpenProcess(0x1000, False, pid))              # PROCESS_QUERY_LIMITED_INFORMATION
    try:
        times = [ctypes.c_uint64() for _ in range(4)]                     # created, ended, kernel, user: a FILETIME each
        must(kernel32.GetProcessTimes(process, *map(ctypes.byref, times)))
        image, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        must(kernel32.QueryFullProcessImageNameW(process, 0, image, ctypes.byref(size)))
        return {"pid": pid, "created": times[0].value, "image": image.value}
    finally:
        kernel32.CloseHandle(process)


class OwnMark:
    """This process, written into a file for as long as it runs."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._mine = b""

    def left_for(self) -> Optional[float]:
        """For how many seconds at least the station is gone whose mark is still there; ``None`` when none is, since it ended
        by itself. It wrote the mark at its start, so all that is certain is that it did not outlive the PC's."""
        try:
            written = self._path.stat().st_mtime
        except OSError:
            return None
        up = time.monotonic()                    # since Windows was started, its sleep included
        return up if time.time() - written > up else 0.0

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
