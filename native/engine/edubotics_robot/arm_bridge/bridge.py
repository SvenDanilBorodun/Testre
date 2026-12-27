# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``ArmBridge``: the parts, their node and what they ask each other (spec C, C4-09; the package's docstring says what for)."""

from __future__ import annotations

import threading
import time
from typing import Optional

from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup

from edubotics_proc.board_finding import Finding
from edubotics_robot import texts_de
from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.activation import Activation
from edubotics_robot.arm_bridge.events import FRESH_S, Events, Rows
from edubotics_robot.arm_bridge.heartbeat import Heartbeat
from edubotics_robot.arm_bridge.home import Home
from edubotics_robot.arm_bridge.leader_action import LeaderAction
from edubotics_robot.arm_bridge.link_iface import Answer, Event, LinkState, Sample
from edubotics_robot.arm_bridge.motions import Motions
from edubotics_robot.arm_bridge.rail import Rail
from edubotics_robot.arm_bridge.readings import Readings
from edubotics_robot.arm_bridge.teleop import Teleop
from edubotics_robot.arm_bridge.torque import AGE_S, READING_S, Power, Services
from edubotics_robot.arm_bridge.tower_state import TowerState
from edubotics_runtime import cospin
from edubotics_runtime.context import get_default_context
from edubotics_runtime.errors import RCLError
from edubotics_runtime.logger import Logger
from edubotics_runtime.node import Node

NODE_NAME, SERVER_NODE = "edubotics_arm_bridge", "physical_ai_server"
CONNECT_S = 5.0
TICK_S = 0.05
FIND_AGAIN_S = 5.0               # an unanswered question about the servos
HELD_S = 1.0                     # the board's own ``T_LINK``; it says something ten times a second at least
COUNTED_S = 10.0                 # one line for the half readings of this long
NOT_SEEN = Answer(False, "no_readings", driver.agent.MSG_NO_JOINTS)
_LOGGER = Logger(NODE_NAME)


