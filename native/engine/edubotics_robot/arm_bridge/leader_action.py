# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the hand does: the leader's readings for the recorder, and whether the arm follows them (spec C, C5-01; SPEC-B §8.7).

``/leader/action`` is the recorded action: the leader's reading in the follower's joints, before any clamp. The arm link's
relay sends the arm a goal that is held to its windows; that goal is what the arm was told, not what the pupil did.

**A reading carries when it was true**, on the clock all processes of a PC share: the middle between the question and the
answer. Where between the two nobody knows, so half of that time goes along as the point's ``time_from_start``: 2 ms on a quiet
PC, 70 on a full one, seconds when the arm link stood still in between. No reading is left out for it: a frame that did not get a
slow one would get the one before it, which is older than the question, and so further from the frame than this one can be. The
recorder judges a frame by the worst its reading can be (``capture_timeline.TakeIntegrity``), so a stand-still is a hole for it
like any other, and no bound has to tell the two apart. Only a reading with a servo missing goes nowhere.

**Only while the arm follows.** The leader is read from the first PREPARE on, but a hand that moves nothing leads nobody.

``/edubotics/teleop_state`` says it, latched, for the node: ``{"v": 1, "teleop": bool, "leader": "ok" | "absent" | "lost" |
"connecting", "reason": the arm link's code when the teleoperation was lost, "seq": n}``. A kit without a leader is whole
(owner R6), so its word is ``absent`` and no fault.

Everything here runs on the link's thread and waits for nothing."""

from __future__ import annotations

import json
import threading
import time

from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import String
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint

from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.link_iface import LeaderReading, LinkState, Teleop
from edubotics_runtime.logger import Logger

TOPIC, STATE_TOPIC = "/leader/action", "/edubotics/teleop_state"
_LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
FRESH_S = 0.5
_LOGGER = Logger("edubotics_arm_bridge")


class LeaderAction:
    def __init__(self) -> None:
        self._teleop, self._leader = Teleop("off", "ok"), "absent"
        self.left_out = self._told = 0           # readings with a servo missing: all of them, and those the log knows of
        self._seq = 0
        self._lock = threading.Lock()            # the first word goes out on another thread than all that follow
        self._newest = self._whole = None        # readings, of which the second has all six servos
        self._say = self._publish = lambda *_: None

    def attach(self, node, publish) -> None:
        """``publish(publisher, message)``, once there is a node; what was heard before it is said now."""
        actions = node.create_publisher(JointTrajectory, TOPIC, 10)
        states = node.create_publisher(String, STATE_TOPIC, _LATCHED)

        def say() -> None:
            with self._lock:
                self._seq += 1
                message = String()
                message.data = json.dumps({"v": 1, "teleop": self.follows, "leader": self._leader,
                                           "reason": self._teleop.code if self._teleop.state == "lost" else "",
                                           "seq": self._seq})
                publish(states, message)
        self._publish = lambda message: publish(actions, message)
        self._say = say
        say()

    @property
    def follows(self) -> bool:
        """An arm link that is gone says nothing any more of a teleoperation, only that no leader is there."""
        return self._teleop.state == "on" and self._leader == "ok"

    @property
    def position(self):
        """Where the leader stands now, or ``None``."""
        whole = self._whole
        return whole.position if whole is not None and time.monotonic() - whole.answered_s <= FRESH_S else None

    @property
    def silent_s(self) -> float:
        """How long the arm link has asked the leader and not heard all of it. One that did not ask says nothing of a leader."""
        newest, whole = self._newest, self._whole
        return 0.0 if newest is None or whole is None else newest.answered_s - whole.answered_s

    # ── on the link's thread ───────────────────────────────────────────────
    def on_teleop_state(self, teleop: Teleop) -> None:
        if teleop.state == "on":
            self._newest = self._whole = None
        self._teleop = teleop
        _LOGGER.info(f"the teleoperation is {teleop.state} ({teleop.code})")
        self._say()

    def on_link_state(self, state: LinkState) -> None:
        if state.leader != self._leader:
            self._leader = state.leader
            self._say()

    def on_leader(self, reading: LeaderReading) -> None:
        if not self.follows:
            return
        self._newest = reading
        if reading.whole:
            self._whole = reading
        else:
            self.left_out += 1
            return
        message = JointTrajectory()
        at = int((reading.asked_s + reading.answered_s) / 2 * 1e9)
        message.header.stamp.sec, message.header.stamp.nanosec = divmod(at, 1_000_000_000)
        message.joint_names = list(driver.node.JOINT_NAMES)
        point = JointTrajectoryPoint(positions=list(reading.position))
        doubt = int((reading.answered_s - reading.asked_s) / 2 * 1e9)
        point.time_from_start.sec, point.time_from_start.nanosec = divmod(doubt, 1_000_000_000)
        message.points = [point]
        self._publish(message)

    # ── now and then, on a worker of the node ──────────────────────────────
    def tell(self) -> None:
        """What was left out since the last time, for whoever looks for the reason of a take that was recorded again."""
        so_far = self.left_out                   # the link's thread goes on counting
        if so_far > self._told:
            _LOGGER.warning(f"{so_far - self._told} readings of the leader were left out: a servo was missing")
        self._told = so_far
