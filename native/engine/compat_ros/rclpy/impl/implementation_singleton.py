# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``rclpy.impl.implementation_singleton`` of the EduBotics runtime (spec C, C4-04): the runtime in the place
of rclpy's C extension (``ros_shutdown.shutdown_error_types`` reads its ``RCLError``)."""

from edubotics_runtime.implementation import rclpy_implementation  # noqa: F401
