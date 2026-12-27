# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The lessons' made-up camera (``tools/kit_camera.py``; spec C, C4-12b): what is handed over quickly is what would have been made slowly, and it shows
the arm where it stands. And their arm link (``robot_stand.arm_link_at``), which is the product's but for one limit."""

from __future__ import annotations

import json
from pathlib import Path
import socket
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import kit_camera  # noqa: E402

pytestmark = pytest.mark.stack
POSE = (0.35, 1.02, 1.0, -1.27, 0.0)


def _grey(jpeg: bytes):
    import cv2
    import numpy as np

    return cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_GRAYSCALE)


@pytest.fixture(scope="module")
def scene():
    return kit_camera.Scene(kit_camera.the_kit())


@pytest.mark.parametrize("number", [1, 0b1010_1010_1010_1010_1010, 2 ** kit_camera.BITS - 1])
def test_a_picture_with_its_number_put_in_is_the_whole_picture_made_with_it(scene, number):
    import numpy as np

    image = np.random.default_rng(number).integers(60, 200, (1080, 1920)).astype(np.uint8)        # nothing in it is even
    ready = kit_camera.Finished(image)
    ready.numbered(number ^ 5)                                                                     # the one before leaves nothing
    whole = image.copy()
    for bit in range(kit_camera.BITS):
        x = kit_camera.CORNER_PX[0] + bit * kit_camera.SQUARE_PX
        whole[kit_camera.CORNER_PX[1]:kit_camera.CORNER_PX[1] + kit_camera.SQUARE_PX, x:x + kit_camera.SQUARE_PX] = 255 * (number >> bit & 1)
    assert ready.numbered(number) == b"".join(kit_camera._jpeg(whole)), "byte for byte"
    assert kit_camera.number_in(_grey(ready.numbered(number))) == number


def test_the_camera_shows_the_arm_where_it_stands_and_draws_it_once():
    """It moves: the table without the target. It stands: that place, from the second picture that sees it so. A servo that settles by less than a
    tenth of a pixel is drawn no more."""
    told, seen = {"joints": POSE, "target": False}, []
    truth = kit_camera.Truth(lambda number: told)
    try:
        eye = kit_camera.Eye(truth.port)
        picture = eye._scene.picture

        def watched(joints):
            given = picture(joints)
            seen.append(None if given is eye._scene.empty else round(eye._scene._place[0][0] - POSE[0], 4))
            return given
        eye._scene.picture = watched
        shot = [_grey(eye(1920, 1080))]
        told["target"] = True
        for step in (0.0, 0.0, 0.01, 0.02, 0.03, 0.03, 0.0301):
            told["joints"] = (POSE[0] + step, *POSE[1:])
            shot.append(_grey(eye(1920, 1080)))
    finally:
        truth.close()
    assert seen == [None, None, 0.0, None, None, None, 0.03, 0.03]
    assert [kit_camera.number_in(each) for each in shot] == list(range(1, 9)), "each its own number, also those that are not drawn"
    assert truth.spent_s > 0


def test_one_who_asked_and_went_costs_the_others_nothing():
    """Windows tells a socket that what it sent last found nobody (10054): the camera of a process that ended would take it from all that come."""
    truth = kit_camera.Truth(lambda number: {"joints": [0] * 5, "target": False})
    try:
        for _ in range(20):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as gone:
                gone.sendto(b"0", ("127.0.0.1", truth.port))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as stays:
            stays.settimeout(5)
            stays.sendto(b"7", ("127.0.0.1", truth.port))
            assert json.loads(stays.recv(1000))["target"] is False
    finally:
        truth.close()


def test_the_lessons_arm_link_has_the_products_write_limit_on_windows_alone(monkeypatch):
    """Elsewhere pyserial's port calls a write that has arrived a failure when the process stood still behind it."""
    import robot_stand
    from edubotics_proc import spawn

    entry, looks = "arm_link.entry()", "print(sys.argv[1:], arm_link.__name__, __import__('edubotics_armlink.transport').transport.WRITE_TIMEOUT_S)"
    code = robot_stand.arm_link_at("a-port")
    assert code.endswith(entry)
    ran = subprocess.run(spawn.python_argv("-c", code.replace(entry, looks)), capture_output=True, text=True, timeout=60)
    limit = 0.5 if sys.platform == "win32" else None
    assert ran.stdout.split("] ") == ["['--follower', 'a-port', '--leader', 'none'", f"edubotics_armlink.__main__ {limit}\n"], ran.stderr
    monkeypatch.setattr(sys, "platform", "win32")
    assert "WRITE_TIMEOUT_S" not in robot_stand.arm_link_at("a-port")
