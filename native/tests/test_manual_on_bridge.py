# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a student does with the V1 by hand in the native app (spec C, C6-01): step by step, the way home, hand guiding, recording a
movement and playing it back, taking a pose, and Vormachen as a program; on the real robot tier, spec B's arm link and board
(``studio_lesson``). A V1 has no leader, so this is the ordinary kit (owner R6).

What the arm did is read off the servos, never off what an answer says."""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import threading
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import family  # noqa: E402
import kit_tier  # noqa: E402,F401  (the app's roots)
from edubotics_boardproto import texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402
from physical_ai_server.workflow.handlers import motion  # noqa: E402
from studio_lesson import A_CYCLE_RAD, GO_HOME, HOME, Lesson, pin, repeat, replay, to  # noqa: E402

pytestmark = pytest.mark.stack
A, B = [0.4, 0.9, 0.9, 0.0, 0.3, 0.9], [-0.4, 1.1, 0.8, 0.1, -0.3, 0.3]
TAUGHT = [0.3, 1.2, 1.1, -0.6, 0.1, 0.8]
BESIDE_THE_TOWER = [0.9, 0.3, 0.3, 0.0, 0.0, 0.5]                 # upright at the mast
STOPP_DE = "Fahrt in die Grundstellung gestoppt — der Arm hält seine aktuelle Position."


@pytest.fixture(autouse=True)
def nobody_is_left(tmp_path):
    yield
    family.nobody_is_left(tmp_path)


@pytest.fixture
def lesson(tmp_path):
    with Lesson(tmp_path) as made:
        made.activates()
        yield made


def recorded(lesson) -> dict:
    """The student leads the arm to and fro, and stops the recording."""
    assert lesson.records("start")["success"]
    for target in (A, B, A):
        lesson.by_hand(target)
    time.sleep(0.5)                              # the hand rests before it clicks: the last reading is some 0.1 s old on a slow PC
    take = lesson.records("stop")
    assert take["success"] and lesson.guides(False)["success"], take
    return take


def is_over(lesson) -> None:
    """A playback says nothing on the page when it is done."""
    lesson.page.until(lambda: lesson.page.inside("node('physical_ai_server')._manual_replay_thread is None"), 40.0)
    assert lesson.stands(0.5)


# ── the ordinary way ──────────────────────────────────────────────────────────────────────────────────────────

def test_each_joint_goes_step_by_step_both_ways_and_then_home(lesson):
    since = lesson.goals.now()
    for joint in range(6):
        for step in (0.087, -0.087) if joint != 5 else (-0.174, 0.087):      # the claw is wide open at home
            before = lesson.told()
            said = lesson.jogs(index=joint, delta=step)
            assert (said["success"], said["message"]) == (True, "Bewegung ausgeführt.")
            wanted = [q + step * (number == joint) for number, q in enumerate(before)]
            assert lesson.told() == pytest.approx(wanted, abs=0.002)
    before = lesson.told()
    assert lesson.jogs(mode="drive_to", target_x=0.2, target_y=0.05)["success"] and lesson.stands(0.5)
    x, y, _ = lesson.mat.claw(lesson.told())
    assert (x, y) == pytest.approx((0.2, 0.05), abs=0.003)
    assert lesson.jogs(mode="home")["message"] == "Der Arm steht in der Grundstellung."
    assert lesson.told() == pytest.approx([*HOME[:5], before[5]], abs=0.002), "and the claw stays as it was"
    assert lesson.goals.largest_step(since) < A_CYCLE_RAD and lesson.page.notices() == []


def test_the_claw_closes_and_opens_again_twenty_times_from_the_way_home(lesson):
    """What a student tries first. The servos rest anywhere within four ticks of their goal, as the driver grants a real one."""
    with lesson.board.held():
        for servo in lesson.board.arm.servos:
            servo.db = 4.0
    assert lesson.jogs(mode="home")["success"]
    for number in range(20):
        step = math.radians((1, 5, 10)[number % 3])
        for delta in (-step, step):
            said = lesson.jogs(index=5, delta=delta)
            assert said["success"], (number, delta, said["message"], lesson.pose()[5])
    refused = lesson.jogs(index=5, delta=math.radians(5))
    assert (refused["success"], refused["message"]) == (False, "Greifer außerhalb des zulässigen Bereichs.")
    assert lesson.jogs(mode="drive_to", target_x=0.2, target_y=0.05)["success"] and lesson.stands(0.5)
    for _ in range(6):
        for delta in (math.radians(5), -math.radians(5)):
            said = lesson.jogs(mode="cartesian", index=3, delta=delta)
            assert said["success"], (delta, said["message"], lesson.pose()[4])


@pytest.mark.parametrize("after", ("the lock", "the way home"))
def test_a_claw_that_a_hand_opened_wider_than_its_button_does_is_closed_with_the_button(lesson, after):
    """A hand opens the claw to 1.57 rad, the button to 0.90; the way home leaves it as it is."""
    for wide in (0.95, 1.2, 1.5):
        assert lesson.guides(True)["success"]
        lesson.by_hand([*HOME[:5], wide], 0.5)
        assert lesson.guides(False)["success"]
        if after == "the way home":
            assert lesson.jogs(mode="home")["success"]
        refused = lesson.jogs(index=5, delta=math.radians(5))
        assert (refused["success"], refused["message"]) == (False, "Greifer außerhalb des zulässigen Bereichs.")
        for degrees in (1, 5, 10, 10):
            stood, since = lesson.pose()[5], lesson.goals.now()
            said = lesson.jogs(index=5, delta=-math.radians(degrees))
            assert said["success"], (wide, degrees, stood, said["message"])
            assert lesson.stands(0.5) and lesson.pose()[5] == pytest.approx(stood - math.radians(degrees), abs=0.01)
            assert lesson.goals.largest_step(since) < A_CYCLE_RAD


def test_each_button_of_a_direction_moves_the_claw_along_that_one_and_back(lesson):
    """X, Y and Z of the table: the pupil looks at the arm, and sees at once when one goes the other way."""
    assert lesson.jogs(mode="drive_to", target_x=0.2, target_y=0.03)["success"]
    tip = lambda: lesson.mat.claw(lesson.told())     # noqa: E731
    for index, name in enumerate("XYZ"):
        for delta in (0.02, -0.02):
            before = tip()
            said = lesson.jogs(mode="cartesian", index=index, delta=delta)
            assert said["success"], (name, delta, said["message"])
            moved = [b - a for a, b in zip(before, tip())]
            assert moved == pytest.approx([delta if axis == index else 0.0 for axis in range(3)], abs=0.003), (name, delta)


def test_a_take_is_played_at_the_speed_that_was_set(lesson):
    """The way to its beginning takes the same time at each speed, so it is the differences that count."""
    take = recorded(lesson)["points_json"]
    lasted = {}
    for speed in (1.0, 2.0, 0.5):
        since = lesson.goals.now()
        assert lesson.plays(take, speed)["success"]
        is_over(lesson)
        moves = lesson.goals.moves(since)
        lasted[speed] = moves[-1] - moves[0]
    the_take = 2 * (lasted[1.0] - lasted[2.0])
    assert the_take > 3.0 and lasted[0.5] - lasted[1.0] == pytest.approx(the_take, rel=0.15), lasted


def test_vormachen_by_hand_becomes_a_program_that_runs_twice_in_a_row(lesson):
    """As the page does it: record, look at it on the arm, take a position, insert both as a program, run it; and again."""
    for _ in range(2):
        take = recorded(lesson)
        rows = json.loads(take["points_json"])
        assert take["sample_count"] == len(rows["points"]) > 80 and lesson.told() == pytest.approx(A, abs=0.01)
        since = lesson.goals.now()
        assert lesson.plays(take["points_json"])["message"] == "Wiedergabe gestartet."
        is_over(lesson)
        assert min(goal.rad for goal in lesson.goals.after(since) if goal.joint == 0) < -0.35, "over there"
        assert rows["points"][-1][:6] == pytest.approx(A, abs=0.015)
        assert lesson.told() == pytest.approx(rows["points"][-1][:6], abs=0.002), "and back"
        assert lesson.goals.largest_step(since) < A_CYCLE_RAD

        assert lesson.guides(True)["success"]
        lesson.by_hand(TAUGHT)
        place = lesson.captures("Position 1")
        assert place["success"] and place["joint_positions"] == pytest.approx(TAUGHT, abs=0.003)
        assert lesson.guides(False)["success"] and lesson.told() == pytest.approx(TAUGHT, abs=0.005), "it stays where the hand left it"
        assert lesson.jogs(mode="home")["success"]

        position = {"name": "Position 1", "kind": "pose", "x": place["world_x"], "y": place["world_y"], "z": place["world_z"],
                    "joints": place["joint_positions"], "joint_names": place["joint_names"], "robot_type": "v1_studio"}
        since = lesson.goals.now()
        name = lesson.starts(replay("Bewegung 1"), to("Position 1"), {"type": "edubotics_close_gripper"},
                             trajectories={"Bewegung 1": rows}, destinations=[position])
        assert lesson.end_of(name) == ("finished", ""), lesson.tells(name)
        assert lesson.told() == pytest.approx([*TAUGHT[:5], 0.0], abs=0.005)
        assert lesson.goals.largest_step(since) < A_CYCLE_RAD
    assert lesson.page.notices() == []


WAYS = ("a program", "a playback", "a jog", "the way home", "hand guiding")


def every_order() -> list:
    """Each of them after each, itself included, in one walk: an Euler circuit of the complete graph (Hierholzer)."""
    left, path, stack = {way: list(WAYS) for way in WAYS}, [], [WAYS[0]]
    while stack:
        if left[stack[-1]]:
            stack.append(left[stack[-1]].pop())
        else:
            path.append(stack.pop())
    return path


def begins(lesson, what: str) -> None:
    """At the first try, as a student presses it."""
    if what == "a program":
        lesson.starts(pin("L", 0.2, 0.1), pin("R", 0.2, -0.1), repeat(20, to("L"), to("R")))
    elif what == "a playback":
        rows = [[*A[:1], *HOME[1:5], 0.9, 0.0], [*B[:1], *HOME[1:5], 0.9, 4.0], [*A[:1], *HOME[1:5], 0.9, 8.0]]
        assert lesson.plays(json.dumps({"fps": 25, "points": rows}))["success"]
    elif what == "a jog":
        lesson.asks_for_a_jog(delta=0.8 if lesson.pose()[0] < 0 else -0.8, duration_s=4.0)
    elif what == "the way home":
        lesson.asks_for_a_jog(mode="home")
    else:
        assert lesson.guides(True)["success"]


def ends(lesson, what: str) -> None:
    assert (lesson.stops() if what == "a program" else lesson.guides(False))["success"]


def test_after_each_of_them_each_other_begins_without_a_detour(lesson):
    """„Stopp“ in the middle, and the next one at once: 25 orders."""
    order = every_order()
    assert len(set(zip(order, order[1:]))) == 25 == len(order) - 1
    before = None
    for what in order:
        since = lesson.goals.now()
        if before is not None:
            ends(lesson, before)
        begins(lesson, what)
        if what == "hand guiding":
            time.sleep(0.5)
            assert lesson.stands(0.2) and lesson.kernel()["torque_mask"] == 0
            lesson.by_hand([0.3 if lesson.pose()[0] < 0 else -0.3, *HOME[1:]], 0.4)
        else:
            if what != "the way home":           # which may be over before it began
                lesson.page.until(lambda: lesson.goals.moves(since), 40.0)        # a program's start takes seconds on a busy PC
            time.sleep(0.6)
            assert lesson.goals.largest_step(since) < A_CYCLE_RAD or before == "hand guiding", f"{what} after {before}: a jump"
        before = what
    ends(lesson, before)
    assert lesson.end_of(lesson.starts(GO_HOME)) == ("finished", "") and lesson.told()[:5] == pytest.approx(HOME[:5], abs=0.002)
    assert lesson.page.notices() == [] and lesson.page.cards()[-1]["state"] == "active"


@pytest.mark.parametrize("what", ("a jog", "a program"))
def test_a_pc_that_stands_still_right_after_the_press_refuses_nothing(lesson, what):
    """The robot tier gets no processor for 0.7 s, from somewhere within 40 ms of the press. Every press, and not one of some: 4 of 15 jogs
    were told „bitte die Umgebung neu starten“, and no program started for half a minute."""
    for number, after_ms in enumerate((0, 3, 6, 9, 12, 15, 18, 22, 26, 30, 35, 40)):
        said: list = []
        way = 0.05 if number % 2 == 0 else -0.05
        stood = lesson.goals.standing()[0]

        def presses() -> None:
            if what == "a jog":
                said.append(("", lesson.jogs(delta=way, duration_s=0.3)))
            else:
                said.append(lesson.tries_to_start({"type": "edubotics_wait_seconds", "fields": {"SECONDS": 0.1}}))
        press = threading.Thread(target=presses)
        press.start()
        time.sleep(after_ms / 1000)
        with family.standing_still(lesson.page.process.pid):
            time.sleep(0.7)
        press.join(40)
        name, answer = said[0]
        assert answer["success"], (after_ms, answer["message"])
        if what == "a jog":
            assert lesson.goals.standing()[0] == pytest.approx(stood + way, abs=0.002), after_ms
        else:
            assert lesson.end_of(name) == ("finished", ""), after_ms
    assert lesson.page.notices() == [] and lesson.page.cards()[-1]["state"] == "active"


# ── hand guiding ──────────────────────────────────────────────────────────────────────────────────────────────

def test_hand_guiding_is_one_off_and_one_on_and_nothing_else_is_asked_of_the_arm():
    """The V1 needs no hold before its torque-on: the board seeds every goal where the servo stands."""
    from bridge_rig import Rig
    from fake_link import FakeLink
    from moving_node import MovingServer, Student

    with Rig(FakeLink(HOME), server=MovingServer) as rig:
        rig.ready()
        rig.until(rig.server.communicator.get_latest_follower_joints)
        assert not rig.server._follower_rail_is_ros2_control()
        before = len(rig.asked())
        assert Student(rig).guides(True).success and rig.link.state == "limp"
        time.sleep(0.5)
        assert rig.asked()[before:] == [("torque_off", ())]
        assert Student(rig).guides(False).success and rig.link.state == "hold"
        assert rig.asked()[before:] == [("torque_off", ()), ("energise", ())]


def test_a_joint_at_the_end_of_its_way_is_named_when_the_arm_is_locked_and_the_hand_can_mend_it(lesson):
    """Without the board's reason the student read „bitte die Umgebung neu starten“ alone."""
    assert lesson.guides(True)["success"]
    with lesson.board.held():
        lesson.board.arm.force_present(4, 20)
    said = lesson.guides(False)
    assert not said["success"] and " Grund: " in said["message"] and "4" in said["message"].partition(" Grund: ")[2], said
    assert lesson.kernel()["torque_mask"] == 0
    lesson.by_hand(HOME, 0.5)
    assert lesson.guides(False)["success"] and lesson.told() == pytest.approx(HOME, abs=0.005)
    assert lesson.jogs(delta=0.1)["success"]


