# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Clocks, times and durations (spec C, C4-04; Appendix 1 R17): rclpy's ``Clock``, ``Time``, ``Duration``.

A node's clock is the ROS clock, which is the wall clock (``time.time_ns()``) as long as sim time is off, as it
always is in the product: every stamp the node makes itself is wall time (R17). ``STEADY_TIME`` is
``time.monotonic_ns()`` (the executor's timeout timers). Timers never read these clocks: they run on
``time.monotonic_ns()`` (``timer.py``, R11's INTENTIONAL difference).
"""

from __future__ import annotations

import enum
import time

from edubotics_runtime.handle import Handle

S_TO_NS = 1000 * 1000 * 1000


class ClockType(enum.IntEnum):
    """rclpy's ``rclpy.clock_type.ClockType`` (rcl's numbering)."""

    UNINITIALIZED = 0
    ROS_TIME = 1
    SYSTEM_TIME = 2
    STEADY_TIME = 3


class ClockHandle(Handle):
    """``_rclpy.Clock``: reads its time source."""

    def __init__(self, clock_type: ClockType) -> None:
        super().__init__()
        self._now = time.monotonic_ns if clock_type == ClockType.STEADY_TIME else time.time_ns

    def get_now_ns(self) -> int:
        return self._now()


class Clock:
    """rclpy's ``rclpy.clock.Clock`` (``now`` and ``clock_type``)."""

    def __init__(self, *, clock_type: ClockType = ClockType.SYSTEM_TIME) -> None:
        if not isinstance(clock_type, ClockType):
            raise TypeError("Clock type must be a ClockType enum")
        self._clock_type = clock_type
        self.__clock = ClockHandle(clock_type)

    @property
    def clock_type(self) -> ClockType:
        return self._clock_type

    @property
    def handle(self) -> ClockHandle:
        return self.__clock

    def __repr__(self) -> str:
        return f"Clock(clock_type={self.clock_type.name})"

    def now(self) -> "Time":
        with self.handle:
            return Time(nanoseconds=self.__clock.get_now_ns(), clock_type=self.clock_type)


class Duration:
    """rclpy's ``rclpy.duration.Duration``."""

    def __init__(self, *, seconds=0, nanoseconds: int = 0) -> None:
        total = int(seconds * S_TO_NS) + int(nanoseconds)
        if not -2 ** 63 <= total < 2 ** 63:
            raise OverflowError("Total nanoseconds value is too large to store in C duration.")
        self._nanoseconds = total

    @property
    def nanoseconds(self) -> int:
        return self._nanoseconds

    def __repr__(self) -> str:
        return f"Duration(nanoseconds={self.nanoseconds})"

    def __eq__(self, other) -> bool:
        if isinstance(other, Duration):
            return self.nanoseconds == other.nanoseconds
        raise TypeError("Can't compare duration with object of type: ", type(other))

    def __lt__(self, other) -> bool:
        if isinstance(other, Duration):
            return self.nanoseconds < other.nanoseconds
        return NotImplemented

    def __le__(self, other) -> bool:
        if isinstance(other, Duration):
            return self.nanoseconds <= other.nanoseconds
        return NotImplemented

    def to_msg(self):
        from builtin_interfaces.msg import Duration as DurationMsg
        seconds, nanoseconds = divmod(self.nanoseconds, S_TO_NS)
        return DurationMsg(sec=seconds, nanosec=nanoseconds)


class Time:
    """rclpy's ``rclpy.time.Time``."""

    def __init__(self, *, seconds=0, nanoseconds: int = 0, clock_type: ClockType = ClockType.SYSTEM_TIME) -> None:
        if not isinstance(clock_type, ClockType):
            raise TypeError("Clock type must be a ClockType enum")
        if seconds < 0:
            raise ValueError("Seconds value must not be negative")
        if nanoseconds < 0:
            raise ValueError("Nanoseconds value must not be negative")
        total = int(seconds * S_TO_NS) + int(nanoseconds)
        if total >= 2 ** 63:
            raise OverflowError("Total nanoseconds value is too large to store in C time point.")
        self._nanoseconds = total
        self._clock_type = clock_type

    @property
    def nanoseconds(self) -> int:
        return self._nanoseconds

    @property
    def clock_type(self) -> ClockType:
        return self._clock_type

    def seconds_nanoseconds(self) -> tuple:
        return divmod(self.nanoseconds, S_TO_NS)

    def __repr__(self) -> str:
        return f"Time(nanoseconds={self.nanoseconds}, clock_type={self.clock_type.name})"

    def __add__(self, other):
        if isinstance(other, Duration):
            return Time(nanoseconds=self.nanoseconds + other.nanoseconds, clock_type=self.clock_type)
        return NotImplemented

    __radd__ = __add__

    def __sub__(self, other):
        if isinstance(other, Time):
            if self.clock_type != other.clock_type:
                raise TypeError("Can't subtract times with different clock types")
            return Duration(nanoseconds=self.nanoseconds - other.nanoseconds)
        if isinstance(other, Duration):
            return Time(nanoseconds=self.nanoseconds - other.nanoseconds, clock_type=self.clock_type)
        return NotImplemented

    def _comparable(self, other) -> bool:
        if not isinstance(other, Time):
            raise TypeError("Can't compare time with object of type: ", type(other))
        if self.clock_type != other.clock_type:
            raise TypeError("Can't compare times with different clock types")
        return True

    def __eq__(self, other) -> bool:
        return self._comparable(other) and self.nanoseconds == other.nanoseconds

    def __lt__(self, other) -> bool:
        return self._comparable(other) and self.nanoseconds < other.nanoseconds

    def __le__(self, other) -> bool:
        return self._comparable(other) and self.nanoseconds <= other.nanoseconds

    def __gt__(self, other) -> bool:
        return self._comparable(other) and self.nanoseconds > other.nanoseconds

    def __ge__(self, other) -> bool:
        return self._comparable(other) and self.nanoseconds >= other.nanoseconds

    def to_msg(self):
        from builtin_interfaces.msg import Time as TimeMsg
        seconds, nanoseconds = self.seconds_nanoseconds()
        return TimeMsg(sec=seconds, nanosec=nanoseconds)
