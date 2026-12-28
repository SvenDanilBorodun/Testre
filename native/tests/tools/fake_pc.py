# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A PC with USB sockets and cameras, as Windows and OpenCV see it (spec C, C4-10, C4-10b): what the capture process's tests
put in the place of ``mf_devices.plugged`` and of ``backend.open_source``.

A camera without a serial number has its link from the socket it is in, as Windows makes it: moved, it has another link;
two of one kind that change sockets have each other's. Of two with one serial number the first has its link from it, and the
other from its socket. ``plugged`` lists them in the order they were plugged in, so that a
position is another camera's as soon as one is pulled. A camera opens once; whoever opens it a second time while it is open
is written down in ``opened_twice``. Every picture says whose it is.
"""

from __future__ import annotations

import functools
from pathlib import Path
import sys
import threading
import time

NATIVE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(NATIVE / "engine"), str(NATIVE / "capture")]
from edubotics_capture import mf_devices  # noqa: E402

OLD_S, OLD_LUMA = 1.0, 40
TOWER_KIND = ("0c45", "6366", "Innomaker-U20CAM-1080P")
WRIST_KIND = ("0c45", "6367", "Innomaker-U20CAM-720P")


@functools.lru_cache(maxsize=64)
def picture(text: str, width: int = 640, height: int = 480, quality: int = 90, luma: int = 130, sampling: int = 0x211111,
            grain: int = 0) -> bytes:
    """A camera's JPEG with ``text`` in it, 4:2:2 as a webcam's. ``grain``: as much detail as it can hold, 200 kB at 20."""
    import cv2
    import numpy as np

    image = np.full((height, width, 3), luma, np.uint8)
    image[:, ::16] = min(255, luma + 40)
    cv2.putText(image, text, (width // 20, height // 2), cv2.FONT_HERSHEY_SIMPLEX, height / 200, (0, 0, luma), max(1, height // 200))
    if grain:
        image = np.clip(image + np.random.default_rng(1).normal(0, grain, image.shape), 0, 255).astype(np.uint8)
    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality, cv2.IMWRITE_JPEG_SAMPLING_FACTOR, sampling])
    assert ok
    return data.tobytes()


class Camera:
    """One camera. ``fps``; ``first_s``: until the first picture of each open; ``open_s``; ``silent``: a read waits ``read_s`` and
    fails, as Media Foundation's does; ``hangs``: a call never comes back, until ``let_go``; ``refuses``: Windows' answer to
    an open; ``frames``: what a read gives, in turn, instead of the camera's own picture; ``cuts``: every picture arrives
    without its end; ``shows``: a JPEG file, instead of its name; ``eye``: makes its pictures, ``(width, height) -> JPEG``
    (``kit_camera.Eye``); ``keeps``: so many pictures the driver takes while nobody reads, the first ones of that time (what is given
    ``OLD_S`` after it was taken is ``OLD_LUMA`` dark); ``from_before``: until it is plugged in anew, its time of arrival is from before
    Windows' start."""

    def __init__(self, name: str, kind=TOWER_KIND, serial: str = "", **how) -> None:
        self.name, self.kind, self.serial = name, kind, serial
        self.fps, self.first_s, self.open_s, self.read_s = 200.0, 0.0, 0.0, 0.3
        self.silent = self.hangs = False
        self.refuses, self.frames, self.fourcc, self.luma = 0, None, "MJPG", 130
        self.cuts = self.from_before = False
        self.keeps = 0
        self.shows = None
        self.size = None                         # what it delivers, whatever it was asked for
        self.eye = None
        self.__dict__.update(how)
        self.socket = None
        self.is_numbered = bool(serial)
        self.arrived = 0
        self.let_go, self.over = threading.Event(), threading.Event()       # ``over``: the test, and no call takes its time any more

    def link(self) -> str:
        vid, pid, _ = self.kind
        return rf"\\?\usb#vid_{vid}&pid_{pid}&mi_00#{self.serial if self.is_numbered else f'7&2a5f0b2&0&{self.socket:04}'}#{{e5323777-f976-4f5b-9b55-b94699c46e44}}\global"


