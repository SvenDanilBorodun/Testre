# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""after_shutdown (Appendix 1 R14): what each call does once ``rclpy.shutdown()`` ended the default context.

``main()``'s ``finally`` and the stopped loops run after the shutdown: ``ok`` answers False, a publish raises
``RCLError``, a new node ``NotInitializedException``, a new timer ``RCLError``, ``try_shutdown`` returns, a second
``shutdown`` raises (the default context is a fresh, uninitialised one by then), and so does a new executor.
Compared: what each call returned or raised, the error's type and text up to rcl's source location.
"""


def _attempt(call):
    try:
        value = call()
        return f"returned {value!r}"
    except Exception as error:  # noqa: BLE001 - the outcome under test
        return f"{type(error).__name__}: {str(error).split(', at ')[0]}"


def run(side):
    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from std_msgs.msg import String

    rclpy.init()
    node = rclpy.create_node("after_shutdown")
    publisher = node.create_publisher(String, "/after_shutdown", 10)
    rclpy.shutdown()
    return {
        "ok": _attempt(rclpy.ok),
        "publish": _attempt(lambda: publisher.publish(String(data="late"))),
        "create_node": _attempt(lambda: rclpy.create_node("after_shutdown_late")),
        "create_timer": _attempt(lambda: node.create_timer(1.0, lambda: None)),
        "try_shutdown": _attempt(rclpy.try_shutdown),
        "shutdown_again": _attempt(rclpy.shutdown),
        "new_executor": _attempt(SingleThreadedExecutor),
    }
