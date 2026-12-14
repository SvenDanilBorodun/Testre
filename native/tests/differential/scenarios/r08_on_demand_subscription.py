# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r08_on_demand_subscription (Appendix 1 R8): a subscription that comes and goes, the studio camera's shape.

A plain thread publishes numbered messages at 50 Hz; the subscription exists, is destroyed, and is created
again, 0.4 s each, on a node spun by a ``SingleThreadedExecutor`` loop. Compared: messages arrive in the first
and third phase, and none published while the subscription was gone arrives.
"""

import threading
import time


def run(side):
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from std_msgs.msg import String
    from scenario_kit import wait_until

    rclpy.init()
    node = rclpy.create_node("r08_on_demand_subscription")
    publisher = node.create_publisher(String, "/r08/frames", 10)
    received = []
    published = {"n": 0}
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    stop = threading.Event()

    def spin():
        while not stop.is_set():
            executor.spin_once(timeout_sec=0.05)

    def publish():
        while not stop.is_set():
            message = String()
            message.data = str(published["n"])
            published["n"] += 1
            publisher.publish(message)
            time.sleep(0.02)

    def subscribe():
        subscription = node.create_subscription(String, "/r08/frames", lambda m: received.append(int(m.data)), 10)
        wait_until(lambda: publisher.get_subscription_count() == 1, 5.0)
        return subscription

    threading.Thread(target=spin, daemon=True).start()
    threading.Thread(target=publish, daemon=True).start()
    first = subscribe()
    time.sleep(0.4)
    node.destroy_subscription(first)
    wait_until(lambda: publisher.get_subscription_count() == 0, 5.0)
    gone_from = published["n"]
    time.sleep(0.4)
    gone_until = published["n"]
    subscribe()
    time.sleep(0.4)
    stop.set()
    time.sleep(0.1)
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return {"first_phase": sum(1 for n in received if n < gone_from),
            "while_gone": sum(1 for n in received if gone_from <= n < gone_until),
            "third_phase": sum(1 for n in received if n >= gone_until)}
