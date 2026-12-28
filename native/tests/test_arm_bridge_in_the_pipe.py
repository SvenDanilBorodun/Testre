# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What lies in the pipe of an arm link that stands still (spec C, C4-09; ``Rail.take_back``).

Somebody asks for a movement or for the torque, nobody answers, and the student reads that nothing came of it. Then the arm link goes on
and finds the order in its pipe. The board has only held meanwhile: it has latched nothing, its count of stops fits, and it would do as
it is told. What must hold for whoever asked, a click, „Roboter aktivieren“, a way to the leader, a model, „Arm festsetzen“: **after
the student has read that it is over the arm neither moves nor comes under power, and his next press goes through.**

The product's arm link is a process of its own here and really stands still. The first readings after that are old ones, a hundred for each
second it stood. A quick PC works through them in no time and saw nothing of this; so here each one costs what it cost GitHub's Windows."""

from __future__ import annotations

from pathlib import Path
import sys
import threading
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import product_path  # noqa: E402,F401  (the app's roots)
from bridge_rig import Rig, message  # noqa: E402
from fake_link import FakeLink  # noqa: E402
import family  # noqa: E402
import led_arm  # noqa: E402
from test_arm_bridge_interrupted import HOME, a_lesson  # noqa: E402
from test_robot_tier_boot import tier_environment  # noqa: E402
import test_v1_runs_a_model as models  # noqa: E402
import a_cloud  # noqa: E402
from edubotics_robot.arm_bridge import driver  # noqa: E402
from edubotics_robot.arm_bridge.readings import Readings  # noqa: E402

pytestmark = pytest.mark.stack
READING_COSTS_S = 0.0017
MOVED_RAD = 0.01                                 # six steps of a servo: a stop may come some milliseconds behind the movement


@pytest.fixture
def a_slow_pc(monkeypatch):
    """Each reading costs this process as much as on GitHub's Windows, once the test says so."""
    takes = Readings.on_sample

    def slowly(self, sample) -> None:
        by = time.perf_counter() + READING_COSTS_S
        while time.perf_counter() < by:
            time.sleep(0)
        takes(self, sample)
    return lambda: monkeypatch.setattr(Readings, "on_sample", slowly)


class Asked:
    """The bridge asks the arm link for ``what``, and is held in that moment until ``goes``: so the arm link can stand still first."""

    def __init__(self, link, monkeypatch, what: str) -> None:
        self._is_asked, self._goes, self.answers = threading.Event(), threading.Event(), []
        asks = getattr(link, what)

        def late(*given):
            if self._goes.is_set():
                return asks(*given)
            self._is_asked.set()
            assert self._goes.wait(30)
            self.answers.append(asks(*given))
            return self.answers[-1]
        monkeypatch.setattr(link, what, late)

    def lies_in_the_pipe(self) -> None:
        """Right after the arm link has come to stand still."""
        self._goes.set()

    def __enter__(self) -> "Asked":
        assert self._is_asked.wait(30)
        return self

    def __exit__(self, *exc) -> None:
        self._goes.set()


def went(lesson, since) -> float:
    """How far any goal is, at the most, from where it stood at ``since``."""
    return max([abs(goal.rad - since.stood[goal.joint]) for goal in lesson.goals.after(since)] or [0.0])


def limp(lesson) -> bool:
    with lesson.robot._wire.lock:
        return not any(servo.reg[40] for servo in lesson.robot.arm.servos)


# ── a click ──────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("rad, seconds, stood_s", [(0.8, 4.0, 1.6), (0.8, 4.0, 2.8), (0.6, 1.0, 2.8)])
@a_lesson
def test_a_movement_that_lay_in_the_pipe_while_the_board_only_held_moves_nothing(lesson, a_slow_pc, record_property, rad, seconds, stood_s):
    """The short one ran to its end: the bridge braked what it saw move, and saw it when all was over."""
    a_slow_pc()
    ends: list = []
    with family.standing_still(lesson.wire.arm_link.pid):
        time.sleep(0.1)
        threading.Thread(target=lambda: ends.append(lesson.student.jogs(rad, seconds)), daemon=True).start()
        lesson.rig.until(lambda: lesson.rig.bridge.rail.shut_de)
        time.sleep(stood_s - 1.0)
        since = lesson.goals.now()
    lesson.rig.until(lambda: ends)
    time.sleep(seconds + 1.5)
    record_property("went_rad", round(went(lesson, since), 4))
    assert went(lesson, since) < MOVED_RAD, f"of {rad} rad"
    assert not ends[0].success and len(lesson.rig.notices()) == 1 and lesson.rig.states[-1]["state"] == "failed"
    lesson.activates()
    lesson.stands_at_home(1.0)
    assert lesson.student.jogs(0.2, 1.0).success


