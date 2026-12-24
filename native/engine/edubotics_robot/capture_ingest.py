# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot tier's end of the cameras (spec C, C4-10, C4-10b (g); Appendix 2 T4): today's ingest node on a listener of ours.

The arm container's ``CameraIngestNode`` reads the ``>BIQ`` stream, stamps and publishes, as it does there. What this PC needs
besides:

* **The listener** is ``net.listen_exclusive``'s, on 127.0.0.1 and a free port, which goes to the station in the tier's
  ``ready``. The node's own would be ``0.0.0.0`` with ``SO_REUSEADDR``. No error of one connection ends it.
* **Nobody is read before both ends have proved that they know this tier's preamble** (``ingest_handshake``), within its
  ``WITHIN_S``. Any account of the PC can connect meanwhile, as often as it likes, so one thread serves all who have proved
  nothing yet, at most ``STRANGERS_MAX`` places at a time, and closes the oldest itself when there is no place. Only a camera
  gets a thread.
* **Every picture has the one size its camera id is recorded in, and can be read**, or the recorder would end the lesson's
  recording over one picture with a damaged header. This process's own OpenCV reads it, at an eighth of its size, and once for
  each header (``_reads``): in a baseline picture nothing behind the header makes it unreadable, and a camera writes the same
  header every time. Any other is dropped and counted by the node's own rule. The phone's id 2 has no publisher here.
* **What is damaged inside is counted**, and published all the same: a piece that was lost on the cable leaves a picture that
  can be read, a part of it grey or shifted. FFmpeg's strict reading, which the engine has for its videos, finds it. It looks
  into one picture a second of each camera (``LOOKS_S``), since this is the process of the arm: 0.8 ms, 5 ms for the tower's
  own; it holds no other thread up meanwhile. The numbers go into the log beside the rates.
* **Every library is loaded with this module, before anybody can connect**, never at a picture: loading one asks Windows about
  the standard handles, and it waits there for as long as any thread stands in a read of one.

