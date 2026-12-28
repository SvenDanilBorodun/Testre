# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One window for each Windows account (spec C, C4-12; F-14).

Who clicks the icon a second time wants the window that is there: ``Mutex`` says in no time that there is one in this Windows
session, and ``show_the_other`` brings it to the front. Neither decides: any program of the account can take a name.
``HostLock`` does, for every session of the account (a remote one beside the PC's own has mutexes of its own): a lock on
``<user root>\\run\\host.lock``, which ends with the process that has it. It is a lock on a byte, not a file opened without
sharing: a virus scanner that looks at the file is no second window. What stands in it is whether the last host came to its own end.
Where the name is taken and nobody answers, ``who_has_the_name`` asks the lock before anybody is told anything.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import time

from edubotics_proc.awake_clock import AwakeClock

MUTEX = "Local\\EduBoticsStation-Host"           # the earlier product's is EduBotics_GUI_SingleInstance
WINDOW_CLASS = "EduBoticsStationWindow"
SHOW_MESSAGE = "EduBoticsStation-Show"           # what a second start sends to the window it finds
SHOWN, CLOSING = 1, 2                            # what the window answers
HANGS = 3                                        # somebody has the lock, and no window answers
FIND_S = 15.0                                    # the first one makes its mutex before its window, at the first start of a day
ANSWER_MS = 3000                                 # a window that hangs is brought to the front all the same
POLL_S = 0.1
RUNNING = b"running"
LOCK_AT = 4096                                   # behind everything that is read and written in the file


class Mutex:
    """``taken``: somebody of this Windows session has the name already. It goes with the process."""

    def __init__(self) -> None:
        self.taken = False
        if sys.platform != "win32":
            return
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        self._handle = kernel32.CreateMutexW(None, False, MUTEX)
        self.taken = ctypes.get_last_error() in (183, 5)             # ERROR_ALREADY_EXISTS, or not ours to open


def somebody_has_the_name() -> bool:
    """Whether a host runs in this Windows session, of whatever account. Asked without taking the name."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenMutexW.restype = wintypes.HANDLE
    kernel32.OpenMutexW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    if handle := kernel32.OpenMutexW(0x00100000, False, MUTEX):      # SYNCHRONIZE
        kernel32.CloseHandle(handle)
        return True
    return ctypes.get_last_error() == 5                              # another account's


def show_the_other(within_s: float = FIND_S) -> int:
    """The window of this Windows session comes to the front: ``SHOWN``, or ``CLOSING`` when it is about to go; 0: there is none,
    or none that answers."""
    if sys.platform != "win32":
        return 0
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    for name, restype, *argtypes in (
            ("FindWindowW", wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR), ("RegisterWindowMessageW", wintypes.UINT, wintypes.LPCWSTR),
            ("GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND, ctypes.c_void_p), ("AllowSetForegroundWindow", wintypes.BOOL, wintypes.DWORD),
            ("SendMessageTimeoutW", ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT,
             wintypes.UINT, ctypes.c_void_p), ("SetForegroundWindow", wintypes.BOOL, wintypes.HWND)):
        getattr(user32, name).restype, getattr(user32, name).argtypes = restype, argtypes
    end = time.monotonic() + within_s
    while not (window := user32.FindWindowW(WINDOW_CLASS, None)):
        if time.monotonic() >= end:
            return 0
        time.sleep(POLL_S)
    owner, answer = wintypes.DWORD(), ctypes.c_size_t()
    user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
    user32.AllowSetForegroundWindow(owner)       # Windows gives the front to whom the user has just clicked: us
    asked = user32.SendMessageTimeoutW(window, user32.RegisterWindowMessageW(SHOW_MESSAGE), 0, 0, 0x2, ANSWER_MS, ctypes.byref(answer))
    if not asked:                                # SMTO_ABORTIFHUNG: it hangs, and the lock says whose it is
        user32.SetForegroundWindow(window)
    return answer.value if asked and answer.value in (SHOWN, CLOSING) else 0


def who_has_the_name(lock, within_s: float) -> int:
    """The name is taken and no window has answered: a host that hangs or is still being born, or another program's name. The lock says which:
    0, and it is ours; else what the window came to answer, or ``HANGS``."""
    clock = AwakeClock()
    end = clock.now() + within_s
    while not lock.take():
        if answer := show_the_other(0.0):
            return answer
        if clock.now() >= end:
            return HANGS
        time.sleep(POLL_S)
    return 0


class HostLock:
    """The account's one host. The end of the process lets go of it, however it ends."""

    def __init__(self, path: Path, when_ours=lambda: None) -> None:
        """``when_ours()`` runs once it is: what stands beside it is a living host's until then."""
        self._path, self._file, self._when_ours = path, None, when_ours
        self._ours = False
        self.last_ended_badly = False            # known once it is ours

    def take(self) -> bool:
        """``False``: another host has it. ``OSError``: the file can neither be opened nor made."""
        if self._ours:                           # Windows refuses a second time to its own process as well
            return True
        if self._file is None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._file = open(self._path, "a+b", buffering=0)   # noqa: SIM115 - it is held for the life of the process
        try:
            _lock(self._file.fileno())
        except OSError:                          # of an open file there is no other reason
            return False
        self._ours = True
        self._file.seek(0)
        self.last_ended_badly = self._file.read(len(RUNNING)) == RUNNING
        self._says(RUNNING)
        self._when_ours()
        return True

    def _says(self, word: bytes) -> None:
        try:
            self._file.truncate(0)
            self._file.write(word)
        except OSError:                          # a full disk costs the log one line
            pass

    def over(self) -> None:
        """This host came to its own end."""
        if self._file is not None:
            self._says(b"")
            self._file.close()
            self._file, self._ours = None, False


def _lock(number: int) -> None:
    if sys.platform == "win32":
        import msvcrt

        os.lseek(number, LOCK_AT, os.SEEK_SET)
        msvcrt.locking(number, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(number, fcntl.LOCK_EX | fcntl.LOCK_NB)
