# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``rclpy.utilities`` of the EduBotics runtime (spec C, C4-04): what the vendored executor imports."""

from edubotics_runtime.context import (  # noqa: F401
    get_default_context, ok, shutdown, timeout_sec_to_nsec, try_shutdown)
