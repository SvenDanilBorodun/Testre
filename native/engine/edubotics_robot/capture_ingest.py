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
  recording over one picture with a damaged header: this process's own OpenCV reads it at an eighth of its size, which finds
  what the recorder's reading would (0.5 ms). Any other is dropped and counted by the node's own rule. The phone's id 2 has no
  publisher here.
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

from camera_ingest_node import CameraIngestNode
import cv2
import numpy
import scene_split

from edubotics_proc import ingest_handshake, net

SIZES = {0: (scene_split.OUT_W, scene_split.OUT_H), scene_split.SCENE_CAM_ID: (scene_split.OUT_W, scene_split.OUT_H),
         scene_split.STUDIO_CAM_ID: (scene_split.CAPTURE_W, scene_split.CAPTURE_H)}
STRANGERS_MAX = 64               # sockets, no threads: ours needs its place for a millisecond, however many knock beside it
RATES_S = 10.0                   # the node's own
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
        self._refused = 0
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
                for key, _ in waiting.select(TICK_S):
                    if key.data is None:
                        self._accept(waiting)
                    elif key.data in self._strangers:        # it may have given way to a new one just now
                        self._hear(waiting, key.data)
                now = time.monotonic()
                while self._strangers and self._strangers[0].until <= now:
                    self._refuse(waiting, self._strangers[0])
                if now - logged >= RATES_S:
                    logged = now
                    self._log_rates()
            while self._strangers:
                self._refuse(waiting, self._strangers[0])
            self._listener.close()

    def _accept(self, waiting) -> None:
        try:
            connection, address = self._listener.accept()
        except OSError:                          # whoever it was is gone again: the next one is no worse for it
            return
        connection.setblocking(False)
        if len(self._strangers) >= STRANGERS_MAX:
            self._refuse(waiting, self._strangers[0])
        stranger = _Stranger(connection, address, self._preamble)
        self._strangers.append(stranger)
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
        if self._refused == 10 ** (len(str(self._refused)) - 1):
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
        elif not _can_be_read(data):
            self._drop_frame(cam_id, f"cam_id={cam_id} (a JPEG nobody can read)")
        else:
            return size
        return None

    def close(self) -> None:
        """No more connections: the serving thread closes what is its own, within ``TICK_S``."""
        self._stop.set()


def _can_be_read(jpeg: bytes) -> bool:
    try:
        return cv2.imdecode(numpy.frombuffer(jpeg, numpy.uint8),
                            cv2.IMREAD_REDUCED_GRAYSCALE_8 | cv2.IMREAD_IGNORE_ORIENTATION) is not None
    except cv2.error:
        return False
