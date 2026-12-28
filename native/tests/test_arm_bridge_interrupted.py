# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""An interrupted motion is over (spec C, C4-09; ``D-20261225-an-interrupted-motion-is-over``; the owner's PLAN §2.4 „Stop and
hold“). A program plans each movement from the end of the one before, so after one that never arrived every later one begins
where the arm is not. What must hold, whatever interrupts and whatever moves: no goal moves any more until „Roboter
aktivieren“ has gone through, and the motion ends as failed.

The node's own hand control, playback and program manager run here (``moving_node``), over the product's arm link process and
spec B's board; the oracle reads the servo bus (``goals``)."""

from __future__ import annotations

import functools
import gc
import inspect
import itertools
from pathlib import Path
import sys
import threading
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import product_path  # noqa: E402,F401  (the app's roots)
from edubotics_boardproto import texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402
from edubotics_robot.arm_bridge.link_iface import REQUEST_S  # noqa: E402
import family  # noqa: E402
from goals import Since  # noqa: E402
from test_arm_bridge_backlog import OnAWire  # noqa: E402

pytestmark = pytest.mark.stack
STEP_RAD = 0.03                                  # a sweep of 0.3 rad/s makes 0.003 of them in a cycle
RUNS_OUT_S = 1.2                                 # a board nobody reaches brakes after a second
HOME = [0.0, 0.64, 0.64, 0.0, 0.0, 0.9]
MOTIONS = ["a playback", "a program", "a jog"]


class Class:
    """A robot in a lesson: activated, and the node can move it. The board answers from this process, and Python's collector stops all of
    it for up to two seconds once many tests are loaded: it waits until the lesson is over."""

    def __init__(self) -> None:
        from goals import Goals
        from moving_node import MovingServer, Student

        gc.disable()
        self._over, self._late_s, self._looked_at = threading.Event(), 0.0, time.monotonic()
        threading.Thread(target=self._looks_at_the_clock, daemon=True).start()
        self.wire = OnAWire(server=MovingServer)
        self.wire.__enter__()
        self.rig, self.robot = self.wire.rig, self.wire.robot
        self.goals = Goals(self.robot.arm, self.robot._wire.lock)
        self.student = Student(self.rig)
        try:
            self.rig.until(lambda: self.rig.bridge.readings.newest and self.rig.bridge.readings.newest.torqued)
            self.rig.until(self.rig.server.communicator.get_latest_follower_joints)
            self.activates()
        except BaseException:                    # else its board and its node live on beside every later test of this process
            self.close()
            raise
        self.robot.truths[:-1], self._late_s = [], 0.0       # what comes now is judged
        self.rig.server.communicator.said.clear()

    def activates(self, patience_s: float = 0.0) -> None:
        """``patience_s``: a student presses again for so long, for the test itself makes the arm link stand still."""
        end = time.monotonic() + patience_s
        for tries in itertools.count(1):
            self.rig.until(lambda: self.rig.activate().success)
            state = self.rig.until(lambda: self.rig.states[-1]["state"] in ("active", "failed") and self.rig.states[-1])
            if state["state"] == "active":
                return
            assert time.monotonic() < end or tries < 4 and self.stood_still(), state

    def unheard_s(self, since: float) -> float:
        """How long the board had no heartbeat at the longest since then: from one second on it holds the arm by itself."""
        beats = [since, *(at for at in list(self.robot.beats) if at > since), time.monotonic()]
        return max(b - a for a, b in itertools.pairwise(beats))

    def _looks_at_the_clock(self) -> None:
        while not self._over.wait(0.02):
            now = time.monotonic()
            self._late_s, self._looked_at = max(self._late_s, now - self._looked_at - 0.02), now

    def stood_still(self) -> bool:
        """This process, for so long that nothing it says of a second is worth much."""
        looks = [truth.at for truth in self.robot.truths]
        return max(self._late_s, *(b - a for a, b in zip(looks, looks[1:])), 0.0) > 0.2

    def moving(self) -> Since:
        """In the middle of a motion; where the bus' record stands."""
        since = self.goals.now()
        self.rig.until(lambda: self.goals.moves(since))
        time.sleep(1.4)
        return self.goals.now()

    def cable_out(self, seconds: float) -> None:
        self.robot.unplug()
        time.sleep(seconds)
        self.robot.plug()

    def presses_the_key(self) -> None:
        for down in (True, False):
            with self.robot._wire.lock:
                self.robot.board.io0_low = down
            time.sleep(0.2)

    def is_over(self, since: Since, for_s: float = 5.0) -> None:
        """No jump, no goal once the board has stopped, and the rail is shut."""
        time.sleep(for_s)
        assert self.goals.largest_step(since) < STEP_RAD, "the goal jumped"
        begun = self.goals.after(since)[0].t_s if self.goals.after(since) else 0.0
        moved = self.goals.moves(since)
        assert not moved or moved[-1] - begun < RUNS_OUT_S, f"it went on by itself for {moved[-1] - begun:.1f} s"
        assert self.rig.states[-1]["state"] == "failed", self.rig.states[-1]
        assert self.rig.bridge.rail.shut_de

    def stands_at_home(self, for_s: float = 3.0) -> None:
        """What moved it before does not wake up again."""
        since = self.goals.now()
        time.sleep(for_s)
        assert self.goals.moves(since) == [] and self.goals.standing() == pytest.approx(HOME, abs=0.01)

    def silence(self, silent: bool) -> None:
        with self.robot._wire.lock:
            for servo in self.robot.arm.servos:
                self.robot.arm.set_silent(servo.id, silent)

    def close(self) -> None:
        self._over.set()
        try:
            self.wire.__exit__(None, None, None)
        finally:
            gc.enable()


def a_lesson(scenario):
    """The board, its servos, the bridge and the node are one process here. When the PC has so much to do that this process stands
    still, a stop is right and says nothing; the scenario is played again then, and only then (``Class.stood_still``)."""
    @functools.wraps(scenario)
    def played(**given) -> None:
        for left in (3, 2, 1, 0):
            lesson = Class()
            try:
                return scenario(lesson, **given)
            except AssertionError:
                if not left or not lesson.stood_still():
                    raise
            finally:
                lesson.close()
    signature = inspect.signature(scenario)
    played.__signature__ = signature.replace(parameters=list(signature.parameters.values())[1:])
    return played


def begins(lesson, what: str) -> list:
    """Its end comes into the list: for a program ``(phase, sentence)``, for a jog ``(success, message)``; a playback has none."""
    ends: list = []
    if what == "a playback":
        assert lesson.student.plays().success
    elif what == "a jog":
        def asks() -> None:
            said = lesson.student.jogs(0.8, 4.0)
            ends.append((said.success, said.message))
        threading.Thread(target=asks, daemon=True).start()
    else:
        assert lesson.student.starts(("replay",), ("home",)).success
        threading.Thread(target=lambda: ends.append(lesson.rig.until(lesson.student.ends, 60)[0]), daemon=True).start()
    return ends


