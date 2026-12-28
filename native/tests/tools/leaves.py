# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a test file may leave behind in the process that runs all of them (``conftest.py`` asks after each).

One process runs the whole suite on GitHub's machines, and what a rig forgets stays there to the end. A workstation shows nothing
of it, so the bound is here: small enough that a rig which forgets something for each of its tests is red in its own file.

A thread of a test's own is ``whose_threads.py``'s, one by one. Those it leaves out are counted here: the ones that live as long
as the process, what they begin, and the ones that were not begun by ``threading``."""

from __future__ import annotations

import collections
import ctypes
import gc
import os
import sys
import threading
import time
from typing import NamedTuple

import pytest

THREADS, FILES = 8, 24           # what a file may keep once; the log's writer and the like
MEMORY = 400 << 20               # the libraries a file is the first to load: 220 MB on Linux (OpenCV and torch) …
MEMORY_OF_LEROBOT = 800 << 20    # … and LeRobot with all it brings, 660 MB
WITHIN_S = 10.0                  # who is just about to end may do so


class Held(NamedTuple):
    threads: int
    files: int                   # 0 on Windows, which has no list of them
    memory: int
    lerobot: bool                # somebody has loaded it


def held() -> Held:
    return Held(len(sys._current_frames()), _files(), _memory(), "lerobot" in sys.modules)


def _files() -> int:
    folder = {"linux": "/proc/self/fd", "darwin": "/dev/fd"}.get(sys.platform)
    return len(os.listdir(folder)) if folder else 0


def _memory() -> int:
    """The bytes this process keeps from others. On macOS those its C library has in use: there idle pages are packed together, so
    what is resident says nothing, and the footprint still has what was freed long ago. Python's small objects are not among them;
    Linux and Windows count those as well."""
    if sys.platform == "linux":
        with open("/proc/self/status", encoding="ascii") as status:
            return next(int(line.split()[1]) << 10 for line in status if line.startswith("RssAnon"))
    if sys.platform == "darwin":
        statistics = (ctypes.c_size_t * 4)()                # malloc_statistics_t: its second word is size_in_use
        ctypes.CDLL(None).malloc_zone_statistics(None, statistics)
        return statistics[1]
    from ctypes import wintypes

    class Counters(ctypes.Structure):                       # PROCESS_MEMORY_COUNTERS_EX: its last word is PrivateUsage
        _fields_ = [("cb", wintypes.DWORD), ("page_faults", wintypes.DWORD), ("sizes", ctypes.c_size_t * 9)]
    kernel32, counters = ctypes.WinDLL("kernel32"), Counters()
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.K32GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)
    if not kernel32.K32GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), ctypes.sizeof(counters)):
        raise ctypes.WinError()
    return counters.sizes[8]


def too_much(before: Held) -> str:
    """What is left beyond the bounds, ``""``: nothing. A rig in a circle of references is the collector's, not a leak."""
    def over() -> str:
        now = held()
        known = {thread.ident: thread.name.rstrip("0123456789_-() ") for thread in threading.enumerate()}
        names = collections.Counter(known.get(ident, "not of threading") for ident in sys._current_frames())
        return "; ".join(said for is_so, said in (
            (now.threads - before.threads > THREADS, f"{now.threads - before.threads} threads ({dict(names.most_common(5))})"),
            (now.files - before.files > FILES, f"{now.files - before.files} open files"),
            (now.memory - before.memory > MEMORY + MEMORY_OF_LEROBOT * (now.lerobot and not before.lerobot),
             f"{(now.memory - before.memory) >> 20} MB")) if is_so)
    if not over():
        return ""
    gc.collect()
    if sys.platform == "linux":                  # what its C library only keeps free is held by nobody
        ctypes.CDLL(None).malloc_trim(0)
    end = time.monotonic() + WITHIN_S
    while (said := over()) and time.monotonic() < end:
        time.sleep(0.05)
    return said


@pytest.fixture(scope="module", autouse=True)
def nothing_is_left_behind(request):
    before = held()
    yield
    said = too_much(before)
    assert not said, f"{request.node.name} leaves {said} behind in the process of all that follow"
