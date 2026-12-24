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
when the board found the arm under power. A ``boot`` before the first reading is the bridge meeting the board. A link
that was there and is ``connecting`` is being mended, a second or less; after ``MENDED_S`` it is a board that is not there,
and the one it left has stopped a cloud run's arm by itself. Before the first ``ok`` it is a start that takes its time.

A latch is in every reading, its event comes once: the event has the better sentence and comes first, the reading is there
when the event was lost. Either ends a cloud run, and any but a collision's ends the activation.

All of it runs on the link's thread. Nothing here waits: the notice, the state and a run's end are handed over, and the rows
go to the station from a thread of their own, since a pipe to a process that stands still holds whoever writes into it."""

from __future__ import annotations

import threading
import time
from typing import Optional

from physical_ai_interfaces.msg import TaskStatus

from edubotics_robot import texts_de
from edubotics_robot.arm_bridge.link_iface import Answer, Event, LinkState, Sample
from edubotics_runtime.logger import Logger

SAID_AGAIN_S = 5.0
MENDED_S = 2.0
TOLD_S = 1.0                     # a station that lives takes a line within a millisecond
ROWS_S = 0.5                     # the count of half readings can change a hundred times a second
FRESH_S = 1.0
NO_LEADER = "leader_absent"
RUN_ENDS_WITH = {"setpoint_lost": texts_de.CLOUD_ARM_LINK_LOST_DE, "restart_hold": texts_de.ARM_BOARD_RESTARTED_DE}
_LOGGER = Logger("edubotics_arm_bridge")


class Events:
    def __init__(self, link, server, rail, activation, readings, changed) -> None:
        self._link, self._server, self._rail = link, server, rail
        self._activation, self._readings, self._changed = activation, readings, changed
        self.link_state: Optional[LinkState] = None
        self.verdicts = {"follower": ("connecting", ""), "leader": (NO_LEADER, "")}      # (code, sentence)
        self.bus_fault_de = ""                   # which servo does not answer, while that is so
        self._mending_since: Optional[float] = None
        self._latches: frozenset = frozenset()
        self._said: dict = {}

    # ── what a student reads ───────────────────────────────────────────────
    def notice(self, code: str, sentence_de: str) -> None:
        now = time.monotonic()
        if not sentence_de or now - self._said.get(code, float("-inf")) < SAID_AGAIN_S:
            return
        self._said[code] = now
        _LOGGER.warning(sentence_de if sentence_de.startswith("[") else f"[WARNUNG] {sentence_de}")     # protokoll.MARKERS
        communicator = getattr(self._server(), "communicator", None)
        if communicator is not None:             # a page takes a status with an error as a message and nothing more
            communicator.publish_status(status=TaskStatus(phase=TaskStatus.READY, error=sentence_de))

    def refused(self, answer: Answer) -> None:
        """A message of the rail the board did not take. A limp arm is one a student is holding: that is no fault."""
        if answer.code == "torque_off":
            if time.monotonic() - self._said.get("limp", float("-inf")) >= SAID_AGAIN_S:
                self._said["limp"] = time.monotonic()
                _LOGGER.info("a motion was dropped: the arm has no power")
        else:
            self.notice(answer.code, answer.sentence_de)

    # ── what the link says ─────────────────────────────────────────────────
    def on_event(self, event: Event) -> None:
        _LOGGER.info(f"the arm reports {event.code}")
        if event.code == "boot":
            if self._readings.newest is not None:
                self._latches = frozenset()
                self._rail.interrupted(texts_de.ARM_BOARD_RESTARTED_DE)
                self._activation.fail(texts_de.ARM_BOARD_RESTARTED_DE)
            return
        if event.latch == "bus_fault":
            self.bus_fault_de = event.sentence_de
        if event.latch is not None:
            self._latches |= {event.latch}
            self._latched(event.latch, event.sentence_de)
        self.notice(event.code, event.sentence_de)           # last: a node on its way out may no longer publish

    def on_sample(self, sample: Sample) -> None:
        self.bus_fault_de = ""                   # this is a reading of all six
        new, self._latches = sample.latches - self._latches, sample.latches
        for latch in sorted(new):
            self._latched(latch, self._link.latch_sentence(latch))

    def _latched(self, latch: str, sentence_de: str) -> None:
        self._rail.interrupted(RUN_ENDS_WITH.get(latch, sentence_de))
        if latch != "collision":
            self._activation.fail(sentence_de)

    def on_link_state(self, state: LinkState) -> None:
        before, self.link_state = self.link_state, state
        _LOGGER.info(f"the arm link: follower {state.follower}, leader {state.leader} ({state.code})")
        about_the_leader = state.follower == "ok" and state.code.startswith("leader_") and state.code != NO_LEADER
        self.verdicts = {
            "follower": ("ok", "") if state.follower == "ok" else (state.code, state.sentence_de),
            "leader": ("ok", "") if state.leader == "ok" else (state.code, state.sentence_de) if about_the_leader
            else (NO_LEADER, "")}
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

    def _lost(self, code: str, sentence_de: str) -> None:
        self._rail.interrupted(texts_de.CLOUD_ARM_LINK_LOST_DE)
        self._activation.fail(sentence_de)
        self.notice(code, sentence_de)

    def tick(self) -> None:
        since = self._mending_since
        if since is not None and time.monotonic() - since > MENDED_S:
            self._mending_since = None
            state = self.link_state
            self._lost(state.code, state.sentence_de)


class Rows:
    """The arm rows of the station's ``/status``: ``arm_state`` on the control channel, whole, whenever something of it is
    new (``Supervisor``'s docstring has the table). The ports stay what the last look at the arms said."""

    def __init__(self, control, compose, closing: threading.Event) -> None:
        self._control, self._compose, self._closing = control, compose, closing
        self._new, self._now, self._told = threading.Event(), threading.Event(), threading.Event()
        self._sent: Optional[dict] = None
        self._asked = self._served = 0           # ``tell_now``, by number: a row on its way may be older
        threading.Thread(target=self._run, daemon=True, name="arm-rows").start()

    def changed(self) -> None:
        self._new.set()

    def tell_now(self) -> bool:
        """Whether the station has the row as it is now; one that takes nothing for ``TOLD_S`` has it not."""
        self._asked = mine = self._asked + 1
        self._now.set()
        self._new.set()
        end = time.monotonic() + TOLD_S
        while self._served < mine and (left := end - time.monotonic()) > 0:
            self._told.wait(left)
            self._told.clear()
        return self._served >= mine

    def _run(self) -> None:
        while not self._closing.is_set():
            self._new.wait()
            self._new.clear()
            self._now.clear()
            serves = self._asked
            row = self._compose()
            if row != self._sent:
                self._sent = row
                self._control.send("arm_state", **row)
            self._served = serves
            self._told.set()
            self._now.wait(ROWS_S)
