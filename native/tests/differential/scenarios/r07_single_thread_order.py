# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r07_single_thread_order (Appendix 1 R7): one single-threaded node, two sources, per-source order.

The sensor node's shape: two subscriptions (RELIABLE, depth 100) on a node spun by a ``SingleThreadedExecutor``
(``spin_once(0.1)`` in a loop on its own thread); two plain threads publish numbered messages at 100 Hz and
30 Hz for 1 s. Compared: each topic's numbers strictly increase, both topics arrive, every callback runs on
one thread.
"""

import threading
import time


def run(side):
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.qos import QoSProfile, ReliabilityPolicy
    from std_msgs.msg import String
    from scenario_kit import wait_until

    rclpy.init()
    node = rclpy.create_node("r07_single_thread_order")
    qos = QoSProfile(depth=100, reliability=ReliabilityPolicy.RELIABLE)
    received = {"fast": [], "slow": []}
    threads = set()

    def on(topic):
        def callback(message):
            threads.add(threading.get_ident())
            received[topic].append(int(message.data))
        return callback

    publishers = {}
    for topic in received:
        node.create_subscription(String, f"/r07/{topic}", on(topic), qos)
        publishers[topic] = node.create_publisher(String, f"/r07/{topic}", qos)
    wait_until(lambda: all(p.get_subscription_count() == 1 for p in publishers.values()), 5.0)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    stop = threading.Event()

    def spin():
        while not stop.is_set():
            executor.spin_once(timeout_sec=0.1)
    spinner = threading.Thread(target=spin, daemon=True)
    spinner.start()

    def publish(topic, hz):
        for number in range(int(hz)):
            message = String()
            message.data = str(number)
            publishers[topic].publish(message)
            time.sleep(1.0 / hz)
    workers = [threading.Thread(target=publish, args=(topic, hz)) for topic, hz in (("fast", 100), ("slow", 30))]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    time.sleep(0.3)
    stop.set()
    spinner.join(timeout=5)
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return {"received": received, "callback_threads": len(threads)}
