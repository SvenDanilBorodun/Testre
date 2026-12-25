# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the station asks of the capture process (spec C, C4-10; Appendix 4 B1.2, B1.3).

============== =========================================== ===============================================================
hears          with                                        does
============== =========================================== ===============================================================
``roles``      ``roles``, ``used``, ``profile``,           knows the kit from now on: every entry, and the roles a lesson would
               ``chosen``                                  use; ``chosen``: the entries a student picked just now
``scan``       nothing                                     ``scan_result {cameras: [{path, name, arrived, sure}], message}``;
                                                           opens none
``probe``      ``device``, ``arrived``                     the tower's probe, ``probe_result {reason_de, log_de, stopped}``
``preview_start`` ``number``, ``device``, ``arrived``      that camera's pictures on the pictures' pipe, until
``preview_stop``  ``number``                               this, or the camera's end
``bridge_start``  ``ingest_port``, ``preamble``, ``roles``, the pictures of the ``used`` roles to that robot tier, in the
                  ``used``, ``profile``                    place of an earlier bridge
``bridge_stop``   nothing                                  the end of them
============== =========================================== ===============================================================

Besides, unasked: ``state {opens, ok, code, message, cameras}`` when it changed and every few seconds while a bridge runs
(``opens``: false when this process can open no camera on this PC; ``ok``: false when one of the roles' delivers nothing, or
nobody can say which camera it is); ``working`` once a second while a question is worked at and does not hang: what the
station waits for is a sign of life, not the end; ``camera_is {role, was, path, name, arrived, sure}``, what the kit's entry
should say from now on (``roles.Known``: the kit is the station's to write).

**The thread that hears asks Windows nothing and waits for no camera.** Each question has a thread of its own; previews and
bridges are told to end and their cameras are given back whenever their reads return (``cameras``): the next one to want a
camera waits for exactly that one. The robot's environment comes first: a bridge ends every preview and a probe that is under
way; a probe ends the previews and starts them again.
"""

from __future__ import annotations

import threading
import time
from typing import Optional

from edubotics_capture import bridge, texts_de, watch
from edubotics_capture import cameras as _cameras
from edubotics_capture import roles as _roles
from edubotics_capture.previews import Previews
from edubotics_capture.today import camera_bridge, scene_split
from edubotics_runtime.logger import Logger

SIGN_S = 1.0
_LOGGER = Logger("edubotics_capture")
_CAN_WAIT_DE = (texts_de.CAPTURE_SLOW_DE, texts_de.CAPTURE_UNCOMPRESSED_DE, texts_de.CAPTURE_REBOUND_DE)
_WHY_NOT_DE = {_cameras.ABSENT: texts_de.CAPTURE_ABSENT_DE, _cameras.IN_USE: texts_de.CAPTURE_IN_USE_DE,
               _cameras.PRIVACY: texts_de.CAPTURE_PRIVACY_DE, _cameras.UNSTEADY: texts_de.CAPTURE_UNSTEADY_DE,
               _cameras.UNTIMED: texts_de.CAPTURE_UNTIMED_DE, _cameras.HUNG: texts_de.CAPTURE_HUNG_DE}


def _not_opened_de(cause: str) -> str:
    return f"{_WHY_NOT_DE[cause].format(role=texts_de.ROLES_DE['tower'])} {camera_bridge._NOT_ACTIVATED_DE}"


class _Cancelled(Exception):
    pass


class Operations:
    """``send(event, **fields)`` tells the station; ``verdict`` is ``opencv.check``'s."""

    def __init__(self, send, cameras: _cameras.Cameras, pictures, verdict) -> None:
        self._send, self._cameras, self._verdict = send, cameras, verdict
        self._roles = _roles.Roles()
        self._watch = watch.Watch(cameras, self._roles, self._changed)
        self._used: list = []
        self._tower = False
        self.previews = Previews(cameras, pictures)
        self._bridge: Optional[bridge.Bridge] = None
        self._lock = threading.Lock()                         # which bridge runs; never held around a call that can take long
        self._cancel_probe = threading.Event()
        self._does = {"roles": self._know, "scan": self._scan, "probe": self._probe, "preview_start": self._preview_start,
                      "preview_stop": self.previews.stop, "bridge_start": self._bridge_start,
                      "bridge_stop": self._bridge_stop}
        self.tell_state()
        if not verdict.code:
            self._watch.start()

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
        """The state's sentence is of what is wrong, or else a warning, and of all cameras first the one somebody can do something
        about: the page has room for one."""
        code, message = self._verdict.code, self._verdict.message
        if cameras is None:                      # no lesson: what the next one would lack
            cameras = [{"role": role, "state": _roles.UNSURE,
                        "message": texts_de.CAPTURE_CHOOSE_DE.format(role=self._name_of(role))}
                       for role in self._roles.doubts() if role in self._used]
        wrong = [one for one in cameras if one["message"] and one["state"] != bridge.STREAMING]
        warned = [one for one in cameras if one["message"]]
        if not code and (wrong or warned):
            code, message = (min(wrong or warned, key=self._can_wait)[key] for key in ("state", "message"))
        self._send("state", opens=not self._verdict.code, ok=not self._verdict.code and not wrong, code=code, message=message,
                   cameras=cameras)

    def _can_wait(self, camera: dict) -> int:
        """0 for a sentence that asks for something now."""
        waits = [sentence.format(role=self._name_of(camera["role"])) for sentence in _CAN_WAIT_DE]
        return waits.index(camera["message"]) + 1 if camera["message"] in waits else 0

    def _name_of(self, role: str) -> str:
        return texts_de.ROLES_DE["tower" if self._tower and role == "scene" else role]

    def _know(self, roles: list, used: list, profile: str, chosen=()) -> None:
        """Beside a lesson the cameras alone: what it uses was settled at its start."""
        if self._bridge is None:
            self._used, self._tower = used, scene_split.normalise_profile(profile) == scene_split.PROFILE_TOWER
        self._watch.assign(roles, chosen)
        if self._bridge is None:
            self.tell_state()

    def _changed(self, known: _roles.Known) -> None:
        """The kit's entry is not so any more."""
        self._send("camera_is", **known._asdict())
        name = self._name_of(known.role)
        if known.sure == _roles.NOBODY and known.role in self._used and self._bridge is None:
            self._say("[WARNUNG] " + texts_de.CAPTURE_CHOOSE_DE.format(role=name))
            self.tell_state()
        elif known.path != known.was[0] and known.role in self._used:
            self._say("[WARNUNG] " + texts_de.CAPTURE_REBOUND_DE.format(role=name))
            if (running := self._bridge) is not None:
                seat = running.seats[known.role]
                seat.first_path = seat.first_path or known.was[0]
                seat.has_moved = known.path != seat.first_path

    def _work(self, name: str, question) -> None:
        """One question of the station, on a thread of its own, with a sign of life as long as that one does not hang."""
        done = threading.Event()

        def work() -> None:
            try:
                question()
            finally:
                done.set()

        def sign() -> None:
            while not done.wait(SIGN_S):
                if worker.ident not in self._cameras.hung:
                    self._send("working")
        worker = threading.Thread(target=work, daemon=True, name=f"{name}-work")
        worker.start()
        threading.Thread(target=sign, daemon=True, name=f"{name}-sign").start()

    def _scan(self) -> None:
        def look() -> None:
            cameras, message = [], self._verdict.message
            if not message:
                try:
                    cameras = self._roles.choices(self._watch.look())
                except Exception as error:   # noqa: BLE001 - „none" would be another answer
                    _LOGGER.error(f"Windows did not list the cameras ({type(error).__name__}: {error})")
                    message = texts_de.CAMERAS_UNLISTED_DE
            self._send("scan_result", cameras=cameras, message=message)
        self._work("scan", look)

    # ── the tower's probe ──────────────────────────────────────────────────

    def _probe(self, device: str, arrived: int) -> None:
        self._cancel_probe = cancelled = threading.Event()
        if self._bridge is not None:             # the lesson has the cameras
            cancelled.set()
        self._work("tower-probe", lambda: self._try_the_tower(device, arrived, cancelled))

    def _try_the_tower(self, device: str, arrived: int, cancelled: threading.Event) -> None:
        """Release 2.41.2's probe, in its own words, on one plugging-in of a camera instead of a number."""
        lines: list = []
        cause = _cameras.IN_USE

        def clock() -> float:
            if cancelled.is_set() or cause == _cameras.HUNG:                     # another try would wait for the same one
                raise _Cancelled
            return time.monotonic()

        def open_device(_) -> bridge.AsCapture:
            nonlocal cause
            clock()
            try:
                return bridge.AsCapture(self._cameras.open(self._cameras.found(device, arrived), True, cancelled))
            except _cameras.Unavailable as why:
                cause = why.cause
                raise
        self.previews.pause()
        self._say("[INFO] " + texts_de.PROBE_STARTED_DE)
        try:
            clock()
            reason = self._verdict.message or camera_bridge.probe_scene_camera(
                0, clock=clock, log=lines.append, sleep=lambda seconds: (clock(), cancelled.wait(seconds)),
                open_device=open_device, new_verifier=bridge.new_verifier)
            clock()
            if reason.startswith(camera_bridge.SCENE_OPEN_FAILED_DE):          # it names two causes; Windows knows which
                reason = _not_opened_de(cause)
        except _Cancelled:
            reason = texts_de.PROBE_STOPPED_DE if cancelled.is_set() else _not_opened_de(cause)
        except Exception as error:   # noqa: BLE001 - what the setup window said of a probe that raised
            _LOGGER.error(f"the tower's probe failed ({type(error).__name__})")
            reason = camera_bridge.SCENE_PROBE_FAILED_DE
        with self._lock:
            (self.previews.stop if cancelled.is_set() or self._bridge is not None else self.previews.resume)()
        self._send("probe_result", reason_de=reason, log_de="\n".join(lines), stopped=reason == texts_de.PROBE_STOPPED_DE)

    # ── previews ───────────────────────────────────────────────────────────

    def _preview_start(self, number: int, device: str, arrived: int) -> None:
        with self._lock:
            if self._verdict.code or self._bridge is not None:
                self.previews.refuse(number)
            else:
                self.previews.start(number, device, arrived)

    # ── the bridge ─────────────────────────────────────────────────────────

    def _bridge_start(self, ingest_port: int, preamble: str, roles: list, used: list, profile: str) -> None:
        if type(ingest_port) is not int or not 1 <= ingest_port <= 65535:
            raise ValueError("no port")                      # CameraBridge would take its own default for a falsy one
        self._cancel_probe.set()
        self.previews.stop()
        self._bridge_stop()
        if self._verdict.code:
            return
        self._know(roles, used, profile)
        this: Optional[bridge.Bridge] = None

        def report(cameras: list) -> None:
            if self._bridge is this:
                self.tell_state(cameras)
        this = bridge.Bridge(ingest_port, preamble, used, profile, self._cameras, self._roles, self._watch.look, report,
                             self._say)
        with self._lock:
            self._bridge = this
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
        """A call hangs in a driver: only another process gets that camera back. Beside one that works, or that may
        (``bridge.Seat``), it waits for the end of the lesson. Nothing here waits for anybody."""
        running = self._bridge
        return bool(self._cameras.hung) and (running is None or not running.has_a_camera())
