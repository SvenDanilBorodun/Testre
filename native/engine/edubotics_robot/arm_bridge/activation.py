# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm moves when a student says so (spec C, C4-09; owner Q-C6, R6; Appendix 2 T6).

``/edubotics/activate`` and ``/edubotics/activation_state`` as today's agent serves them, with its words; no variable and no
setting makes them unnecessary. The sequence is the way home, and with a leader that is switched on the way to it (``teleop.py``):
then the arm follows. A kit without one is whole, and its activation ends at home; so does one whose leader cannot lead, and the
card says why. ``has_leader`` of an active robot says that the arm follows, of any other that it will. Beside it goes the statement which scene camera this kit has, from the first moment, with
an arm or without one.

A press is answered at once: refused with the reason, or accepted, and the way home goes on in a thread of its own. It may
be what puts the arm under power, and then that is what a refusal is about. Until then the card says how the arm stands: a
robot nobody activated may be stiff or limp, and hands are near it.

**What ends an activation counts more than what it does.** A latch, a board that restarted or a link that is gone makes the
state ``failed`` from whichever thread hears of it, and a way home that is still running then says nothing any more
(``_number``) and does nothing any more (``Home.set_out``, the first thing a press takes). Only the next press clears the
board's latches, and only once the floor and the tower allow the glide, right before it: a refused one leaves them, so no
program moves an arm that no activation has freed. A collision's is one of them (the owner's N7): without a teleoperation every
collision is one of a program, a jog or a way home. A bus fault's clears itself.

