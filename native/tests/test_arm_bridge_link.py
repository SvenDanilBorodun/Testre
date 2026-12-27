# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One contract for whatever stands at the other end of the arm bridge (spec C, C4-09; ``link_iface.ArmLink``): the fake the
other tests drive, and spec B's own client, arm link and soft board behind the adapter. The soft board is C and needs a
compiler, so Windows runs the fake alone; spec B's real process runs there in ``test_station_children.py``."""

from __future__ import annotations

import ast
import inspect
import math
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(NATIVE / "tests" / "tools"))
import product_path  # noqa: E402,F401  (the app's roots)
import board_rig  # noqa: E402
import fake_link  # noqa: E402
from edubotics_armlink import client as spec_b_client  # noqa: E402
from edubotics_boardproto import _generated as wire  # noqa: E402
from edubotics_boardproto import codes, texts_de  # noqa: E402
from edubotics_robot.arm_bridge import link_adapter, link_iface  # noqa: E402

pytestmark = pytest.mark.stack
NAMES = ["joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint"]
START = (0.0, 0.9, 0.9, 0.0, 0.0, 0.3)
WITHIN_S = 10.0


class Heard:
    """What a link says, in its order, and a heartbeat that runs until it is told to stop."""

    def __init__(self, link, close) -> None:
        self.link, self.close = link, close
        self.said: list = []
        for kind in ("on_sample", "on_event", "on_link_state", "on_leader", "on_teleop_state"):
            setattr(link, kind, self.said.append)
        self.beating = threading.Event()
        self.beats = 0
        self._over = threading.Event()
        threading.Thread(target=self._beat, daemon=True).start()

    def _beat(self) -> None:
        while not self._over.wait(0.05):
            if self.beating.is_set():
                self.link.heartbeat(0.01)
                self.beats += 1

    def of(self, kind) -> list:
        return [thing for thing in list(self.said) if isinstance(thing, kind)]

    def sample(self) -> link_iface.Sample:
        """One that arrived after this moment."""
        begun = time.monotonic()
        return self.until(lambda: next((s for s in reversed(self.of(link_iface.Sample)) if s.arrival_s > begun), None))

    def until(self, there, within_s: float = WITHIN_S):
        end = time.monotonic() + within_s
        while not (found := there()):
            assert time.monotonic() < end, self.said[-5:]
            time.sleep(0.002)
        return found

    @property
    def stops(self) -> int:
        """The board's count of its stops, as somebody knows it who has just looked."""
        return self.sample().stops

    def state(self, wanted: str) -> link_iface.Sample:
        return self.until(lambda: (now := self.sample()).state == wanted and now)

    def event(self, code: str) -> link_iface.Event:
        return self.until(lambda: next((event for event in self.of(link_iface.Event) if event.code == code), None))

    def end(self) -> None:
        self._over.set()
        self.close()


class TheFake(fake_link.FakeLink):
    def leader_stands(self, pose) -> None:
        self.on_its_thread(lambda: setattr(self, "hand", lambda _now: tuple(pose)))

    def pull_the_leader(self) -> None:
        self.pull_the_leader_out()

    def leader_is_not_limp(self) -> None:
        self.answer("teleop_prepare", "leader_fingerprint")

    def let_a_servo_of_the_leader_go_silent(self) -> None:
        self.on_its_thread(lambda: setattr(self, "leader_misses_a_servo", True))

    def let_a_servo_go_silent(self) -> None:
        self.on_its_thread(lambda: setattr(self, "sampling", False))

    def is_between_the_fingers(self, wide: float) -> None:
        self.on_its_thread(lambda: setattr(self, "hangs", (0.0,) * 5 + (wide - self.position[5],)))


def the_fake(leader: bool):
    link = TheFake(START, leader=leader)
    return link, link.close, link


class TheBoard(board_rig.Board):
    def leader_stands(self, pose) -> None:
        from edubotics_boardproto import convert

        for servo, q, sign in zip(self.leader.servos, pose, convert.JOINT_SIGNS):
            servo.reading = lambda tick=convert.rad_to_tick(q, sign): tick

    def pull_the_leader(self) -> None:
        self.link._leader_lost(OSError("the plug is out"), self.link.leader)

    def leader_is_not_limp(self) -> None:
        self.leader.servos[1].reg[48] = 5        # Torque_Limit, in the servo's working memory

    def let_a_servo_of_the_leader_go_silent(self) -> None:
        self.leader.set_silent(13)

    def restart(self, holding: bool) -> None:
        super().restart()

    def let_a_servo_go_silent(self) -> None:
        self.silence(3)

    def is_between_the_fingers(self, wide: float) -> None:
        with self.held():
            self.arm.block(5, lowest=wide)

    def latch(self, name: str) -> None:
        assert name == "stop_key"
        self.press_the_key()
        time.sleep(0.2)
        self.press_the_key(False)


def the_real_one(leader: bool):
    board = TheBoard(START, leader=leader)
    return link_adapter.LinkAdapter.from_connection(board.connection), board.close, board


@pytest.fixture
def leader() -> bool:
    """Whether a leader is plugged in; a test that wants one says so itself."""
    return False


@pytest.fixture(params=["the fake", "spec B's"])
def heard(request, leader):
    link, close, other = (the_fake if request.param == "the fake" else the_real_one)(leader)
    heard = Heard(link, close)
    heard.other = other
    try:
        yield heard
    finally:
        heard.end()


