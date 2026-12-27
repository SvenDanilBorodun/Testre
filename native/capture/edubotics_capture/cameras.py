# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The cameras of this PC, each open once at a time (spec C, C4-10 (b), C4-10b (a)).

A preview, the tower's probe and a role ask here for a camera by its plugging-in, the link and the time (``roles``). ``open``
waits until whoever had it has let go of it, finds its position, opens that, and looks again: only between two equal looks was
the position this camera's (``mf_devices``), and two looks are equal by the times of every camera with a cable: without one a
plug that bounced in between would not show. Nobody else in the process opens a camera, so none is ever open twice.

**Nothing can end a call that hangs in a driver, but the end of the process.** Every such call is counted here for as long as
it runs, in seconds this process was awake: a PC that sleeps uses none up. Past its bound (``HUNG_S``; an open has its own,
since some cameras take most of a minute) the thread in it counts as hung, and who owns the process decides when it can end
without taking a camera along that works (``ops``).
"""

from __future__ import annotations

import contextlib
import threading
import time
from typing import Optional

from edubotics_capture import mf_devices, texts_de
from edubotics_capture.today import capture_clock, win_camera
from edubotics_runtime.logger import Logger

LOOKS = 3                        # a camera that goes and comes during each of three opens has a broken cable
HUNG_S = 30                      # a read of a silent camera takes 10 s (OpenCV's wait)
OPEN_HUNG_S = 120                # users report opens of 40 s and more with Media Foundation (forum.opencv.org/t/18958, /13954)
SLOW_OPEN_S = 10                 # from here on the student is told that it takes its time
STALE_NS = 500_000_000           # a picture that is older is none of now
KEPT = 10                        # more than OpenCV (3) and a driver keep; a camera whose clock slept with the PC loses so many, once
TICK_S = 1.0

_LOGGER = Logger("edubotics_capture")

ABSENT, IN_USE, PRIVACY, UNSTEADY, UNTIMED, HUNG = "absent", "in_use", "privacy", "unsteady", "untimed", "hung"


class Unavailable(Exception):
    """The camera did not open; ``cause`` is one of the words above."""

    def __init__(self, cause: str) -> None:
        super().__init__(cause)
        self.cause = cause


class Stopped(Exception):
    """Nobody wants it any more."""


class _Call:
    """One call into a driver, how long it has been in there and may be, and whose thread it holds."""

    def __init__(self, link: str, most: float) -> None:
        self.link, self.seconds, self.most = link, 0, most
        self.thread = threading.get_ident()


class Camera:
    """An open one, as its source is, until ``release``."""

    def __init__(self, cameras: "Cameras", device: mf_devices.Device, source) -> None:
        self._cameras, self.device, self.link, self._source = cameras, device, device.link, source
        self.mode = source.mode
        self.clocks_ms: Optional[float] = None   # by how much our clock ran ahead of Media Foundation's since the first picture
        self._first_ms = 0.0                     # how far they were apart then
        self._apart_ms = 0.0                     # and at the last picture
        self._taken_ms = float("inf")            # which was taken then, by its own clock

    def read(self) -> tuple:
        """The next picture of now. What OpenCV and the driver took before a stand still lies ready after it and would get the
        stamp of now, whether the PC stopped between two reads or inside one. Only its own time tells it from a slow camera's
        next: that has gone on since the last picture, and by less than ours. A clock that stands or went back says nothing;
        one that jitters goes back by a little."""
        thrown = 0
        while True:
            with self._cameras.in_driver(self.link):
                got = self._source.read()
            if not got[0]:
                return got
            taken_ms = self._source.sample_ms()
            apart_ms = capture_clock.capture_clock_ns() / 1e6 - taken_ms
            if (thrown == KEPT or apart_ms - self._apart_ms <= STALE_NS / 1e6
                    or taken_ms == self._taken_ms or self._taken_ms - taken_ms > STALE_NS / 1e6):
                break
            thrown += 1
        self._first_ms = apart_ms if self.clocks_ms is None else self._first_ms
        self._taken_ms, self._apart_ms, self.clocks_ms = taken_ms, apart_ms, apart_ms - self._first_ms
        return got

    def release(self) -> None:
        try:
            with self._cameras.in_driver(self.link):
                self._source.release()
        finally:
            self._cameras.give_back(self.link)


class Cameras:
    """``open_source``: a backend's (``backend.open_source``); ``plugged`` counts as it does."""

    def __init__(self, open_source, plugged=mf_devices.plugged, why_not=mf_devices.why_not,
                 is_blocked=win_camera.camera_privacy_blocked) -> None:
        self._open_source, self._plugged, self._why_not, self._is_blocked = open_source, plugged, why_not, is_blocked
        self._given = threading.Condition()
        self._held: set = set()
        self._calls: set = set()
        self.hung: frozenset = frozenset()       # threads in a call that does not come back
        self._hung_links: frozenset = frozenset()

    # ── who has which ──────────────────────────────────────────────────────

    def plugged(self) -> list:
        """What is there now; ``OSError`` when Windows does not say."""
        with self.in_driver(""):
            return self._plugged()

    def found(self, link: str, arrived: int) -> mf_devices.Device:
        """The camera of one plugging-in, or ``Unavailable``: that one is over."""
        found = next((device for device in self._look() if (device.link, device.arrived) == (link, arrived)), None)
        if found is None:
            raise Unavailable(ABSENT)
        return found

    def open(self, camera: mf_devices.Device, tower: bool, stopped: threading.Event) -> Camera:
        """``camera``, in the tower's mode or in every other role's; what is under its link by now under another name or since
        another time is another one. ``Unavailable`` or ``Stopped``."""
        self._claim(camera.link, stopped)
        begun = time.monotonic()
        try:
            source = self._opened(camera, tower, stopped)
        except BaseException:
            self.give_back(camera.link)
            raise
        took = time.monotonic() - begun
        _LOGGER.info(f"{threading.current_thread().name} has {camera.name!r} open after {took:.1f} s: {source.mode}")
        return Camera(self, camera, source)

    def _claim(self, link: str, stopped: threading.Event) -> None:
        """Whoever has it gives it back when its call comes back, and is waited for until that counts as hung."""
        with self._given:
            while link in self._held:
                if stopped.is_set():
                    raise Stopped
                if link in self._hung_links:
                    raise Unavailable(HUNG)
                self._given.wait(0.1)
            self._held.add(link)

    def give_back(self, link: str) -> None:
        with self._given:
            self._held.discard(link)
            self._given.notify_all()

    def all_given_back(self, within_s: float) -> bool:
        end = time.monotonic() + within_s
        with self._given:
            while self._held and time.monotonic() < end:
                self._given.wait(0.05)
            return not self._held

    def _opened(self, camera: mf_devices.Device, tower: bool, stopped: threading.Event):
        for _ in range(LOOKS):
            if stopped.is_set():
                raise Stopped
            before = self._look()
            at = next((number for number, device in enumerate(before) if is_the_same(device, camera)), None)
            if at is None:
                raise Unavailable(ABSENT)
            if any(mf_devices.can_be_pulled(device) and not device.arrived for device in before):
                raise Unavailable(UNTIMED)
            source, is_ours = None, False
            try:
                with self.in_driver(camera.link, OPEN_HUNG_S), contextlib.suppress(Exception):       # OpenCV says no more than
                    source = self._open_source(at, tower)                                            # that it did not open
                is_ours = self._look() == before
            finally:
                if source is not None and not is_ours:
                    with self.in_driver(camera.link):
                        source.release()
            if is_ours:
                if source is None:
                    raise Unavailable(self.why_not(camera.link))
                return source
        raise Unavailable(UNSTEADY)

    def _look(self) -> list:
        try:
            return self.plugged()
        except OSError:
            raise Unavailable(UNSTEADY) from None

    def why_not(self, link: str) -> str:
        """Why the camera does not open, asked of Windows itself."""
        code: Optional[int] = None
        with contextlib.suppress(OSError), self.in_driver(link):
            code = self._why_not(link)
        if code == mf_devices.E_ACCESSDENIED or self._is_blocked():
            return PRIVACY
        return ABSENT if code is None else IN_USE

    # ── what hangs ─────────────────────────────────────────────────────────

    @contextlib.contextmanager
    def in_driver(self, link: str, most: Optional[float] = None):
        call = _Call(link, HUNG_S if most is None else most)
        with self._given:
            self._calls.add(call)
        try:
            yield
        finally:
            with self._given:
                self._calls.discard(call)

    def tick(self) -> None:
        """Called once in ``TICK_S``."""
        with self._given:
            for call in self._calls:
                call.seconds += TICK_S
            hung = [call for call in self._calls if call.seconds >= call.most]
            self.hung = frozenset(call.thread for call in hung)
            self._hung_links = frozenset(call.link for call in hung)
            is_slow = any(call.most == OPEN_HUNG_S and call.seconds == SLOW_OPEN_S for call in self._calls)
        if is_slow:
            _LOGGER.info("[INFO] " + texts_de.CAMERA_SLOW_DE)

    def seconds_in(self, thread: Optional[int]) -> float:
        """How long that thread is in a driver by now, 0 for one that is in none."""
        with self._given:
            return max((call.seconds for call in self._calls if call.thread == thread), default=0)


def is_the_same(device: mf_devices.Device, camera: mf_devices.Device) -> bool:
    """One plugging-in; what else a look read of it may have been left out by Windows this time."""
    one, other = ((device.link, device.arrived, mf_devices.model_of(device)) for device in (device, camera))
    return one == other
