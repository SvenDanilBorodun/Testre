# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Runtime-only extension points for the arm bridge (spec C, C4-04 for C4-09; Appendix 1 A1 rule 4).

Not on the shim surface: real rclpy has neither, and the server package never calls them. They live outside the
four vendored files (IDEA-C1 condition a).

* ``register(node, with_node=name)``: ``node`` spins with the node called ``name`` - its entities become part
  of that node's collections, so whichever executor ``add_node``s that node (``main()``'s
  ``MultiThreadedExecutor``) serves them, and they leave with it (rclpy 7.1.4's ``remove_node`` and
  ``shutdown`` never call the ``Node.executor`` setter, so a setter alone could not see the node leave). The
  node called ``name`` may be created later (the bridge registers before the server node exists, C4-05's
  bootstrap order). A registered node is never added to an executor itself.
* ``at_init(make)``: ``make()`` runs once, inside the next ``rclpy.init()`` of the default context and before that returns.
  A node needs an initialised context, which only ``main()`` makes, and the bridge's rail subscription has to exist
  before the server node does (R9d). The parent's control channel is read after it, so no stop can come before it; what
  it raises leaves ``rclpy.init()``.
* ``busy_workers(executor)``: how many of the executor's workers run a callback now (for one log line), read
  from the vendored executor's own work tracker. The executor gives no group a reserved worker and no
  priority.
"""

from __future__ import annotations

_AT_INIT: list = []


def at_init(make) -> None:
    """Call ``make`` within the next ``rclpy.init()`` of the default context (see the module docstring)."""
    _AT_INIT.append(make)


def run_at_init() -> None:
    """``rclpy.init()``'s part of ``at_init``."""
    while _AT_INIT:
        _AT_INIT.pop(0)()


def register(node, *, with_node: str) -> None:
    """Make ``node`` spin with the node called ``with_node`` (see the module docstring)."""
    node._register_cospin(with_node)


def busy_workers(executor) -> int:
    """How many callbacks ``executor`` (a vendored ``MultiThreadedExecutor``) is running right now."""
    tracker = executor._work_tracker
    with tracker._work_condition:
        return tracker._num_work_executing
