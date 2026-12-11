#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Chunk joins: the commanded goal must not jump where one chunk hands over to the next.

``chunked_publish`` sends a move as <= 1 s chunks so ``should_stop`` is polled between them.
Every executor of the rail applies a new chunk's FIRST point the moment it receives it: today's
V1 driver (``feetech_arm_node.interpolate_trajectory``: "before the first point -> the first
point"), the OMX JointTrajectoryController (ros2_controllers 4.39.0 with
``interpolate_from_desired_state=false`` interpolates from the MEASURED state to a first point
that lies in the future) and the native arm link (a JUMP per message). A chunk whose first point
sits at t = 1/30 s therefore made the goal jump 33 ms of path at every join (data-pipeline review,
reviewer E, D2: 1.48 rad/s at the join on a path peaking at 0.90 rad/s on today's driver).

The fix: every chunk after the first starts with the previous chunk's last point at t = 0, so the
executor starts from where it was told to be. Chunk boundaries, pacing and stop polling are as
before; the head is the only addition.
"""

from __future__ import annotations

import ast
import textwrap
from pathlib import Path

import pytest

import physical_ai_server.workflow.trajectory_builder as tb
from physical_ai_server.workflow.trajectory_builder import build_segment, chunked_publish

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DRIVER_PY = (_REPO_ROOT / 'robotis_ai_setup' / 'docker' / 'open_manipulator'
              / 'feetech_arm_node.py')

# 2.5 s quintic, joint 1 moves 1.2 rad: reviewer E's probe move (two joins, one near the peak).
_START = [0.0, 0.64, 0.64, 0.0, 0.0, 0.9]
_END = [1.2, 0.64, 0.64, 0.0, 0.0, 0.9]


@pytest.fixture
def clock(monkeypatch):
    """``trajectory_builder``'s time as a virtual clock: ``_pace`` advances it, never waits."""
    state = {'t': 0.0}
    monkeypatch.setattr(tb.time, 'monotonic', lambda: state['t'])
    monkeypatch.setattr(tb.time, 'sleep', lambda s: state.__setitem__('t', state['t'] + s))
    return state


def _publish(points, clock=None):
    chunks, at = [], []

    def publisher(chunk):
        chunks.append(list(chunk))
        if clock is not None:
            at.append(clock['t'])

    ok = chunked_publish(publisher=publisher, points=points, should_stop=lambda: False)
    assert ok is True
    return chunks, at


def test_every_chunk_after_the_first_starts_at_the_last_commanded_point(clock):
    points = build_segment(_START, _END, 2.5)
    chunks, _ = _publish(points)
    assert len(chunks) == 3
    # The first chunk is the move's own start: unchanged, first point at one frame.
    assert chunks[0][0][1] == pytest.approx(1.0 / 30)
    for prev, cur in zip(chunks, chunks[1:]):
        head = cur[0]
        assert head[1] == 0.0
        assert list(head[0]) == list(prev[-1][0])
        assert cur[1][1] > 0.0


def test_the_head_is_the_only_addition(clock):
    """Strip the heads and add each chunk's start back: the input stream, point for point."""
    points = build_segment(_START, _END, 2.5)
    chunks, at = _publish(points, clock)
    rebuilt, start = [], 0.0
    for k, chunk in enumerate(chunks):
        body = chunk if k == 0 else chunk[1:]
        rebuilt.extend((q, start + t) for q, t in body)
        start += body[-1][1]
    assert len(rebuilt) == len(points)
    for (q, t), (q0, t0) in zip(rebuilt, points):
        assert q == q0
        assert t == pytest.approx(t0, abs=1e-12)
    # Thirty points of the move per chunk and the pacing by each chunk's span, as before.
    assert [len(c) for c in chunks] == [30, 31, 16]
    assert [b - a for a, b in zip(at, at[1:])] == pytest.approx([1.0, 1.0])


def test_the_head_carries_the_velocity_of_a_three_tuple_stream(clock):
    points = [([0.01 * i] * 6, (i + 1) / 30, [0.3] * 6) for i in range(40)]
    chunks, _ = _publish(points)
    assert len(chunks) == 2
    head = chunks[1][0]
    assert len(head) == 3
    assert head[1] == 0.0
    assert list(head[0]) == list(chunks[0][-1][0])
    assert list(head[2]) == list(chunks[0][-1][2])


def test_a_stop_between_chunks_still_publishes_nothing_more(clock):
    points = build_segment(_START, _END, 2.5)
    published = []
    state = {'stop': False}

    def publisher(chunk):
        published.append(list(chunk))
        state['stop'] = True

    ok = chunked_publish(publisher=publisher, points=points, should_stop=lambda: state['stop'])
    assert ok is False
    assert len(published) == 1


def _driver_interpolate():
    """``feetech_arm_node.interpolate_trajectory``, the driver's own function (ast-extracted:
    the module imports rclpy at its top)."""
    source = _DRIVER_PY.read_text(encoding='utf-8')
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef) and node.name == 'interpolate_trajectory':
            ns: dict = {}
            exec(compile(textwrap.dedent(ast.get_source_segment(source, node)),  # noqa: S102
                         str(_DRIVER_PY), 'exec'), ns)
            return ns['interpolate_trajectory']
    raise AssertionError('interpolate_trajectory not found in the driver')


@pytest.mark.parametrize('gap_s', [0.0, 0.010, 0.030])
def test_the_drivers_goal_never_outruns_the_path_at_a_join(clock, gap_s):
    """Today's V1 driver, fed the chunks ``chunked_publish`` emits and sampled at its 50 Hz write
    rate: chunk i is received when chunk i-1 has played out (its span) plus a delivery gap, the
    first 2 ms after the publish. The goal's speed between any two writes must stay within the
    path's own steepest segment; a goal that steps to a first point at 1/30 s outran it by 64 %."""
    interpolate = _driver_interpolate()
    points = build_segment(_START, _END, 2.5)
    path_peak = max(abs(b[0][0] - a[0][0]) / (b[1] - a[1])
                    for a, b in zip([(_START, 0.0)] + points, points))
    chunks, _ = _publish(points)
    receipts, r = [], 0.002
    for chunk in chunks:
        receipts.append(r)
        r += chunk[-1][1] + gap_s
    dt = 1.0 / 50
    goals, active, start, i, k = [], None, 0.0, 0, 0
    while k * dt < r + 0.5:
        t = k * dt
        while i < len(receipts) and receipts[i] <= t:
            active, start, i = [(q, tt) for q, tt in chunks[i]], receipts[i], i + 1
        goals.append(interpolate(active, t - start)[0] if active else _START[0])
        k += 1
    speeds = [abs(b - a) / dt for a, b in zip(goals, goals[1:])]
    assert max(speeds) <= path_peak * (1 + 1e-9)
    assert goals[-1] == pytest.approx(_END[0])
