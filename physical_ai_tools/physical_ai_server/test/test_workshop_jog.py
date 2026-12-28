"""Batch 2b — the /workshop/jog target computation (_compute_jog_target +
_jog_solve_floor). Extracted by ``ast`` and exec'd onto a stub self using the
REAL closed-form IKSolver, so the clamp/refuse logic is exercised end-to-end
without ROS. Verifies out-of-range is REFUSED (never silently clamped into a
wall), pitch/yaw is rejected in Cartesian mode, and the workspace floor holds.
"""

from __future__ import annotations

import ast
import math
import random
import textwrap
import types
from pathlib import Path

import pytest

from physical_ai_server import robot_profiles
from physical_ai_server.workflow.handlers.motion import CALIBRATION_FIRST_DE, WorkflowError
from physical_ai_server.workflow.ik_solver import IKSolver
from physical_ai_server.workflow.v1_ik import V1IKSolver

_SERVER_PY = (
    Path(__file__).resolve().parents[1]
    / 'physical_ai_server' / 'physical_ai_server.py'
)


def _load(names):
    source = _SERVER_PY.read_text(encoding='utf-8')
    tree = ast.parse(source)
    ns: dict = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in names:
            src = textwrap.dedent(ast.get_source_segment(source, node))
            exec(compile(src, str(_SERVER_PY), 'exec'), ns)  # noqa: S102
    return {n: ns[n] for n in names}


_fns = _load(['_compute_jog_target', '_jog_solve_floor'])


# HOME-ish live joint vector [j1..j5, grip]; NOT all-zero (a real pose).
_HOME = [0.0, -1.5, 1.5, 0.0, 0.0, 0.0]


class _Stub:
    def __init__(self, calib=None):
        self._calib = calib or {}
        self._jog_solve_floor = types.MethodType(_fns['_jog_solve_floor'], self)

    def _build_ik_solver(self):
        return IKSolver()

    def _load_workflow_calibration(self):
        return self._calib


def _req(mode='joint', index=0, delta=0.0, tx=0.0, ty=0.0, tz=0.0):
    return types.SimpleNamespace(
        mode=mode, index=index, delta=delta,
        target_x=tx, target_y=ty, target_z=tz,
    )


def _compute(stub, request, joints=None):
    return _fns['_compute_jog_target'](stub, request.mode, request, joints or _HOME)


# --- joint mode ------------------------------------------------------------

def test_joint_nudge_within_limits():
    q_end, world = _compute(_Stub(), _req('joint', index=1, delta=0.1))
    assert q_end[1] == pytest.approx(-1.4)
    assert q_end[5] == pytest.approx(0.0)   # gripper carried
    assert len(q_end) == 6 and len(world) == 3


def test_joint_over_limit_refused_not_clamped():
    # j2 (index 1) upper limit ≈ 1.658; -1.5 + 4.0 = 2.5 → REFUSE (don't clamp).
    with pytest.raises(WorkflowError) as e:
        _compute(_Stub(), _req('joint', index=1, delta=4.0))
    assert 'Gelenk 2' in str(e.value)


def test_joint_gripper_band():
    # gripper band is [GRIPPER_CLOSED_RAD, GRIPPER_OPEN_RAD] = [-0.5, 0.8].
    q_end, _w = _compute(_Stub(), _req('joint', index=5, delta=0.5))
    assert q_end[5] == pytest.approx(0.5)
    with pytest.raises(WorkflowError) as e:
        _compute(_Stub(), _req('joint', index=5, delta=1.0))   # 1.0 > 0.8
    assert 'Greifer' in str(e.value)


def test_joint_bad_index_refused():
    with pytest.raises(WorkflowError) as e:
        _compute(_Stub(), _req('joint', index=9, delta=0.1))
    assert 'Gelenk-Index' in str(e.value)


# --- one step back and one forth again, at a joint's end ---------------------