**The press wins** (``D-20261225-an-interrupted-motion-is-over``). From its first moment the arm is the way home's
(``Rail.claim``); a motion of the node's is over, as failed, and it is waited for before the arm sets out, for a program that is still
there would go on afterwards from a place where the arm is not. What a student begins meanwhile was planned for an arm on its way, so
it is ended too before the rail opens. The card and the rail are of one mind (``_set``): what is not „aktiv“ moves nothing, so a
second press that comes to nothing takes the first one back. „Aktiv“ says the card only of an arm that this way home has brought
there: when somebody let go of it or stopped it on the way, it is no activated robot."""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Optional

from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import String
from std_srvs.srv import Trigger

from edubotics_robot import texts_de
from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.home import ENDED_WITHIN_S
from edubotics_robot.arm_bridge.link_iface import STOPPED_SINCE
from edubotics_robot.arm_bridge.torque import AGE_S, OVERTAKEN, READING_S
from edubotics_runtime.logger import Logger

agent = driver.agent
CLEARS_ITSELF = frozenset({"bus_fault"})
_LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
_LOGGER = Logger("edubotics_arm_bridge")


class Activation:
    def __init__(self, link, rail, power, motions, home, teleop, readings, looks_up, why_not, at_rest, notice) -> None:
        """``looks_up()``: whether the arm is seen, by a reading that is waited for when the last is an old one. ``why_not(seen)``:
        ``(German, whether the arm is unwell)``, or ``None`` when an activation may begin. ``at_rest()``: the sentence of a robot nobody
        activated. ``notice(code, sentence)``: what a student reads at once."""
        self._link, self._rail, self._power, self._motions, self._home, self._teleop = link, rail, power, motions, home, teleop
        self._readings, self._looks_up, self._why_not, self._at_rest, self._notice = readings, looks_up, why_not, at_rest, notice
        self._press = threading.Lock()           # one at a time; the link's thread never wants it
        self._lock = threading.RLock()           # over a publish too: the order of ``seq`` is the order on the wire
        self._number = 0                         # of what set the state last
        self._about_power = None                 # the ``_number`` of a state that says why the arm has none
        self._seq = 0
        self.state, self.message = agent.STATE_IDLE, agent.MSG_IDLE
        self._step = ""
        self._warning = ""                       # of the way home, beside „aktiv“
        self._say = lambda: None

    def attach(self, node, publish, services, ticks) -> None:
        states = node.create_publisher(String, agent.STATE_TOPIC, _LATCHED)
        statements = node.create_publisher(String, agent.PROFILE_TOPIC, _LATCHED)
        statement = String()
        statement.data = agent.profile_payload(os.environ).decode("utf-8")

        def say() -> None:
            with self._lock:
                self._seq += 1
                if self.state == agent.STATE_IDLE:
                    self.message = self._at_rest()
                message = String()
                leader = self._teleop.follows if self.state == agent.STATE_ACTIVE else self._teleop.wanted
                message.data = json.dumps(agent.state_payload(
                    self.state, self._step, self.message, os.environ["EDUBOTICS_ROBOT_TYPE"], leader, True, self._seq),
                    ensure_ascii=False)
                publish(states, message)

        def again() -> None:
            """Once a second: rosbridge does not always ask for what was said before it came."""
            say()
            publish(statements, statement)
        self._say = say
        node.create_service(Trigger, agent.ACTIVATE_SERVICE, self._on_request, callback_group=services)
        node.create_timer(1.0, again, callback_group=ticks)
        again()

    def _set(self, state: str, message: str, step: str = "", number=None) -> bool:
        """``number``: only if nothing else was set since."""
        with self._lock:
            if number is not None and number != self._number:
                return False
            self._number += 1
            self.state, self.message, self._step = state, message, step
            self._say()
            if state in (agent.STATE_FAILED, agent.STATE_IDLE):
                self._rail.shut(texts_de.NOT_ACTIVATED_DE if state == agent.STATE_IDLE else texts_de.over(self.message))
            return True

    def fail(self, reason_de: str) -> None:
        """The arm needs a new activation; from any thread."""
        self._set(agent.STATE_FAILED, reason_de)

    def _active(self, number=None) -> bool:
        """„Aktiv“, and what it is worth telling beside that: whether the arm follows is asked in the hold that says it."""
        with self._lock:
            return self._set(agent.STATE_ACTIVE, agent.MSG_ACTIVE_TELEOP if self._teleop.follows
                             else self._teleop.gone_de or self._warning or agent.MSG_ACTIVE, number=number)

    def leads(self) -> None:
        """The leader leads now, or does no more; from any thread. A robot that is not active says so with its own state."""
        with self._lock:
            if self.state == agent.STATE_ACTIVE:
                self._active(self._number)
            else:
                self._say()

    def power(self, refused_de: str) -> None:
        """What keeps the arm from its power, or ``""`` once nothing does. Only a state that is about this changes."""
        with self._lock:
            if refused_de and (self.state == agent.STATE_IDLE or self._number == self._about_power):
                self.fail(refused_de)
                self._about_power = self._number
            elif self._number == self._about_power:
                self._set(agent.STATE_IDLE, agent.MSG_IDLE)

    def _on_request(self, _request, response):
        """At once; it waits for the arm's power, for a movement that is just being handed over, and for a PC that stands still."""
        since = self._home.set_out()             # first: a stop that comes while anything below waits is newer than the press
        if self._rail.has_a_run:                 # before the claim, which would end it
            return self._refuse(response, texts_de.RUN_IS_ON_DE)
        if self.state == agent.STATE_ACTIVATING or not self._press.acquire(blocking=False):
            return self._refuse(response, agent.MSG_BUSY)
        over_de, begins = texts_de.ENDED_BY_THE_PRESS_DE if self._motions.under_way() else "", False
        if over_de:                              # first: who waits for a movement's answer has the turn that ``claim`` wants
            self._motions.end(over_de)
        since = self._rail.claim(since, over_de)
        try:
            begins = self._begins(since, over_de, response)
        finally:
            if not begins:                       # else ``_run`` does it
                self._rail.release()
            self._press.release()
        return response

    def _begins(self, since: int, over_de: str, response) -> bool:
        if over_de:
            self._notice("ended_by_the_press", over_de)
        seen = self._looks_up()
        with self._lock:
            if (why := self._why_not(seen)) is not None:
                refused_de, unwell = why
                about_power = self._number == self._about_power
                if unwell:
                    self.fail(refused_de)
                if about_power:
                    self._about_power = self._number
                self._refuse(response, refused_de)
                return False
            self._set(agent.STATE_ACTIVATING, agent.MSG_STEP_HOME, "home")
            number = self._number
        refusal = self._home.begin(since)
        if refusal is OVERTAKEN:
            self._overtaken(number)
        elif refusal is not None:
            with self._lock:
                if self._refused(refusal.sentence_de, number):
                    self._about_power = self._number
        if refusal is not None:
            self._refuse(response, refusal.sentence_de)
            return False
        threading.Thread(target=self._run, args=(number, since, over_de), daemon=True, name="activation").start()
        response.success, response.message = True, agent.MSG_STEP_HOME
        return True

    @staticmethod
    def _refuse(response, refused_de: str):
        response.success, response.message = False, refused_de
        return response

    def _refused(self, reason_de: str, number: int, step: str = "home") -> bool:
        _LOGGER.error(reason_de)
        return self._set(agent.STATE_FAILED, reason_de, step, number)

    def _run(self, number: int, since: int, over_de: str) -> None:
        try:
            try:
                home = self._bring_home(number, since, over_de)
                if home is not None:
                    number = self._follow(number, home)
            finally:
                self._rail.release()             # first: whoever reads „aktiv“ may send the arm something at once
            if home is not None and number is not None and self._active(number):
                _LOGGER.info("the robot is activated")
        except Exception as error:   # noqa: BLE001 - the card must not say „wird aktiviert“ for ever
            _LOGGER.error(f"the activation failed ({type(error).__name__}: {error})")
            self._refused(texts_de.ACTIVATION_FAILED_DE, number)

    def _bring_home(self, number: int, since: int, over_de: str) -> Optional[int]:
        """The number of the way home, once the arm is there (``_warning``: not quite). ``None``: it is not, and the card says why."""
        warning, refused_de = None, texts_de.MOTION_STAYS_DE
        if self._home.clear_the_way(since, over_de):
            glide = self._home.glide(since, self._clear)
            refused_de = glide.refused_de
            if glide.generation is not None:
                warning = self._home.arrived(glide.generation)
                if warning == agent.MSG_NO_JOINTS:
                    refused_de = warning
                elif warning is not None and not self._motions.over(texts_de.NOT_WHILE_ACTIVATING_DE, ENDED_WITHIN_S):
                    refused_de = texts_de.MOTION_STAYS_DE
        if refused_de:
            self._refused(refused_de, number)
            return None
        if warning is None:
            self._overtaken(number)
            return None
        self._warning = warning
        return glide.generation

    def _follow(self, number: int, home: int) -> Optional[int]:
        """The leader's part, if one is there and switched on, and the rail is open. The arm is home, so the robot is active whatever
        becomes of the leader; its card says that beside it. The number of the card since; ``None``: it says why this activation is none."""
        def says(sentence_de: str, step: str) -> None:
            nonlocal number
            with self._lock:
                if self._set(agent.STATE_ACTIVATING, sentence_de, step, number):
                    number = self._number
        start = self._teleop.start(home, says)
        if start is not None and not start.follows:
            if not start.refused_de:
                self._overtaken(number)
                return None
            if not self._stands():
                self._refused(start.refused_de, number, self._step)
                return None
        self._rail.open(home)
        return number

    def _stands(self) -> bool:
        """The arm is seen, is under power, and the board has not stopped it."""
        reading = self._readings.after(time.monotonic() - AGE_S, READING_S)
        return self._power.has_power(reading) and not reading.latches - CLEARS_ITSELF

    def _overtaken(self, number: int) -> None:
        """Something newer let go of the arm, or stopped it, before it was home. What the board stopped for still holds; its own
        word, when it came, stands already (``number``)."""
        newest = self._readings.newest
        standing = sorted(newest.latches - CLEARS_ITSELF) if newest is not None else []
        if standing:
            self._set(agent.STATE_FAILED, self._link.latch_sentence(standing[0]), number=number)
        else:
            self._set(agent.STATE_IDLE, agent.MSG_IDLE, number=number)

    def _clear(self, reading) -> str:
        """What the board stopped for is over, by the student's word; its sentence when it is not. When it has stopped anew since
        ``reading``, nothing was cleared: the glide with the same number is refused too, and that stop says itself what it was."""
        if not (keys := reading.latches - CLEARS_ITSELF):
            return ""
        answer = self._link.clear_latch(keys, reading.stops)
        if answer.code == "busy":                # its answer was lost: the next reading has it
            reading = self._readings.after(time.monotonic(), READING_S)
            if reading is not None and not reading.latches & keys:
                return ""
        return "" if answer.ok or answer.code == STOPPED_SINCE else answer.sentence_de or texts_de.ACTIVATION_FAILED_DE
