# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""From where the arm stands to where the leader stands, and then it follows (spec C, C5-02).

PREPARE says where the leader stands and how fast it moves. One that is close already is followed at once: in its holder it is,
and nobody waits for a glide that goes nowhere. Else the arm goes there first, slowly, on the node's own ladder over the table and
beside the camera tower (``guarded_glide.py``), and only to a leader that stands still, for one that moves is somewhere else when
the arm arrives. Close is measured from what the servos are told, and the glide begins there (``readings.begins_at``): the arm hangs
a little below that, and would drop by as much again. Then PREPARE once more, and ``teleop_on``: the arm link follows only a leader within its own bound of the arm,
and looks three times (``D-20261224-first-step-of-a-teleop-start``).

**What may be better in a moment is tried again**, ``1 + SYNC_RETRIES`` times in all: the leader has moved meanwhile, or a PC that
was busy had no fresh reading. Everything else ends it with its own sentence, spec B's for its codes. A leader that is not limp is
one of those: it is shown and never repaired.

**That the arm follows is the arm link's own word** (``follows``), never the answer alone: an answer that got lost says „busy“, and
the arm may follow all the same (SPEC-B §8.12). Whatever ends otherwise ends with ``teleop_off``: nobody goes on reading the leader,
and no start comes true after the student has read that there is none.

``since`` is ``Rail.generation``, as on the way home: what stops the arm, or takes it, wins at every moment."""

from __future__ import annotations

import threading
import time
from typing import NamedTuple

from edubotics_robot import texts_de
from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.home import AT_REST_S
from edubotics_robot.arm_bridge.link_iface import MOVING, STOPPED_SINCE, Answer, Prepared
from edubotics_robot.arm_bridge.rail import still
from edubotics_robot.arm_bridge.readings import begins_at
from edubotics_robot.arm_bridge.torque import READING_S
from edubotics_runtime.logger import Logger

LEADER_STILL_RAD_S = 0.05        # of every joint; ASSUMED, as the next one (native/bench/unmeasured.json, X12)
LEADER_STILL_WAIT_S = 5.0
CLOSE_RAD = 0.05                 # of every joint: the arm follows from where it stands
ARRIVED_RAD = 0.30               # the arm link's own bound: further off after the glide, and something held the arm
SYNC_RETRIES = 2
LOOKS_S = 0.05                   # so often it looks whether something newer has the arm
WORD_S = 1.0                     # the arm link's word that the arm follows comes before its answer; so long behind a lost one
AGAIN = frozenset({"teleop_not_synced", "teleop_prepare_stale", "leader_lost", "busy"})
SYNC, TELEOP = "sync", "teleop"  # the activation's steps
agent = driver.agent
_LOGGER = Logger("edubotics_arm_bridge")


class Start(NamedTuple):
    """``follows``: the arm does. ``refused_de``: it does not, and why. Neither: something newer stopped the arm, or has it."""

    follows: bool = False
    refused_de: str = ""


class _Over(Exception):
    """This start is, with this sentence; without one something newer has the arm."""

    def __init__(self, refused_de: str = "") -> None:
        self.refused_de = refused_de


class _Moves(Exception):
    """The leader does, and the arm never found it where it had been."""


class _Again(Exception):
    """It may be better in a moment."""

    def __init__(self, answer: Answer) -> None:
        self.answer = answer


def furthest(a, b) -> float:
    return max(abs(x - y) for x, y in zip(a, b))


def within_reach(position) -> list:
    """Where the arm can go: no joint beyond its end, as the relay holds every reading of the leader's."""
    return [min(max(q, low), high) for q, (low, high) in zip(position, driver.node.JOINT_LIMITS_RAD)]


class SyncGlide:
    def __init__(self, link, readings, rail, server, follows, found, closing: threading.Event) -> None:
        """``server()``: the node, which plans the way. ``follows()``: the arm link says that the arm does. ``found(answer)``
        hears what each PREPARE makes of the leader."""
        self.link, self.readings, self.rail, self.server = link, readings, rail, server
        self.follows, self.found, self.closing = follows, found, closing

    def run(self, since: int, says, moved_de: str) -> Start:
        """``says(sentence, step)``: what a student reads meanwhile. ``moved_de``: what he reads when the leader never stood
        still. Whoever calls has the rail to himself (``Rail.claim``)."""
        start = Start()
        try:
            _Way(self, since, says).leads_to_following()
            start = Start(follows=True)
        except _Moves:
            start = Start(refused_de=moved_de)
        except _Over as over:
            start = Start(refused_de=over.refused_de)
        finally:
            if not start.follows:
                self.link.teleop_off()
        return start


