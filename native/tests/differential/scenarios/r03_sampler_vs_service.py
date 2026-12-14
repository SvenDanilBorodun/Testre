# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r03_sampler_vs_service (Appendix 1 R3): a 25 Hz default-group sampler and a blocking default-group service.

The service blocks 300 ms once; the sampler (a 40 ms timer, no ``callback_group=``, as the manual-record and
leader-teach samplers) never runs during it and resumes within one period after it returns. Compared: the
maximum concurrency (1), no sample inside the service, and the resume within one period.
"""

import time

PERIOD_S = 0.04
BLOCK_S = 0.3


def run(side):
    import rclpy
    from rclpy.callback_groups import ReentrantCallbackGroup
    from rclpy.executors import MultiThreadedExecutor
    from std_srvs.srv import Trigger
    from scenario_kit import Concurrency, spin_in_thread

    rclpy.init()
    node = rclpy.create_node("r03_sampler_vs_service")
    seen = Concurrency()
    samples = []
    window = {}

    def sample():
        samples.append(time.monotonic())
        seen.run("sampler", 0.001)

    def block(request, response):
        window["start"] = time.monotonic()
        seen.run("service", BLOCK_S)
        window["end"] = time.monotonic()
        return response

    node.create_timer(PERIOD_S, sample)
    node.create_service(Trigger, "/r03/block", block)
    client = node.create_client(Trigger, "/r03/block", callback_group=ReentrantCallbackGroup())
    executor = MultiThreadedExecutor(num_threads=8)
    executor.add_node(node)
    spin_in_thread(executor)
    client.wait_for_service(timeout_sec=3.0)
    time.sleep(0.2)
    client.call_async(Trigger.Request())
    time.sleep(0.8)
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    inside = [t for t in samples if window["start"] < t < window["end"]]
    after = [t for t in samples if t >= window["end"]]
    return {"max_concurrency": seen.max_total, "samples_inside_service": len(inside),
            "resume_after_s": round(after[0] - window["end"], 6) if after else None, "period_s": PERIOD_S}
