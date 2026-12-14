# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r11_timer_recreate_same_group (Appendix 1 R11): the server package's own ``TimerManager`` stops and restarts
a timer in the same group.

``TimerManager.set_timer`` at 20 Hz with an own ``MutuallyExclusiveCallbackGroup``, working 10 ms, ``start``,
``stop`` (which destroys the timer and leaves it in ``node.timers``, as on ROS), ``start`` again; a second timer of
the same group (30 ms, working 5 ms, so the group is free most of the time and the default group's
interpreter-dependent starvation race of Appendix 1 A4 does not decide who runs) runs all along. Compared: the
managed timer fires before the stop and after the restart and never in between, the restarted timer is in the
same group, the stopped one stays in ``node.timers``, and the group never runs two callbacks at once.
"""

import time

RECORD_WORK_S = 0.01
OTHER_WORK_S = 0.005


def run(side):
    import rclpy
    from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
    from rclpy.executors import MultiThreadedExecutor
    from physical_ai_server.timer.timer_manager import TimerManager
    from scenario_kit import Concurrency, spin_in_thread

    rclpy.init()
    node = rclpy.create_node("r11_timer_recreate_same_group")
    seen = Concurrency()
    managed_calls = []
    group = MutuallyExclusiveCallbackGroup()

    def managed():
        managed_calls.append(time.monotonic())
        seen.run("managed", RECORD_WORK_S)

    manager = TimerManager(node)
    manager.set_timer("record", 20, managed, callback_group=group)
    node.create_timer(0.03, lambda: seen.run("other", OTHER_WORK_S), callback_group=group)
    executor = MultiThreadedExecutor(num_threads=8)
    executor.add_node(node)
    spin_in_thread(executor)
    manager.start("record")
    first = manager._timer["record"]
    time.sleep(0.3)
    manager.stop("record")
    stopped_at = time.monotonic()
    time.sleep(0.05)
    quiet_from = time.monotonic()
    time.sleep(0.25)
    restarted_at = time.monotonic()
    manager.start("record")
    second = manager._timer["record"]
    time.sleep(0.3)
    stopped_still_listed = any(timer is first for timer in node.timers)
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return {
        "before_stop": sum(1 for t in managed_calls if t < stopped_at),
        "while_stopped": sum(1 for t in managed_calls if quiet_from <= t < restarted_at),
        "after_restart": sum(1 for t in managed_calls if t >= restarted_at),
        "restarted_in_the_same_group": second.callback_group is group and second is not first,
        "stopped_timer_still_in_node_timers": stopped_still_listed,
        "max_concurrency": seen.max_total,
    }
