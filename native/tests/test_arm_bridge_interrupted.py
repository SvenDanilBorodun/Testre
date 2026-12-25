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

import functools
import inspect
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
from edubotics_boardproto import texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402
from edubotics_robot.arm_bridge.link_iface import REQUEST_S  # noqa: E402
from test_arm_bridge_backlog import A_PROCESS_THAT_STOPS, OnAWire  # noqa: E402

pytestmark = pytest.mark.stack
ON_THE_BOARD = pytest.mark.skipif(sys.platform == "win32", reason="spec B's soft board needs a C compiler")
STEP_RAD = 0.03                                  # a sweep of 0.3 rad/s makes 0.003 of them in a cycle
RUNS_OUT_S = 1.2                                 # a board nobody reaches ends the piece it has
HOME = [0.0, 0.64, 0.64, 0.0, 0.0, 0.9]
MOTIONS = ["a playback", "a program", "a jog"]


class Class:
    """A robot in a lesson: activated, and the node can move it."""

    def __init__(self) -> None:
        from goals import Goals
        from moving_node import MovingServer, Student

        self._over, self._late_s, self._looked_at = threading.Event(), 0.0, time.monotonic()
        threading.Thread(target=self._looks_at_the_clock, daemon=True).start()
        self.wire = OnAWire(server=MovingServer)
        self.wire.__enter__()
        self.rig, self.robot = self.wire.rig, self.wire.robot
        self.goals = Goals(self.robot.arm, self.robot._wire.lock)
        self.student = Student(self.rig)
        self.rig.until(lambda: self.rig.bridge.readings.newest and self.rig.bridge.readings.newest.torqued)
        self.rig.until(self.rig.server.communicator.get_latest_follower_joints)
        self.activates()
        self.robot.truths[:-1], self._late_s = [], 0.0       # what comes now is judged

    def activates(self) -> None:
        for _ in range(4):
            self.rig.until(lambda: self.rig.activate().success)
            state = self.rig.until(lambda: self.rig.states[-1]["state"] in ("active", "failed") and self.rig.states[-1])
            if state["state"] == "active":
                return
            assert self.stood_still(), state
        raise AssertionError(state)

    def _looks_at_the_clock(self) -> None:
        while not self._over.wait(0.02):
            now = time.monotonic()
            self._late_s, self._looked_at = max(self._late_s, now - self._looked_at - 0.02), now

    def stood_still(self) -> bool:
        """This process, for so long that nothing it says of a second is worth much."""
        looks = [truth.at for truth in self.robot.truths]
        return max(self._late_s, *(b - a for a, b in zip(looks, looks[1:])), 0.0) > 0.2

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
        self.wire.__exit__(None, None, None)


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


# ── on the board: what interrupts ────────────────────────────────────────────────────────────────────────────

@ON_THE_BOARD
@pytest.mark.parametrize("what", MOTIONS)
@pytest.mark.parametrize("out_s", [0.02, 0.3, 1.5])
@a_lesson
def test_the_cable_was_out_for_a_moment(lesson, what, out_s):
    ends = begins(lesson, what)
    since = lesson.moving()
    lesson.cable_out(out_s)
    lesson.is_over(since)
    failed(ends, what)
    said = lesson.rig.notices()                  # the piece may be missed before the cable is
    assert 1 <= len(said) <= 2 and all("aktivier" in sentence_de for sentence_de in said), said
    lesson.activates()
    lesson.stands_at_home()


def failed(ends: list, what: str, says: str = "aktivier") -> None:
    if what == "a program":
        (phase, sentence_de), = ends
        assert phase == "error" and says in sentence_de, ends
    elif what == "a jog":
        assert [success for success, _ in ends] == [False], ends


@ON_THE_BOARD
@pytest.mark.parametrize("what", ["a playback", "a program"])
@a_lesson
def test_the_servos_were_silent_for_a_moment_and_the_latch_went_by_itself(lesson, what):
    ends = begins(lesson, what)
    since = lesson.moving()
    lesson.silence(True)
    time.sleep(1.5)
    lesson.silence(False)
    lesson.is_over(since)
    failed(ends, what)
    assert texts_de.sentence("bus_ok") not in lesson.rig.notices(), "„Bewegungen sind wieder möglich“ is not so"
    assert ours.SERVOS_ANSWER_AGAIN_DE in lesson.rig.notices()


