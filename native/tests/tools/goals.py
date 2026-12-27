# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Where the board told the servos to go, off the servo bus itself: every goal it wrote, on its own clock (spec C, C4-09).
``since = goals.now()`` and later ``goals.after(since)``. Nothing here asks the bridge, the arm link or the board's STATE.
``sweep``: a recording in which a movement that is missing is a way that is missing."""

from __future__ import annotations

import math
from typing import NamedTuple

GOAL = 42                                        # the servos' register, two bytes
STILL_RAD = 0.03                                 # what a torque-on may do: the goal goes where the servo stands


HOME = [0.0, 0.64, 0.64, 0.0, 0.0, 0.9]
SWEEP_RAD_S = 0.3


def sweep(seconds: float, begins: float = 0.0, rad_s: float = SWEEP_RAD_S) -> dict:
    """The base swings to and fro in front of the arm at one speed."""
    base, way, points = begins, 1 if begins <= 0 else -1, []
    for frame in range(round(25 * seconds) + 1):
        points.append([base, *HOME[1:], frame / 25])
        if abs(base + way * rad_s / 25) > 0.9:
            way = -way
        base += way * rad_s / 25
    return {"fps": 25, "points": points}


class Written(NamedTuple):
    t_s: float                                   # the board's time
    joint: int
    rad: float


class Since(NamedTuple):
    """A moment, and where the goals stood then: a board that holds writes none, and the next one may be anywhere."""

    index: int
    stood: tuple


class Goals:
    def __init__(self, arm, lock) -> None:
        self._arm, self._lock = arm, lock

    def now(self) -> Since:
        with self._lock:
            return Since(len(self._arm.write_log), tuple((servo.goal() - 2048) * 2 * math.pi / 4096 for servo in self._arm.servos))

    def standing(self) -> list:
        from edubotics_boardproto import convert

        with self._lock:
            return [convert.tick_to_rad(servo.goal(), 1) for servo in self._arm.servos]

    def after(self, since: Since) -> list:
        with self._lock:
            records = self._arm.write_log[since.index:]
        return [Written(record.t_us / 1e6, record.sid - 1, ((data[0] | data[1] << 8) - 2048) * 2 * math.pi / 4096)
                for record in records if record.addr <= GOAL and len(data := record.data[GOAL - record.addr:][:2]) == 2]

    def largest_step(self, since: Since) -> float:
        """In radians, from one goal of a joint to its next."""
        last, largest = list(since.stood), 0.0
        for written in self.after(since):
            largest = max(largest, abs(written.rad - last[written.joint]))
            last[written.joint] = written.rad
        return largest

    def longest_rest(self, since: Since, joint: int = 0) -> float:
        """The longest time that joint's goal stood still between two that differ."""
        written = [goal for goal in self.after(since) if goal.joint == joint]
        changes = [b.t_s for a, b in zip(written, written[1:]) if a.rad != b.rad]
        return max((b - a for a, b in zip(changes, changes[1:])), default=float("inf"))

    def moves(self, since: Since) -> list:
        """The board's times at which some joint was sent farther than ``STILL_RAD`` from where its goal stood."""
        return [written.t_s for written in self.after(since) if abs(written.rad - since.stood[written.joint]) > STILL_RAD]
