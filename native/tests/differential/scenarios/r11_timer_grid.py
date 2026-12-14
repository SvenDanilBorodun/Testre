# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r11_timer_grid (Appendix 1 R11, A2 row 6): a periodic timer whose first callback blocks.

Three runs, each a timer on its own node and ``MultiThreadedExecutor(4)``, every call stamped against the
timer's creation: A2's row as measured (20 ms, the first callback blocks 250 ms: ONE late call when the stall
ends, the passed grid points skipped, no burst), a coarse one (100 ms, 550 ms: after the late call the timer is
back on its CREATION grid, not on a grid restarted at the stall's end - at 20 ms the two differ by less than a
loaded host's jitter), and an idle 20 ms timer for 2 s, whose lateness against its grid is the timer-grid jitter
the Windows leg reports (recorded, never compared: Appendix 1 A4).
"""

import time

RUNS = {"stall": (0.02, 0.25, 0.8), "coarse": (0.1, 0.55, 1.2), "idle": (0.02, 0.0, 2.0)}


def _calls(name, period_s, stall_s, seconds):
    import rclpy
    from rclpy.executors import MultiThreadedExecutor
    from scenario_kit import spin_in_thread

    node = rclpy.create_node(f"r11_timer_grid_{name}")
    stamps = []
    stall = {"pending": stall_s > 0, "end": None}

    def tick():
        stamps.append(time.monotonic())
        if stall["pending"]:
            stall["pending"] = False
            time.sleep(stall_s)
            stall["end"] = time.monotonic()

    created = time.monotonic()
    node.create_timer(period_s, tick)
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(node)
    spin_in_thread(executor)
    time.sleep(seconds)
    executor.shutdown()
    node.destroy_node()
    return {"period_s": period_s, "stall_s": stall_s, "calls_s": [round(t - created, 6) for t in stamps],
            "stall_end_s": None if stall["end"] is None else round(stall["end"] - created, 6)}


def run(side):
    import rclpy
    rclpy.init()
    observed = {name: _calls(name, *spec) for name, spec in RUNS.items()}
    rclpy.try_shutdown()
    return observed
