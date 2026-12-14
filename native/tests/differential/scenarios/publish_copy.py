# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""publish_copy (the C4-03 verification's publish contract, owner decision 3 of C4-04): what a subscriber receives.

Real ROS hands a subscriber a message deserialised from what ``rosidl_generator_py``'s C conversion took out of
the published object. In process (``DELIVERED``): the subscriber's message is not the publisher's object and
does not change when the publisher mutates it afterwards (nor a late TRANSIENT_LOCAL reader's), and two
subscribers never share one; a float32 arrives rounded, an integer cut to its
width (uint16 ``1_000_000`` as ``16960``), ``True`` in an integer field as ``1``, a ``numpy.float64`` as a
``float``, a string up to its first NUL, a ``str`` in a string sequence as its characters; sequences arrive as
``array.array`` / ``list`` / ``numpy`` arrays. Each in a child process of its own (``MISTYPED``,
``children/publish_one.py``):
values real ROS aborts on (an apt-built standard type), corrupts (a colcon-built ``physical_ai_interfaces``
type) or fails on later - also with nobody subscribed - which the runtime refuses at ``publish``.
"""

from pathlib import Path
import subprocess

CHILD = Path(__file__).resolve().parents[1] / "children" / "publish_one.py"
# (package, type, field, Python expression)
DELIVERED = [
    ("physical_ai_interfaces", "HFOperationStatus", "progress_percentage", "0.1"),
    ("physical_ai_interfaces", "TaskInfo", "num_episodes", "1_000_000"),
    ("physical_ai_interfaces", "TaskInfo", "episode_time_s", "65_536 + 7"),
    ("physical_ai_interfaces", "Detection", "cx", "2 ** 31"),
    ("physical_ai_interfaces", "TaskInfo", "fps", "True"),
    ("geometry_msgs", "Vector3", "x", "numpy.float64(0.5)"),
    ("std_msgs", "String", "data", "'a\\x00b'"),
    ("sensor_msgs", "JointState", "name", "'ab'"),
    ("sensor_msgs", "JointState", "name", "('a', 'b')"),
    ("sensor_msgs", "JointState", "position", "[1.0, 2.5]"),
    ("sensor_msgs", "CompressedImage", "data", "b'\\xff\\xd8'"),
    ("nav_msgs", "Odometry", "pose", "__import__('geometry_msgs.msg', fromlist=['PoseWithCovariance'])"
                                     ".PoseWithCovariance()"),
]
MISTYPED = [
    ("geometry_msgs", "Vector3", "x", "1"),
    ("geometry_msgs", "Vector3", "x", "True"),
    ("geometry_msgs", "Vector3", "x", "numpy.float32(0.5)"),
    ("std_msgs", "Bool", "data", "1"),
    ("std_msgs", "Bool", "data", "numpy.True_"),
    ("std_msgs", "String", "data", "b'x'"),
    ("physical_ai_interfaces", "HFOperationStatus", "progress_percentage", "100"),
    ("physical_ai_interfaces", "TaskInfo", "private_mode", "1"),
    ("physical_ai_interfaces", "TaskInfo", "fps", "2.5"),
    ("physical_ai_interfaces", "TaskInfo", "fps", "-1"),
    ("physical_ai_interfaces", "TaskInfo", "fps", "numpy.int64(30)"),
    ("physical_ai_interfaces", "Detection", "cx", "numpy.int64(5)"),
    ("physical_ai_interfaces", "Detection", "cx", "2 ** 63"),
    ("physical_ai_interfaces", "TaskInfo", "num_episodes", "2 ** 64"),
    ("physical_ai_interfaces", "TaskInfo", "fps", "2.5", "nobody subscribes"),
]
CHILD_TIMEOUT_S = 60


def _in_process():
    """One node: the identity case, then every DELIVERED case through a publisher/subscription pair of its type."""
    import importlib
    import numpy
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from physical_ai_interfaces.msg import TaskInfo
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    from scenario_kit import spin_for, wait_until

    rclpy.init()
    node = rclpy.create_node("publish_copy")
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    pairs = {}

    def pair(msg_type):
        if msg_type not in pairs:
            topic = f"/publish_copy/type{len(pairs)}"
            received = []
            node.create_subscription(msg_type, topic, received.append, 10)
            publisher = node.create_publisher(msg_type, topic, 10)
            wait_until(lambda: publisher.get_subscription_count() == 1, 5.0)
            pairs[msg_type] = (publisher, received)
        return pairs[msg_type]

    publisher, received = pair(TaskInfo)
    second = []
    node.create_subscription(TaskInfo, "/publish_copy/type0", second.append, 10)
    wait_until(lambda: publisher.get_subscription_count() == 2, 5.0)
    latched = node.create_publisher(TaskInfo, "/publish_copy/latched", QoSProfile(
        depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL))
    status = TaskInfo()
    status.task_name = "before"
    status.tags = ["a"]
    publisher.publish(status)
    latched.publish(status)
    status.task_name = "after"
    status.tags.append("b")
    spin_for(executor, 0.3)
    late = []
    node.create_subscription(TaskInfo, "/publish_copy/latched", late.append, QoSProfile(
        depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL))
    spin_for(executor, 0.3)
    got, other = received.pop(), second.pop()
    identity = {"is_the_published_object": got is status, "task_name": got.task_name, "tags": list(got.tags),
                "two subscribers share one object": got is other,
                "a late latched reader gets": [late[0].task_name, list(late[0].tags)] if late else None}
    delivered = []
    for package, type_name, field, expression in DELIVERED:
        msg_type = getattr(importlib.import_module(f"{package}.msg"), type_name)
        publisher, received = pair(msg_type)
        message = msg_type()
        setattr(message, field, eval(expression, {"numpy": numpy}))  # noqa: S307 - the literal cases above
        publisher.publish(message)
        spin_for(executor, 0.2)
        value = getattr(received.pop(), field)
        delivered.append({"case": [package, type_name, field, expression], "delivered": repr(value),
                          "type": type(value).__name__})
    executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    return identity, delivered


def _one(side, case):
    child = subprocess.run(side.child([str(CHILD), *case]), capture_output=True, timeout=CHILD_TIMEOUT_S)
    import harness
    try:
        outcome = harness.parse(child.stdout.decode("utf-8", "replace"))
    except ValueError:
        outcome = {}
    return {"case": list(case), "exit": child.returncode, **outcome}


def run(side):
    identity, delivered = _in_process()
    return {"side": side.name, "identity": identity, "delivered": delivered,
            "mistyped": [_one(side, case) for case in MISTYPED]}