def test_a_lesson_that_fails_to_begin_leaves_nothing_behind(monkeypatch):
    """Its board, its node and its arm link lived on, and ``tools/whose_threads.py`` would say so here."""
    begun: list = []

    def fails(lesson, *_) -> None:
        begun.append(lesson)
        raise AssertionError("not today")
    monkeypatch.setattr(Class, "activates", fails)
    with pytest.raises(AssertionError, match="not today"):
        Class()
    assert begun[0].wire.arm_link.poll() is not None and begun[0].robot.board._sb is None


@a_lesson
def test_a_simulation_that_falls_behind_is_no_silence_and_an_arm_link_that_stands_still_is_one(lesson):
    """In a way home, which the board has whole. The heartbeats that come while the board is not run lie on its wire with their time. Five
    tries: the arm link gives a board up that has not said a word for 1.5 s, and a busy PC may add what is missing to that."""
    def goes_through(stands) -> bool:
        lesson.activates(patience_s=40)
        since = lesson.goals.now()
        assert lesson.student.plays(1.5).success
        lesson.rig.until(lambda: lesson.goals.moves(since))
        lesson.rig.until(lambda: lesson.rig.server._manual_replay_thread is None, 60)
        since = lesson.goals.now()
        lesson.rig.server.communicator.said.clear()
        assert lesson.rig.activate().success
        lesson.rig.until(lambda: lesson.goals.moves(since))
        with stands:
            time.sleep(1.1)
        state = lesson.rig.until(lambda: lesson.rig.states[-1]["state"] in ("active", "failed") and lesson.rig.states[-1], 40)
        return state["state"] == "active" and lesson.rig.notices() == []
    assert any(goes_through(lesson.robot._wire.lock) for _ in range(5))
    assert not goes_through(family.standing_still(lesson.wire.arm_link.pid))


# ── on the board: what interrupts ────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("what, out_s", [("a playback", 0.02), ("a jog", 0.02), ("a playback", 0.3), ("a program", 0.3), ("a jog", 1.5),
                                         ("a program", 2.4)])         # as long as Windows takes to find a port it had lost
@a_lesson
def test_the_cable_was_out_for_a_moment(lesson, what, out_s):
    ends = begins(lesson, what)
    since = lesson.moving()
    lesson.cable_out(out_s)
    lesson.is_over(since)
    failed(ends, what)
    said = lesson.rig.notices()                  # a movement may be missed before the cable is
    assert 1 <= len(said) <= 2 and all("aktivier" in sentence_de for sentence_de in said), said
    lesson.activates()
    lesson.stands_at_home()


def failed(ends: list, what: str, says: str = "aktivier") -> None:
    if what == "a program":
        (phase, sentence_de), = ends
        assert phase == "error" and says in sentence_de, ends
    elif what == "a jog":
        assert [success for success, _ in ends] == [False], ends


@a_lesson
def test_the_servos_were_silent_for_a_moment_and_the_latch_went_by_itself(lesson):
    begins(lesson, "a playback")
    since = lesson.moving()
    lesson.silence(True)
    time.sleep(1.5)
    lesson.silence(False)
    lesson.is_over(since)
    assert texts_de.sentence("bus_ok") not in lesson.rig.notices(), "„Bewegungen sind wieder möglich“ is not so"
    assert ours.SERVOS_ANSWER_AGAIN_DE in lesson.rig.notices()


@a_lesson
def test_the_board_restarted(lesson):
    ends = begins(lesson, "a program")
    since = lesson.moving()
    with lesson.robot._wire.lock:
        lesson.robot.board.reset()
    lesson.is_over(since)
    failed(ends, "a program")
    lesson.activates()
    lesson.stands_at_home()


@pytest.mark.parametrize("what", ["a program", "a jog"])
@a_lesson
def test_the_stop_key_ends_the_motion_and_the_activation_does_not_wake_it(lesson, what):
    ends = begins(lesson, what)
    since = lesson.moving()
    lesson.presses_the_key()
    lesson.is_over(since, 1.2)                   # the board takes no clear before
    failed(ends, what)
    lesson.activates()
    lesson.stands_at_home()


@pytest.mark.parametrize("stood_s", [1.6, 2.8])      # the piece's sender still waits for its answer, or no longer
@a_lesson
def test_the_arm_link_stood_still(lesson, stood_s):
    ends = begins(lesson, "a program")
    lesson.moving()
    with family.standing_still(lesson.wire.arm_link.pid):
        since = lesson.goals.now()               # until it stands, which takes a busy PC a while, a piece may still go out
        time.sleep(stood_s)
        goes_on = lesson.goals.now()
    lesson.is_over(goes_on)
    assert lesson.goals.largest_step(since) < STEP_RAD, "the goal jumped"
    # The next piece lies in the pipe by now, and a board that only held meanwhile has latched nothing and takes it.
    late = lesson.goals.after(goes_on)
    assert not late or late[-1].t_s - late[0].t_s < 0.6, "what was asked for before the stand-still ran to its end: 1.2 s"
    assert max(abs(a - b) for a, b in zip(lesson.goals.standing(), goes_on.stood)) < 0.15
    failed(ends, "a program")


@pytest.mark.parametrize("stood_s", [0.9, 1.6])
@pytest.mark.parametrize("asks", ["fest", "an activation"])
@a_lesson
def test_who_lets_go_and_presses_again_while_the_arm_link_stands_still_has_no_yes_for_a_limp_arm(lesson, asks, stood_s):
    """Who trusts it takes his hand away, and the arm falls: 14 of 39 such presses."""
    from std_srvs.srv import SetBool

    presses = {"fest": lambda: lesson.rig.call(SetBool, "/v1/set_torque", data=True), "an activation": lesson.rig.activate}[asks]
    for after_s in (0.02, 0.2, 0.45):
        answers: list = []
        with family.standing_still(lesson.wire.arm_link.pid):
            off = threading.Thread(target=lambda: lesson.rig.call(SetBool, "/v1/set_torque", data=False))
            off.start()
            time.sleep(after_s)
            press = threading.Thread(target=lambda: answers.append(presses()))
            press.start()
            time.sleep(stood_s - after_s)
        off.join(20)
        press.join(20)
        time.sleep(0.5)
        with lesson.robot._wire.lock:
            stiff = lesson.robot.board.view()["torque_mask"] == 0x3F
        assert stiff or not answers[0].success, (after_s, answers[0])
        lesson.activates(patience_s=60.0)


@a_lesson
def test_a_way_home_behind_another_begins_where_that_one_is_stopped(lesson):
    """A press while an earlier way home is still on the board. It waits until the arm is on no path, for its goal would go back by what
    the servos trail; and the one from a moment ago went on for three seconds."""
    home = lesson.rig.bridge.home
    for after_s in (0.0, 0.4, 1.5):
        assert lesson.student.jogs(0.6, 1.0).success
        since = lesson.goals.now()
        out = home.set_out()
        assert home.begin(out) is None and home.glide(out, lambda reading: "").generation is not None
        time.sleep(after_s)
        again = lesson.rig.activate()
        assert again.success, (after_s, again.message)
        lesson.rig.until(lambda: lesson.rig.bridge.readings.newest.state == "hold" and lesson.goals.standing() == pytest.approx(HOME, abs=0.01), 20)
        assert lesson.goals.largest_step(since) < STEP_RAD, (after_s, "the goal jumped")
        lesson.rig.until(lambda: lesson.rig.states[-1]["state"] == "active", 20)


