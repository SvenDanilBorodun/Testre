# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r09a_burst_after_stall (Appendix 1 R9a): a BEST_EFFORT depth-32 subscription takes a burst while nobody spins.

30 numbered messages published while the subscriber's executor does not spin for 0.5 s all arrive in order;
then 40 more arrive as the newest 32 (KEEP_LAST drops the oldest). Compared: the numbers received each time.
"""

import time


def run(side):
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
    from std_msgs.msg import String
    from scenario_kit import spin_for, wait_until

    rclpy.init()
    node = rclpy.create_node("r09a_burst_after_stall")
    qos = QoSProfile(depth=32, history=HistoryPolicy.KEEP_LAST, reliability=ReliabilityPolicy.BEST_EFFORT)
    received = []
    node.create_subscription(String, "/r09a/burst", lambda m: received.append(int(m.data)), qos)
    publisher = node.create_publisher(String, "/r09a/burst", qos)
    wait_until(lambda: publisher.get_subscription_count() == 1, 5.0)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    observed = {}
    for label, count in (("thirty", 30), ("forty", 40)):
        received.clear()
        for number in range(count):
            message = String()
            message.data = str(number)
            publisher.publish(message)
        time.sleep(0.5)
        spin_for(executor, 0.5)
        observed[label] = list(received)
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return observed
