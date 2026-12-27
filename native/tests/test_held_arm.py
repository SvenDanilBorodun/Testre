# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""An arm that is held goes on from its goals and not from where it hangs under its own weight (C6-01).

The lesson's arm has weight (``studio_lesson.HANGS``). What is held here is what the servos are told, off the bus itself: a goal that
an ordinary click, a start or „Arm festsetzen“ moves by one tick for a joint that nobody moved would move it again with the next."""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE.parent / "bench")]
import family  # noqa: E402
import kit_tier  # noqa: E402  (the app's roots)
from edubotics_boardproto import convert  # noqa: E402
import weigh_the_kit  # noqa: E402
from studio_lesson import CLAW, GO_HOME, HOME, ON_THE_CUBE_RAD, Lesson, grasp, pin, repeat, to  # noqa: E402

pytestmark = pytest.mark.stack
TICK = 2 * math.pi / 4096
GOAL = (0.0, 0.64, 0.64, 0.0, 0.0, 0.0)
HANGS = (0.0, 0.012, -0.031, -0.006, 0.0, 0.0)           # a sound V1 in the Grundstellung


def sample(position, state="hold", torqued=True, goal=GOAL):
    import bridge_rig  # noqa: F401  (the shim first)
    from edubotics_robot.arm_bridge.link_iface import Sample

    return Sample(1.0, 1.0, 1, state, torqued, torqued, torqued, True, frozenset(), tuple(position), (0.0,) * 6, (0.0,) * 6, 0, goal=goal)


def beside(goal, *offs):
    return [g + off for g, off in zip(goal, offs)]


def begins_at(reading):
    import bridge_rig  # noqa: F401
    from edubotics_robot.arm_bridge import readings

    return readings.begins_at(reading)


def bound() -> float:
    import bridge_rig  # noqa: F401
    from edubotics_robot.arm_bridge import readings

    return readings.HANGS_AT_MOST_RAD


def test_a_held_arm_goes_on_from_its_goals_though_it_hangs_and_a_cube_holds_the_claw_open():
    hanging = beside(GOAL, *HANGS)
    assert begins_at(sample(hanging)) == list(GOAL)
    assert begins_at(sample([*hanging[:5], 0.25])) == list(GOAL), "the squeeze stays"


@pytest.mark.parametrize("joint", range(5))
def test_a_joint_further_off_than_weight_explains_gives_way_and_it_alone(joint):
    for way in (-1, 1):
        there = beside(GOAL, *HANGS)
        there[joint] = GOAL[joint] + way * (bound() - TICK)
        assert begins_at(sample(there)) == list(GOAL)
        there[joint] = GOAL[joint] + way * (bound() + TICK)
        assert begins_at(sample(there)) == [there[at] if at == joint else goal for at, goal in enumerate(GOAL)]


@pytest.mark.parametrize("how", [{"state": "limp", "torqued": False}, {"state": "mixed_torque", "torqued": False}, {"goal": None},
                                 *({"state": state} for state in ("moving", "stopping", "teleop", "setpoint"))])
def test_where_nobody_can_say_the_goal_it_is_where_the_arm_is(how):
    hanging = beside(GOAL, *HANGS)
    assert begins_at(sample(hanging, **how)) == hanging


def test_a_pc_that_stands_still_while_it_looks_does_not_begin_where_the_arm_hangs():
    """No reading comes for 0.7 s, less than the board's own second: the next one says the goals, and it is waited for."""
    import threading

    from bridge_rig import Rig
    import fake_link

    with Rig(fake_link.FakeLink(GOAL)) as rig:
        rig.ready()
        rig.link.hangs = HANGS
        rig.until(lambda: rig.bridge.readings.newest.position[2] < GOAL[2] - 0.03)
        hanging = list(rig.bridge.readings.newest.position)
        rig.link.sampling = False
        threading.Timer(0.7, lambda: setattr(rig.link, "sampling", True)).start()
        assert rig.bridge.rail.goes_on_from(hanging) == pytest.approx(GOAL, abs=1e-9)


