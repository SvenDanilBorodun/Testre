# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r19_subscription_count (Appendix 1 R19): ``Publisher.get_subscription_count()`` follows the subscriptions.

0 before, 1 once a subscription exists, 0 after it is destroyed (real rclpy: once discovery saw each change,
waited for up to 5 s each); and a BEST_EFFORT writer counts no RELIABLE reader (QoS-incompatible, given 1 s to
match anyway), then 1 once a BEST_EFFORT reader exists. Compared: the counts. The rosbridge adapter's browser
subscriptions are C4-06's ``test_rosbridge_subset.py``.
"""


def run(side):
    import time
    import rclpy
    from rclpy.qos import QoSProfile, ReliabilityPolicy
    from std_msgs.msg import Empty
    from scenario_kit import wait_until

    rclpy.init()
    node = rclpy.create_node("r19_subscription_count")
    publisher = node.create_publisher(Empty, "/r19/heartbeat", 10)
    counts = [publisher.get_subscription_count()]
    subscription = node.create_subscription(Empty, "/r19/heartbeat", lambda m: None, 10)
    wait_until(lambda: publisher.get_subscription_count() != counts[0], 5.0)
    counts.append(publisher.get_subscription_count())
    node.destroy_subscription(subscription)
    wait_until(lambda: publisher.get_subscription_count() != counts[1], 5.0)
    counts.append(publisher.get_subscription_count())
    best_effort = node.create_publisher(Empty, "/r19/best_effort", QoSProfile(
        depth=10, reliability=ReliabilityPolicy.BEST_EFFORT))
    node.create_subscription(Empty, "/r19/best_effort", lambda m: None, QoSProfile(
        depth=10, reliability=ReliabilityPolicy.RELIABLE))
    time.sleep(1.0)
    incompatible = [best_effort.get_subscription_count()]
    node.create_subscription(Empty, "/r19/best_effort", lambda m: None, QoSProfile(
        depth=10, reliability=ReliabilityPolicy.BEST_EFFORT))
    wait_until(lambda: best_effort.get_subscription_count() != incompatible[0], 5.0)
    incompatible.append(best_effort.get_subscription_count())
    node.destroy_node()
    rclpy.try_shutdown()
    return {"counts": counts, "best_effort_writer_counts": incompatible}
