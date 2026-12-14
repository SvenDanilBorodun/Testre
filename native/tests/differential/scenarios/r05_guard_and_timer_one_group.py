# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r05_guard_and_timer_one_group (Appendix 1 R5): a guard condition and a timer of one group never overlap.

The collision monitor's shape: a guard condition (the trip hand-over) and a 5 ms timer (the watchdog) in one own
``MutuallyExclusiveCallbackGroup``, each working 20 ms; a plain thread triggers the guard every 15 ms. Compared:
the group's maximum concurrency (1), and that both ran.
"""

import threading
import time

WORK_S = 0.02


def run(side):
    import rclpy
    from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
    from rclpy.executors import MultiThreadedExecutor
    from scenario_kit import Concurrency, spin_in_thread

    rclpy.init()
    node = rclpy.create_node("r05_guard_and_timer_one_group")
    seen = Concurrency()
    group = MutuallyExclusiveCallbackGroup()
    guard = node.create_guard_condition(lambda: seen.run("guard", WORK_S), callback_group=group)
    node.create_timer(0.005, lambda: seen.run("timer", WORK_S), callback_group=group)
    executor = MultiThreadedExecutor(num_threads=8)
    executor.add_node(node)
    spin_in_thread(executor)
    stop = threading.Event()

    def trigger():
        while not stop.is_set():
            guard.trigger()
            time.sleep(0.015)
    threading.Thread(target=trigger, daemon=True).start()
    time.sleep(0.6)
    stop.set()
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return {"max_concurrency": seen.max_total, "guard_ran": seen.calls.get("guard", 0) > 0,
            "timer_ran": seen.calls.get("timer", 0) > 0}
