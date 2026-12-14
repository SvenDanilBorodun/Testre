# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The child of ``r14_spin_ends_on_shutdown``: ``main()``'s shape, stopped from outside (spec C, C4-04; R14).

``SIGINT`` to ``SIG_DFL`` before ``rclpy.init()``, a busy node on ``MultiThreadedExecutor(8).spin()`` in the
main thread, and the sensor supervisor's loop (a second node on a ``SingleThreadedExecutor``, ``spin_once(0.1)``
while ``rclpy.ok()``) on a thread. Each loop's end is judged by the package's own
``ros_shutdown.ended_by_shutdown``: ``returned``, or the error's type and ``accepted``/``REJECTED``. ``READY``
on stdout says both spin; the observations follow as the harness's one result line.
"""

import signal
import sys
import threading
import time


def _ended(error, rclpy, ros_shutdown) -> str:
    verdict = "accepted" if ros_shutdown.ended_by_shutdown(error, rclpy.ok) else "REJECTED"
    return f"{type(error).__name__} {verdict}"


def main() -> None:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    import rclpy
    from rclpy.executors import MultiThreadedExecutor, SingleThreadedExecutor
    from physical_ai_server import ros_shutdown
    import harness

    rclpy.init()
    node = rclpy.create_node("r14_main")
    node.create_timer(0.01, lambda: time.sleep(0.002))
    sensor_node = rclpy.create_node("r14_sensors", use_global_arguments=False)
    sensor_node.create_timer(0.005, lambda: None)
    sensor_executor = SingleThreadedExecutor()
    sensor_executor.add_node(sensor_node)
    outcome = {"finally_runs": 0}

    def sensor_loop():
        while rclpy.ok():
            try:
                sensor_executor.spin_once(timeout_sec=0.1)
            except Exception as error:  # noqa: BLE001 - judged below, as _sensor_loop judges it
                outcome["sensor"] = _ended(error, rclpy, ros_shutdown)
                return
        outcome["sensor"] = "returned"

    sensor = threading.Thread(target=sensor_loop, daemon=True)
    sensor.start()
    executor = MultiThreadedExecutor(num_threads=8)
    executor.add_node(node)
    print("READY", flush=True)
    try:
        executor.spin()
        outcome["main"] = "returned"
    except Exception as error:  # noqa: BLE001 - judged, as main() judges it
        outcome["main"] = _ended(error, rclpy, ros_shutdown)
    finally:
        outcome["finally_runs"] += 1
        sensor.join(timeout=10)
        sensor_executor.shutdown()
        executor.shutdown()
        sensor_node.destroy_node()
        node.destroy_node()
        rclpy.try_shutdown()
    harness.emit(outcome)
    sys.stdout.flush()


if __name__ == "__main__":
    main()
