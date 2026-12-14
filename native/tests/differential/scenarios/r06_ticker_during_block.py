# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r06_ticker_during_block (Appendix 1 R6, A2 row 5): a ticker in its own group survives blocked workers.

A 100 ms ticker in its own group on ``MultiThreadedExecutor(8)``, 2 s, while (1) one default-group callback
blocks 1 s, and (2) seven timers, each in its own group, block 1 s each at once (one worker stays free).
Compared: in both runs the largest gap between ticks is at most 150 ms (real rclpy: 89.4-109.8 ms).
"""

import time

TICK_S = 0.1
BLOCK_S = 1.0


def _ticks(name, blockers):
    import rclpy
    from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
    from rclpy.executors import MultiThreadedExecutor
    from scenario_kit import spin_in_thread

    node = rclpy.create_node(f"r06_ticker_{name}")
    ticks = []
    node.create_timer(TICK_S, lambda: ticks.append(time.monotonic()), callback_group=MutuallyExclusiveCallbackGroup())
    for index in range(blockers):
        done = {"blocked": False}

        def block(done=done):
            if not done["blocked"]:
                done["blocked"] = True
                time.sleep(BLOCK_S)
        group = None if blockers == 1 else MutuallyExclusiveCallbackGroup()
        node.create_timer(0.3, block, callback_group=group)
    executor = MultiThreadedExecutor(num_threads=8)
    executor.add_node(node)
    spin_in_thread(executor)
    time.sleep(2.0)
    executor.shutdown()
    node.destroy_node()
    gaps = [b - a for a, b in zip(ticks, ticks[1:])]
    return {"ticks": len(ticks), "max_gap_s": round(max(gaps), 6), "min_gap_s": round(min(gaps), 6)}


def run(side):
    import rclpy
    rclpy.init()
    observed = {"one_default_block": _ticks("one", 1), "seven_workers_blocked": _ticks("seven", 7)}
    rclpy.try_shutdown()
    return observed