@pytest.fixture
def connected(heard):
    assert heard.link.connect(5.0) == link_iface.Answer(True)
    heard.beating.set()
    heard.until(lambda: heard.beats >= 2)
    heard.sample()
    return heard


@pytest.fixture
def holding(connected):
    assert connected.link.energise(connected.stops).ok
    connected.state("hold")
    return connected


def test_it_says_who_is_there_and_who_the_board_is_before_its_first_reading(connected):
    first = connected.said[:connected.said.index(connected.of(link_iface.Sample)[0])]
    assert link_iface.LinkState("ok", "absent", "ok", "") in first
    boot = [thing for thing in first if isinstance(thing, link_iface.Event)]
    assert [(event.code, event.sentence_de, event.latch) for event in boot] == [("boot", "", None)]


def test_the_board_has_a_number_of_its_own(connected):
    """The soft board's first one; the real ones are read out of the chip's fuses (``esp_efuse_mac_get_default``)."""
    assert connected.link.finding().board == "020000000001"


def test_a_reading_is_of_this_moment_and_comes_a_hundred_times_a_second(connected):
    connected.until(lambda: connected.sample().powered is not None)      # the servos' own word comes ten times a second
    begun, before = time.monotonic(), len(connected.of(link_iface.Sample))
    time.sleep(1.0)
    samples = connected.of(link_iface.Sample)[before:]
    took = time.monotonic() - begun
    assert 40 <= len(samples) / took <= 110, len(samples)
    assert all(begun - 0.1 <= sample.arrival_s <= time.monotonic() for sample in samples)
    assert all(a.board_s < b.board_s and a.arrival_s <= b.arrival_s for a, b in zip(samples, samples[1:]))
    assert {(sample.state, sample.torqued, sample.powered, sample.latches) for sample in samples} == {
        ("limp", False, False, frozenset())}
    assert all(len(values) == 6 for values in (samples[0].position, samples[0].velocity, samples[0].load))


def test_the_torque_on_holds_the_arm_where_it_is(connected):
    before = connected.sample().position
    assert connected.link.energise(connected.stops) == link_iface.Answer(True)
    held = connected.state("hold")
    assert held.torqued and held.powered and max(abs(a - b) for a, b in zip(held.position, before)) < 0.02
    assert connected.link.torque_off() == link_iface.Answer(True)
    assert not connected.state("limp").powered


def test_a_torque_on_is_not_sent_once_somebody_has_let_go(connected):
    """The caller is asked as it gets its place before a later „off“: a yes, and the arm hears nothing."""
    assert connected.link.energise(connected.stops, lambda: True) == link_iface.Answer(True, overtaken=True)
    time.sleep(0.2)
    assert connected.state("limp") and not connected.sample().torqued
    assert connected.link.energise(connected.stops, lambda: False) == link_iface.Answer(True) and connected.state("hold").torqued


def test_a_trajectory_runs_and_ends_where_it_said(holding):
    end = [0.1, 1.0, 1.0, 0.1, 0.1, 0.4]
    assert holding.link.trajectory(NAMES, [(0.0, list(START)), (0.4, end)], "program", holding.stops) == link_iface.Answer(True)
    assert holding.state("moving").state in link_iface.MOVING
    rest = holding.state("hold")
    assert max(abs(a - b) for a, b in zip(rest.position, end)) < 0.03


def test_a_reading_says_what_the_servos_are_told(holding):
    """Where the next movement begins (``readings.begins_at``): after a movement, after a stop on the path, after an „off“."""
    end = [0.1, 1.0, 1.0, 0.1, 0.1, 0.4]
    assert holding.link.trajectory(NAMES, [(0.0, list(START)), (0.4, end)], "program", holding.stops).ok
    holding.state("moving")
    assert holding.state("hold").goal == pytest.approx(end, abs=0.002)
    assert holding.link.trajectory(NAMES, [(0.0, end), (2.0, [1.0, 1.4, 1.4, 1.0, 1.0, 0.9])], "program", holding.stops).ok
    holding.state("moving")
    time.sleep(0.5)
    assert holding.link.stop_on_path().ok
    rest = holding.until(lambda: (now := holding.sample()).state == "hold" and max(map(abs, now.velocity)) < 0.01 and now)
    assert rest.goal == pytest.approx(rest.position, abs=0.02) and rest.goal[0] > 0.15
    assert holding.link.torque_off().ok
    limp = holding.state("limp")
    assert limp.goal == pytest.approx(limp.position, abs=0.002), "no goal outlives the power"


def on_the_way_to(sample, end) -> list:
    """How far each joint has come, of its own way."""
    return [(now - start) / (goal - start) for start, now, goal in zip(START, sample.position, end) if goal != start]


def test_a_stop_brakes_along_the_path_and_the_arm_rests_there(holding):
    far = [1.0, 1.4, 1.4, 1.0, 1.0, 0.9]
    assert holding.link.trajectory(NAMES, [(0.0, list(START)), (2.0, far)], "program", holding.stops).ok
    holding.state("moving")
    time.sleep(0.5)
    before = holding.sample()
    assert holding.link.stop_on_path() == link_iface.Answer(True)
    rest = holding.until(lambda: (now := holding.sample()).state == "hold" and max(map(abs, now.velocity)) < 0.01 and now)
    assert holding.event("stop_done")
    went = on_the_way_to(rest, far)
    assert max(went) - min(went) < 0.03, "every joint stands at the same place of the path"
    assert min(went) > min(on_the_way_to(before, far)) and max(went) < 0.6, "it went on for a moment, and not to the end"
    time.sleep(0.5)
    assert holding.sample().position == pytest.approx(rest.position, abs=0.004)
    assert holding.link.trajectory(NAMES, [(0.3, list(START))], "program", holding.stops).ok, "and it moves again"