class ArmBridge:
    def __init__(self, link, control, asked_for: bool, context=None) -> None:
        """``control``: the tier's end of its channel to the station. ``asked_for``: a student's click brought this tier up,
        and not its own end before. ``context``: a test's own."""
        self._link, self._asked_for, self._context = link, asked_for, context
        self._closing = threading.Event()
        self.readings = Readings()
        self.motions = Motions(self._server)
        self.heartbeat = Heartbeat(link, self._server, lambda: self.events.left_alone())
        self.rail = Rail(link, self.readings, self._server, lambda answer: self.events.broken(answer), self.heartbeat.alone,
                         lambda: self.leader_action.follows)
        self.power = Power(link, self.readings, lambda: self.rail.generation, self.rail.turn, asked_for, held=self.holds,
                           unseen=self._why_unseen, tell=self._tell_the_station, changed=self._power_changed,
                           stiff=lambda: _LOGGER.info(f"[INFO] {texts_de.ARM_IS_STIFF_DE}"))
        self.home = Home(link, self.readings, self.rail, self.power, self.motions, self._closing)
        self.leader_action = LeaderAction()
        self.teleop = Teleop(link, self.readings, self.rail, self.power, self.motions, self.leader_action, self._server, self._closing,
                             activated=lambda: self.activation.state == driver.agent.STATE_ACTIVE,
                             found=lambda answer: self.events.leader_is(answer),
                             notice=lambda code, sentence_de: self.events.notice(code, sentence_de), changed=self._leader_changed)
        self.activation = Activation(link, self.rail, self.power, self.motions, self.home, self.teleop, self.readings,
                                     self._looks_up, self._why_not, self._at_rest,
                                     lambda code, sentence_de: self.events.notice(code, sentence_de))
        self.rows = Rows(control, self._row)
        self.events = Events(link, self._server, self.rail, self.motions, self.activation, self.teleop, self.readings,
                             self.rows.changed)
        self.tower = TowerState(self.readings, self._closing)
        self._stiff: Optional[bool] = None       # the last time anybody knew
        self._counted, self._count_at, self._told_at = 0, 0.0, 0.0
        self._found: Optional[Finding] = None    # what the board said of its servos, asked once for each start of it
        self._find_at = 0.0
        self._sessions = 0                       # how often a board has begun anew: an answer from before says nothing of this one
        self._board_goes_to = None               # who wants to know which arm it is (``tell_the_board_to``)
        self._notes: frozenset = frozenset()     # said once for an environment
        link.on_sample, link.on_event, link.on_link_state = self._on_sample, self._on_event, self._on_link_state
        link.on_leader, link.on_teleop_state = self.leader_action.on_leader, self.teleop.on_teleop_state

    def connect(self) -> None:
        self.rows.start()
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
        self._context.on_shutdown(self._closes)
        node = Node(NODE_NAME, context=self._context)
        cospin.register(node, with_node=SERVER_NODE)
        services, ticks = ReentrantCallbackGroup(), MutuallyExclusiveCallbackGroup()
        self.rail.attach(node, MutuallyExclusiveCallbackGroup())
        self.heartbeat.attach(node, MutuallyExclusiveCallbackGroup())
        self.readings.attach(node, self._publish)
        self.leader_action.attach(node, self._publish)
        self.activation.attach(node, self._publish, services, ticks)
        Services(self.rail, self.power, self.motions, self.events.over).attach(node, services)
        self.home.attach(node, services)
        self.tower.attach(node)
        node.create_timer(TICK_S, self._tick, callback_group=ticks)
        self.node = node

    def _closes(self) -> None:
        """The context went down, and holds its lock over this: nothing here may wait."""
        self._closing.set()
        threading.Thread(target=self.rail.close, daemon=True, name="rail-close").start()

    def tell_the_board_to(self, told) -> None:
        """``told(number)``, now and whenever a board has said who it is; ``None``: it has no number. Nobody is told that a cable
        was pulled: which arm comes next nobody knows then."""
        self._board_goes_to = told
        if self._found is not None:
            told(self._found.board)

    def wait_for_the_board(self, seconds: float) -> None:
        """Until it has said who it is, before the node is there: its session begins a moment after ours with the arm link. Not
        where no board is found."""
        end = time.monotonic() + seconds
        while self._found is None and time.monotonic() < end and not (
                self.events.link_state is not None and self.events.link_state.follower == "absent"):
            self._look_what_was_found()
            time.sleep(TICK_S)

    # ── on the link's thread ───────────────────────────────────────────────
    def _on_sample(self, sample: Sample) -> None:
        was, sample, knew = self.readings.newest, self.readings.dated(sample), self._stiff
        if sample.powered is not None:
            self._stiff = sample.powered
        self.power.on_sample(sample)
        self.events.on_sample(sample)
        self.readings.on_sample(sample)          # last: whoever waits for it finds what it means already so
        if knew is None and self._stiff is not None and not self._asked_for:
            _LOGGER.warning(f"[WARNUNG] {texts_de.CAME_BACK_DE} "
                            f"{texts_de.ARM_IS_STIFF_DE if sample.powered else texts_de.ARM_IS_LIMP_DE}")
        if was is None or was.powered != sample.powered:
            self.rows.changed()

    def _on_event(self, event: Event) -> None:
        if event.code == "boot":
            self._sessions, self._found, self._find_at = self._sessions + 1, None, 0.0      # another arm's numbers hold until then
        self.power.on_event(event)
        self.events.on_event(event)

    def _on_link_state(self, state: LinkState) -> None:
        self.readings.on_link_state(state)
        self.teleop.on_link_state(state)
        self.power.on_link_state(state)
        self.events.on_link_state(state)

    # ── on the node's workers ──────────────────────────────────────────────
    def _tick(self) -> None:
        self.rail.watch()
        self.events.tick()
        self._ask_for_the_finding()
        self.power.tick()
        now, partial = time.monotonic(), self._link.partial_samples()
        if partial != self._counted and now - self._count_at >= COUNTED_S:
            _LOGGER.warning(f"{partial - self._counted} readings of the arm missed a servo")
            self._counted, self._count_at = partial, now
        if now - self._told_at >= COUNTED_S:
            self._told_at = now
            self.leader_action.tell()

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

    def holds(self) -> bool:
        """Whether this tier holds the arm: within the last second it sent a heartbeat and something came from the board
        (``arm_watch.py``). And the board had it, by its own word in every reading; only while a servo is silent there is none."""
        state, beat, now = self.events.link_state, self.heartbeat.last, time.monotonic()
        if state is None or state.follower != "ok" or beat is None:
            return False
        if now - beat > HELD_S or now - self._link.heard_at() > HELD_S:
            return False
        newest = self.readings.shown(HELD_S)
        return newest is None or newest.beaten

    def _tell_the_station(self, within_s: float) -> bool:
        """``arm_watch.py``: it has heard that the torque comes, and that somebody holds the arm."""
        row = self.rows.tell_now(within_s)
        return row is not None and row["held"]

    def _ask_for_the_finding(self) -> None:
        """A request, so it has its place in the tick; what is no reason but worth a line is said as the driver says it."""
        if self._found is None and self.holds() and time.monotonic() >= self._find_at:
            self._look_what_was_found()

    def _look_what_was_found(self) -> None:
        """What counts is the board that is there when the answer is, never the one that was asked."""
        self._find_at, asked = time.monotonic() + FIND_AGAIN_S, self._sessions
        found = self._link.finding()
        if found is None:
            return
        if asked != self._sessions:
            self._find_at = 0.0
            return
        self._found = found
        if self._board_goes_to is not None:
            self._board_goes_to(found.board)
        for note in found.notes_de:
            if note not in self._notes:
                _LOGGER.warning(note)
        self._notes |= {*found.notes_de}

    def _why_unseen(self) -> Answer:
        """Why there is no reading of all six servos. Asks nobody: the link's own thread may wait for who asks this."""
        if self.events.bus_fault_de:
            return Answer(False, "bus_fault_latched", self.events.bus_fault_de)
        found = self._found
        return Answer(False, found.code, found.sentence_de) if found is not None and found.sentence_de else NOT_SEEN

    def _at_rest(self) -> str:
        """How the arm of a robot stands that nobody activated."""
        newest = self.readings.shown(FRESH_S)
        stiff = None if newest is None else newest.powered
        if newest is not None and stiff is None and self._stiff:
            stiff = True                         # after an „off“ nobody has read the servos yet: what was said stands
        if stiff is None or not stiff and self.power.by_itself:
            return driver.agent.MSG_IDLE         # nobody knows, or it is about to change
        return texts_de.ARM_IS_STIFF_DE if stiff else texts_de.ARM_IS_LIMP_DE

    def _leader_changed(self) -> None:
        self.activation.leads()
        self.rows.changed()

    def _power_changed(self) -> None:
        self.activation.power("" if self.power.refusal is None else self.power.refusal.sentence_de)

    def _looks_up(self) -> bool:
        """Before a press is judged, whether the arm is seen: by a reading that was true no longer than ``AGE_S`` before the press. Is there
        none and nobody knows why, the PC may just stand still, and one is waited for; it may come late, out of a backlog, and is as
        good. This is the one look at its age for a press: two of them a moment apart did not agree. Never under a lock: the link's own
        thread brings it, and wants the activation's."""
        if self.readings.learns:                 # the way there waits for it
            return True
        waits = self.events.link_state.follower == "ok" and self._why_unseen() is NOT_SEEN
        return self.readings.after(time.monotonic() - AGE_S, READING_S if waits else 0.0) is not None

    def _why_not(self, seen: bool):
        """Why no activation may begin: ``(German, whether the arm is unwell)``. ``seen``: what ``_looks_up`` said."""
        state = self.events.link_state
        if state.follower != "ok":
            return state.sentence_de or driver.agent.MSG_NO_JOINTS, True
        if self.teleop.follows:
            return driver.agent.MSG_TELEOP_ALREADY_RUNNING, False
        if self.rail.in_setpoint or getattr(self._server(), "on_inference", False):
            return texts_de.RUN_IS_ON_DE, False
        if not seen:
            return self._why_unseen().sentence_de, True
        return None

    def _row(self) -> dict:
        """``torqued`` is true before the arm is, if somebody holds it, and false only by a reading (``arm_watch.py`` has the
        table)."""
        state, verdicts, refusal = self.events.link_state, self.events.verdicts, self.power.refusal
        code, sentence_de = verdicts["follower"]
        if code == "ok" and refusal is not None:
            code, sentence_de = refusal.code, refusal.sentence_de
        newest, held = self.readings.now(FRESH_S), self.holds()
        return {"follower_state": state.follower if state else "connecting", "follower_code": code,
                "follower_message": sentence_de, "leader_state": state.leader if state else "absent",
                "leader_code": verdicts["leader"][0], "leader_message": verdicts["leader"][1],
                "held": held, "torqued": True if held and self.power.coming else None if newest is None else newest.powered,
                "partial_samples": self._link.partial_samples(),
                "follower_only": self.teleop.leads_nothing, "leader_busy": self.teleop.busy, "leader_says": self.teleop.says_de}

