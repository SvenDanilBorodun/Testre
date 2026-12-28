# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Since when a camera has sent the same picture, for the recording and for the Cloud-Inferenz. Stdlib only.

The same picture is the same JPEG, every byte of it as it came: a driver that gives its last buffer again and again. A part
will not do. The recorder compared four strips at the left edge of the picture, and a camera with a bright window or a dark
corner there was told to be hanging, although it sent thirty different pictures a second."""


class CameraPictures:
    def __init__(self) -> None:
        self._last: dict = {}                   # camera -> (its JPEG, since when)

    def same_for_s(self, camera: str, jpeg: bytes, now: float) -> float:
        last = self._last.get(camera)
        if last is None or last[0] != jpeg:
            self._last[camera] = last = (jpeg, now)
        return now - last[1]

    def forget(self) -> None:
        self._last.clear()
