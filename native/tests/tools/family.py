# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A process on Windows and everything it started, with nothing but Windows (spec C, C7-01): the test tools have no psutil."""

from __future__ import annotations

import ctypes
import subprocess


def pids_of(pid: int) -> list:
    """Those of ``pid`` and all below it that live, the parents first. One that has ended is still its children's parent: the uninstaller goes
    on in a copy of itself."""
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t), ("module", wintypes.DWORD),
                    ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
                    ("name", wintypes.WCHAR * 260)]
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    snapshot, entry, parents = kernel32.CreateToolhelp32Snapshot(0x2, 0), Entry(), {}            # TH32CS_SNAPPROCESS
    entry.size = ctypes.sizeof(Entry)
    more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
    while more:
        parents[entry.pid] = entry.parent
        more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    kernel32.CloseHandle(snapshot)
    found = [pid]
    for one in found:
        found += [child for child, parent in parents.items() if parent == one and child not in found]
    return [one for one in found if one in parents]


def end(pid: int) -> None:
    """The whole tree at once, without a word to any of it."""
    pids = pids_of(pid)
    if pids:
        subprocess.run(["taskkill.exe", "/F", *(word for one in pids for word in ("/PID", str(one)))], capture_output=True)
