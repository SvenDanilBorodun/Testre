# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whole movements (spec C, C6-01b) and the board's own stops with the arm link's patience (spec B, B11), both at once: over the real
client, the arm link's process and spec B's board. Each has its own tests; here is what neither shows alone.

The first answer to a movement comes 0.9 s late, as from a PC that stands still: the arm link asks again for up to a second, the movement
is at the arm all the while, and „Stopp“ falls into that. And the board ends a movement it has whole: what the next one names is the
count of that stop."""

from __future__ import annotations

import math
from pathlib import Path
import sys
import threading
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import product_path  # noqa: E402,F401  (the app's roots)
import bridge_rig  # noqa: E402
from edubotics_boardproto import texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402
from test_arm_bridge_interrupted import HOME, a_lesson  # noqa: E402

pytestmark = pytest.mark.stack
LATE_US = 900_000
MOTIONS = ["a program", "a jog", "a playback", "the way home"]
STEP_RAD = 0.03


def answers_late(lesson) -> None:
    with lesson.robot._wire.lock:
        lesson.robot.board.answer_late("TRAJ", LATE_US)


def begins(lesson, what: str) -> list:
    """About ten seconds of it; a jog and the way home are what they are. What it answers comes into the list."""
    ends: list = []

    def asks(how) -> None:
        threading.Thread(target=lambda: ends.append((said := how(), said.success)[1]), daemon=True).start()
    if what == "a program":
        assert lesson.student.starts(("replay",), ("home",), seconds=10).success
    elif what == "a playback":
        assert lesson.student.plays(10).success
    elif what == "a jog":
        asks(lambda: lesson.student.jogs(0.9, 5.0))
    else:
        asks(lesson.student.goes_home)
    return ends


def is_whole(lesson, what: str, ends: list) -> None:
    if what == "a program":
        assert lesson.rig.until(lesson.student.ends, 40)[-1:] == [("finished", "")]
    elif what == "a playback":
        lesson.rig.until(lambda: lesson.rig.server._manual_replay_thread is None, 40)
    else:
        assert lesson.rig.until(lambda: ends, 40) == [True]


def says_nothing(lesson) -> None:
    assert not any(lesson.rig.notices()) and not lesson.rig.bridge.rail.shut_de and lesson.rig.states[-1]["state"] == "active"


def the_next_one_runs(lesson, name: str) -> None:
    assert lesson.student.starts(("home",), name=name).success
    assert lesson.rig.until(lambda: lesson.student.ends(name)) == [("finished", "")]
    assert lesson.goals.standing()[:5] == pytest.approx(HOME[:5], abs=0.01)


@a_lesson
def test_a_movement_whose_first_answer_is_late_is_whole(lesson):
    for number, what in enumerate(MOTIONS):
        if what == "the way home":
            assert lesson.student.jogs(0.9, 1.0).success
        since = lesson.goals.now()
        answers_late(lesson)
        is_whole(lesson, what, begins(lesson, what))
        assert lesson.goals.moves(since) and lesson.goals.largest_step(since) < STEP_RAD, what
        says_nothing(lesson)
        the_next_one_runs(lesson, f"behind it {number}")


@a_lesson
def test_stopp_in_that_pause_and_the_next_one(lesson):
    for number, what in enumerate(MOTIONS):
        if what == "the way home":
            assert lesson.student.jogs(0.9, 1.0).success
        since = lesson.goals.now()
        answers_late(lesson)
        begins(lesson, what)
        lesson.rig.until(lambda: lesson.rig.bridge.rail._lock.locked() and lesson.rig.bridge.rail.generation == lesson.rig.bridge.rail._movement)
        time.sleep(0.4)
        assert (lesson.student.stops() if what == "a program" else lesson.student.guides(False)).success
        rests = lesson.goals.now()
        time.sleep(1.5)
        assert lesson.rig.bridge.readings.newest.state == "hold" and lesson.goals.moves(rests) == [], what
        assert lesson.goals.largest_step(since) < STEP_RAD, what
        if what == "a program":
            assert lesson.rig.until(lesson.student.ends)[-1:] == [("stopped", "")]
        says_nothing(lesson)
        the_next_one_runs(lesson, f"behind it {number}")


@pytest.mark.parametrize("what", ["a program", "a playback", "a jog"])
@a_lesson
def test_servos_that_fall_silent_in_a_whole_movement_end_it_and_the_activation_brings_it_back(lesson, what):
    """The board has the whole path in hand and ends it itself, before a goal goes far from where a servo has heard one last: 9 degrees,
    and the step to it shows when they hear again. After the second of a bus fault it would be 20."""
    begins(lesson, what)
    since = lesson.moving()
    lesson.silence(True)                         # until it is ended: 0.5 s was just enough here and 0.43 on Windows was not
    state = lesson.rig.until(lambda: lesson.rig.states[-1]["state"] == "failed" and lesson.rig.states[-1])
    lesson.silence(False)
    rests = lesson.goals.now()
    time.sleep(1.5)
    assert lesson.goals.moves(rests) == [] and lesson.goals.largest_step(since) < math.radians(12)
    assert lesson.rig.notices() == [state["message"], ours.SERVOS_ANSWER_AGAIN_DE] and state["message"] == lesson.rig.bridge.rail.shut_de
    if what == "a program":
        (phase, sentence_de), = lesson.rig.until(lesson.student.ends)
        assert (phase, sentence_de) == ("error", ours.plain(state["message"]))
    assert not lesson.student.jogs(0.1, 0.4).success
    lesson.activates()
    the_next_one_runs(lesson, "behind the activation")


@a_lesson
def test_an_off_in_a_whole_movement_and_the_activation_behind_it(lesson):
    from std_srvs.srv import SetBool

    begins(lesson, "a program")
    lesson.moving()
    assert lesson.rig.call(SetBool, "/v1/set_torque", data=False).success
    assert lesson.rig.until(lambda: lesson.rig.bridge.readings.newest.state) == "limp"
    (phase, sentence_de), = lesson.rig.until(lesson.student.ends)
    assert phase == "error" and lesson.rig.notices() == [ours.ARM_LET_GO_DE]
    lesson.activates()
    the_next_one_runs(lesson, "behind the activation")


@a_lesson
def test_the_stop_key_in_a_whole_movement_is_named_and_the_activation_clears_that_one(lesson):
    begins(lesson, "a program")
    lesson.moving()
    lesson.presses_the_key()
    assert lesson.rig.until(lesson.student.ends) == [("error", ours.plain(ours.over(texts_de.sentence("stop_key"))))]
    assert lesson.rig.notices() == [ours.over(texts_de.sentence("stop_key"))]
    lesson.activates()
    the_next_one_runs(lesson, "behind the activation")


@a_lesson
def test_a_cloud_run_between_two_whole_movements(lesson):
    """A row is one setpoint and no movement; and what comes behind the run is whole again."""
    rig, server = lesson.rig, lesson.rig.server
    the_next_one_runs(lesson, "before the run")
    server.start_a_run()
    for step in range(40):
        server.rail.publish(bridge_rig.message([(0, [0.004 * step, *HOME[1:]])]))
        time.sleep(0.033)
    rig.until(lambda: rig.bridge.readings.newest.state == "setpoint")
    server._end()
    rig.until(lambda: rig.bridge.readings.newest.state == "hold")
    assert lesson.goals.standing()[0] > 0.1
    since = lesson.goals.now()
    answers_late(lesson)
    is_whole(lesson, "a program", begins(lesson, "a program"))
    assert lesson.goals.largest_step(since) < STEP_RAD
    says_nothing(lesson)
