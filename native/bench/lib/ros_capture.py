# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Topic capture for the bench's ROS recorders (spec B, B02): the OMX teleop-lag pair and X7.

The recorders run inside today's ``physical_ai_server`` container (``docker exec``; rclpy is there, the
repository is not, so ``native/bench`` is copied in whole and this module imports nothing but the standard
library). Each message becomes CSV rows in a gzip file as it arrives: its arrival on the wall clock
(``time.time_ns()``, the clock the publishers' header stamps are taken on), its header stamp, and every joint's
value exactly as the wire carried it (radians, ``repr``). ``spin`` subscribes — and never publishes, calls a
service or creates a client: a recorder only listens (``test_native_bench_x7.py`` fences it by AST).
"""

from __future__ import annotations

import csv
import gzip
import json
import os
import time


def stamp_ns(stamp) -> int:
    """A ``builtin_interfaces/Time`` (``sec``, ``nanosec``) in nanoseconds; 0 for an unset stamp."""
    return int(getattr(stamp, "sec", 0)) * 1_000_000_000 + int(getattr(stamp, "nanosec", 0))


def duration_ns(duration) -> int:
    """A ``builtin_interfaces/Duration`` in nanoseconds."""
    return int(getattr(duration, "sec", 0)) * 1_000_000_000 + int(getattr(duration, "nanosec", 0))


class Table:
    """One gzip CSV, written row by row. ``names`` fixes the joint columns; ``None`` takes them from the first
    message. A message whose names are not exactly those columns (in any order) is counted as skipped."""

    def __init__(self, path, head, names=None):
        self.path = path
        self._head = list(head)
        self.names = None if names is None else list(names)
        self._fh = gzip.open(path, "wt", encoding="utf-8", newline="")
        self._writer = csv.writer(self._fh, lineterminator="\n")
        self.messages = 0
        self.skipped = 0
        if self.names is not None:
            self._writer.writerow(self._head + self.names)

    def _order(self, names):
        names = list(names)
        if self.names is None:
            self.names = names
            self._writer.writerow(self._head + self.names)
        if sorted(names) != sorted(self.names) or len(set(names)) != len(names):
            self.skipped += 1
            return None
        return [names.index(n) for n in self.names]

    def add_joint_state(self, msg, arrival_ns):
        """``/joint_states``-shaped: one row ``[arrival, stamp, value per joint]``."""
        order = self._order(msg.name)
        if order is None:
            return
        values = list(msg.position)
        self._writer.writerow([arrival_ns, stamp_ns(msg.header.stamp)] + [repr(float(values[i])) for i in order])
        self.messages += 1

    def add_trajectory(self, msg, arrival_ns):
        """``JointTrajectory``: one row per point ``[arrival, stamp, message, point, time_from_start, value per
        joint]``."""
        order = self._order(msg.joint_names)
        if order is None:
            return
        stamp = stamp_ns(msg.header.stamp)
        for k, point in enumerate(msg.points):
            values = list(point.positions)
            if len(values) != len(order):
                continue
            self._writer.writerow([arrival_ns, stamp, self.messages, k, duration_ns(point.time_from_start)]
                                  + [repr(float(values[i])) for i in order])
        self.messages += 1

    def close(self):
        self._fh.close()


def write_meta(folder, meta):
    with open(os.path.join(folder, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2, sort_keys=True)
        fh.write("\n")


def spin(node_name, subscriptions, seconds):
    """Subscribe ``[(topic, message type, callback(msg, arrival_ns))]`` (reliable, volatile, depth 1000) and spin
    until ``seconds`` passed or Ctrl+C; returns ``(started_wall_ns, ended_wall_ns, interrupted)``."""
    import rclpy  # noqa: PLC0415 - inside the server container only
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy  # noqa: PLC0415

    rclpy.init()
    node = rclpy.create_node(node_name)
    qos = QoSProfile(depth=1000, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE)
    for topic, msg_type, callback in subscriptions:
        node.create_subscription(msg_type, topic, lambda msg, cb=callback: cb(msg, time.time_ns()), qos)
    started = time.time_ns()
    deadline = time.monotonic() + seconds
    interrupted = False
    try:
        while time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.1)
    except KeyboardInterrupt:
        interrupted = True
    finally:
        ended = time.time_ns()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
    return started, ended, interrupted
