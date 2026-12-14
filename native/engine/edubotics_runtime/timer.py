# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Timers: rcl's timer rules (``rcl/src/rcl/timer.c``, rcl 9.2.7) and rclpy's ``Timer`` (spec C, C4-04; R11).

``TimerHandle`` is ``_rclpy.Timer``. Its rules, recorded from real rcl in the reference image with an injected
clock (``native/tests/differential/rcl_timer_rules.py``; ``test_differential.py`` replays them here):

* created at ``now``: the last call is ``now``, the next ``now + period``; ``autostart=False`` starts cancelled;
* ready when not cancelled and ``next <= now``;
* ``call_timer`` (also when not ready): last call ``now``; ``next += period``, and when that is not after
  ``now``, ``next += (1 + (now - next) // period) * period`` - the first grid point strictly after the call, so
  a stall gives ONE late call and passed grid points are skipped; a period of 0 is due again at once;
* ``reset_timer``: ``next = now + period``, not cancelled (the last call stays); ``cancel_timer``: cancelled,
  ``time_until_next_call()`` is ``None`` and ``call_timer`` raises ``RCLError``.

INTENTIONAL difference (Appendix 1 R11, revision 7): rcl runs a node's timers on the node's ROS clock (system
time); every runtime timer runs on ``time.monotonic_ns()``, so a wall-clock step neither stalls it nor makes it
call early.
"""

from __future__ import annotations

import threading
import time

from edubotics_runtime.errors import CONTEXT_INVALID, RCLError
from edubotics_runtime.handle import WaitableHandle


class TimerHandle(WaitableHandle):
    """``_rclpy.Timer(clock_handle, context_handle, period_ns, autostart)``; ``now_ns`` is the time source."""

    def __init__(self, clock_handle, context_handle, period_ns: int, autostart: bool = True,
                 now_ns=time.monotonic_ns) -> None:
        super().__init__()
        if not context_handle.ok():
            raise RCLError("failed to create timer: " + CONTEXT_INVALID)
        self._now = now_ns
        self._lock = threading.Lock()
        now = now_ns()
        self._period = int(period_ns)
        self._last_call = now
        self._next_call = now + self._period
        self._canceled = not autostart

    def call_timer(self) -> None:
        with self._lock:
            if self._canceled:
                raise RCLError("failed to call timer: timer is canceled")
            now = self._now()
            self._last_call = now
            following = self._next_call + self._period
            if following <= now:
                if self._period == 0:
                    following = now
                else:
                    following += (1 + (now - following) // self._period) * self._period
            self._next_call = following

    def is_timer_ready(self) -> bool:
        with self._lock:
            return not self._canceled and self._next_call - self._now() <= 0

    def time_until_next_call(self):
        with self._lock:
            return None if self._canceled else self._next_call - self._now()

    def time_since_last_call(self) -> int:
        with self._lock:
            return self._now() - self._last_call

    def reset_timer(self) -> None:
        with self._lock:
            self._next_call = self._now() + self._period
            self._canceled = False
        self._notify()          # rcl triggers the timer's guard condition: a waiting executor re-reads the deadline

    def cancel_timer(self) -> None:
        with self._lock:
            self._canceled = True

    def is_timer_canceled(self) -> bool:
        with self._lock:
            return self._canceled

    def get_timer_period(self) -> int:
        with self._lock:
            return self._period

    def change_timer_period(self, period_ns: int) -> int:
        with self._lock:
            previous, self._period = self._period, int(period_ns)
            return previous

    def next_call_ns(self):
        """The monotonic time a wait on this timer must end at, ``None`` when cancelled."""
        with self._lock:
            return None if self._canceled else self._next_call


class Timer:
    """rclpy's ``rclpy.timer.Timer`` over a ``TimerHandle`` (what ``Node.create_timer`` returns)."""

    def __init__(self, callback, callback_group, timer_period_ns: int, clock, *, context=None,
                 autostart: bool = True) -> None:
        from edubotics_runtime.context import get_default_context
        self._context = get_default_context() if context is None else context
        self._clock = clock
        with self._clock.handle, self._context.handle:
            self.__timer = TimerHandle(self._clock.handle, self._context.handle, timer_period_ns, autostart)
        self.callback = callback
        self.callback_group = callback_group
        self._executor_event = False

    @property
    def handle(self):
        return self.__timer

    def destroy(self) -> None:
        self.__timer.destroy_when_not_in_use()

    @property
    def clock(self):
        return self._clock

    @property
    def timer_period_ns(self) -> int:
        with self.__timer:
            return self.__timer.get_timer_period()

    @timer_period_ns.setter
    def timer_period_ns(self, value) -> None:
        with self.__timer:
            self.__timer.change_timer_period(int(value))

    def is_ready(self) -> bool:
        with self.__timer:
            return self.__timer.is_timer_ready()

    def is_canceled(self) -> bool:
        with self.__timer:
            return self.__timer.is_timer_canceled()

    def cancel(self) -> None:
        with self.__timer:
            self.__timer.cancel_timer()

    def reset(self) -> None:
        with self.__timer:
            self.__timer.reset_timer()

    def time_since_last_call(self) -> int:
        with self.__timer:
            return self.__timer.time_since_last_call()

    def time_until_next_call(self):
        with self.__timer:
            return self.__timer.time_until_next_call()
