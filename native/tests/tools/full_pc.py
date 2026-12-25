# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A PC that is full in the way a school's gets full, and what the board heard meanwhile (spec C, C4-12b).

``KINDS``. ``ordinary``: a browser with a video (its graphics process above normal priority, where every Chromium puts it) and an update that
unpacks, is looked through and written. ``hard``: twice as many programs as processors that only count, two more above normal, and a disk
that is written and flushed all the time. Both are models: no school's PC has been measured for them.

What is the test's own is told beside each number. The robot is a thread of this process, which goes above the load, as hardware does:
``blind_s`` is the longest it looked at nothing. A metronome, the smallest program there is, sends a byte twenty times a second on the same way
at the arm link's priority: ``bare_s`` is its longest gap, so what of a gap no program of ours could avoid. ``took``: how much of a processor
each of ours had, and the rig and its made-up camera, which no school pays for. The list of this PC's processes is made outside the time that
counts.

``stood``: how long after a click the arm stood still."""

from __future__ import annotations

from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

BUSY = """import sys, time
works, every = map(float, sys.argv[1:])
while True:
    began = time.perf_counter()
    while time.perf_counter() - began < works: pass
    if every > works: time.sleep(max(0.0, every - works))
"""
WRITES = """import os, sys
block = os.urandom(1 << 20)
while True:
    with open(sys.argv[1], "wb") as file:
        for _ in range(64):
            file.write(block)
            file.flush()
            os.fsync(file.fileno())
"""
BEATS = """import socket, sys, time
line = socket.create_connection(("127.0.0.1", int(sys.argv[1])))
line.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
while True:
    line.sendall(b".")
    time.sleep(0.05)