# ── the camera tower beside the way home ──────────────────────────────────────────────────────────────────────

def test_the_way_home_past_the_tower_is_refused_and_the_page_knows_it_before(lesson):
    lesson.page.subscribes("/edubotics/home_glide_state", "std_msgs/msg/String")

    def is_said(verdict: str) -> bool:
        return lesson.page.until(lambda: (heard := lesson.page.heard.get("/edubotics/home_glide_state"))
                                 and json.loads(heard[-1]["data"])["glide"] == verdict, 20.0)
    assert is_said("clear") and lesson.guides(True)["success"]
    lesson.by_hand(BESIDE_THE_TOWER)
    assert lesson.guides(False)["success"] and is_said("refused")
    since = lesson.goals.now()
    said = lesson.jogs(mode="home")
    assert (said["success"], said["message"]) == (False, motion.TOWER_ARM_STANDS_DE), "and no way begins there"
    assert lesson.goals.moves(since) == [] and lesson.told() == pytest.approx(BESIDE_THE_TOWER, abs=0.005)
    assert lesson.guides(True)["success"]
    lesson.by_hand([0.3, *HOME[1:]])
    assert lesson.guides(False)["success"] and is_said("clear")
    assert lesson.jogs(mode="home")["success"] and lesson.told()[:5] == pytest.approx(HOME[:5], abs=0.002)
    assert lesson.page.notices() == []


