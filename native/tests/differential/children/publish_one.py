# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The child of ``publish_copy``: publish ONE message with one field set and say what a subscriber received.

``python publish_one.py <package> <Type> <field> <python expression> [nobody]`` (``numpy`` is in scope; with a
fifth argument no subscription exists). Its own process, because real ROS ABORTS on some values (an assertion
in an apt-built type's C conversion): the parent reads the exit status. Prints the harness's one result line:
``delivered`` with the field's ``repr``, its type and how many arrived, or ``raised`` with the exception's type;
and ``intended``, the ``repr`` of the value converted to the field's Python type (what an honest conversion would
have delivered), to tell a corrupted delivery from a faithful one.
"""

import importlib
import sys


def main() -> None:
    package, type_name, field, expression = sys.argv[1:5]
    subscribed = len(sys.argv) < 6
    import numpy
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    import harness
    from scenario_kit import spin_for, wait_until

    rclpy.init()
    node = rclpy.create_node("publish_one")
    msg_type = getattr(importlib.import_module(f"{package}.msg"), type_name)
    received = []
    if subscribed:
        node.create_subscription(msg_type, "/publish_one", received.append, 10)
    publisher = node.create_publisher(msg_type, "/publish_one", 10)
    wait_until(lambda: publisher.get_subscription_count() == int(subscribed), 5.0)
    message = msg_type()
    value = eval(expression, {"numpy": numpy})  # noqa: S307 - the parent's own literal cases
    setattr(message, field, value)
    convert = {"float": float, "double": float, "boolean": bool, "string": str}.get(
        msg_type.get_fields_and_field_types()[field], int)
    try:
        intended = repr(convert(value))
    except Exception:  # noqa: BLE001 - a value with no meaning in the field's type
        intended = None
    try:
        publisher.publish(message)
    except Exception as error:  # noqa: BLE001 - the outcome under test
        outcome = {"raised": type(error).__name__}
    else:
        executor = SingleThreadedExecutor()
        executor.add_node(node)
        spin_for(executor, 0.3)
        got = getattr(received[0], field) if received else None
        outcome = {"delivered": repr(got), "type": type(got).__name__, "count": len(received)}
        executor.shutdown()
    node.destroy_node()
    rclpy.try_shutdown()
    harness.emit({**outcome, "intended": intended})


if __name__ == "__main__":
    main()