# ── „Roboter aktivieren“ ─────────────────────────────────────────────────────────────────────────────────────

@a_lesson
def test_a_way_home_the_card_has_given_up_moves_nothing(lesson, a_slow_pc, monkeypatch, record_property):
    """The card says „fehlgeschlagen“, and the arm drove home behind it. The student presses again as soon as he can: that one goes home."""
    assert lesson.student.jogs(0.8, 2.0).success
    a_slow_pc()
    asked = Asked(lesson.rig.bridge.rail._link, monkeypatch, "trajectory")
    assert lesson.rig.activate().success
    with asked, family.standing_still(lesson.wire.arm_link.pid):
        since = lesson.goals.now()
        asked.lies_in_the_pipe()
        lesson.rig.until(lambda: lesson.rig.states[-1]["state"] == "failed", 20)
        time.sleep(0.3)
    time.sleep(4.0)
    record_property("went_rad", round(went(lesson, since), 4))
    assert asked.answers[0].code == "busy" and went(lesson, since) < MOVED_RAD, "of 0.8 rad"
    assert lesson.rig.states[-1]["state"] == "failed" and lesson.rig.bridge.rail.shut_de


@a_lesson
def test_a_way_home_that_comes_out_of_the_pipe_in_time_is_one(lesson, monkeypatch):
    """Nobody has given it up: its answer was lost, the arm comes home, and nothing brakes it."""
    assert lesson.student.jogs(0.8, 2.0).success
    asked = Asked(lesson.rig.bridge.rail._link, monkeypatch, "trajectory")
    assert lesson.rig.activate().success
    with asked, family.standing_still(lesson.wire.arm_link.pid):
        asked.lies_in_the_pipe()
        time.sleep(2.6)
    lesson.rig.state("active", 20)
    assert asked.answers[0].code == "busy" and lesson.goals.standing() == pytest.approx(HOME, abs=0.01)
    lesson.stands_at_home(1.0)


@pytest.mark.parametrize("what", ["a click", "a way home", "the torque"])
@a_lesson
def test_who_presses_again_at_once_is_not_stopped_for_the_press_before(lesson, a_slow_pc, monkeypatch, what):
    """From the very moment the arm link goes on, as fast as somebody can press. The stop that keeps the old order away comes before all that
    this press asks for, and never behind it."""
    link, bridge = lesson.rig.bridge.rail._link, lesson.rig.bridge
    if what == "the torque":
        assert lesson.student.guides(True).success
        lesson.rig.until(lambda: limp(lesson))
    else:
        assert lesson.student.jogs(0.8, 2.0).success
    a_slow_pc()
    asked = Asked(link, monkeypatch, "energise" if what == "the torque" else "trajectory")
    if what == "a click":
        threading.Thread(target=lambda: lesson.student.jogs(-0.6, 1.0), daemon=True).start()
    else:
        assert what == "the torque" or lesson.rig.activate().success
    if what == "the torque":
        threading.Thread(target=lesson.rig.activate, daemon=True).start()
    with asked, family.standing_still(lesson.wire.arm_link.pid):
        asked.lies_in_the_pipe()
        lesson.rig.until(lambda: lesson.rig.states[-1]["state"] == "failed", 20)
    pressed = 0
    while not lesson.rig.activate().success:     # „der Arm ist nicht zu sehen“, until the first reading that is not an old one
        pressed += 1
        assert pressed < 400
    since = lesson.goals.now()
    state = lesson.rig.until(lambda: lesson.rig.states[-1]["state"] in ("active", "failed") and lesson.rig.states[-1], 30)
    assert (state["state"], state["message"]) == ("active", driver.agent.MSG_ACTIVE), "in one go"
    assert lesson.goals.standing() == pytest.approx(HOME, abs=0.01) and lesson.goals.largest_step(since) < 0.05
    assert lesson.student.jogs(0.2, 1.0).success and not bridge.rail.shut_de


# ── the torque ───────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("press", ["Arm festsetzen", "Roboter aktivieren"])
@a_lesson
def test_a_torque_on_nobody_answered_leaves_the_arm_limp(lesson, monkeypatch, press):
    """The student has read that it came to nothing and has the arm in his hands. He presses again, and then it comes."""
    from std_srvs.srv import SetBool

    def presses() -> bool:
        return (lesson.rig.call(SetBool, "/v1/set_torque", data=True) if press == "Arm festsetzen" else lesson.rig.activate()).success
    assert lesson.student.guides(True).success
    lesson.rig.until(lambda: limp(lesson))
    asked, said = Asked(lesson.rig.bridge.rail._link, monkeypatch, "energise"), []
    threading.Thread(target=lambda: said.append(presses()), daemon=True).start()
    with asked, family.standing_still(lesson.wire.arm_link.pid):
        asked.lies_in_the_pipe()
        lesson.rig.until(lambda: said, 20)
        time.sleep(0.3)
    looks = []
    for _ in range(200):
        looks.append(limp(lesson))
        time.sleep(0.01)
    assert said == [False] and asked.answers[0].code == "busy" and all(looks), "it came under power in his hands"
    lesson.rig.until(presses, 10)
    lesson.rig.until(lambda: lesson.rig.bridge.readings.newest.torqued)