def test_a_movement_waits_for_the_last_bit_of_the_one_before_it():
    """By the node's clock that one is over, and by the board's not yet: a reading of now is somewhere on its way, and trails it."""
    from bridge_rig import Rig
    from edubotics_robot.arm_bridge import driver
    import fake_link

    there = [0.4, *GOAL[1:]]
    with Rig(fake_link.FakeLink(GOAL)) as rig:
        rig.ready()
        rig.link.hangs = HANGS
        assert rig.link.trajectory(driver.node.JOINT_NAMES, [(0.0, list(GOAL)), (0.6, there)], "program", rig.link.stops).ok
        rig.until(lambda: rig.bridge.readings.newest.state == "moving")
        assert rig.bridge.rail.goes_on_from(list(rig.bridge.readings.newest.position)) == pytest.approx(there, abs=1e-9)


def test_the_bound_is_what_the_tower_guard_counts_on_and_the_rest_of_a_servo():
    """The guard's own formula with its own masses, in every pose: further than this a sound arm does not hang, or the guard is wrong."""
    from lib import driver_ast, gravity, hat_bars

    guard = driver_ast.load_geometry()
    most = 0.0
    for shoulder in range(0, 181, 9):
        for elbow in range(0, 181, 9):
            for wrist in range(-110, 111, 22):
                pose = [0.0, *map(math.radians, (shoulder, elbow, wrist)), 0.0]
                torques = gravity.holding_torques(guard, pose, masses=guard.TOWER_DROOP_LINK_MASSES_V1)
                for torque, design, at in zip(torques, guard.TOWER_DROOP_DESIGN_ENV_V1_RAD, guard.TOWER_DROOP_TAU_AC_V1_NM):
                    most = max(most, abs(torque) * design / at * guard.TOWER_DROOP_KAPPA_V1)
    assert 0 <= most / TICK + hat_bars.REST_TICKS - bound() / TICK < 1, most / TICK


# ── a lesson with an arm that has weight ──────────────────────────────────────────────────────────────────────

STEP = math.radians(5)
SAY = {"type": "edubotics_log", "inputs": {"MESSAGE": {"block": {"type": "text", "fields": {"TEXT": "hallo"}}}}}
IN_FRONT = {"mode": "drive_to", "target_x": 0.2, "target_y": 0.05}


@pytest.fixture(autouse=True)
def nobody_is_left(tmp_path):
    yield
    family.nobody_is_left(tmp_path)


@pytest.fixture
def lesson(tmp_path):
    with Lesson(tmp_path) as made:
        made.activates()
        does(made, mode="home")
        time.sleep(0.5)
        hung = off(made)
        assert hung[2] < -0.02 and hung[1] > 0.005, f"this arm weighs nothing: {hung}"
        yield made


def does(lesson, **how) -> None:
    said = lesson.jogs(**how)
    assert said["success"], (how, said["message"], lesson.pose())


def off(lesson) -> list:
    """How far each joint stands from its goal."""
    return [at - goal for at, goal in zip(lesson.pose(), lesson.goals.standing())]


def runs(lesson, *program, **payload) -> None:
    name = lesson.starts(*program, **payload)
    assert lesson.end_of(name) == ("finished", ""), lesson.tells(name)


def height(lesson) -> float:
    """Of the claw's tip at rest, in mm."""
    time.sleep(0.6)
    return lesson.claw()[2] * 1000


def test_a_step_by_hand_moves_its_joint_and_no_other_there_and_back(lesson):
    """The checker's twelve clicks and more: joint 1 alone took the arm from 199 to 17 mm."""
    begins = lesson.goals.standing()
    for joint in range(6):
        way = -1 if joint == CLAW else 1
        for number, delta in enumerate([way * STEP] * 6 + [-way * STEP] * 6):
            before = lesson.goals.standing()
            does(lesson, index=joint, delta=delta, duration_s=0.3)
            now = lesson.goals.standing()
            assert now[:joint] + now[joint + 1:] == before[:joint] + before[joint + 1:], (joint, number)
            assert now[joint] - before[joint] == pytest.approx(delta, abs=TICK)
    assert lesson.goals.standing() == pytest.approx(begins, abs=1.5 * TICK)


