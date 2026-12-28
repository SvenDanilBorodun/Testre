# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Who had this PC's processors and its disk in a moment that somebody asks about afterwards (spec C, C4-12b).

A lesson finds its longest gap when it is over. ``Looks`` has written down by then, four times a second, what every process has spent since the
look before. Windows tells that of all of them in one call; asked one by one they kept the simulated board from running for half a second. Where
that call is not, the processes are asked one by one, and a look then comes as seldom as keeps it under a tenth of a processor."""

from __future__ import annotations

import collections
import contextlib
import struct
import sys
import threading
import time

EVERY_S = 0.25
SHARE = 0.1                              # of a processor, for looking
KEPT = 8000                              # looks: more than half an hour
TOLD = 12                                # of the busiest
SCANNER = "MsMpEng.exe"                  # Windows' own, named however little it does; so are the robot tier and the arm link
HOLD_THE_ARM = ("--arm-link", "--ipc-handle")
MIB = 1 << 20
Spent = collections.namedtuple("Spent", "name processor_s hard_faults read written")


class Looks:
    def __init__(self) -> None:
        self._looks: collections.deque = collections.deque(maxlen=KEPT)          # (from, to, {process: Spent in between})
        self._words: dict = {}
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._goes_on, daemon=True, name="looks")
        self._thread.start()

    def _goes_on(self) -> None:
        at, before = time.monotonic(), spent()
        while not self._over.wait(max(EVERY_S, (time.monotonic() - at) / SHARE)):
            now, after = time.monotonic(), spent()
            did = {who: _less(is_now, before.get(who)) for who, is_now in after.items()}
            did = {who: each for who, each in did.items() if any(each[1:])}
            for who in did:
                if who not in self._words:
                    self._words[who] = words_of(who[0], did[who].name)
            self._looks.append((at, now, did))
            at, before = now, after

    def close(self) -> None:
        self._over.set()
        self._thread.join(30)

    def during(self, since: float, until: float) -> list:
        """In words. ``since``, ``until``: ``time.monotonic()``, which is one clock for all of a PC. Whole looks, so a little more than asked."""
        there = [look for look in list(self._looks) if look[0] < until and look[1] > since]
        if not there:
            return ["nobody looked"]
        seconds, did = there[-1][1] - there[0][0], {}
        for _, _, each in there:
            for who, what in each.items():
                did[who] = Spent(what.name, *(a + b for a, b in zip(did[who][1:], what[1:]))) if who in did else what
        busy = sorted((who for who in did if who[0]), key=lambda who: -did[who].processor_s)
        said = [f"in {seconds:.2f} s of looks, the longest {max(to - at for at, to, _ in there):.2f} s: {sum(did[who].processor_s for who in busy) / seconds:.1f} processors at work, "
                f"{sum(each.hard_faults for each in did.values())} pages from the disk, {sum(each.read for each in did.values()) // MIB} MiB read, "
                f"{sum(each.written for each in did.values()) // MIB} MiB written"]
        return said + [f"{100 * did[who].processor_s / seconds:.0f} % of one, {did[who].hard_faults} pages: {self._words[who]}"
                       for at, who in enumerate(busy) if at < TOLD or did[who].name == SCANNER or any(word in self._words[who] for word in HOLD_THE_ARM)]


def _less(now: Spent, before) -> Spent:
    return Spent(now.name, *(max(0, a - b) for a, b in zip(now[1:], before[1:]))) if before else now


def spent() -> dict:
    """By process (its number and when it began): what each has spent since it began."""
    return _at_once() if sys.platform == "win32" else _one_by_one()


def _one_by_one() -> dict:
    import psutil

    found = {}
    for process in psutil.process_iter():
        with contextlib.suppress(psutil.Error, OSError):                 # another account's, or gone by now
            times = process.cpu_times()
            found[process.pid, process.create_time()] = Spent(process.name(), times.user + times.system, 0, 0, 0)
    return found


def _at_once() -> dict:
    import ctypes

    ask = ctypes.WinDLL("ntdll").NtQuerySystemInformation
    ask.argtypes, ask.restype = [ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)], ctypes.c_ulong
    size = ctypes.c_ulong(MIB)
    while True:
        room = ctypes.create_string_buffer(size.value + MIB // 4)        # there may be more processes by the next call
        said = ask(5, room, len(room), ctypes.byref(size))               # SystemProcessInformation
        if said == 0:
            break
        if said != 0xC0000004:                                           # STATUS_INFO_LENGTH_MISMATCH
            raise OSError(f"NtQuerySystemInformation says {said:#x}")
    return processes_in(room.raw[:size.value], ctypes.addressof(room))


def processes_in(told: bytes, address: int) -> dict:
    """``SYSTEM_PROCESS_INFORMATION`` of a Windows with 64 bits, one behind the other. ``address``: where ``told`` lay, for the names in it."""
    found, at = {}, 0
    while True:
        further, _, _, hard_faults, _, _, began, user, kernel, length, _, name_at = struct.unpack_from("<IIqIIQqqqHH4xQ", told, at)
        (number,) = struct.unpack_from("<Q", told, at + 80)
        read, written = struct.unpack_from("<qq", told, at + 232)
        name = told[name_at - address:name_at - address + length].decode("utf-16-le") if name_at else "nobody"
        found[number, began] = Spent(name, (user + kernel) / 1e7, hard_faults, read, written)
        if not further:
            return found
        at += further


def words_of(number: int, name: str) -> str:
    """Which program that is, and its priority: half of them are called python.exe."""
    import family
    import psutil

    try:
        process = psutil.Process(number)
        words = " ".join(word for word in process.cmdline() if word.startswith(("-m", "--type", "edubotics", "--window")))
        return " ".join(f"priority {int(process.nice())}: {name} {number} {words[:110] or family.command_of(process)[-60:]}".split())
    except psutil.NoSuchProcess:
        return f"{name} {number}, gone"
    except (psutil.Error, OSError):                                      # the system's own, which no student looks into
        return f"the system's: {name} {number}"