@ON_THE_BOARD
@pytest.mark.parametrize("what", MOTIONS)
@a_lesson
def test_the_board_restarted(lesson, what):
    ends = begins(lesson, what)
    since = lesson.moving()
    with lesson.robot._wire.lock:
        lesson.robot.board.reset()
    lesson.is_over(since)
    failed(ends, what)
    lesson.activates()
    lesson.stands_at_home()


@ON_THE_BOARD
@pytest.mark.parametrize("what", MOTIONS)
@a_lesson
def test_the_stop_key_ends_the_motion_and_the_activation_does_not_wake_it(lesson, what):
    ends = begins(lesson, what)
    since = lesson.moving()
    for down in (True, False):
        with lesson.robot._wire.lock:
            lesson.robot.board.io0_low = down
        time.sleep(0.2)
    lesson.is_over(since, 1.2)                   # the board takes no clear before
    failed(ends, what)
    lesson.activates()
    lesson.stands_at_home()


@A_PROCESS_THAT_STOPS
@pytest.mark.parametrize("stood_s", [1.6, 3.0])
@a_lesson
def test_the_arm_link_stood_still(lesson, stood_s):
    ends = begins(lesson, "a program")
    since = lesson.moving()
    os.kill(lesson.wire.arm_link.pid, signal.SIGSTOP)
    time.sleep(stood_s)
    os.kill(lesson.wire.arm_link.pid, signal.SIGCONT)
    lesson.is_over(since)
    failed(ends, "a program")


@A_PROCESS_THAT_STOPS
@a_lesson
def test_an_arm_link_that_stands_still_for_less_than_the_board_s_second_makes_no_jump(lesson):
    """The motion waits for it: the pieces behind it do not come in one burst. Where it stops in the very moment of a request it may
    lose the answer (0.3 s), and then the motion is over; there is no third way."""
    ends, went_on = begins(lesson, "a program"), 0
    since = lesson.moving()
    for stood_s in (0.1, 0.3, 0.5, 0.7, 0.8):
        os.kill(lesson.wire.arm_link.pid, signal.SIGSTOP)
        time.sleep(stood_s)
        os.kill(lesson.wire.arm_link.pid, signal.SIGCONT)
        time.sleep(1.3)
        assert lesson.goals.largest_step(since) < STEP_RAD, "the goal jumped"
        if lesson.rig.bridge.rail.shut_de:
            lesson.is_over(lesson.goals.now(), 2.0)
            failed(ends, "a program")
            return
        assert ends == [] and lesson.rig.notices() == []
        went_on += 1
    assert went_on == 5


@ON_THE_BOARD
@pytest.mark.parametrize("what", MOTIONS)
@a_lesson
def test_somebody_let_go_of_the_arm_and_held_it_again_between_two_pieces(lesson, what):
    from std_srvs.srv import SetBool

    ends = begins(lesson, what)
    since = lesson.moving()
    for on in (False, True):
        assert lesson.rig.call(SetBool, "/v1/set_torque", data=on).success
    lesson.is_over(since)
    failed(ends, what)
    assert lesson.rig.notices() == [ours.ARM_LET_GO_DE]


# ── on the board: the press wins ─────────────────────────────────────────────────────────────────────────────

@ON_THE_BOARD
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
    lesson.rig.state("active")
    assert lesson.goals.largest_step(since) < STEP_RAD, "the goal jumped"
    assert lesson.goals.standing() == pytest.approx(HOME, abs=0.01)
    failed(ends, what, ours.ENDED_BY_THE_PRESS_DE)
    assert lesson.rig.notices() == [ours.ENDED_BY_THE_PRESS_DE]
    lesson.stands_at_home()
    since = lesson.goals.now()
    begins(lesson, "a playback")
    lesson.rig.until(lambda: lesson.goals.moves(since))


