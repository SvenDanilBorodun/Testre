# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r17_clock_is_wall (Appendix 1 R17): a node's clock is the wall clock.

Compared: ``node.get_clock().now().nanoseconds`` is within 50 ms of ``time.time_ns()``, and ``to_msg()`` is a
``builtin_interfaces/Time`` whose ``sec`` and ``nanosec`` are that instant.
"""

import time


def run(side):
    import rclpy

    rclpy.init()
    node = rclpy.create_node("r17_clock_is_wall")
    now = node.get_clock().now()
    wall = time.time_ns()
    stamp = now.to_msg()
    node.destroy_node()
    rclpy.try_shutdown()
    kind = type(stamp)
    return {"within_50_ms": abs(now.nanoseconds - wall) < 50_000_000,
            "to_msg": kind.__module__.split(".")[0] + "/" + kind.__name__,
            "to_msg_is_the_instant": stamp.sec * 1_000_000_000 + stamp.nanosec == now.nanoseconds}
