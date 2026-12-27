# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the arm reports, and where a student reads it (spec C, C4-09; SPEC-B §8.4).

One way for every code: whatever spec B shows has its German sentence, and that sentence goes, unchanged, to the page as a
notice (``/task/status``, once in five seconds for a code) and into the Protokoll. What concerns the arm for longer than a
moment stands in two more places: the arm rows of the System page (``Rows``) and the activation's state. There is no
``/edubotics/arm_events``: no page would read it.

What is this module's own: a leader that is not there is no fault (owner R6), so its row says it without a sentence. A board
that restarts says so with ``boot``, which spec B does not show; the sentence is ours, and ``restart_hold``'s takes its place
when the board found the arm under power and nothing was moving, for then nobody was told ours. A ``boot`` before the first
reading is the bridge meeting the board. A link that was there and is ``connecting`` is being mended, a second or less; after
``MENDED_S`` it is a board that is not there, and the one it left has stopped a cloud run's arm by itself. Before the first ``ok``
it is a start that takes its time.

A latch is in every reading, its event comes once: the event has the better sentence and comes first, the reading is there
when the event was lost. Either ends a cloud run and the activation. When both were lost, a bus fault that has healed or a second press
of a key that had latched already, the board's count of its stops is another one (``Sample.stops``). A student's own „Stopp“ does not
raise that count: it means that the board stopped by itself, and that the asker did not know.

**A cloud run that ends with it says so itself**, in the box of its own end (``_end_inference``), which names the way on too: then the
arm's sentence is on the card and in the Protokoll, and in no second box. And a setpoint that was refused is news while the run goes
on; the rows that lay on their way when it ended are refused as well, and that „the motion goes on with the next command“ is not so.

**A motion that was interrupted is over** (``over``; ``D-20261225-an-interrupted-motion-is-over``): one place for whatever
interrupts, the board, the cable, a movement that did not arrive, a second without a heartbeat, somebody else at the torque. The rail
is shut until the next activation, the node's motion ends as failed, the board stops (``Rail.watch``), the card says so, and the
student reads one sentence, the same in every place. What only follows from the first says nothing anywhere (``FOLLOWS``). What
concerns an arm that needs an activation anyway shuts the rail whether or not something moved; the rest only when one of the node's
motions was under way (``Motions.under_way``), so a PC that stands still for a second in between costs nobody an activation.

