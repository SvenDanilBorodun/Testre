# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r04_record_group (Appendix 1 R4): a timer in its own group overlaps a default-group service, never itself.

A 10 ms timer working 30 ms in its own ``MutuallyExclusiveCallbackGroup`` (the record tick's shape) and a
default-group service working 30 ms, called eight times. Compared: per group concurrency 1 each, across the two
groups 2.
"""

import time

WORK_S = 0.03


def run(side):
    import rclpy
    from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
    from rclpy.executors import MultiThreadedExecutor
    from std_srvs.srv import Trigger
    from scenario_kit import Concurrency, spin_in_thread

    rclpy.init()
    node = rclpy.create_node("r04_record_group")
    seen = Concurrency()

    def serve(request, response):
        seen.run("service", WORK_S)
        return response

    node.create_timer(0.01, lambda: seen.run("record", WORK_S), callback_group=MutuallyExclusiveCallbackGroup())
    node.create_service(Trigger, "/r04/serve", serve)
    client = node.create_client(Trigger, "/r04/serve", callback_group=ReentrantCallbackGroup())
    executor = MultiThreadedExecutor(num_threads=8)
    executor.add_node(node)
    spin_in_thread(executor)
    client.wait_for_service(timeout_sec=3.0)
    futures = []
    for _ in range(8):
        futures.append(client.call_async(Trigger.Request()))
        time.sleep(0.05)
    time.sleep(0.4)
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return {"max_by_group": seen.max_by_label, "max_across": seen.max_total, "calls": seen.calls}
