# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""An arm that is held goes on from its goals and not from where it hangs under its own weight (C6-01)."""

from __future__ import annotations

import math
from pathlib import Path
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE.parent / "bench")]
import product_path  # noqa: E402,F401  (the app's roots)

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