_TICK = 2 * math.pi / 4096
# The page's three steps (JogPanel.jsx STEP_PRESETS), and how far a joint may rest from its goal beside
# each of them, in ticks: the finest is 11.4 ticks long.
_STEPS = ((1, 3), (5, 10), (10, 10))


class _V1Stub(_Stub):
    _arm_profile = robot_profiles.resolve('v1_studio')

    def _build_ik_solver(self):
        return V1IKSolver()


def _ends():
    """Every end of every joint and of the claw, of both arms: (stub, live joints, index, the end, which way is out)."""
    params = []
    for name, make, live, claw in (
            ('omx', _Stub, _HOME, (-0.5, 0.8)), ('v1', _V1Stub, [0.0, 0.64, 0.64, 0.0, 0.0, 0.9], (0.0, 0.9))):
        limits = [*make()._build_ik_solver().joint_limits, claw]
        for index, ends in enumerate(limits):
            for end, out in zip(ends, (-1, 1)):
                params.append(pytest.param(make, live, index, end, out, id=f'{name}-{index}-{"open" if out > 0 else "shut"}'))
    return params


@pytest.mark.parametrize('degrees, rest', _STEPS)
@pytest.mark.parametrize('make, live, index, end, out', _ends())
def test_a_step_back_and_one_forth_again_is_never_refused_at_the_end(make, live, index, end, out, degrees, rest):
    """FAILS FIRST: after the way home the claw stands at its end, and „shut" and „open" again was refused half the time by a tick."""
    scatter, stub, joints = random.Random(index), make(), list(live)
    step = math.radians(degrees) * out

    def at_the_end():
        joints[index] = end - out * scatter.uniform(0, rest) * _TICK + scatter.uniform(-1, 1) * _TICK

    def goes(delta):
        """The servo stops up to ``rest`` ticks short of where it is sent, and a reading is a tick beside that."""
        goal = _compute(stub, _req('joint', index=index, delta=delta), joints)[0][index]
        assert (end - goal) * out >= 0 and (goal - joints[index]) * delta > 0
        joints[index] = (goal - math.copysign(scatter.uniform(0, rest), delta) * _TICK
                         + scatter.uniform(-1, 1) * _TICK)
    at_the_end()
    for _ in range(20):                      # as a student does it, one pair behind the other
        goes(-step)
        goes(step)
    for _ in range(20):
        at_the_end()
        with pytest.raises(WorkflowError) as refused:       # there is nothing further out
            _compute(stub, _req('joint', index=index, delta=step), joints)
        assert ('Greifer' if index == 5 else f'Gelenk {index + 1}') in str(refused.value)
        goes(-step)
        goes(step)


@pytest.mark.parametrize('degrees, rest', _STEPS)
def test_the_v1_s_roll_goes_back_and_forth_after_fahre_dorthin(degrees, rest):
    """„Fahre dorthin" turns joint 5 to a hair before its end; „Drehung" is its own mode with its own sentence."""
    stub, joints, step = _V1Stub(), [0.0, 1.27, 1.16, -1.45, -1.569, 0.9], math.radians(degrees)
    for short in range(rest + 1):
        joints[4] = -1.5708 + 0.0018 + step - short * _TICK
        q_end, _world = _compute(stub, _req('cartesian', index=3, delta=-step), joints)
        assert -1.5708 <= q_end[4] <= -1.5708 + step
    with pytest.raises(WorkflowError) as refused:
        _compute(stub, _req('cartesian', index=3, delta=-step), [0.0, 1.27, 1.16, -1.45, -1.569, 0.9])
    assert 'Drehung' in str(refused.value)


def test_a_step_well_past_the_end_is_refused_as_ever_and_none_is_longer_than_asked():
    for start, delta, fine in ((0.70, 0.0873, True), (0.75, 0.0873, False), (0.7990, 0.0175, False), (0.7850, 0.0175, True)):
        joints = [*_HOME[:5], start]
        if fine:
            assert start < _compute(_Stub(), _req('joint', index=5, delta=delta), joints)[0][5] <= min(0.8, start + delta)
        else:
            with pytest.raises(WorkflowError):
                _compute(_Stub(), _req('joint', index=5, delta=delta), joints)


