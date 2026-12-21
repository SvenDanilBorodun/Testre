#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The server's camera decodes never follow an EXIF orientation tag (2.41.14, WP-1 of the window research).

The rule is the cloud decode's (``inference/chunk_engine.decode_jpeg_rgb``) and the recorder's (cv_bridge's
``IMREAD_UNCHANGED``): a tag in a camera's JPEG never turns or mirrors the picture. Roboter Studio's tower picture
(``workflow/studio_camera.py::_decode_jpeg``: the camera's OWN 1920x1080 JPEG, passed through unchanged by both
capture owners, so a tag would reach it) and the workflow runtime's other camera frames
(``communication/communicator.py``'s ``get_latest_bgr_frame``) decode with ``IMREAD_IGNORE_ORIENTATION``. Without it
Orientation 3 turned the tower picture by 180 deg and 5-8 transposed it to 1080x1920 (the calibration and the
perception would then see a turned table).

``communicator.py`` imports ROS at module level, so its method is extracted by ``ast`` and run on a stub, the way
test_studio_camera.py runs the node's half.
"""

from __future__ import annotations

import ast
import struct
import textwrap
import types
from pathlib import Path

import cv2
import numpy as np

from physical_ai_server.workflow import studio_camera as SC

_PS = Path(__file__).resolve().parents[1]
_COMMUNICATOR = _PS / 'physical_ai_server' / 'communication' / 'communicator.py'


def with_exif_orientation(jpeg, orientation):
    """``jpeg`` with an APP1 Exif segment right after SOI whose IFD0 holds Orientation (0x0112, SHORT)."""
    tiff = (b'II*\x00' + struct.pack('<I', 8) + struct.pack('<H', 1)
            + struct.pack('<HHIHH', 0x0112, 3, 1, orientation, 0) + struct.pack('<I', 0))
    body = b'Exif\x00\x00' + tiff
    return jpeg[:2] + b'\xff\xe1' + struct.pack('>H', len(body) + 2) + body + jpeg[2:]


def _frame_1080p():
    """A 1920x1080 picture whose every turn and mirror differs from it: a gradient and an off-centre block."""
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[:, :, 1] = np.linspace(0, 255, 1920, dtype=np.uint8)[None, :]
    frame[:, :, 2] = np.linspace(0, 255, 1080, dtype=np.uint8)[:, None]
    frame[100:300, 400:700] = (255, 255, 255)
    return frame


JPEG = cv2.imencode('.jpg', _frame_1080p(), [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()
PLAIN = cv2.imdecode(np.frombuffer(JPEG, np.uint8), cv2.IMREAD_COLOR)


def test_a_plain_decode_follows_the_tag_on_this_build():
    """The precondition that keeps the tests below from passing vacuously."""
    turned = cv2.imdecode(np.frombuffer(with_exif_orientation(JPEG, 3), np.uint8), cv2.IMREAD_COLOR)
    np.testing.assert_array_equal(turned, PLAIN[::-1, ::-1])
    moved = cv2.imdecode(np.frombuffer(with_exif_orientation(JPEG, 6), np.uint8), cv2.IMREAD_COLOR)
    assert moved.shape == (1920, 1080, 3)


def test_the_studio_decode_gives_the_unturned_picture_for_every_orientation():
    for orientation in range(1, 9):
        np.testing.assert_array_equal(SC._decode_jpeg(with_exif_orientation(JPEG, orientation)), PLAIN,
                                      err_msg=f'orientation {orientation}')


def _get_latest_bgr_frame():
    """``Communicator.get_latest_bgr_frame`` compiled from its source (the class imports ROS)."""
    tree = ast.parse(_COMMUNICATOR.read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == 'get_latest_bgr_frame':
            source = textwrap.dedent(ast.get_source_segment(_COMMUNICATOR.read_text(encoding='utf-8'), node))
            scope = {}
            exec(compile(source, str(_COMMUNICATOR), 'exec'), scope)  # noqa: S102
            return scope['get_latest_bgr_frame']
    raise AssertionError('get_latest_bgr_frame is gone from communicator.py')


def test_the_workflow_frames_decode_gives_the_unturned_picture_for_every_orientation():
    method = _get_latest_bgr_frame()
    warnings = []
    logger = types.SimpleNamespace(warning=warnings.append)
    for orientation in range(1, 9):
        stub = types.SimpleNamespace(
            camera_topic_msgs={'scene': types.SimpleNamespace(data=with_exif_orientation(JPEG, orientation))},
            node=types.SimpleNamespace(get_logger=lambda: logger))
        np.testing.assert_array_equal(method(stub, 'scene'), PLAIN, err_msg=f'orientation {orientation}')
    assert warnings == []
