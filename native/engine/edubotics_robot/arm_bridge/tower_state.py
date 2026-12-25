# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``/edubotics/tower_state``: may the arm glide home past the camera tower, and where would it fall (spec C, C4-09; Appendix 2
T14).

The driver's own loop and message, on the board's readings: what it needs of its node is below, and everything it decides
stays its own (every 0.5 s on a thread of its own, the glide judged again only for an arm that moved and never while it
does). Under any other camera profile the topic does not exist."""

from __future__ import annotations

import threading
import time

from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import String

from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.link_iface import MOVING

_NODE = driver.node.FeetechArmNode


class TowerState:
    _tower_state_loop, _publish_tower_state = _NODE._tower_state_loop, _NODE._publish_tower_state

    def __init__(self, readings, closing: threading.Event) -> None:
        self._readings, self._stop = readings, closing
        self._tower_judged, self._tower_gen = None, 0
        self._tower_pub = self._node = None

    def attach(self, node) -> None:
        if not driver.node.tower_check_on():
            return
        self._node = node
        self._tower_pub = node.create_publisher(String, driver.node.TOWER_STATE_TOPIC, QoSProfile(
            depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        threading.Thread(target=self._tower_state_loop, daemon=True, name="tower-state").start()

    def get_logger(self):
        return self._node.get_logger()

    @property
    def _bus_fault(self) -> bool:
        """No whole reading for as long as the board takes to call it a fault."""
        newest = self._readings.newest
        return newest is None or time.monotonic() - newest.measured_s >= driver.node.READ_FAIL_STOP_S

    @property
    def _last_positions(self):
        return list(self._readings.newest.position)

    def _moves(self) -> bool:
        return self._readings.newest.state in MOVING

    _trajectory_executing = _moves
