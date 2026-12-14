# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r01_default_group (Appendix 1 R1, A2 row 4): a node's default group serialises a timer and two services.

A 5 ms timer and the services ``/r01/a`` and ``/r01/b``, all in the node's default group, each callback working
20 ms, on ``MultiThreadedExecutor(8)`` for 1 s while a client in a Reentrant group queues ten calls. Compared: the
default group's maximum concurrency (1). Recorded, never compared: ``service_calls_done`` (the starvation race,
which depends on the CPython version - Appendix 1 A4; IDEA-C1 condition e).
"""

import time

WORK_S = 0.02


def run(side):
    import rclpy
    from rclpy.callback_groups import ReentrantCallbackGroup
    from rclpy.executors import MultiThreadedExecutor
    from std_srvs.srv import Trigger
    from scenario_kit import Concurrency, spin_in_thread

    rclpy.init()
    node = rclpy.create_node("r01_default_group")
    seen = Concurrency()

    def serve(label):
        def callback(request, response):
            seen.run(label, WORK_S)
            return response
        return callback

    node.create_timer(0.005, lambda: seen.run("timer", WORK_S))
    node.create_service(Trigger, "/r01/a", serve("a"))
    node.create_service(Trigger, "/r01/b", serve("b"))
    clients = [node.create_client(Trigger, name, callback_group=ReentrantCallbackGroup())
               for name in ("/r01/a", "/r01/b")]
    executor = MultiThreadedExecutor(num_threads=8)
    executor.add_node(node)
    spin_in_thread(executor)
    for client in clients:
        client.wait_for_service(timeout_sec=3.0)
    futures = [clients[i % 2].call_async(Trigger.Request()) for i in range(10)]
    time.sleep(1.0)
    done = sum(1 for future in futures if future.done())
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return {"max_concurrency": seen.max_total, "calls": seen.calls, "service_calls_done": done}
