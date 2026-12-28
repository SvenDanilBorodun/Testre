"""Phase-2 "Position merken" — the /workshop/capture_pose service callback.

Captures the follower arm's CURRENT base-frame gripper position (forward
kinematics) and persists it as a named destination — the hand-guide
counterpart to ``mark_destination_callback``'s pixel-click pinning.

``physical_ai_server.py`` imports rclpy/ROS and cannot be imported in CI, so
we extract the REAL ``capture_pose_callback`` source (by name, via ``ast``) and
exec just that function onto a stub ``self`` — the same deps-free pattern as
``test_retorque_keeps_mutex.py``. The WorkflowManager used for the
persistence assertion is the REAL class (constructed via ``__new__`` so no ROS
deps are touched), so ``set_destination`` / ``get_destinations`` are the shipped
methods, not a re-implementation.
"""

from __future__ import annotations

import ast
import math
import textwrap
import types
from pathlib import Path

import pytest

from physical_ai_server.workflow import trajectory_builder
from physical_ai_server.workflow.v1_ik import V1IKSolver
from physical_ai_server.workflow.workflow_manager import WorkflowManager

_SERVER_PY = (
    Path(__file__).resolve().parents[1]
    / 'physical_ai_server' / 'physical_ai_server.py'
)


def _load_method(name: str):
    """Return the named method of PhysicalAIServer as a standalone function,
    extracted verbatim from the source file (no module import)."""
    source = _SERVER_PY.read_text(encoding='utf-8')
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            src = textwrap.dedent(ast.get_source_segment(source, node))
            # FIX 3 — the callback references math.isfinite; inject the module.
            ns: dict = {'math': math}
            exec(compile(src, str(_SERVER_PY), 'exec'), ns)  # noqa: S102
            return ns[name]
    raise AssertionError(f'method {name} not found in {_SERVER_PY}')


_capture_pose = _load_method('capture_pose_callback')


class _Logger:
    def error(self, *a, **k):
        pass

    def warning(self, *a, **k):
        pass

    def info(self, *a, **k):
        pass


class _Response:
    """Mirror of the WorkshopCapturePose response — every field the callback
    is required to populate on every return path."""

    def __init__(self):
        self.success = None
        self.world_x = None
        self.world_y = None
        self.world_z = None
        self.message = None
        # S3 (WP11a) — the additive arrays default to empty, exactly like a
        # generated ROS response; the callback assigns them on success only.
        self.joint_positions = []
        self.joint_names = []


class _OldInterfaceResponse:
    """A response generated from the PRE-S3 .srv: rosidl messages use
    ``__slots__``, so assigning ``joint_positions`` raises AttributeError."""

    __slots__ = ('success', 'world_x', 'world_y', 'world_z', 'message')

    def __init__(self):
        self.success = None
        self.world_x = None
        self.world_y = None
        self.world_z = None
        self.message = None