class PC:
    def __init__(self, *cameras: Camera) -> None:
        self._lock = threading.RLock()
        self.cameras: list = []
        self._clock = 0
        self.looks = 0
        self.opens: list = []                    # (link asked by its position, the camera that opened, the tower's mode)
        self.open: dict = {}                     # camera: the source that has it
        self.opened_twice: list = []
        self.while_opening = lambda: None        # what a student does while OpenCV opens
        for socket, camera in enumerate(cameras, 1):
            self.plug(camera, socket)
        self._began = self._clock

    def plug(self, camera: Camera, socket: int) -> None:
        with self._lock:
            assert socket not in [other.socket for other in self.cameras]
            self._clock += 1
            camera.socket, camera.arrived = socket, self._clock
            camera.is_numbered = bool(camera.serial) and not any(
                other.is_numbered and (other.kind[:2], other.serial) == (camera.kind[:2], camera.serial) for other in self.cameras)
            self.cameras.append(camera)

    def pull(self, camera: Camera) -> None:
        with self._lock:
            self.cameras.remove(camera)
            camera.socket = None

    def plugged(self) -> list:
        with self._lock:
            self.looks += 1
            return [mf_devices.Device(camera.link(), camera.kind[2], camera.arrived, f"Port_#{camera.socket:04}.Hub_#0001",
                                      camera.serial if camera.is_numbered else "",
                                      camera.from_before and camera.arrived <= self._began)
                    for camera in self.cameras]

    def why_not(self, link: str):
        with self._lock:
            return next((camera.refuses or (0x80070020 if camera in self.open else 0)
                         for camera in self.cameras if camera.link() == link), None)

    def open_source(self, index: int, tower: bool):
        """OpenCV's own look comes some time after ours, and the student's hand in between."""
        self.while_opening()
        with self._lock:
            if index >= len(self.cameras):
                raise OSError("no such camera")
            camera = self.cameras[index]
            self.opens.append((camera.link(), camera.name, tower))
            source = None
            if not camera.refuses:
                if camera in self.open:
                    self.opened_twice.append(camera.name)
                source = self.open[camera] = Source(self, camera, tower)
        _wait(camera, camera.open_s)
        if source is None:
            raise OSError("it does not open")
        return source


def entries(roles, pc: PC, **chosen: Camera) -> list:
    """What the kit holds once a student gave these roles to these cameras, by the page's own list."""
    offered = {choice["path"]: choice for choice in roles.choices(pc.plugged())}
    return [{**offered[camera.link()], "role": role} for role, camera in chosen.items()]


def _wait(camera: Camera, seconds: float) -> None:
    if camera.hangs:
        camera.let_go.wait(60)
    else:                                        # by the clock: Windows may end a timed wait before its time
        end = time.monotonic() + seconds
        while (rest := end - time.monotonic()) > 0 and not camera.over.wait(rest):
            pass


class Source:
    """An open camera, as ``backend.OpenCvSource``."""

    def __init__(self, pc: PC, camera: Camera, tower: bool) -> None:
        from edubotics_capture.today import win_camera

        self._pc, self.camera = pc, camera
        width, height = camera.size or ((1920, 1080) if tower else (640, 480))
        self.mode = win_camera.SceneMode(camera.fourcc, width, height, 30.0, passthrough=camera.fourcc == "MJPG")
        self._begun = None
        self._next = 0.0
        self._ready = 0                          # of those the driver kept, given since the last standstill
        self.taken = 0.0
        self.reads = 0
        self.released = False

    def read(self) -> tuple:
        camera = self.camera
        assert not self.released, "read after its release"
        if camera.socket is None:
            return False, None, None                                   # the end of its stream, at once
        now = time.monotonic()
        if self._begun is None:                                        # the stream starts at the first read
            self._begun = now
        _wait(camera, 0)
        if camera.silent or now - self._begun < camera.first_s:
            _wait(camera, min(camera.read_s, max(0.0, self._begun + camera.first_s - now)) if not camera.silent else camera.read_s)
            if camera.silent or time.monotonic() - self._begun < camera.first_s:
                return False, None, None
        due, now = self._next + 1.0 / camera.fps, time.monotonic()
        stood = self.reads and camera.keeps and now - due >= OLD_S
        self._ready = self._ready + 1 if stood and self._ready < camera.keeps else 0
        self.taken = self._next = due if self._ready else now + 1.0 / camera.fps if stood else max(due, now)
        time.sleep(max(0.0, self.taken - now))
        self.reads += 1
        luma = OLD_LUMA if time.monotonic() - self.taken >= OLD_S else camera.luma
        if camera.frames is not None:
            given = camera.frames[min(self.reads, len(camera.frames)) - 1]
            return given if isinstance(given, tuple) else (True, given, None)
        if camera.eye:
            jpeg = camera.eye(self.mode.width, self.mode.height)
        else:
            jpeg = Path(camera.shows).read_bytes() if camera.shows else picture(
                camera.name, self.mode.width, self.mode.height, luma=luma)
        if self.mode.passthrough:
            return True, jpeg[:-500] if camera.cuts else jpeg, None
        import cv2
        import numpy as np

        return True, None, cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)

    def sample_ms(self) -> float:
        return 1000.0 * self.taken

    def release(self) -> None:
        _wait(self.camera, 0)
        with self._pc._lock:
            assert not self.released, "released twice"
            self.released = True
            if self._pc.open.get(self.camera) is self:
                del self._pc.open[self.camera]
