# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r22_name_resolution (Appendix 1 R22, A1 rule 6): a relative name is resolved against the namespace ``/``.

A publisher created as ``r22_heartbeat`` reaches a subscription on ``/r22_heartbeat``, and a publisher on
``/r22_beat`` reaches a subscription created as ``r22_beat``. Compared: both deliveries and each publisher's
``topic_name``.
"""


def run(side):
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from std_msgs.msg import String
    from scenario_kit import spin_for, wait_until

    rclpy.init()
    node = rclpy.create_node("r22_name_resolution")
    received = {"relative_to_absolute": [], "absolute_to_relative": []}
    relative = node.create_publisher(String, "r22_heartbeat", 10)
    node.create_subscription(String, "/r22_heartbeat", lambda m: received["relative_to_absolute"].append(m.data), 10)
    absolute = node.create_publisher(String, "/r22_beat", 10)
    node.create_subscription(String, "r22_beat", lambda m: received["absolute_to_relative"].append(m.data), 10)
    wait_until(lambda: relative.get_subscription_count() == 1 and absolute.get_subscription_count() == 1, 5.0)
    for publisher in (relative, absolute):
        message = String()
        message.data = "tick"
        publisher.publish(message)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    spin_for(executor, 0.5)
    executor.shutdown()
    names = {"relative": relative.topic_name, "absolute": absolute.topic_name}
    node.destroy_node()
    rclpy.try_shutdown()
    return {"received": received, "topic_names": names}
