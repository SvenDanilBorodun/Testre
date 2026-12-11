#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Inference drives the follower the way teleop drove it while the data was recorded (F9).

Teleop sends the follower the leader's pose with ``time_from_start = 0`` at 100 Hz. Inference sent
ONE point at 1.5 frame periods, which the OMX JointTrajectoryController (``interpolate_from_desired_state``
false) ramped from the MEASURED pose and the next message cut off: a lagged, damped copy of the plan
(data-pipeline review, reviewer D, MAJOR-1). ``DataConverter.tensor_array2joint_msgs`` now builds the
action at time 0 and, when the caller has it, the plan's next row one frame period later; the
controller interpolates between them at its own 100 Hz. ``EDUBOTICS_INFERENCE_NEXT_ROW=0`` is the
one-variable rollback to the message before.

``data_converter.py`` imports cv_bridge, torch and the ROS messages at its top, so its class is
executed from the AST with stand-ins for the messages, the way native/tests/tools/make_rail_fixture.py
loads it.
"""

from __future__ import annotations

import ast
import os
import textwrap
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pytest
import yaml

from physical_ai_server import robot_profiles as rp

_PKG = Path(__file__).resolve().parents[1] / 'physical_ai_server'
_CONVERTER_PY = _PKG / 'data_processing' / 'data_converter.py'
_REPO = Path(__file__).resolve().parents[3]
_DRIVER_PY = _REPO / 'robotis_ai_setup' / 'docker' / 'open_manipulator' / 'feetech_arm_node.py'
_COMPOSES = ('robotis_ai_setup/docker/docker-compose.yml',
             'robotis_ai_setup/docker/docker-compose.opi.yml',
             'robotis_ai_setup/pi_agent/docker/docker-compose.opi.yml')
_ENV = 'EDUBOTICS_INFERENCE_NEXT_ROW'


class Duration:
    def __init__(self, sec=0, nanosec=0):
        self.sec = sec
        self.nanosec = nanosec


class JointTrajectoryPoint:
    def __init__(self, positions=None, velocities=None, time_from_start=None):
        self.positions = list(positions or [])
        self.velocities = list(velocities or [])
        self.time_from_start = time_from_start if time_from_start is not None else Duration()


class JointTrajectory:
    def __init__(self, joint_names=None, points=None):
        self.joint_names = list(joint_names or [])
        self.points = list(points or [])


class Twist:
    pass


def _converter_class():
    """``DataConverter`` and the module's own top-level definitions, its imports answered by
    the stand-ins above."""
    source = _CONVERTER_PY.read_text(encoding='utf-8')
    ns: dict = {'JointTrajectory': JointTrajectory, 'JointTrajectoryPoint': JointTrajectoryPoint,
                'Duration': Duration, 'Twist': Twist, 'CvBridge': lambda: None, 'os': os,
                'Any': Any, 'Dict': Dict, 'List': List}
    for node in ast.parse(source).body:
        if isinstance(node, (ast.Assign, ast.FunctionDef, ast.ClassDef)):
            exec(compile(textwrap.dedent(ast.get_source_segment(source, node)),  # noqa: S102
                         str(_CONVERTER_PY), 'exec'), ns)
    return ns['DataConverter']


def _message(joint_names, action, next_action=None, fps=30):
    converter = _converter_class()()
    converter.set_action_duration_from_fps(fps)
    kwargs = {} if next_action is None else {'next_action': np.asarray(next_action, np.float32)}
    msgs = converter.tensor_array2joint_msgs(
        np.asarray(action, np.float32), {'leader': JointTrajectory},
        {'joint_order.leader': list(joint_names)}, **kwargs)
    assert set(msgs) == {'leader'}
    return msgs['leader']


def _times(msg):
    return [(p.time_from_start.sec, p.time_from_start.nanosec) for p in msg.points]


ROW = [0.10, -0.20, 0.30, -0.40, 0.50, 0.60]
NEXT = [0.11, -0.19, 0.32, -0.41, 0.49, 0.58]
ARMS = ('omx_full', 'omx_follower', 'v1_studio')


@pytest.fixture(autouse=True)
def _no_rollback(monkeypatch):
    monkeypatch.delenv(_ENV, raising=False)


@pytest.mark.parametrize('profile', ARMS)
@pytest.mark.parametrize('fps, period_ns', [(30, 33_333_333), (15, 66_666_666), (25, 40_000_000)])
def test_an_action_and_the_next_row_are_two_points_one_frame_apart(profile, fps, period_ns):
    names = rp.resolve(profile).joint_names
    msg = _message(names, ROW, NEXT, fps=fps)
    assert msg.joint_names == list(names)
    assert _times(msg) == [(0, 0), (0, period_ns)]
    assert msg.points[0].positions == np.asarray(ROW, np.float32).astype(float).tolist()
    assert msg.points[1].positions == np.asarray(NEXT, np.float32).astype(float).tolist()
    assert all(p.velocities == [] for p in msg.points)              # positions only


@pytest.mark.parametrize('profile', ARMS)
def test_without_a_next_row_the_action_is_one_point_at_time_zero(profile):
    msg = _message(rp.resolve(profile).joint_names, ROW)
    assert _times(msg) == [(0, 0)]
    assert msg.points[0].positions == np.asarray(ROW, np.float32).astype(float).tolist()


@pytest.mark.parametrize('value', ['0', ' 0 ', '"0"', "'0'"])
def test_the_rollback_sends_the_message_from_before(monkeypatch, value):
    monkeypatch.setenv(_ENV, value)
    for fps, ns in ((30, 50_000_000), (15, 100_000_000)):
        msg = _message(rp.resolve('omx_full').joint_names, ROW, NEXT, fps=fps)
        assert _times(msg) == [(ns // 1_000_000_000, ns % 1_000_000_000)]
        assert msg.points[0].positions == np.asarray(ROW, np.float32).astype(float).tolist()


@pytest.mark.parametrize('value', ['1', '', ' ', 'ja', '00'])
def test_anything_but_zero_keeps_the_next_row(monkeypatch, value):
    monkeypatch.setenv(_ENV, value)
    msg = _message(rp.resolve('omx_full').joint_names, ROW, NEXT)
    assert _times(msg) == [(0, 0), (0, 33_333_333)]


def test_the_v1_driver_follows_the_two_points():
    """Today's V1 driver, its own interpolate_trajectory: the row at once, the next row one frame
    later, a straight line between them, and the next row held after."""
    source = _DRIVER_PY.read_text(encoding='utf-8')
    fn = next(n for n in ast.parse(source).body
              if isinstance(n, ast.FunctionDef) and n.name == 'interpolate_trajectory')
    ns: dict = {}
    exec(compile(textwrap.dedent(ast.get_source_segment(source, fn)),  # noqa: S102
                 str(_DRIVER_PY), 'exec'), ns)
    msg = _message(rp.resolve('v1_studio').joint_names, ROW, NEXT)
    installed = [(p.positions, p.time_from_start.sec + p.time_from_start.nanosec * 1e-9)
                 for p in msg.points]
    interpolate = ns['interpolate_trajectory']
    row, nxt = (np.asarray(v, np.float32).astype(float) for v in (ROW, NEXT))
    assert interpolate(installed, 0.0) == pytest.approx(row.tolist(), abs=1e-12)
    assert interpolate(installed, 1 / 60) == pytest.approx(((row + nxt) / 2).tolist(), abs=1e-6)
    assert interpolate(installed, 1 / 30) == pytest.approx(nxt.tolist(), abs=1e-6)
    assert interpolate(installed, 0.2) == pytest.approx(nxt.tolist(), abs=1e-12)


@pytest.mark.parametrize('rel', _COMPOSES)
def test_the_rollback_key_is_forwarded_to_physical_ai_server(rel):
    services = yaml.safe_load((_REPO / rel).read_text(encoding='utf-8'))['services']
    for name, service in services.items():
        keys = [str(e).split('=', 1)[0] for e in (service.get('environment') or [])]
        if name == 'physical_ai_server':
            assert f'{_ENV}=${{{_ENV}:-1}}' in service['environment']
        else:
            assert _ENV not in keys, name