@pytest.mark.parametrize('degrees', (5, 10))
@pytest.mark.parametrize('make, live, index, end, out', _ends())
def test_only_what_a_servo_may_rest_beside_its_goal_is_given_past_the_end(make, live, index, end, out, degrees):
    """Twelve ticks and no more: a step that ends farther past the end is refused, however long it is."""
    joints, step = list(live), math.radians(degrees) * out
    for ticks, goes in ((11.5, True), (12.5, False), (24, False)):
        joints[index] = end + out * ticks * _TICK - step
        if goes:
            assert _compute(make(), _req('joint', index=index, delta=step), joints)[0][index] == pytest.approx(end)
        else:
            with pytest.raises(WorkflowError):
                _compute(make(), _req('joint', index=index, delta=step), joints)


# --- a joint or the claw that a hand led past its end ------------------------

@pytest.mark.parametrize('degrees', (1, 5, 10))
@pytest.mark.parametrize('make, live, index, end, out', _ends())
def test_from_past_the_end_every_step_back_in_goes_and_none_farther_out(make, live, index, end, out, degrees):
    """FAILS FIRST: the V1's claw opens to 1.57 by hand and to 0.90 by its button; from 1.2 „shut" was refused with every step."""
    stub, joints, step = make(), list(live), math.radians(degrees) * out
    for past in (_TICK, 0.05, 0.3, 0.6):
        joints[index] = end + out * past
        with pytest.raises(WorkflowError) as refused:
            _compute(stub, _req('joint', index=index, delta=step), joints)
        assert ('Greifer' if index == 5 else f'Gelenk {index + 1}') in str(refused.value)
        while (joints[index] - end) * out > 0:                 # step by step, until it is back, and none longer than asked
            goal = _compute(stub, _req('joint', index=index, delta=-step), joints)[0][index]
            assert goal == pytest.approx(joints[index] - step)
            joints[index] = goal
    joints[index] = end + out * 0.05
    with pytest.raises(WorkflowError):                         # the other end is an end from here too
        _compute(stub, _req('joint', index=index, delta=-out * 7.0), joints)


@pytest.mark.parametrize('degrees', (1, 5, 10))
def test_drehung_goes_back_in_from_past_its_end_and_no_farther_out(degrees):
    step = math.radians(degrees)
    for out in (-1, 1):
        joints = [0.0, 1.27, 1.16, -1.45, out * (1.5708 + 0.2), 0.9]
        q_end, _world = _compute(_V1Stub(), _req('cartesian', index=3, delta=-out * step), joints)
        assert q_end[4] == pytest.approx(out * (1.5708 + 0.2 - step))
        with pytest.raises(WorkflowError) as refused:
            _compute(_V1Stub(), _req('cartesian', index=3, delta=out * step), joints)
        assert 'Drehung' in str(refused.value)


# --- a step on a held arm, which begins at what the arm was told -------------

@pytest.mark.parametrize('degrees', (1, 5, 10))
def test_what_the_claw_holds_is_let_go_at_the_first_step_and_never_by_the_other_button(degrees):
    """Its goal lies inside the cube: „open" from there would do nothing for up to 14 clicks, „close" from the cube would let it slip."""
    told, reading, step = [0.0, 0.64, 0.64, 0.0, 0.0, 0.0], [0.0, 0.65, 0.61, 0.0, 0.0, 0.25], math.radians(degrees)

    def goal(delta, joints=told, at=reading):
        return _fns['_compute_jog_target'](_V1Stub(), 'joint', _req('joint', index=5, delta=delta), joints, reading=at)[0]
    assert goal(step) == pytest.approx([*told[:5], 0.25 + step])
    with pytest.raises(WorkflowError):                         # it is told to be shut, and there is nothing beyond that
        goal(-step)
    half = [*told[:5], 0.2]
    assert goal(-step, half) == pytest.approx([*told[:5], 0.2 - step])
    beside = [*reading[:5], 0.2 + 11 * _TICK]
    assert goal(step, half, beside) == pytest.approx([*told[:5], 0.2 + step]), 'a servo rests beside its goal'