# ── the leader and a model: whole processes ──────────────────────────────────────────────────────────────────

HOLDS = """
import os, time
from edubotics_robot.arm_bridge.link_adapter import LinkAdapter
asks = LinkAdapter.{what}
def late(self, *given):
    if {word!r} in given and not os.path.exists({asked!r}):
        open({asked!r}, "w").close()
        while not os.path.exists({goes!r}):
            time.sleep(0.002)
    return asks(self, *given)
LinkAdapter.{what} = late
"""


class InTheTier:
    """As ``Asked``, for the robot tier's own process. ``word``: one of the request's."""

    def __init__(self, folder: Path, what: str, word: str) -> None:
        self._asked, self._goes = folder / "asked", folder / "goes"
        self.before = HOLDS.format(what=what, word=word, asked=str(self._asked), goes=str(self._goes))

    def lies_in_the_pipe_of(self, lesson):
        lesson.tier.until(self._asked.exists, 30.0)
        still = family.standing_still(lesson.arm_link.process.pid)
        still.__enter__()
        self._goes.touch()
        return still


def furthest_since(lesson, since: float) -> float:
    way = [pose for at, pose in lesson.follower if at > since]
    return max(led_arm.furthest(pose, way[0]) for pose in way)


def kernel(lesson) -> str:
    with lesson._port.lock:
        lesson._port._run_due()
        return lesson._board.view()["state_name"]


class Away:
    """A leader held still, a good way beside the arm."""

    def at(self, _moment: float) -> list:
        return [0.7, *led_arm.START[1:]]


@pytest.mark.parametrize("press", ["Leader verbinden", "Roboter aktivieren"])
def test_a_way_to_the_leader_nobody_answered_moves_nothing(tmp_path, press):
    held = InTheTier(tmp_path, "trajectory", "sync_glide")
    with led_arm.Lesson(tier_environment(tmp_path), hand=Away(), before=held.before) as lesson:
        tier = lesson.tier
        if press == "Leader verbinden":
            assert lesson.presses_leader("disable")["ok"]
            assert tier.call("/edubotics/activate")["success"]
            tier.state("active", 30.0)
            number = lesson.asks_leader("enable")
        else:
            assert tier.call("/edubotics/activate")["success"]
        still = held.lies_in_the_pipe_of(lesson)
        try:
            if press == "Leader verbinden":
                assert lesson.leader_answers(number)["ok"] is False
            else:
                tier.state("failed", 30.0)
            time.sleep(0.3)
            since = time.monotonic()
        finally:
            still.__exit__(None, None, None)
        time.sleep(4.0)
        assert furthest_since(lesson, since) < MOVED_RAD, "of 0.7 rad"
        assert kernel(lesson) == "hold"
        if press == "Leader verbinden":          # the robot is active, and the leader leads with the next press
            assert lesson.presses_leader("enable")["ok"]
        else:
            lesson.leads()
        tier.until(lambda: lesson.behind() < 0.05)
        time.sleep(1.0)
        assert kernel(lesson) == "teleop", "nothing stops it for the press before"


def test_a_model_whose_first_order_nobody_answered_moves_nothing(tmp_path):
    """The run ends with a sentence, and the next one has the arm."""
    held = InTheTier(tmp_path, "mode", "setpoint")

    class Lesson(models.Lesson):
        def __init__(self, environment: dict, cloud) -> None:
            super().__init__(environment, cloud)
            self._before = f"{self._before}\n{held.before}"
    with a_cloud.Cloud() as cloud, Lesson(tier_environment(tmp_path, EDUBOTICS_WRIST_CAMERA="1"), cloud) as lesson:
        assert a_cloud.start(lesson.tier)["success"]
        still = held.lies_in_the_pipe_of(lesson)
        try:
            lesson.is_over(20.0)
            time.sleep(0.3)
            since = time.monotonic()
        finally:
            still.__exit__(None, None, None)
        time.sleep(2.0)
        assert furthest_since(lesson, since) < MOVED_RAD and kernel(lesson) == "hold"
        assert lesson.tier.notices(), "he has read why"
        if lesson.tier.cards()[-1]["state"] != "active":
            lesson.activates()
        assert lesson.runs(2.0)["told"] == []


