# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""QoS profiles and rmw's matching rules (spec C, C4-04; Appendix 1 R9a, R9b, R9e).

``QoSProfile`` takes rclpy's constructor and its defaults (rmw's default profile: KEEP_LAST, RELIABLE,
VOLATILE); history, depth, reliability and durability decide delivery, every other policy is accepted and has
no effect (the package sets none). ``compatible`` is the DDS request/offer rule both rmw implementations apply:
a RELIABLE reader never matches a BEST_EFFORT writer, a TRANSIENT_LOCAL reader never matches a VOLATILE writer
(rclpy, measured: 0 messages, even live). ``receives_history``: a latched writer's history goes to a late reader
only when it is TRANSIENT_LOCAL and RELIABLE; a TRANSIENT_LOCAL BEST_EFFORT one gets live messages only (Fast DDS
in the reference image, scenario ``r09b_latched_replay``).
"""

from __future__ import annotations

import enum


class HistoryPolicy(enum.IntEnum):
    SYSTEM_DEFAULT = 0
    KEEP_LAST = 1
    KEEP_ALL = 2
    UNKNOWN = 3


class ReliabilityPolicy(enum.IntEnum):
    SYSTEM_DEFAULT = 0
    RELIABLE = 1
    BEST_EFFORT = 2
    UNKNOWN = 3
    BEST_AVAILABLE = 4


class DurabilityPolicy(enum.IntEnum):
    SYSTEM_DEFAULT = 0
    TRANSIENT_LOCAL = 1
    VOLATILE = 2
    UNKNOWN = 3
    BEST_AVAILABLE = 4


class InvalidQoSProfileException(Exception):
    def __init__(self, *args):
        Exception.__init__(self, "Invalid QoSProfile", *args)


_DEFAULT_DEPTH = 10
_OTHER_POLICIES = ("lifespan", "deadline", "liveliness", "liveliness_lease_duration",
                   "avoid_ros_namespace_conventions")


class QoSProfile:
    """rclpy's ``rclpy.qos.QoSProfile``: history, depth, reliability, durability."""

    __slots__ = ("_history", "_depth", "_reliability", "_durability", "_others")

    def __init__(self, **kwargs) -> None:
        unknown = set(kwargs) - {"history", "depth", "reliability", "durability", *_OTHER_POLICIES}
        assert not unknown, f"Invalid arguments passed to constructor: {kwargs.keys()!r}"
        if "history" not in kwargs:
            if "depth" not in kwargs:
                raise InvalidQoSProfileException("History and/or depth settings are required.")
            kwargs["history"] = HistoryPolicy.KEEP_LAST
        self.history = kwargs["history"]
        if self.history == HistoryPolicy.KEEP_LAST and "depth" not in kwargs:
            raise InvalidQoSProfileException("History set to KEEP_LAST without a depth setting.")
        self.depth = kwargs.get("depth", _DEFAULT_DEPTH)
        self.reliability = kwargs.get("reliability", ReliabilityPolicy.RELIABLE)
        self.durability = kwargs.get("durability", DurabilityPolicy.VOLATILE)
        self._others = {name: kwargs[name] for name in _OTHER_POLICIES if name in kwargs}

    @property
    def history(self) -> HistoryPolicy:
        return self._history

    @history.setter
    def history(self, value) -> None:
        self._history = HistoryPolicy(value)

    @property
    def depth(self) -> int:
        return self._depth

    @depth.setter
    def depth(self, value) -> None:
        assert isinstance(value, int)
        self._depth = value

    @property
    def reliability(self) -> ReliabilityPolicy:
        return self._reliability

    @reliability.setter
    def reliability(self, value) -> None:
        self._reliability = ReliabilityPolicy(value)

    @property
    def durability(self) -> DurabilityPolicy:
        return self._durability

    @durability.setter
    def durability(self, value) -> None:
        self._durability = DurabilityPolicy(value)

    def __eq__(self, other) -> bool:
        return (isinstance(other, QoSProfile) and self.history == other.history and self.depth == other.depth
                and self.reliability == other.reliability and self.durability == other.durability
                and self._others == other._others)

    def __repr__(self) -> str:
        return (f"QoSProfile(history={self.history.name}, depth={self.depth}, "
                f"reliability={self.reliability.name}, durability={self.durability.name})")


def from_qos_or_depth(qos_or_depth) -> QoSProfile:
    """rclpy's ``Node._validate_qos_or_depth_parameter``: a profile, or an int depth (KEEP_LAST)."""
    if isinstance(qos_or_depth, QoSProfile):
        return qos_or_depth
    if isinstance(qos_or_depth, int):
        if qos_or_depth < 0:
            raise ValueError("history depth must be greater than or equal to zero")
        return QoSProfile(depth=qos_or_depth)
    raise TypeError("Expected QoSProfile or int, but received {!r}".format(type(qos_or_depth)))


def _reliable(qos: QoSProfile) -> bool:
    return qos.reliability in (ReliabilityPolicy.RELIABLE, ReliabilityPolicy.SYSTEM_DEFAULT)


def _transient_local(qos: QoSProfile) -> bool:
    return qos.durability == DurabilityPolicy.TRANSIENT_LOCAL


def compatible(writer: QoSProfile, reader: QoSProfile) -> bool:
    """Whether a writer offering ``writer`` matches a reader requesting ``reader``."""
    if _reliable(reader) and not _reliable(writer):
        return False
    if _transient_local(reader) and not _transient_local(writer):
        return False
    return True


def keeps(qos: QoSProfile):
    """How many messages a queue or a latched history of ``qos`` keeps (``None``: all)."""
    if qos.history == HistoryPolicy.KEEP_ALL:
        return None
    return max(qos.depth, 1)


def latches(qos: QoSProfile) -> bool:
    return _transient_local(qos)


def receives_history(reader: QoSProfile) -> bool:
    """Whether a late reader requesting ``reader`` receives a matching latched writer's history."""
    return _transient_local(reader) and _reliable(reader)