Most of it runs on the link's thread. Nothing here waits: the notice, the state and a run's end are handed over, the node's motion
is ended from a thread of its own, and the rows go to the station from another, since a pipe to a process that stands still holds
whoever writes into it."""

from __future__ import annotations

import threading
import time
from typing import Optional

from physical_ai_interfaces.msg import TaskStatus

from edubotics_robot import texts_de
from edubotics_robot.arm_bridge.link_iface import STOPPED_SINCE, Answer, Event, LinkState, Sample
from edubotics_robot.arm_bridge.rail import CLAIMED, SHUT
from edubotics_robot.arm_bridge.torque import READING_S
from edubotics_runtime.logger import Logger

SAID_AGAIN_S = 5.0
JUST_NOW_S = 1.0                                 # what a student was told so lately need not be said again in other words
MENDED_S = 2.0
ROWS_S = 0.5                     # the count of half readings can change a hundred times a second
SAID_S = 2.0                     # the station wants a word every 5 s (``arm_watch.WORD_S``)
FRESH_S = 1.0
NO_LEADER = "leader_absent"
LEADERS_FAULT = frozenset({"leader_fingerprint", "leader_torqued", "follower_on_leader_port"})     # not where it stands, nor a slow PC
FOLLOWS = frozenset({"traj_aborted", "link_lost", "restart_hold", STOPPED_SINCE})      # from a cable that was out, a board that restarted, a stop
# Their sentences ask the student to try again, and that is not so here. „ok“: overtaken, and nothing of it ran.
LOST_ON_THE_WAY = frozenset({"busy", "session", "link_stale", "ok"})
RUN_ENDS_WITH = {"setpoint_lost": texts_de.CLOUD_ARM_LINK_LOST_DE, "restart_hold": texts_de.ARM_BOARD_RESTARTED_DE}
_LOGGER = Logger("edubotics_arm_bridge")


class Events:
    def __init__(self, link, server, rail, motions, activation, teleop, readings, changed) -> None:
        self._link, self._server, self._rail, self._motions = link, server, rail, motions
        self._activation, self._teleop, self._readings, self._changed = activation, teleop, readings, changed
        self.link_state: Optional[LinkState] = None
        self.verdicts = {"follower": ("connecting", ""), "leader": (NO_LEADER, "")}      # (code, sentence)
        self.bus_fault_de = ""                   # which servo does not answer, while that is so
        self._mending_since: Optional[float] = None
        self._latches: frozenset = frozenset()
        self._stops: Optional[int] = None        # the board's count, by the last reading
        self._explained = False                  # an event or a latch has said why the next one may be another
        self._beaten = False                     # by the last reading
        self._said: dict = {}
        self._spoke_at = float("-inf")           # when a student was last told something
        self._told = False                       # a student has read why the rail is shut
        self._leader_de = ""                     # what is wrong with the leader the arm link cannot use, once told

    # ── what a student reads ───────────────────────────────────────────────
    def notice(self, code: str, sentence_de: str, box: bool = True) -> None:
        now = time.monotonic()
        if not sentence_de or now - self._said.get(code, float("-inf")) < SAID_AGAIN_S:
            return
        self._said[code] = self._spoke_at = now
        _LOGGER.warning(sentence_de if sentence_de.startswith("[") else f"[WARNUNG] {sentence_de}")     # protokoll.MARKERS
        communicator = getattr(self._server(), "communicator", None) if box else None
        if communicator is not None:             # a page takes a status with an error as a message and nothing more
            communicator.publish_status(status=TaskStatus(phase=TaskStatus.READY, error=sentence_de))

    # ── the end of a motion ────────────────────────────────────────────────
    def over(self, code: str, sentence_de: str, cloud_de=None, quiet: bool = False, since=None) -> int:
        """From any thread. ``cloud_de``: a cloud run is over with it, and why. ``quiet``: the card says it, and nobody else.
        ``since`` and the number it gives: ``Rail.interrupted``."""
        told = self._told and self._rail.is_interrupted              # and nothing has moved the arm since
        follows = told and code in FOLLOWS
        sentence_de = self._rail.shut_de if follows else texts_de.over(sentence_de)
        ends_a_run = cloud_de is not None and getattr(self._server(), "_cloud_run", None) is not None
        mine = self._rail.interrupted(cloud_de and texts_de.over(cloud_de), sentence_de, since)
        threading.Thread(target=self._end_it, args=(sentence_de,), daemon=True, name="motion-over").start()
        self._activation.fail(sentence_de)
        self._told = told or not quiet
        if not quiet and not follows:
            self.notice(code, sentence_de, box=not ends_a_run)       # last: a node on its way out may no longer publish
        return mine

    def _end_it(self, sentence_de: str) -> None:
        if self._rail.shut_de:                   # else this thread came late, and what moves the arm now is another motion
            self._motions.end(texts_de.plain(sentence_de))

    def broken(self, answer: Answer) -> None:
        """A movement did not reach the arm, or the stop of one did not. In the thread that sent it: when this returns the node's own
        flags are set, and its sender looks at them before it does anything else."""
        if answer.code == STOPPED_SINCE:
            self._readings.after(time.monotonic(), READING_S)            # whatever stopped the arm says so itself, by then
        sentence_de = answer.sentence_de if answer.code == CLAIMED else self._rail.shut_de
        if not sentence_de:
            sentence_de = texts_de.over(self._why(answer) or texts_de.PIECE_LOST_DE)
            self.over(answer.code, sentence_de)
        elif answer.code in (CLAIMED, SHUT) and time.monotonic() - self._spoke_at > JUST_NOW_S:
            self._said.pop(answer.code, None)    # each press sends one movement that is refused: that cannot flood a page
            self.notice(answer.code, sentence_de)            # the one box a student gets, whatever was refused
        self._motions.end(texts_de.plain(sentence_de))

    def _why(self, answer: Answer) -> str:
        if answer.code == "torque_off":
            return texts_de.NO_POWER_DE
        if answer.code == "link_lost":
            return self._link.latch_sentence("link_lost")
        return "" if answer.code in LOST_ON_THE_WAY else answer.sentence_de

    def left_alone(self) -> None:
        """The board had no heartbeat for a second. While it moves it latches that itself; between two movements, or when the
        program was waiting for something, it only holds, and the program would go on by itself."""
        if self._motions.under_way():
            self.over("link_lost", self._link.latch_sentence("link_lost"))

    # ── what the link says ─────────────────────────────────────────────────
    def on_event(self, event: Event) -> None:
        _LOGGER.info(f"the arm reports {event.code}")
        if event.code == "boot":
            self._explained = True
            if self._readings.newest is not None:
                self.over(event.code, texts_de.ARM_BOARD_RESTARTED_DE, texts_de.ARM_BOARD_RESTARTED_DE,
                          quiet=not self._motions.under_way())
            return
        if event.latch == "bus_fault":
            self.bus_fault_de = event.sentence_de
        if event.latch is not None:
            self._latches |= {event.latch}
            self._latched(event.latch, event.code, event.sentence_de)
        elif event.code == "traj_aborted":
            if not self._rail.is_stopped:        # else it is what the student has stopped, and its end is no news
                self.over(event.code, event.sentence_de)
        elif event.code == "setpoint_refused" and not self._rail.in_setpoint:
            return
        elif not self._teleop.on_event(event):
            if event.code in LEADERS_FAULT:      # said again behind every link state, for whoever comes later
                self.leader_is(Answer(False, event.code, event.sentence_de))
                if event.sentence_de == self._leader_de:
                    return
                self._leader_de = event.sentence_de
            self.notice(event.code, texts_de.SERVOS_ANSWER_AGAIN_DE if event.code == "bus_ok" else event.sentence_de)

    def on_sample(self, sample: Sample) -> None:
        self.bus_fault_de = ""                   # this is a reading of all six
        new, self._latches = sample.latches - self._latches, sample.latches
        for latch in sorted(new):
            self._latched(latch, latch, self._link.latch_sentence(latch))
        stops, self._stops = self._stops, sample.stops
        if stops not in (None, sample.stops) and not self._explained:            # of a latch that stands: it was set once more
            why_de = self._link.latch_sentence(min(sample.latches)) if sample.latches else self._link.stopped_sentence()
            self.over(STOPPED_SINCE, why_de, why_de)
        self._explained = False
        self._beaten, was_beaten = sample.beaten, self._beaten
        if was_beaten and not sample.beaten:
            self.left_alone()

    def _latched(self, latch: str, code: str, sentence_de: str) -> None:
        self._explained = True
        sentence_de = self._teleop.why(latch, sentence_de)
        self.over(code, sentence_de, RUN_ENDS_WITH.get(latch, sentence_de))

    def on_link_state(self, state: LinkState) -> None:
        before, self.link_state = self.link_state, state
        _LOGGER.info(f"the arm link: follower {state.follower}, leader {state.leader} ({state.code})")
        if state.leader == "ok":
            self._leader_de = ""
        about_the_leader = state.follower == "ok" and state.code.startswith("leader_") and state.code != NO_LEADER
        if state.leader != "ok":
            leader = (state.code, state.sentence_de) if about_the_leader else (NO_LEADER, "")
        else:                                    # one that was there keeps what a PREPARE found
            leader = self.verdicts["leader"] if before is not None and before.leader == "ok" else ("ok", "")
        self.verdicts = {"follower": ("ok", "") if state.follower == "ok" else (state.code, state.sentence_de), "leader": leader}
        if state.follower == "connecting":
            if before is not None and before.follower == "ok":
                self._mending_since = time.monotonic()
        else:
            self._mending_since = None
            if state.follower != "ok" and (before is None or before.follower != state.follower or before.code != state.code):
                self._lost(state.code, state.sentence_de)
        if about_the_leader:
            self.notice(state.code, state.sentence_de)
        self._changed()

    def leader_is(self, answer: Answer) -> None:
        """What a PREPARE made of the leader's servos: its row says so until the next one, or until another leader is there."""
        if answer.ok or answer.code in LEADERS_FAULT:
            self.verdicts = {**self.verdicts, "leader": (answer.code, answer.sentence_de)}
            self._changed()

    def _lost(self, code: str, sentence_de: str) -> None:
        if code in LOST_ON_THE_WAY:              # it was being mended for too long
            sentence_de = self._link.latch_sentence("link_lost")
        self.over(code, sentence_de, texts_de.CLOUD_ARM_LINK_LOST_DE)

    def tick(self) -> None:
        since = self._mending_since
        if since is not None and time.monotonic() - since > MENDED_S:
            self._mending_since = None
            state = self.link_state
            self._lost(state.code, state.sentence_de)


