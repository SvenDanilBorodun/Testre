# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``rclpy.signals`` of the EduBotics runtime (spec C, C4-04): what the vendored executor imports. The
runtime installs no signal handler; the context triggers these guard conditions when it shuts down."""

from edubotics_runtime.guard_condition import SignalHandlerGuardCondition  # noqa: F401
