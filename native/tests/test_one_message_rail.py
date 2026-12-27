# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A movement goes to the arm whole, and „Stopp“ stops it on its path (spec C, C6-01b).

What a pause of the PC costs is measured on spec B's rail and board on the simulated clock, with the messages the node's own
``chunked_publish`` makes. What a student's „Stopp“ does runs the node's own programs, jog, playback and way home
(``moving_node``) over the product's arm link process and spec B's board; the oracle reads the servo bus (``goals``)."""

from __future__ import annotations

import math
from pathlib import Path
import random
import sys
import threading
import time
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import product_path  # noqa: E402  (the app's roots)
import bridge_rig  # noqa: E402,F401  (the shim and today's files)
import family  # noqa: E402
sys.path.append(str(product_path.REPO / "native" / "devboard"))
from edubotics_boardproto import convert, texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402
from edubotics_robot.arm_bridge import rail  # noqa: E402
from test_arm_bridge_interrupted import HOME, a_lesson, pieces, quick, swift  # noqa: E402,F401
from physical_ai_server.workflow import trajectory_builder  # noqa: E402

pytestmark = pytest.mark.stack
STOPS = ["a program", "a jog", "a playback", "the way home"]
A_TICK = 2 * math.pi / 4096


# ── a pause of the PC in the middle of a movement ─────────────────────────────────────────────────────────────

LASTS_S, WAY_RAD = 10.0, 0.8


def way(t: float) -> float:
    """Joint 1, from rest to rest."""
    return WAY_RAD * (1 - math.cos(math.pi * min(1.0, max(0.0, t / LASTS_S)))) / 2


def drives(whole: bool, pause_at: float, pause_s: float) -> tuple:
    """``(whether it came to its end, the longest time joint 1's goal stood still on the way)`` of one movement. Every answer to a
    movement is held back while the PC stands still."""
    from edubotics_armlink import rail as spec_b
    from edubotics_devboard import armlink_rig

    rest = spec_b.home_pose()
    rig = armlink_rig.RailRig(rest, torque_on=True)
    now, plain = (lambda: rig.clock.monotonic_ns() / 1e9), rig._step
    begins = now() + pause_at
    ends = begins + pause_s

    def stands_still() -> None:
        left = int(max(0.0, ends - now()) * 1e6) if now() >= begins else 0
        rig.sb._late_next.pop("TRAJ", None)
        if left:
            rig.sb.answer_late("TRAJ", left)
        rig.sb._late_ids.update(dict.fromkeys(rig.sb._late_ids, left))
        plain()
    rig._step = stands_still
    refused: list = []

    def publishes(points) -> None:
        asked = rig.rail.submit(list(spec_b.JOINT_NAMES), [(t, q) for q, t in points])
        if not rig.run_until(lambda: asked.done, limit_s=5) or asked.result.code != "ok":
            refused.append(asked.result)
    patch = pytest.MonkeyPatch()
    try:
        patch.setattr(trajectory_builder, "time", SimpleNamespace(monotonic=now, sleep=rig.run_for))
        patch.setattr(trajectory_builder, "_takes_whole", {publishes: (lambda: None, list)} if whole else {})
        points = [([way(k / 30), *rest[1:]], k / 30) for k in range(1, round(30 * LASTS_S) + 1)]
        done = trajectory_builder.chunked_publish(publishes, points, lambda: bool(refused or rig.aborts))
        rig.run_for(0.2)
        first, last = (convert.rad_to_tick(way(LASTS_S * part), convert.JOINT_SIGNS[0]) for part in (0.05, 0.95))
        told = [(t, tick) for t, servo, tick in rig.goal_writes() if servo == 1]
        changes = [told[0], *(b for a, b in zip(told, told[1:]) if a[1] != b[1])]
        stood = [(b[0] - a[0]) / 1e6 for a, b in zip(changes, changes[1:]) if first <= a[1] <= last]
        arrived = abs(told[-1][1] - convert.rad_to_tick(WAY_RAD, convert.JOINT_SIGNS[0])) <= 2
        return done and arrived, max(stood, default=0.0)
    finally:
        patch.undo()
        rig.close()


@pytest.mark.parametrize("pause_s", [0.2, 0.4, 0.6, 0.8])
def test_a_pause_of_the_pc_in_a_movement_costs_nothing(pause_s):
    """FAILS FIRST (27 December): 28 of 35 lessons on a slow Windows 11 were red; „ein Teil von ihr ist nicht angekommen“."""
    moment = random.Random(round(pause_s * 10))
    for _ in range(12):
        at = moment.uniform(0.5, LASTS_S - 0.5)
        done, stood = drives(True, at, pause_s)
        assert done and stood < 0.1, f"a pause {at:.2f} s after the start: done {done}, stood still for {stood:.2f} s"


def test_a_pc_that_stands_still_while_the_board_has_to_be_fed_costs_a_long_movement_nothing():
    """40 s, and the board has room for 17: from then on the arm link gives it more as it runs. The board goes on alone meanwhile, for
    just less than the second it waits for a heartbeat (the checker, 27 December: 10 s fit into the board whole)."""
    from edubotics_armlink import rail as spec_b
    from edubotics_devboard import armlink_rig

    lasts, rest = 40.0, spec_b.home_pose()

    def path(t: float) -> float:
        """To and fro at up to 0.6 rad/s."""
        return WAY_RAD * math.sin(2 * math.pi * min(t, lasts) / 8) ** 2 if t > 0 else 0.0
    rig = armlink_rig.RailRig(rest, torque_on=True)
    try:
        points = [(k / 30, [path(k / 30), *rest[1:]]) for k in range(1, round(30 * lasts) + 1)]
        asked = rig.rail.submit(list(spec_b.JOINT_NAMES), points)
        assert rig.run_until(lambda: asked.done) and asked.result.code == "ok"
        base, stood = rig.base_of(asked), 0
        while (left := lasts - stood * 1.7) > 3.0:
            rig.sb.advance(900_000)
            rig.run_for(0.8)
            stood += 1
            assert rig.aborts == [], f"at {lasts - left:.1f} s"
        rig.run_for(left + 0.5)
        assert stood == 22 and len(rig.traj_frames_sent()) > 10 and rig.aborts == []
        beside = [abs(tick - convert.rad_to_tick(path((t - base) / 1e6), convert.JOINT_SIGNS[0]))
                  for t, servo, tick in rig.goal_writes() if servo == 1 and t > base + 50_000]
        assert len(beside) > 3900 and max(beside) <= 8, "no goal is farther beside its path than 20 ms of it"
    finally:
        rig.close()


def test_the_measurement_sees_what_pieces_of_a_second_cost():
    """Else the test above would say nothing. The next piece is due 3.0 s after the start."""
    assert drives(False, 2.9, 0.25)[1] > 0.1, "it stands still"
    assert drives(False, 2.9, 0.8)[1] > 0.6, "and for as long as the arm link is patient; before that it was over"


def test_the_board_runs_a_whole_movement_as_today_s_driver_would():
    """20 s, so most of it comes in the arm link's frames behind the first, and some of it waits for room on the board."""
    from edubotics_devboard import armlink_rig

    begins, ends = [0.0, 0.64, 0.64, 0.0, 0.0, 0.9], [0.9, 1.3, 1.1, -0.8, 0.4, 0.1]
    points = trajectory_builder.build_segment(begins, ends, 20.0)
    driver, rig = armlink_rig.DriverRail(begins), armlink_rig.RailRig(begins)
    try:
        names = list(bridge_rig.NAMES)
        stamped = [(q, int(t), round((t - int(t)) * 1e9)) for q, t in points]
        assert len(points) == 600 and driver.receive(names, stamped) == "ok"
        asked = rig.rail.submit(names, armlink_rig.rail_message(stamped))
        assert rig.run_until(lambda: asked.done) and asked.result.code == "ok"
        base = rig.base_of(asked)
        rig.run_for(20.5)
        assert rig.aborts == []
        writes, cycles = rig.goal_writes(), [state.fields["board_us"] for state in rig.states if state.fields["board_us"] >= base]
        for at in cycles[::7]:
            told, today = rig.goal_at(at + 5000, writes), driver.goal(min(at - base, 20_010_000))
            assert max(abs(a - b) for a, b in zip(told, today)) <= 1, (at - base) / 1e6      # it rounds before it interpolates
    finally:
        rig.close()


# ── what goes to the arm ──────────────────────────────────────────────────────────────────────────────────────

def requests(rig) -> list:
    return [given for what, given in rig.asked() if what == "trajectory" and given[2] == "program"]


def noted(rig) -> list:
    """What the node hands over from now on, as it makes it: ``[(positions, seconds)]`` of each message."""
    publishes, handed = rig.server._workflow_traj_publisher.publish, []

    def publish(message) -> None:
        handed.append([(point.time_from_start.sec + point.time_from_start.nanosec * 1e-9, list(point.positions))
                       for point in message.points])
        publishes(message)
    rig.server._workflow_traj_publisher.publish = publish
    return handed


def test_a_move_is_one_message(swift):  # noqa: F811
    """The jog's points are known from outside: from where the arm stands to where it says it went."""
    assert swift.student.jogs(0.1, 0.4).success
    handed, begins = noted(swift), swift.server.communicator.get_latest_follower_joints()
    sent = len(requests(swift))
    said = swift.student.jogs(0.8, 3.0)
    (names, points, _), = requests(swift)[sent:]
    leg = trajectory_builder.build_segment(begins, list(said.joints), 3.0, velocity_limit=4.72)
    assert len(points) == len(leg) == 90
    assert [t for t, _ in points] == pytest.approx([t for _, t in leg], abs=1e-6)
    assert all(q == pytest.approx(made, abs=1e-6) for (_, q), (made, _) in zip(points, leg))
    assert [points] == handed and names == swift.server.total_joint_order


def test_a_program_a_playback_and_the_way_home_send_each_movement_once(swift):  # noqa: F811
    assert swift.student.jogs(0.6, 0.4).success
    handed, sent = noted(swift), len(requests(swift))
    swift.student.starts(("replay",), ("home",), seconds=6)
    assert swift.until(swift.student.ends) == [("finished", "")]
    assert swift.student.jogs(0.6, 0.4).success and swift.student.goes_home().success
    assert swift.student.plays(4).success
    swift.until(lambda: swift.server._manual_replay_thread is None)
    went = requests(swift)[sent:]
    assert [points for _, points, _ in went] == handed and len(went) == 5, "recording, home; jog, home; playback"
    assert len(went[0][1]) > 6 * 25


# ── „Stopp“ ───────────────────────────────────────────────────────────────────────────────────────────────────

def begins(lesson, what: str) -> list:
    """A movement of joint 1 in one direction for longer than the test looks. Its end comes into the list."""
    ends: list = []

    def asks(how) -> None:
        threading.Thread(target=lambda: ends.append((lambda said: (said.success, said.message))(how())), daemon=True).start()
    if what == "a playback":
        assert lesson.student.plays(8, 0.1).success
    elif what == "a jog":                        # as quick as the node moves: 2.8 rad/s, and the servos trail by 0.1 rad
        asks(lambda: lesson.student.jogs(1.5, 0.2))
    elif what == "the way home":
        assert lesson.student.jogs(1.5, 2.0).success
        asks(lesson.student.goes_home)
    else:
        assert lesson.student.starts(("replay",), ("home",), seconds=8).success
    return ends


def presses_stopp(lesson, what: str) -> None:
    assert (lesson.student.stops() if what == "a program" else lesson.student.guides(False)).success


def goes_back(goals: list) -> float:
    """The servo's largest step against the way it was going."""
    steps = [b.rad - a.rad for a, b in zip(goals, goals[1:])]
    return max((abs(step) for step in steps if step * steps[0] < 0), default=0.0)


@pytest.mark.parametrize("what", STOPS)
@a_lesson
def test_stopp_stops_on_the_path(lesson, what):
    """FAILS FIRST: the arm ran the piece it had to its end, up to a second."""
    before = lesson.goals.now()
    ends = begins(lesson, what)
    lesson.rig.until(lambda: lesson.goals.moves(before))
    time.sleep(0.45)
    since, pressed = lesson.goals.now(), lesson.robot.arm.clock.now_us / 1e6
    presses_stopp(lesson, what)
    answered = lesson.robot.arm.clock.now_us / 1e6
    time.sleep(1.2)
    after = [goal for goal in lesson.goals.after(since) if goal.joint == 0]
    moving = [b.t_s for a, b in zip(after, after[1:]) if abs(b.rad - a.rad) > 1.5 * A_TICK]
    assert not moving or max(moving) - pressed < 1.0, f"it went on for {max(moving) - pressed:.2f} s"
    assert goes_back(after) < 3 * A_TICK, "it brakes along its path, and what locks the arm finds it at rest"
    assert lesson.goals.largest_step(since) < 0.03, "nothing jumped"
    assert answered - pressed < 2.0
    if what == "a program":
        assert lesson.rig.until(lesson.student.ends) == [("stopped", "")]
    elif ends:
        assert ends == [(False, "Bewegung abgebrochen." if what == "a jog" else
                         "Fahrt in die Grundstellung gestoppt — der Arm hält seine aktuelle Position.")]
    assert lesson.rig.notices() == [] and lesson.rig.states[-1]["state"] == "active"
    lesson.student.starts(("home",), name="the next")
    assert lesson.rig.until(lambda: lesson.student.ends("the next")) == [("finished", "")]
    assert lesson.goals.standing()[:5] == pytest.approx(HOME[:5], abs=0.01)


@pytest.mark.parametrize("what", ["a program", "a jog", "a playback"])
@a_lesson
def test_stopp_does_not_wait_for_the_answer_to_the_movement(lesson, what):
    """The arm link asks for a late answer for up to a second. The movement may be at the arm already, and it is the whole one."""
    with lesson.robot._wire.lock:
        lesson.robot.board.answer_late("TRAJ", 800_000)
    since = lesson.goals.now()
    begins(lesson, what)
    lesson.rig.until(lambda: lesson.rig.bridge.rail._lock.locked() and lesson.rig.bridge.rail._movement)
    time.sleep(0.2)
    presses_stopp(lesson, what)
    stands = lesson.goals.now()
    time.sleep(2.0)
    assert lesson.goals.moves(stands) == [], "the movement is not sent again behind the stop"
    assert lesson.goals.largest_step(since) < 0.03
    if what == "a program":
        assert lesson.rig.until(lesson.student.ends) == [("stopped", "")]
    assert lesson.rig.notices() == [] and not lesson.rig.bridge.rail.shut_de
    lesson.student.starts(("home",), name="the next")
    assert lesson.rig.until(lambda: lesson.student.ends("the next")) == [("finished", "")]


@pytest.mark.parametrize("what", ["a program", "a playback"])
@a_lesson
def test_the_press_does_not_wait_for_the_answer_to_the_movement_either(lesson, what):
    with lesson.robot._wire.lock:
        lesson.robot.board.answer_late("TRAJ", 800_000)
    since = lesson.goals.now()
    ends = begins(lesson, what)
    lesson.rig.until(lambda: lesson.rig.bridge.rail._lock.locked() and lesson.rig.bridge.rail._movement)
    time.sleep(0.2)
    assert lesson.rig.activate().success
    lesson.rig.state("active")
    assert lesson.goals.largest_step(since) < 0.03
    if what == "a program":
        assert lesson.rig.until(lesson.student.ends) == [("error", ours.ENDED_BY_THE_PRESS_DE)]
    assert ends == [] and lesson.rig.notices() == [ours.ENDED_BY_THE_PRESS_DE]
    lesson.stands_at_home()


# ── … in the very moment in which a movement is handed over ───────────────────────────────────────────────────

MOMENTS = ("before it has its number", "between its number and the pipe", "in the pipe", "before its answer", "right behind its answer")
SEEN_S = 0.15                                    # whoever looks for „Stopp“ does so 50 times a second, and a stop has its answer by then


class Press:
    """``press()`` once, at that ``moment`` of the next movement of the node's: ``came`` is what it answered."""

    def __init__(self, lesson, moment: str, press) -> None:
        self._lesson, self._press, self.came = lesson, press, []
        self._rail = lesson.rig.bridge.rail
        self._link, self._asks = self._rail._link, self._rail._link.trajectory
        self._over = threading.Event()
        if moment == MOMENTS[0]:
            hands_over = self._rail._hand_over

            def before(message):
                self._rail._hand_over = hands_over
                self._falls()
                return hands_over(message)
            self._rail._hand_over = before
        else:
            self._link.trajectory = getattr(self, "_" + moment.replace(" ", "_"))

    def _falls(self, seen_s: float = SEEN_S) -> None:
        self._link.trajectory = self._asks
        threading.Thread(target=lambda: (self.came.append(self._press()), self._over.set()), daemon=True).start()
        time.sleep(seen_s)

    def _between_its_number_and_the_pipe(self, *given):
        self._falls()
        return self._asks(*given)

    def _in_the_pipe(self, *given):
        """The arm link reads neither the movement nor what comes behind it."""
        def meanwhile() -> None:
            with family.standing_still(self._lesson.wire.arm_link.pid):
                stands.set()
                time.sleep(0.05)
                self._falls()
        stands = threading.Event()
        threading.Thread(target=meanwhile, daemon=True).start()
        assert stands.wait(5)
        return self._asks(*given)

    def _before_its_answer(self, *given):
        with self._lesson.robot._wire.lock:
            self._lesson.robot.board.answer_late("TRAJ", 500_000)
        threading.Timer(0.2, self._falls).start()
        return self._asks(*given)

    def _right_behind_its_answer(self, *given):
        answer = self._asks(*given)
        self._falls(0.0)
        return answer

    def is_over(self) -> None:
        assert self._over.wait(20), "the button got no answer"


def runs_none(lesson, since) -> None:
    """The arm rests, and what was on its way to it does not begin any more. The board is asked as well: a recording's first second
    hardly moves."""
    rests, readings = lesson.goals.now(), lesson.rig.bridge.readings
    time.sleep(1.0)
    assert readings.after(time.monotonic(), 5.0).state == "hold", "the movement was on its way, and the arm runs it"
    assert lesson.goals.moves(rests) == []
    assert lesson.goals.largest_step(since) < 0.03


@pytest.mark.parametrize("what", STOPS)
@a_lesson
def test_stopp_in_the_moment_of_the_handover_is_never_lost(lesson, what):
    """FAILS FIRST (the checker, 27 December: 5 of 120): the program said „stopped“, and the arm ran the whole movement."""
    for number, moment in enumerate(MOMENTS):
        if what == "the way home":
            assert lesson.student.jogs(1.5, 2.0).success
        since, press = lesson.goals.now(), Press(lesson, moment, lambda: presses_stopp(lesson, what))
        if what == "the way home":
            asked = threading.Thread(target=lesson.student.goes_home, daemon=True)
            asked.start()
        else:
            begins(lesson, what)
        press.is_over()
        runs_none(lesson, since)
        if what == "a program":
            assert lesson.rig.until(lesson.student.ends)[-1:] == [("stopped", "")], moment
        assert lesson.rig.notices() == [] and not lesson.rig.bridge.rail.shut_de, moment
        lesson.student.starts(("home",), name=f"the next {number}")
        assert lesson.rig.until(lambda: lesson.student.ends(f"the next {number}")) == [("finished", "")], moment
        assert lesson.goals.standing()[:5] == pytest.approx(HOME[:5], abs=0.01), moment


@pytest.mark.parametrize("what", ["a program", "a jog"])
@a_lesson
def test_the_press_in_that_moment_leaves_no_movement_behind(lesson, what):
    for moment in MOMENTS:
        since, press = lesson.goals.now(), Press(lesson, moment, lesson.rig.activate)
        begins(lesson, what)
        press.is_over()
        assert press.came[0].success, moment
        lesson.rig.until(lambda: lesson.rig.states[-1]["state"] == "active" and not lesson.rig.bridge.rail.claimed)
        runs_none(lesson, since)
        assert lesson.goals.standing()[:5] == pytest.approx(HOME[:5], abs=0.01), moment


@pytest.mark.parametrize("what", ["a program", "a jog"])
@a_lesson
def test_the_arm_let_go_in_that_moment_runs_no_movement(lesson, what):
    """The „off“ that waits for nobody. („Arm freischalten“ waits until a movement by hand is over.)"""
    from std_srvs.srv import SetBool

    for moment in MOMENTS:
        since, press = lesson.goals.now(), Press(lesson, moment, lambda: lesson.rig.call(SetBool, "/v1/set_torque", data=False))
        begins(lesson, what)
        press.is_over()
        assert press.came[0].success, (moment, press.came[0].message)
        rests, readings = lesson.goals.now(), lesson.rig.bridge.readings
        time.sleep(1.0)
        assert lesson.goals.moves(rests) == [] and lesson.goals.largest_step(since) < 0.03, moment
        assert readings.after(time.monotonic(), 5.0).state == "limp", moment
        lesson.rig.until(lambda: not lesson.rig.bridge.motions.under_way())
        lesson.activates()


@a_lesson
def test_the_end_of_the_environment_in_that_moment_leaves_no_movement_behind(lesson):
    """The heartbeats go on here, so whatever moves the arm afterwards is that movement; the bridge's timers have ended by then."""
    lesson.rig.bridge.rail.watch = lambda: None
    for moment in MOMENTS:
        since, press = lesson.goals.now(), Press(lesson, moment, lesson.rig.bridge.rail.close)
        begins(lesson, "a playback")
        press.is_over()
        runs_none(lesson, since)
        lesson.rig.until(lambda: not lesson.rig.bridge.motions.under_way())
        lesson.activates()


def test_stopp_is_asked_for_at_once_and_nothing_else_after_it(swift):  # noqa: F811
    swift.student.starts(("replay",), ("home",), seconds=60)
    swift.until(lambda: pieces(swift).count("program") == 1)
    time.sleep(0.2)
    before = len(swift.asked())
    begun = time.monotonic()
    assert swift.student.stops().success
    asked = next(call.at for call in swift.link.calls if call.what == "stop_on_path")
    assert asked - begun < 0.5, "it looks 50 times a second"
    time.sleep(0.5)
    assert set(swift.asked()[before:]) == {("stop_on_path", ())}
    assert swift.until(swift.student.ends) == [("stopped", "")]


def test_stopp_before_a_movement_has_its_number_does_not_wait_for_its_late_answer(swift):  # noqa: F811
    """Whoever looks beside the sender goes on looking: the stop that came first found nothing to stop, and the arm would drive for as
    long as the arm link is patient."""
    rail, takes, hands_over = swift.bridge.rail, swift.link.trajectory, swift.bridge.rail._hand_over
    out: list = []

    def before(message):
        rail._hand_over = hands_over
        threading.Thread(target=swift.student.stops, daemon=True).start()
        time.sleep(SEEN_S)
        return hands_over(message)

    def noted(*given):
        out.append(time.monotonic())
        answer = takes(*given)
        out.append(time.monotonic())
        return answer
    rail._hand_over, swift.link.trajectory = before, noted
    swift.link.holds_back("trajectory", 1.8)
    swift.student.starts(("replay",), ("home",), seconds=60)
    assert swift.until(swift.student.ends) == [("stopped", "")]
    asked, answered = out
    assert any(asked < call.at < answered for call in swift.link.calls if call.what == "stop_on_path"), "only the sender asked, afterwards"
    assert swift.link.state == "hold" and swift.notices() == [] and not rail.shut_de


def test_a_stop_under_the_number_before_ends_the_program_as_stopped_too(swift):  # noqa: F811
    """Whoever looks for „Stopp“ has read the number of the movement before, and gets no processor until the next one is on its way."""
    rail, reads = swift.bridge.rail, swift.link.stop_on_path
    swift.student.starts(("replay",), ("replay",), seconds=1)
    swift.until(lambda: swift.link.state == "moving")

    def late():
        swift.link.stop_on_path = reads
        with rail._numbers:
            rail._braked = 0                     # it was noted for the one before
        return reads()
    swift.link.holds_back("trajectory", 1.0)
    swift.until(lambda: pieces(swift).count("program") == 2)
    swift.link.stop_on_path = late
    assert swift.student.stops().success
    assert swift.until(swift.student.ends) == [("stopped", "")] and swift.notices() == [] and not rail.shut_de


def test_a_stop_whose_answers_get_lost_is_asked_for_until_the_arm_stands(swift):  # noqa: F811
    """Three answers in a row, and the student notices nothing of it."""
    swift.student.starts(("replay",), seconds=60)
    swift.until(lambda: pieces(swift).count("program") == 1)
    swift.link.answer("stop_on_path", "busy", "busy", "busy")
    assert swift.student.stops().success and swift.link.state == "hold"
    assert swift.until(swift.student.ends) == [("stopped", "")] and swift.notices() == [] and not swift.bridge.rail.shut_de


@pytest.mark.parametrize("who", ["„Stopp“", "„Roboter aktivieren“"])
def test_nobody_waits_for_the_answer_to_a_movement_to_stop_it(swift, who):  # noqa: F811
    swift.link.holds_back("trajectory", 8.0)
    swift.student.starts(("replay",), ("home",), seconds=60)
    swift.until(lambda: pieces(swift).count("program") == 1)
    pressed = time.monotonic()
    assert (swift.student.stops() if who == "„Stopp“" else swift.activate()).success
    swift.until(lambda: ("stop_on_path", ()) in swift.asked())
    assert time.monotonic() - pressed < 4.0
    assert swift.until(swift.student.ends) == [("stopped", "") if who == "„Stopp“" else ("error", ours.ENDED_BY_THE_PRESS_DE)]
    swift.state("active")
    assert pieces(swift).count("program") == 1


@a_lesson
def test_a_servo_that_never_rests_is_no_stop_that_was_lost(lesson):
    """The board has said that it holds. (The checker: every „Stopp“ took 3.1 s and the student was asked for an activation.)"""
    readings, tick = lesson.rig.bridge.readings, 6 * A_TICK
    puts = readings.on_sample

    def trembles(sample):
        way = tick if int(sample.board_s * 100) % 4 < 2 else -tick
        return puts(sample._replace(position=(sample.position[0] + way, *sample.position[1:]), velocity=(0.3, *sample.velocity[1:])))
    begins(lesson, "a program")
    lesson.rig.until(lambda: lesson.rig.bridge.rail._movement)
    time.sleep(0.3)
    readings.on_sample = trembles
    pressed = time.monotonic()
    presses_stopp(lesson, "a program")
    assert time.monotonic() - pressed < 2.5
    readings.on_sample = puts
    assert lesson.rig.until(lesson.student.ends) == [("stopped", "")]
    assert lesson.rig.notices() == [] and not lesson.rig.bridge.rail.shut_de


def test_a_stop_that_nobody_confirms_ends_as_an_interrupted_motion(swift):  # noqa: F811
    """No stop comes through for three seconds, and the arm goes on. It is told until it stops, and the student what has happened."""
    swift.student.starts(("replay",), seconds=60)
    swift.until(lambda: pieces(swift).count("program") == 1 and swift.link.state == "moving")       # asked for is not on its way yet
    swift.link.answer("stop_on_path", *["busy"] * 100_000)
    assert swift.student.stops().success
    swift.until(lambda: swift.notices() == [ours.over(ours.STOP_LOST_DE)])
    assert swift.link.state == "moving"
    swift.link._orders["stop_on_path"].clear()
    swift.until(lambda: swift.link.state == "hold")
    assert swift.state("failed")["message"] == ours.over(ours.STOP_LOST_DE) == swift.bridge.rail.shut_de
    assert swift.until(swift.student.ends) == [("stopped", "")], "the student stopped it"
    assert swift.activate().success and swift.state("active")
    assert swift.student.jogs(0.1, 0.4).success


def test_a_movement_that_is_refused_during_the_way_home_does_not_stop_that(quick):  # noqa: F811
    assert quick.activate().success
    quick.until(lambda: quick.link.state == "moving")
    assert not quick.student.jogs(0.2, 0.5).success
    quick.student.starts(("home",))
    quick.until(quick.student.ends)
    assert ("stop_on_path", ()) not in quick.asked()
    assert quick.state("active")["message"] == "Der Roboter ist aktiv."


def test_a_simulator_run_never_reaches_the_link(quick):  # noqa: F811
    before = len(quick.asked())
    quick.student.starts(("replay",), seconds=20, simulated=True, name="sim")
    time.sleep(1.0)
    assert quick.student.stops().success
    assert quick.until(lambda: quick.student.ends("sim")) == [("stopped", "")]
    assert quick.asked()[before:] == []


# ── an interrupted movement ───────────────────────────────────────────────────────────────────────────────────

@a_lesson
def test_the_board_is_told_as_soon_as_the_cable_is_back(lesson):
    """It has up to 17 s of the path in hand, and it hears nothing while the cable is out."""
    before = lesson.goals.now()
    assert lesson.student.plays(20, 0.1).success
    lesson.rig.until(lambda: lesson.goals.moves(before))
    time.sleep(0.5)
    lesson.robot.unplug()
    time.sleep(0.6)
    lesson.robot.plug()
    lesson.rig.until(lambda: lesson.rig.bridge.events.link_state.follower == "ok")
    time.sleep(0.4)
    stands = lesson.goals.now()
    time.sleep(3.0)
    assert lesson.goals.moves(stands) == [], "nobody told the board"
    lesson.rig.until(lambda: lesson.rig.states[-1]["state"] == "failed")
    assert set(lesson.rig.notices()) <= {ours.over(texts_de.sentence("no_board")), ours.over(texts_de.sentence("link_lost"))}
    lesson.activates()
    lesson.stands_at_home()


def test_an_interrupted_movement_is_stopped_until_it_stands_and_no_way_home_is(swift):  # noqa: F811
    assert swift.student.plays(60).success
    swift.until(lambda: pieces(swift).count("program") == 1)
    swift.link.answer("stop_on_path", *["busy"] * 3)
    swift.link.link_state("lost", "absent", "no_board")
    swift.until(lambda: swift.link.state == "hold")
    assert swift.asked().count(("stop_on_path", ())) >= 4, "asked again until it is so"
    swift.link.link_state("ok", "absent", "ok")
    told = swift.asked().count(("stop_on_path", ()))
    swift.until(lambda: swift.activate().success)
    assert swift.state("active") and swift.asked().count(("stop_on_path", ())) == told


def test_a_way_home_never_begins_on_an_arm_that_still_moves(quick, monkeypatch):  # noqa: F811
    """The cable is just back, and the press comes before the board has heard of the interruption."""
    monkeypatch.setattr(quick.bridge.rail, "watch", lambda: None)
    assert quick.student.plays(60).success
    quick.until(lambda: pieces(quick).count("program") == 1)
    quick.link.link_state("lost", "absent", "no_board")
    quick.link.link_state("ok", "absent", "ok")
    quick.until(lambda: quick.server._manual_replay_thread is None)
    assert quick.link.state == "moving"
    since = len(quick.asked())
    assert quick.activate().success
    quick.state("active")
    asked = [what for what, _ in quick.asked()[since:]]
    assert asked.index("stop_on_path") < asked.index("trajectory")


def test_the_rail_s_bounds_are_the_board_s():
    from edubotics_boardproto import arm_spec_gen as spec

    quickest_rad_s = 0.6 * 4.72                  # ``trajectory_builder._VELOCITY_SAFETY_FRACTION`` of the V1's limit
    brakes_s = quickest_rad_s / spec.RAD_PER_TICK / spec.A_STOP_TICKS_S2
    assert 2 * brakes_s < rail.HOLDS_WITHIN_S
