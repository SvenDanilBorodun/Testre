# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the station asks of the capture process (spec C, C4-10; Appendix 4 B1.2, B1.3).

============== =========================================== ===============================================================
hears          with                                        does
============== =========================================== ===============================================================
``scan``       nothing                                     ``scan_result {cameras: [{path, name}]}``; opens none
``probe``      ``device``                                  the tower's probe, ``probe_result {reason_de, log_de, stopped}``
``preview_start`` ``number``, ``device``                   that camera's pictures on the pictures' pipe, until
``preview_stop``  ``number``                               this, or the camera's end
``bridge_start``  ``ingest_port``, ``preamble``, ``roles``, the pictures of the roles to that robot tier, in the place of an
                  ``profile``                              earlier bridge
``bridge_stop``   nothing                                  the end of them
============== =========================================== ===============================================================

Besides, unasked: ``state {opens, ok, code, message, cameras}`` when it changed and every few seconds while a bridge runs
(``opens``: false when this process can open no camera on this PC; ``ok``: false when one of the roles' delivers nothing),
``working`` at every step of a question that takes long (a probe is up to a minute: a silent camera's read alone is 10 s, and
what the station waits for is a sign of life, not the end), ``camera_moved {role, was, path, name}`` and ``camera_unsure
{role, was}`` (``roles``: the kit is the station's to write).

**Nothing here waits for a camera.** One question at a time has a thread of its own; previews and bridges are told to end and
their cameras are given back whenever their reads return (``cameras``): the next one to want a camera waits for exactly that
one. The robot's environment comes first: a bridge ends every preview and a probe that is under way; a probe ends the
previews and starts them again.
"""

from __future__ import annotations

import threading
import time
from typing import Optional

from edubotics_capture import bridge, mf_devices, texts_de
from edubotics_capture import cameras as _cameras
from edubotics_capture import roles as _roles
from edubotics_capture.previews import Previews
from edubotics_capture.today import camera_bridge
from edubotics_runtime.logger import Logger

SIGN_S = 1.0                     # „working“ at most this often
_LOGGER = Logger("edubotics_capture")
_WHY_NOT_DE = {_cameras.ABSENT: texts_de.CAPTURE_ABSENT_DE, _cameras.IN_USE: texts_de.CAPTURE_IN_USE_DE,
               _cameras.PRIVACY: texts_de.CAPTURE_PRIVACY_DE, _cameras.UNSTEADY: texts_de.CAPTURE_UNSTEADY_DE,
               _cameras.HUNG: texts_de.CAPTURE_HUNG_DE}


class _Cancelled(Exception):
    pass


class Operations:
    """``send(event, **fields)`` tells the station; ``verdict`` is ``opencv.check``'s."""

    def __init__(self, send, cameras: _cameras.Cameras, pictures, verdict) -> None:
        self._send, self._cameras, self._verdict = send, cameras, verdict
        self._roles = _roles.Roles()
        self.previews = Previews(cameras, pictures)
        self._bridge: Optional[bridge.Bridge] = None
        self._lock = threading.Lock()                         # the bridge that runs, and what is said of it
        self._cancel_probe = threading.Event()
        self._does = {"scan": self._scan, "probe": self._probe, "preview_start": self._preview_start,
                      "preview_stop": self.previews.stop, "bridge_start": self._bridge_start,
                      "bridge_stop": self._bridge_stop}
        self.tell_state()

    def do(self, event: dict) -> None:
        """One event of the station, on the thread that reads them. A fault costs that event."""
        given = dict(event)
        name = given.pop("event", None)
        try:
            if name not in self._does:
                raise ValueError("no event of this process")
            self._does[name](**given)
        except Exception as error:   # noqa: BLE001 - never quoted: ``bridge_start`` carries the preamble
            _LOGGER.error(f"the event {str(name)[:40]!r} failed ({type(error).__name__})")

    # ── what there is ──────────────────────────────────────────────────────

    def tell_state(self, cameras: Optional[list] = None) -> None:
        """The first sentence that says what is wrong is the state's; without one a warning is."""
        code, message = self._verdict.code, self._verdict.message
        wrong = [one for one in cameras or () if one["message"] and one["state"] != bridge.STREAMING]
        warned = [one for one in cameras or () if one["message"]]
        if not code and (wrong or warned):
            code, message = ((wrong or warned)[0][key] for key in ("state", "message"))
        self._send("state", opens=not self._verdict.code, ok=not self._verdict.code and not wrong, code=code, message=message,
                   cameras=cameras or [])

    def _scan(self) -> None:
        devices = [] if self._verdict.code else self._cameras.plugged()
        self._send("scan_result", cameras=[{"path": device.link, "name": mf_devices.title(device)} for device in devices])

    # ── the tower's probe ──────────────────────────────────────────────────

    def _probe(self, device: str) -> None:
        self._cancel_probe = cancelled = threading.Event()
        if self._bridge is not None:             # the lesson has the cameras
            cancelled.set()
        threading.Thread(target=self._try_the_tower, args=(device, cancelled), daemon=True, name="tower-probe").start()

    def _try_the_tower(self, device: str, cancelled: threading.Event) -> None:
        """Release 2.41.2's probe, in its own words, on the camera's link instead of a number."""
        lines: list = []
        signed, cause = 0.0, _cameras.IN_USE

        def alive(*_) -> None:
            nonlocal signed
            if cancelled.is_set():
                raise _Cancelled
            if time.monotonic() - signed >= SIGN_S:
                signed = time.monotonic()
                self._send("working")

        def clock() -> float:
            alive()
            return time.monotonic()

        def sleep(seconds: float) -> None:
            alive()
            cancelled.wait(seconds)

        def open_device(_) -> bridge.AsCapture:
            nonlocal cause
            alive()
            try:
                return bridge.AsCapture(self._cameras.open(device, True, cancelled))
            except _cameras.Unavailable as why:
                cause = why.cause
                raise
        self.previews.pause()
        self._say("[INFO] " + texts_de.PROBE_STARTED_DE)
        try:
            alive()
            reason = self._verdict.message or camera_bridge.probe_scene_camera(
                0, clock=clock, log=lines.append, sleep=sleep, open_device=open_device, new_verifier=bridge.new_verifier)
            if cancelled.is_set():
                raise _Cancelled
            if reason.startswith(camera_bridge.SCENE_OPEN_FAILED_DE):          # it names two causes; Windows knows which
                reason = f"{_WHY_NOT_DE[cause].format(role=texts_de.ROLES_DE['tower'])} {camera_bridge._NOT_ACTIVATED_DE}"
        except _Cancelled:
            reason = texts_de.PROBE_STOPPED_DE
        except Exception as error:   # noqa: BLE001 - what the setup window said of a probe that raised
            _LOGGER.error(f"the tower's probe failed ({type(error).__name__})")
            reason = camera_bridge.SCENE_PROBE_FAILED_DE
        with self._lock:
            (self.previews.stop if cancelled.is_set() or self._bridge is not None else self.previews.resume)()
        self._send("probe_result", reason_de=reason, log_de="\n".join(lines), stopped=reason == texts_de.PROBE_STOPPED_DE)

    # ── previews ───────────────────────────────────────────────────────────

    def _preview_start(self, number: int, device: str) -> None:
        with self._lock:
            if self._verdict.code or self._bridge is not None:
                self.previews.refuse(number)
            else:
                self.previews.start(number, device)

    # ── the bridge ─────────────────────────────────────────────────────────

    def _bridge_start(self, ingest_port: int, preamble: str, roles: list, profile: str) -> None:
        if type(ingest_port) is not int or not 1 <= ingest_port <= 65535:
            raise ValueError("no port")                      # CameraBridge would take its own default for a falsy one
        self._cancel_probe.set()
        self.previews.stop()
        self._bridge_stop()
        if self._verdict.code:
            return
        with self._lock:
            this: Optional[bridge.Bridge] = None

            def report(cameras: list) -> None:
                with self._lock:
                    if self._bridge is this:
                        self.tell_state(cameras)
            this = self._bridge = bridge.Bridge(ingest_port, preamble, roles, profile, self._cameras, self._roles,
                                                self._changed, report, self._say)
        this.start()

    def _bridge_stop(self) -> None:
        with self._lock:
            old, self._bridge = self._bridge, None
        if old is not None:
            self.end_bridge(old)
            self.tell_state()

    @staticmethod
    def end_bridge(old: bridge.Bridge) -> threading.Thread:
        """Told to end now; its threads are waited for beside this one, a read may take its time."""
        old._stop.set()
        ending = threading.Thread(target=old.stop, daemon=True, name="bridge-end")
        ending.start()
        return ending

    def _changed(self, change) -> None:
        self._send("camera_moved" if isinstance(change, _roles.Moved) else "camera_unsure", **change._asdict())

    @staticmethod
    def _say(line: str) -> None:
        """A German line for the Protokoll. Today's bridge says some without a marker."""
        _LOGGER.info(line if line.startswith("[") else "[INFO] " + line)

    # ── the end, and what hangs ────────────────────────────────────────────

    def leave(self, within_s: float) -> None:
        """Every camera is given back, those that hang excepted."""
        self._cancel_probe.set()
        self.previews.stop()
        self._bridge_stop()
        self._cameras.all_given_back(within_s)

    def is_worth_ending(self) -> bool:
        """A call hangs in a driver and no other camera delivers: only another process gets that one back. One that hangs
        beside a camera that works waits for the end of the lesson."""
        if not self._cameras.hung:
            return False
        with self._lock:
            running = self._bridge
        return running is None or not any(
            seat.state == bridge.STREAMING for seat in running.seats.values())
