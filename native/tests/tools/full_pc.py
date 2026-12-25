# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A PC that has more to do than it can, on purpose, and what the board heard meanwhile (spec C, C4-12b).

``KINDS`` in turn, each with twice as many programs as there are processors, that do nothing but count: at normal priority, above it (what
the graphics process of every Chromium has), both, and both beside a disk that is written and flushed all the time. The test's own robot is
no program of a school's PC: it goes above all of that, and says how long it saw nothing itself (``blind_s``), so that its own sleep is
taken for nobody else's.

``stood`` is the other half: how long after a click the arm stood still."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import time

KINDS = {"calm": (), "normal": ("normal",), "above normal": ("above",), "both": ("normal", "above"), "both, and the disk": ("normal", "above", "disk")}
COUNTS = "while True: pass"
WRITES = """import os, sys
block = os.urandom(1 << 20)
while True:
    with open(sys.argv[1], "wb") as file:
        for _ in range(64):
            file.write(block)
            file.flush()
            os.fsync(file.fileno())
"""
TOLD_S, SAMPLED_S = 0.25, 0.05           # a gap is worth a line from here on; how the arm stood, so often
MOVES_RAD = 0.004                        # within half a second
STILL_S = 1.0                            # so long without a movement is standing still


class Load:
    """``turns(kind)``: that much to do from now on, and nothing with ``calm``. ``programs``: of each priority; without a number twice as many
    as there are processors."""

    def __init__(self, folder: Path, programs=None) -> None:
        import psutil

        self._folder, self._programs, self._running = folder, programs or 2 * psutil.cpu_count(), []
        self._me = psutil.Process()
        self._was = self._me.nice()

    def turns(self, kind: str) -> None:
        import psutil

        if sys.platform == "win32":              # the robot goes above all of it
            self._me.nice(psutil.HIGH_PRIORITY_CLASS if KINDS[kind] else self._was)
        for process in self._running:
            process.kill()
        for process in self._running:
            process.wait(30)
        self._running = []
        for each in KINDS[kind]:
            if each == "disk":
                self._start(WRITES, str(self._folder / "written"))
                continue
            for _ in range(self._programs):
                self._start(COUNTS, above=each == "above")

    def _start(self, code: str, *given, above: bool = False) -> None:
        from edubotics_proc import jobs, spawn

        flags = {"creationflags": spawn.CREATE_NO_WINDOW | (spawn.ABOVE_NORMAL if above else spawn.NORMAL)} if sys.platform == "win32" else {}
        self._running.append(subprocess.Popen([sys.executable, "-c", code, *given], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, **flags))
        if sys.platform == "win32":
            jobs.adopt_running(self._running[-1]._handle)            # they end with us, however we do


def fills(load: Load, robot, joints, seconds: float, spent, who_worked) -> list:
    """Every kind for ``seconds`` while the arm does what it does. ``joints()``: how it stands. What was so in each: the longest without a
    heartbeat, each such gap from ``TOLD_S`` on with whether the arm moved before it and went on within three seconds after it, what the board
    stopped for, and who had the processors."""
    told, moved = [], []
    try:
        for kind in KINDS:
            load.turns(kind)
            began, before = time.monotonic(), spent()
            while time.monotonic() - began < seconds:
                moved.append((time.monotonic(), joints()))
                time.sleep(SAMPLED_S)
            told.append({"kind": kind, "from": began, "to": time.monotonic(), "worked": who_worked(before)[:8]})
    finally:
        load.turns("calm")
    for _ in range(int(3 / SAMPLED_S)):
        moved.append((time.monotonic(), joints()))
        time.sleep(SAMPLED_S)
    beats, truths = list(robot.beats), list(robot.truths)

    def moves(since: float, until: float) -> bool:
        return span(moved, since, until) > MOVES_RAD
    for each in told:
        begins, ends = each.pop("from"), each.pop("to")
        gaps = [(before, after) for before, after in zip(beats, beats[1:]) if begins <= after and before <= ends]
        seen = [truth for truth in truths if begins <= truth.at <= ends]
        each["longest_s"] = round(max((after - before for before, after in gaps), default=ends - begins), 3)
        each["gaps"] = [{"at_s": round(before - begins, 1), "s": round(after - before, 3), "moved": moves(before - 0.5, before), "went_on": moves(after, after + 3.0)}
                        for before, after in gaps if after - before >= TOLD_S]
        each["blind_s"] = round(max((after.at - before.at for before, after in zip(seen, seen[1:])), default=ends - begins), 3)
        each["stopped_for"] = sorted({truth.latch for truth in seen} - {0})
        each["moved_s"] = round(sum(0.5 for at in range(int((ends - begins) / 0.5)) if moves(begins + at / 2, begins + at / 2 + 0.5)), 1)
    return told


def stood(was: list, since: float) -> float:
    """``was``: how the arm stood, ``(monotonic, joints)``. The seconds from ``since`` to its last movement; ``ValueError`` while it still moves."""
    if not was or was[-1][0] - since < STILL_S or span(was, was[-1][0] - STILL_S, was[-1][0]) > MOVES_RAD:
        raise ValueError("it moves")
    after = [(at, pose) for at, pose in was if at >= since]
    rests = after[-1][1]
    moving = [at for at, pose in after if max(abs(a - b) for a, b in zip(pose, rests)) > MOVES_RAD]
    return round((moving[-1] if moving else since) - since, 3)


def span(was: list, since: float, until: float) -> float:
    there = [pose for at, pose in was if since <= at <= until]
    return max((max(joint) - min(joint) for joint in zip(*there)), default=0.0)
