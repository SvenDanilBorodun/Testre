# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""topic_type_mismatch: a publisher and a subscription of one topic but two types never meet.

A ``String`` publisher on one name, then a ``Bool`` subscription, a ``String`` subscription, a ``Bool`` publisher
and a ``Bool`` subscription of another node on it. Compared: whether each could be created, what the counts
say, and what each subscription received.
"""


def _attempt(call):
    try:
        return call(), None
    except Exception as error:  # noqa: BLE001 - the outcome under test
        return None, f"{type(error).__name__}: {str(error).split(', at ')[0]}"


def run(side):
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from std_msgs.msg import Bool, String
    from scenario_kit import spin_for, wait_until

    rclpy.init()
    node = rclpy.create_node("topic_type_mismatch")
    received = {"bool": [], "string": []}
    publisher, publisher_error = _attempt(lambda: node.create_publisher(String, "/mismatch", 10))
    _, bool_error = _attempt(lambda: node.create_subscription(Bool, "/mismatch", received["bool"].append, 10))
    _, string_error = _attempt(lambda: node.create_subscription(String, "/mismatch", received["string"].append, 10))
    _, bool_publisher_error = _attempt(lambda: node.create_publisher(Bool, "/mismatch", 10))
    other = rclpy.create_node("topic_type_mismatch_other")
    _, other_node_error = _attempt(lambda: other.create_subscription(Bool, "/mismatch", received["bool"].append, 10))
    other.destroy_node()
    counts = None
    if publisher is not None:
        wait_until(lambda: publisher.get_subscription_count() >= 1, 5.0)
        executor = SingleThreadedExecutor()
        executor.add_node(node)
        spin_for(executor, 0.2)
        counts = publisher.get_subscription_count()
        publisher.publish(String(data="text"))
        spin_for(executor, 0.5)
        executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return {"errors": {"publisher": publisher_error, "bool": bool_error, "string": string_error,
                       "bool_publisher": bool_publisher_error, "bool_on_another_node": other_node_error},
            "subscription_count": counts,
            "received": {kind: [repr(getattr(m, "data", m)) for m in messages] for kind, messages in received.items()}}