# ── what ends it, but for the student ─────────────────────────────────────────────────────────────────────────

ENDS_IT = {
    "the STOP key": (lambda lesson: presses_the_key(lesson), texts_de.sentence("stop_key")),
    "a restart of the board": (lambda lesson: lesson.board.restart(), ours.ARM_BOARD_RESTARTED_DE)}


def presses_the_key(lesson) -> None:
    for down in (True, False):
        lesson.board.press_the_key(down)
        time.sleep(0.2)


@pytest.mark.parametrize("how", ENDS_IT)
def test_what_the_board_ends_is_told_in_one_sentence_and_after_the_activation_everything_works(lesson, how):
    ends_it, sentence_de = ENDS_IT[how]
    for what in ("a jog", "a playback", "the way home"):
        told = len(lesson.page.notices())
        if what == "the way home":
            assert lesson.jogs(delta=-0.6)["success"]
        begun = lesson.goals.now()
        begins(lesson, what)
        lesson.page.until(lambda: lesson.goals.moves(begun))
        time.sleep(0.3)
        since = lesson.goals.now()
        ends_it(lesson)
        lesson.page.until(lambda: lesson.page.notices()[told:])
        assert lesson.stands() and lesson.goals.largest_step(since) < A_CYCLE_RAD
        assert lesson.page.notices()[told:] == [sentence_de]
        card_de = lesson.page.state("failed")["message"]
        assert card_de == sentence_de and lesson.kernel()["torque_mask"] == 0x3F, "and it holds, as the sentence says"
        since = lesson.goals.now()
        assert not lesson.jogs(delta=0.1)["success"] and lesson.goals.moves(since) == [], "nothing before the activation"
        lesson.activates()
        assert lesson.jogs(delta=0.1)["success"]
        assert lesson.end_of(lesson.starts(GO_HOME)) == ("finished", "")


