# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""load_distributions (main file §15 IDEA-C1 step 4): the scheduler under one artificial load, as distributions.

For 4 s, on the robot tier's shapes: a ``MultiThreadedExecutor(8)`` node with a 30 fps record tick in its own group,
a 100 ms status ticker in its own group and a deliberately slow default-group callback (60 ms every 200 ms); a
``SingleThreadedExecutor`` sensor node receiving two 30 fps 60 kB camera streams published from plain threads;
and two load threads, a CPU hog that drops the GIL often and a GIL holder that keeps it for 5 ms at a time. Recorded:
the record tick's lateness against its grid, the ticker's gaps, each camera's frame count and publish-to-callback
latency, as p50 / p90 / p99 / max. IDEA-C1 condition (e): these are REPORTED side by side, never compared - no test
claims identical behaviour under contention; ``SCHOOL-PC`` runs ``harness.py --side runtime load_distributions``.
Compared: only that every stream and timer ran.
"""

import math
import threading
import time

SECONDS = 4.0
FRAME_BYTES = 60_000


def _summary(values_ms: list) -> dict:
    if not values_ms:
        return {"n": 0}
    ordered = sorted(values_ms)

    def at(fraction):
        return round(ordered[min(len(ordered) - 1, int(fraction * len(ordered)))], 2)
    return {"n": len(ordered), "p50": at(0.5), "p90": at(0.9), "p99": at(0.99), "max": round(ordered[-1], 2)}


def run(side):
    import rclpy
    from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
    from rclpy.executors import MultiThreadedExecutor, SingleThreadedExecutor
    from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
    from sensor_msgs.msg import CompressedImage
    from scenario_kit import spin_in_thread, wait_until

    rclpy.init()
    stop = threading.Event()
    main = rclpy.create_node("load_main")
    tick_period = 1.0 / 30
    ticks, status = [], []
    created = time.monotonic()
    main.create_timer(tick_period, lambda: ticks.append(time.monotonic()),
                      callback_group=MutuallyExclusiveCallbackGroup())
    main.create_timer(0.1, lambda: status.append(time.monotonic()), callback_group=MutuallyExclusiveCallbackGroup())
    main.create_timer(0.2, lambda: time.sleep(0.06))
    main_executor = MultiThreadedExecutor(num_threads=8)
    main_executor.add_node(main)
    spin_in_thread(main_executor)

    sensors = rclpy.create_node("load_sensors")
    qos = QoSProfile(depth=4, history=HistoryPolicy.KEEP_LAST, reliability=ReliabilityPolicy.BEST_EFFORT)
    latency = {"scene": [], "gripper": []}

    def on_frame(camera):
        def callback(message):
            sent = message.header.stamp.sec * 10 ** 9 + message.header.stamp.nanosec
            latency[camera].append((time.time_ns() - sent) / 1e6)
        return callback
    publishers = {}
    for camera in latency:
        sensors.create_subscription(CompressedImage, f"/load/{camera}", on_frame(camera), qos)
        publishers[camera] = sensors.create_publisher(CompressedImage, f"/load/{camera}", qos)
    wait_until(lambda: all(p.get_subscription_count() == 1 for p in publishers.values()), 5.0)
    sensor_executor = SingleThreadedExecutor()
    sensor_executor.add_node(sensors)

    def sensor_loop():
        while not stop.is_set():
            sensor_executor.spin_once(timeout_sec=0.1)

    def camera(name):
        frame = bytes(FRAME_BYTES)
        next_at = time.monotonic()
        while not stop.is_set():
            message = CompressedImage(format="jpeg", data=frame)
            now = time.time_ns()
            message.header.stamp.sec, message.header.stamp.nanosec = divmod(now, 10 ** 9)
            publishers[name].publish(message)
            next_at += 1.0 / 30
            time.sleep(max(0.0, next_at - time.monotonic()))

    def cpu_hog():
        while not stop.is_set():
            sum(i * i for i in range(2000))

    def gil_holder():
        while not stop.is_set():
            end = time.perf_counter() + 0.005
            while time.perf_counter() < end:
                pass
            time.sleep(0.005)

    workers = [threading.Thread(target=t, args=a, daemon=True) for t, a in (
        (sensor_loop, ()), (camera, ("scene",)), (camera, ("gripper",)), (cpu_hog, ()), (gil_holder, ()))]
    for worker in workers:
        worker.start()
    time.sleep(SECONDS)
    stop.set()
    for worker in workers:
        worker.join(timeout=5)
    main_executor.shutdown()
    sensor_executor.shutdown()
    rclpy.try_shutdown()
    lateness = [((t - created) - math.floor((t - created) / tick_period) * tick_period) * 1000.0 for t in ticks]
    return {"record_tick_lateness_ms": _summary(lateness),
            "status_gaps_ms": _summary([(b - a) * 1000.0 for a, b in zip(status, status[1:])]),
            "frames": {name: len(values) for name, values in latency.items()},
            "frame_latency_ms": {name: _summary(values) for name, values in latency.items()}}