_OMX_JOINT_NAMES = ('joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'gripper_joint_1')


class _JointComm:
    """Communicator stub exposing the two attributes the S3 block reads."""

    def __init__(self, joints, names=_OMX_JOINT_NAMES):
        self._joints = joints
        self.FOLLOWER_JOINT_ORDER = names

    def get_latest_follower_joints(self):
        return self._joints


class _Request:
    def __init__(self, name):
        self.name = name


def _real_wfm():
    """A real WorkflowManager with just the destination store wired up — no
    ROS publisher / IK / perception needed for set_destination/get_destinations."""
    wfm = WorkflowManager.__new__(WorkflowManager)
    wfm._persisted_destinations = {}
    return wfm


class _StubNode:
    """Minimal `self` for the extracted callback."""

    def __init__(self, *, gate=(True, ''), communicator=object(), xyz=(0.0, 0.0, 0.0),
                 wfm=None, stale=False):
        import threading
        self._gate = gate
        self.communicator = communicator
        self._xyz = xyz
        self._wfm = wfm if wfm is not None else _real_wfm()
        self._mode_lock = threading.Lock()  # F1 arbiter (held only around the gate)
        self._stale = stale                 # FIX 3 stale-readback flag
        self.gate_modes = []  # records every requested_mode the callback passed

    def _assert_no_other_active(self, requested_mode):
        self.gate_modes.append(requested_mode)
        return self._gate

    def _follower_joints_stale(self):
        return self._stale

    def _get_current_gripper_xyz(self):
        return self._xyz

    def _pose_to_save(self, reading):
        return reading

    def _get_or_create_workflow_manager(self):
        return self._wfm

    def get_logger(self):
        return _Logger()


def _assert_zeros(resp):
    assert resp.world_x == 0.0
    assert resp.world_y == 0.0
    assert resp.world_z == 0.0


# ---------------------------------------------------------------------------
# Gate: refuse while another mode owns the arm.
# ---------------------------------------------------------------------------

def test_busy_refuses_with_german_message():
    node = _StubNode(gate=(False, 'Aufnahme läuft gerade — bitte zuerst stoppen.'))
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    assert resp.success is False
    assert resp.message == 'Aufnahme läuft gerade — bitte zuerst stoppen.'
    _assert_zeros(resp)
    # The gate is consulted with the 'capture' mode (D8): it relaxes against
    # exactly what 'manual' did (on_manual) plus on_leader_teach — a capture
    # coexists with a leader-arm take — and refuses on every other owner.
    assert node.gate_modes == ['capture']


# ---------------------------------------------------------------------------
# Name validation (reuses _DESTINATION_NAME_RE).
# ---------------------------------------------------------------------------

def test_empty_name_rejected():
    node = _StubNode()
    resp = _capture_pose(node, _Request(''), _Response())
    assert resp.success is False
    assert 'ältig' in resp.message or 'Ungültig' in resp.message
    _assert_zeros(resp)


def test_whitespace_only_name_rejected():
    node = _StubNode()
    resp = _capture_pose(node, _Request('   '), _Response())
    assert resp.success is False
    _assert_zeros(resp)


def test_invalid_char_name_rejected():
    # '*' is outside the canonical destination alphabet. The message is the
    # SHARED sentence (handlers/destinations.destination_name_error_de), not the
    # bare „Ungültiger Ziel-Name." this used to answer — one alphabet, one
    # wording, whichever way the name was typed (audit §7.5).
    node = _StubNode()
    resp = _capture_pose(node, _Request('Ablage*'), _Response())
    assert resp.success is False
    assert resp.message == (
        'Ungültiger Ziel-Name: „Ablage*". Erlaubt sind Buchstaben (auch ä ö ü ß), '
        'Ziffern, Leerzeichen, Unterstrich und Bindestrich.'
    )
    _assert_zeros(resp)


def test_newline_injection_name_rejected():
    # A control-char / log-spoofing name must be refused before anything is stored.
    node = _StubNode()
    resp = _capture_pose(node, _Request('A\n[FEHLER] x'), _Response())
    assert resp.success is False
    _assert_zeros(resp)
    assert node._wfm.get_destinations() == {}


def test_umlaut_name_accepted():
    node = _StubNode(xyz=(0.1, 0.2, 0.3))
    resp = _capture_pose(node, _Request('Ablage über Tisch'), _Response())
    assert resp.success is True
    assert 'Ablage über Tisch' in node._wfm.get_destinations()


# ---------------------------------------------------------------------------
# FK-None handling: communicator missing vs. pose unknown — distinct messages.
# ---------------------------------------------------------------------------

def test_no_communicator_distinct_message():
    node = _StubNode(communicator=None)
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    assert resp.success is False
    # German degraded-boot hint (robot type is hardset in the .env now; the
    # only way here is a failed pipeline init), distinct from "position unknown".
    assert 'neu starten' in resp.message
    _assert_zeros(resp)
    assert node._wfm.get_destinations() == {}


def test_pose_unknown_message():
    node = _StubNode(communicator=object(), xyz=None)
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    assert resp.success is False
    assert 'unbekannt' in resp.message
    _assert_zeros(resp)
    assert node._wfm.get_destinations() == {}


# ---------------------------------------------------------------------------
# FIX 3 — stale follower readback + non-finite FK are refused, nothing stored.
# ---------------------------------------------------------------------------

def test_stale_follower_readback_refused():
    node = _StubNode(stale=True)
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    assert resp.success is False
    assert 'noch nicht bekannt' in resp.message
    _assert_zeros(resp)
    assert node._wfm.get_destinations() == {}


def test_nonfinite_fk_refused():
    node = _StubNode(xyz=(0.1, float('nan'), 0.3))
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    assert resp.success is False
    assert 'ungültig' in resp.message
    _assert_zeros(resp)
    assert node._wfm.get_destinations() == {}


def test_infinite_fk_refused():
    node = _StubNode(xyz=(0.1, 0.2, float('inf')))
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    assert resp.success is False
    assert 'ungültig' in resp.message
    _assert_zeros(resp)
    assert node._wfm.get_destinations() == {}


# ---------------------------------------------------------------------------
# Happy path: persisted + retrievable via the REAL set_destination/get_destinations,
# FK Z stored verbatim (NOT snapped to z_table).
# ---------------------------------------------------------------------------

def test_capture_persists_and_is_retrievable():
    node = _StubNode(xyz=(0.234, -0.012, 0.187))
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    assert resp.success is True
    assert resp.world_x == pytest.approx(0.234)
    assert resp.world_y == pytest.approx(-0.012)
    assert resp.world_z == pytest.approx(0.187)
    assert 'Ablage' in resp.message
    assert 'gespeichert' in resp.message
    # Retrievable through the WorkflowManager's own getter.
    stored = node._wfm.get_destinations()
    assert stored['Ablage'] == {
        'x': pytest.approx(0.234),
        'y': pytest.approx(-0.012),
        'z': pytest.approx(0.187),
        'label': 'Ablage',
        # NOT plane-tracked: this z is a MEASURED forward-kinematics reading at
        # that very point, so it survives every later touch-off verbatim. A
        # camera pin is the opposite case and re-asks the plane at run time.
        'plane_tracked': False,
    }


def test_fk_z_stored_verbatim_not_snapped():
    # A height well above any plausible z_table proves the callback never
    # snaps the FK Z to the measured grasp height (product decision).
    node = _StubNode(xyz=(0.05, 0.05, 0.42))
    resp = _capture_pose(node, _Request('Hoch'), _Response())
    assert resp.success is True
    assert resp.world_z == pytest.approx(0.42)
    assert node._wfm.get_destinations()['Hoch']['z'] == pytest.approx(0.42)


def test_persist_failure_fails_loud():
    class _BoomWfm:
        def set_destination(self, *a, **k):
            raise RuntimeError('disk full')

        def get_destinations(self):
            return {}

    node = _StubNode(xyz=(0.1, 0.2, 0.3), wfm=_BoomWfm())
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    # Persistence IS the operation here — a store failure must NOT report success.
    assert resp.success is False
    assert resp.message == 'Position konnte nicht gespeichert werden.'
    _assert_zeros(resp)


# ---------------------------------------------------------------------------
# Vormachen pin (WP7a): P during a take („Position merken" while `aufnahme`)
# must work — the capture takes no manual lock and ignores the recorder.
# ---------------------------------------------------------------------------

def test_capture_takes_no_manual_lock_and_ignores_record_state():
    source = _SERVER_PY.read_text(encoding='utf-8')
    tree = ast.parse(source)
    seg = next(
        ast.get_source_segment(source, n) for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == 'capture_pose_callback')
    assert '_manual_lock' not in seg
    assert '_manual_record_active' not in seg
    node = _StubNode(xyz=(0.2, 0.0, 0.1))
    node._manual_record_active = True
    resp = _capture_pose(node, _Request('Wegpunkt'), _Response())
    assert resp.success is True
    assert resp.world_x == pytest.approx(0.2)


# ---------------------------------------------------------------------------
# S3 (WP11a) — the captured joint vector rides back additively.
# ---------------------------------------------------------------------------

_JOINTS = [0.0, -0.9, 1.1, 0.3, 0.0, 0.8]


def test_capture_returns_joint_vector_in_follower_order():
    node = _StubNode(communicator=_JointComm(list(_JOINTS)), xyz=(0.2, 0.0, 0.1))
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    assert resp.success is True
    assert resp.joint_positions == _JOINTS
    assert all(isinstance(v, float) for v in resp.joint_positions)
    assert resp.joint_names == list(_OMX_JOINT_NAMES)
    # The FK xyz is unchanged by the additive block.
    assert resp.world_x == pytest.approx(0.2)
    assert resp.world_z == pytest.approx(0.1)


# A synthetic 6-DOF follower order (7 names): wider than every shipped
# profile's, so the fill is proven width-generic rather than OMX-shaped.
_SEVEN_JOINT_NAMES = ('joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'joint6', 'end_gear_joint')


def test_capture_fill_is_width_generic_for_a_seven_joint_order():
    joints = [0.0, 0.7, -2.4, 0.0, 0.7, 0.0, 1.75]
    node = _StubNode(communicator=_JointComm(list(joints), names=_SEVEN_JOINT_NAMES),
                     xyz=(0.15, 0.0, 0.05))
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    assert resp.success is True
    assert resp.joint_positions == joints
    assert resp.joint_names == list(_SEVEN_JOINT_NAMES)


def test_plain_communicator_leaves_arrays_empty_and_still_captures():
    node = _StubNode(communicator=object(), xyz=(0.1, 0.2, 0.3))
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    assert resp.success is True
    assert resp.joint_positions == []
    assert resp.joint_names == []
    assert 'Ablage' in node._wfm.get_destinations()


@pytest.mark.parametrize('joints', [
    _JOINTS[:5],                               # length mismatch vs 6 names
    [0.0, float('nan'), 1.1, 0.3, 0.0, 0.8],   # non-finite joint
    [0.0, -0.9, float('inf'), 0.3, 0.0, 0.8],
    None,                                      # no joint message yet
    [],
    ['a', 'b', 'c', 'd', 'e', 'f'],            # not numbers — swallowed
])
def test_unusable_joint_snapshot_leaves_arrays_empty(joints):
    node = _StubNode(communicator=_JointComm(joints), xyz=(0.1, 0.2, 0.3))
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    assert resp.success is True
    assert resp.joint_positions == []
    assert resp.joint_names == []


def test_getter_that_raises_never_fails_the_capture():
    class _BoomComm:
        FOLLOWER_JOINT_ORDER = _OMX_JOINT_NAMES

        def get_latest_follower_joints(self):
            raise RuntimeError('boom')

    node = _StubNode(communicator=_BoomComm(), xyz=(0.1, 0.2, 0.3))
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    assert resp.success is True
    assert resp.joint_positions == []
    assert resp.joint_names == []


@pytest.mark.parametrize('kwargs,name', [
    ({'gate': (False, 'Aufnahme läuft gerade — bitte zuerst stoppen.')}, 'Ablage'),
    ({}, 'Ablage*'),
    ({'stale': True}, 'Ablage'),
    ({'xyz': None}, 'Ablage'),
    ({'xyz': (0.1, float('nan'), 0.3)}, 'Ablage'),
])
def test_refusals_leave_arrays_empty_even_with_live_joints(kwargs, name):
    # A communicator that WOULD answer — so an empty array proves the refusal
    # path, not a missing joint source.
    node = _StubNode(communicator=_JointComm(list(_JOINTS)), **kwargs)
    resp = _capture_pose(node, _Request(name), _Response())
    assert resp.success is False
    assert resp.joint_positions == []
    assert resp.joint_names == []


def test_persist_failure_leaves_arrays_empty_even_with_live_joints():
    class _BoomWfm:
        def set_destination(self, *a, **k):
            raise RuntimeError('disk full')

    node = _StubNode(communicator=_JointComm(list(_JOINTS)), xyz=(0.1, 0.2, 0.3),
                     wfm=_BoomWfm())
    resp = _capture_pose(node, _Request('Ablage'), _Response())
    assert resp.success is False
    assert resp.joint_positions == []
    assert resp.joint_names == []


def test_old_interface_response_still_captures_with_fk_xyz():
    # A server package run against interfaces built from the pre-S3 .srv: the
    # additive assignments raise AttributeError, which must be swallowed.
    node = _StubNode(communicator=_JointComm(list(_JOINTS)), xyz=(0.234, -0.012, 0.187))
    resp = _capture_pose(node, _Request('Ablage'), _OldInterfaceResponse())
    assert resp.success is True
    assert resp.world_x == pytest.approx(0.234)
    assert resp.world_y == pytest.approx(-0.012)
    assert resp.world_z == pytest.approx(0.187)
    assert 'gespeichert' in resp.message
    assert not hasattr(resp, 'joint_positions')


# --- the place of an arm that is held ----------------------------------------

_HANGS = (0.0, 0.012, -0.031, -0.006, 0.0)               # a V1 at rest under its own weight, rad beside what it was told


class _HeldArm:
    def __init__(self):
        self._pose_to_save = types.MethodType(_load_method('_pose_to_save'), self)

    def _build_ik_solver(self):
        return V1IKSolver()

    def _profile_n(self):
        return 5

    def _trajectory_publisher(self, points):
        raise AssertionError('saving a place moves nothing')


@pytest.fixture
def held(monkeypatch):
    monkeypatch.setattr(trajectory_builder, '_takes_whole', {})
    trajectory_builder.takes_whole_movements(_HeldArm._trajectory_publisher, lambda: None, lambda reading: list(told))
    told = []

    def made(goal):
        told[:] = goal
        return _HeldArm()
    return made


def test_the_place_of_a_held_arm_is_where_it_was_told_to_be_and_the_claw_as_it_stands(held):
    told = [0.3, 0.9, 0.9, -0.2, 0.2, 0.0]
    reading = [q + off for q, off in zip(told, _HANGS)] + [0.25]
    assert held(told)._pose_to_save(reading) == [*told[:5], 0.25]


def test_a_place_that_lies_under_the_table_the_arm_rests_on_is_where_the_arm_stands(held):
    """A step by hand pressed the claw onto the table. Saved as told, a program would refuse the place: 10 mm is what it allows."""
    told, ik = [0.0, 1.35, 1.0, 0.0, 0.0, 0.5], V1IKSolver()
    low = ik.fk(told)[1][2]
    for up_mm, keeps in ((8, True), (12, False)):
        reading = list(told)
        while (ik.fk(reading)[1][2] - low) * 1000 < up_mm:
            reading[1] -= 0.0005
        assert held(told)._pose_to_save(reading) == (told if keeps else reading), up_mm


def test_without_a_rail_that_knows_the_goal_a_place_is_the_reading(monkeypatch):
    monkeypatch.setattr(trajectory_builder, '_takes_whole', {})
    reading = [0.3, 0.912, 0.869, -0.206, 0.2, 0.25]
    assert _HeldArm()._pose_to_save(reading) is reading


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-q']))
