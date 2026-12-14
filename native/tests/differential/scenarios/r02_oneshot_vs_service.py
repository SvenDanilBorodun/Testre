# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r02_oneshot_vs_service (Appendix 1 R2): one-shot timers made inside a service never overlap a second service.

Service ``/r02/arm`` (default group) creates three one-shot timers per call (no ``callback_group=``, as the
collision recovery's; each destroys itself in its callback and works 20 ms); service ``/r02/other`` (default
group) works 20 ms. A Reentrant client calls both five times, interleaved, on ``MultiThreadedExecutor(8)``.
Compared: the default group's maximum concurrency (1) and that every one-shot fired exactly once.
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
    node = rclpy.create_node("r02_oneshot_vs_service")
    seen = Concurrency()
    created = []
    fired = {}

    def oneshot(index):
        holder = {}

        def callback():
            fired[index] = fired.get(index, 0) + 1
            node.destroy_timer(holder["timer"])
            seen.run("oneshot", WORK_S)
        holder["timer"] = node.create_timer(0.005, callback)
        created.append(index)

    def arm(request, response):
        for _ in range(3):
            oneshot(len(created))
        seen.run("arm", 0.002)
        return response

    def other(request, response):
        seen.run("other", WORK_S)
        return response

    node.create_service(Trigger, "/r02/arm", arm)
    node.create_service(Trigger, "/r02/other", other)
    group = ReentrantCallbackGroup()
    clients = [node.create_client(Trigger, name, callback_group=group) for name in ("/r02/arm", "/r02/other")]
    executor = MultiThreadedExecutor(num_threads=8)
    executor.add_node(node)
    spin_in_thread(executor)
    for client in clients:
        client.wait_for_service(timeout_sec=3.0)
    futures = [clients[i % 2].call_async(Trigger.Request()) for i in range(10)]
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline and not (all(f.done() for f in futures) and len(fired) == len(created) == 15):
        time.sleep(0.05)
    time.sleep(0.1)
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return {"max_concurrency": seen.max_total, "created": len(created),
            "fired_once": sorted(set(fired.values())), "fired": len(fired)}
