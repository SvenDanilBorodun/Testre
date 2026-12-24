# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The pictures of the roles on their way to the robot tier (spec C, C4-10 (b), C4-10b).

Today's bridge (``camera_bridge.CameraBridge``) with other threads in it. For every role but the tower ``RoleWorker`` reads
and ``Sender`` sends; the tower's ``TowerWorker`` is today's tower worker with its derivation taken off the read thread.

* **A read thread reads, stamps and checks, nothing else** (d). What costs time takes the newest picture of a one-slot
  ``Mailbox``; what it does not get to is missed and counted, instead of Media Foundation's queue of three overflowing
  without a word.
* **A role's camera is a ``Seat``**, never a number: it is asked for by its link at each open, and a camera nobody is sure of
  any more sends nothing from that moment on (``roles``).
* **What a role sends is whole, of its size, and young** (c). A picture older than ``STALE_NS`` would be placed at another moment
  than it was taken (``capture_timeline.ClockMap.MAX_LAG_S``): after a connection that broke, the old one is not sent.
* Nothing goes to a listener that has not proved itself (``ingest_handshake``).
"""

from __future__ import annotations

import functools
import threading
import time
from typing import Optional

from edubotics_capture import cameras as _cameras
from edubotics_capture import picture, texts_de
from edubotics_capture import roles as _roles
from edubotics_capture.today import camera_bridge, capture_clock, constants, scene_split
from edubotics_proc import ingest_handshake
from edubotics_runtime.logger import Logger

# What a derived picture is encoded with: 95 while a recording's video is CRF 23 or better, else 80 (OD-CAM-7; held to
# record_profiles by test_capture_quality_follows_profile.py). A camera's own JPEG is not touched by it.
CAPTURE_JPEG_QUALITY = 95
STALE_NS = 500_000_000
LOOK_S = 1.0                     # how often the plugged cameras, the light and the state are looked at
RETRY_S = 2.0                    # after an open that failed, as today's bridge
CLOSING_S = 0.5                  # between a camera's release and its next open, as today's bridge
REPORT_S = 5.0                   # the state goes to the station at least this often: its frame rates are looked at
SAME_LINE_S = 30.0               # a cable that comes and goes says the same sentence this seldom
DARK_LUMA = 40                   # of 255: an assumption until HC-8 (native/bench/unmeasured.json)
DARK_S = 3.0
OPENING, STREAMING, SILENT, DAMAGED = "opening", "streaming", "silent", "damaged"

SENTENCES_DE = {
    _roles.ABSENT: texts_de.CAPTURE_ABSENT_DE, _roles.LOST: texts_de.CAPTURE_LOST_DE, _roles.UNSURE: texts_de.CAPTURE_REASSIGN_DE,
    _cameras.IN_USE: texts_de.CAPTURE_IN_USE_DE, _cameras.PRIVACY: texts_de.CAPTURE_PRIVACY_DE,
    _cameras.UNSTEADY: texts_de.CAPTURE_UNSTEADY_DE, _cameras.HUNG: texts_de.CAPTURE_HUNG_DE,
    SILENT: texts_de.CAPTURE_SILENT_DE, DAMAGED: texts_de.CAPTURE_DAMAGED_DE}
_LOGGER = Logger("edubotics_capture")


class Mailbox(camera_bridge._Slot):
    """A slot that knows how many pictures its reader did not get to, while it ``is_read``."""

    def __init__(self, is_read=lambda: True) -> None:
        super().__init__()
        self.is_read = is_read
        self.missed = 0
        self._waits = False

    def put(self, item) -> None:
        with self._cond:
            self.missed += self._waits and self.is_read()
            self._waits = True
            super().put(item)

    def wait_new(self, last_seq, timeout):
        with self._cond:
            item, seq = super().wait_new(last_seq, timeout)
            if seq != last_seq:
                self._waits = False
            return item, seq


class Reading:
    """The good pictures of an open camera with their stamps, until it falls silent, ``stopped`` is set or it is
    ``is_wanted`` no longer; ``why`` then says which, "" for the last two.

    Silent is 3 s without a good picture; before the first one 10 s and two failed reads, since Media Foundation starts
    the camera at its first read and one read waits 10 s itself (``camera_bridge``'s own numbers). A picture is good when it
    is whole and of the size the camera was opened in: any other is dropped and counted in ``refused``."""

    def __init__(self, camera, stopped: threading.Event, is_wanted=lambda: True, clock=time.monotonic) -> None:
        self._camera, self._stopped, self._is_wanted, self._clock = camera, stopped, is_wanted, clock
        self.refused = 0
        self.why = ""

    def __iter__(self):
        last, any_yet, failed, refused_since = self._clock(), False, 0, 0
        while not self._stopped.is_set() and self._is_wanted():
            try:
                ok, jpeg, bgr = self._camera.read()
            except Exception as error:   # noqa: BLE001 - a read that raises gave nothing (camera_bridge's K-1)
                _LOGGER.warning(f"a read of a camera raised {type(error).__name__}")
                ok = False
            capture_ns = capture_clock.capture_clock_ns()
            now = self._clock()
            if ok and self._is_good(jpeg):
                last, any_yet, refused_since = now, True, 0
                yield picture.Picture(jpeg, bgr), capture_ns
                continue
            failed += 1
            if ok:
                self.refused += 1
                refused_since += 1
            silent = now - last
            if silent >= camera_bridge._SILENCE_REOPEN_S if any_yet else (
                    silent >= camera_bridge._FIRST_FRAME_REOPEN_S
                    and failed >= camera_bridge._FIRST_FRAME_MIN_FAILED_READS):
                self.why = DAMAGED if refused_since else SILENT
                return
            if not ok:
                self._stopped.wait(camera_bridge._FAILED_READ_WAIT_S)

    def _is_good(self, jpeg: Optional[bytes]) -> bool:
        if jpeg is None:
            return True                          # decoded by Windows: there is no JPEG to judge
        mode = self._camera.mode
        return scene_split.jpeg_complete(jpeg) and scene_split.jpeg_size(jpeg) == (mode.width, mode.height)


class Seat:
    """The camera of one role, wherever it is plugged in, and what there is to say about it."""

    def __init__(self, role: str, tower: bool, cameras: _cameras.Cameras, roles: _roles.Roles, look) -> None:
        self.role, self.tower = role, tower
        self.name_de = texts_de.ROLES_DE["tower" if tower else role]
        self._cameras, self._roles, self._look = cameras, roles, look
        self.camera: Optional[_cameras.Camera] = None            # the last one that opened
        self.state = OPENING
        self.sentence = ""
        self.is_compressed = True

    def is_(self, state: str, sentence: Optional[str] = None) -> None:
        """``sentence``: today's bridge's own, instead of the state's."""
        if state == OPENING:                     # it is said what is wrong until it is not
            return
        self.state = state
        self.sentence = sentence if sentence is not None else SENTENCES_DE.get(state, "").format(role=self.name_de)

    def is_there(self) -> bool:
        """After a look now: a camera that comes back may be another one."""
        self._look()
        return self.was_there()

    def was_there(self) -> bool:
        """At the last look."""
        state, _ = self._roles.of(self.role)
        if state != _roles.HERE:
            self.is_(state)
        return state == _roles.HERE

    def open(self, stopped: threading.Event) -> _cameras.Camera:
        """``cameras.Unavailable`` or ``cameras.Stopped``."""
        state, link = self._roles.of(self.role)
        if state != _roles.HERE:
            raise _cameras.Unavailable(state)
        try:
            camera = self._cameras.open(link, self.tower, stopped)
        except _cameras.Unavailable as why:
            self.is_(why.cause)
            raise
        self.camera, self.is_compressed = camera, camera.mode.passthrough
        _LOGGER.info(f"the camera of {self.role} is open: {camera.mode}")
        return camera

    def has(self, camera: _cameras.Camera) -> bool:
        return self._roles.of(self.role) == (_roles.HERE, camera.link)


class RoleWorker(threading.Thread):
    """Reads the camera of one role that is not the tower's: opened, read until it falls silent, opened again."""

    def __init__(self, cam_id: int, role: str, seat: Seat) -> None:
        super().__init__(name=f"cam-{role}", daemon=True)
        self.cam_id, self.role, self.index = cam_id, role, seat
        self._halt = threading.Event()           # never ``_stop``: camera_bridge._CaptureWorker says why
        self.pictures = Mailbox()
        self.reading: Optional[Reading] = None
        self._refused = 0
        # what CameraBridge.status() reads
        self.fps = self.negotiated_fps = 0.0
        self.last_error_de = self.format_warn_de = ""

    def latest(self):
        return self.pictures.latest()

    def wait_new(self, last_seq, timeout):
        return self.pictures.wait_new(last_seq, timeout)

    def stop(self) -> None:
        self._halt.set()
        self.pictures.wake()

    @property
    def refused(self) -> int:
        return self._refused + (self.reading.refused if self.reading else 0)

    def run(self) -> None:
        seat = self.index
        while not self._halt.is_set():
            try:
                if not seat.is_there():
                    self._halt.wait(LOOK_S)
                    continue
                try:
                    camera = seat.open(self._halt)
                except _cameras.Unavailable:
                    self._halt.wait(RETRY_S)
                    continue
                except _cameras.Stopped:
                    return
                self._read(seat, camera)
            except Exception as error:   # noqa: BLE001 - a role never loses its camera for good
                _LOGGER.error(f"the camera of {self.role} failed ({type(error).__name__}): it is opened again")
                self._halt.wait(RETRY_S)

    def _read(self, seat: Seat, camera: _cameras.Camera) -> None:
        self.reading = Reading(camera, self._halt, lambda: seat.has(camera))
        try:
            for got, capture_ns in self.reading:
                if seat.state != STREAMING:
                    seat.is_(STREAMING)
                self.pictures.put((got, capture_ns))
        finally:
            why, self._refused, self.reading = self.reading.why, self.refused, None
            camera.release()
        if why and seat.is_there():
            seat.is_(why)
        self._halt.wait(CLOSING_S)

    def newest(self) -> Optional[picture.Picture]:
        item, _ = self.pictures.latest()
        return item[0] if item else None


class Verifier(scene_split.CaptureVerifier):
    """The tower's, for a camera whose first picture takes longer than one read, too: a read of a silent camera waits the
    whole 10 s after which today's gives up, so a camera that needs 12 s was opened for ever and never became a tower. The
    rule is ``Reading``'s."""

    def opened(self, now) -> None:
        super().opened(now)
        self._failed = 0

    def frame(self, now, frame) -> bool:
        self._failed += frame is None
        return super().frame(now, frame)

    def tick(self, now) -> None:
        if (self.state == scene_split.STATE_VERIFYING and self.first_frame_at is None
                and self._failed < camera_bridge._FIRST_FRAME_MIN_FAILED_READS):
            return
        super().tick(now)


def new_verifier() -> Verifier:
    return Verifier("windows", CAPTURE_JPEG_QUALITY)


class AsCapture:
    """A camera as today's tower code reads one: one frame, whichever of the two it is."""

    def __init__(self, camera: _cameras.Camera, is_wanted=lambda: True) -> None:
        self._camera, self._is_wanted, self.mode = camera, is_wanted, camera.mode

    def read(self) -> tuple:
        if not self._is_wanted():
            return False, None
        ok, jpeg, bgr = self._camera.read()
        return ok, bgr if jpeg is None else jpeg

    def release(self) -> None:
        self._camera.release()


class TowerWorker(camera_bridge._SceneCaptureWorker):
    """Today's tower worker on a ``Seat``. Its read thread hands a released frame on; the half-size decode, the cut and the
    studio picture are made beside it."""

    def __init__(self, cam_id: int, role: str, seat: Seat, log=None) -> None:
        super().__init__(cam_id, role, seat, log=log, verifier=new_verifier())
        self.pictures = Mailbox()                # what the read thread released: (now, frame, capture_ns)
        self._refused_here = 0
        self._was_away = False
        self._derives = threading.Thread(target=self._derive, name=f"cam-{role}-tower-derive", daemon=True)

    @property
    def refused(self) -> int:
        return self.verifier.dropped + self._refused_here

    def run(self) -> None:
        self._derives.start()
        super().run()

    def stop(self) -> None:
        super().stop()
        self.pictures.wake()

    def _open_when_due(self):
        """A camera that is not there is waited for, second by second, and opened as soon as it is: the back-off is for one
        that is there and does not work."""
        if self.verifier.state == scene_split.STATE_FAULT and not self.index.was_there():
            self._was_away = True
            self._note(self._clock())
            self._halt.wait(LOOK_S)
            return None
        if self._was_away:
            self._was_away = False
            with self._lock:
                self.verifier.retry_at = self._clock()
        return super()._open_when_due()

    def _open_device(self) -> AsCapture:
        self.index.is_there()                    # a look now; what is not there does not open
        camera = self.index.open(self._halt)
        return AsCapture(camera, lambda: self.index.has(camera))

    def _note(self, now) -> None:
        """What the verifier found, once: what ``Seat`` says after it (the camera is gone) stands until the next."""
        before = self._seen_generation
        super()._note(now)
        if self._seen_generation == before:
            return
        state, fault = self.verifier.state, self.verifier.fault
        if state == scene_split.STATE_STREAMING:
            self.index.is_(STREAMING)
        elif state == scene_split.STATE_FAULT and fault != scene_split.FAULT_OPEN_FAILED:
            self.index.is_(fault, self.last_error_de)
        elif state == scene_split.STATE_CLOSED and self.last_error_de:      # its loop ended by an error: it stays off
            self.index.is_(state, self.last_error_de)

    def _hand_over(self, now, frame, capture_ns) -> None:
        self.pictures.put((now, frame, capture_ns))

    def _derive(self) -> None:
        _, seen = self.pictures.latest()
        while not self._halt.is_set():
            item, seq = self.pictures.wait_new(seen, 0.5)
            if seq != seen:
                seen = seq
                now, frame, capture_ns = item
                try:
                    super()._hand_over(now, picture.plain(frame) if isinstance(frame, bytes) else frame, capture_ns)
                except Exception as error:   # noqa: BLE001 - one picture less, never the tower
                    self._refused_here += 1
                    _LOGGER.error(f"a tower picture could not be derived ({type(error).__name__})")

    def _studio_jpeg(self, frame) -> Optional[bytes]:
        jpeg = super()._studio_jpeg(frame)
        if jpeg is None or not picture.is_whole(jpeg, picture.STUDIO_SIZE):
            self._refused_here += 1
            return None
        return jpeg

    def newest(self) -> Optional[picture.Picture]:
        item, _ = self._outside.latest()
        return picture.Picture(None, item[0]) if item else None


class Sender(camera_bridge._SenderWorker):
    """Sends a role's pictures: the camera's own bytes, or the ones derived here."""

    def __init__(self, *given) -> None:
        super().__init__(*given)
        self.sent = self.refused = 0

    def _jpeg(self, item, capture_ns) -> Optional[bytes]:
        jpeg = None
        if capture_clock.capture_clock_ns() - capture_ns <= STALE_NS:
            try:
                jpeg = picture.recorded(item if isinstance(item, picture.Picture) else picture.Picture(None, item),
                                        CAPTURE_JPEG_QUALITY)
            except Exception as error:   # noqa: BLE001 - one picture less, never the role
                _LOGGER.error(f"a picture of {self.worker.role} could not be made ({type(error).__name__})")
        if jpeg is None or not picture.is_whole(jpeg, picture.SIZE):
            self.refused += 1
            return None
        self.sent += 1
        return jpeg


class Light:
    """Whether it is too dark, from one brightness a second."""

    def __init__(self) -> None:
        self.dark = False
        self._since: Optional[float] = None      # it has been the other way since then

    def look(self, brightness: Optional[float], now: float) -> bool:
        if brightness is None or (brightness < DARK_LUMA) == self.dark:
            self._since = None
        elif self._since is None:
            self._since = now
        elif now - self._since >= DARK_S:
            self.dark, self._since = not self.dark, None
        return self.dark


class Bridge(camera_bridge.CameraBridge):
    """The roles of one robot tier. ``changed(change)`` gets each ``roles.Moved`` and ``roles.Unsure``, ``report(cameras)`` the
    state of every camera when it changed and every few seconds, ``log`` the German lines."""

    ROLE_WORKER, SCENE_WORKER, SENDER = RoleWorker, TowerWorker, Sender

    def __init__(self, port: int, preamble: str, chosen: list, profile: str, cameras: _cameras.Cameras, roles: _roles.Roles,
                 changed, report, log, clock=time.monotonic) -> None:
        self._cameras, self._roles, self._clock = cameras, roles, clock
        self._changed, self._report, self._say = changed, report, log
        self._looking = threading.Lock()         # one look after the other, or an old list would come after a new one
        self._tell(roles.assign(chosen, self._plugged(), clock()))
        tower = scene_split.normalise_profile(profile) == scene_split.PROFILE_TOWER
        self.seats = {one["role"]: Seat(one["role"], tower and one["role"] == "scene", cameras, roles, self.look)
                      for one in chosen if one["role"] in constants.CAMERA_BRIDGE_ROLES}
        super().__init__(self.seats, host="127.0.0.1", port=port, scene_profile=profile, log=log)
        greet = functools.partial(ingest_handshake.greet, preamble=preamble)
        for sender in (*self._senders, *self._tower_senders):
            sender.greet = greet
        for worker, sender in zip(self.workers, self._senders):
            if not worker.index.tower:           # the tower's are taken by its derivation, connected or not
                worker.pictures.is_read = functools.partial(getattr, sender, "connected")
        self._lights = {role: Light() for role in self.seats}
        self._watches = threading.Thread(target=self._watch, name="cam-watch", daemon=True)

    def start(self) -> None:
        super().start()
        self._watches.start()

    def _plugged(self) -> list:
        try:
            return self._cameras.plugged()
        except OSError as error:
            _LOGGER.error(f"Windows did not list the cameras ({error})")
            return list(self._roles._last.values())

    def look(self) -> None:
        """What is plugged in now."""
        with self._looking:
            changes = self._roles.look(self._plugged(), self._clock())
        self._tell(changes)

    def _tell(self, changes: list) -> None:
        for change in changes:
            name_de = texts_de.ROLES_DE[change.role]
            if isinstance(change, _roles.Moved):
                self._say("[WARNUNG] " + texts_de.CAPTURE_REBOUND_DE.format(role=name_de))
            self._changed(change)

    # ── once a second ──────────────────────────────────────────────────────

    def _watch(self) -> None:
        said: dict = {}                          # (role, sentence): when
        told: dict = {}                          # role: the last sentence
        sent = {role: 0 for role in self.seats}
        last, before, reported = self._clock(), None, float("-inf")
        while not self._stop.wait(LOOK_S):
            try:
                self.look()
                now = self._clock()
                hung = self._cameras.hung
                states = []
                for worker, sender in zip(self.workers, self._senders):
                    seat = worker.index
                    if self._roles.of(worker.role)[1] in hung:
                        seat.is_(_cameras.HUNG)
                    fps = (sender.sent - sent[worker.role]) / max(now - last, 0.001)
                    sent[worker.role] = sender.sent
                    dark = self._lights[worker.role].look(
                        picture.brightness(worker.newest()) if seat.state == STREAMING and fps and worker.newest() else None, now)
                    states.append(self._state_of(seat, worker, sender, fps, dark))
                    self._note(seat, states[-1], told, said, now)
                last = now
                key = [(state["role"], state["state"], state["message"], state["dark"]) for state in states]
                if key != before or now - reported >= REPORT_S:
                    self._report(states)
                    before, reported = key, now
            except Exception as error:   # noqa: BLE001 - the watch tells of the others' faults and has none of its own
                _LOGGER.error(f"the watch over the cameras failed ({type(error).__name__}: {error})")

    @staticmethod
    def _state_of(seat: Seat, worker, sender: Sender, fps: float, dark: bool) -> dict:
        warning = ""
        if seat.state == STREAMING:
            warning = (texts_de.CAPTURE_TOO_DARK_DE if dark else "" if seat.is_compressed
                       else texts_de.CAPTURE_UNCOMPRESSED_DE).format(role=seat.name_de)
        return {"role": seat.role, "state": seat.state, "message": seat.sentence or warning, "fps": round(fps, 1),
                "dropped": worker.refused + sender.refused + worker.pictures.missed, "dark": dark}

    def _note(self, seat: Seat, state: dict, told: dict, said: dict, now: float) -> None:
        """A new sentence goes into the Protokoll, and that a camera is back. Into the log: the rate, and how Media
        Foundation's clock runs beside ours (e), which nobody is sent."""
        sentence, before = state["message"], told.get(seat.role, "")
        told[seat.role] = sentence
        line = "[WARNUNG] " + sentence if sentence else "[INFO] " + texts_de.CAPTURE_BACK_DE.format(role=seat.name_de)
        if sentence != before and now - said.get((seat.role, line), float("-inf")) >= SAME_LINE_S:
            said[seat.role, line] = now
            self._say(line)
        if seat.state == STREAMING and seat.camera is not None and seat.camera.sample is not None:
            _LOGGER.info("{}: {} pictures a second, {} dropped; Media Foundation's time {:.1f} ms, ours {} ns".format(
                seat.role, state["fps"], state["dropped"], *seat.camera.sample))