@pytest.mark.parametrize("what", ["a program", "a playback", "a jog"])
@a_lesson
def test_a_stop_that_was_over_before_the_movement_was_on_its_way_stops_it_too(lesson, monkeypatch, what):
    """The movement has its number, and its thread gets no processor for a moment. The student's „Stopp“ finds an arm that stands."""
    link, held, stopped = lesson.rig.bridge.rail._link, threading.Event(), threading.Event()
    asks = link.trajectory

    def late(*given):
        held.set()
        assert stopped.wait(20)
        return asks(*given)
    monkeypatch.setattr(link, "trajectory", late)
    since = lesson.goals.now()
    ends = begins(lesson, what)
    assert held.wait(20)
    if what == "a program":
        assert lesson.student.stops().success
        time.sleep(1.0)
    else:
        lesson.rig.bridge.rail.brake()           # as the node does when a jog or a playback is given up
    monkeypatch.setattr(link, "trajectory", asks)
    stopped.set()
    time.sleep(2.0)
    assert lesson.goals.moves(since) == [], "it moved behind the student's „Stopp“"
    if what != "a playback":                     # that one has no end to wait for
        lesson.rig.until(lambda: ends, 40)
    assert lesson.rig.notices() == [], "he stopped it himself"


@pytest.mark.parametrize("stood_s", [1.6, 2.8])
@a_lesson
def test_a_movement_that_lay_in_the_pipe_while_the_board_only_held_is_braked(lesson, stood_s, record_property):
    """A movement goes out whole, so the board has either all of it and latches after its second, or it holds, latches nothing, and takes
    what comes out of the pipe later. By then the student has read that the arm stands."""
    with family.standing_still(lesson.wire.arm_link.pid):
        time.sleep(0.1)
        ends = begins(lesson, "a jog")           # 0.8 rad in 4 s
        lesson.rig.until(lambda: lesson.rig.bridge.rail.shut_de)
        time.sleep(max(0.0, stood_s - 1.0))
        goes_on = lesson.goals.now()
    lesson.rig.until(lambda: ends)
    time.sleep(1.5)
    went = max(abs(a - b) for a, b in zip(lesson.goals.standing(), goes_on.stood))
    turned = [goal for goal in lesson.goals.after(goes_on) if goal.joint == 0]
    changes = [b.t_s for a, b in zip(turned, turned[1:]) if a.rad != b.rad]
    record_property("went_rad", round(went, 4))
    record_property("goal_moved_s", round(changes[-1] - changes[0], 3) if changes else 0.0)
    assert went < 0.1, "of 0.8 rad"
    assert not ends[0][0] and lesson.rig.bridge.rail.shut_de


@a_lesson
def test_an_arm_link_that_stands_still_for_less_than_the_board_s_second_costs_nothing(lesson):
    """The board has the movement, and goes on; an answer that lay in the port meanwhile is read before anybody judges how late it is."""
    ends = begins(lesson, "a program")
    since = lesson.moving()
    for stood_s in (0.1, 0.3, 0.5, 0.7, 0.8):
        with family.standing_still(lesson.wire.arm_link.pid):
            time.sleep(stood_s)
        time.sleep(0.5)
        assert lesson.goals.largest_step(since) < STEP_RAD, "the goal jumped"
        assert ends == [] and lesson.rig.notices() == [] and not lesson.rig.bridge.rail.shut_de, stood_s
    assert lesson.goals.longest_rest(since) < 0.1, "it stood still"


@a_lesson
def test_somebody_let_go_of_the_arm_and_held_it_again_in_a_motion(lesson):
    from std_srvs.srv import SetBool

    ends = begins(lesson, "a program")
    since = lesson.moving()
    for on in (False, True):
        assert lesson.rig.call(SetBool, "/v1/set_torque", data=on).success
    lesson.is_over(since)
    failed(ends, "a program")
    assert lesson.rig.notices() == [ours.ARM_LET_GO_DE]


# ── on the board: the press wins ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("what", MOTIONS)
@a_lesson
def test_an_activation_in_a_motion_ends_it_and_brings_the_arm_home(lesson, what):
    ends = begins(lesson, what)
    since = lesson.moving()
    from std_srvs.srv import Trigger

    answers: list = []
    presses = [threading.Thread(target=lambda: answers.append(lesson.rig.call(Trigger, "/edubotics/activate").success))
               for _ in range(3)]
    [press.start() for press in presses]
    [press.join(20) for press in presses]
    assert sorted(answers) == [False, False, True], "a student presses twice"
    time.sleep(0.1)
    pressed = lesson.goals.now()
    time.sleep(0.4)
    assert lesson.goals.largest_step(pressed) == 0.0, "it stops at once, and not when the piece it has is over"
    lesson.rig.state("active")
    assert lesson.goals.largest_step(since) < STEP_RAD, "the goal jumped"
    assert lesson.goals.standing() == pytest.approx(HOME, abs=0.01)
    failed(ends, what, ours.ENDED_BY_THE_PRESS_DE)
    assert lesson.rig.notices() == [ours.ENDED_BY_THE_PRESS_DE]
    lesson.stands_at_home()
    since = lesson.goals.now()
    begins(lesson, "a playback")
    lesson.rig.until(lambda: lesson.goals.moves(since))


@a_lesson
def test_somebody_who_lets_go_of_the_arm_on_its_way_home_has_no_activated_robot(lesson):
    from std_srvs.srv import SetBool

    assert lesson.student.jogs(0.8, 2.0).success
    assert lesson.rig.activate().success
    time.sleep(1.0)
    assert lesson.rig.call(SetBool, "/v1/set_torque", data=False).success
    lesson.rig.state("idle")
    lesson.rig.until(lambda: lesson.rig.states[-1]["message"] == ours.ARM_IS_LIMP_DE)


@a_lesson
def test_an_arm_that_trails_its_goal_makes_no_step_back_when_the_press_comes(lesson):
    """At 4 rad/s a servo is far behind. The way home begins where the arm stands, so it has to stand."""
    assert lesson.student.plays(20, 4.0).success
    since = lesson.moving()
    lesson.activates()
    assert lesson.goals.largest_step(since) < 0.06, "the goal jumped; a cycle at this speed is 0.04"


@a_lesson
def test_the_board_s_own_stop_is_left_to_the_board(lesson):
    """The key brakes the arm over its path, and the board says when it stands. A ``hold`` meanwhile would stop it dead."""
    said = lesson.rig.link.on_event
    codes: list = []
    lesson.rig.link.on_event = lambda event: (codes.append(event.code), said(event))[1]
    assert lesson.student.plays(20, 4.0).success
    lesson.moving()
    lesson.presses_the_key()
    lesson.rig.state("failed")
    lesson.rig.until(lambda: "stop_done" in codes)


