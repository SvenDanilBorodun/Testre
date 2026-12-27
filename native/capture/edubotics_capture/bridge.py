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
* **A role's camera is a ``Seat``**, never a number: it is asked for at each open, and a camera nobody is sure of any more
  sends nothing from that moment on (``roles``).
* **How a camera is, is judged by the pictures it gives** (``Bridge._judge``), whatever its thread said last: a thread that
  hangs says nothing any more. The judge asks nobody who could hang.
* **What a role sends is whole, of its size, and young** (c). A picture older than ``STALE_NS`` would be placed at another moment
  than it was taken (``capture_timeline.ClockMap.MAX_LAG_S``): after a connection that broke, the old one is not sent.
* **A robot tier that stands still for a moment misses no picture** (C5-01): ``KEPT_BYTES`` of them wait in the socket, each
  with its time, and the recorder waits for them (``physical_ai_server/communication/patience.py``). A role keeps only its
  newest one, so what does not fit there is a hole in a take.
* Nothing goes to a listener that has not proved itself (``ingest_handshake``).
"""

from __future__ import annotations

import collections
import contextlib
import functools
import socket
import threading
import time
from typing import Optional

from edubotics_capture import cameras as _cameras
from edubotics_capture import picture, texts_de, watch
from edubotics_capture import roles as _roles
from edubotics_capture.today import camera_bridge, capture_clock, constants, scene_split
from edubotics_proc import ingest_handshake
from edubotics_runtime.logger import Logger

# What a derived picture is encoded with: 95 while a recording's video is CRF 23 or better, else 80 (OD-CAM-7; held to
# record_profiles by test_capture_quality_follows_profile.py). A camera's own JPEG is not touched by it.
CAPTURE_JPEG_QUALITY = 95
KEPT_BYTES = 6_000_000           # of a role's pictures the socket takes while nobody reads: a second of 200 kB each (Linux: its wmem_max)
STALE_NS = _cameras.STALE_NS
JUDGE_S = 1.0
PROVES_PAUSE_S = 1.0             # between two of the tower's first pictures the PC stood still, once; what does it again is too slow
DELIVERS_S = 5.0                 # a camera whose last good picture is older gives none; after 3 s it is opened again
TRIED_S = 30.0                   # without pictures that flow: so long one more try is begun that is waited for
TRIES = 2                        # and so many of a lesson are waited for whatever they take: a camera may need the second
OPENS_S = 3.0                    # a camera of a lesson that has not given its first picture by then is said to be opening
RETRY_S = 2.0                    # after an open that failed, as today's bridge
CLOSING_S = 0.5                  # between a camera's release and its next open, as today's bridge
REPORT_S = 5.0                   # the state goes to the station at least this often: its frame rates are looked at
SAME_LINE_S = 30.0               # a cable that comes and goes says the same sentence this seldom
DARK_LUMA = 40                   # of 255: an assumption until HC-8 (native/bench/unmeasured.json)
DARK_S = 3.0
OPENING, STREAMING, SILENT, DAMAGED, UNSENT = "opening", "streaming", "silent", "damaged", "unsent"

SENTENCES_DE = {
    _roles.ABSENT: texts_de.CAPTURE_ABSENT_DE, _roles.LOST: texts_de.CAPTURE_LOST_DE, _roles.UNSURE: texts_de.CAPTURE_REASSIGN_DE,
    _cameras.IN_USE: texts_de.CAPTURE_IN_USE_DE, _cameras.PRIVACY: texts_de.CAPTURE_PRIVACY_DE,
    _cameras.UNSTEADY: texts_de.CAPTURE_UNSTEADY_DE, _cameras.UNTIMED: texts_de.CAPTURE_UNTIMED_DE, _cameras.HUNG: texts_de.CAPTURE_HUNG_DE,
    SILENT: texts_de.CAPTURE_SILENT_DE, DAMAGED: texts_de.CAPTURE_DAMAGED_DE, OPENING: texts_de.CAPTURE_SLOW_DE,
    UNSENT: texts_de.CAPTURE_UNSENT_DE}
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


class Refusals:
    """How many pictures were refused. A reason goes into the log when it is met first: a camera of which every picture is
    refused is „damaged“ to the student, and whoever helps has to know by what."""

    def __init__(self) -> None:
        self.count = 0
        self._said: set = set()

    def add(self, fault: str) -> None:
        self.count += 1
        if fault not in self._said:
            self._said.add(fault)
            _LOGGER.warning(f"{threading.current_thread().name} refuses a picture: {fault}")


class Reading:
    """The good pictures of an open camera with their stamps, until it falls silent, ``stopped`` is set or it is
    ``is_wanted`` no longer; ``why`` then says which, "" for the last two.

    Silent is 3 s without a good picture; before the first one 10 s and two failed reads, since Media Foundation starts
    the camera at its first read and one read waits 10 s itself (``camera_bridge``'s own numbers). A picture is good when it
    is whole and of the size the camera was opened in: any other is dropped and counted in ``refused``."""

    def __init__(self, camera, stopped: threading.Event, is_wanted=lambda: True, clock=time.monotonic) -> None:
        self._camera, self._stopped, self._is_wanted, self._clock = camera, stopped, is_wanted, clock
        self._refusals = Refusals()
        self.why = ""

    @property
    def refused(self) -> int:
        return self._refusals.count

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
            fault = self._fault(jpeg) if ok else ""
            if ok and not fault:
                last, any_yet, refused_since = now, True, 0
                yield picture.Picture(jpeg, bgr), capture_ns
                continue
            failed += 1
            if ok:
                self._refusals.add(fault)
                refused_since += 1
            silent = now - last
            if silent >= camera_bridge._SILENCE_REOPEN_S if any_yet else (
                    silent >= camera_bridge._FIRST_FRAME_REOPEN_S
                    and failed >= camera_bridge._FIRST_FRAME_MIN_FAILED_READS):
                self.why = DAMAGED if refused_since else SILENT
                return
            if not ok:
                self._stopped.wait(camera_bridge._FAILED_READ_WAIT_S)

    def _fault(self, jpeg: Optional[bytes]) -> str:
        if jpeg is None:
            return ""                            # decoded by Windows: there is no JPEG to judge
        mode = self._camera.mode
        return picture.fault(jpeg, (mode.width, mode.height))


class Seat:
    """The camera of one role, wherever it is plugged in, and what its thread said of it last.

    ``may_work``: pictures have flowed in the last ``TRIED_S``, or a try to get some that was begun in that time is not over: it
    is waited for to its end, since an open takes up to a minute, the first read some seconds, and a tower's first pictures are
    only looked at. The first ``TRIES`` of a lesson are always waited for, and so is the next of them: whoever needs the second
    needs it in every process anew, and one too many ends by itself. The first begins the time; its worker may have waited for
    Windows' list before it. Pictures flow once they have come for ``DELIVERS_S`` without a pause that their reader would call a
    silence; one picture is none that flows, and neither it nor a plug that went and came begins the time or the count anew.
    Never for one that has been out for ``DELIVERS_S``."""

    def __init__(self, role: str, tower: bool, cameras: _cameras.Cameras, roles: _roles.Roles, look) -> None:
        self.role, self.tower = role, tower
        self.name_de = texts_de.ROLES_DE["tower" if tower else role]
        self._cameras, self._roles, self._look = cameras, roles, look
        self.camera: Optional[_cameras.Camera] = None            # the last one that opened
        self.is_opening = False
        self.state = OPENING
        self.sentence = ""
        self.is_compressed = True
        self._flowed_at: Optional[float] = None  # when pictures last flowed, or the first try to get some began
        self._tries = 0                          # to get pictures, in this lesson
        self._has_given: Optional[bool] = None   # the one that is on: any picture yet; ``None`` between two
        self._is_waited_for = False              # it, or the next one
        self._out_since: Optional[float] = None
        self.good_at = float("-inf")             # when the last good picture came
        self.flows_since = float("-inf")         # and since when they come without a pause
        self.first_path = ""                     # where it was when it moved for the first time in this lesson
        self.has_moved = False                   # and it is not there now

    def is_(self, state: str, sentence: Optional[str] = None) -> None:
        """``sentence``: today's bridge's own, instead of the state's."""
        self.state = state
        self.sentence = sentence if sentence is not None else self.says(state)

    def says(self, state: str) -> str:
        return SENTENCES_DE.get(state, "").format(role=self.name_de)

    def is_there(self) -> bool:
        """After a look now: a camera that comes back may be another one."""
        with contextlib.suppress(OSError):       # Windows did not say: what was there before stands
            self._look()
        return self.was_there()

    def was_there(self) -> bool:
        """At the last look."""
        state, _ = self._roles.camera(self.role)
        if state == _roles.HERE:
            self._out_since = None
            return True
        self.is_(state)
        self._out_since = time.monotonic() if self._out_since is None else self._out_since
        self._is_over()
        return False

    @property
    def may_work(self) -> bool:
        out = self._out_since                    # its worker may find the camera again meanwhile
        return (out is None or time.monotonic() - out < DELIVERS_S) and (self._is_waited_for or self._has_time())

    def _has_time(self) -> bool:
        return self._flowed_at is None or time.monotonic() - self._flowed_at < TRIED_S

    def open(self, stopped: threading.Event) -> _cameras.Camera:
        """``cameras.Unavailable`` or ``cameras.Stopped``."""
        state, device = self._roles.camera(self.role)
        if state != _roles.HERE:
            raise _cameras.Unavailable(state)
        self._begins()
        self.is_opening = True
        try:
            camera = self._cameras.open(device, self.tower, stopped)
        except BaseException as why:
            self.is_given_up()
            if isinstance(why, _cameras.Unavailable):
                self.is_(why.cause)
            raise
        finally:
            self.is_opening = False
        self.camera, self.is_compressed = camera, camera.mode.passthrough
        return camera

    def gives(self) -> None:
        """A good picture came: nothing else says that it streams."""
        now = time.monotonic()
        if now - self.good_at >= camera_bridge._SILENCE_REOPEN_S:
            self.flows_since = now
            if self._has_given:                  # some before: they do not flow
                self._is_waited_for = False
        self.good_at, self._has_given = now, True
        if now - self.flows_since >= DELIVERS_S:
            self._flowed_at = now
        if self.state != STREAMING:              # after the time of its picture, or whoever looks in between misses one
            self.is_(STREAMING)

    def is_given_up(self) -> None:
        """This try: it did not open, is silent, sends damaged pictures or is no tower, or its worker failed."""
        if self._has_given is None:              # before it could try: that counts as one, or it would never end
            self._begins()
        self._is_over()

    def _begins(self) -> None:
        self._tries += 1
        self._has_given, self._is_waited_for = False, self._tries <= TRIES or self._has_time()
        self._flowed_at = time.monotonic() if self._flowed_at is None else self._flowed_at

    def _is_over(self) -> None:
        self._has_given, self._is_waited_for = None, self._tries < TRIES

    def has(self, camera: _cameras.Camera) -> bool:
        state, device = self._roles.camera(self.role)
        return state == _roles.HERE and _cameras.is_the_same(device, camera.device)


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
                    self._halt.wait(watch.LOOK_S)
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
                seat.is_given_up()
                self._halt.wait(RETRY_S)

    def _read(self, seat: Seat, camera: _cameras.Camera) -> None:
        self.reading = Reading(camera, self._halt, lambda: seat.has(camera))
        try:
            for got, capture_ns in self.reading:
                seat.gives()
                self.pictures.put((got, capture_ns))
        finally:
            why, self._refused, self.reading = self.reading.why, self.refused, None
            if why:
                seat.is_given_up()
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
    rule is ``Reading``'s.

    A PC that stood still is no camera that is silent: a picture in the hand never is, however late it comes, and without one
    the silence is believed at the second look at it, since the timer may wake before the reader. Nor is it too slow a camera:
    the time in which the first pictures have to come goes on by one such pause."""

    _doubted: Optional[float] = None             # the picture after which it seemed silent
    _has_paused = False                          # while it is proven

    def opened(self, now) -> None:
        super().opened(now)
        self._failed, self._has_paused = 0, False

    def frame(self, now, frame) -> bool:
        self._failed += frame is None
        if frame is not None and self._last_frame_at is not None:
            pause, self._last_frame_at = now - self._last_frame_at, now
            if self.state == scene_split.STATE_VERIFYING and pause >= PROVES_PAUSE_S and not self._has_paused:
                self._has_paused, self._deadline = True, self._deadline + pause
                self._times = collections.deque((at + pause for at in self._times), self._times.maxlen)      # of its rate
        return super().frame(now, frame)

    def tick(self, now) -> None:
        if (self.state == scene_split.STATE_VERIFYING and self.first_frame_at is None
                and self._failed < camera_bridge._FIRST_FRAME_MIN_FAILED_READS):
            return
        last, quiet_s = self._last_frame_at, PROVES_PAUSE_S if self.state == scene_split.STATE_VERIFYING else scene_split.SILENCE_S
        if last is not None and now - last >= quiet_s and last != self._doubted:
            self._doubted = last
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
        self._refusals = Refusals()              # beside today's verifier, which knows a missing end and another size
        self._was_away = False
        self._told = None                        # the generation of the verifier the seat knows of
        self._derives = threading.Thread(target=self._derive, name=f"cam-{role}-tower-derive", daemon=True)

    @property
    def refused(self) -> int:
        return self.verifier.dropped + self._refusals.count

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
            self._halt.wait(watch.LOOK_S)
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
        """What the verifier found, once, whether its reader or the timer of its state comes with it: what ``Seat`` says after it
        (the camera is gone) stands until the next."""
        super()._note(now)
        with self._lock:
            if self._seen_generation == self._told:
                return
            self._told = self._seen_generation
            state, fault = self.verifier.state, self.verifier.fault
        if state == scene_split.STATE_FAULT and fault != scene_split.FAULT_OPEN_FAILED:
            self.index.is_(fault, self.last_error_de)
            self.index.is_given_up()
        elif state == scene_split.STATE_CLOSED and self.last_error_de:      # its loop ended by an error: it stays off
            self.index.is_(state, self.last_error_de)

    def _hand_over(self, now, frame, capture_ns) -> None:
        self.index.gives()
        self.pictures.put((now, frame, capture_ns))

    def _derive(self) -> None:
        _, seen = self.pictures.latest()
        while not self._halt.is_set():
            item, seq = self.pictures.wait_new(seen, 0.5)
            if seq != seen:
                seen = seq
                now, frame, capture_ns = item
                if isinstance(frame, bytes) and (fault := picture.fault(frame, picture.STUDIO_SIZE)):
                    self._refusals.add(fault)    # neither the lesson's picture nor the studio's is made of it
                    continue
                try:
                    super()._hand_over(now, picture.plain(frame) if isinstance(frame, bytes) else frame, capture_ns)
                except Exception as error:   # noqa: BLE001 - one picture less, never the tower
                    self._refusals.add(f"nothing could be derived from it ({type(error).__name__})")

    def _studio_jpeg(self, frame) -> Optional[bytes]:
        jpeg = super()._studio_jpeg(frame)
        fault = "nobody could make it" if jpeg is None else picture.fault(jpeg, picture.STUDIO_SIZE)
        if fault:
            self._refusals.add(fault)
            return None
        return jpeg

    def newest(self) -> Optional[picture.Picture]:
        item, _ = self._outside.latest()
        return picture.Picture(None, item[0]) if item else None


def _greet(connection, preamble: str) -> None:
    connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, KEPT_BYTES)
    ingest_handshake.greet(connection, preamble)


class Sender(camera_bridge._SenderWorker):
    """Sends a role's pictures: the camera's own bytes, or the ones derived here."""

    def __init__(self, *given) -> None:
        super().__init__(*given)
        self.sent = 0
        self._refusals = Refusals()
        self.sent_at = float("-inf")

    @property
    def refused(self) -> int:
        return self._refusals.count

    def _jpeg(self, item, capture_ns) -> Optional[bytes]:
        jpeg, fault = None, "it is too old"
        if capture_clock.capture_clock_ns() - capture_ns <= STALE_NS:
            try:
                jpeg = picture.recorded(item if isinstance(item, picture.Picture) else picture.Picture(None, item),
                                        CAPTURE_JPEG_QUALITY)
                fault = "nobody could make it" if jpeg is None else picture.fault(jpeg, picture.SIZE)
            except Exception as error:   # noqa: BLE001 - one picture less, never the role
                fault = f"nobody could make it ({type(error).__name__})"
        if fault:
            self._refusals.add(fault)
            return None
        self.sent += 1
        self.sent_at = time.monotonic()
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
    """The cameras of the ``used`` roles for one robot tier. Its making asks Windows nothing. ``look`` is ``Watch.look``,
    ``report(cameras)`` gets the state of every camera when it changed and every few seconds, ``log`` the German lines."""

    ROLE_WORKER, SCENE_WORKER, SENDER = RoleWorker, TowerWorker, Sender

    def __init__(self, port: int, preamble: str, used: list, profile: str, cameras: _cameras.Cameras, roles: _roles.Roles,
                 look, report, log, clock=time.monotonic) -> None:
        self._cameras, self._clock, self._report, self._say = cameras, clock, report, log
        tower = scene_split.normalise_profile(profile) == scene_split.PROFILE_TOWER
        self.seats = {role: Seat(role, tower and role == "scene", cameras, roles, look)
                      for role in used if role in constants.CAMERA_BRIDGE_ROLES}
        super().__init__(self.seats, host="127.0.0.1", port=port, scene_profile=profile, log=log)
        greet = functools.partial(_greet, preamble=preamble)
        for sender in (*self._senders, *self._tower_senders):
            sender.greet = greet
        for worker, sender in zip(self.workers, self._senders):
            if not worker.index.tower:           # the tower's are taken by its derivation, connected or not
                worker.pictures.is_read = functools.partial(getattr, sender, "connected")
        self._lights = {role: Light() for role in self.seats}
        self._judges = threading.Thread(target=self._judge, name="cam-judge", daemon=True)

    def start(self) -> None:
        self._began = time.monotonic()
        super().start()
        self._judges.start()

    def has_a_camera(self) -> bool:
        """Whether any may work (``Seat``). Not one whose call hangs, nor whose worker is over."""
        hung = self._cameras.hung
        return any(worker.index.may_work and worker.ident not in hung and (worker.ident is None or worker.is_alive())
                   for worker in self.workers)

    # ── once a second ──────────────────────────────────────────────────────

    def _judge(self) -> None:
        said: dict = {}                          # (role, sentence): when
        told: dict = {}                          # role: the last sentence
        sent = {role: 0 for role in self.seats}
        last, before, reported = self._clock(), None, float("-inf")
        while not self._stop.wait(JUDGE_S):
            try:
                now = self._clock()
                states = []
                for worker, sender in zip(self.workers, self._senders):
                    fps, sent[worker.role] = (sender.sent - sent[worker.role]) / max(now - last, 0.001), sender.sent
                    states.append(self._state_of(worker, sender, fps, now))
                    self._note(worker.index, states[-1], told, said, now)
                last = now
                key = [(state["role"], state["state"], state["message"], state["dark"]) for state in states]
                if key != before or now - reported >= REPORT_S:
                    self._report(states)
                    before, reported = key, now
            except Exception as error:   # noqa: BLE001 - the judge tells of the others' faults and has none of its own
                _LOGGER.error(f"the judgement of the cameras failed ({type(error).__name__}: {error})")

    def _state_of(self, worker, sender: Sender, fps: float, now: float) -> dict:
        """What its thread said last; that it streams and that it opens is looked at, since a thread that hangs says nothing."""
        seat, state, sentence, brightness = worker.index, worker.index.state, worker.index.sentence, None
        since = time.monotonic()
        if state == STREAMING and since - seat.good_at < DELIVERS_S:
            newest = worker.newest()
            brightness = picture.brightness(newest) if newest is not None else None
            if since - max(sender.sent_at, seat.flows_since) >= DELIVERS_S:
                state, sentence = UNSENT, seat.says(UNSENT)
        elif worker.ident in self._cameras.hung:
            state, sentence = _cameras.HUNG, seat.says(_cameras.HUNG)
        elif state == OPENING and since - self._began >= OPENS_S:
            sentence = seat.says(OPENING)
        elif seat.is_opening and self._cameras.seconds_in(worker.ident) >= _cameras.SLOW_OPEN_S:
            state, sentence = OPENING, seat.says(OPENING)
        elif state == STREAMING:
            state, sentence = SILENT, seat.says(SILENT)
        dark = self._lights[worker.role].look(brightness, now)
        if state == STREAMING:
            sentence = (texts_de.CAPTURE_TOO_DARK_DE if dark else texts_de.CAPTURE_UNCOMPRESSED_DE if not seat.is_compressed
                        else texts_de.CAPTURE_REBOUND_DE if seat.has_moved else "").format(role=seat.name_de)
        return {"role": seat.role, "state": state, "message": sentence, "fps": round(fps, 1),
                "dropped": worker.refused + sender.refused + worker.pictures.missed, "dark": dark,
                "brightness": None if brightness is None else round(brightness)}

    def _note(self, seat: Seat, state: dict, told: dict, said: dict, now: float) -> None:
        """A new sentence goes into the Protokoll, and that a camera is back; that one opens slowly is said by ``Cameras.tick``.
        Into the log: the rate, the light, and how our clock runs beside Media Foundation's (e), which nobody is sent."""
        if state["state"] == OPENING:
            return
        sentence, before = state["message"], told.get(seat.role, "")
        if sentence == texts_de.CAPTURE_REBOUND_DE.format(role=seat.name_de):
            sentence = ""                        # the Protokoll has it from the moment it was found
        told[seat.role] = sentence
        line = "[WARNUNG] " + sentence if sentence else "[INFO] " + texts_de.CAPTURE_BACK_DE.format(role=seat.name_de)
        if sentence != before and now - said.get((seat.role, line), float("-inf")) >= SAME_LINE_S:
            said[seat.role, line] = now
            self._say(line)
        if state["state"] == STREAMING and seat.camera is not None and seat.camera.clocks_ms is not None:
            _LOGGER.info("{}: {} pictures a second, {} dropped, brightness {} of 255, our clock {:+.1f} ms beside Media "
                         "Foundation's".format(seat.role, state["fps"], state["dropped"], state["brightness"], seat.camera.clocks_ms))