def test_steps_along_an_axis_and_the_turn_of_the_claw_come_back_to_where_they_began(lesson):
    does(lesson, **IN_FRONT)
    begins, high = lesson.goals.standing(), height(lesson)
    for _ in range(5):
        for index, delta in ((0, 0.02), (1, 0.02), (2, 0.02), (3, STEP)):
            for way in (1, -1):
                does(lesson, mode="cartesian", index=index, delta=way * delta, duration_s=0.3)
    assert lesson.goals.standing() == pytest.approx(begins, abs=4 * TICK)
    assert height(lesson) == pytest.approx(high, abs=2)


def test_the_start_of_a_program_and_the_lock_of_a_held_arm_tell_the_servos_nothing(lesson):
    """Six of each: 199 to 104 mm, and 16 mm each time."""
    since = lesson.goals.now()
    for _ in range(6):
        runs(lesson, SAY)
    for _ in range(6):
        assert lesson.guides(False)["success"]
    does(lesson, mode="home")
    assert lesson.goals.after(since) == []


def test_a_cube_stays_squeezed_through_the_next_program_a_jog_and_the_way_home_and_comes_free_at_the_first_click(tmp_path):
    with Lesson(tmp_path, {20: (0.21, 0.0)}) as lesson:
        lesson.activates()
        runs(lesson, GO_HOME, grasp(), GO_HOME)
        assert lesson.mat.held == 20
        squeezes = lesson.goals.standing()[CLAW]
        assert off(lesson)[CLAW] > 0.2
        runs(lesson, SAY)
        does(lesson, index=0, delta=0.3)
        does(lesson, mode="home")
        runs(lesson, GO_HOME)
        assert lesson.goals.standing()[CLAW] == squeezes and lesson.mat.held == 20
        lesson.jogs(index=CLAW, delta=-STEP)     # refused where it is told to be shut already
        assert lesson.goals.standing()[CLAW] <= squeezes and lesson.mat.held == 20, "„-“ never lets go of it"
        does(lesson, index=CLAW, delta=STEP)
        assert lesson.mat.held is None, off(lesson)


@pytest.mark.parametrize("what", ("a jog", "a playback", "the way home"))
def test_stopp_leaves_the_joints_that_did_not_move_where_they_were_told_to_be(lesson, what):
    """Only the base moves, there and back; the elbow would tell of each hold that takes the reading. In front of the arm: the tower's
    protection knows how far this one hangs, and keeps it further away than one without weight."""
    stood = lesson.goals.standing()[1:]
    for number in range(6):
        way = 1 if number % 2 == 0 else -1
        if what == "a jog":
            lesson.asks_for_a_jog(delta=0.5 * way, duration_s=4.0)
        elif what == "a playback":
            rows = [[0.5 * way * part, *HOME[1:], 4.0 * part] for part in (0.0, 1.0)]
            assert lesson.plays(json.dumps({"fps": 25, "points": rows}))["success"]
        else:
            does(lesson, delta=0.5 * way)
            lesson.asks_for_a_jog(mode="home")
        time.sleep(1.2)
        assert lesson.guides(False)["success"]
        assert lesson.goals.standing()[1:] == stood, number
        if what == "the way home":
            does(lesson, mode="home")


def test_the_way_home_of_an_activation_begins_at_the_goals_too(lesson):
    """„Roboter aktivieren“ on an arm that is held beside home, by its base alone: the others stay where they were told to be."""
    does(lesson, delta=0.4)
    stood, since = lesson.goals.standing()[1:], lesson.goals.now()
    lesson.activates()
    written = lesson.goals.after(since)
    assert len(written) > 300 and abs(lesson.goals.standing()[0]) <= TICK
    assert [goal for goal in written if goal.joint and abs(goal.rad - stood[goal.joint - 1]) > TICK / 2] == []