@a_lesson
def test_whoever_locks_the_arm_again_in_a_program_that_moves_it_disturbs_nothing(lesson):
    """The node refuses to let go of it then, and never refuses to lock it: a torque-on, and the board stops for one."""
    lesson.student.starts(("replay",), ("home",), seconds=6)
    since = lesson.moving()
    for _ in range(4):
        time.sleep(0.55)                         # somewhere within a piece
        assert not lesson.student.guides(True).success
        assert lesson.student.guides(False).success
    assert lesson.rig.until(lambda: lesson.student.ends("p"), 60) == [("finished", "")]
    assert lesson.goals.largest_step(since) < STEP_RAD, "the goal jumped"
    assert lesson.rig.notices() == []


@a_lesson
def test_whoever_locks_the_arm_as_a_motion_of_a_program_begins_disturbs_nothing(lesson):
    """The board has the movement, and its answer is not back: a torque-on that goes out then stops it."""
    link, locks, beside = lesson.rig.bridge.rail._link, [], []
    takes = link.trajectory

    def somebody_locks_it_meanwhile(*given):
        beside.append(threading.Thread(target=lambda: locks.append(lesson.student.guides(False).success)))
        beside[-1].start()
        answer = takes(*given)
        time.sleep(0.15)                         # 8 ms here, and up to 190 on a loaded PC
        return answer
    link.trajectory = somebody_locks_it_meanwhile
    since = lesson.goals.now()
    lesson.student.starts(*[("wait", 0.3), ("replay",)] * 8, seconds=0.8)
    assert lesson.rig.until(lambda: lesson.student.ends("p"), 60) == [("finished", "")]
    link.trajectory = takes
    [thread.join(10) for thread in beside]
    assert len(locks) >= 8 and all(locks)
    assert lesson.goals.largest_step(since) < STEP_RAD, "the goal jumped"
    assert lesson.rig.notices() == [] and not lesson.rig.bridge.rail.shut_de


@a_lesson
def test_whoever_locks_the_arm_again_in_a_playback_ends_it_and_the_arm_stops_at_once(lesson):
    """The node ends what is moved by hand itself, and the rest of the movement is not run."""
    assert lesson.student.plays(20).success
    lesson.moving()
    time.sleep(0.5)
    assert lesson.student.guides(False).success
    locked = lesson.goals.now()
    time.sleep(1.5)
    assert lesson.goals.moves(locked) == [] and not lesson.rig.bridge.rail.shut_de


# ── with a link that does what a test tells it ───────────────────────────────────────────────────────────────

@pytest.fixture
def quick():
    """The same node over the fake link. ``quick.student``; the arm is activated, and no notice was given yet."""
    yield from activated()


@pytest.fixture
def swift(monkeypatch):
    """``quick`` with an arm that travels eight times as fast, for a test that is about something else than the time."""
    from bridge_rig import hurries

    hurries(monkeypatch)
    yield from activated()


@pytest.fixture
def untouched(monkeypatch):
    """``swift`` before the press."""
    from bridge_rig import hurries

    hurries(monkeypatch)
    yield from activated(pressed=False)


def activated(pressed: bool = True):
    from bridge_rig import Rig
    from fake_link import FakeLink
    from moving_node import MovingServer, Student

    with Rig(FakeLink(HOME), server=MovingServer) as rig:
        rig.ready()
        rig.until(rig.server.communicator.get_latest_follower_joints)
        if pressed:
            assert rig.activate().success
            rig.state("active")
        rig.student = Student(rig)
        yield rig


def pieces(rig) -> list:
    """What was asked of the arm, by purpose."""
    return [given[2] for what, given in rig.asked() if what == "trajectory"]


def sets_out(rig, number: int = 1) -> None:
    """The node's ``number``-th movement is on its way. Asked for is not: what falls between its number and its place in the pipe keeps it from
    setting out at all, and then there is nothing to stop (GitHub's Linux, 2026-12-28)."""
    rig.until(lambda: pieces(rig).count("program") == number and rig.link.state == "moving")


REFUSED = ["busy", "session", "overtaken", "torque_off", "latched", "bus_fault", "collision_latched", "link_stale", "bad_mode", "non_finite",
           "unknown_joints", "time_range", "traj_too_large", "armlink_gone"]


@pytest.mark.parametrize("code", REFUSED)
def test_a_movement_that_did_not_reach_the_arm_ends_the_program_with_one_sentence(swift, code):
    swift.student.starts(("replay",), ("home",), ("wait", 0.1), ("replay",), seconds=1)
    swift.until(lambda: swift.link.state == "moving")
    swift.link.answer("trajectory", code)
    (phase, sentence_de), = swift.until(swift.student.ends)
    assert phase == "error" and "aktivier" in sentence_de and not sentence_de.startswith("["), sentence_de
    if code in ("busy", "session", "overtaken", "link_stale"):       # their own sentences ask to try again
        assert sentence_de == ours.over(ours.PIECE_LOST_DE)
    said = swift.state("failed")["message"]
    assert ours.plain(said) == sentence_de and swift.notices() == [said]
    time.sleep(1.5)
    assert pieces(swift).count("program") == 2, "no movement after it"


def test_no_jog_is_done_that_did_not_arrive(swift):
    """Who sent it knows it before anything else runs."""
    ends_it = swift.bridge.events._end_it
    swift.bridge.events._end_it = lambda *how: (time.sleep(2.0), ends_it(*how))
    swift.link.answer("trajectory", "busy")
    said = swift.student.jogs(0.2, 0.6)
    assert (said.success, said.message) == (False, "Bewegung abgebrochen.")
    assert swift.notices() == [ours.over(ours.PIECE_LOST_DE)]


def test_a_program_that_was_waiting_is_over_too(swift):
    """It plans its next motion from where it believes the arm to be, and not from a reading."""
    swift.student.starts(("wait", 30.0), ("home",))
    time.sleep(0.3)
    swift.link.link_state("lost", "absent", "no_board")
    swift.link.link_state("ok", "absent", "ok")
    (phase, sentence_de), = swift.until(swift.student.ends)
    assert phase == "error" and sentence_de.startswith(texts_de.sentence("no_board"))


@pytest.mark.parametrize("who", ["the PC", "the arm link"])
def test_a_second_without_a_heartbeat_ends_a_program_that_was_waiting_and_nothing_else(quick, who):
    """The PC stood still, or slept, or the arm link did, while the arm did too: the board only holds then, and latches nothing."""
    def stands(still: bool) -> None:
        if who == "the PC":
            quick.server.sees = not still
        else:
            quick.link.on_the_way = still

    def stands_still() -> None:
        stands(True)
        time.sleep(1.4)
        stands(False)
        quick.until(lambda: quick.bridge.readings.newest.beaten)
    stands_still()
    time.sleep(0.2)
    assert quick.states[-1]["state"] == "active" and not quick.bridge.rail.shut_de, "nobody moved the arm"
    quick.student.starts(("wait", 30.0), ("home",))
    time.sleep(0.3)
    stands_still()
    (phase, sentence_de), = quick.until(quick.student.ends)
    assert phase == "error" and "Sekunde" in sentence_de
    assert [ours.plain(said) for said in quick.notices()] == [sentence_de]