class StoppedOnTheWay(list):
    """The points of a movement: a stop falls while somebody still makes the request of them, and has its answer."""

    def __init__(self, link, points) -> None:
        super().__init__(points)
        self._stops = [link.stop_on_path]

    def __iter__(self):
        while self._stops:
            assert self._stops.pop()().ok
        return super().__iter__()


def test_a_movement_that_is_asked_for_behind_a_stop_runs(holding):
    """However early its sender had begun: a stop overtakes what is on its way to the arm, and nothing before that. So whoever
    stops a movement stops it again once it has its answer (the checker's BLOCKER, 27 December: the fake said „overtaken“)."""
    points = StoppedOnTheWay(holding.link, [(0.0, list(START)), (4.0, [1.0, 1.4, 1.4, 1.0, 1.0, 0.9])])
    assert holding.link.trajectory(NAMES, points, "program", holding.stops) == link_iface.Answer(True)
    holding.state("moving")
    assert holding.link.stop_on_path().ok
    holding.state("hold")


def test_a_stop_overtakes_a_movement_whose_answer_is_late(holding):
    """A PC that stands still for a moment: the movement may have begun, and nobody has heard of it yet."""
    answers: list = []

    def moves() -> None:
        begun = time.monotonic()
        answers.append((holding.link.trajectory(NAMES, [(0.0, list(START)), (4.0, [1.0, 1.4, 1.4, 1.0, 1.0, 0.9])], "program", knew),
                        time.monotonic() - begun))
    knew = holding.stops
    holding.other.holds_back("trajectory", 0.25)
    asks = threading.Thread(target=moves)
    asks.start()
    time.sleep(0.1)
    assert holding.link.stop_on_path().ok
    asks.join(5)
    (answer, took), = answers
    assert (answer.ok, answer.overtaken) == (True, True) and took < 0.2, "whoever waits for it is told at once"
    rest = holding.until(lambda: (now := holding.sample()).state == "hold" and max(map(abs, now.velocity)) < 0.01 and now)
    time.sleep(0.6)
    assert holding.sample().position == pytest.approx(rest.position, abs=0.004), "and it is not sent again behind the stop"
    assert holding.link.trajectory(NAMES, [(0.3, list(START))], "program", holding.stops).ok


def test_an_arm_that_rests_takes_a_stop_and_a_limp_one_does_not(connected):
    assert connected.link.stop_on_path().code == "torque_off"
    assert connected.link.energise(connected.stops).ok
    before = connected.state("hold").position
    assert connected.link.stop_on_path() == link_iface.Answer(True)
    time.sleep(0.2)
    assert connected.sample().state == "hold" and connected.sample().position == pytest.approx(before, abs=0.004)


@pytest.mark.parametrize("code, names, points", [
    ("unknown_joints", ["a", "b"], [(0.1, [0.0, 0.0])]), ("empty_trajectory", NAMES, []),
    ("non_finite", NAMES, [(0.1, [math.nan] * 6)])])
def test_what_no_arm_can_follow_is_refused_in_german(holding, code, names, points):
    answer = holding.link.trajectory(names, points, "program", holding.stops)
    assert (answer.ok, answer.code, answer.overtaken) == (False, code, False)
    assert bool(answer.sentence_de) == codes.BY_NAME[code].displayed


def test_a_limp_arm_moves_nothing_by_itself(connected):
    for answer in (connected.link.trajectory(NAMES, [(0.1, list(START))], "home", connected.stops),
                   connected.link.mode("setpoint", connected.stops)):
        assert (answer.ok, answer.code, answer.sentence_de) == (False, "torque_off", texts_de.sentence("torque_off"))


def test_nothing_moves_before_the_first_heartbeat(heard):
    heard.link.connect(5.0)
    heard.link.energise(heard.stops)
    heard.state("hold")
    answer = heard.link.trajectory(NAMES, [(0.1, list(START))], "home", heard.stops)
    assert (answer.code, answer.sentence_de) == ("link_stale", texts_de.sentence("link_stale"))
    heard.beating.set()
    heard.until(lambda: heard.link.trajectory(NAMES, [(0.1, list(START))], "home", heard.stops).ok)


def test_setpoints_move_the_arm_in_their_mode_and_nothing_else_does(holding):
    link = holding.link
    assert link.mode("setpoint", holding.stops) == link_iface.Answer(True)
    holding.state("setpoint")
    assert link.trajectory(NAMES, [(0.1, list(START))], "program", holding.stops).code == "bad_mode"
    assert link.energise(holding.stops).code == "bad_mode"
    target = [0.05, 0.95, 0.95, 0.05, 0.05, 0.35]
    assert link.setpoint(target) and link.setpoint(target, [0.0] * 6, 1 / 30)
    holding.until(lambda: max(abs(a - b) for a, b in zip(holding.sample().position, target)) < 0.02)
    assert link.mode("hold", None) == link_iface.Answer(True)
    holding.state("hold")