No executor spins it: it only publishes, from the threads of its connections, and its rates are logged from its own.
"""

from __future__ import annotations

import contextlib
import selectors
import socket
import threading
import time
from typing import Optional

import av
from camera_ingest_node import CameraIngestNode
import cv2
import numpy
import scene_split

from edubotics_proc import ingest_handshake, net

SIZES = {0: (scene_split.OUT_W, scene_split.OUT_H), scene_split.SCENE_CAM_ID: (scene_split.OUT_W, scene_split.OUT_H),
         scene_split.STUDIO_CAM_ID: (scene_split.CAPTURE_W, scene_split.CAPTURE_H)}
NAMES = {0: "gripper", scene_split.SCENE_CAM_ID: "scene", scene_split.STUDIO_CAM_ID: "tower"}
STRANGERS_MAX = 64               # sockets, no threads: ours needs its place for a millisecond, however many knock beside it
RATES_S = 10.0                   # the node's own
LOOKS_S = 1.0
_BASELINE = frozenset((0xC0, 0xC1))
TICK_S = 0.25


class _Stranger:
    """A connection that has proved nothing yet."""

    def __init__(self, connection: socket.socket, address, preamble: str) -> None:
        self.connection, self.address = connection, address
        self.admission = ingest_handshake.Admission(preamble)
        self.until = time.monotonic() + ingest_handshake.WITHIN_S


class NativeCameraIngest(CameraIngestNode):
    def __init__(self, preamble: str) -> None:
        self._preamble = preamble
        self._listener = net.listen_exclusive()
        self._strangers: list = []               # the oldest first; the serving thread's alone
        self._refused = self._faults = 0
        self._read_before: dict = {}             # camera id: the header of a picture that could be read
        self._looked: dict = {}                  # camera id: (when next, pictures looked into, damaged ones)
        super().__init__()                       # it starts ``_serve_forever``
        self.port = self._listener.getsockname()[1]

    def _where(self) -> str:
        return "{}:{}".format(*self._listener.getsockname())

    def _serve_forever(self) -> None:
        self._listener.setblocking(False)
        logged = time.monotonic()
        with selectors.DefaultSelector() as waiting:
            waiting.register(self._listener, selectors.EVENT_READ)
            while not self._stop.is_set():
                try:
                    self._turn(waiting)
                    if time.monotonic() - logged >= RATES_S:
                        logged = time.monotonic()
                        self._log_rates()
                except Exception as error:   # noqa: BLE001 - without this thread no camera gets in for the rest of the lesson
                    self._start_over(waiting, error)
            self._forget_all(waiting)
            self._listener.close()

    def _turn(self, waiting) -> None:
        for key, _ in waiting.select(TICK_S):
            if key.data is None:
                self._accept(waiting)
            elif key.data in self._strangers:        # it may have given way to a new one just now
                self._hear(waiting, key.data)
        while self._strangers and self._strangers[0].until <= time.monotonic():
            self._refuse(waiting, self._strangers[0])

    def _start_over(self, waiting, error: Exception) -> None:
        """Something nobody foresaw. Whoever brought it is one of those who have proved nothing, so all of them go: a camera
        connects again by itself. Said once and then every power of ten, and never more often than ``TICK_S``."""
        self._faults += 1
        if _is_a_power_of_ten(self._faults):
            self.get_logger().error(f"a turn of the ingest's listener failed ({type(error).__name__}: {error}), {self._faults} so "
                                    "far; it goes on")
        self._forget_all(waiting)
        self._stop.wait(TICK_S)

    def _forget_all(self, waiting) -> None:
        for stranger in self._strangers:
            with contextlib.suppress(Exception):             # not registered, or closed already
                waiting.unregister(stranger.connection)
            with contextlib.suppress(OSError):
                stranger.connection.close()
        self._strangers.clear()

    def _accept(self, waiting) -> None:
        try:
            connection, address = self._listener.accept()
        except OSError:                          # whoever it was is gone again: the next one is no worse for it
            return
        if len(self._strangers) >= STRANGERS_MAX:
            self._refuse(waiting, self._strangers[0])
        stranger = _Stranger(connection, address, self._preamble)
        self._strangers.append(stranger)
        connection.setblocking(False)
        waiting.register(connection, selectors.EVENT_READ, stranger)

    def _hear(self, waiting, stranger: _Stranger) -> None:
        try:
            said = stranger.connection.recv(stranger.admission.wants)
            if not said:
                raise ingest_handshake.NotOurs("gone before it had proved anything")
            if answer := stranger.admission.hears(said):
                stranger.connection.sendall(answer)              # the first 64 bytes of a connection: there is room for them
        except BlockingIOError:
            return
        except OSError:
            self._refuse(waiting, stranger)
            return
        if stranger.admission.is_admitted:
            waiting.unregister(stranger.connection)
            self._strangers.remove(stranger)
            threading.Thread(target=self._client_handler, args=(stranger.connection, stranger.address), daemon=True,
                             name=f"ingest-client-{stranger.address[1]}").start()

    def _refuse(self, waiting, stranger: _Stranger) -> None:
        """The first one is said, and then every power of ten."""
        waiting.unregister(stranger.connection)
        self._strangers.remove(stranger)
        with contextlib.suppress(OSError):
            stranger.connection.close()
        self._refused += 1
        if _is_a_power_of_ten(self._refused):
            self.get_logger().warn(f"{self._refused} connection(s) did not know this tier's preamble and were closed")

    def _publish(self, cam_id, jpeg_bytes, capture_ns=0) -> None:
        if self.context.ok():                    # the tier ends and finalizes a recording: nobody takes pictures any more
            super()._publish(cam_id, jpeg_bytes, capture_ns)

    def _whole_jpeg_size(self, cam_id, data):
        size = super()._whole_jpeg_size(cam_id, data)
        if size is None:
            return None
        if size != SIZES.get(cam_id, size):
            self._drop_frame(cam_id, "cam_id={} ({}x{}, not {}x{})".format(cam_id, *size, *SIZES[cam_id]))
        elif not self._reads(cam_id, data):
            self._drop_frame(cam_id, f"cam_id={cam_id} (a JPEG nobody can read)")
        else:
            self._look_inside(cam_id, data)
            return size
        return None

    def _reads(self, cam_id, jpeg) -> bool:
        if (header := self._read_before.get(cam_id)) is not None and jpeg.startswith(header):
            return True
        if not _can_be_read(jpeg):
            return False
        self._read_before[cam_id] = _header_of_one_scan(jpeg)
        return True

    def _look_inside(self, cam_id, jpeg) -> None:
        if cam_id == scene_split.SCENE_CAM_ID and self.scene_profile == scene_split.PROFILE_TOWER:
            return                               # made on this PC out of the tower's own, which is looked into
        now = time.monotonic()
        due, looked, damaged = self._looked.get(cam_id, (now, 0, 0))
        if now >= due:
            self._looked[cam_id] = now + LOOKS_S, looked + 1, damaged + (not _is_sound(jpeg))

    def _log_rates(self) -> None:
        super()._log_rates()
        if self._looked:
            self.get_logger().info("pictures damaged inside, of those looked into: " + ", ".join(
                f"{NAMES[cam_id]} {damaged} of {looked}" for cam_id, (_, looked, damaged) in sorted(self._looked.items())))

    def close(self) -> None:
        """No more connections: the serving thread closes what is its own, within ``TICK_S``."""
        self._stop.set()


def _is_a_power_of_ten(count: int) -> bool:
    return count == 10 ** (len(str(count)) - 1)


def _header_of_one_scan(jpeg: bytes) -> Optional[bytes]:
    """Everything up to the scan of a baseline picture that has one; ``None`` for a progressive one or one in several scans,
    whose later headers count as well."""
    frame = scene_split._header_segment(jpeg, _BASELINE)
    _, at, length = scene_split._header_segment(jpeg, frozenset())
    if frame is None or frame[0] not in _BASELINE or jpeg[frame[1] + 7] != jpeg[at + 2]:
        return None
    return jpeg[:at + length]


def _can_be_read(jpeg: bytes) -> bool:
    try:
        return cv2.imdecode(numpy.frombuffer(jpeg, numpy.uint8),
                            cv2.IMREAD_REDUCED_GRAYSCALE_8 | cv2.IMREAD_IGNORE_ORIENTATION) is not None
    except cv2.error:
        return False


def _is_sound(jpeg: bytes) -> bool:
    """At an eighth of the size: every bit of the scan is read, and few of its pixels are made."""
    decoder = av.CodecContext.create("mjpeg", "r")
    decoder.options = {"err_detect": "explode", "lowres": "3"}
    decoder.thread_count = 1
    try:
        return bool(decoder.decode(av.Packet(jpeg)))
    except av.error.FFmpegError:
        return False
