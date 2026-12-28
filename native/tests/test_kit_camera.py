# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The lessons' made-up camera (``tools/kit_camera.py``; spec C, C4-12b): what is handed over quickly is what would have been made slowly, and it shows
the arm where it stands. Their arm link (``robot_stand.arm_link_at``), which is the product's but for one limit. And what a lesson is judged by."""

from __future__ import annotations

import json
from pathlib import Path
import socket
import subprocess
import sys
import time
import types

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


def test_the_lessons_arm_link_has_the_products_write_limit_on_windows_alone():
    """Elsewhere pyserial's port calls a write that has arrived a failure when the process stood still behind it (``serial_line.SETUP``)."""
    import robot_stand
    from edubotics_proc import spawn

    entry, looks = "arm_link.entry()", ("import serial; port = serial.serial_for_url('loop://', write_timeout=0.5); "
                                        "print(sys.argv[1:], arm_link.__name__, port.write_timeout)")
    code = robot_stand.arm_link_at("a-port")
    assert code.endswith(entry)
    ran = subprocess.run(spawn.python_argv("-c", code.replace(entry, looks)), capture_output=True, text=True, timeout=60)
    limit = 0.5 if sys.platform == "win32" else None
    assert ran.stdout.split("] ") == ["['--follower', 'a-port', '--leader', 'none'", f"edubotics_armlink.__main__ {limit}\n"], ran.stderr


def _alone(beats: list, *, let_go=None, held_still=()) -> float:
    """``lesson_rig``'s answer for a board that heard these; all in seconds from now."""
    import lesson_rig

    now = time.monotonic()
    asked = []
    said = lesson_rig.Lesson.does_alone(types.SimpleNamespace(beats=Path("nobody noted anything"),
        robot=types.SimpleNamespace(beats=[now + at for at in beats]), let_go=let_go and now + let_go, held_still=[(now + a, now + b) for a, b in held_still],
        beside=types.SimpleNamespace(during=lambda *when: asked.append(when) or ["somebody"])))
    ((since, until),) = asked
    assert said["then"] == ["somebody"] and until - since >= said["seconds"] - 1e-6, "asked is about that gap"
    return said["seconds"]


def test_a_heartbeat_that_never_comes_back_is_no_small_gap():
    every = [at / 20 for at in range(-600, 0)]
    ends, pauses = [at for at in every if at < -14.0], [at for at in every if not -14.0 <= at < -9.0]
    assert _alone(every) < 1.0 and _alone(pauses) == pytest.approx(5.05, abs=0.01)
    assert _alone(ends) > 14.0
    assert _alone(ends, let_go=-13.9) < 1.0, "the app was told to"
    assert _alone(ends, let_go=-4.0) > 10.0, "long before anybody told it"
    assert _alone(pauses, held_still=[(-14.0, -9.0)]) < 1.0, "we kept it from it"
    assert _alone(ends, held_still=[(-14.0, -9.0)]) > 9.0, "and it did not wake"
    with pytest.raises(AssertionError, match="never heard anybody"):
        _alone([])


def test_a_lesson_that_nobody_held_is_red(tmp_path, monkeypatch):
    """Playwright ends well with a lesson that says ``test.skip(true, …)``, and with one that has to fail."""
    import lessons

    def told(status: str) -> dict:
        def played(*_, **__):
            tests = [{"annotations": [{"type": "skip", "description": "not today"}], "results": [{"status": status, "duration": 1000}]}]
            (tmp_path / "lessons.json").write_text(json.dumps({"suites": [{"specs": [{"title": "a lesson", "tests": tests}]}]}), "utf-8")
            return subprocess.CompletedProcess([], 0, "", "")
        monkeypatch.setattr(lessons, "_playwright", played)
        notes = {}
        lessons.held("a lesson", {}, tmp_path, Path(sys.executable), notes.__setitem__)
        return notes
    assert told("passed")["seconds"] == 1.0
    for status in ("skipped", "failed"):
        with pytest.raises(AssertionError, match="nobody held it"):
            told(status)
