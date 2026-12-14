# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r18_subscribe_before_publish (Appendix 1 R9d, R18): a VOLATILE message reaches only subscriptions that exist.

A message published before the subscription exists is lost, one published after it exists is delivered (real
rclpy: once discovery matched them; the runtime has no discovery). Compared: what the subscription received.
"""


def run(side):
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from std_msgs.msg import String
    from scenario_kit import spin_for, wait_until

    rclpy.init()
    node = rclpy.create_node("r18_subscribe_before_publish")
    publisher = node.create_publisher(String, "/r18/rail", 10)
    received = []
    message = String()
    message.data = "before"
    publisher.publish(message)
    node.create_subscription(String, "/r18/rail", lambda m: received.append(m.data), 10)
    matched = wait_until(lambda: publisher.get_subscription_count() == 1, 5.0)
    message.data = "after"
    publisher.publish(message)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    spin_for(executor, 0.5)
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return {"matched": matched, "received": received}
