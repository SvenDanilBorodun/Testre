# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``rclpy.qos`` of the EduBotics runtime (spec C, C4-04): the profile and the three policies the package uses.
Another public name of ``rclpy.qos`` raises ``NotImplementedError``."""

from edubotics_runtime.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy  # noqa: F401
from edubotics_runtime.rclpy_api import refuse as _refuse


def __getattr__(name):
    _refuse("rclpy.qos", name)
