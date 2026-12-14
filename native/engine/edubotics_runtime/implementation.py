# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``rclpy.impl.implementation_singleton.rclpy_implementation``: the runtime in the place of rclpy's C extension
(spec C, C4-04; Appendix 1 A1 rule 2).

Two readers: the vendored ``executors.py`` builds its wait sets from ``WaitSet``, and the package's
``ros_shutdown.shutdown_error_types`` reads ``RCLError``, the error a shutdown raises when it lands between
``spin()``'s ``context.ok()`` check and the next wait set (Appendix 1 R14). Anything else of rclpy's extension
is not served and says so.
"""

from __future__ import annotations

from edubotics_runtime.errors import RCLError, not_served
from edubotics_runtime.wait_set import WaitSet


class _Implementation:
    RCLError = RCLError
    WaitSet = WaitSet

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)
        raise not_served("rclpy_implementation", name)


rclpy_implementation = _Implementation()
