# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Guard conditions (spec C, C4-04; Appendix 1 R5, R10): rclpy's ``GuardCondition`` and
``SignalHandlerGuardCondition`` over ``_rclpy.GuardCondition``.

A trigger is a flag, as rmw's: triggers that land before a wait takes them coalesce into one (R10), any
thread may trigger (the wait set it wakes runs the callback on the executor), and a wait that finds the flag
set takes it.
"""

from __future__ import annotations

import threading

from edubotics_runtime.errors import CONTEXT_INVALID, RCLError
from edubotics_runtime.handle import WaitableHandle


class GuardConditionHandle(WaitableHandle):
    """``_rclpy.GuardCondition(context_handle)``."""

    def __init__(self, context_handle) -> None:
        super().__init__()
        if not context_handle.ok():
            raise RCLError("failed to create guard_condition: " + CONTEXT_INVALID)
        self._flag_lock = threading.Lock()
        self._triggered = False

    def trigger_guard_condition(self) -> None:
        with self._flag_lock:
            self._triggered = True
        self._notify()

    def peek_triggered(self) -> bool:
        with self._flag_lock:
            return self._triggered

    def take_triggered(self) -> bool:
        with self._flag_lock:
            triggered, self._triggered = self._triggered, False
            return triggered


class GuardCondition:
    """rclpy's ``rclpy.guard_condition.GuardCondition``."""

    def __init__(self, callback, callback_group, context=None) -> None:
        from edubotics_runtime.context import get_default_context
        self._context = get_default_context() if context is None else context
        with self._context.handle:
            self.__gc = GuardConditionHandle(self._context.handle)
        self.callback = callback
        self.callback_group = callback_group
        self._executor_event = False
        self._executor_triggered = False

    def trigger(self) -> None:
        with self.__gc:
            self.__gc.trigger_guard_condition()

    @property
    def handle(self):
        return self.__gc

    def destroy(self) -> None:
        self.handle.destroy_when_not_in_use()


class SignalHandlerGuardCondition(GuardCondition):
    """rclpy's ``rclpy.signals.SignalHandlerGuardCondition``. rclpy's SIGINT handler triggers it; the runtime
    installs no signal handler, so nothing does: a shutdown wakes each executor through its ``on_shutdown(wake)``."""

    def __init__(self, context=None) -> None:
        super().__init__(callback=None, callback_group=None, context=context)
