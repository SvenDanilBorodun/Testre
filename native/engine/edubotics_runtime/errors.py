# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The exceptions rclpy 7.1.4 raises where the runtime raises (spec C, C4-04).

``RCLError`` is what rcl's failures surface as (a ``RuntimeError``, as in rclpy's C extension); the runtime
raises it exactly where rcl fails for the package: a wait set, timer or guard condition created on a context
that is shut down (Appendix 1 R14), a cancelled timer called, a publish after the shutdown. Its texts are
rcl's, without the source location rcl appends. ``InvalidHandle`` is a destroyed handle entered.
"""

from __future__ import annotations

CONTEXT_INVALID = ("the given context is not valid, either rcl_init() was not called or rcl_shutdown() was "
                   "called.")


class RCLError(RuntimeError):
    """An rcl failure (rclpy's ``_rclpy.RCLError``)."""


class InvalidHandle(Exception):
    """A destroyed handle was used (rclpy's ``rclpy.exceptions.InvalidHandle``)."""


class NotInitializedException(Exception):
    """rclpy's ``rclpy.exceptions.NotInitializedException``."""

    def __init__(self, message=None):
        Exception.__init__(self, f"rclpy.init() has not been called. msg:{message}" if message
                           else "rclpy.init() has not been called.")


class ParameterException(Exception):
    """rclpy's ``rclpy.exceptions.ParameterException``: ``<error>: <parameters>``."""

    def __init__(self, error_msg: str, parameters):
        Exception.__init__(self, f"{error_msg}: {parameters}")


class ParameterNotDeclaredException(ParameterException):
    def __init__(self, parameters):
        ParameterException.__init__(self, "Invalid access to undeclared parameter(s)", parameters)


class ParameterAlreadyDeclaredException(ParameterException):
    def __init__(self, parameters):
        ParameterException.__init__(self, "Parameter(s) already declared", parameters)


def not_served(owner: str, name: str) -> NotImplementedError:
    """The refusal of an rclpy name the runtime does not serve (Appendix 1 A1 rule 3: never a silent no-op)."""
    return NotImplementedError(f"{owner}.{name} is not served by the EduBotics runtime (spec C, Appendix 1 A1)")
