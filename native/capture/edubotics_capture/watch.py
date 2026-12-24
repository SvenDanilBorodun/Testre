# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Who looks at what is plugged in (spec C, C4-10b (a)): one thread, once a second for as long as the app runs, so that a
camera that was changed between two lessons is seen as well as one that is changed in the middle of one.

A look asks Windows, and that call can hang. It is this thread's alone: whoever wants to know what is there now asks for the
next look (``look``) and gives up in the end, and the student's choices are judged by the last one (``assign``)."""

from __future__ import annotations

import threading
import time

from edubotics_capture import cameras as _cameras
from edubotics_capture import roles as _roles
from edubotics_runtime.logger import Logger

LOOK_S = 1.0
_LOGGER = Logger("edubotics_capture")


class Watch:
    """``changed(known)`` gets every ``roles.Known``, in the order in which they were found out."""

    def __init__(self, cameras: _cameras.Cameras, roles: _roles.Roles, changed) -> None:
        self._cameras, self._roles, self._changed = cameras, roles, changed
        self._judging = threading.Lock()         # what the rules say, and that it is told; never held while Windows is asked
        self._looked = threading.Condition()
        self._begun = self._done = 0             # looks
        self._devices = None                     # of the last one, None: Windows did not say
        self._wanted = threading.Event()
        self._logged: tuple = ()

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True, name="cam-look").start()

    def _run(self) -> None:
        while True:
            self._wanted.clear()
            with self._looked:
                self._begun += 1
            devices = None
            try:
                devices = self._cameras.plugged()
                self._judge(lambda: self._roles.look(devices, time.monotonic()))
                self._log(devices)
            except Exception as error:   # noqa: BLE001 - the next look is in a second
                _LOGGER.error(f"a look at the cameras failed ({type(error).__name__}: {error})")
            with self._looked:
                self._devices, self._done = devices, self._begun
                self._looked.notify_all()
            self._wanted.wait(LOOK_S)

    def look(self) -> list:
        """What is plugged in, seen after this was called. ``OSError``: Windows did not say, which is not „nothing"."""
        with self._looked:
            this = self._begun + 1
            self._wanted.set()
            if not self._looked.wait_for(lambda: self._done >= this, _cameras.HUNG_S) or self._devices is None:
                raise OSError("Windows does not say which cameras are plugged in")
            return self._devices

    def assign(self, entries: list, chosen=()) -> None:
        """The kit's cameras, judged by the last look."""
        self._judge(lambda: self._roles.assign(entries, None, time.monotonic(), chosen))

    def _judge(self, what) -> None:
        with self._judging:
            for change in what():
                self._changed(change)

    def _log(self, devices: list) -> None:
        seen = tuple(devices)
        if seen != self._logged:
            self._logged = seen
            _LOGGER.info(f"{len(seen)} camera(s) plugged in: " + "; ".join(
                f"{device.name!r} at {device.place or 'no socket'}, serial {device.serial or 'none'}, since {device.arrived}, "
                f"{device.link}" for device in seen))
