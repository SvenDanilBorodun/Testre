# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r09e_reliable_keep_last (Appendix 1 R9e): RELIABLE depth 32 on a busy single-threaded node keeps up.

200 numbered messages at 100 Hz from a plain thread into a RELIABLE depth-32 subscription of a node whose
``SingleThreadedExecutor`` also serves a 10 ms timer working 2 ms. Compared: all 200 arrive, in order.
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
    node = rclpy.create_node("r09e_reliable_keep_last")
    qos = QoSProfile(depth=32, reliability=ReliabilityPolicy.RELIABLE)
    received = []
    node.create_subscription(String, "/r09e/state", lambda m: received.append(int(m.data)), qos)
    node.create_timer(0.01, lambda: time.sleep(0.002))
    publisher = node.create_publisher(String, "/r09e/state", qos)
    wait_until(lambda: publisher.get_subscription_count() == 1, 5.0)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    stop = threading.Event()

    def spin():
        while not stop.is_set():
            executor.spin_once(timeout_sec=0.1)
    threading.Thread(target=spin, daemon=True).start()
    for number in range(200):
        message = String()
        message.data = str(number)
        publisher.publish(message)
        time.sleep(0.01)
    wait_until(lambda: len(received) >= 200, 5.0)
    stop.set()
    time.sleep(0.2)
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return {"received": received}
