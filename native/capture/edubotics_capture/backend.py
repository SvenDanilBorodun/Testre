# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Where a camera's pictures come from (spec C, C4-10b (0), the seam).

A source is an open camera: ``mode`` (``win_camera.SceneMode``: the format, size and rate it really runs in, and whether its
own JPEG comes through), ``read()`` -> ``(ok, jpeg, bgr)`` with exactly one of the two when ``ok``, ``sample_ms()``,
``release()``. Everything behind it, the workers' checks, clocks and rules, is the same for every source, so another reader of
cameras (C4-10c) is another entry of ``open_source`` and nothing else.
"""

from __future__ import annotations

from edubotics_capture import mf_devices
from edubotics_capture.today import win_camera

CAPTURE_BACKEND = "opencv"


class OpenCvSource:
    """OpenCV on Media Foundation. Only ``win_camera`` sets a property of a camera (guard G10)."""

    def __init__(self, index: int, tower: bool) -> None:
        self._camera = win_camera.open_scene_capture(
            index, win_camera.SCENE_OPEN_PARAMS if tower else win_camera.ROLE_OPEN_PARAMS)
        self.mode = self._camera.mode

    def read(self) -> tuple:
        ok, frame = self._camera.read()
        if not ok or frame is None:
            return False, None, None
        return (True, frame.tobytes(), None) if self.mode.passthrough else (True, None, frame)

    def sample_ms(self) -> float:
        return self._camera.sample_ms()

    def release(self) -> None:
        self._camera.release()


def open_source(name: str):
    """``open(index, tower) -> source`` of a backend; the index is ``plugged``'s."""
    return {"opencv": OpenCvSource}[name]


def plugged() -> list:
    """The cameras in the order this backend counts them: DirectShow's under ``EDUBOTICS_CAMERA_BACKEND=dshow``, by
    ``win_camera``'s own reading of it."""
    import cv2

    return mf_devices.plugged(dshow=win_camera._capture_backend(cv2) == cv2.CAP_DSHOW)
