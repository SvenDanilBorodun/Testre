# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One camera shown on the System page (spec C, C4-10 (b)).

The pictures go to the station over a pipe of their own, which it was given at its start like the control channel: no port,
no name, nothing another account of the PC could open. A message is the preview's number and one JPEG, the picture a role would
record: whoever reads it knows whose it is, also when two previews change places. The number alone is that preview's end; on
the control channel it would overtake the last picture. ``Outbox`` writes the newest of each and never waits for the page:
the station empties the pipe whatever its browsers do.

A preview does not open its camera again. When it falls silent the last picture is a black one, since a browser shows the last
picture of a stream that ended for as long as the page stands there, and the reason goes into the Protokoll.
"""

from __future__ import annotations

import threading
from typing import Optional

from edubotics_capture import bridge, picture, texts_de
from edubotics_capture import cameras as _cameras
from edubotics_capture.today import scene_split
from edubotics_runtime.logger import Logger

PREVIEW_HZ = 15.0                # what every picture of the page gets (OD-CAM-5)
_LOGGER = Logger("edubotics_capture")


class Outbox:
    """The one writer of the pictures' pipe."""

    def __init__(self, connection) -> None:
        self._connection = connection
        self._ready = threading.Condition()
        self._newest: dict = {}                  # number: its messages not sent yet
        threading.Thread(target=self._write, daemon=True, name="pictures-out").start()

    def put(self, number: int, jpeg: bytes) -> None:
        self._replace(number, (jpeg,))

    def end(self, number: int, last: bytes = b"") -> None:
        """No more of this one, after ``last``."""
        self._replace(number, (last, b"") if last else (b"",))

    def _replace(self, number: int, messages: tuple) -> None:
        with self._ready:
            self._newest[number] = messages
            self._ready.notify()

    def _write(self) -> None:
        while True:
            with self._ready:
                while not self._newest:
                    self._ready.wait()
                number = next(iter(self._newest))
                messages = self._newest.pop(number)      # it goes to the back: every preview has its turn
            try:
                for message in messages:
                    self._connection.send_bytes(number.to_bytes(4, "big") + message)
            except (OSError, ValueError):                # the station is gone; its control channel says so too
                return


class Preview(threading.Thread):
    def __init__(self, number: int, link: str, arrived: int, cameras: _cameras.Cameras, outbox: Outbox, ended) -> None:
        super().__init__(name=f"preview-{number}", daemon=True)
        self.number, self.camera = number, (link, arrived)
        self.halt = threading.Event()
        self.shown = False
        self.pauses = False                      # it goes on after the probe: its end is nobody's news
        self._cameras, self._outbox, self._ended = cameras, outbox, ended

    def run(self) -> None:
        why = ""
        try:
            why = self._show()
        except _cameras.Unavailable as unavailable:
            why = unavailable.cause
        except _cameras.Stopped:
            pass
        except Exception as error:   # noqa: BLE001 - the page is told that it ended
            _LOGGER.error(f"a preview failed ({type(error).__name__})")
            why = bridge.SILENT
        self._ended(self, "" if self.halt.is_set() else why)

    def _show(self) -> str:
        camera = self._cameras.open(self._cameras.found(*self.camera), False, self.halt)
        rate = scene_split.RateLimiter(PREVIEW_HZ)
        try:
            reading = bridge.Reading(camera, self.halt)
            for got, _ in reading:
                if rate.allow():
                    jpeg = self._jpeg(got)
                    if jpeg is not None:
                        self.shown = True
                        self._outbox.put(self.number, jpeg)
        finally:
            camera.release()
        return reading.why

    @staticmethod
    def _jpeg(got: picture.Picture) -> Optional[bytes]:
        try:
            return picture.recorded(got, bridge.CAPTURE_JPEG_QUALITY)
        except Exception:   # noqa: BLE001 - one picture less
            return None


def _black() -> bytes:
    import numpy

    return picture.encoded(numpy.zeros((picture.SIZE[1], picture.SIZE[0], 3), numpy.uint8), bridge.CAPTURE_JPEG_QUALITY)


class Previews:
    """Every preview there is."""

    def __init__(self, cameras: _cameras.Cameras, connection) -> None:
        self._cameras, self._outbox = cameras, Outbox(connection)
        self._lock = threading.Lock()
        self._running: dict = {}                 # number: Preview
        self._paused: dict = {}                  # number: (link, arrived)

    def start(self, number: int, link: str, arrived: int) -> None:
        """The camera the student was shown in the list, and no other one that is under its link by now."""
        preview = Preview(number, link, arrived, self._cameras, self._outbox, self._ended)
        with self._lock:
            self._running[number] = preview
        preview.start()

    def stop(self, number: Optional[int] = None) -> None:
        """That one, or every one. Whoever wants their cameras waits for them in ``Cameras.open``."""
        with self._lock:
            for preview in self._running.values():
                if number in (None, preview.number):
                    preview.halt.set()
            over = [one for one in self._paused if number in (None, one)]
            for one in over:
                del self._paused[one]
        for one in over:
            self._outbox.end(one)

    def refuse(self, number: int) -> None:
        """It never begins: the lesson has the cameras, or there are none."""
        self._outbox.end(number)

    def pause(self) -> None:
        """The probe wants their cameras for a while."""
        with self._lock:
            for preview in self._running.values():
                if not preview.halt.is_set():
                    preview.pauses = True
                    self._paused[preview.number] = preview.camera
                    preview.halt.set()

    def resume(self) -> None:
        with self._lock:
            again, self._paused = self._paused, {}
        for number, camera in again.items():
            self.start(number, *camera)

    def _ended(self, preview: Preview, why: str) -> None:
        with self._lock:
            if self._running.get(preview.number) is preview:
                del self._running[preview.number]
        if preview.pauses:
            return
        reason = (texts_de.PREVIEW_SILENT_DE if why in (bridge.SILENT, bridge.DAMAGED)
                  else bridge.SENTENCES_DE.get(why, "").format(role=texts_de.PREVIEW_CAMERA_DE))
        if reason:
            _LOGGER.warning("[WARNUNG] " + texts_de.PREVIEW_ENDED_DE.format(why=reason))
        self._outbox.end(preview.number, _black() if why and preview.shown else b"")
