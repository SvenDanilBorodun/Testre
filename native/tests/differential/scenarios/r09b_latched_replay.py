# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r09b_latched_replay (Appendix 1 R9b, R9c, A2 row 9): what a subscriber created after the publish receives.

A TRANSIENT_LOCAL writer replays the newest min(writer depth, reader depth) messages to a late TRANSIENT_LOCAL
reader (writer 5 -> reader 10 gets 5, reader 2 the newest 2) and nothing to a late VOLATILE reader; a VOLATILE
writer gives a late reader nothing; a TRANSIENT_LOCAL reader never matches a VOLATILE writer, not even for a
message published after it exists (QoS-incompatible), nor a RELIABLE reader a BEST_EFFORT writer, while a writer
made with a depth alone (rclpy's default QoS, RELIABLE) does meet an explicit RELIABLE reader; a late
TRANSIENT_LOCAL reader that is BEST_EFFORT gets no history from a latched writer, only what is published after it
exists (Fast DDS sends the history to a reliable reader only; C4-06: rosbridge 2.4.2 makes such a reader for a
latched topic whose publisher came after the page subscribed); R9c: a latched ``Bool`` ``False`` reaches a late
reader as ``False``. Compared: what each reader received.
"""

import time


def run(side):
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    from std_msgs.msg import Bool, String
    from scenario_kit import spin_for

    def qos(depth, latched, reliable=True):
        return QoSProfile(depth=depth,
                          reliability=ReliabilityPolicy.RELIABLE if reliable else ReliabilityPolicy.BEST_EFFORT,
                          durability=DurabilityPolicy.TRANSIENT_LOCAL if latched else DurabilityPolicy.VOLATILE)

    rclpy.init()
    node = rclpy.create_node("r09b_latched_replay")
    writers = {
        "latched1": node.create_publisher(String, "/r09b/latched1", qos(1, True)),
        "latched5": node.create_publisher(String, "/r09b/latched5", qos(5, True)),
        "volatile": node.create_publisher(String, "/r09b/volatile", qos(10, False)),
        "best_effort": node.create_publisher(String, "/r09b/best_effort", qos(10, False, reliable=False)),
        "default_qos": node.create_publisher(String, "/r09b/default_qos", 10),
        "latched_be": node.create_publisher(String, "/r09b/latched_be", qos(1, True)),
    }
    flag = node.create_publisher(Bool, "/r09b/collision_flag", qos(1, True))
    for name, writer in writers.items():
        for number in range(7 if name == "latched5" else 1):
            message = String()
            message.data = f"{name}:{number}"
            writer.publish(message)
    falsy = Bool()
    falsy.data = False
    flag.publish(falsy)
    time.sleep(0.3)
    got = {}

    def reader(label, msg_type, topic, depth, latched, reliable=True):
        got[label] = []
        node.create_subscription(msg_type, topic, lambda m: got[label].append(m.data), qos(depth, latched, reliable))

    reader("latched1_to_latched_reader", String, "/r09b/latched1", 1, True)
    reader("latched1_to_volatile_reader", String, "/r09b/latched1", 1, False)
    reader("latched5_to_reader_depth10", String, "/r09b/latched5", 10, True)
    reader("latched5_to_reader_depth2", String, "/r09b/latched5", 2, True)
    reader("volatile_to_volatile_reader", String, "/r09b/volatile", 10, False)
    reader("volatile_to_latched_reader", String, "/r09b/volatile", 10, True)
    reader("collision_flag", Bool, "/r09b/collision_flag", 1, True)
    reader("best_effort_to_reliable_reader", String, "/r09b/best_effort", 10, False)
    reader("best_effort_to_best_effort_reader", String, "/r09b/best_effort", 10, False, reliable=False)
    reader("default_qos_to_reliable_reader", String, "/r09b/default_qos", 10, False)
    reader("latched_to_best_effort_latched_reader", String, "/r09b/latched_be", 1, True, reliable=False)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    spin_for(executor, 0.8)
    for name in ("volatile", "best_effort", "default_qos", "latched_be"):
        live = String()
        live.data = f"{name}:live"
        writers[name].publish(live)
    spin_for(executor, 0.5)
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return got
