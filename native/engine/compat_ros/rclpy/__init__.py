# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``rclpy`` for the EduBotics robot tier (spec C, C4-04; Appendix 1 A1, main file §15 IDEA-C1).

The scheduler is rclpy 7.1.4's own: ``executors.py``, ``callback_groups.py``, ``task.py`` and ``waitable.py``
of this package are byte-for-byte copies (``VENDORED.md``); every other module serves the thin layer
``edubotics_runtime`` under rclpy's import name. Only ``edubotics_robot.bootstrap.install()`` (C4-05) puts
``compat_ros`` on ``sys.path``; it never reaches a ROS image (``native/tests/test_compat_isolated.py``).

What the package and the arm side call here: ``init`` (which also starts the parent's control channel,
``edubotics_runtime.shutdown``; no signal handler is installed), ``ok``, ``create_node``, ``spin``,
``shutdown`` and ``try_shutdown``. Another public name of rclpy raises ``NotImplementedError``.
"""

import importlib

from edubotics_runtime import cospin as _cospin
from edubotics_runtime import shutdown as _control
from edubotics_runtime.context import get_default_context, ok, try_shutdown  # noqa: F401
from edubotics_runtime.context import shutdown as _shutdown
from edubotics_runtime.rclpy_api import refuse as _refuse

_global_executor = None


def init(*, args=None, context=None, domain_id=None, signal_handler_options=None) -> None:
    """Initialise ``context`` (default: the default context) from ``args`` (``--ros-args --params-file``)."""
    target = get_default_context() if context is None else context
    target.init(args, domain_id=domain_id)
    if target is get_default_context():
        _cospin.run_at_init()
        _control.start_for(target)


def shutdown(*, context=None, uninstall_handlers=None) -> None:
    _shutdown(context=context)


def create_node(node_name, *, context=None, **options):
    from edubotics_runtime.node import Node
    return Node(node_name, context=context, **options)


def get_global_executor():
    global _global_executor
    if _global_executor is None:
        from rclpy.executors import SingleThreadedExecutor
        _global_executor = SingleThreadedExecutor()

        def reset_executor():
            global _global_executor
            _global_executor.shutdown()
            _global_executor = None
        get_default_context().on_shutdown(reset_executor)
    return _global_executor


def spin(node, executor=None) -> None:
    executor = get_global_executor() if executor is None else executor
    try:
        executor.add_node(node)
        while executor.context.ok():
            executor.spin_once()
    finally:
        executor.remove_node(node)


def __getattr__(name):
    try:
        return importlib.import_module(f"{__name__}.{name}")
    except ModuleNotFoundError as error:
        if error.name != f"{__name__}.{name}":
            raise
    _refuse("rclpy", name)
