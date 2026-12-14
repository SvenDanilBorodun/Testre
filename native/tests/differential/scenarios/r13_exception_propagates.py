# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""r13_exception_propagates (Appendix 1 R13, A2 row 10): an exception in a callback leaves ``spin_once``.

A 10 ms timer raises ``RuntimeError``; ``spin_once`` is called in a loop for 0.5 s, on a
``MultiThreadedExecutor`` (the exception surfaces on a later ``spin_once``) and on a ``SingleThreadedExecutor``.
Compared: the exception's type and text came out of ``spin_once`` on both.
"""


def _spin(executor_type):
    import rclpy
    from scenario_kit import spin_for

    node = rclpy.create_node(f"r13_{executor_type.__name__.lower()}")

    def boom():
        raise RuntimeError("callback failed")
    node.create_timer(0.01, boom)
    executor = executor_type(num_threads=2) if executor_type.__name__.startswith("Multi") else executor_type()
    executor.add_node(node)
    try:
        spin_for(executor, 0.5)
        outcome = "swallowed"
    except RuntimeError as error:
        outcome = f"propagates: {type(error).__name__}: {error}"
    executor.shutdown()
    node.destroy_node()
    return outcome


def run(side):
    import rclpy
    from rclpy.executors import MultiThreadedExecutor, SingleThreadedExecutor

    rclpy.init()
    observed = {"multi": _spin(MultiThreadedExecutor), "single": _spin(SingleThreadedExecutor)}
    rclpy.try_shutdown()
    return observed
