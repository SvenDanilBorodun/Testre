# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``rclpy.signals`` of the EduBotics runtime (spec C, C4-04): what the vendored executor imports. The
runtime installs no signal handler, so nothing triggers these guard conditions: a shutdown wakes each executor
through the ``on_shutdown`` callback it registered (its ``wake``)."""

from edubotics_runtime.guard_condition import SignalHandlerGuardCondition  # noqa: F401
