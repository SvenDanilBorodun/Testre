# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r10_guard_from_foreign_thread (Appendix 1 R10, A2 row 8): two triggers from a plain thread before a wake.

(1) A ``SingleThreadedExecutor`` that does not spin while a plain thread triggers the guard twice, then spins:
real rclpy ran the callback once (15 of 15). (2) A ``MultiThreadedExecutor`` whose guard's group is busy with a
timer while a plain thread triggers twice: once or twice (3 of 5 runs twice on 7.1.13). Compared: 1 to 2
callbacks each, none on the triggering thread.
"""

import threading
import time


def _single():
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from scenario_kit import spin_for

    node = rclpy.create_node("r10_single")
    calls = []
    guard = node.create_guard_condition(lambda: calls.append(threading.current_thread().name))
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    spin_for(executor, 0.1)
    trigger = threading.Thread(target=lambda: (guard.trigger(), guard.trigger()), name="foreign")
    trigger.start()
    trigger.join()
    spin_for(executor, 0.3)
    executor.shutdown()
    node.destroy_node()
    return calls


def _multi():
    import rclpy
    from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
    from rclpy.executors import MultiThreadedExecutor
    from scenario_kit import spin_in_thread

    node = rclpy.create_node("r10_multi")
    group = MutuallyExclusiveCallbackGroup()
    calls = []
    busy = threading.Event()

    def hold():
        if not busy.is_set():
            busy.set()
            time.sleep(0.2)
    node.create_timer(0.01, hold, callback_group=group)
    guard = node.create_guard_condition(lambda: calls.append(threading.current_thread().name), callback_group=group)
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(node)
    spin_in_thread(executor)
    busy.wait(5.0)
    trigger = threading.Thread(target=lambda: (guard.trigger(), guard.trigger()), name="foreign")
    trigger.start()
    trigger.join()
    time.sleep(0.6)
    executor.shutdown()
    node.destroy_node()
    return calls


def run(side):
    import rclpy
    rclpy.init()
    observed = {"single": _single(), "multi": _multi()}
    rclpy.try_shutdown()
    return observed
