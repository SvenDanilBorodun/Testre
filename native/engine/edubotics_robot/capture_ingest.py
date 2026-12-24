# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot tier's end of the cameras (spec C, C4-10, C4-10b (g); Appendix 2 T4): today's ingest node on a listener of ours.

The arm container's ``CameraIngestNode`` reads the ``>BIQ`` stream, stamps and publishes, and is not edited. What this PC
needs besides:

* **The listener** is ``net.listen_exclusive``'s, on 127.0.0.1 and a free port, which goes to the station in the tier's
  ``ready``. The node's own would be ``0.0.0.0`` with ``SO_REUSEADDR``. No error of one connection ends it.
* **Nobody is read before both ends have proved that they know this tier's preamble** (``ingest_handshake``), within its
  ``WITHIN_S``. Any account of the PC can connect meanwhile, so at most ``STRANGERS_MAX`` wait at a time and the oldest gives
  way: ours needs a fraction of a millisecond.
* **Every picture has the one size its camera id is recorded in**, whole as the node demands; any other is dropped and counted
  by the node's own rule. The phone's id 2 has no publisher here.

No executor spins it: it only publishes, from the threads of its connections, and its rates are logged from its own.
"""

from __future__ import annotations

import contextlib
import socket
import threading
import time

from camera_ingest_node import CameraIngestNode
import scene_split

from edubotics_proc import ingest_handshake, net

SIZES = {0: (scene_split.OUT_W, scene_split.OUT_H), scene_split.SCENE_CAM_ID: (scene_split.OUT_W, scene_split.OUT_H),
         scene_split.STUDIO_CAM_ID: (scene_split.CAPTURE_W, scene_split.CAPTURE_H)}
STRANGERS_MAX = 8
RATES_S = 10.0                   # the node's own
ACCEPT_S = 1.0
PAUSE_S = 0.05                   # after an accept that failed, so that errors without end cannot spin


class NativeCameraIngest(CameraIngestNode):
    def __init__(self, preamble: str) -> None:
        self._preamble = preamble
        self._listener = net.listen_exclusive()
        self._strangers: list = []               # connections that have proved nothing yet, the oldest first
        self._strangers_lock = threading.Lock()
        self._refused = 0
        super().__init__()                       # it starts ``_serve_forever``
        self.port = self._listener.getsockname()[1]
        self.get_logger().info(f"camera_ingest listens on {net.LOOPBACK}:{self.port} alone; the line above names the arm "
                               "container's default")

    def _serve_forever(self) -> None:
        self._listener.settimeout(ACCEPT_S)
        logged = time.monotonic()
        while not self._stop.is_set():
            try:
                connection, address = self._listener.accept()
            except TimeoutError:
                pass
            except OSError as error:
                if self._listener.fileno() == -1:
                    return
                self.get_logger().warn(f"a connection was lost while it was accepted ({type(error).__name__})")
                self._stop.wait(PAUSE_S)
            else:
                self._take(connection, address)
            if time.monotonic() - logged >= RATES_S:
                logged = time.monotonic()
                self._log_rates()

    def _take(self, connection: socket.socket, address) -> None:
        with self._strangers_lock:
            if len(self._strangers) >= STRANGERS_MAX:
                with contextlib.suppress(OSError):
                    self._strangers.pop(0).shutdown(socket.SHUT_RDWR)       # its thread wakes and closes it
            self._strangers.append(connection)
        threading.Thread(target=self._client_handler, args=(connection, address), daemon=True,
                         name=f"ingest-client-{address[1]}").start()

    def _client_handler(self, connection: socket.socket, address) -> None:
        try:
            ingest_handshake.admit(connection, self._preamble)
        except OSError:
            connection.close()
            self._note_a_stranger()
            return
        finally:
            with self._strangers_lock:
                if connection in self._strangers:
                    self._strangers.remove(connection)
        super()._client_handler(connection, address)

    def _note_a_stranger(self) -> None:
        """The first one, and then every power of ten: any account can knock as often as it likes."""
        with self._strangers_lock:
            self._refused += 1
            refused = self._refused
        if refused == 10 ** (len(str(refused)) - 1):
            self.get_logger().warn(f"{refused} connection(s) did not know this tier's preamble and were closed")

    def _publish(self, cam_id, jpeg_bytes, capture_ns=0) -> None:
        if self.context.ok():                    # the tier ends and finalizes a recording: nobody takes pictures any more
            super()._publish(cam_id, jpeg_bytes, capture_ns)

    def _whole_jpeg_size(self, cam_id, data):
        size = super()._whole_jpeg_size(cam_id, data)
        if size is None or size == SIZES.get(cam_id, size):
            return size
        self._drop_frame(cam_id, "cam_id={} ({}x{}, not {}x{})".format(cam_id, *size, *SIZES[cam_id]))
        return None

    def close(self) -> None:
        """No more connections; the ones there are end with their sockets."""
        self._stop.set()
        self._listener.close()
