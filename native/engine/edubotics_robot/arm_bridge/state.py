# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm's readings: ``/joint_states``, and the newest one for whoever decides something (spec C, C4-09; SPEC-B §8.7).

A reading carries the board's own time and the moment it arrived. ``ClockMap`` makes the engine's monotonic time of the two,
which is the stamp that goes out: a backlog that comes in one burst after a stall keeps its real spacing. The board's clock
begins anew when the board does, so the map is a fresh one after another ``boot_id``, after a board time that went back and
after the follower's link was not ``ok`` for a while; the event ``boot`` alone changes nothing."""

from __future__ import annotations

import threading
import time
from typing import Optional

from physical_ai_server.communication.capture_timeline import ClockMap
from sensor_msgs.msg import JointState

from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.link_iface import LinkState, Sample

JOINT_NAMES = driver.node.JOINT_NAMES


class Readings:
    def __init__(self) -> None:
        self.newest: Optional[Sample] = None
        self._map = ClockMap()
        self._was_away = False
        self._came = threading.Condition()
        self._publish = None

    def attach(self, node, publish) -> None:
        """``publish(publisher, message)``, once there is a node."""
        publisher = node.create_publisher(JointState, "/joint_states", 10)
        self._publish = lambda message: publish(publisher, message)

    def on_link_state(self, state: LinkState) -> None:
        if state.follower != "ok":
            self._was_away = self.newest is not None
        elif self._was_away:
            self._map, self._was_away = ClockMap(), False

    def on_sample(self, sample: Sample) -> None:
        before = self.newest
        if before is not None and (sample.boot_id != before.boot_id or sample.board_s < before.board_s):
            self._map = ClockMap()
        at = self._map.map(sample.arrival_s, sample.board_s)
        with self._came:
            self.newest = sample
            self._came.notify_all()
        if self._publish is not None:
            message = JointState()
            message.header.stamp.sec, message.header.stamp.nanosec = divmod(int(at * 1e9), 1_000_000_000)
            message.name = list(JOINT_NAMES)
            message.position, message.velocity, message.effort = sample.position, sample.velocity, sample.load
            self._publish(message)

    def after(self, moment: float, within_s: float) -> Optional[Sample]:
        """A reading that arrived after ``moment``, or ``None``: there was none ``within_s``."""
        with self._came:
            there = self._came.wait_for(lambda: self.newest is not None and self.newest.arrival_s > moment, within_s)
            return self.newest if there else None

    def now(self, no_older_than_s: float) -> Optional[Sample]:
        """The newest reading, unless it is an old one: the arm may be anywhere by now."""
        newest = self.newest
        return newest if newest is not None and time.monotonic() - newest.arrival_s <= no_older_than_s else None
