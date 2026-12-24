# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm moves when a student says so (spec C, C4-09; owner Q-C6, R6; Appendix 2 T6).

``/edubotics/activate`` and ``/edubotics/activation_state`` as today's agent serves them, with its words; no variable and no
setting makes them unnecessary. The sequence is the way home alone: the leader joins with C5-02, and until then the state
says ``has_leader: false`` whatever is plugged in, because the page would say that the arm follows it. Beside it goes the
statement which scene camera this kit has, from the first moment, with an arm or without one.

A press is answered at once: refused with the reason, or accepted, and the way home goes on in a thread of its own. It may
be what puts the arm under power, and then that is what a refusal is about. Until then the card says how the arm stands: a
robot nobody activated may be stiff or limp, and hands are near it.

**What ends an activation counts more than what it does.** A latch, a board that restarted or a link that is gone makes the
state ``failed`` from whichever thread hears of it, and a way home that is still running then says nothing any more
(``_number``) and does nothing any more (``Home.set_out``, the first thing a press takes). Only the next press clears the
board's latches, and only once the floor and the tower allow the glide, right before it: a refused one leaves them, so no
program moves an arm that no activation has freed. A collision's latch is not its to clear (C5-03), a bus fault's clears
itself."""

from __future__ import annotations

import json
import os
import threading
import time

from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import String
from std_srvs.srv import Trigger

from edubotics_robot import texts_de
from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.torque import OVERTAKEN, READING_S
from edubotics_runtime.logger import Logger

agent = driver.agent
NOT_OURS = frozenset({"collision", "bus_fault"})
_LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
_LOGGER = Logger("edubotics_arm_bridge")


class Activation:
    def __init__(self, link, home, readings, why_not, at_rest) -> None:
        """``why_not()``: ``(German, whether the arm is unwell)``, or ``None`` when an activation may begin. ``at_rest()``:
        the sentence of a robot nobody activated."""
        self._link, self._home, self._readings, self._why_not, self._at_rest = link, home, readings, why_not, at_rest
        self._lock = threading.RLock()           # over a publish too: the order of ``seq`` is the order on the wire
        self._number = 0                         # of what set the state last
        self._about_power = None                 # the ``_number`` of a state that says why the arm has none
        self._seq = 0
        self.state, self.message = agent.STATE_IDLE, agent.MSG_IDLE
        self._step = ""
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
                message.data = json.dumps(agent.state_payload(
                    self.state, self._step, self.message, os.environ["EDUBOTICS_ROBOT_TYPE"], False, True, self._seq),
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
            return True

    def fail(self, reason_de: str) -> None:
        """The arm needs a new activation; from any thread."""
        self._set(agent.STATE_FAILED, reason_de)

    def power(self, refused_de: str) -> None:
        """What keeps the arm from its power, or ``""`` once nothing does. Only a state that is about this changes."""
        with self._lock:
            if refused_de and (self.state == agent.STATE_IDLE or self._number == self._about_power):
                self.fail(refused_de)
                self._about_power = self._number
            elif self._number == self._about_power:
                self._set(agent.STATE_IDLE, agent.MSG_IDLE)

    def _on_request(self, _request, response):
        """At once; the arm's power is all it waits for."""
        since = self._home.set_out()
        with self._lock:
            if self.state == agent.STATE_ACTIVATING:
                return self._refuse(response, agent.MSG_BUSY)
            if (why := self._why_not()) is not None:
                refused_de, unwell = why
                about_power = self._number == self._about_power
                if unwell:
                    self.fail(refused_de)
                if about_power:
                    self._about_power = self._number
                return self._refuse(response, refused_de)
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
            return self._refuse(response, refusal.sentence_de)
        threading.Thread(target=self._run, args=(number, since), daemon=True, name="activation").start()
        response.success, response.message = True, agent.MSG_STEP_HOME
        return response

    @staticmethod
    def _refuse(response, refused_de: str):
        response.success, response.message = False, refused_de
        return response

    def _refused(self, reason_de: str, number: int) -> bool:
        _LOGGER.error(reason_de)
        return self._set(agent.STATE_FAILED, reason_de, "home", number)

    def _run(self, number: int, since: int) -> None:
        try:
            glide = self._home.glide(since, self._clear)
            if glide.refused_de:
                self._refused(glide.refused_de, number)
                return
            if glide.generation is None and not glide.freed:
                self._overtaken(number)
                return
            warning = None if glide.generation is None else self._home.arrived(glide.generation)
            if warning == agent.MSG_NO_JOINTS:
                self._refused(warning, number)
            # ``None``: a program has the arm, or the student does, and an activated robot is what they were given
            elif self._set(agent.STATE_ACTIVE, warning or agent.MSG_ACTIVE, number=number):
                _LOGGER.info("the robot is activated")
        except Exception as error:   # noqa: BLE001 - the card must not say „wird aktiviert“ for ever
            _LOGGER.error(f"the activation failed ({type(error).__name__}: {error})")
            self._refused(texts_de.ACTIVATION_FAILED_DE, number)

    def _overtaken(self, number: int) -> None:
        """Something newer let go of the arm, or stopped it, before this press had freed it: nobody has. What the board
        stopped for still holds; its own word, when it came, stands already (``number``)."""
        newest = self._readings.newest
        standing = sorted(newest.latches - NOT_OURS) if newest is not None else []
        if standing:
            self._set(agent.STATE_FAILED, self._link.latch_sentence(standing[0]), number=number)
        else:
            self._set(agent.STATE_IDLE, agent.MSG_IDLE, number=number)

    def _clear(self, latches) -> str:
        """What the board stopped for is over, by the student's word; its sentence when it is not."""
        if not (keys := latches - NOT_OURS):
            return ""
        answer = self._link.clear_latch(keys)
        if answer.code == "busy":                # its answer was lost: the next reading has it
            reading = self._readings.after(time.monotonic(), READING_S)
            if reading is not None and not reading.latches & keys:
                return ""
        return "" if answer.ok else answer.sentence_de or texts_de.ACTIVATION_FAILED_DE