@ON_THE_BOARD
@a_lesson
def test_somebody_who_lets_go_of_the_arm_on_its_way_home_has_no_activated_robot(lesson):
    from std_srvs.srv import SetBool

    assert lesson.student.jogs(0.8, 2.0).success
    assert lesson.rig.activate().success
    time.sleep(1.0)
    assert lesson.rig.call(SetBool, "/v1/set_torque", data=False).success
    lesson.rig.state("idle")
    lesson.rig.until(lambda: lesson.rig.states[-1]["message"] == ours.ARM_IS_LIMP_DE)


# ── with a link that does what a test tells it ───────────────────────────────────────────────────────────────

@pytest.fixture
def quick():
    """The same node over the fake link. ``quick.student``; the arm is activated, and no notice was given yet."""
    from bridge_rig import Rig
    from fake_link import FakeLink
    from moving_node import MovingServer, Student

    with Rig(FakeLink(HOME), server=MovingServer) as rig:
        rig.ready()
        rig.until(rig.server.communicator.get_latest_follower_joints)
        assert rig.activate().success
        rig.state("active")
        rig.student = Student(rig)
        yield rig


def pieces(rig) -> list:
    """What was asked of the arm, by purpose."""
    return [given[2] for what, given in rig.asked() if what == "trajectory"]


REFUSED = ["busy", "session", "overtaken", "torque_off", "latched", "bus_fault", "collision_latched", "link_stale", "bad_mode", "non_finite",
           "unknown_joints", "time_range", "traj_too_large", "armlink_gone"]


@pytest.mark.parametrize("code", REFUSED)
def test_a_piece_that_did_not_reach_the_arm_ends_the_program_with_one_sentence(quick, code):
    quick.student.starts(("replay",), ("home",))
    quick.until(lambda: pieces(quick).count("program") == 1)
    quick.link.answer("trajectory", code)
    (phase, sentence_de), = quick.until(quick.student.ends)
    assert phase == "error" and "aktivier" in sentence_de and not sentence_de.startswith("["), sentence_de
    said = quick.state("failed")["message"]
    assert ours.plain(said) == sentence_de and quick.notices() == [said]
    sent = len(quick.asked("mode"))
    time.sleep(1.5)
    assert len(quick.asked("mode")) == sent, "no piece after it"


@pytest.mark.parametrize("count", [1, 2])
def test_no_jog_is_done_whose_last_piece_did_not_arrive(quick, count):
    """There is no piece after it whose jump would show it."""
    quick.link.answer("trajectory", *["ok"] * (count - 1), "busy")
    said = quick.student.jogs(0.2, 0.6 if count == 1 else 1.6)
    assert (said.success, said.message) == (False, "Bewegung abgebrochen.")
    assert quick.notices() == [f"{ours.PIECE_LOST_DE} {ours.ACTIVATE_DE}"]


def test_a_program_that_was_waiting_is_over_too(quick):
    """It plans its next motion from where it believes the arm to be, and not from a reading."""
    quick.student.starts(("wait", 30.0), ("home",))
    time.sleep(0.3)
    quick.link.link_state("lost", "absent", "no_board")
    quick.link.link_state("ok", "absent", "ok")
    (phase, sentence_de), = quick.until(quick.student.ends)
    assert phase == "error" and sentence_de.startswith(texts_de.sentence("no_board"))


def test_a_second_without_a_heartbeat_ends_a_program_that_was_waiting_and_nothing_else(quick):
    """The PC stood still, or slept, while the arm did too: the board only holds then, and latches nothing."""
    def stands_still() -> None:
        quick.server.sees = False
        time.sleep(1.4)
        quick.server.sees = True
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
    quick.until(lambda: pieces(quick).count("program") == 1)
    quick.link.on_its_thread(lambda: setattr(quick.link, "sampling", False))
    sent, beat = len(pieces(quick)), quick.bridge.heartbeat
    beat.last -= 5.0                             # as after a sleep
    if first == "the heartbeat":
        beat.beat()
    else:
        quick.server.sees = False
    (phase, sentence_de), = quick.until(quick.student.ends)
    assert phase == "error" and "Sekunde" in sentence_de and len(pieces(quick)) == sent


