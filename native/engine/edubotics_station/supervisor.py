# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one owner of every child of the station (spec C, C4-08a; Appendix 4 B1 to B1.4; Appendix 1 R13). The standard
library only.

``Machine`` decides, ``Supervisor`` does. The machine is a table of states and events without a process, a thread or a
clock in it: ``test_supervisor.py`` walks through every state it can reach. The supervisor feeds it on ONE thread, so two
clicks, a crash and the end of the app are always one after the other, and does what it answers: starting, telling,
killing. Whatever can take long (Windows' proxy, the arms, a file somebody holds) runs in a thread beside it and comes
back as an event; what does not come back runs into the state's deadline. No pipe of a child is written on it either
(``_Child``). What is left on it is Windows' own ``CreateProcess``, for which there is no bound to ask for.

    DOWN       nothing runs but the capture process
    LOOKING    a short-lived arm link asks which arms are there; its one client is the station
    PREPARING  the school's proxy, the calibration folder, the environment of the children
    STARTING   the arm link and the robot tier run; ``ready`` is awaited
    UP         the tier is ready, the capture process sends it pictures
    STOPPING   the tier was told to end (or killed); it finalizes a recording
    ENDING     the tier is gone; the arm link ends because its one client is
    WAITING    both are gone and come back after ``RESPAWN_S``
    LEAVING    the station ends: the capture process, or at a logoff the tier, is waited for
    GONE       every child is gone, or Windows ends it with the station (the kill-on-close job)

The order of a start is arm link, robot tier, camera bridge; every end, asked for or not, is its reverse. The arm link
and the tier live and die as a pair, because an arm link serves one client in its life: when one is gone the other one is
ended, never kept. The camera bridge ends with every tier, also with one that crashed: the port it sends pictures of a
classroom to is free from that moment, and any account of the PC may bind it.

A pair that ends unasked comes back after 2.0 s, whatever its exit code (today's launch). ``CRASHES`` ends in a row stop
that, with one German line; a pair that stayed up for ``STABLE_S`` begins the count anew. That covers three ends inside a
minute and also a tier that dies every 40 s for a whole lesson, which a window of a minute never sees. A tier that says
no ``ready`` in ``READY_S`` is not tried again: the next start would take as long.

No budget runs out while the PC sleeps or the station stands still (``AwakeClock``): a recording being finalized when
the lid closes is finalized when it opens.
"""

from __future__ import annotations

from concurrent.futures import Future
import contextlib
import json
import multiprocessing
from pathlib import Path
import queue
import secrets
from subprocess import TimeoutExpired
import sys
import threading
import time
from typing import NamedTuple, Optional

from edubotics_proc import channel, sandbox, spawn
from edubotics_proc.awake_clock import SLICE_S, AwakeClock
from edubotics_runtime.logger import Logger
import edubotics_sources
from edubotics_station import arm_watch, camera_pictures, capture_adapter, kit_state, school_proxy, texts_de

# The four budgets of a stop, each inside the next (test_stop_budget.py). The node waits this long for a recording's end:
SHUTDOWN_FINALIZE_WAIT_S = edubotics_sources.load(edubotics_sources.RECORDING_SHUTDOWN).SHUTDOWN_FINALIZE_WAIT_S
ROBOT_TIER_STOP_BUDGET_S = 40.0          # then the tier is killed (C5-04 adds the glide to the rest pose)
STATION_STOP_BUDGET_S = 120.0            # the station's whole orderly end: the sum of its parts, which nothing counts down
STATION_PARENT_GONE_BUDGET_S = 130.0     # after its stop began: the station ends itself, however it hangs
SESSION_END_BUDGET_S = 4.0               # Windows logs off: what the recorder finalizes in it (Appendix 4 B1.4)

# ``ready`` came 3.6 to 3.8 s after the start on GitHub's Windows machine; a school PC's first start, with a scanner that
# reads every file, is unmeasured. The arm link waits as long for its client (IPC_HELLO_WAIT_S) and is gone after it.
READY_S = 120.0
LOOK_S = 60.0                            # up to 2.8 s a port (discovery.py) after the start of a Python that may be cold
PROXY_S = 20.0                           # Windows' answer about the school's proxy; then the tier starts with what is there
PREPARE_S = 60.0                         # the proxy, and three files or folders somebody holds (settings.PATIENCE_S each)
ARM_LINK_END_S = 5.0                     # its client is gone: it ends by itself
CAPTURE_END_S = 5.0
GONE_S = 1.0                             # from the end of a child's pipe to its own: milliseconds
KILL_WAIT_S = 10.0                       # a killed process is gone within milliseconds unless a driver holds it
RESPAWN_S = 2.0                          # today's launch (respawn_delay)
CRASHES = 3
STABLE_S = 60.0
CAPTURE_PAUSE_S = 30.0                   # the capture process is tried for the whole session, then this seldom
CAPTURE_ANSWER_S = 30.0                  # without an answer or a sign of life (``working``): it hangs. One read takes 10 s
FRESH_S = 10.0                           # a look at the arms this young is not repeated by a start
UNTOLD_MAX = 64                          # orders a child has not taken; a lesson has two

ARM_LINK, ROBOT_TIER, CAPTURE, SANDBOX = "arm link", "robot tier", "capture process", "sandbox"
# A PC that has more to do than it can lets the arm go on: the board stops it after 1.0 s without a word (``native-station-supervisor.md``).
# What none of them starts is raised: Windows hands only a lowered class down.
PRIORITY = {ARM_LINK: spawn.HOLDS_THE_ARM, ROBOT_TIER: spawn.HOLDS_THE_ARM, CAPTURE: spawn.STUDENT_SEES}
SANDBOX_FOLDER = Path(sys.executable).parents[1] / "sandbox"     # stage_sandbox.py's; C7-01 puts it there

DOWN, LOOKING, PREPARING, STARTING, UP, STOPPING, ENDING, WAITING, LEAVING, GONE = (
    "down", "looking", "preparing", "starting", "up", "stopping", "ending", "waiting", "leaving", "gone")
ORDERLY, SESSION_END = "orderly", "session end"

# What a request is answered with.
STARTED, ALREADY_UP, STOPPED, LOOKED = "started", "already up", "stopped", "looked"
BUSY, CLOSING, TIER_UP, NOT_READY, NOT_PREPARED, CANCELLED, CRASHED, NO_READY, STUCK, LOOK_HUNG, NOTHING_RAN = (
    "busy", "closing", "tier up", "not ready", "not prepared", "cancelled", "crashed", "no ready", "stuck", "look hung",
    "nothing ran")
# No answers, for nobody waits: it ran, ended by itself, and could not be prepared once more, or not be ended whole.
LOST, BROKE = "lost", "broke"

# What the machine asks for.
ANSWER, LOOK, KILL_LOOK, PREPARE, START_PAIR, STOP_TIER, END_SESSION, KILL_TIER, KILL_ARM_LINK, TIER_GONE = (
    "answer", "look", "kill look", "prepare", "start pair", "stop tier", "end session", "kill tier", "kill arm link",
    "tier gone")
START_CAPTURE, STOP_CAPTURE, KILL_CAPTURE, BRIDGE_START, BRIDGE_STOP, SAY, TOO_SLOW, NOT_BACK, DONE = (
    "start capture", "stop capture", "kill capture", "bridge start", "bridge stop", "say", "note a slow preparation",
    "say why it does not come back", "done")
_LOGGER = Logger("edubotics_station")


class Machine:
    """Which children should run, from what happened (the module's table). ``step`` takes one event, a method of this
    class, and answers the actions it asks for, in their order."""

    def __init__(self, has_capture: bool) -> None:
        self.phase = DOWN
        self.deadline: Optional[float] = None
        self.number = 0                  # of the pair, from its preparation on: an event of an older one is nothing
        self.arm_link = self.robot_tier = False                   # alive, as far as anybody told
        self.wanted = False              # somebody started the environment and nobody stopped it
        self.asked_for = False           # „Umgebung starten“ was clicked, and no pair started since
        self.killed = False              # what this phase waits for was killed and is still there
        self.stuck = False               # it was still there ``KILL_WAIT_S`` later
        self.crashes = 0
        self.leaving: Optional[str] = None
        self.end: Optional[str] = None   # how what somebody started came to its end, until the next start; None: as asked
        self.starting = None             # the request that waits for the start; one at a time
        self.stopping: list = []
        self.looking: list = []
        self.has_capture = has_capture
        self.capture = self.bridge = False
        self.capture_number = self.capture_crashes = 0
        self.capture_deadline: Optional[float] = None
        self._now = 0.0
        self._actions: list = []

    def step(self, now: float, event, *details) -> list:
        self._now, self._actions = now, []
        event(*details)
        self._hold_the_bridge()
        return self._actions

    # ── what somebody asks for ─────────────────────────────────────────────

    def boot(self) -> None:
        if self.has_capture:
            self._start_capture()
        self._look()

    def start(self, request, fresh: bool) -> None:
        """„Umgebung starten“; ``fresh``: the arms were just looked at and are fine."""
        if self.leaving:
            self._answer(request, CLOSING)
        elif self.phase is UP:
            self._answer(request, ALREADY_UP)
        elif self.starting is not None or not (self.wanted or self.phase in (DOWN, LOOKING)):
            self._answer(request, BUSY)
        else:
            self.starting = request
            self.asked_for = self.phase is not STARTING          # the pair on its way there was not this click's
            if not self.wanted:
                self.wanted, self.crashes, self.end = True, 0, None
                if self.phase is DOWN:
                    self._prepare() if fresh else self._look()

    def stop(self, request) -> None:
        """„Stoppen“. It also ends a start that is still on its way: the arm that comes up after it would be nobody's."""
        if self.leaving:
            self._answer(request, CLOSING)
            return
        ran = self.wanted
        self._unwanted(CANCELLED)
        if self.phase in (STARTING, UP):
            self._end_the_pair()
        if self.phase in (STOPPING, ENDING):
            self.stopping.append(request)
            return
        if self.phase is not LOOKING:
            self._enter(DOWN)
        self._answer(request, STOPPED if ran else NOTHING_RAN)

    def look(self, request) -> None:
        """„Arme verbinden“."""
        if self.leaving:
            self._answer(request, CLOSING)
        elif self.phase in (DOWN, LOOKING):
            self.looking.append(request)
            if self.phase is DOWN:
                self._look()
        else:
            self._answer(request, TIER_UP if self.wanted else BUSY)

    def leave(self, how: str) -> None:
        """The host is gone, or says so; ``SESSION_END`` also in the middle of an orderly end."""
        if self.phase is GONE or self.leaving in (how, SESSION_END):
            return
        self.leaving = how
        self.capture_deadline = None
        self._unwanted(CLOSING)
        if how is SESSION_END:
            if self.robot_tier:
                self._do(END_SESSION)
                self._enter(LEAVING, SESSION_END_BUDGET_S)
            else:
                if self.phase is LOOKING:
                    self._do(KILL_LOOK)
                self._gone()
        elif self.phase in (STARTING, UP):
            self._end_the_pair()
        elif self.phase is LOOKING:
            if not self.killed:
                self._kill(KILL_LOOK)
        elif self.phase in (DOWN, PREPARING, WAITING):
            self._leave()

    # ── what happened ──────────────────────────────────────────────────────

    def looked(self, ready: bool) -> None:
        """The short-lived arm link is gone; ``ready``: a start may go on."""
        if self.phase is not LOOKING:
            return
        self._answer_all(self.looking, LOOKED)
        if self.end is NOT_READY:                # this look says what the arms are now
            self.end = None
        if self.leaving:
            self._leave()
        elif self.wanted and ready:
            self._prepare()
        else:
            self._unwanted(NOT_READY)
            self._enter(DOWN)

    def prepared(self, number: int, done: bool) -> None:
        if self.phase is not PREPARING or number != self.number:
            return
        if done:
            self.arm_link = self.robot_tier = True
            self._enter(STARTING, READY_S)
            self._do(START_PAIR, self.asked_for)
            self.asked_for = False
        else:
            self._no_start()

    def ready(self, number: int) -> None:
        if self.phase is STARTING and number == self.number:
            self._enter(UP, STABLE_S)
            self._answer_start(STARTED)

    def ended(self, child: str, number: int) -> None:
        """A child's process is gone, or could not be started. ``CAPTURE`` counts its own numbers."""
        if self.phase is GONE:                   # one that was killed and not waited for
            return
        if child is CAPTURE:
            self._capture_ended(number)
        elif number != self.number:
            return
        elif child is ARM_LINK and self.arm_link:
            self.arm_link = False
            if self.phase in (STARTING, UP):
                self._end_the_pair()
            elif self.phase is ENDING:
                self._pair_gone()
        elif child is ROBOT_TIER and self.robot_tier:
            self.robot_tier = False
            self._do(TIER_GONE)
            self._hold_the_bridge()
            if self.phase is LEAVING:
                self._gone()
            elif self.arm_link:
                self._enter(ENDING, ARM_LINK_END_S)
            else:
                self._pair_gone()

    def capture_silent(self, number: int) -> None:
        """It answered no question for ``CAPTURE_ANSWER_S``: a hung driver. The next process asks it anew."""
        if self.capture and number == self.capture_number:
            self._do(KILL_CAPTURE)

    def tick(self) -> None:
        if self.capture_deadline is not None and self._now >= self.capture_deadline:
            if self.capture:
                self.capture_crashes, self.capture_deadline = 0, None
            else:
                self._start_capture()
        if self.deadline is None or self._now < self.deadline:
            return
        if self.phase is UP:
            self.crashes, self.deadline = 0, None
        elif self.phase is WAITING:
            self._prepare()
        elif self.phase is PREPARING:
            self._do(TOO_SLOW)
            self._no_start()
        elif self.phase is STARTING:
            self._do(SAY, texts_de.TIER_NOT_READY_DE)
            self._unwanted(NO_READY)
            self._enter(STOPPING)
            self._kill(KILL_TIER)
        elif self.phase is LEAVING:
            if self.leaving is SESSION_END:
                self._do(KILL_TIER)
                self._gone()
            elif self.killed:
                self._gone()
            else:
                self._kill(KILL_CAPTURE)
        else:
            self._kill({LOOKING: KILL_LOOK, STOPPING: KILL_TIER, ENDING: KILL_ARM_LINK}[self.phase])

    # ── how ────────────────────────────────────────────────────────────────

    def _do(self, action: str, *details) -> None:
        self._actions.append((action, *details))

    def _answer(self, request, outcome: str) -> None:
        self._do(ANSWER, request, outcome)

    def _answer_all(self, requests: list, outcome: str) -> None:
        for request in requests:
            self._answer(request, outcome)
        requests.clear()

    def _answer_start(self, outcome: str) -> None:
        if self.starting is not None:
            self._answer(self.starting, outcome)
            self.starting = None

    def _unwanted(self, outcome: str) -> None:
        if self.wanted and outcome is not CLOSING:
            self.end = None if outcome is CANCELLED and self.starting is None else outcome
        self.wanted = False
        self._answer_start(outcome)

    def _no_start(self) -> None:
        """The preparation failed. Whoever clicked is answered; of a restart nobody clicked it is said."""
        if self.starting is None:
            self._do(NOT_BACK)
        self._unwanted(LOST if self.starting is None else NOT_PREPARED)
        self._enter(DOWN)

    def _enter(self, phase: str, seconds: Optional[float] = None) -> None:
        self.phase, self.killed, self.stuck = phase, False, False
        self.deadline = None if seconds is None else self._now + seconds

    def _kill(self, action: str) -> None:
        """Kill what this phase waits for, and again every ``KILL_WAIT_S`` while it is still there: a driver can hold a
        killed process. Nobody waits for that, nothing new is started beside it, and nothing comes back after it."""
        if self.killed:
            looks = self.phase is LOOKING        # its arm link never puts an arm under power
            self._unwanted(LOOK_HUNG if looks else STUCK if self.starting is not None else BROKE)
            self._answer_all(self.stopping, STUCK)
            self._answer_all(self.looking, LOOK_HUNG)
            if self.phase in (STOPPING, ENDING) and not self.stuck:
                self._do(SAY, texts_de.STUCK_DE)
            self.stuck = True
            if self.leaving:
                self._gone()
                return
        self.killed = True
        self.deadline = self._now + KILL_WAIT_S
        self._do(action)

    def _look(self) -> None:
        self._enter(LOOKING, LOOK_S)
        self._do(LOOK)

    def _prepare(self) -> None:
        self.number += 1
        self._enter(PREPARING, PREPARE_S)
        self._do(PREPARE)

    def _end_the_pair(self) -> None:
        self._enter(STOPPING, ROBOT_TIER_STOP_BUDGET_S)
        self._do(STOP_TIER)

    def _pair_gone(self) -> None:
        self._answer_all(self.stopping, STOPPED)
        if self.leaving:
            self._leave()
        elif not self.wanted:
            self._enter(DOWN)
        else:
            self.crashes += 1
            if self.crashes < CRASHES:
                self._enter(WAITING, RESPAWN_S)
            else:
                self._do(SAY, texts_de.TIER_KEEPS_ENDING_DE)
                self._unwanted(CRASHED)
                self._enter(DOWN)

    def _leave(self) -> None:
        if self.capture:
            self._enter(LEAVING, CAPTURE_END_S)
            self._do(STOP_CAPTURE)
        else:
            self._gone()

    def _gone(self) -> None:
        self._enter(GONE)
        self._answer_all(self.stopping, CLOSING)
        self._answer_all(self.looking, CLOSING)
        self._do(DONE)

    def _hold_the_bridge(self) -> None:
        """The capture process sends pictures exactly while a tier is ready for them: told once for each tier and each
        capture process, and told to stop once the tier is gone, never before (the recorder needs its sources)."""
        if self.bridge and not self.robot_tier:
            self.bridge = False
            self._do(BRIDGE_STOP)
        if self.capture and self.robot_tier and self.phase is UP and not self.bridge:
            self.bridge = True
            self._do(BRIDGE_START)

    def _start_capture(self) -> None:
        self.capture = True
        self.capture_number += 1
        self.capture_deadline = self._now + STABLE_S
        self._do(START_CAPTURE)

    def _capture_ended(self, number: int) -> None:
        if not self.capture or number != self.capture_number:
            return
        self.capture = self.bridge = False
        if self.leaving:
            if self.phase is LEAVING and self.leaving is ORDERLY:
                self._gone()
            return
        if self.capture_crashes < CRASHES:
            self.capture_crashes += 1
            if self.capture_crashes == CRASHES:
                self._do(SAY, texts_de.CAPTURE_KEEPS_ENDING_DE)
        self.capture_deadline = self._now + (RESPAWN_S if self.capture_crashes < CRASHES else CAPTURE_PAUSE_S)


class Verdict(NamedTuple):
    """What an arm link says about the two arms: spec B's words and sentences, unchanged. ``follower_code`` is ``ok`` for
    one that was found, is provisioned and speaks this app's protocol; a leader is never needed (owner R6)."""

    follower_code: str
    follower_message: str = ""
    follower_port: Optional[str] = None
    follower_state: str = "absent"
    leader_code: str = "leader_absent"
    leader_message: str = ""
    leader_port: Optional[str] = None
    leader_state: str = "absent"
    torqued: Optional[bool] = None
    partial_samples: int = 0
    firmware_version: Optional[str] = None
    firmware_protocol: Optional[int] = None
    board: Optional[str] = None              # which arm it is, by its board's number (``board_finding.number_of``)
    # Only a tier says more than this of its leader: whether it leads or the next activation lets it, whether that is being
    # changed or the leader is looked at, and what a student reads meanwhile.
    follower_only: bool = True
    leader_busy: bool = False
    leader_says: str = ""


class Prepared(NamedTuple):
    """What a start needs besides the arms: the whole environment of the pair, and what the capture process has to know of the
    kit's cameras (``robot_env.cameras_of``)."""

    environment: dict
    cameras: dict


class Refused(Exception):
    """A start cannot go on; the text is for the student."""


class Answer(NamedTuple):
    """How a request ended, and the German sentence that goes with it, if there is one of its own."""

    outcome: str
    message: str = ""


class _Child:
    """One started process: its number among its kind, and the station's end of its control channel. A thread of its own
    writes into that end, since a full pipe holds whoever writes; ``tell`` never waits. Nobody closes the end by hand: two
    threads use it, and it goes with the last of them, once the process is gone."""

    def __init__(self, name: str, process, number: int, control: Optional[channel.Channel]) -> None:
        self.name, self.process, self.number, self.control = name, process, number, control
        self._untold: queue.Queue = queue.Queue(UNTOLD_MAX)
        self.heard = threading.Event()           # its last line, or there is no line to hear
        if control is None:
            self.heard.set()
        else:
            threading.Thread(target=self._write, daemon=True, name=f"{name.replace(' ', '-')}-orders").start()

    def tell(self, event: str, **fields) -> None:
        """In the order of the calls. A child that has not taken the last ``UNTOLD_MAX`` hangs: it is ended, and nothing is
        ever left out for one that lives on."""
        try:
            self._untold.put_nowait((event, fields))
        except queue.Full:
            _LOGGER.error(f"the {self.name} (process {self.process.pid}) takes no order any more: it hangs and is ended")
            self.kill()

    def over(self) -> None:
        """Its process is gone, and with it whatever it was still to be told."""
        with contextlib.suppress(queue.Full):    # then its writer stands in a write, which that end ends
            self._untold.put_nowait(None)

    def _write(self) -> None:
        while (order := self._untold.get()) is not None:
            try:
                self.control.send(order[0], **order[1])
            except Exception as error:   # noqa: BLE001 - whatever it is, this child does not hear it, and must not live on without
                if isinstance(error, OSError):
                    with contextlib.suppress(TimeoutExpired):
                        self.process.wait(GONE_S)          # its end of the pipe went with it: its exit says so
                        return
                _LOGGER.error(f"the {self.name} (process {self.process.pid}) could not be told {order[0]!r} "
                              f"({type(error).__name__}): it is ended")
                self.kill()
                return

    def kill(self) -> None:
        with contextlib.suppress(OSError):       # it is gone, or Windows refuses it for one that is ending
            self.process.kill()


def _camera(event: dict) -> tuple:
    """``(role, was, camera)`` of the capture process's ``camera_is``, for ``kit_state``."""
    return event["role"], tuple(event["was"]), kit_state.camera_of(event["path"], event["name"], event["arrived"], event["sure"])


def _give(answer: Future, value) -> None:
    """Answer a request, unless whoever asked is gone (its page was closed)."""
    if answer.set_running_or_notify_cancel():
        answer.set_result(value)


def tier_argv(control: int, arm_link: int, asked_for: bool) -> list[str]:
    return spawn.python_argv("-m", "edubotics_robot", "--control", str(control), "--arm-link", str(arm_link),
                             *(["--asked-for"] if asked_for else []))


def children() -> dict:
    """The children other packages bring, as ``Supervisor`` takes them: ``arm_link`` (C4-09) and ``capture`` (C4-10)."""
    from edubotics_station.armlink_adapter import ArmLink

    return {"arm_link": ArmLink(), "capture": capture_adapter.Capture()}


class Supervisor:
    """The station's children, on one thread (``start``, ``leave``). ``arm_link`` and ``capture`` are the two children
    other packages bring (C4-09, C4-10), ``None`` while there is none:

    * ``arm_link.argv(ipc_handle) -> [str]``: the arm link's command line for one end of a pre-connected pipe; it ends by
      itself when the other end is closed. ``arm_link.look(connection) -> Verdict``: ask such a process, freshly started
      on the other end, which arms are there, and end the session; it may raise, and does once the process is gone.
    * ``capture.argv(control, pictures) -> [str]``: the capture process for its end of a control channel and for the writing
      end of the pipe its previews' pictures come on (``camera_pictures``). What it hears and says is in
      ``edubotics_capture/ops.py``; ``shutdown`` and the end of the channel end it. ``working`` is its sign of life while a
      question takes long. It hears of the kit's cameras (``roles``) when it starts and whenever the page changes them; what
      it finds out about one is written into the kit and into what the next one is told (``_keep_the_camera``). A line goes to it for a start, a stop, a question or a
      camera somebody begins or ceases to look at: whoever takes ``UNTOLD_MAX`` lines too late is ended.
    * The robot tier, on its control channel:

      ============== ======================================= ============================================================
      says           with                                    when
      ============== ======================================= ============================================================
      ``port``       ``name``, ``port``, ``code``            its sidecar's port, before or after ``ready``
      ``ready``      ``internal_port``, ``ingest_port``      once
      ``arm_state``  any fields of ``Verdict``, by name;     C4-09: at once when one of them changes, and at least every
                     ``held``                                ``arm_watch.WORD_S``: that module says what it owes. What it
                                                             leaves out stays as the last look said; ``partial_samples``
                                                             counts while it lives
      ``arm_check``  ``edubotics_robot.kit_state``'s         which calibration it took, before ``ready``, and again when
                     ``word``                                this account measured
      ``leader_     ``id``, ``ok``, ``message``             C5-02: once for each ``leader`` it was asked, when that is over
      answer``
      ============== ======================================= ============================================================

      It hears ``leader {id, ask}`` for what a student presses (``enable``, ``disable``, ``check``). It hears ``shutdown``, and at
      a logoff ``session_end {budget_s}`` with a ``shutdown`` right behind it, which is what ends the tier of today. One that
      knows ``session_end`` (C4-12, C5-04) acts on the first and must not begin the long way of a stop on the second.
    * A stop's part of the station ends with ``shutdown``, or with the end of the channel, and then with the kill after
      ``ROBOT_TIER_STOP_BUDGET_S``: it says nothing about the board's heartbeats. Whether they go on while an orderly end
      hangs is the tier's own arm link's to decide (C4-09, C5-04); after the kill nobody sends one, and the board's own time
      limit runs.
    * Whether somebody holds the ARM is ``arm``'s (``arm_watch.py``), and no part of a sentence about an end, which is read an
      hour later as well.
    * Whoever talks to the board holds the robot (``place``): a firmware update (C7-02) and an arm that is lowered without a
      tier (C5-04) take a use of their own.

    ``place`` is what a start needs of this PC (``robot_env.Place``): ``take(use)`` and ``let_go(use)``, ``robot()``,
    ``prepare(use)``, ``environment()``, ``capture_environment()``, ``cameras()``, ``camera_is(role, was, camera)`` and
    ``heard(word)``. A ``use`` of the robot is everything from ``DOWN`` to ``DOWN``: a look, or an environment with its
    restarts. In between the other accounts of the PC may have it."""

    def __init__(self, hops, place, protokoll, *, arm=None, arm_link=None, capture=None, tier=tier_argv) -> None:
        self._hops, self._place, self._protokoll = hops, place, protokoll
        self._arm_link, self._capture, self._tier = arm_link, capture, tier
        self._machine = Machine(capture is not None)
        self._events: queue.SimpleQueue = queue.SimpleQueue()
        self._clock = AwakeClock()
        self._children: dict = {}                # the living one of each kind, by its name; the look's arm link beside it
        self._look_child: Optional[_Child] = None
        self._look_over = threading.Event()      # the look that runs has to end
        self._question: Optional[tuple] = None   # (the capture event that answers it, its future, its deadline)
        self._leader_asks: dict = {}             # what a student pressed: the living tier's answer by its number
        self._leader_asked = 0
        self._prepared: Optional[Prepared] = None
        self._use = 0                            # of the robot, as its place counts them
        self._bridge: dict = {}
        self.done: Future = Future()             # every child is gone: the station may end
        # What the System page shows; each is replaced whole, so any thread reads it as it is.
        self.has_capture = capture is not None
        self.phase = DOWN
        self.verdict: Optional[Verdict] = None
        self.why_not = ""                        # why the last look or preparation let no start go on
        self.last_end: Optional[tuple] = None    # (its ``Answer``, when) of ``Machine.end``, for whoever opens the page later
        self.stuck = False                       # a child of the pair that no kill ends: the arm may be under power
        self.arm = arm or arm_watch.ArmWatch()
        self._verdict_at = float("-inf")
        self.robot = None                        # ``place.robot()``, as ``verdict`` saw it: another account's is another one
        self.capture_state: dict = {}
        self.takes_pictures = True               # false: this tier's camera ingest did not start
        self._reading_cameras = threading.Lock()
        self.pictures = camera_pictures.Pictures(self.tell_capture)
        self.sandbox: dict = {}                  # the broker's last word, „ready" or „unavailable", with its German message;
        #                                          it lives on after either, and „ready" can follow „unavailable"
        self._next_sandbox: Optional[dict] = None    # the environment of one that waits until the last one is gone
        self._thread = threading.Thread(target=self._run, daemon=True, name="station-supervisor")

    # ── from any thread ────────────────────────────────────────────────────

    def start(self) -> None:
        self._thread.start()
        self._post(self._machine.boot)

    def ask(self, what: str) -> Future:
        """``start``, ``stop``, ``look`` or ``look anew`` („Arme verbinden“ with ``force``); the ``Answer`` comes as soon
        as it is decided: every phase it can wait for has a deadline."""
        answer: Future = Future()
        self._events.put(lambda: self._asked(what, answer))
        return answer

    def ask_capture(self, event: str, answered_by: str, **fields) -> Future:
        """One question to the capture process: the event that answers it, ``BUSY`` while it has another one, or ``None``
        (there is none, or it said nothing for ``CAPTURE_ANSWER_S`` and was ended)."""
        answer: Future = Future()
        self._events.put(lambda: self._ask_capture(event, answered_by, fields, answer))
        return answer

    def ask_the_leader(self, ask: str) -> Future:
        """``enable``, ``disable`` or ``check``: the robot tier's ``leader_answer``, or ``None``: it is not up, or it ended. Several at
        once, for „Stopp“ is one that comes beside a start."""
        answer: Future = Future()
        self._events.put(lambda: self._ask_the_leader(ask, answer))
        return answer

    def tell_capture(self, event: str, **fields) -> None:
        self._events.put(lambda: self._tell_the_capture_process(event, **fields))

    def tell_the_cameras(self, chosen=()) -> None:
        """The kit's cameras are others now, ``chosen`` by the student just now. Beside whoever says so: a file is read."""
        threading.Thread(target=self._tell_the_cameras, args=(chosen,), daemon=True, name="station-cameras").start()

    def _tell_the_cameras(self, chosen) -> None:
        with self._reading_cameras:              # what is told last was read last
            try:
                cameras = self._place.cameras()
            except Exception as error:   # noqa: BLE001 - a start brings them as well
                _LOGGER.error(f"the kit's cameras could not be read ({type(error).__name__}: {error})")
                return
            self._events.put(lambda: self._know_the_cameras(cameras, chosen))

    def _know_the_cameras(self, cameras: dict, chosen) -> None:
        if self._bridge:                         # chosen in the moment a lesson began: the next capture process has it too
            self._bridge["roles"] = cameras["roles"]
        self._tell_the_capture_process("roles", **cameras, chosen=list(chosen))

    def leave(self, session_end: bool = False) -> None:
        """End every child; ``done`` says when."""
        self._post(self._machine.leave, SESSION_END if session_end else ORDERLY)

    def runs(self, name: str) -> bool:
        return name in self._children

    @property
    def arm_is_alone(self) -> str:
        """Why nobody holds an arm that may be under power (``arm_watch``), ``""`` while somebody does."""
        return self.arm.alone()

    # ── on the supervisor's thread ─────────────────────────────────────────

    def _post(self, event, *details) -> None:
        self._events.put(lambda: self._step(event, *details))

    def _run(self) -> None:
        while True:                              # also after the end: a page may still ask
            wait = SLICE_S
            now = self._clock.now()
            for deadline in (self._machine.deadline, self._machine.capture_deadline, self._question and self._question[2]):
                if deadline is not None:
                    wait = min(wait, max(0.0, deadline - now))
            try:
                event = self._events.get(timeout=wait)
            except queue.Empty:
                event = None
            for part in (event, self._due):
                try:
                    if part is not None:
                        part()
                except Exception as error:   # noqa: BLE001 - the one owner of the children never ends of a fault of its own
                    _LOGGER.error(f"the supervisor failed on an event ({type(error).__name__}: {error})")

    def _due(self) -> None:
        now = self._clock.now()
        if self._question is not None and now >= self._question[2]:
            self._answer_question(None)
            _LOGGER.error(f"the capture process gave no sign of life for {CAPTURE_ANSWER_S:g} s: it is ended")
            self._step(self._machine.capture_silent, self._machine.capture_number)
        machine = self._machine
        if machine.phase is DOWN and self.arm.over():
            self._step(machine.look, Future())
        if any(deadline is not None and now >= deadline for deadline in (machine.deadline, machine.capture_deadline)):
            self._step(machine.tick)

    def _step(self, event, *details) -> None:
        before, had_a_tier = self._machine.phase, self._machine.robot_tier
        had_one = had_a_tier or self._machine.arm_link
        actions = self._machine.step(self._clock.now(), event, *details)
        after = self._machine.phase
        if had_a_tier and not self._machine.robot_tier:
            self.arm.tier_is_gone()
            if self.verdict is not None:
                limp = self.verdict.torqued is False         # its last word; what else the arm was nobody knows any more
                self.verdict = self.verdict._replace(torqued=False if limp else None, partial_samples=0, follower_only=True,
                                                     leader_busy=False, leader_says="")
            while self._leader_asks:
                _give(self._leader_asks.popitem()[1], None)
        if had_one and not (self._machine.robot_tier or self._machine.arm_link):
            self.arm.pair_is_gone()
        self.stuck = self._machine.stuck and after in (STOPPING, ENDING)
        if actions[:1] == [(TOO_SLOW,)]:         # the reason of an end, before that is noted
            actions.pop(0)
            self._too_slow()
        self._note_the_end()
        self.phase = after                       # last: whoever sees it, or is answered, finds all this as it is now
        if self.phase is not before:
            if before is DOWN:
                self._use += 1
            elif self.phase is DOWN:
                self._let_go(self._use)
            _LOGGER.info(f"the robot's environment: {before} -> {self.phase}")
            if (said := texts_de.PHASES_DE.get((before, self.phase))) is not None:
                _LOGGER.info(said)
        for action, *given in actions:
            try:
                self._DOES[action](self, *given)
            except Exception as error:   # noqa: BLE001 - the others are still to be done: a tier to be told, a page to be answered
                _LOGGER.error(f"the supervisor could not {action} ({type(error).__name__}: {error})")

    def _asked(self, what: str, answer: Future) -> None:
        fresh = (self.verdict is not None and self.verdict.follower_code == "ok"
                 and time.monotonic() - self._verdict_at < FRESH_S)
        if what == "start":
            self._step(self._machine.start, answer, fresh)
        elif what == "stop":
            self._step(self._machine.stop, answer)
        elif what == "look" and fresh and self._machine.phase is DOWN:
            _give(answer, Answer(LOOKED))
        else:
            self._step(self._machine.look, answer)

    # ── the machine's actions ──────────────────────────────────────────────

    def _answer(self, request: Future, outcome: str) -> None:
        _give(request, self._answer_of(outcome))

    def _answer_of(self, outcome: str) -> Answer:
        return Answer(outcome, self.why_not if outcome in (NOT_READY, NOT_PREPARED, LOST) else "")

    def _note_the_end(self) -> None:
        if (how := self._machine.end) != (self.last_end and self.last_end[0].outcome):
            self.last_end = None if how is None else (self._answer_of(how), time.monotonic())

    def _say(self, sentence: str) -> None:
        _LOGGER.error("[FEHLER] " + sentence)

    def _too_slow(self) -> None:
        _LOGGER.error(f"the start could not be prepared within {PREPARE_S:g} s")
        self.why_not = texts_de.START_FAILED_DE

    def _not_back(self) -> None:
        self._say(texts_de.NOT_BACK_DE.format(why=self.why_not))

    def _let_go(self, use: int) -> None:
        """Beside the supervisor, since a file is written: a later use has another number, whichever comes first."""
        threading.Thread(target=self._place.let_go, args=(use,), daemon=True, name="station-let-go").start()

    def _look(self) -> None:
        self._look_over = threading.Event()
        threading.Thread(target=self._look_at_the_arms, args=(self._look_over, self._use), daemon=True,
                         name="station-look").start()

    def _look_at_the_arms(self, over: threading.Event, use: int) -> None:
        """Beside the supervisor: this account takes the robot, then a short-lived arm link says which arms are there.
        ``looked`` is said once that process is gone, so no pair ever starts beside it."""
        why, verdict = None, None
        try:
            why = self._place.take(use)
            if why is None and self._arm_link is None:
                verdict = Verdict("not_built", texts_de.ARM_LINK_MISSING_DE)
            elif why is None:
                verdict = self._ask_the_arm_link(over)
        except Exception as error:   # noqa: BLE001 - whatever the arm link did: there is no verdict
            if over.is_set():
                _LOGGER.info("the arms: the look was ended before it had an answer")
            else:
                _LOGGER.error(f"the arms could not be looked at ({type(error).__name__}: {error})")
            verdict = Verdict("armlink_gone", texts_de.LOOK_FAILED_DE)
        if verdict is not None:
            self._verdict_at = time.monotonic()
            why = verdict.follower_message if verdict.follower_code != "ok" else None
            _LOGGER.info(f"the arms: follower {verdict.follower_code}, leader {verdict.leader_code}")
            self.arm.looked(verdict.torqued)
            self._place.board_is(verdict.board)
        self.verdict = verdict
        if verdict is not None:
            self.robot = self._place.robot()     # last: until then the page takes this look for one of another robot
        self.why_not = why or ""
        self._post(self._machine.looked, why is None)

    def _ask_the_arm_link(self, over: threading.Event) -> Verdict:
        if over.is_set():
            return Verdict("armlink_gone", texts_de.LOOK_FAILED_DE)
        ours, theirs = multiprocessing.Pipe(duplex=True)
        try:
            child = self._spawn(ARM_LINK, 0, self._arm_link.argv(theirs.fileno()), [theirs.fileno()],
                                self._place.environment(), watched=False)
        finally:
            theirs.close()
        self._look_child = child
        if over.is_set():
            child.kill()
        try:
            return self._arm_link.look(ours)
        finally:
            ours.close()                         # its one client is gone: it ends
            try:
                child.process.wait(ARM_LINK_END_S)
            except TimeoutExpired:
                child.kill()
                child.process.wait()             # no longer than the phase waits: tick kills it again and answers
            self._look_child = None

    def _kill_look(self) -> None:
        self._look_over.set()
        if (child := self._look_child) is not None:
            _LOGGER.error("the arm link that looks for the arms is killed")
            child.kill()

    def _prepare(self) -> None:
        threading.Thread(target=self._prepare_the_start, args=(self._machine.number, self._use), daemon=True,
                         name="station-prepare").start()

    def _prepare_the_start(self, number: int, use: int) -> None:
        """Beside the supervisor: Windows is asked for the school's proxy first, since the environment is copied after it."""
        try:
            school_proxy.SCHOOL_PROXY.look_up().wait(PROXY_S)
            prepared = self._place.prepare(use)
        except Refused as refusal:
            _LOGGER.warning(f"the start is refused: {refusal}")
            prepared, why = None, str(refusal)
        except Exception as error:   # noqa: BLE001 - said in the log, and to the student as a start that failed
            _LOGGER.error(f"the start could not be prepared ({type(error).__name__}: {error})")
            prepared, why = None, texts_de.START_FAILED_DE

        def came_back() -> None:
            if number == self._machine.number and self._machine.phase is PREPARING:
                if prepared is None:
                    self.why_not = why
                self._prepared = prepared
            if use != self._use or self._machine.phase is DOWN:
                self._let_go(use)                # nobody waited for it any more, and it took the robot all the same
            self._step(self._machine.prepared, number, prepared is not None)
        self._events.put(came_back)

    def _start_pair(self, asked_for: bool) -> None:
        """The arm link first, then the tier, each with one end of ONE new pipe; then the station keeps neither end, or
        the one would never see the other die. ``asked_for``: the click's first pair; one that comes back by itself leaves a
        limp arm limp, for somebody may be holding it."""
        number = self._machine.number
        secret, preamble = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self._bridge = {"preamble": preamble, **self._prepared.cameras}
        environment = self._prepared.environment
        if (robot := self._place.robot()) != self.robot:         # another account had it since the look, which was fresh enough
            self.robot = robot
            self.verdict = self.verdict and self.verdict._replace(torqued=None)
        ends = [channel.ChildEnd(end) for end in multiprocessing.Pipe(duplex=True)]
        control, theirs = channel.pair()
        missing = [ARM_LINK, ROBOT_TIER]
        try:
            self._spawn(ARM_LINK, number, self._arm_link.argv(ends[0].number), [ends[0].number], environment)
            missing.remove(ARM_LINK)
            self._hops.open(secret)
            self.arm.tier_starts(number)
            self._spawn(ROBOT_TIER, number, self._tier(theirs.number, ends[1].number, asked_for),
                        [theirs.number, ends[1].number], environment, (secret, preamble), control)
            missing.remove(ROBOT_TIER)
        except Exception as error:   # noqa: BLE001 - the kind alone: a message may quote the secret
            _LOGGER.error(f"the {missing[0]} could not be started ({type(error).__name__})")
            self.arm.tier_never_was()
            if self._machine.crashes == 0:
                self._say(texts_de.CHILD_BLOCKED_DE)
        finally:
            for end in (*ends, theirs):
                end.close()
        for child in missing:
            self._post(self._machine.ended, child, number)
        if not missing:
            self._start_sandbox(environment)

    def _start_sandbox(self, environment: dict) -> None:
        """The broker of the students' programs (C6-03), with the tier's own environment: the name of its pipe is in it. No
        start waits for it and none fails without it; one that ends comes back with the next tier, like today's container.
        Each empties the account's one folder, so never two: one that is still there is killed, and its end starts this."""
        self.sandbox = {}
        if SANDBOX in self._children:
            self._next_sandbox = environment
            self._kill(SANDBOX)
            return
        control, theirs = channel.pair()
        try:
            self._spawn(SANDBOX, 0, sandbox.broker_argv(theirs.number, SANDBOX_FOLDER), [theirs.number],
                        environment, control=control)
        except Exception as error:   # noqa: BLE001 - Blockly needs none of it
            _LOGGER.error(f"the {SANDBOX} could not be started ({type(error).__name__})")
        finally:
            theirs.close()

    def _sandbox_ended(self) -> None:
        if self.sandbox.get("event") == "ready":             # why there is none stays to be read
            self.sandbox = {}
        if (environment := self._next_sandbox) is not None:
            self._next_sandbox = None
            self._start_sandbox(environment)

    def _spawn(self, name: str, number: int, argv: list, handles: list, environment=None, lines=(), control=None,
               watched: bool = True) -> _Child:
        """The one start of a child: its output into the Protokoll, its control events and its exit to the supervisor."""
        process = spawn.spawn_child(argv, inherit_handles=handles, stdin_lines=lines, env=environment,
                                    priority=PRIORITY.get(name, 0))
        child = _Child(name, process, number, control)
        log = name.replace(" ", "-")
        for stream in (process.stdout, process.stderr):
            threading.Thread(target=self._protokoll.pump, args=(stream, log), daemon=True, name=f"{log}-output").start()
        if control is not None:
            threading.Thread(target=self._listen, args=(name, child), daemon=True, name=f"{log}-control").start()
        if watched:
            self._children[name] = child
            threading.Thread(target=self._watch, args=(name, child), daemon=True, name=f"{log}-exit").start()
        _LOGGER.info(f"the {name} runs as process {process.pid}")
        return child

    def _watch(self, name: str, child: _Child) -> None:
        code = child.process.wait()
        child.over()
        child.heard.wait(GONE_S)                 # what it said last still counts: that the arm is limp

        def it_ended() -> None:
            _LOGGER.info(f"the {name} (process {child.process.pid}) ended with code {code}")
            if self._children.get(name) is child:
                del self._children[name]
            if name == SANDBOX:
                self._sandbox_ended()
            if name == CAPTURE:
                self.capture_state = {}
                self._answer_question(None)
            self._step(self._machine.ended, name, child.number)
        self._events.put(it_ended)

    def _listen(self, name: str, child: _Child) -> None:
        try:
            self._read(name, child)
        finally:
            child.heard.set()

    def _read(self, name: str, child: _Child) -> None:
        for line in child.control.lines():
            try:
                event = json.loads(line)
                said = event["event"]
            except (ValueError, TypeError, KeyError):
                _LOGGER.error(f"the {name} sent a line that is no event: it was skipped")
                continue
            if name == CAPTURE and said == "camera_is":
                self._keep_the_camera(event)
            self._heard(name, child, said, event)

    def _heard(self, name: str, child: _Child, said: str, event: dict) -> None:
        """On the thread that listens: whether the arm is held counts from here, however long the supervisor starts a process."""
        if name == ROBOT_TIER and said == "arm_state":
            self.arm.word(child.number, event)
        self._events.put(lambda: self._told(name, child, said, event))

    def _told(self, name: str, child: _Child, said: str, event: dict) -> None:
        if self._children.get(name) is not child:
            return
        if name == ROBOT_TIER:
            if said in ("ready", "port"):
                self._hops.tier_event(event)
            if said == "ready":
                self._bridge["ingest_port"] = event.get("ingest_port")
                self.takes_pictures = event.get("ingest_port") is not None               # the answer to a start asks for it
                self.arm.tier_is_ready(child.number)
                self._step(self._machine.ready, child.number)
            elif said == "arm_state":                    # its own arm link knows better than the last look
                before = self.verdict or Verdict("not_asked")
                says = {key: value for key, value in event.items() if key in Verdict._fields}
                if says.get("torqued", True) is None and before.torqued is False:
                    del says["torqued"]                  # what was limp stays limp until somebody says otherwise
                self.verdict = before._replace(**says)
            elif said == "arm_check":
                self._place.heard(event)
            elif said == "leader_answer" and event.get("id") in self._leader_asks:
                _give(self._leader_asks.pop(event["id"]), event)
        elif name == SANDBOX:
            self.sandbox = event
        elif said == "state":
            self.capture_state = event
        elif said == "camera_is" and self._bridge:
            self._bridge["roles"] = kit_state.with_camera(self._bridge["roles"], *_camera(event))
        elif said == "working" and self._question is not None:
            self._question = (*self._question[:2], self._clock.now() + CAPTURE_ANSWER_S)
        elif self._question is not None and said == self._question[0]:
            self._answer_question(event)

    def _keep_the_camera(self, event: dict) -> None:
        """Into the kit, on the thread that reads the capture process: one change after the other, and a file somebody holds
        keeps nobody waiting but that process's next line."""
        try:
            self._place.camera_is(*_camera(event))
        except Exception as error:   # noqa: BLE001 - the lesson goes on; the next start asks the kit as it is
            _LOGGER.error(f"where a camera is now could not be stored ({type(error).__name__}: {error})")

    def _stop_tier(self) -> None:
        self._tell_tier("shutdown")

    def _end_session(self) -> None:
        """``session_end`` tells a tier that knows it how little time there is; ``shutdown`` ends every tier the same way,
        without a glide and without a change of torque."""
        self._tell_tier("session_end", budget_s=SESSION_END_BUDGET_S)
        self._tell_tier("shutdown")

    def _tell_tier(self, event: str, **fields) -> None:
        if (tier := self._children.get(ROBOT_TIER)) is not None:
            tier.tell(event, **fields)

    def _kill(self, name: str) -> None:
        if (child := self._children.get(name)) is not None:
            _LOGGER.error(f"the {name} (process {child.process.pid}) did not end in time: it is killed")
            child.kill()

    def _tier_gone(self) -> None:
        self.takes_pictures = True
        self._hops.close()
        self._next_sandbox = None
        if (broker := self._children.get(SANDBOX)) is not None:
            broker.tell("shutdown")

    def _start_capture(self) -> None:
        number = self._machine.capture_number
        control, theirs = channel.pair()
        pictures, sink = multiprocessing.Pipe(duplex=False)
        sink = channel.ChildEnd(sink)
        try:
            self._spawn(CAPTURE, number, self._capture.argv(theirs.number, sink.number), [theirs.number, sink.number],
                        self._place.capture_environment(), control=control)
        except Exception as error:   # noqa: BLE001 - tried again like one that ended
            _LOGGER.error(f"the capture process could not be started ({type(error).__name__})")
            self._post(self._machine.ended, CAPTURE, number)
        finally:
            theirs.close()
            sink.close()
        threading.Thread(target=self.pictures.read, args=(pictures,), daemon=True, name="capture-pictures").start()
        self.tell_the_cameras()

    def _ask_the_leader(self, ask: str, answer: Future) -> None:
        if self._machine.phase is not UP:
            _give(answer, None)
            return
        self._leader_asked += 1
        self._leader_asks[self._leader_asked] = answer
        self._tell_tier("leader", id=self._leader_asked, ask=ask)

    def _ask_capture(self, event: str, answered_by: str, fields: dict, answer: Future) -> None:
        if CAPTURE not in self._children or self._question is not None:
            _give(answer, BUSY if CAPTURE in self._children else None)
            return
        self._question = (answered_by, answer, self._clock.now() + CAPTURE_ANSWER_S)
        self._children[CAPTURE].tell(event, **fields)

    def _answer_question(self, event: Optional[dict]) -> None:
        if self._question is not None:
            _, answer, _ = self._question
            self._question = None
            _give(answer, event)

    def _tell_the_capture_process(self, event: str, **fields) -> None:
        if (capture := self._children.get(CAPTURE)) is not None:
            capture.tell(event, **fields)

    def _bridge_start(self) -> None:
        if not self.takes_pictures:
            _LOGGER.warning("the robot tier takes no pictures: the capture process is not told to send any")
            return
        self._tell_the_capture_process("bridge_start", **self._bridge)

    def _finish(self) -> None:
        self.done.set_result(None)

    _DOES = {ANSWER: _answer, SAY: _say, NOT_BACK: _not_back,
             LOOK: _look, KILL_LOOK: _kill_look, PREPARE: _prepare, START_PAIR: _start_pair,
             STOP_TIER: _stop_tier, END_SESSION: _end_session, TIER_GONE: _tier_gone, DONE: _finish,
             KILL_TIER: lambda self: self._kill(ROBOT_TIER), KILL_ARM_LINK: lambda self: self._kill(ARM_LINK),
             START_CAPTURE: _start_capture, KILL_CAPTURE: lambda self: self._kill(CAPTURE),
             STOP_CAPTURE: lambda self: self._tell_the_capture_process("shutdown"),
             BRIDGE_START: _bridge_start, BRIDGE_STOP: lambda self: self._tell_the_capture_process("bridge_stop")}