@pytest.mark.parametrize("moving, latch", [(False, "setpoint_lost"), (True, "link_lost")])
def test_an_engine_that_falls_silent_stops_the_arm_and_one_clears_the_latch(holding, moving, latch):
    link = holding.link
    if moving:
        far = [1.0, 1.4, 1.4, 1.0, 1.0, 0.9]
        assert link.trajectory(NAMES, [(0.0, list(START)), (8.0, far)], "program", holding.stops).ok
    else:
        assert link.mode("setpoint", holding.stops).ok
    holding.beating.clear()
    event = holding.event(latch)
    assert (event.latch, event.sentence_de) == (latch, texts_de.sentence(latch))
    held = holding.until(lambda: (now := holding.sample()).state == "hold" and now)
    assert held.latches == {latch} and held.torqued
    holding.beating.set()
    time.sleep(0.2)
    for answer in (link.trajectory(NAMES, [(0.1, list(START))], "program", holding.stops), link.mode("setpoint", holding.stops)):
        assert (answer.code, answer.sentence_de) == ("latched", texts_de.sentence("latched"))
    assert link.clear_latch({latch}, holding.stops) == link_iface.Answer(True)
    assert holding.until(lambda: not holding.sample().latches)
    assert link.mode("setpoint", holding.stops).ok


def test_the_stop_key_latches_with_its_own_sentence(holding):
    holding.other.latch("stop_key")
    event = holding.event("stop_key")
    assert (event.latch, event.sentence_de) == ("stop_key", texts_de.sentence("stop_key"))
    assert holding.until(lambda: holding.sample().latches) == {"stop_key"}


def test_an_order_from_before_a_stop_is_not_done_and_what_stops_the_arm_always_is(holding):
    link, knew = holding.link, holding.stops
    assert link.mode("setpoint", knew).ok and link.mode("hold", None).ok and holding.stops == knew, "nobody stopped it"
    holding.other.latch("stop_key")
    holding.until(lambda: holding.sample().latches == {"stop_key"})
    stopped = holding.stops
    assert stopped != knew
    where = holding.sample().position
    for answer in (link.clear_latch({"stop_key"}, knew), link.energise(knew), link.mode("setpoint", knew),
                   link.trajectory(NAMES, [(0.4, [0.5, *START[1:]])], "program", knew)):
        assert answer == link_iface.Answer(False, link_iface.STOPPED_SINCE, link.stopped_sentence())
    time.sleep(0.1)                              # the key is up again, by the board's count too
    now = holding.sample()
    assert (now.latches, now.state, now.stops) == ({"stop_key"}, "hold", stopped)
    assert max(abs(a - b) for a, b in zip(now.position, where)) < 0.01
    holding.other.latch("stop_key")              # a second press is a stop of its own, though it latches nothing new
    holding.until(lambda: holding.sample().stops != stopped)
    time.sleep(0.1)
    assert link.clear_latch({"stop_key"}, stopped).code == link_iface.STOPPED_SINCE
    assert link.mode("hold", None).ok
    assert link.clear_latch({"stop_key"}, holding.stops).ok and holding.until(lambda: not holding.sample().latches)
    assert link.trajectory(NAMES, [(0.1, list(START))], "program", holding.stops).ok
    assert link.torque_off().ok


def test_a_restart_is_a_stop_too(connected):
    knew = connected.stops
    connected.other.restart(holding=False)
    connected.until(lambda: connected.of(link_iface.Sample)[-1].stops != knew)
    assert connected.link.energise(knew).code == link_iface.STOPPED_SINCE
    assert not connected.sample().powered
    assert connected.link.energise(connected.stops).ok


def test_a_board_that_restarts_with_a_held_arm_says_so_before_its_next_reading(holding):
    before = holding.sample().boot_id
    heard = len(holding.said)
    holding.other.restart(holding=True)
    again = holding.until(lambda: next((s for s in holding.of(link_iface.Sample) if s.boot_id != before), None))
    since = holding.said[heard:]
    boot = next(at for at, thing in enumerate(since) if isinstance(thing, link_iface.Event) and thing.code == "boot")
    assert boot < since.index(again) and again.latches == {"restart_hold"} and again.torqued
    assert holding.event("restart_hold").sentence_de == texts_de.sentence("restart_hold")
    holding.until(lambda: holding.of(link_iface.LinkState)[-1].follower == "ok")


def test_a_kit_without_a_leader_says_nothing_of_one(holding):
    time.sleep(0.3)
    assert holding.of(link_iface.LeaderReading) == [] and holding.of(link_iface.LinkState)[-1].leader == "absent"


def follows(holding) -> link_iface.Prepared:
    found = holding.link.teleop_prepare()
    assert found.answer == link_iface.Answer(True), found
    assert holding.link.teleop_on(holding.stops) == link_iface.Answer(True)
    assert holding.of(link_iface.Teleop)[-1] == link_iface.Teleop("on", "ok"), "its own word comes before its answer"
    return found


def test_without_a_leader_a_prepare_says_so_at_once(holding):
    begun = time.monotonic()
    found = holding.link.teleop_prepare()
    assert time.monotonic() - begun < 0.5
    assert found == link_iface.Prepared(link_iface.Answer(False, "leader_absent", texts_de.sentence("leader_absent")))
    assert holding.link.teleop_on(holding.stops).code in ("leader_absent", "teleop_prepare_stale")
    assert holding.link.teleop_off() == link_iface.Answer(True)
    assert holding.sample().state == "hold"


