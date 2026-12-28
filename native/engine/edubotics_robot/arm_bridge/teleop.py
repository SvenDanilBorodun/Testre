# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The leader leads the arm, or it does not (spec C, C5-02): what a student switches, and what ends it.

**It begins** as the last part of an activation, or with „Leader verbinden“ on a robot that is active; both are a student's press,
and both go ``sync_glide.py``'s way. **It ends** with „Leader abschalten“, with whatever stops the arm, and with a leader that is
gone. Nothing begins it again but the next press.

**The student's switch stands** (``switched_on``): who has switched the leader off for a program and presses „Roboter aktivieren“
gets the way home and no leader, until he switches it on again. And the wish for it stands: „Leader verbinden“ on a robot that has to
be activated first is refused, and the activation brings the leader.

**Whether the arm follows is asked, never remembered** (``follows``, the arm link's own word in ``leader_action.py``): the rail
refuses the node's movements by it, the card and the page show it, and the node's gates hear it.

**A leader that cannot lead costs nobody the robot** (``D-20261227-a-leader-s-fault-costs-no-activation``). One that is broken, or held
where the arm cannot go, ends the way there: the arm is home, the robot is active, and the card says beside that why the leader does not
lead (``gone_de``). One that is gone later ends the same way: the arm link ends the teleoperation, and nothing has latched the board yet:
it holds the arm where the last reading took it, and would latch a second later because none comes any more. So it is put back
into ``hold`` at once, the robot stays active, and „Leader verbinden“ goes on once the cable is back. What does latch the board, a PC
that stood still, the STOP key, a silent servo, is ``Events``' as for every motion and needs the activation; ``why`` has the reason
for its one sentence.

**„Leader prüfen“** reads and moves nothing: the leader in its holder, against the pose the holder has."""

from __future__ import annotations

import math
import threading
from typing import Optional

from edubotics_robot import texts_de
from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.link_iface import Answer, Prepared
from edubotics_robot.arm_bridge.sync_glide import Start, SyncGlide
from edubotics_robot.arm_bridge.torque import OVERTAKEN
from edubotics_runtime.logger import Logger

HOLDER_RAD = 0.05                # of each arm joint: the holder is no precision jig (LEADER-DESIGN-O4 §6.6)
SILENT_S = 0.5                   # no whole reading for so long, while the arm link goes on asking: the leader does not answer
# The arm link ended it by itself, and nothing has latched the board.
GONE = frozenset({"leader_lost", "leader_out_of_range"})
agent = driver.agent
_LOGGER = Logger("edubotics_arm_bridge")


class Teleop:
    def __init__(self, link, readings, rail, power, motions, action, server, closing: threading.Event, *, activated, found, notice,
                 changed) -> None:
        """``action``: ``leader_action.LeaderAction``. ``activated()``: the robot is. ``found(answer)``: what a PREPARE makes of
        the leader. ``notice(code, sentence)``: what a student reads at once. ``changed()``: the card and the station's row say
        something else from now on."""
        self._link, self._rail, self._power, self._motions, self._action = link, rail, power, motions, action
        self._activated, self._found, self._notice, self._changed = activated, found, notice, changed
        self._sync = SyncGlide(link, readings, rail, server, lambda: self.follows, found, closing)
        self._turn = threading.Lock()            # one start or check at a time
        self._starts = False                     # a start has it
        self._ended = ""                         # the arm link's word for the last end
        self.switched_on = True
        self.there = False                       # the arm link has a leader
        self.says_de = ""                        # what a student reads while a start is under way
        self.gone_de = ""                        # why the leader does not lead, on a robot that is active all the same

    def asked_by(self, control, tell):
        """The station's ``leader {id, ask}``, a student's press: answered once it is over, in a thread of its own, for „Stopp“ comes
        while „Leader verbinden“ is under way. ``tell()``: how it is now goes to the station first, or a page that has its answer would
        still show the way there."""
        does = {"enable": self.enable, "disable": self.disable, "check": self.check}

        def answers(event: dict) -> None:
            try:
                answer = does[event["ask"]]()
            except Exception as error:   # noqa: BLE001 - a page waits for it
                _LOGGER.error(f"the leader's {event['ask']} failed ({type(error).__name__}: {error})")
                answer = Answer(False, "failed", texts_de.LEADER_FAILED_DE)
            tell()
            control.send("leader_answer", id=event["id"], ok=answer.ok, message=answer.sentence_de)
        return lambda event: threading.Thread(target=answers, args=(event,), daemon=True, name="leader-asked").start()

    # ── how it is ──────────────────────────────────────────────────────────
    @property
    def follows(self) -> bool:
        return self._action.follows

    @property
    def wanted(self) -> bool:
        """An activation goes on to the leader."""
        return self.there and self.switched_on

    @property
    def leads_nothing(self) -> bool:
        """The leader leads nothing, and no activation is due that would let it."""
        return not self.follows and (self._activated() or not self.wanted)

    @property
    def busy(self) -> bool:
        """A start is under way."""
        return self._starts

    # ── it begins ──────────────────────────────────────────────────────────
    def start(self, since: int, says) -> Optional[Start]:
        """The end of an activation, which has the rail; ``None``: there is no leader, or it is switched off. ``says(sentence, step)``:
        the card."""
        self.gone_de = ""
        if not self.wanted:
            return None
        with self._turn:
            start = self._start(since, says, texts_de.LEADER_HOLD_STILL_DE)
        if start.refused_de:
            _LOGGER.warning(f"the leader does not lead: {start.refused_de}")
            self.gone_de = texts_de.lead_again(start.refused_de)
        return start

    def _start(self, since: int, says, moved_de: str) -> Start:
        def tells(sentence_de: str, step: str) -> None:
            self.says_de = sentence_de
            says(sentence_de, step)
            self._changed()
        self._starts, self._ended, self.gone_de = True, "", ""
        try:                                     # the switch is looked at behind ``_starts``: ``disable`` does it the other way round
            return self._sync.run(since, tells, moved_de) if self.switched_on else Start()
        finally:
            self._starts, self.says_de = False, ""
            self._changed()

    def enable(self) -> Answer:
        """„Leader verbinden“: on a robot that is active the leader leads now, on every other with its next activation."""
        since = self._rail.generation            # first: a stop that comes while anything below waits is newer than the press
        self.switched_on = True
        self._changed()
        if not self._turn.acquire(blocking=False):
            return Answer(False, "not_now", texts_de.LEADER_NOT_NOW_DE)
        try:
            if self.follows:
                return Answer(True, "ok", agent.MSG_ACTIVE_TELEOP)
            if why_de := self._why_not():
                return Answer(False, "not_now", why_de)
            since = self._rail.claim(since, why_de=texts_de.LEADER_BEGINS_DE)
            try:
                start = self._start(since, lambda *_: None, texts_de.LEADER_MOVED_AGAIN_DE)
            finally:
                self._rail.release()
        finally:
            self._turn.release()
        if start.follows:
            return Answer(True, "ok", agent.MSG_ACTIVE_TELEOP)
        return Answer(False, "refused", start.refused_de) if start.refused_de else OVERTAKEN

    def _why_not(self) -> str:
        """Why the leader does not get the arm now; empty: it may."""
        if why_de := self._whose_de():
            return why_de
        if not self._activated():
            return texts_de.ACTIVATE_FIRST_DE
        return texts_de.LOCK_THE_ARM_FIRST_DE if self._power.wanted() else ""

    def _whose_de(self) -> str:
        """Who has the arm now, for whoever wants it; empty: nobody. Only to read the leader the rail is claimed as well, and a claim
        ends a cloud run."""
        if self._rail.claimed:
            return texts_de.LEADER_NOT_NOW_DE
        if self._motions.under_way():
            return texts_de.PROGRAM_HAS_THE_ARM_DE
        return texts_de.RUN_HAS_THE_ARM_DE if self._rail.has_a_run else ""

    # ── it ends ────────────────────────────────────────────────────────────
    def disable(self) -> Answer:
        """„Leader abschalten“, and „Stopp“ while a start is under way: at once. What it says of the arm it has seen."""
        self.switched_on, self.gone_de = False, ""
        seen = True
        if self.follows or self._starts:
            mine = self._rail.interrupted()      # a start that is under way sees it
            answer = self._link.teleop_off()
            seen = self._rail.comes_to_rest(mine) and not self.follows           # on the way to the leader as well
            if not seen:
                _LOGGER.warning(f"the teleoperation was switched off ({answer.code}), and nobody has seen the arm stand")
        self._changed()
        return Answer(True, "ok", texts_de.LEADER_IS_OFF_DE) if seen else Answer(False, "stop_lost", texts_de.LEADER_OFF_UNSEEN_DE)

    def on_teleop_state(self, teleop) -> None:
        """On the link's thread."""
        followed = self.follows
        self._action.on_teleop_state(teleop)
        if teleop.state == "lost":
            self._ended = teleop.code
            if followed and teleop.code in GONE:
                threading.Thread(target=self._link.teleop_off, daemon=True, name="teleop-off").start()
                self._is_gone(teleop.sentence_de)
        if followed != self.follows:
            self._changed()

    def on_event(self, event) -> bool:
        """Whether that was the end of the teleoperation and is told already: of a leader that stands where the arm cannot go the
        arm link's event names the joint, its state does not."""
        if event.code != self._ended or event.code not in GONE:
            return False
        self._is_gone(event.sentence_de)
        return True

    def _is_gone(self, sentence_de: str) -> None:
        if sentence_de and not self.gone_de:
            self.gone_de = texts_de.lead_again(sentence_de)
            self._notice(self._ended, self.gone_de)
            self._changed()

    def on_link_state(self, state) -> None:
        self.there = state.leader == "ok"
        self._action.on_link_state(state)

    def why(self, latch: str, sentence_de: str) -> str:
        """What a student reads of a latch that ended the teleoperation: the board knows that no reading came, not why."""
        if latch != "teleop_lost":
            return sentence_de
        if self._ended == "engine_silent":
            return texts_de.PC_STOOD_STILL_DE
        return texts_de.LEADER_SILENT_DE if self._action.silent_s > SILENT_S else texts_de.TELEOP_LOST_DE

    # ── „Leader prüfen“ ────────────────────────────────────────────────────
    def check(self) -> Answer:
        """Reads the leader and moves nothing. One that leads is read already, and the PREPARE before that has looked at its servos."""
        if self.follows:
            position = self._action.position
        else:
            if why_de := self._whose_de():
                return Answer(False, "not_now", why_de)
            if not self._turn.acquire(blocking=False):
                return Answer(False, "not_now", texts_de.LEADER_NOT_NOW_DE)
            try:
                found = self._prepares()
            finally:
                self._turn.release()
            if not found.answer.ok:
                return found.answer
            position = found.leader
        if position is None:
            return Answer(False, "not_now", texts_de.LEADER_NOT_NOW_DE)
        off = [abs(q - home) for q, home in zip(position, driver.node.HOME_JOINTS_RAD)]
        joint = max(range(len(off)), key=off.__getitem__)
        if off[joint] <= HOLDER_RAD:
            return Answer(True, "ok", texts_de.LEADER_IS_RIGHT_DE)
        return Answer(False, "off", texts_de.LEADER_IS_OFF_BY_DE.format(joint=joint + 1, degrees=round(math.degrees(off[joint]))))

    def _prepares(self) -> Prepared:
        """Not beside a movement of the node's: the arm link does one request after the other."""
        self._rail.claim(self._rail.generation, why_de=texts_de.LEADER_IS_CHECKED_DE)
        try:
            found = self._link.teleop_prepare()
            self._link.teleop_off()              # nobody goes on reading it
            self._found(found.answer)
            return found
        finally:
            self._rail.release()