# ── the order, on the fake link ──────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def rig():
    with Rig(FakeLink(HOME)) as rig:
        rig.free()
        rig.link.calls.clear()
        yield rig


def stops(rig) -> int:
    return rig.asked().count(("stop_on_path", ()))


def test_a_stop_that_is_due_is_asked_for_until_somebody_answers(rig):
    """Of an arm that stands, by the last reading, and with any answer but „nobody“: also with a „no“."""
    assert rig.link.state == "hold"
    rig.link.answer("stop_on_path", "busy", "busy", "torque_off")
    rig.bridge.activation.fail("Das ging schief.")
    rig.until(lambda: stops(rig) == 3)
    time.sleep(0.3)
    assert stops(rig) == 3


def test_what_is_given_up_while_a_stop_is_on_its_way_needs_one_more(rig):
    """That stop may have left before it."""
    rig.link.meanwhile("stop_on_path", rig.bridge.rail.take_back)
    rig.bridge.rail.take_back()
    rig.until(lambda: stops(rig) == 2)
    time.sleep(0.3)
    assert stops(rig) == 2


@pytest.mark.parametrize("who", ["a movement of the node's", "a press", "a way of the bridge's", "a run's first row"])
def test_who_asks_for_something_new_puts_the_stop_in_front_of_it(rig, monkeypatch, who):
    """He was quicker than the watch. Behind his request the stop would meet him, and so there is none any more."""
    rail, server = rig.bridge.rail, rig.server
    monkeypatch.setattr(rail, "watch", lambda: None)
    rail.take_back()
    if who == "a movement of the node's":
        server.rail.publish(message([(0.5, [0.3, *HOME[1:]])]))
    elif who == "a press":
        rail.claim(rail.generation)
        rail.release()
    elif who == "a way of the bridge's":
        assert rail.glide([(0.5, [0.3, *HOME[1:]])], rail.generation, rig.link.stops)[0]
    else:
        server._cloud_run, server.on_inference = object(), True
        rail.on_row(message([(0.0, HOME)]))
    asked = ["stop_on_path", *{"a press": [], "a run's first row": ["mode", "setpoint"]}.get(who, ["trajectory"])]
    assert [what for what, _ in rig.asked()] == asked
    monkeypatch.undo()
    time.sleep(0.3)
    assert [what for what, _ in rig.asked()] == asked


def test_a_movement_waits_for_the_stop_that_is_on_its_way(rig):
    """Asked for beside it, one of the two would be the first in the pipe, and nobody knew which."""
    rig.link.holds_back("stop_on_path", 0.4)
    rig.bridge.rail.take_back()
    rig.until(lambda: stops(rig))
    rig.server.rail.publish(message([(0.5, [0.3, *HOME[1:]])]))
    assert [what for what, _ in rig.asked()] == ["stop_on_path", "trajectory"]
    assert rig.link.calls[-1].at - rig.link.calls[0].at > 0.3
    rig.until(lambda: rig.link.position[0] == pytest.approx(0.3))
    assert stops(rig) == 1


@pytest.mark.parametrize("seen", [True, False], ids=["it came all the same", "nobody knows"])
def test_a_torque_on_nobody_answered_is_taken_back_unless_a_reading_shows_the_arm_held(rig, seen):
    """On a robot that is active, for whose card the arm's power is no matter: no rail is shut for it."""
    assert rig.bridge.power.let_go().ok
    rig.until(rig.bridge.power.limp)
    if seen:
        rig.link.lose("energise")                # the board did it, and only the answer was lost
    else:
        rig.link.answer("energise", "busy")
    answer = rig.bridge.power.now(rig.bridge.rail.generation)
    time.sleep(0.3)
    assert answer.ok is seen and stops(rig) == (0 if seen else 1) and not rig.bridge.rail.shut_de


def test_a_start_of_the_leader_that_came_to_nothing_leaves_nothing_behind():
    """The robot stays active, so no rail is shut for it. Who presses again at once is led, and stays led."""
    link = FakeLink(HOME, leader=True)
    link.hand = lambda _now: HOME
    with Rig(link) as rig:
        rig.free()
        link.answer("teleop_prepare", "leader_fingerprint")
        for ok in (False, True):
            assert rig.bridge.teleop.enable().ok is ok
        time.sleep(0.5)
        asked = [what for what, _ in rig.asked("energise", "trajectory")]
        assert asked[-5:] == ["teleop_prepare", "stop_on_path", "teleop_off", "teleop_prepare", "teleop_on"] or asked[-5:] == [
            "teleop_prepare", "teleop_off", "stop_on_path", "teleop_prepare", "teleop_on"], asked
        assert link.state == "teleop"