@pytest.mark.parametrize("leader", [True])
def test_a_prepare_finds_the_leader_and_moves_nothing(holding):
    there = (0.2, 1.1, 0.7, -0.4, 0.3, 0.5)
    holding.other.leader_stands(there)
    time.sleep(0.3)
    before = holding.sample().position
    found = holding.link.teleop_prepare()
    assert found.answer == link_iface.Answer(True)
    assert max(abs(a - b) for a, b in zip(found.leader, there)) < 0.01
    assert max(abs(a - b) for a, b in zip(holding.sample().position, before)) < 0.005
    assert holding.link.teleop_on(holding.stops) == link_iface.Answer(False, "teleop_not_synced", texts_de.sentence("teleop_not_synced"))
    assert holding.sample().state == "hold"


@pytest.mark.parametrize("leader", [True])
def test_the_arm_follows_the_leader_and_is_nobody_else_s_meanwhile(holding):
    link = holding.link
    assert link.teleop_on(holding.stops).code == "teleop_prepare_stale", "no start without a PREPARE"
    follows(holding)
    there = (0.15, 1.0, 0.8, 0.1, -0.1, 0.45)
    holding.other.leader_stands(there)
    holding.until(lambda: max(abs(a - b) for a, b in zip(holding.sample().position, there)) < 0.05)
    assert holding.sample().state == "teleop"
    for answer in (link.trajectory(NAMES, [(0.1, list(START))], "program", holding.stops), link.mode("setpoint", holding.stops),
                   link.energise(holding.stops), link.teleop_prepare().answer):
        assert (answer.ok, answer.code) == (False, "bad_mode")
    assert link.teleop_on(holding.stops).ok, "it does already"
    assert link.teleop_off() == link_iface.Answer(True)
    assert holding.state("hold").latches == frozenset() and holding.of(link_iface.Teleop)[-1].state == "off"
    assert link.trajectory(NAMES, [(0.1, list(START))], "program", holding.stops).ok


@pytest.mark.parametrize("leader", [True])
def test_a_stop_ends_the_leading_too(holding):
    follows(holding)
    assert holding.link.stop_on_path().ok
    assert holding.state("hold").latches == frozenset() and holding.of(link_iface.Teleop)[-1] == link_iface.Teleop("off", "ok")


@pytest.mark.parametrize("leader", [True])
def test_an_object_in_the_claw_is_in_no_start_s_way(holding):
    """It holds the fingers off their goal, which squeezes it: a leader whose claw is where the goal is asks for nothing new, and one
    whose claw is as wide as the object asks to let go of it."""
    link = holding.link
    holding.other.is_between_the_fingers(0.8)
    for _ in range(2):
        holding.until(lambda: holding.sample().position[5] == pytest.approx(0.8, abs=0.01))
        follows(holding)
        time.sleep(0.2)
        assert holding.sample().goal == pytest.approx(START, abs=0.01) and holding.sample().position[5] == pytest.approx(0.8, abs=0.01)
        assert link.teleop_off().ok
        holding.state("hold")
    holding.other.leader_stands((*START[:5], 0.8))
    time.sleep(0.3)
    assert link.teleop_prepare().answer.ok and link.teleop_on(holding.stops).code == "teleop_not_synced"


@pytest.mark.parametrize("leader", [True])
def test_a_start_from_before_a_stop_is_none(holding):
    assert holding.link.teleop_prepare().answer.ok
    knew = holding.stops
    holding.other.latch("stop_key")
    holding.until(lambda: holding.sample().latches)
    time.sleep(0.2)
    assert not holding.link.teleop_on(knew).ok
    assert holding.sample().state == "hold" and not any(said.state == "on" for said in holding.of(link_iface.Teleop))


@pytest.mark.parametrize("leader", [True])
def test_a_leader_that_is_not_limp_is_named_and_not_repaired(holding):
    holding.other.leader_is_not_limp()
    found = holding.link.teleop_prepare()
    assert found.answer.code == "leader_fingerprint" and "12" in found.answer.sentence_de and found.leader is None
    assert not any(said.state == "prepared" for said in holding.of(link_iface.Teleop))


@pytest.mark.parametrize("leader", [True])
def test_a_leader_whose_cable_is_out_latches_nothing_when_the_arm_is_held_at_once(holding):
    follows(holding)
    heard = len(holding.said)
    holding.other.pull_the_leader()
    holding.until(lambda: any(said.leader == "lost" for said in holding.of(link_iface.LinkState)))
    assert holding.link.teleop_off() == link_iface.Answer(True)
    since = [thing for thing in holding.said[heard:] if not isinstance(thing, (link_iface.Sample, link_iface.LeaderReading))]
    sentence = texts_de.sentence("leader_lost")
    assert since[0] == link_iface.Teleop("lost", "leader_lost", sentence)
    assert [thing for thing in since if isinstance(thing, link_iface.Event) and thing.code == "leader_lost"][0].sentence_de == sentence
    time.sleep(1.5)
    now = holding.sample()
    assert (now.state, now.latches) == ("hold", frozenset()), "the board's own second for a stream is over"