@pytest.mark.parametrize("first", ["the heartbeat", "the program"])
def test_whoever_wakes_first_after_a_standstill_nothing_goes_to_the_arm(quick, first):
    """The heartbeat, the program and the reading come back in any order."""
    quick.student.starts(("replay",))
    sets_out(quick)
    quick.link.on_its_thread(lambda: setattr(quick.link, "sampling", False))
    sent, beat = len(pieces(quick)), quick.bridge.heartbeat
    if first == "the program":                   # the node's sensor loop has not turned yet, so no heartbeat goes out
        quick.server.sees = False
        time.sleep(0.05)
        quick.server._sensor_alive_mono = time.monotonic() - 10.0
    beat.last -= 5.0                             # as after a sleep
    (phase, sentence_de), = quick.until(quick.student.ends)
    assert phase == "error" and "Sekunde" in sentence_de and len(pieces(quick)) == sent


@pytest.mark.parametrize("moves", [lambda rig: rig.student.jogs(0.2, 0.5), lambda rig: rig.student.plays(3),
                                   lambda rig: rig.student.starts(("home",))], ids=["a jog", "a playback", "a program"])
def test_nothing_moves_the_arm_of_a_robot_nobody_activated(untouched, moves):
    """Owner Q-C6: whatever a student starts, first comes the press."""
    asked = len(pieces(untouched))
    moves(untouched)
    assert untouched.until(untouched.notices) == [ours.NOT_ACTIVATED_DE]
    untouched.until(lambda: untouched.server._manual_replay_thread is None and not untouched.server.on_workflow)
    assert len(pieces(untouched)) == asked and untouched.states[-1]["state"] == "idle"
    assert untouched.activate().success
    untouched.state("active")
    assert untouched.student.jogs(0.2, 0.5).success


def test_a_card_that_says_idle_again_keeps_the_button_s_name(untouched):
    """What kept the arm from its power is over, or somebody took it out of a press' hands: it is a robot nobody activated."""
    untouched.bridge.activation.power("Ein Servo antwortet nicht.")
    assert "Servo" in untouched.bridge.rail.shut_de
    untouched.bridge.activation.power("")
    assert untouched.bridge.activation.state == "idle" and untouched.bridge.rail.shut_de == ours.NOT_ACTIVATED_DE


@pytest.mark.parametrize("ends", ["let go of on the way home", "refused at the table", "with nobody who reads the arm"])
def test_a_second_press_that_comes_to_nothing_takes_the_first_one_back(swift, monkeypatch, ends):
    """The card and the rail are of one mind: what the page shuts, the robot refuses, in the same words."""
    from edubotics_robot.arm_bridge import driver
    from std_srvs.srv import SetBool

    assert swift.student.jogs(0.2, 0.5).success
    if ends.startswith("let go"):
        assert swift.activate().success
        swift.until(lambda: swift.bridge.readings.newest.state == "moving")
        assert swift.call(SetBool, "/v1/set_torque", data=False).success
        card = swift.state("idle")
    elif ends.startswith("refused"):
        monkeypatch.setattr(driver.node, "boot_home_floor_decision", lambda pose: (False, 0.02))
        assert swift.activate().success
        card = swift.state("failed")
    else:
        swift.link.sampling = False
        time.sleep(1.0)
        assert not swift.activate().success
        card = swift.state("failed")
        swift.link.sampling = True
        swift.until(lambda: swift.bridge.readings.now(0.2))
    asked, says_de = len(pieces(swift)), ours.NOT_ACTIVATED_DE if card["state"] == "idle" else ours.over(card["message"])
    assert swift.bridge.rail.refusal_de == says_de
    time.sleep(1.1)                              # what was said just now stands on the page
    told = len(swift.notices())
    swift.student.jogs(0.2, 0.5)
    assert swift.until(lambda: swift.notices()[told:]) == [says_de] and len(pieces(swift)) == asked
    monkeypatch.undo()
    assert swift.activate().success and swift.state("active")
    assert swift.student.jogs(0.2, 0.5).success


def test_a_model_moves_no_arm_that_nobody_activated(untouched):
    """The node asks before it claims the arm; whoever does not, and sends a row, moves nothing either."""
    untouched.server.start_a_run()
    untouched.server.rail.publish(row())
    untouched.until(lambda: untouched.server.ends)
    assert untouched.server.ends[0][2] == ours.NOT_ACTIVATED_DE and ("mode", ("setpoint",)) not in untouched.asked()


def test_while_the_rail_is_shut_nothing_moves_the_arm_and_a_hand_may_guide_it(swift):
    swift.link.link_state("lost", "absent", "no_board")
    swift.link.link_state("ok", "absent", "ok")
    why_de = swift.state("failed")["message"]
    sent = len(pieces(swift))
    for moves in (lambda: swift.student.jogs(0.2, 0.5), lambda: swift.student.plays(3), lambda: swift.student.starts(("home",), name="q")):
        time.sleep(1.1)                          # what was said just now stands on the page
        said = len(swift.notices())
        moves()
        assert swift.until(lambda: swift.notices()[said:]) == [why_de], "none says anything else by itself"
        swift.until(lambda: swift.server._manual_replay_thread is None and not swift.server.on_workflow)
    swift.student.starts(("home",))
    assert swift.until(swift.student.ends) == [("error", why_de)]
    swift.server.start_a_run()
    swift.server.rail.publish(row())
    swift.until(lambda: swift.server.ends)
    assert swift.server.ends[0][2] == why_de
    assert len(pieces(swift)) == sent and ("mode", ("setpoint",)) not in swift.asked()
    assert swift.student.guides(True).success and swift.link.state == "limp"
    assert swift.student.guides(False).success and swift.link.state == "hold"
    assert swift.bridge.rail.shut_de == why_de and swift.states[-1]["state"] == "failed"
    swift.until(lambda: swift.link.state == "hold")
    assert swift.activate().success
    swift.state("active")
    assert swift.student.jogs(0.2, 0.5).success


def row():
    from bridge_rig import message

    return message([(0, HOME)])


def test_a_movement_that_was_on_its_way_when_the_cable_went_is_no_second_news(swift):
    """Its answer comes after the rail was shut, and says less."""
    swift.student.starts(("replay",), ("home",), seconds=1)
    sets_out(swift)
    time.sleep(0.3)                              # it has its answer, and the next one is not on its way yet
    swift.link.lose("trajectory")
    swift.link.meanwhile("trajectory", lambda: swift.link.link_state("lost", "absent", "no_board"))
    (phase, sentence_de), = swift.until(swift.student.ends)
    time.sleep(0.3)
    assert phase == "error" and swift.notices() == [sentence_de] == [ours.over(texts_de.sentence("no_board"))]


