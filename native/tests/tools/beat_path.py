# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Where a gap between two heartbeats arose (spec C, C4-12b): one second of it, and the board stops the arm.

A heartbeat goes through five hands. In the robot tier a worker calls ``Heartbeat.beat`` (``called``), which hands one over when the sensor loop has
turned (``handed``), and the client's writer puts it into the pipe (``sent``). The arm link takes it out (``came``) and writes it to the board
(``passed``). ``in_the_tier`` and ``in_the_arm_link`` run in those processes before their own start and note when each hand did its part; a line is
written after a gap of ``GAP_S`` and never else. A thread that only sleeps says in each whether the whole process stood still, and which of its
threads had the processor meanwhile: one that has all of it while no other gets a turn holds Python's lock.

``where`` reads the lines when the lesson is over. The first hand that was late is where the gap arose; those behind it only pass it on."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading
import time

GAP_S = 0.2                              # four heartbeats
SLEEPS_S, LATE_S = 0.05, 0.1
HANDS = {"called": "no worker of the robot tier came to it", "handed": "the tier's sensor loop had not turned", "sent": "the tier's writer",
         "came": "the arm link did not take it out of the pipe", "passed": "the arm link did not pass it on"}


class _Notes:
    def __init__(self, folder: str, process: str) -> None:
        self._process, self._last = process, {}
        self._out = open(Path(folder) / f"{process}-{os.getpid()}.jsonl", "a", encoding="utf-8", buffering=1)
        threading.Thread(target=self._sleeps, daemon=True, name="sleeps").start()

    def did(self, hand: str) -> None:
        now, last = time.monotonic(), self._last.get(hand)
        self._last[hand] = now
        if last is not None and now - last >= GAP_S:
            self._says(hand, last, now)

    def _says(self, hand: str, since: float, until: float, **more) -> None:
        self._out.write(json.dumps({"process": self._process, "hand": hand, "since": since, "until": until, **more}) + "\n")

    def _sleeps(self) -> None:
        had, before = _Had(), {}
        while True:
            began = time.monotonic()
            time.sleep(SLEEPS_S)
            now = time.monotonic()
            if now - began - SLEEPS_S >= LATE_S:
                frames, after = sys._current_frames(), had.each()
                names = {thread.native_id: thread for thread in threading.enumerate()}
                busy = sorted(((after[who] - before.get(who, 0.0), who) for who in after), reverse=True)[:3]
                self._says("slept", began, now, threads=[
                    [names[who].name if who in names else str(who), round(spent, 3), _at(frames.get(names[who].ident)) if who in names else ""]
                    for spent, who in busy if spent > 0.01] if had.can_tell else None)
                before = after
            else:
                before = had.each()


def _at(frame) -> str:
    """Where a thread is: the innermost two lines."""
    said = []
    while frame is not None and len(said) < 2:
        said.append(f"{Path(frame.f_code.co_filename).name}:{frame.f_lineno} {frame.f_code.co_name}")
        frame = frame.f_back
    return " < ".join(said)


class _Had:
    """The processor time each thread of this process has had, by its number."""

    def __init__(self) -> None:
        self._handles: dict = {}
        self.can_tell = sys.platform == "win32" or hasattr(time, "pthread_getcpuclockid")       # macOS cannot
        self.each = self._elsewhere
        if sys.platform == "win32":
            import ctypes

            self._api, self.each = ctypes.WinDLL("kernel32"), self._windows
            self._api.OpenThread.restype = ctypes.c_void_p

    def _windows(self) -> dict:
        import ctypes

        api, found = self._api, {}
        times = [ctypes.c_uint64() for _ in range(4)]
        for thread in threading.enumerate():
            who = thread.native_id
            if who not in self._handles:
                self._handles[who] = api.OpenThread(0x0800, False, who)           # THREAD_QUERY_LIMITED_INFORMATION
            if self._handles[who] and api.GetThreadTimes(ctypes.c_void_p(self._handles[who]), *(ctypes.byref(one) for one in times)):
                found[who] = (times[2].value + times[3].value) / 1e7
        return found

    def _elsewhere(self) -> dict:
        found = {}
        for thread in threading.enumerate() if self.can_tell else ():
            try:
                found[thread.native_id] = time.clock_gettime(time.pthread_getcpuclockid(thread.ident))
            except OSError:                                                        # it has just ended
                continue
        return found


def in_the_tier(folder: str) -> None:
    """Before its boot: as soon as that has put the engine's modules in place."""
    from edubotics_robot import bootstrap

    installs = bootstrap.install

    def install(*given, **more) -> None:
        bootstrap.install = installs             # it is called more than once
        installs(*given, **more)
        _notes_the_tier(folder)
    bootstrap.install = install


def _notes_the_tier(folder: str) -> None:
    from edubotics_armlink.client import ArmLinkClient
    from edubotics_robot.arm_bridge.heartbeat import Heartbeat

    notes, beat, send_all = _Notes(folder, "tier"), Heartbeat.beat, ArmLinkClient._send_all

    def called(self) -> None:
        last = self.last
        beat(self)
        notes.did("called")
        if self.last != last:
            notes.did("handed")

    def sent(self, items) -> None:
        send_all(self, items)
        if any(kind == "hb" for kind, _ in items):
            notes.did("sent")
    Heartbeat.beat, ArmLinkClient._send_all = called, sent


def in_the_arm_link(folder: str) -> None:
    from edubotics_armlink import board_client, link

    notes, comes, send = _Notes(folder, "arm link"), link.ArmLink._on_heartbeat, board_client.BoardClient._send

    def came(self, arrival_ns: int) -> None:
        notes.did("came")
        comes(self, arrival_ns)

    def passed(self, name: str, fields: dict) -> bool:
        went = send(self, name, fields)
        if went and name == "HEARTBEAT":
            notes.did("passed")
        return went
    link.ArmLink._on_heartbeat, board_client.BoardClient._send = came, passed


def where(folder: Path, since: float, until: float) -> list:
    """In words, for the board's gap from ``since`` to ``until`` (``time.monotonic()``, one clock for all of a PC)."""
    if until - since < GAP_S:
        return [f"shorter than {GAP_S} s: nobody noted it"]
    rows = [row for path in sorted(Path(folder).glob("*.jsonl")) for row in map(json.loads, path.read_text("utf-8").splitlines())
            if min(row["until"], until) - max(row["since"], since) >= LATE_S]
    late = {row["hand"]: row["until"] - row["since"] for row in sorted(rows, key=lambda row: row["until"] - row["since"]) if row["hand"] in HANDS}
    first = next((hand for hand in HANDS if late.get(hand, 0) >= (until - since) / 2), None)
    said = [f"it arose here: {HANDS[first]}" if first else "every hand was on time: between the arm link and the board"]
    said += [f"{hand} {late[hand]:.2f} s" for hand in HANDS if hand in late]
    for row in rows:
        if row["hand"] == "slept":
            busy = "whose work it was nobody can tell here" if row["threads"] is None else ", ".join(
                f"„{name}“ had {spent:.2f} s of a processor, now at {at}" for name, spent, at in row["threads"]) or "none of its Python threads worked"
            said.append(f"all of the {row['process']} stood still for {row['until'] - row['since']:.2f} s: {busy}")
    return said