@pytest.mark.parametrize("late_ms, lost", [(0, ()), (15, ()), (19, ()), (15, (20,))])
def test_how_long_a_prepare_takes(late_ms, lost):
    """``PREPARE_S`` is at least twice the slowest of these: every answer late by nearly all the arm link waits for one."""
    from edubotics_armlink.link import ArmLink

    board = board_rig.Board(START, leader=True, leader_late=lambda number: None if number in lost else late_ms / 1000)
    link = link_adapter.LinkAdapter.from_connection(board.connection)
    try:
        assert link.connect(5.0).ok and isinstance(board.link, ArmLink)
        begun = time.monotonic()
        found = link.teleop_prepare()
        took = time.monotonic() - begun
        print(f"a PREPARE with answers {late_ms} ms late, {len(lost)} lost: {took:.2f} s")
        assert found.answer.ok, found
        assert took <= link_iface.PREPARE_S / 2
    finally:
        board.close()


@pytest.mark.parametrize("leader", [True])
def test_the_leader_s_readings_say_when_they_were_true(holding):
    link, begun = holding.link, time.monotonic()
    follows(holding)
    holding.until(lambda: link_iface.Teleop("on", "ok") in holding.said)
    begins = [teleop for teleop in holding.of(link_iface.Teleop) if teleop.state != "off"]       # off: the arm link's first word
    assert begins == [link_iface.Teleop("prepared", "ok"), link_iface.Teleop("on", "ok")]
    before = len(holding.of(link_iface.LeaderReading))
    time.sleep(1.0)
    readings = holding.of(link_iface.LeaderReading)
    assert 40 <= len(readings) - before <= 115
    assert all(begun <= reading.asked_s <= reading.answered_s <= time.monotonic() for reading in readings)
    assert all(a.answered_s <= b.asked_s + 1e-6 for a, b in zip(readings, readings[1:])), "one question after the other"
    assert all(reading.whole and max(abs(a - b) for a, b in zip(reading.position, START)) < 0.02 for reading in readings)
    assert link.teleop_off() == link_iface.Answer(True)
    holding.until(lambda: holding.of(link_iface.Teleop)[-1].state == "off")
    after = len(holding.of(link_iface.LeaderReading))
    time.sleep(0.3)
    assert len(holding.of(link_iface.LeaderReading)) <= after + 1


@pytest.mark.parametrize("leader", [True])
def test_a_leader_s_servo_that_is_missing_has_no_value(holding):
    follows(holding)
    holding.other.let_a_servo_of_the_leader_go_silent()
    reading = holding.until(lambda: next((r for r in holding.of(link_iface.LeaderReading) if not r.whole), None))
    assert any(math.isnan(value) for value in reading.position)


def test_an_answer_that_is_lost_says_busy_and_the_board_did_it(connected):
    """SPEC-B §8.12: the fate of such a request is unknown. Whoever takes it for a „no“ believes in another arm than there is."""
    link, lost = connected.link, (False, "busy", texts_de.sentence("busy"))
    connected.other.lose("energise")
    assert link.energise(connected.stops)[:3] == lost and connected.sample().torqued
    connected.other.lose("mode")
    assert link.mode("setpoint", connected.stops)[:3] == lost and connected.sample().state == "setpoint"
    assert link.mode("hold", None).ok
    connected.other.lose("trajectory")
    end = [0.1, 1.0, 1.0, 0.1, 0.1, 0.4]
    assert link.trajectory(NAMES, [(0.0, list(START)), (0.4, end)], "home", connected.stops)[:3] == lost
    assert max(abs(a - b) for a, b in zip(connected.state("hold").position, end)) < 0.05
    connected.other.latch("stop_key")
    connected.until(lambda: connected.sample().latches == {"stop_key"})
    time.sleep(0.1)                              # the key is up again, by the board's count too
    connected.other.lose("clear_latch")
    assert link.clear_latch({"stop_key"}, connected.stops)[:3] == lost and not connected.sample().latches
    connected.other.lose("torque_off")
    assert link.torque_off()[:3] == lost and not connected.sample().powered


def test_an_off_while_a_motion_is_asked_for_has_the_last_word(holding):
    """The motion's answer is „ok“ all the same, with the word that nothing of it ran when the off overtook it."""
    if isinstance(holding.other, fake_link.FakeLink):
        holding.other.holds_back("trajectory", 0.1)
    answers: list = []
    knew = holding.stops
    asking = threading.Thread(target=lambda: answers.append(holding.link.trajectory(NAMES, [(1.0, [0.5, *START[1:]])], "home", knew)))
    asking.start()
    time.sleep(0.02 if isinstance(holding.other, fake_link.FakeLink) else 0.0005)
    assert holding.link.torque_off().ok
    asking.join(10)
    assert holding.state("limp") and answers[0].ok
    assert answers[0].overtaken or not isinstance(holding.other, fake_link.FakeLink)


def test_a_reading_that_misses_a_servo_never_comes_and_is_counted(connected):
    connected.other.let_a_servo_go_silent()
    time.sleep(0.3)
    before = len(connected.of(link_iface.Sample))
    connected.until(lambda: connected.link.partial_samples() > 5)
    assert len(connected.of(link_iface.Sample)) == before


def test_an_arm_link_that_is_gone_answers_at_once(holding):
    holding.beating.clear()
    holding.other.die()
    holding.until(lambda: not holding.link.heartbeat(0.0))
    begun = time.monotonic()
    for answer in (holding.link.energise(1), holding.link.mode("hold", None), holding.link.trajectory(NAMES, [], "home", 1)):
        assert (answer.code, answer.sentence_de) == ("armlink_gone", texts_de.sentence("armlink_gone"))
    assert not holding.link.setpoint(START) and time.monotonic() - begun < 0.5
    holding.until(lambda: any(state.code == "armlink_gone" for state in holding.of(link_iface.LinkState)))
    states = [state for state in holding.of(link_iface.LinkState) if state.code == "armlink_gone"]
    assert states == [link_iface.LinkState("absent", "absent", "armlink_gone", texts_de.sentence("armlink_gone"))]


