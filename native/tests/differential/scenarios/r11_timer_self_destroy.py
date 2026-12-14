# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r11_timer_self_destroy (Appendix 1 R11, A2 row 7): a timer that cancels or destroys itself in its callback.

One 10 ms timer calls its own ``cancel()``, another ``node.destroy_timer`` on itself; 0.3 s of ``spin_once``.
Then the cancelled one is ``reset()`` and spun 0.1 s more. Compared: each ran exactly once before the reset, the
cancelled timer fires again after it, the destroyed one never.
"""


def run(side):
    import rclpy
    from rclpy.executors import MultiThreadedExecutor
    from scenario_kit import spin_for

    rclpy.init()
    node = rclpy.create_node("r11_timer_self_destroy")
    hits = {"cancel": 0, "destroy": 0}
    timers = {}

    def cancel_self():
        hits["cancel"] += 1
        timers["cancel"].cancel()

    def destroy_self():
        hits["destroy"] += 1
        node.destroy_timer(timers["destroy"])

    timers["cancel"] = node.create_timer(0.01, cancel_self)
    timers["destroy"] = node.create_timer(0.01, destroy_self)
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(node)
    spin_for(executor, 0.3)
    before_reset = dict(hits)
    cancelled = timers["cancel"].is_canceled()
    timers["cancel"].reset()
    spin_for(executor, 0.1)
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return {"before_reset": before_reset, "after_reset": hits, "is_canceled_before_reset": cancelled}