def test_while_the_rail_is_shut_nothing_moves_the_arm_and_a_hand_may_guide_it(quick):
    from std_srvs.srv import Trigger

    quick.link.link_state("lost", "absent", "no_board")
    quick.link.link_state("ok", "absent", "ok")
    why_de = quick.state("failed")["message"]
    sent = len(pieces(quick))
    assert not quick.student.jogs(0.2, 0.5).success
    quick.student.plays(3)
    quick.until(lambda: quick.server._manual_replay_thread is None)
    quick.student.starts(("home",))
    assert quick.until(quick.student.ends) == [("error", why_de)]
    quick.server.start_a_run()
    quick.server.rail.publish(row())
    quick.until(lambda: quick.server.ends)
    assert quick.server.ends[0][2] == why_de
    assert len(pieces(quick)) == sent and ("mode", ("setpoint",)) not in quick.asked()
    assert quick.student.guides(True).success and quick.link.state == "limp"
    assert quick.student.guides(False).success and quick.link.state == "hold"
    assert quick.call(Trigger, "/v1/home").success, "the bridge's own way home is no motion of the node's"
    assert quick.bridge.rail.shut_de == why_de and quick.states[-1]["state"] == "failed"
    quick.until(lambda: quick.link.state == "hold")
    assert quick.activate().success
    quick.state("active")
    assert quick.student.jogs(0.2, 0.5).success


def row():
    from bridge_rig import message

    return message([(0, HOME)])


def test_a_simulator_run_is_nobody_s_business_here(quick):
    quick.student.starts(("replay",), ("wait", 1.0), seconds=2, simulated=True, name="sim")
    time.sleep(0.5)
    quick.link.link_state("lost", "absent", "no_board")
    quick.link.link_state("ok", "absent", "ok")
    assert quick.activate().success
    quick.state("active")
    assert quick.until(lambda: quick.student.ends("sim")) == [("finished", "")]


# ── what was asked for before, and begins after ──────────────────────────────────────────────────────────────

def test_a_program_whose_start_was_still_checked_does_not_wake_up_after_the_activation(quick):
    begun = threading.Event()

    def checks(workflow_json, workflow_id):
        begun.set()
        time.sleep(2.0)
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

def test_a_slow_link_ends_nothing_and_no_piece_is_cut_short(quick):
    """The node counts a piece's time from when the arm has it: a late one makes the motion longer, and nothing else."""
    quick.link.delay("trajectory", 0.4)
    assert quick.student.jogs(0.3, 2.0).success
    quick.student.starts(("replay",), ("wait", 0.2), ("home",), seconds=4)
    assert quick.until(quick.student.ends, 60) == [("finished", "")]
    begun = [(call.at, call.given[1][-1][0]) for call in quick.link.calls if call.what == "trajectory" and call.given[2] == "program"]
    for (at, lasts), (following, _) in zip(begun, begun[1:]):
        assert following - at >= lasts + 0.4 - 0.02, "it began before the one before it had ended"
    assert quick.states[-1]["state"] == "active" and quick.notices() == []


def test_the_node_s_own_torque_before_each_motion_ends_nothing(quick):
    for _ in range(3):
        assert quick.student.jogs(0.1, 0.4).success
        quick.student.plays(1)
        quick.until(lambda: quick.server._manual_replay_thread is None)
        assert quick.student.guides(True).success and quick.student.guides(False).success
        quick.student.starts(("replay",), seconds=1, name="again")
        quick.until(lambda: not quick.server.on_workflow)
    assert {end for end in quick.student.ends("again")} == {("finished", "")}
    assert quick.notices() == [] and quick.states[-1]["state"] == "active"


def test_a_student_s_own_stop_shuts_nothing(quick):
    quick.student.starts(("replay",))
    quick.until(lambda: pieces(quick).count("program") == 2)
    assert quick.student.stops().success
    assert quick.until(quick.student.ends) == [("stopped", "")]
    assert quick.student.jogs(0.1, 0.4).success and quick.notices() == []


def test_how_a_request_that_nobody_answers_ends(quick):
    """The arm link hangs: two seconds, then the piece is lost, and the node hears it in the thread that sent it."""
    quick.link.delay("trajectory", REQUEST_S + 0.2)
    quick.link.lose("trajectory")
    begun = time.monotonic()
    assert not quick.student.jogs(0.2, 0.5).success
    assert time.monotonic() - begun < REQUEST_S + 1.0 and quick.link.on_link_state is not None