class _Way:
    """One start, from the press to the arm link's word."""

    def __init__(self, of: SyncGlide, since: int, says) -> None:
        self._of, self._since, self._says = of, since, says

    def leads_to_following(self) -> None:
        self._says(agent.MSG_STEP_SYNC, SYNC)
        left = SYNC_RETRIES
        while True:
            try:
                return self._tries()
            except _Again as again:
                code, sentence_de = again.answer.code, again.answer.sentence_de
            _LOGGER.info(f"the arm does not follow yet ({code}), {left} tries are left")
            if not left:
                raise _Moves() if code == "teleop_not_synced" else _Over(sentence_de or texts_de.TELEOP_LOST_DE)
            left -= 1
            self._says(texts_de.LEADER_HOLD_STILL_DE if code == "teleop_not_synced" else agent.MSG_STEP_RESYNC, SYNC)

    def _tries(self) -> None:
        leader = self._prepares()
        if furthest(begins_at(self._reads()), within_reach(leader.leader)) > CLOSE_RAD:
            self._goes(within_reach(self._once_it_is_still(leader).leader))
            self._prepares()
        self._begins()

    def _nothing_newer(self) -> None:
        if self._of.rail.generation != self._since or self._of.closing.is_set():
            raise _Over()

    def _reads(self):
        reading = self._of.readings.after(time.monotonic(), READING_S)
        self._nothing_newer()
        if reading is None:
            raise _Over(agent.MSG_NO_JOINTS)
        return reading

    def _prepares(self) -> Prepared:
        prepared = self._of.link.teleop_prepare()
        self._of.found(prepared.answer)
        self._nothing_newer()
        self._or_else(prepared.answer)
        return prepared

    @staticmethod
    def _or_else(answer: Answer) -> None:
        if answer.code in AGAIN:
            raise _Again(answer)
        if not answer.ok:
            raise _Over("" if answer.code == STOPPED_SINCE else answer.sentence_de)      # that stop says itself what it was

    def _once_it_is_still(self, leader: Prepared) -> Prepared:
        end, moves = time.monotonic() + LEADER_STILL_WAIT_S, False
        while max(leader.speed) > LEADER_STILL_RAD_S:
            if time.monotonic() >= end:
                raise _Moves()
            moves = True
            self._says(texts_de.LEADER_HOLD_STILL_DE, SYNC)
            leader = self._prepares()
        if moves:
            self._says(agent.MSG_STEP_SYNC, SYNC)
        return leader

    def _goes(self, target: list) -> None:
        reading = self._reads()
        points = self._plans(begins_at(reading), target)
        generation, refusal = self._of.rail.glide(points, self._since, reading.stops, "sync_glide")
        if generation is None:
            raise _Over("" if refusal is None else refusal.sentence_de)
        self._since, over = generation, time.monotonic() + points[-1][0]
        while (left := over - time.monotonic()) > 0:
            self._of.closing.wait(min(left, LOOKS_S))
            self._nothing_newer()
        rests = still()
        self._of.readings.after(over, AT_REST_S, lambda sample: sample.state not in MOVING and rests(sample))
        if furthest(self._reads().position, target) > ARRIVED_RAD:
            raise _Over(texts_de.FOLLOWER_HELD_UP_DE)

    def _plans(self, start, target) -> list:
        from physical_ai_server.workflow import home_planner
        from physical_ai_server.workflow.handlers.motion import WorkflowError

        try:
            return self._of.server().plan_guarded_glide(start, target)
        except home_planner.FloorRefusal:
            raise _Over(texts_de.LEADER_TOO_LOW_DE) from None
        except home_planner.TowerRefusal as refused:
            raise _Over(texts_de.LEADER_AT_THE_TOWER_DE if refused.reason == "too_close" else str(refused)) from None
        except WorkflowError as refused:
            raise _Over(str(refused)) from None

    def _begins(self) -> None:
        self._says(agent.MSG_STEP_TELEOP, TELEOP)
        stops = self._of.readings.stops          # before the rail is looked at (``Readings.stops``)
        self._nothing_newer()
        answer = self._of.link.teleop_on(stops)
        end = time.monotonic() + (WORD_S if answer.ok or answer.code == "busy" else 0.0)
        while not self._of.follows():
            if time.monotonic() >= end:
                self._nothing_newer()
                self._or_else(Answer(False, "busy") if answer.ok else answer)
            self._of.closing.wait(0.005)
