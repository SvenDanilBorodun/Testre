# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""„… zeigt seit über 5 s dasselbe Bild“ is said of a picture that is the same, and of no other.

The recorder compared four strips of 85 pixels at the left edge of the picture. A camera with a window there, white in every
picture, was told to be hanging every five seconds of a lesson, although it sent thirty different ones a second."""
import ast
from pathlib import Path
import types

import numpy as np
import pytest

from physical_ai_server.data_processing import camera_pictures

cv2 = pytest.importorskip('cv2')

PACKAGE = Path(__file__).resolve().parents[1] / 'physical_ai_server'
FPS = 5


@pytest.fixture
def recorder():
    """The recorder's own lines, whose file needs ROS; ``recorder.now``: its clock."""
    recorder = types.SimpleNamespace(now=100.0, _stale_halt_threshold_s=5.0)
    names = {'time': types.SimpleNamespace(monotonic=lambda: recorder.now)}
    tree = ast.parse((PACKAGE / 'data_processing' / 'data_manager.py').read_text(encoding='utf-8'))
    found = [node for node in ast.walk(tree) if getattr(node, 'name', '') == '_check_stale_cameras']
    exec(compile(ast.Module(found, []), 'data_manager.py', 'exec'), names)  # noqa: S102
    recorder._camera_pictures = camera_pictures.CameraPictures()
    recorder.frozen = lambda **cameras: names['_check_stale_cameras'](
        recorder, {name: types.SimpleNamespace(data=jpeg) for name, jpeg in cameras.items()})
    return recorder


@pytest.fixture
def shows(recorder):
    """``shows(pictures)``: whom the recorder calls frozen at each of them, ``FPS`` a second."""
    def run(pictures):
        said = []
        for picture in pictures:
            said.append(recorder.frozen(gripper=picture))
            recorder.now += 1 / FPS
        return said
    return run


def desk(edge, at=None) -> bytes:
    """The camera's JPEG of a still scene, ``edge`` (white, black) at its left; ``at``: something small lies there on the right."""
    picture = np.full((480, 640, 3), 120, np.uint8)
    picture[:, :160] = edge
    if at is not None:
        picture[200:208, 400 + 8 * at:408 + 8 * at] = 180
    return cv2.imencode('.jpg', picture, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


@pytest.mark.parametrize('edge', [255, 0])
def test_a_camera_with_a_still_edge_does_not_hang(shows, edge):
    assert set(shows(desk(edge, n % 20) for n in range(10 * FPS))) == {None}


def test_a_camera_that_hangs_is_named_after_five_seconds(shows):
    said = shows([desk(255, 3)] * 8 * FPS)
    assert said[:5 * FPS] == [None] * 5 * FPS and set(said[5 * FPS + 2:]) == {'gripper'}


def test_a_picture_that_comes_again_now_and_then_is_no_hanging_camera(shows):
    assert set(shows([*[desk(120)] * 4 * FPS, desk(120, 1)] * 5)) == {None}


def test_a_camera_that_freezes_behind_a_frozen_one_is_known_since_then(recorder):
    """The claw's camera freezes in second 6, when the scene's has long been frozen, and is named as soon as that one goes on."""
    said = []
    for n in range(14 * FPS):
        said.append(recorder.frozen(scene=desk(0) if n < 12 * FPS else desk(0, n % 20), gripper=desk(0, n % 20 if n < 6 * FPS else 3)))
        recorder.now += 1 / FPS
    assert set(said[6 * FPS:12 * FPS]) == {'scene'} and said[12 * FPS:] == ['gripper'] * 2 * FPS


def test_there_is_one_comparison_for_the_recording_and_the_cloud_inference():
    node = (PACKAGE / 'physical_ai_server.py').read_text(encoding='utf-8')
    assert 'self.camera_pictures = camera_pictures.CameraPictures()' in node and 'run.camera_pictures.same_for_s(name, data, now) > thr' in node