# ── the adapter alone: what a soft board does not do on demand ──────────────────────────────────────────────

class NoClient:
    """Spec B's client without a pipe: its callbacks, and its own rendering of an event."""

    def __init__(self, **callbacks) -> None:
        self.callbacks = callbacks

    def event(self, code: str, joints: int = 0b10, data=(0, 0, 0, 0)) -> None:
        self.callbacks["on_event"](spec_b_client.Event(
            0, 0, code, codes.BY_NAME[code].value, "board", joints, 0, data,
            spec_b_client.event_sentence(code, joints, data)))


def adapter() -> tuple:
    link = link_adapter.LinkAdapter(NoClient)
    said: list = []
    link.on_event = said.append
    return link, link._client, said


def test_every_event_of_the_board_is_said_as_spec_b_says_it():
    """The two warnings whose parameters spec B's client leaves in the event have their sentence too: today's driver says
    them, and without them nobody reads that a servo is overloaded or hot."""
    link, client, said = adapter()
    for code in codes.CODES:
        if code.kind == "event" and code.name not in ("status_bits", "health_warn", "fw_note"):
            client.event(code.name)
            assert bool(said[-1].sentence_de) == code.displayed, code
    client.event("status_bits", data=(0x20, 0, 0, 0))
    client.event("health_warn", data=(1, 61, 0, 0))
    client.event("health_warn", data=(2, 231, 0, 0))
    client.event("health_warn", data=(3, 107, 0, 0))
    assert [event.sentence_de for event in said[-4:]] == [
        texts_de.sentence("status_bits", sid=2, error=0x20), texts_de.sentence("health_warn", kind="temperature", sid=2, temp=61),
        texts_de.sentence("health_warn", kind="current", sid=2, amps=1.5015),
        texts_de.sentence("health_warn", kind="voltage", sid=2, volts=10.7)]


def test_every_latch_there_is_has_its_event_and_a_sentence():
    link, client, said = adapter()
    events = {code.name for code in codes.CODES if code.kind == "event"}
    for latch in wire.BITS["latch"]:
        code = next(code for code, key in link_adapter._LATCH_OF.items() if key == latch)
        assert code in events, f"the board never says {code!r}"
        client.event(code)
        assert said[-1].latch == latch and link.latch_sentence(latch)
    assert link.latch_sentence("stop_key") == texts_de.sentence("stop_key")
    assert link.latch_sentence("collision") == texts_de.sentence("latched"), "without its joints there is no sentence"
    client.event("traj_done")
    assert said[-1].latch is None


def test_a_reading_is_handed_on_in_names_and_seconds():
    link, client, _ = adapter()
    samples: list = []
    link.on_sample = samples.append
    given = spec_b_client.FollowerSample(2_500_000, 7_250_000_000, 9, 4, wire.ENUMS["kernel_state"]["provision_fault"], 0,
                                         0b000100, 1 << wire.BITS["latch"]["stop_key"] | 1,
                                         1 << wire.BITS["state_flags"]["link_ok"], (1.0,) * 6, (2.0,) * 6,
                                         (0.5,) * 6, (0,) * 6, (0.7,) * 6, (0,) * 6, 0, 0, 0, 77)
    client.callbacks["on_follower"](given)
    client.callbacks["on_follower"](given._replace(torque_mask=0x3F, kernel_state=99, flags=0xFF & ~8))
    assert samples[0] == link_iface.Sample(7.25, 2.5, 9, "provision_fault", False, True, False, True,
                                           frozenset({"stop_key", "collision"}), (1.0,) * 6, (2.0,) * 6, (0.5,) * 6, 77,
                                           goal=(0.7,) * 6)
    assert samples[1].torqued and samples[1].whole and samples[1].state == "99" and not samples[1].beaten
    assert link.heard_at() == 7.25
    servos = [{"torque_enable": int(number == 4), "age_cycles": 2} for number in range(6)]
    health = SimpleNamespace(arrival_mono_ns=9_000_000_000, board_us=2_400_000, servos=servos, bus_missed=0, bus_corrupt=0,
                             cycle_overruns=0)
    for health.board_us in (2_400_000, 2_500_000):
        client.callbacks["on_health"](health)
    assert link.heard_at() == 9.0, "it speaks while a servo is missing, too"
    client.callbacks["on_follower"](given._replace(board_us=2_510_000, torque_mask=0))
    assert samples[2].powered is None, "the board let go of it, and nobody has read the servos since"
    health.board_us = 2_600_000
    client.callbacks["on_health"](health)
    client.callbacks["on_follower"](given._replace(board_us=2_610_000, torque_mask=0))
    assert samples[3].powered and not samples[3].torqued and not samples[3].whole, "one servo, and the board does not know of it"


def test_the_fake_says_spec_bs_words():
    assert {name for name in wire.ENUMS["kernel_state"]} >= {"limp", "hold", "moving", "setpoint", "provision_fault"}
    assert link_iface.MOVING <= set(wire.ENUMS["kernel_state"])
    for code in codes.CODES:
        assert bool(fake_link.sentence(code.name)) == code.displayed, code
    assert link_iface.REQUEST_S == spec_b_client.REQUEST_TIMEOUT_S
    assert link_iface.PREPARE_S == spec_b_client.PREPARE_TIMEOUT_S