def test_what_only_follows_from_the_first_fault_is_not_said_again(swift):
    """On the card neither: with a whole movement the arm link has parts of it left when the board stops, and the board refuses them."""
    first_de = ours.over(texts_de.sentence("no_board"))
    swift.link.link_state("lost", "absent", "no_board")
    swift.link.say("traj_aborted")
    swift.link.link_state("ok", "absent", "ok")
    swift.link.latch("link_lost")
    assert swift.notices() == [first_de]
    assert swift.state("failed")["message"] == first_de == swift.bridge.rail.shut_de
    swift.link.latch("stop_key")
    swift.link.say("traj_aborted")
    assert swift.notices()[1:] == [texts_de.sentence("stop_key")], "this is news"
    assert swift.state("failed")["message"] == texts_de.sentence("stop_key") == swift.bridge.rail.shut_de


def test_a_cable_that_took_the_board_s_power_is_one_box(swift):
    """The board starts anew when it is back. The card says that, for it is what is true now; the student has read enough."""
    swift.student.plays(20)
    swift.until(lambda: swift.link.state == "moving")
    swift.link.link_state("lost", "absent", "no_board")
    swift.until(lambda: not swift.bridge.motions.under_way())
    swift.link.link_state("ok", "absent", "ok")
    swift.link.restart(holding=True)
    swift.until(lambda: swift.bridge.readings.newest.latches == {"restart_hold"})
    time.sleep(0.5)
    assert swift.notices() == [ours.over(texts_de.sentence("no_board"))]
    assert swift.state("failed")["message"] == ours.ARM_BOARD_RESTARTED_DE == swift.bridge.rail.shut_de


@a_lesson
def test_a_stop_whose_answer_gets_lost_asks_for_no_activation(lesson):
    """The arm link shakes hands with the board anew then, and the first readings after that say „no heartbeat yet“: that was taken for a
    second without one, while „Arm festsetzen“ was still at the torque."""
    for _ in range(3):
        begins(lesson, "a playback")
        lesson.moving()
        with lesson.robot._wire.lock:
            lesson.robot.board.answer_late("STOP", None)
        assert lesson.student.guides(False).success
        time.sleep(1.5)
        assert lesson.rig.notices() == [] and not lesson.rig.bridge.rail.shut_de and lesson.rig.states[-1]["state"] == "active"
        assert lesson.student.goes_home().success


def test_a_jog_that_was_told_to_stop_is_nothing_to_interrupt_and_has_the_arm_still(swift):
    """Two questions: ``under_way``, whether something can be interrupted; ``by_hand``, whether a movement by hand still holds the arm.
    „Arm festsetzen“ goes by the second when nobody has seen the arm for a while: a „no“ would send the student to restart the
    environment."""
    link, motions = swift.link, swift.bridge.motions
    jog = threading.Thread(target=lambda: swift.student.jogs(0.8, 8.0), daemon=True)
    jog.start()
    swift.until(lambda: link.state == "moving")
    link.on_its_thread(lambda: setattr(link, "sampling", False))
    time.sleep(1.4)                              # longer than „fest“ believes the last reading
    assert motions.under_way() and motions.by_hand()
    link.holds_back("stop_on_path", 1.9)
    swift.server._manual_stop_event.set()        # the first thing „fest“ does
    swift.until(lambda: ("stop_on_path", ()) in swift.asked())
    assert not motions.under_way() and motions.by_hand(), "it brakes, and holds the arm until it stands"
    link.latch("stop_key")
    swift.until(lambda: swift.bridge.rail.shut_de)
    assert swift.server._set_follower_torque(True), swift.server._last_torque_reason()
    assert motions.by_hand(), "it held the arm all the while"
    link.on_its_thread(lambda: setattr(link, "sampling", True))
    jog.join(20)


def test_an_abort_of_what_the_student_has_stopped_already_is_no_news(swift):
    """A slow PC: the answer to the movement gets lost, the arm link sends the rest of it no more, and the board says so."""
    swift.student.plays(20)
    swift.until(lambda: swift.link.state == "moving")
    assert swift.student.guides(False).success
    swift.link.say("traj_aborted")
    time.sleep(0.3)
    assert swift.notices() == [] and not swift.bridge.rail.shut_de and swift.states[-1]["state"] == "active"
    swift.student.plays(20)
    swift.until(lambda: swift.link.state == "moving")
    swift.link.say("traj_aborted")
    swift.until(lambda: swift.notices() == [ours.over(texts_de.sentence("traj_aborted"))])


def test_the_same_fault_after_the_next_press_is_news(swift):
    swift.link.latch("stop_key")
    swift.state("failed")
    assert swift.activate().success
    swift.until(lambda: swift.link.state == "moving")
    swift.link.say("traj_aborted")
    said_de = texts_de.sentence("traj_aborted")
    assert swift.state("failed")["message"] == ours.over(said_de)
    swift.until(lambda: swift.notices()[1:] == [ours.over(said_de)])


@pytest.mark.parametrize("moves", [True, False])
def test_a_board_that_restarted_under_a_motion_is_said_and_under_a_resting_arm_the_card_says_it(swift, moves):
    if moves:
        swift.student.plays(10)
        sets_out(swift)
    swift.link.restart(holding=False)
    assert swift.state("failed")["message"] == ours.ARM_BOARD_RESTARTED_DE
    swift.until(lambda: swift.server._manual_replay_thread is None)
    assert swift.notices() == [ours.ARM_BOARD_RESTARTED_DE] * moves


MOVES = {"a program": lambda student: student.starts(("replay",), ("home",), seconds=20),
         "a program that waits": lambda student: student.starts(("wait", 30.0), ("home",)),
         "a jog": lambda student: threading.Thread(target=lambda: student.jogs(0.8, 4.0), daemon=True).start(),
         "a playback": lambda student: student.plays(20),
         "the way home": lambda student: (student.jogs(0.9, 1.0),
                                          threading.Thread(target=student.goes_home, daemon=True).start())}


@pytest.mark.parametrize("latch", ["collision", "stop_key"])
@pytest.mark.parametrize("what", MOVES)
def test_a_collision_ends_whatever_moves_as_the_stop_key_does(swift, what, latch):
    """Spec B's sentence says that the arm moves again once the robot is activated, so that has to be so (the owner's N7)."""
    from fake_link import sentence

    MOVES[what](swift.student)
    if what != "a program that waits":
        swift.until(lambda: swift.link.state == "moving")
    time.sleep(0.3)
    swift.link.latch(latch)
    assert swift.state("failed")["message"] == sentence(latch) == swift.bridge.rail.shut_de
    swift.until(lambda: not swift.bridge.motions.under_way())
    assert swift.notices() == [sentence(latch)] and 7 not in [phase for _, phase, _ in swift.server.communicator.said], "no CollisionModal"
    if "program" in what:
        assert swift.until(swift.student.ends) == [("error", ours.plain(sentence(latch)))]
    sent = len(pieces(swift))
    assert not swift.student.jogs(0.1, 0.4).success
    swift.student.starts(("home",), name="before")
    assert swift.until(lambda: swift.student.ends("before")) == [("error", ours.plain(sentence(latch)))]
    assert len(pieces(swift)) == sent and swift.link.latches == {latch}, "nothing of the node's before the activation"
    assert swift.activate().success and swift.state("active") and not swift.link.latches
    assert swift.student.jogs(0.1, 0.4).success
    swift.student.starts(("home",), name="after")
    assert swift.until(lambda: swift.student.ends("after")) == [("finished", "")]


