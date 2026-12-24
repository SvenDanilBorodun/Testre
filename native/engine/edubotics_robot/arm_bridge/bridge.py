# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``ArmBridge``: the parts, their node and what they ask each other (spec C, C4-09; the package's docstring says what for)."""

from __future__ import annotations

import threading
import time

from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup

from edubotics_robot import texts_de
from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.activation import Activation
from edubotics_robot.arm_bridge.events import FRESH_S, Events, Rows
from edubotics_robot.arm_bridge.heartbeat import Heartbeat
from edubotics_robot.arm_bridge.home import READING_S, Home
from edubotics_robot.arm_bridge.link_iface import Event, LinkState, Sample
from edubotics_robot.arm_bridge.rail import Rail
from edubotics_robot.arm_bridge.readings import Readings
from edubotics_robot.arm_bridge.torque import Power, Services
from edubotics_robot.arm_bridge.tower_state import TowerState
from edubotics_runtime import cospin
from edubotics_runtime.context import get_default_context
from edubotics_runtime.errors import RCLError
from edubotics_runtime.logger import Logger
from edubotics_runtime.node import Node

NODE_NAME, SERVER_NODE = "edubotics_arm_bridge", "physical_ai_server"
CONNECT_S = 5.0
TICK_S = 0.05
COUNTED_S = 10.0                 # one line for the half readings of this long
_LOGGER = Logger(NODE_NAME)


class ArmBridge:
    def __init__(self, link, control, context=None) -> None:
        """``control``: the tier's end of its channel to the station. ``context``: a test's own."""
        self._link, self._context = link, context
        self._closing = threading.Event()
        self.readings = Readings()
        self.heartbeat = Heartbeat(link, self._server)
        self.rail = Rail(link, self._server, lambda answer: self.events.refused(answer))
        self.power = Power(link, self.readings, self._sees_the_arm, self._power_changed)
        self.home = Home(link, self.readings, self.rail, self.power, self._closing)
        self.activation = Activation(link, self.home, self.power, self._why_not)
        self.rows = Rows(control, self._row, self._closing)
        self.events = Events(link, self._server, self.rail, self.activation, self.readings, self.rows.changed)
        self.tower = TowerState(self.readings, self._closing)
        self._counted, self._count_at = 0, 0.0
        link.on_sample, link.on_event, link.on_link_state = self._on_sample, self._on_event, self._on_link_state

    def connect(self) -> None:
        answer = self._link.connect(CONNECT_S)
        if answer.ok:
            return
        _LOGGER.warning(f"the arm link has not answered within {CONNECT_S:g} s ({answer.code})")
        if self.events.link_state is None:       # else it has said more itself
            self._on_link_state(LinkState("connecting" if answer.code == "busy" else "absent", "absent", answer.code,
                                          answer.sentence_de))

    def create_node(self) -> None:
        """Once there is a context, and before the server node."""
        self._context = self._context or get_default_context()
        self._context.on_shutdown(self._closing.set)
        node = Node(NODE_NAME, context=self._context)
        cospin.register(node, with_node=SERVER_NODE)
        services, ticks = ReentrantCallbackGroup(), MutuallyExclusiveCallbackGroup()
        self.rail.attach(node, MutuallyExclusiveCallbackGroup())
        self.heartbeat.attach(node, MutuallyExclusiveCallbackGroup())
        self.readings.attach(node, self._publish)
        self.activation.attach(node, self._publish, services, ticks)
        Services(self.rail, self.power).attach(node, services)
        self.home.attach(node, services)
        self.tower.attach(node)
        node.create_timer(TICK_S, self._tick, callback_group=ticks)
        self.node = node

    # ── on the link's thread ───────────────────────────────────────────────
    def _on_sample(self, sample: Sample) -> None:
        was = self.readings.newest
        self.readings.on_sample(sample)
        self.power.on_sample(sample)
        self.events.on_sample(sample)
        if was is None or was.powered != sample.powered:
            self.rows.changed()

    def _on_event(self, event: Event) -> None:
        self.events.on_event(event)

    def _on_link_state(self, state: LinkState) -> None:
        self.readings.on_link_state(state)
        self.events.on_link_state(state)

    # ── on the node's workers ──────────────────────────────────────────────
    def _tick(self) -> None:
        self.rail.watch()
        self.events.tick()
        self.power.tick()
        now, partial = time.monotonic(), self._link.partial_samples()
        if partial != self._counted and now - self._count_at >= COUNTED_S:
            _LOGGER.warning(f"{partial - self._counted} readings of the arm missed a servo")
            self._counted, self._count_at = partial, now
        self.rows.changed()

    # ── what the parts ask each other ──────────────────────────────────────
    def _server(self):
        return None if self._context is None else self._context.find_node(SERVER_NODE)

    def _publish(self, publisher, message) -> None:
        """The link goes on speaking while the node finalizes a recording and nobody listens any more."""
        try:
            if self._context.ok():
                publisher.publish(message)
        except RCLError:
            if self._context.ok():
                raise

    def _sees_the_arm(self) -> bool:
        state = self.events.link_state
        return state is not None and state.follower == "ok" and self.heartbeat.flows

    def _power_changed(self) -> None:
        self.activation.power("" if self.power.refusal is None else self.power.refusal.sentence_de)
        self.rows.changed()

    def _why_not(self):
        """Why no activation may begin: ``(German, whether the arm is unwell)``."""
        state = self.events.link_state
        if state is None or state.follower != "ok":
            return (state.sentence_de if state else "") or driver.agent.MSG_NO_JOINTS, True
        if self.rail.in_setpoint or getattr(self._server(), "on_inference", False):
            return texts_de.RUN_IS_ON_DE, False
        if self.readings.now(READING_S) is None:
            refusal = self.power.refusal
            return driver.agent.MSG_NO_JOINTS if refusal is None else refusal.sentence_de, True
        return None

    def _row(self) -> dict:
        state, verdicts, refusal = self.events.link_state, self.events.verdicts, self.power.refusal
        code, sentence_de = verdicts["follower"]
        if code == "ok" and refusal is not None:
            code, sentence_de = refusal.code, refusal.sentence_de
        newest = self.readings.now(FRESH_S)
        return {"follower_state": state.follower if state else "connecting", "follower_code": code,
                "follower_message": sentence_de, "leader_state": state.leader if state else "absent",
                "leader_code": verdicts["leader"][0], "leader_message": verdicts["leader"][1],
                "torqued": None if newest is None else newest.powered, "partial_samples": self._link.partial_samples()}

