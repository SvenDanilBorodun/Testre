# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""ready_order (Appendix 1 A4): the order in which one wait's ready entities are served.

rclpy's ``_wait_for_ready_callbacks`` serves, per node, ``timers``, then ``subscriptions``, ``guards``,
``clients`` and ``services``, each in creation order - the vendored file decides it, the thin layer's
collections and wait set must feed it. Entities are created in the order srv1, sub1, tmr1, gc1, sub2, tmr2,
srv2 and all made ready (timers due, a message in each subscription, the guard triggered, a request at each
service, sent from a second node that is never spun) before a ``SingleThreadedExecutor`` serves them; each
callback disarms its entity. Compared: the order.
"""

import time


def run(side):
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from std_msgs.msg import String
    from std_srvs.srv import Trigger
    from scenario_kit import wait_until

    rclpy.init()
    node = rclpy.create_node("ready_order")
    order = []

    def service(label):
        def callback(request, response):
            order.append(label)
            return response
        return callback

    timers = {}

    def tick(label):
        def callback():
            order.append(label)
            timers[label].cancel()
        return callback

    def subscription(label, topic):
        node.create_subscription(String, topic, lambda m: order.append(label), 10)

    node.create_service(Trigger, "/ready_order/srv1", service("srv1"))
    subscription("sub1", "/ready_order/sub1")
    timers["tmr1"] = node.create_timer(0.001, tick("tmr1"))
    guard = node.create_guard_condition(lambda: order.append("gc1"))
    subscription("sub2", "/ready_order/sub2")
    timers["tmr2"] = node.create_timer(0.001, tick("tmr2"))
    node.create_service(Trigger, "/ready_order/srv2", service("srv2"))
    sender = rclpy.create_node("ready_order_sender")
    for topic in ("/ready_order/sub1", "/ready_order/sub2"):
        publisher = sender.create_publisher(String, topic, 10)
        wait_until(lambda: publisher.get_subscription_count() == 1, 5.0)
        message = String()
        message.data = topic
        publisher.publish(message)
    for name in ("/ready_order/srv1", "/ready_order/srv2"):
        client = sender.create_client(Trigger, name)
        client.wait_for_service(timeout_sec=5.0)
        client.call_async(Trigger.Request())
    guard.trigger()
    time.sleep(0.3)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    for _ in range(7):
        executor.spin_once(timeout_sec=1.0)
    executor.shutdown()
    sender.destroy_node()
    node.destroy_node()
    rclpy.try_shutdown()
    return {"order": order}