# ── nobody of the engine asks without the number ────────────────────────────────────────────────────────────

ORDERS = {"energise", "traj", "mode", "clear_latch", "teleop_on"}


def orders_without_a_number(text: str) -> list:
    """The calls of spec B's client that leave its default in place, which is the newest reading's number: right for a program that
    judges and asks in one thread, and for nobody else."""
    return [ast.unparse(call) for call in ast.walk(ast.parse(text)) if isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute) and call.func.attr in ORDERS and ast.unparse(call.func.value).endswith("client")
            and [ast.unparse(given.value) for given in call.keywords if given.arg == "stops"] != ["stops"]]


def test_nobody_in_the_engine_leaves_the_number_to_spec_bs_client():
    texts = {path: path.read_text(encoding="utf-8") for path in sorted((NATIVE / "engine").rglob("*.py"))}
    assert [(path.name, call) for path, text in texts.items() for call in orders_without_a_number(text)] == []
    who = [path.name for path, text in texts.items() if "ArmLinkClient" in text and "arm_bridge" in path.parts]
    assert who == ["link_adapter.py"], "the one module that has spec B's client"
    for name in ("trajectory", "mode", "energise", "clear_latch", "teleop_on"):
        for whose in (link_iface.ArmLink, link_adapter.LinkAdapter, fake_link.FakeLink):
            assert inspect.signature(getattr(whose, name)).parameters["stops"].default is inspect.Parameter.empty, (whose, name)
    assert orders_without_a_number("self._client.energise()\nself.client.mode(name, stops=None)\nclient.traj(a, b, stops=stops)\n"
                                   "self._client.clear_latch(keys)\nself._link.mode('hold', None)") == [
        "self._client.energise()", "self.client.mode(name, stops=None)", "self._client.clear_latch(keys)"]


def test_every_torque_on_and_every_movement_asks_whether_it_is_still_wanted_and_every_off_is_counted_before_it_is_asked_for():
    """The board does not count an „off“: it is the student's, and no stop of its own. So the engine orders the two. One torque-on for all
    who want one, the activation, a jog, a program, „fest“ and a way home, and one „off“ (``Power``); a new place goes through them. A
    movement asks as well: a „Stopp“ overtakes only what has its place in the pipe."""
    calls = {"energise": [], "torque_off": [], "trajectory": []}
    for path in sorted((NATIVE / "engine").glob("edubotics_*/**/*.py")):
        for function in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(function, ast.FunctionDef):
                for call in ast.walk(function):
                    if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr in calls:
                        calls[call.func.attr].append((path.name, function.name, len(call.args) + len(call.keywords)))
    assert calls["energise"] == [("link_adapter.py", "energise", 2), ("torque.py", "_look_and_ask", 2)]
    assert calls["trajectory"] == [("rail.py", "_hand_over", 5), ("rail.py", "glide", 5)]
    assert calls["torque_off"] == [("link_adapter.py", "torque_off", 0), ("torque.py", "_try", 0), ("torque.py", "let_go", 0),
                                   # behind a robot tier that is gone: nobody is left who could ask for a torque-on
                                   ("arm_fallback.py", "torque_off", 0), ("arm_fallback.py", "let_go", 0)]
    power = ast.parse((NATIVE / "engine/edubotics_robot/arm_bridge/torque.py").read_text(encoding="utf-8"))
    let_go = next(node for node in ast.walk(power) if isinstance(node, ast.FunctionDef) and node.name == "let_go")
    assert ast.unparse(let_go.body[1]) == "self._offs += 1", "before anything else"


def test_one_place_says_whether_the_arm_has_power():
    """A reading from after a question may be from before an „off“ that lies in a pipe which stands still. Nine places asked the reading, and
    three of them knew that: one gave a „yes“ for an arm that went limp a moment later. Who wants to know it asks ``Power.has_power``."""
    who = set()
    for path in sorted((NATIVE / "engine/edubotics_robot/arm_bridge").glob("*.py")):
        for function in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(function, ast.FunctionDef):
                who |= {(path.name, function.name) for node in ast.walk(function) if isinstance(node, ast.Attribute) and node.attr == "torqued"}
    assert who == {("torque.py", "has_power"),
                   ("torque.py", "limp"),        # known to be without power: the last reading says so, whatever is on its way
                   ("torque.py", "on_sample"),   # what became of the torque-on that was asked for last
                   ("readings.py", "begins_at")}         # what that one reading says of its goals


def test_only_what_stops_the_arm_names_none():
    """``hold`` stops it: behind a run that is over, and before a way home on a board that a loose cable left in its setpoint mode. Of a new
    place somebody says here whether it stops the arm or gives it a motion, and that one names the stops."""
    given = [(function.name, ast.unparse(call.args[0]), ast.unparse(call.args[1]))
             for path in (NATIVE / "engine" / "edubotics_robot").rglob("*.py")
             for function in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(function, ast.FunctionDef)
             for call in ast.walk(function) if isinstance(call, ast.Call)
             and isinstance(call.func, ast.Attribute) and call.func.attr == "mode" and ast.unparse(call.func.value) == "self._link"]
    assert sorted(given) == [("_leave_the_run", "'hold'", "None"), ("_set", "'setpoint'", "stops"), ("glide", "'hold'", "None")]
