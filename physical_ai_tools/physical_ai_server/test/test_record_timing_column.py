# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The timing column of a V1 dataset (spec C, C5-01 acceptance 11, owner N5): what it holds, that it is what the frame was
decided by, and that no other robot's dataset gains anything. The DataManager's own functions, taken out of its file by ``ast``
(it imports LeRobot); what LeRobot writes and a training reads is ``native/tests/test_v1_dataset_fixture.py`` and the fence."""

from __future__ import annotations

import ast
from pathlib import Path
import textwrap
import types

import numpy as np
import pytest

from physical_ai_server.data_processing import frame_timing

_FILE = Path(frame_timing.__file__).with_name('data_manager.py')
_SRC = _FILE.read_text(encoding='utf-8')
CAMERAS = ['scene', 'gripper']
NAMES = ['slot_s', 'state_age_s', 'action_age_s', 'scene_image_age_s', 'scene_repeat', 'gripper_image_age_s', 'gripper_repeat']
DEFAULTS = {'timestamp': {'dtype': 'float32', 'shape': (1,), 'names': None}}


def recorder(cameras=None):
    """As much of a ``DataManager`` as makes frames. ``cameras`` None: a robot whose config names no column."""
    manager = types.SimpleNamespace(_task_info=types.SimpleNamespace(task_instruction=['Greife.']), _current_task=0)
    names = {'np': np, 'frame_timing': frame_timing, 'DEFAULT_FEATURES': DEFAULTS}
    for name in ('create_frame', 'time_next_frame', '_dataset_features'):
        fn = next(n for n in ast.walk(ast.parse(_SRC)) if isinstance(n, ast.FunctionDef) and n.name == name)
        exec(compile(textwrap.dedent(ast.get_source_segment(_SRC, fn)), str(_FILE), 'exec'), names)  # noqa: S102
        setattr(manager, name, types.MethodType(names[name], manager))
    if cameras is not None:
        manager._timing_cameras = cameras
    return manager


def pictures(cameras=CAMERAS):
    return {camera: np.zeros((480, 640, 3), dtype=np.uint8) for camera in cameras}


def decision(g=12.0, leader=True, repeat=False):
    return {'g': g, 'fol': (4, 0, g - 0.0085, 'state'), 'lea': (9, 0, g - 0.002, 'action') if leader else None,
            'cams': {'scene': {'item': (1, 0, g - 0.031, 'picture'), 'repeat': repeat},
                     'gripper': {'item': (1, 0, g - 0.012, 'picture'), 'repeat': False}}}


def test_seven_floats_with_their_names():
    column = recorder(CAMERAS)._dataset_features(pictures(), ['joint1'])[frame_timing.KEY]
    assert column == {'dtype': 'float32', 'names': NAMES, 'shape': (7,)}


def test_the_column_of_a_kit_without_a_wrist_camera():
    features = recorder(['scene'])._dataset_features(pictures(['scene']), ['joint1'])
    assert features[frame_timing.KEY]['names'] == NAMES[:5]


def test_a_frame_says_how_old_each_part_of_it_is():
    manager = recorder(CAMERAS)
    manager.time_next_frame(frame_timing.values(decision(repeat=True), 10.0, CAMERAS))
    timing = manager.create_frame(pictures(), [0.0], [0.0])[frame_timing.KEY]
    assert timing.dtype == np.float32 and timing.shape == (7,)
    assert dict(zip(NAMES, timing.tolist())) == pytest.approx({
        'slot_s': 2.0, 'state_age_s': 0.0085, 'action_age_s': 0.002, 'scene_image_age_s': 0.031, 'scene_repeat': 1.0,
        'gripper_image_age_s': 0.012, 'gripper_repeat': 0.0}, abs=1e-6)


def test_a_frame_nobody_dated_says_so_and_takes_no_other_frame_s_times():
    manager = recorder(CAMERAS)
    manager.time_next_frame(frame_timing.values(decision(), 10.0, CAMERAS))
    manager.create_frame(pictures(), [0.0], [0.0])
    assert manager.create_frame(pictures(), [0.0], [0.0])[frame_timing.KEY].tolist() == [-1.0] * 7
    manager.time_next_frame(frame_timing.values(decision(), 10.0, CAMERAS))
    manager.time_next_frame(None)                    # the tick: that frame was not taken
    assert manager.create_frame(pictures(), [0.0], [0.0])[frame_timing.KEY].tolist() == [-1.0] * 7


def test_the_age_of_an_action_is_the_likeliest_not_the_largest():
    """An answer that took 0.31 s: its middle lies 0.049 s before the frame, and the hand may have been there 0.204 s before."""
    row = types.SimpleNamespace(time_from_start=types.SimpleNamespace(sec=0, nanosec=155_000_000))
    slow = {**decision(), 'lea': (9, 0, 12.0 - 0.049, types.SimpleNamespace(points=[row]))}
    assert frame_timing.values(slow, 10.0, CAMERAS)[2] == pytest.approx(0.049)


def test_a_robot_without_a_leader_has_no_age_of_an_action():
    assert frame_timing.values(decision(leader=False), 10.0, CAMERAS)[2] == frame_timing.UNKNOWN


def test_unknown_is_minus_one():
    assert frame_timing.UNKNOWN == -1.0


def test_every_value_is_finite_and_no_age_is_mistaken_for_unknown():
    """NaN would go into the dataset's statistics and from there into every reader."""
    for row in (frame_timing.values(decision(), 10.0, CAMERAS), frame_timing.unknown(CAMERAS)):
        assert np.isfinite(np.array(row, dtype=np.float32)).all() and len(row) == len(NAMES)
    assert min(frame_timing.values(decision(), 10.0, CAMERAS)) >= 0.0 > frame_timing.UNKNOWN


def test_no_policy_is_given_the_column():
    """LeRobot (``dataset_to_policy_features``) and the cloud API take ``observation.*`` and ``action`` alone."""
    assert not frame_timing.KEY.startswith(('observation', 'action'))


def test_an_omx_dataset_gains_nothing():
    """Its features and its frames, key for key and in their order, as they were before there was a column."""
    manager = recorder()
    assert list(manager._dataset_features(pictures(['gripper', 'scene']), ['joint1'])) == [
        'timestamp', 'observation.images.gripper', 'observation.images.scene', 'observation.state', 'action']
    frame = manager.create_frame(pictures(['gripper', 'scene']), [0.5], [0.25])
    assert list(frame) == ['observation.images.gripper', 'observation.images.scene', 'observation.state', 'action']
