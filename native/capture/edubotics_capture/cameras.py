# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The cameras of this PC, each open once at a time (spec C, C4-10 (b), C4-10b (a)).

A preview, the tower's probe and a role ask here for a camera by its link. ``open`` waits until whoever had it has let go of
it, finds its position, opens that, and looks again: only between two equal looks was the position this camera's
(``mf_devices``). Nobody else in the process opens a camera, so none is ever open twice.

**Nothing can end a call that hangs in a driver, but the end of the process.** Every such call is counted here for as long as
it runs (``HUNG_S``, in seconds this process was awake: a PC that sleeps uses none up). The camera then counts as hung, and
who owns the process decides when it can end without taking another camera along (``__main__``).
"""

from __future__ import annotations

import contextlib
import threading
import time
from typing import Optional

from edubotics_capture import mf_devices
from edubotics_capture.today import capture_clock, win_camera

LOOKS = 3                        # a camera that goes and comes during each of three opens has a broken cable
HUNG_S = 30                      # a read of a silent camera takes 10 s (OpenCV's wait), the longest open seen 12 s
CLAIM_S = 12.0                   # whoever has it gives it back within one read
TICK_S = 1.0
SAMPLE_S = 1.0                   # a diagnostic

ABSENT, IN_USE, PRIVACY, UNSTEADY, HUNG = "absent", "in_use", "privacy", "unsteady", "hung"


class Unavailable(Exception):
    """The camera did not open; ``cause`` is one of the words above."""

    def __init__(self, cause: str) -> None:
        super().__init__(cause)
        self.cause = cause


class Stopped(Exception):
    """Nobody wants it any more."""


class _Call:
    """One call into a driver, and how long it has been in there."""

    def __init__(self, link: str) -> None:
        self.link, self.seconds = link, 0


class Camera:
    """An open one, as its source is, until ``release``."""

    def __init__(self, cameras: "Cameras", link: str, source) -> None:
        self._cameras, self.link, self._source = cameras, link, source
        self.mode = source.mode
        self.sample = None                       # (Media Foundation's time in ms, ours in ns) of a picture, a second old at most
        self._sampled = float("-inf")

    def read(self) -> tuple:
        with self._cameras.in_driver(self.link):
            got = self._source.read()
        if got[0] and time.monotonic() - self._sampled >= SAMPLE_S:
            self._sampled = time.monotonic()
            self.sample = self._source.sample_ms(), capture_clock.capture_clock_ns()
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
        self.hung: frozenset = frozenset()       # links with a call that does not come back; "" is Windows' own list

    # ── who has which ──────────────────────────────────────────────────────

    def plugged(self) -> list:
        """What is there now; ``OSError`` when Windows does not say."""
        with self.in_driver(""):
            return self._plugged()

    def open(self, link: str, tower: bool, stopped: threading.Event) -> Camera:
        """The camera ``link``, in the tower's mode or in every other role's. ``Unavailable`` or ``Stopped``."""
        self._claim(link, stopped)
        try:
            source = self._opened(link, tower, stopped)
        except BaseException:
            self.give_back(link)
            raise
        return Camera(self, link, source)

    def _claim(self, link: str, stopped: threading.Event) -> None:
        end = time.monotonic() + CLAIM_S
        with self._given:
            while link in self._held:
                if stopped.is_set():
                    raise Stopped
                if time.monotonic() >= end:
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

    def _opened(self, link: str, tower: bool, stopped: threading.Event):
        for _ in range(LOOKS):
            if stopped.is_set():
                raise Stopped
            before = self._look()
            at = next((number for number, device in enumerate(before) if device.link == link), None)
            if at is None:
                raise Unavailable(ABSENT)
            source = None
            with self.in_driver(link):
                with contextlib.suppress(Exception):         # OpenCV says no more than that it did not open
                    source = self._open_source(at, tower)
            if self._look() == before:
                if source is None:
                    raise Unavailable(self.why_not(link))
                return source
            if source is not None:
                with self.in_driver(link):
                    source.release()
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
    def in_driver(self, link: str):
        call = _Call(link)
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
            self.hung = frozenset(call.link for call in self._calls if call.seconds >= HUNG_S)
