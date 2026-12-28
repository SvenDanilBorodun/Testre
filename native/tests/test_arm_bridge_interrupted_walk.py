# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whatever interrupts whatever moves, at every moment and in any order (spec C, C4-09;
``D-20261225-an-interrupted-motion-is-over``). A lesson at random: programs, playbacks, jogs, hand guiding, the student's own
stop, a press on „Roboter aktivieren“ at any time; and between them cables, lost and late answers, the STOP key, restarts, silent servos,
a PC that stands still, somebody else at the torque.

What must hold, by an oracle that sees each movement, and on the board each goal in the moment the servo gets it: no goal is far from
where the arm stands; from an interruption to the end of the next activation nothing of the node's moves the arm; every program
ends once, and as finished only if nothing interrupted it. ``EDUBOTICS_WALK_ROUNDS`` makes it longer (a night's run)."""

from __future__ import annotations

import collections
import os
from pathlib import Path
import random
import sys
import threading
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import product_path  # noqa: E402,F401  (the app's roots)
from edubotics_robot import texts_de as ours  # noqa: E402
from goals import HOME  # noqa: E402

pytestmark = pytest.mark.stack
ROUNDS = int(os.environ.get("EDUBOTICS_WALK_ROUNDS", "12"))
FAR_RAD = 0.06                                   # a jog of 1.6 rad/s goes 0.016 in a cycle, and a movement begins where the last one ended
RUNS_OUT_S = 1.4                                 # what a board nobody reaches still does

MOTIONS = ("a playback", "a program", "a program that waits", "a jog", "a simulator run", "nothing")
STOPS = ("the cable", "a lost answer", "a late answer", "the key", "a restart", "silent servos", "a standstill", "an off", "off and on")
STUDENT = ("its own stop", "a stop by hand", "an activation", "hand guiding", "nothing at all")
LATE_S = 0.6


class OnTheFake:
    """Every movement is judged as it is handed over: where it begins, and whether anything may move the arm now."""

    def __init__(self) -> None:
        from bridge_rig import Rig
        from fake_link import FakeLink
        from moving_node import MovingServer

        self.link, self.wrong, self.shut = FakeLink(HOME), [], ""
        self.rig = Rig(self.link, server=MovingServer)
        takes = self.link.trajectory

        def judged(names, points, purpose, stops, unless):
            stands, shut = self.link.stands(), self.shut
            answer = takes(names, points, purpose, stops, unless)
            if answer.ok and not answer.overtaken and purpose == "program":
                far = max(abs(a - b) for a, b in zip(points[0][1], stands))
                if shut or far > FAR_RAD:
                    self.wrong.append((shut, round(far, 3)))
            return answer
        self.link.trajectory = judged
        for name in ("trajectory", "energise", "mode", "setpoint"):
            setattr(self.link, name, self.in_turn(name, getattr(self.link, name)))
        self.rig.__enter__()

    def in_turn(self, name: str, asks):
        """Whatever changes what the board does is asked for in the rail's turn, or it falls beside a movement."""
        def asked(*given):
            if not self.rig.bridge.rail._lock.locked():
                self.wrong.append((self.shut, f"{name} out of turn"))
            return asks(*given)
        return asked

    def the_cable(self, seconds: float) -> None:
        self.link.link_state("lost", "absent", "no_board")
        time.sleep(seconds)
        self.link.link_state("ok", "absent", "ok")

    def a_lost_answer(self) -> None:
        self.link.lose("trajectory")

    def a_late_answer(self) -> None:
        self.link.holds_back("trajectory", LATE_S)

    def the_key(self) -> None:
        self.link.latch("stop_key")

    def a_restart(self) -> None:
        self.link.restart(holding=self.link.state != "limp")

    def silent_servos(self, seconds: float) -> None:
        self.link.latch("bus_fault", sample=False)
        time.sleep(seconds)

        def again() -> None:
            self.link.latches -= {"bus_fault"}
            self.link.sampling = True
        self.link.on_its_thread(again)
        self.link.say("bus_ok")

    def close(self) -> None:
        self.rig.__exit__(None, None, None)


class OnABoard:
    """The product's arm link process and spec B's board; every goal is judged as its servo gets it."""

    def __init__(self) -> None:
        from moving_node import MovingServer
        from test_arm_bridge_backlog import OnAWire

        self.wire = OnAWire(server=MovingServer)
        self.wire.__enter__()
        from edubotics_devboard import feetech_sim           # its path is the stand's
        self.rig, self.robot = self.wire.rig, self.wire.robot
        self.wrong, self._shut, self._stood = [], "", {}
        walk = self

        class Judge(feetech_sim.Rule):
            def on_write(self, sim, servo, addr, data) -> bool:
                if addr <= 42 < addr + len(data) - 1:
                    goal = data[42 - addr] | data[43 - addr] << 8
                    far = min(abs(goal - servo.goal()), abs(goal - servo.reading())) * 6.28318 / 4096
                    moved = abs(goal - walk._stood.get(servo.id, goal)) * 6.28318 / 4096
                    if far > FAR_RAD or walk._shut and moved > FAR_RAD and abs(goal - servo.reading()) * 6.28318 / 4096 > 0.02:
                        walk.wrong.append((walk._shut, servo.id, round(far, 3), round(moved, 3)))
                return False
        with self.robot._wire.lock:
            self.robot.arm.add_rule(Judge())

    @property
    def shut(self) -> str:
        return self._shut

    @shut.setter
    def shut(self, why: str) -> None:
        with self.robot._wire.lock:
            self._shut, self._stood = why, {servo.id: servo.goal() for servo in self.robot.arm.servos}

    def the_cable(self, seconds: float) -> None:
        self.robot.unplug()
        time.sleep(seconds)
        self.robot.plug()

    def a_lost_answer(self) -> None:
        with self.robot._wire.lock:
            self.robot.board.answer_late("TRAJ", None)

    def a_late_answer(self) -> None:
        with self.robot._wire.lock:
            self.robot.board.answer_late("TRAJ", LATE_S * 1e6)

    def the_key(self) -> None:
        for down in (True, False):
            with self.robot._wire.lock:
                self.robot.board.io0_low = down
            time.sleep(0.15)

    def a_restart(self) -> None:
        with self.robot._wire.lock:
            self.robot.board.reset()

    def silent_servos(self, seconds: float) -> None:
        for silent in (True, False):
            with self.robot._wire.lock:
                for servo in self.robot.arm.servos:
                    self.robot.arm.set_silent(servo.id, silent)
            time.sleep(seconds if silent else 0.0)

    def close(self) -> None:
        self.wire.__exit__(None, None, None)


class Lesson:
    def __init__(self, arm, seed: int) -> None:
        from moving_node import Student

        self.arm, self.rig, self.random = arm, arm.rig, random.Random(seed)
        self.student, self.node = Student(self.rig), self.rig.server
        self.programs = 0
        self.seen: collections.Counter = collections.Counter()
        self.jogs: list = []                     # threads whose answer is awaited
        self.rig.until(self.node.communicator.get_latest_follower_joints)

    def is_active(self) -> bool:
        return self.rig.states[-1]["state"] == "active" and not self.rig.bridge.rail.shut_de

    def activates(self) -> None:
        """Until it is: after a restart, or while a key is remembered, a press is refused or fails."""
        end = time.monotonic() + 90
        while True:
            assert time.monotonic() < end, (self.rig.states[-1], list(self.seen.elements())[-6:])
            self.arm.shut = ""                   # the way home may move it now
            if self.rig.activate().success:
                self.rig.until(lambda: self.rig.states[-1]["state"] != "activating", 40)
                if self.is_active():
                    return
            time.sleep(0.2)

    def moves(self, what: str) -> None:
        if what == "a playback":
            self.student.plays(self.random.choice([3, 30]))      # the board has 17 s of it in hand
        elif what == "a jog":
            def asks() -> None:
                shut = bool(self.rig.bridge.rail.shut_de)
                said = self.student.jogs(self.random.choice([-0.4, 0.4]), 2.0)
                assert not (said.success and shut), "done, and the rail was shut when it began"
            self.jogs.append(threading.Thread(target=asks, daemon=True))
            self.jogs[-1].start()
        elif what != "nothing":
            self.programs += 1
            blocks = [("wait", 1.5), ("home",), ("replay",)] if what == "a program that waits" else [("replay",), ("home",)]
            said = self.student.starts(*blocks, seconds=3, simulated=what == "a simulator run", name=f"p{self.programs}")
            self.programs -= not said.success

    def is_stopped(self, what: str) -> None:
        from std_srvs.srv import SetBool

        seconds = self.random.choice([0.05, 0.4, 1.5])
        if what == "the cable":
            self.arm.the_cable(seconds)
        elif what == "a lost answer":
            self.arm.a_lost_answer()
        elif what == "a late answer":
            self.arm.a_late_answer()
        elif what == "the key":
            self.arm.the_key()
        elif what == "a restart":
            self.arm.a_restart()
        elif what == "silent servos":
            self.arm.silent_servos(1.4)
        elif what == "a standstill":
            self.node.sees = False
            time.sleep(self.random.choice([0.4, 1.6]))
            self.node.sees = True
        else:
            self.rig.call(SetBool, "/v1/set_torque", data=False)
            if what == "off and on":
                self.rig.call(SetBool, "/v1/set_torque", data=True)

    def does(self, what: str) -> None:
        if what == "its own stop":
            self.student.stops()
        elif what == "a stop by hand":
            self.student.guides(False)
        elif what == "an activation":
            self.rig.activate()
        elif what == "hand guiding":
            self.student.guides(True)
            self.student.guides(False)

    def round(self) -> None:
        moves, stops, does = self.random.choice(MOTIONS), self.random.choice(STOPS), self.random.choice(STUDENT)
        self.seen.update((moves, stops, does))
        if not self.is_active():
            self.activates()
        self.moves(moves)
        time.sleep(self.random.uniform(0.0, 2.2))
        if self.random.random() < 0.3:
            self.does(does)
        self.is_stopped(stops)
        time.sleep(RUNS_OUT_S)
        if self.rig.bridge.rail.shut_de and self.rig.states[-1]["state"] == "failed":
            self.seen["shut"] += 1
            self.arm.shut = f"{moves}, {stops}, {does}"
            self.moves(self.random.choice(MOTIONS))              # and what is begun now moves nothing either
            time.sleep(self.random.uniform(0.0, 1.5))
        assert self.arm.wrong == [], (moves, stops, does, self.arm.wrong[:3])

    def ends(self) -> None:
        self.arm.shut = ""
        for jog in self.jogs:
            jog.join(60)
            assert not jog.is_alive()
        self.rig.until(lambda: not self.node.on_workflow and self.node._manual_replay_thread is None, 60)
        self.activates()
        time.sleep(1.5)
        assert self.arm.wrong == []
        for number in range(1, self.programs + 1):
            (phase, sentence_de), = self.student.ends(f"p{number}")
            assert phase != "error" or "aktivier" in sentence_de or sentence_de == ours.NOT_WHILE_ACTIVATING_DE, sentence_de
        assert not self.node._manual_lock.locked() and not self.rig.bridge.rail.claimed


def walks(arm, seed: int, rounds: int) -> Lesson:
    try:
        lesson = Lesson(arm, seed)
        for _ in range(rounds):
            lesson.round()
        lesson.ends()
        return lesson
    finally:
        arm.close()


@pytest.mark.parametrize("seed", range(3))
def test_no_motion_goes_on_after_it_was_interrupted(seed):
    lesson = walks(OnTheFake(), seed, ROUNDS)
    assert lesson.seen["shut"] >= ROUNDS / 4 and lesson.programs


def test_no_goal_moves_after_an_interruption_on_the_board():
    lesson = walks(OnABoard(), 7, ROUNDS)
    assert lesson.seen["shut"] >= ROUNDS / 4 and lesson.programs
