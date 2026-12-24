# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The previews of the System page, between the capture process and the browser (spec C, C4-10 (b)).

A browser that shows a camera holds one connection, on which pictures come until somebody ends it; it has six for this
server, and the page needs some for itself. So at most ``VIEWS_MAX`` are open, and the oldest gives way, as on the Pi a new
preview ends the one before. Two views of one camera share its pictures: a page that is loaded anew does not close a camera
and open it again.

The capture process hears one line when a camera is first looked at and one when nobody looks any more, never one per click.
Its pictures come over a pipe that is read here without a pause, whatever a browser does: each view has the newest one and
no queue, and a message without a picture is a preview's end (``edubotics_capture/previews.py``). A page that is closed, reloaded or left ends its view by its connection's end."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import threading
from typing import Optional

VIEWS_MAX = 3
PICTURE_MAX = 8 * 1024 * 1024    # the camera ingest's own bound (camera_ingest_node._MAX_JPEG_BYTES)
CONTENT_TYPE = "multipart/x-mixed-replace;boundary=picture"
_DELIMITER = b"--picture\r\n"


def part(jpeg: bytes) -> bytes:
    """One picture on the wire. The next delimiter goes with it: a browser shows a picture when it reads that."""
    return b"Content-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n%b\r\n%b" % (len(jpeg), jpeg, _DELIMITER)


BEGIN = _DELIMITER


class View:
    """One browser's look at one camera; on the front's loop."""

    def __init__(self, number: int) -> None:
        self.number = number
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        self._newest: Optional[bytes] = None
        self._is_over = False

    def put(self, jpeg: Optional[bytes]) -> None:
        """From any thread: the newest picture, or ``None``: there comes no other one."""
        def give() -> None:
            if jpeg is None:
                self._is_over = True
            else:
                self._newest = jpeg
            self._wake.set()
        with contextlib.suppress(RuntimeError):      # the loop is closed: the station ends
            self._loop.call_soon_threadsafe(give)

    async def next(self) -> Optional[bytes]:
        """The newest picture not shown yet, as soon as there is one; ``None`` when there will be none."""
        while self._newest is None and not self._is_over:
            self._wake.clear()
            await self._wake.wait()
        jpeg, self._newest = self._newest, None
        return jpeg


class Pictures:
    """``tell(event, **fields)`` gives a line to the capture process, from any thread, and never waits."""

    def __init__(self, tell) -> None:
        self._tell = tell
        self._lock = threading.Lock()
        self._numbers = itertools.count(1)           # never used twice: a late picture of an old preview is nobody's
        self._views: list = []                       # the oldest first
        self._devices: dict = {}                     # number: (device, arrived)

    def open(self, device: str, arrived: int) -> View:
        """The camera that was plugged in there then (``edubotics_capture/roles.py``), and no other one since."""
        with self._lock:
            number = next((number for number, shown in self._devices.items() if shown == (device, arrived)), None)
            if number is None:
                number = next(self._numbers)
                self._devices[number] = device, arrived
                self._tell("preview_start", number=number, device=device, arrived=arrived)
            view = View(number)
            self._views.append(view)
            older = self._views[:-VIEWS_MAX]
        for one in older:
            self.close(one)
        return view

    def close(self, view: View) -> None:
        """Nobody looks through it any more."""
        view.put(None)
        with self._lock:
            if view in self._views:
                self._views.remove(view)
            if view.number in self._devices and not any(one.number == view.number for one in self._views):
                del self._devices[view.number]
                self._tell("preview_stop", number=view.number)

    def stop(self) -> None:
        """„Vorschau stoppen“: every one."""
        with self._lock:
            views = list(self._views)
        for view in views:
            self.close(view)

    def ended(self, number: int) -> None:
        """The capture process has no more pictures of this one."""
        with self._lock:
            self._devices.pop(number, None)
            views = [view for view in self._views if view.number == number]
            self._views = [view for view in self._views if view.number != number]
        for view in views:
            view.put(None)

    def read(self, connection) -> None:
        """Every picture of one capture process until it is gone; on a thread of its own."""
        with connection:
            while True:
                try:
                    message = connection.recv_bytes(PICTURE_MAX)
                except (EOFError, OSError):
                    break
                number = int.from_bytes(message[:4], "big")
                if len(message) == 4:
                    self.ended(number)
                    continue
                with self._lock:
                    views = [view for view in self._views if view.number == number]
                for view in views:
                    view.put(message[4:])
        with self._lock:                             # with the process its previews ended
            numbers = list(self._devices)
        for number in numbers:
            self.ended(number)