"""
WHOLE = ("1", "0")                       # of a processor, all the time
# what · how often (None: twice as many as processors) · its priority · what it is given
KINDS = {"calm": (),
         "ordinary": ((BUSY, 1, "ABOVE_NORMAL", ("0.012", "0.033")), (BUSY, 1, "NORMAL", ("0.010", "0.033")),
                      (BUSY, 1, "NORMAL", WHOLE), (BUSY, 1, "NORMAL", ("0.05", "0.1")), (WRITES, 1, "NORMAL", ())),
         "hard": ((BUSY, None, "NORMAL", WHOLE), (BUSY, 2, "ABOVE_NORMAL", WHOLE), (WRITES, 1, "NORMAL", ()))}
TOLD_S, SAMPLED_S = 0.25, 0.05           # a gap is worth a line from here on; how the arm stood, so often
SETTLES_S = 2.0                          # programs that just started, and the list of them
MOVES_RAD = 0.004                        # within half a second
STILL_S = 5.0                            # so long without a movement is standing still; the arm check rests 4 s at a pose and goes on


def _starts(code: str, *given, place: str = "NORMAL"):
    from edubotics_proc import jobs, spawn

    flags = {"creationflags": spawn.CREATE_NO_WINDOW | getattr(spawn, place)} if sys.platform == "win32" else {}
    process = subprocess.Popen([sys.executable, "-c", code, *given], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, **flags)
    if sys.platform == "win32":
        jobs.adopt_running(process._handle)      # they end with us, however we do
    return process


class Load:
    """``turns(kind)``: this PC has that much to do from now on (``KINDS``). ``lightly``: one program of each sort, for a PC others work at."""

    def __init__(self, folder: Path, lightly: bool = False) -> None:
        import psutil

        self._folder, self._most, self._running = folder, 1 if lightly else 2 * psutil.cpu_count(), []
        self._me = psutil.Process()
        self._was = self._me.nice()

    def turns(self, kind: str) -> None:
        import psutil

        if sys.platform == "win32" and KINDS[kind]:      # the robot goes above all of it …
            self._me.nice(psutil.HIGH_PRIORITY_CLASS)
        for process in self._running:
            process.kill()
        for process in self._running:
            process.wait(30)
        if sys.platform == "win32" and not KINDS[kind]:  # … and steps down when nobody is left of it, or it has no processor for a second itself
            self._me.nice(self._was)
        self._running = [_starts(code, *(given or (str(self._folder / "written"),)), place=place)
                         for code, how_often, place, given in KINDS[kind] for _ in range(min(how_often or self._most, self._most))]


class Metronome:
    """``with Metronome() as it``: ``it.beats``, when each of its bytes came."""

    def __enter__(self) -> "Metronome":
        self.beats: list = []
        self._server = socket.create_server(("127.0.0.1", 0))
        self._server.settimeout(30)
        self._sends = _starts(BEATS, str(self._server.getsockname()[1]), place="HIGH")
        self._line = self._server.accept()[0]
        self._thread = threading.Thread(target=self._hears, daemon=True, name="metronome")
        self._thread.start()
        return self

    def _hears(self) -> None:
        while self._line.recv(64):
            self.beats.append(time.monotonic())

    def __exit__(self, *exc) -> None:
        self._sends.kill()
        self._sends.wait(30)
        self._thread.join(30)
        self._line.close()
        self._server.close()


def goes_on(load: Load, robot, joints, phases: list, seconds: float, spent, who_worked, ours: dict) -> list:
    """``phases``: ``KINDS``, one after the other, ``seconds`` each, while the arm does what it does. ``joints()``: how it stands. ``ours``: by
    name, who tells how much processor time somebody has had. What was so in each phase: ``told``."""
    phases_were, moved, used = [], [], []
    with Metronome() as metronome:
        try:
            for kind in phases:
                turned = time.monotonic()
                load.turns(kind)
                before = spent()
                time.sleep(SETTLES_S)
                begins = time.monotonic()
                while time.monotonic() - begins < seconds:
                    now = time.monotonic()
                    moved.append((now, joints()))
                    used.append((now, {name: had() for name, had in ours.items()}))
                    time.sleep(SAMPLED_S)
                ends = time.monotonic()
                time.sleep(SETTLES_S / 2)        # the list that comes now is no part of it
                phases_were.append((kind, turned, begins, ends, who_worked(before)[:8]))
        finally:
            load.turns("calm")
        for _ in range(int(3 / SAMPLED_S)):
            moved.append((time.monotonic(), joints()))
            time.sleep(SAMPLED_S)
        return [told(*phase, list(robot.beats), list(robot.truths), list(metronome.beats), moved, used) for phase in phases_were]


def told(kind: str, turned: float, begins: float, ends: float, worked: list, beats: list, truths: list, bare: list, moved: list, used: list) -> dict:
    """One phase. ``longest_s`` between two heartbeats; ``beginning_s`` the same while the load began, which counts for nothing here and is
    told; ``gaps`` from ``TOLD_S`` on, each with whether the arm moved before it and within three seconds after it, and how much of a
    processor each of ours had in it; ``stopped_for`` the board's latches."""
    def between(what: list, since: float, until: float) -> list:
        what = [*what, until] if what and what[-1] < until else what         # one that never came back
        return [(a, b) for a, b in zip(what, what[1:]) if since <= b and a <= until]

    def longest(what: list, since: float, until: float) -> float:
        return round(max((b - a for a, b in between(what, since, until)), default=until - since), 3)

    def had(since: float, until: float) -> dict:
        inside = [at for at in used if since - SAMPLED_S <= at[0] <= until + SAMPLED_S]
        return {name: round((inside[-1][1][name] - each) / (inside[-1][0] - inside[0][0]), 2) for name, each in inside[0][1].items()} if len(inside) > 1 else {}
    seen = [truth for truth in truths if begins <= truth.at <= ends]
    return {"kind": kind, "took": had(begins, ends), "seconds": round(ends - begins, 1), "longest_s": longest(beats, begins, ends), "beginning_s": longest(beats, turned, begins),
            "bare_s": longest(bare, begins, ends), "blind_s": longest([truth.at for truth in truths], begins, ends),
            "gaps": [{"at_s": round(a - begins, 1), "s": round(b - a, 3), "moved": span(moved, a - 0.5, a) > MOVES_RAD,
                      "went_on": span(moved, b, b + 3.0) > MOVES_RAD, "had": had(a, b)}
                     for a, b in between(beats, begins, ends) if b - a >= TOLD_S],
            "stopped_for": sorted({truth.latch for truth in seen} - {0}),
            "moved_s": 0.5 * sum(span(moved, begins + at / 2, begins + at / 2 + 0.5) > MOVES_RAD for at in range(int((ends - begins) / 0.5))),
            "worked": worked}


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
