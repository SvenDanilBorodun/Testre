# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``rclpy.exceptions`` of the EduBotics runtime (spec C, C4-04): the exceptions the runtime raises."""

from edubotics_runtime.errors import (  # noqa: F401
    InvalidHandle, NotInitializedException, ParameterAlreadyDeclaredException, ParameterNotDeclaredException)
from edubotics_runtime.names import InvalidServiceNameException, InvalidTopicNameException  # noqa: F401
from edubotics_runtime.parameters import InvalidParameterTypeException  # noqa: F401