def test_a_collision_on_the_way_home_of_the_activation_fails_it(swift):
    from fake_link import sentence

    assert swift.activate().success
    swift.until(lambda: swift.link.state == "moving")
    swift.link.latch("collision")
    assert swift.state("failed")["message"] == sentence("collision")
    assert swift.activate().success and swift.state("active")


def test_what_comes_in_the_last_moment_of_the_way_home_keeps_the_rail_shut(swift):
    """The arm is there, and the key is pressed before the card says so."""
    home = swift.bridge.home
    arrived = home.arrived

    def and_the_key(generation: int):
        said = arrived(generation)
        swift.link.latch("stop_key")
        return said
    home.arrived = and_the_key
    assert swift.activate().success
    assert swift.state("failed")["message"] == texts_de.sentence("stop_key")
    time.sleep(0.3)
    assert swift.bridge.rail.shut_de and swift.states[-1]["state"] == "failed" and not swift.bridge.rail.claimed
    home.arrived = arrived
    assert swift.activate().success
    swift.state("active")


def test_a_late_word_to_stop_stops_nobody_newer(swift):
    rail = swift.bridge.rail
    for mine, told in ((rail.generation - 1, 0), (rail.generation, 1)):
        before = swift.asked().count(("stop_on_path", ()))
        assert rail.comes_to_rest(mine)
        assert swift.asked().count(("stop_on_path", ())) == before + told


def test_a_press_that_is_refused_has_ended_the_motion_and_gives_the_arm_back(swift):
    swift.student.starts(("wait", 30.0), ("home",))
    time.sleep(0.3)
    swift.link.on_its_thread(lambda: setattr(swift.link, "sampling", False))
    time.sleep(0.6)
    assert not swift.activate().success
    assert swift.until(swift.student.ends) == [("error", ours.ENDED_BY_THE_PRESS_DE)] and not swift.bridge.rail.claimed
    swift.link.on_its_thread(lambda: setattr(swift.link, "sampling", True))
    swift.until(lambda: swift.activate().success)
    swift.state("active")
    assert swift.student.jogs(0.1, 0.4).success


def test_a_program_that_gets_no_torque_while_the_rail_is_shut_is_told_what_leads_out(swift):
    """Nobody can read the arm, so the node does not start it at all, and gives the bridge's reason."""
    swift.link.link_state("lost", "absent", "no_board")
    swift.link.on_its_thread(lambda: setattr(swift.link, "sampling", False))
    time.sleep(0.6)
    said = swift.student.starts(("home",))
    assert not said.success and said.message.endswith(ours.over(texts_de.sentence("no_board"))), said.message


def test_whoever_locks_the_arm_after_a_moment_without_readings_disturbs_no_program(quick):
    """The arm link stood still for less than the board's second: the newest reading says nothing any more, and the program moves."""
    quick.student.starts(("replay",), ("home",), seconds=4)
    sets_out(quick)
    before = len(quick.asked())
    quick.link.sampling = False
    time.sleep(0.55)                             # more than ``AGE_S``, and far from the second that is a break
    threading.Timer(0.1, lambda: setattr(quick.link, "sampling", True)).start()
    assert quick.student.guides(False).success
    assert quick.until(lambda: quick.student.ends(), 30) == [("finished", "")]
    assert "energise" not in [what for what, _ in quick.asked()[before:]] and quick.notices() == []


@pytest.mark.parametrize("comes", ["the cable", "the key", "a press"])
def test_a_jog_that_is_hit_while_it_asks_for_the_torque_says_why_and_lets_go_of_the_arm(swift, comes):
    """The arm is stiff and well, and the hit comes while it is looked at, the only wait a held arm has there. „Bitte die Umgebung neu
    starten“ was wrong, and the node kept the hand control for 30 s."""
    power = swift.bridge.power
    looks = power._new_reading

    def and_then(by: float):
        power._new_reading = looks
        if comes == "the cable":
            swift.link.link_state("lost", "absent", "no_board")
        elif comes == "the key":
            swift.link.latch("stop_key")
        else:
            assert swift.activate().success
        return looks(by)
    power._new_reading = and_then
    said = swift.student.jogs(0.2, 0.5)
    assert (said.success, said.message) == (False, "Bewegung abgebrochen.") and not swift.server.on_manual
    assert swift.notices() == [{"the cable": ours.over(texts_de.sentence("no_board")), "the key": texts_de.sentence("stop_key"),
                                "a press": ours.ENDED_BY_THE_PRESS_DE}[comes]]
    swift.link.link_state("ok", "absent", "ok")
    if comes != "a press":
        swift.until(lambda: swift.activate().success)
    swift.state("active")
    swift.student.starts(("home",))
    assert swift.until(swift.student.ends) == [("finished", "")]


def test_a_press_whose_way_home_is_refused_leaves_the_sentence_that_leads_out(swift, monkeypatch):
    """The arm does not go home, so nobody may be told that it does, nor what the card said before."""
    from edubotics_robot.arm_bridge import driver

    swift.student.starts(("wait", 30.0), ("home",))
    time.sleep(0.3)
    monkeypatch.setattr(driver.node, "boot_home_floor_decision", lambda pose: (False, 0.05))
    assert swift.activate().success
    assert swift.until(swift.student.ends) == [("error", ours.ENDED_BY_THE_PRESS_DE)] and "fährt" not in ours.ENDED_BY_THE_PRESS_DE
    card_de = swift.state("failed")["message"]
    assert card_de == driver.node.BOOT_HOME_FLOOR_REFUSAL_DE and swift.bridge.rail.shut_de == ours.over(card_de)
    swift.student.starts(("home",), name="later")
    assert swift.until(lambda: swift.student.ends("later")) == [("error", ours.plain(ours.over(card_de)))]


def test_a_movement_in_the_very_moment_of_the_press_does_not_outrun_it(swift):
    """It is accepted after the press has set out and before the arm is its own."""
    motions = swift.bridge.motions
    looks = motions.under_way

    def and_a_movement() -> bool:
        motions.under_way, sent = looks, pieces(swift).count("program")
        swift.until(lambda: pieces(swift).count("program") > sent)
        time.sleep(0.1)
        return looks()
    swift.student.starts(("replay",), ("home",), ("wait", 5.0), ("home",), seconds=1)
    sets_out(swift)
    motions.under_way = and_a_movement
    assert swift.activate().success
    assert swift.state("active")["message"] == "Der Roboter ist aktiv."
    assert swift.until(swift.student.ends) == [("error", ours.ENDED_BY_THE_PRESS_DE)]


def test_the_second_of_two_presses_in_one_moment_overtakes_nobody(swift):
    motions = swift.bridge.motions
    looks = motions.under_way
    swift.student.starts(("wait", 30.0), ("home",))
    time.sleep(0.3)
    motions.under_way = lambda: (time.sleep(0.3), looks())[1]        # each of them is between its first line and the arm
    answers: list = []
    presses = [threading.Thread(target=lambda: answers.append(swift.activate().success)) for _ in range(2)]
    [press.start() for press in presses]
    [press.join(20) for press in presses]
    assert sorted(answers) == [False, True] and swift.state("active")


