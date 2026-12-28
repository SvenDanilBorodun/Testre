#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The way to where the leader stands (``guarded_glide.py``; spec C, C5-02), on the shipped planner, the V1's own arm model and
the camera tower's guard. The node file cannot be imported without rclpy, so its planning method is taken out of the source."""

from __future__ import annotations

import ast
import random
import types

import numpy as np
import pytest

import test_manual_relock_home_glide as H
import test_tower_guard as T
from physical_ai_server import guarded_glide, robot_profiles
from physical_ai_server.workflow import arm_geometry, home_planner
from physical_ai_server.workflow.handlers import motion

V1 = robot_profiles.ROBOT_PROFILES['v1_studio']
N = V1.num_arm_joints
HOME = [*V1.home_joints_rad, 0.9]
fake_chunked_publish = H.fake_chunked_publish


class Node(guarded_glide.GuardedGlideMixin):
    _plan_manual_home_legs = H._load(['_plan_manual_home_legs'], H._G)['_plan_manual_home_legs']

    def __init__(self, guard=None, calibration=None) -> None:
        self._arm_profile, self._ik = V1, V1.build_ik()
        self._fixture_guard = lambda: guard
        self._load_workflow_calibration = lambda: dict(calibration or {})
        self.log = H._Logger()

    def _build_ik_solver(self):
        return self._ik

    def _profile_n(self) -> int:
        return N

    def get_logger(self):
        return self.log


def near(pose, by, seed=3):
    """A pose of the arm within ``by`` of ``pose`` and inside the joints' limits."""
    rng, limits = random.Random(seed), [*V1.build_ik().joint_limits, (0.0, 1.57)]
    return [min(max(q + rng.uniform(-by, by), lo + 1e-3), hi - 1e-3) for q, (lo, hi) in zip(pose, limits)]


def test_the_way_ends_exactly_where_it_was_asked_to_with_the_claw():
    node, target = Node(), near(HOME, 0.4)
    target[N] = 0.2
    points = node.plan_guarded_glide(HOME, target)
    assert points[-1][1] == pytest.approx(target, abs=1e-9), 'all six joints, the claw included'
    assert np.all(np.diff([0.0, *(at for at, _ in points)]) > 0)


def test_no_joint_is_ever_quicker_than_the_way_home_by_hand():
    node, start = Node(), HOME
    for seed in range(20):
        target = near(HOME, 1.2, seed)
        try:
            points = node.plan_guarded_glide(start, target)
        except home_planner.FloorRefusal:
            continue
        moments, poses = np.array([0.0, *(at for at, _ in points)]), np.array([start, *(q for _, q in points)])
        speed = np.abs(np.diff(poses, axis=0) / np.diff(moments)[:, None]).max()
        assert speed <= guarded_glide.PEAK_RAD_S * 1.001, (seed, speed)
        assert moments[-1] >= guarded_glide.MIN_DURATION_S - 1e-6


def test_it_is_the_manual_home_glide_with_another_end(fake_chunked_publish):
    """One ladder and one speed: what the node sends for „Grundstellung“ is what this plans for the same end."""
    node = Node()
    for seed in range(8):
        start = near(HOME, 1.0, seed)
        end = [*HOME[:N], start[N]]              # the way home carries the claw
        try:
            legs = node._plan_manual_home_legs(start)
        except motion.WorkflowError:
            continue
        by_hand, glide = H._glide_node(legs, n=N, profile_id='v1_studio')
        glide(by_hand, start, 7, H._JogResp())
        sent = fake_chunked_publish['points']
        planned = node.plan_guarded_glide(start, end)
        assert [at for at, _ in planned] == pytest.approx([at for _, at in sent])
        assert np.allclose([q for _, q in planned], [q for q, _ in sent])


def test_it_goes_as_slowly_as_the_page_promises():
    assert guarded_glide.PEAK_RAD_S == 1.0
    assert guarded_glide.MIN_DURATION_S == 3.0


@pytest.mark.parametrize('name, here', [('_MANUAL_HOME_PEAK_RAD_S', guarded_glide.PEAK_RAD_S),
                                        ('_MANUAL_HOME_MIN_DURATION_S', guarded_glide.MIN_DURATION_S)])
def test_the_speed_is_the_home_glides(name, here):
    assert H._CONSTS[name] == here


def test_a_leader_held_into_the_table_is_refused_by_the_floor():
    node = Node()
    geometry = arm_geometry.resolve_geometry(node._ik)
    below = next(q for q in (near(HOME, 2.5, seed) for seed in range(4000))
                 if (depth := geometry.floor_clearance(q[:N], lambda x, y: 0.0)) is not None and depth < -0.08)
    with pytest.raises(home_planner.FloorRefusal):
        node.plan_guarded_glide(HOME, below)


def test_no_planned_way_goes_through_the_table():
    node = Node()
    geometry, planned = arm_geometry.resolve_geometry(node._ik), 0
    for seed in range(25):
        try:
            points = node.plan_guarded_glide(HOME, near(HOME, 1.6, seed))
        except motion.WorkflowError:
            continue
        planned += 1
        for _, q in points:
            assert geometry.floor_clearance(q[:N], lambda x, y: 0.0) >= -home_planner.FLOOR_TOL_M - 1e-6, seed
    assert planned >= 8


class Tower:
    """A guard that refuses whatever ends with joint 1 beyond an angle, as the real one does behind the arm."""

    def __init__(self) -> None:
        self.asked = []

    def judge_leg(self, a, b, claw_a, claw_b):
        self.asked.append((claw_a, claw_b))
        refused = max(abs(a[0]), abs(b[0])) > 1.0
        return types.SimpleNamespace(refused=refused, reason='too_close' if refused else None, sentence_de='…')

    def judge_pose(self, q, gripper):
        return self.judge_leg(q, q, gripper, gripper)


def test_the_tower_is_asked_with_the_claw_and_its_no_ends_it():
    guard = Tower()
    node, target = Node(guard), list(HOME)
    target[N] = 0.1
    node.plan_guarded_glide(HOME, target)
    assert min(b for _, b in guard.asked) == pytest.approx(0.1), 'the claw swings on the way, and the guard knows it'
    target[0] = 1.3
    with pytest.raises(home_planner.TowerRefusal) as refused:
        node.plan_guarded_glide(HOME, target)
    assert refused.value.reason == 'too_close'


def test_the_real_tower_s_guard_judges_the_way():
    """The product's own guard: a leader near the Grundstellung is reached, one held into the tower is not."""
    ik = T._arm_ik('v1')
    node = Node(T._guard_on('v1', ik))
    node._ik = ik
    assert node.plan_guarded_glide(HOME, near(HOME, 0.15))
    refusals = []
    for seed in range(400):
        try:
            node.plan_guarded_glide(HOME, near(HOME, 2.0, seed))
        except home_planner.TowerRefusal as refused:
            refusals.append(refused.reason)
        except motion.WorkflowError:
            pass
        if 'too_close' in refusals:
            break
    assert 'too_close' in refusals, refusals


def test_without_a_target_the_node_plans_the_way_home_as_before():
    node, start = Node(), near(HOME, 0.5)
    legs = node._plan_manual_home_legs(start)
    assert list(legs[-1][1]) == pytest.approx([*V1.home_joints_rad, start[N]])


def test_it_sends_nothing_and_offers_no_service():
    tree = ast.parse(open(guarded_glide.__file__, encoding='utf-8').read())
    called = {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
    assert not called & {'publish', 'create_service', 'create_publisher', 'chunked_publish', '_set_follower_torque'}