def test_a_place_the_hand_led_to_is_met_once_lower_and_not_lower_each_time(lesson):
    """A hand holds the arm where the place was saved, the servos let it hang from there."""
    assert lesson.guides(True)["success"]
    lesson.by_hand([0.3, 0.9, 0.9, -0.2, 0.2, 0.5])
    time.sleep(0.3)
    led, place = lesson.claw()[2] * 1000, lesson.captures("P1")
    assert lesson.guides(False)["success"]
    assert lesson.goals.standing() == pytest.approx([0.3, 0.9, 0.9, -0.2, 0.2, 0.5], abs=0.005), "no goal from before the hand"
    met = []
    for _ in range(3):
        runs(lesson, GO_HOME, to("P1"), destinations=[position("P1", place)])
        met.append(height(lesson))
    assert max(met) - min(met) < 1.5 and 5 < led - met[0] < 25, (led, met)


def position(name: str, place: dict) -> dict:
    assert place["success"], place
    return {"name": name, "kind": "pose", "x": place["world_x"], "y": place["world_y"], "z": place["world_z"],
            "joints": place["joint_positions"], "joint_names": place["joint_names"], "robot_type": "v1_studio"}


def test_ten_rounds_of_a_program_that_saves_where_it_is_and_comes_back(lesson):
    """„setze A = aktuelle Position; hebe an; bewege zu A“."""
    here = {"type": "edubotics_destination_current", "fields": {"NAME": "A"}}
    runs(lesson, pin("L", 0.2, 0.05), to("L"))
    begins, high = lesson.goals.standing(), height(lesson)
    runs(lesson, repeat(10, here, {"type": "edubotics_lift"}, to("A")))
    assert height(lesson) == pytest.approx(high, abs=2), (lesson.goals.standing(), begins)


def test_ten_times_saved_on_a_held_arm_and_driven_to_again(lesson):
    """There with the buttons, „Position merken“, away, back to it, and the same again from there."""
    does(lesson, **IN_FRONT)
    high = height(lesson)
    for number in range(10):
        place = lesson.captures(f"P{number}")
        does(lesson, index=0, delta=-0.3)
        runs(lesson, to(f"P{number}"), destinations=[position(f"P{number}", place)])
    assert height(lesson) == pytest.approx(high, abs=2)


def test_a_joint_that_is_pushed_keeps_its_goal_until_weight_no_longer_explains_it(lesson):
    """A hand holds joint 1 aside while another joint is moved: by 3 degrees it goes on pulling, by 10 it gives way."""
    base = lesson.board.arm.servos[0]
    moves = base.step
    for degrees, keeps in ((3, True), (10, False)):
        stood = lesson.goals.standing()
        with lesson.board.held():
            base.p += convert.rad_to_tick(math.radians(degrees), 1) - 2048
            base.step = lambda dt=0.001: True
        does(lesson, index=2, delta=STEP)
        assert (lesson.goals.standing()[0] == stood[0]) is keeps, degrees
        assert lesson.goals.standing()[0] == pytest.approx(stood[0] if keeps else lesson.pose()[0], abs=TICK)
        with lesson.board.held():
            base.step = moves
        does(lesson, index=2, delta=-STEP)
        does(lesson, mode="home")


def test_the_lessons_kit_is_what_the_product_measures_on_an_arm_that_has_weight(tmp_path):
    """The whole arm check, twenty poses. It goes by where the arm is read, so what hangs is in the droop envelope and in no offset."""
    record, kept = weigh_the_kit.weigh(tmp_path), kit_tier.a_weighed_arm_check()
    assert record["quality"]["poses_used"] == 20 and record["quality"]["rms_px"] < 0.2, record["quality"]
    for what in ("joint_offsets_rad", "droop_envelope_rad", "mat_pose"):
        assert record[what] == pytest.approx(kept[what], abs=0.002), f"{what}: native/tests/tools/weigh_the_kit.py writes the kit anew"
    assert max(map(abs, record["joint_offsets_rad"])) < 0.002 and 0.02 < max(record["droop_envelope_rad"]) < 0.06