class Rows:
    """The arm rows of the station's ``/status``, and whether somebody holds the arm: ``arm_state`` on the control channel, whole
    (``Supervisor``'s docstring has the table, ``arm_watch.py`` what it means). What is new is said when ``changed`` says so or
    this finds it, twice a second, and what is not new every ``SAID_S``: the station takes a tier that is silent for one that
    holds nothing. So this goes on until the process ends, whatever the node still does."""

    def __init__(self, control, compose) -> None:
        self._control, self._compose = control, compose
        self._look, self._told = threading.Event(), threading.Event()
        self._row: Optional[dict] = None
        self._said_at = float("-inf")
        self._asked = self._served = 0           # ``tell_now``, by number: a row on its way may be older
        self._faults = 0
        self.over = False                        # a test's process goes on

    def start(self) -> None:
        """Once every part of the bridge is there."""
        threading.Thread(target=self._run, daemon=True, name="arm-rows").start()

    def changed(self) -> None:
        self._look.set()

    def tell_now(self, within_s: float) -> Optional[dict]:
        """The row as it is now, once its line is on the way: before whatever is done after this. ``None``: the pipe is full, and
        nobody has read from it for long."""
        self._asked = mine = self._asked + 1
        self._look.set()
        end = time.monotonic() + within_s
        while self._served < mine and (left := end - time.monotonic()) > 0:
            self._told.wait(left)
            self._told.clear()
        return self._row if self._served >= mine else None

    def _run(self) -> None:
        while not self.over:
            self._look.clear()
            try:
                self._say()
            except Exception as error:   # noqa: BLE001 - without this thread the station hears of the arm no more
                self._faults += 1
                if self._faults == 10 ** (len(str(self._faults)) - 1):               # the first, the tenth, the hundredth
                    _LOGGER.error(f"how the arm is could not be said ({type(error).__name__}: {error}), {self._faults} times "
                                  "so far; it is tried again")
            self._look.wait(ROWS_S)

    def _say(self) -> None:
        serves, row, now = self._asked, self._compose(), time.monotonic()
        if row != self._row or now - self._said_at >= SAID_S:
            self._control.send("arm_state", **row)
            self._row, self._said_at = row, now
        self._served = serves
        self._told.set()