def test_a_key_that_is_still_down_is_said_and_nothing_moves_until_it_is_let_go(lesson):
    lesson.board.press_the_key()
    lesson.page.state("failed")
    since = lesson.goals.now()
    lesson.page.call("/edubotics/activate")
    lesson.page.until(lambda: lesson.page.cards()[-1]["message"] == texts_de.sentence("stop_key_held"))
    assert lesson.goals.moves(since) == []
    lesson.board.press_the_key(False)
    time.sleep(0.2)
    lesson.activates()
    assert lesson.jogs(delta=0.1)["success"]


def test_the_arm_that_is_guided_by_hand_when_the_key_falls_can_be_held_and_activated(lesson):
    """The motors are off, so nothing stops: the take goes on, the arm is locked where it is, and moves after the activation."""
    assert lesson.records("start")["success"]
    lesson.by_hand(A)
    presses_the_key(lesson)
    lesson.by_hand(B)
    time.sleep(0.5)                              # as in ``recorded``: a take ends with the last reading before the click
    take = lesson.records("stop")
    assert take["success"] and take["sample_count"] > 40 and lesson.guides(False)["success"]
    assert lesson.told() == pytest.approx(B, abs=0.01)
    assert not lesson.jogs(delta=0.1)["success"]
    lesson.activates()
    assert lesson.plays(take["points_json"])["success"]
    is_over(lesson)
    assert lesson.told() == pytest.approx(B, abs=0.01)


# ── a kit without a leader ────────────────────────────────────────────────────────────────────────────────────

def test_a_kit_without_a_leader_offers_none_and_misses_nothing(lesson):
    said = lesson.page.said("arm_state")[-1]
    assert (said["follower_state"], said["leader_state"], said["leader_message"]) == ("ok", "absent", "")
    assert lesson.page.cards()[-1]["has_leader"] is False
    refused = lesson.records("start_leader")                  # no page offers it here: a V1 may have a leader, this kit has none
    assert refused["success"] is False and refused["message"].startswith("Der Leader-Arm sendet keine Daten"), refused
    assert lesson.jogs(delta=0.1)["success"]
