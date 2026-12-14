# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""count_publishers: ``Node.count_publishers(topic)`` counts the topic's publishers of every node (spec C, C4-05).

The studio camera counts the publishers of its picture topic to tell a returning owner from a stale latched
state (``workflow/studio_camera.py::_watch_owner``, release 2.41.12). Observed: the count before any publisher,
after a publisher of another node, after one of the reading node itself, after the other node's is destroyed and
after the reading node's is destroyed (each change waited for up to 5 s: real rclpy learns it from the graph); a
relative name counts as its absolute one, and another topic counts 0. Compared: the counts.
"""

TOPIC = "/count_publishers/picture"


def run(side):
    import rclpy
    from std_msgs.msg import Empty
    from scenario_kit import wait_until

    rclpy.init()
    reader = rclpy.create_node("count_publishers_reader")
    owner = rclpy.create_node("count_publishers_owner")
    counts = [reader.count_publishers(TOPIC)]

    def changed(action) -> None:
        before = counts[-1]
        action()
        wait_until(lambda: reader.count_publishers(TOPIC) != before, 5.0)
        counts.append(reader.count_publishers(TOPIC))

    owned = {}
    changed(lambda: owned.setdefault("owner", owner.create_publisher(Empty, TOPIC, 1)))
    changed(lambda: owned.setdefault("reader", reader.create_publisher(Empty, TOPIC, 1)))
    relative = reader.count_publishers(TOPIC.lstrip("/"))
    other_topic = reader.count_publishers("/count_publishers/other")
    changed(lambda: owner.destroy_publisher(owned["owner"]))
    changed(lambda: reader.destroy_publisher(owned["reader"]))
    owner.destroy_node()
    reader.destroy_node()
    rclpy.try_shutdown()
    return {"counts": counts, "relative_name": relative, "other_topic": other_topic}
