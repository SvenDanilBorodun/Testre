# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""An interrupted motion is over (spec C, C4-09; ``D-20261225-an-interrupted-motion-is-over``; the owner's PLAN §2.4 „Stop and
hold“). The node plans each piece from the end of the one before, so after a piece that never arrived every later one begins
where the arm is not. What must hold, whatever interrupts and whatever moves: no goal moves any more until „Roboter
aktivieren“ has gone through, and the motion ends as failed.

The node's own hand control, playback and program manager run here (``moving_node``), over the product's arm link process and
spec B's board; the oracle reads the servo bus (``goals``)."""

from __future__ import annotations

import os
from pathlib import Path
import signal
import sys
import threading
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import product_path  # noqa: E402,F401  (the app's roots)
from edubotics_robot import texts_de as ours  # noqa: E402
from test_arm_bridge_backlog import A_PROCESS_THAT_STOPS, OnAWire  # noqa: E402

pytestmark = pytest.mark.stack
ON_THE_BOARD = pytest.mark.skipif(sys.platform == "win32", reason="spec B's soft board needs a C compiler")
STEP_RAD = 0.03                                  # a sweep of 0.3 rad/s makes 0.003 of them in a cycle
RUNS_OUT_S = 1.2                                 # a board nobody reaches ends the piece it has


class Class:
    """A robot in a lesson: activated, and the node can move it."""

    def __init__(self) -> None:
        from goals import Goals
        from moving_node import MovingServer, Student

        self.wire = OnAWire(server=MovingServer)
        self.wire.__enter__()
        self.rig, self.robot = self.wire.rig, self.wire.robot
        self.goals = Goals(self.robot.arm, self.robot._wire.lock)
        self.student = Student(self.rig)
        self.rig.until(lambda: self.rig.bridge.readings.newest and self.rig.bridge.readings.newest.torqued)
        self.rig.until(self.rig.server.communicator.get_latest_follower_joints)
        self.activates()

    def activates(self) -> None:
        self.rig.until(lambda: self.rig.activate().success)
        self.rig.state("active")

    def moving(self) -> int:
        """In the middle of a motion; where the bus' record stands."""
        since = self.goals.now()
        self.rig.until(lambda: self.goals.moves(since))
        time.sleep(1.4)                          # in its second piece, or its third
        return self.goals.now()

    def cable_out(self, seconds: float) -> None:
        self.robot.unplug()
        time.sleep(seconds)
        self.robot.plug()

    def is_over(self, since: int, for_s: float = 5.0) -> None:
        """No jump, no goal after the piece the board had, and the rail is shut."""
        time.sleep(for_s)
        assert self.goals.largest_step(since) < STEP_RAD, "the goal jumped"
        begun = self.goals.after(since)[0].t_s if self.goals.after(since) else 0.0
        moved = self.goals.moves(since)
        assert not moved or moved[-1] - begun < RUNS_OUT_S, f"it went on by itself for {moved[-1] - begun:.1f} s"
        assert self.rig.states[-1]["state"] == "failed", self.rig.states[-1]

    def close(self) -> None:
        self.wire.__exit__(None, None, None)


@pytest.fixture
def lesson():
    made = Class()
    yield made
    made.close()


def begins(lesson, what: str) -> None:
    if what == "a playback":
        assert lesson.student.plays().success
    else:
        assert lesson.student.starts(("replay",), ("home",)).success


@ON_THE_BOARD
@pytest.mark.parametrize("what", ["a playback", "a program"])
@pytest.mark.parametrize("out_s", [0.02, 0.3, 1.5])
def test_the_cable_was_out_for_a_moment(lesson, what, out_s):
    begins(lesson, what)
    since = lesson.moving()
    lesson.cable_out(out_s)
    lesson.is_over(since)