def test_a_step_of_one_joint_leaves_every_other_where_it_was_told_to_be():
    told, reading = [0.0, 0.64, 0.64, 0.0, 0.0, 0.9], [0.0, 0.652, 0.609, -0.006, 0.0, 0.9]
    for index in range(5):
        q_end, _world = _fns['_compute_jog_target'](_V1Stub(), 'joint', _req('joint', index=index, delta=0.1), told, reading=reading)
        assert q_end == pytest.approx([q + 0.1 * (at == index) for at, q in enumerate(told)])


# --- cartesian mode --------------------------------------------------------

def test_cartesian_roll_index_3():
    q_end, _w = _compute(_Stub(), _req('cartesian', index=3, delta=0.5))
    assert q_end[4] == pytest.approx(0.5)   # j5 (tool roll)


def test_cartesian_roll_over_limit_refused():
    # j5 limit ±π; 0.0 + 4.0 > π → refuse.
    with pytest.raises(WorkflowError) as e:
        _compute(_Stub(), _req('cartesian', index=3, delta=4.0))
    assert 'Drehung' in str(e.value)


def test_cartesian_pitch_yaw_rejected():
    with pytest.raises(WorkflowError) as e:
        _compute(_Stub(), _req('cartesian', index=4, delta=0.1))
    assert 'Neigung' in str(e.value)


def test_cartesian_xyz_reachable():
    # Home FK ≈ (0.161, -0.0016, 0.147); nudge x by -0.02 → reachable.
    q_end, world = _compute(_Stub(), _req('cartesian', index=0, delta=-0.02))
    assert len(q_end) == 6
    assert world[0] == pytest.approx(0.141, abs=3e-3)


def test_cartesian_xyz_unreachable_refused():
    with pytest.raises(WorkflowError) as e:
        _compute(_Stub(), _req('cartesian', index=0, delta=1.0))   # x → ~1.16 m
    assert 'Arbeitsbereich' in str(e.value)


def test_cartesian_below_floor_refused():
    # z_table = 0.10 → a downward z jog past it refuses "Tischebene".
    stub = _Stub(calib={'z_table': 0.10})
    with pytest.raises(WorkflowError) as e:
        _compute(stub, _req('cartesian', index=2, delta=-0.10))   # z 0.147 → 0.047
    assert 'Tischebene' in str(e.value)


# --- drive_to mode ---------------------------------------------------------

def test_drive_to_reachable():
    q_end, world = _compute(
        _Stub(calib={'z_table': 0.0}), _req('drive_to', tx=0.15, ty=0.0, tz=0.05))
    assert len(q_end) == 6
    assert world == pytest.approx((0.15, 0.0, 0.05), abs=3e-3)


def test_drive_to_unreachable_refused():
    with pytest.raises(WorkflowError) as e:
        _compute(
            _Stub(calib={'z_table': 0.0}), _req('drive_to', tx=0.5, ty=0.5, tz=0.5))
    assert 'Arbeitsbereich' in str(e.value)


def test_drive_to_refused_when_floor_unknown():
    # FIX 5: drive_to requires a measured table floor; an uncalibrated scene
    # (no z_table / table_plane) refuses so the tool can't be driven into the
    # table.
    with pytest.raises(WorkflowError) as e:
        _compute(_Stub(), _req('drive_to', tx=0.15, ty=0.0, tz=0.05))
    assert str(e.value) == CALIBRATION_FIRST_DE


def test_unknown_mode_refused():
    with pytest.raises(WorkflowError) as e:
        _compute(_Stub(), _req('spin'))
    assert 'Handbetrieb-Modus' in str(e.value)


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-q']))