def test_a_simulator_run_is_nobody_s_business_here(quick):
    quick.student.starts(("replay",), ("wait", 5.0), seconds=2, simulated=True, name="sim")
    time.sleep(0.5)
    quick.link.link_state("lost", "absent", "no_board")
    quick.link.link_state("ok", "absent", "ok")
    assert quick.activate().success
    quick.state("active")
    assert quick.student.ends("sim") == [], "and nobody waited for it"
    assert quick.until(lambda: quick.student.ends("sim")) == [("finished", "")]


# ── what was asked for before, and begins after ──────────────────────────────────────────────────────────────

def test_a_program_whose_start_was_still_checked_does_not_wake_up_after_the_activation(quick):
    """The camera is asked first, and that takes longer than the way home."""
    begun = threading.Event()

    def checks(workflow_json, workflow_id):
        begun.set()
        time.sleep(5.0)
    quick.server.workflow_manager._start_gate = checks
    starting = threading.Thread(target=lambda: quick.student.starts(("wait", 3.0), ("home",)), daemon=True)
    starting.start()
    assert begun.wait(5) and quick.activate().success
    assert quick.until(quick.student.ends) == [("error", ours.NOT_WHILE_ACTIVATING_DE)]
    quick.state("active")
    assert pieces(quick).count("program") == 0


def test_a_playback_that_was_still_judged_does_not_wake_up_after_the_activation(quick):
    begun = threading.Event()
    quick.server._fixture_guard = lambda simulated=False: (begun.set(), time.sleep(1.0), None)[2]
    said: list = []
    threading.Thread(target=lambda: said.append(quick.student.plays(5)), daemon=True).start()
    assert begun.wait(5) and quick.activate().success
    quick.state("active")
    quick.until(lambda: said)
    time.sleep(1.5)
    assert not said[0].success and pieces(quick).count("program") == 0


def test_a_jog_that_waited_for_another_does_not_wake_up_after_the_activation(quick):
    ends: list = []
    for _ in range(2):
        threading.Thread(target=lambda: ends.append(quick.student.jogs(0.2, 2.0)), daemon=True).start()
        time.sleep(0.2)
    assert quick.activate().success
    quick.state("active")
    quick.until(lambda: len(ends) == 2)
    sent = len(pieces(quick))
    time.sleep(1.0)
    assert not any(end.success for end in ends) and len(pieces(quick)) == sent


def test_an_old_jog_in_its_very_first_lines_is_waited_for(swift):
    """It has found its number valid and clears the node's stop flag, in the moment after the press has set it."""
    begins, holds, said = swift.server._manual_stop_event, swift.server._manual_lock.locked, []
    clear = begins.clear

    def over() -> None:
        said.append((swift.bridge.motions.over("Ende.", 10.0), holds()))

    def clears() -> None:
        begins.clear = clear
        threading.Thread(target=over, daemon=True).start()
        swift.until(begins.is_set)
        clear()
    swift.bridge.rail.claim(swift.bridge.rail.generation)
    begins.clear = clears
    assert not swift.student.jogs(0.2, 1.0).success
    swift.until(lambda: said)
    assert said == [(True, False)], "over, and it has let go of the arm"
    assert pieces(swift).count("program") == 0
    swift.bridge.rail.release()


@pytest.mark.parametrize("blocks", [[("home",)], [("wait", 4.0), ("home",)]])
def test_what_is_started_while_the_arm_goes_home_is_over_before_the_rail_opens(quick, blocks):
    """It was planned for an arm on its way. And its start does not stop the arm: the node asks for a torque that is there."""
    before = quick.asked().count(("energise", ()))
    assert quick.activate().success
    time.sleep(0.5)
    quick.student.starts(*blocks)
    assert quick.until(quick.student.ends) == [("error", ours.NOT_WHILE_ACTIVATING_DE)]
    assert quick.state("active")["message"] == "Der Roboter ist aktiv."
    assert quick.asked().count(("energise", ())) == before and pieces(quick).count("program") == 0


def test_a_program_that_does_not_end_keeps_the_arm_where_it_is(quick, monkeypatch):
    from edubotics_robot.arm_bridge import home

    monkeypatch.setattr(home, "ENDED_WITHIN_S", 1.0)
    held = threading.Event()
    monkeypatch.setattr(type(quick.server.workflow_manager), "_await_hat_handlers", lambda self, ctx: held.wait(20))
    quick.student.starts(("wait", 0.1))
    time.sleep(0.5)
    homes = pieces(quick).count("home")
    assert quick.activate().success
    assert quick.state("failed")["message"] == ours.MOTION_STAYS_DE
    assert pieces(quick).count("home") == homes and quick.bridge.rail.shut_de
    held.set()
    quick.until(quick.student.ends)
    assert quick.activate().success
    quick.state("active")


# ── and nothing that was not interrupted ends ────────────────────────────────────────────────────────────────

def test_a_slow_link_ends_nothing_and_no_movement_is_cut_short(quick):
    """The node counts a movement's time from when the arm has it: a late one makes the program longer, and nothing else."""
    quick.link.delay("trajectory", 0.4)
    assert quick.student.jogs(0.3, 2.0).success
    quick.student.starts(("replay",), ("wait", 0.2), ("home",), seconds=4)
    assert quick.until(quick.student.ends, 60) == [("finished", "")]
    begun = [(call.at, call.given[1][-1][0]) for call in quick.link.calls if call.what == "trajectory" and call.given[2] == "program"]
    for (at, lasts), (following, _) in zip(begun, begun[1:]):
        assert following - at >= lasts + 0.4 - 0.02, "it began before the one before it had ended"
    assert quick.states[-1]["state"] == "active" and quick.notices() == []


def test_the_node_s_own_torque_before_each_motion_ends_nothing(swift):
    for _ in range(3):
        assert swift.student.jogs(0.1, 0.4).success
        swift.student.plays(1)
        swift.until(lambda: swift.server._manual_replay_thread is None)
        assert swift.student.guides(True).success and swift.student.guides(False).success
        swift.student.starts(("replay",), seconds=1, name="again")
        swift.until(lambda: not swift.server.on_workflow)
    assert {end for end in swift.student.ends("again")} == {("finished", "")}
    assert swift.notices() == [] and swift.states[-1]["state"] == "active"


def test_a_student_s_own_stop_shuts_nothing(swift):
    swift.student.starts(("replay",))
    swift.until(lambda: swift.link.state == "moving")
    assert swift.student.stops().success
    assert swift.until(swift.student.ends) == [("stopped", "")]
    assert swift.student.jogs(0.1, 0.4).success and swift.notices() == []


def test_how_a_request_that_nobody_answers_ends(swift):
    """The arm link hangs: two seconds, then the movement is lost, and the node hears it in the thread that sent it."""
    swift.link.delay("trajectory", REQUEST_S + 0.2)
    swift.link.lose("trajectory")
    begun = time.monotonic()
    assert not swift.student.jogs(0.2, 0.5).success
    assert time.monotonic() - begun < REQUEST_S + 1.0 and swift.link.on_link_state is not None
