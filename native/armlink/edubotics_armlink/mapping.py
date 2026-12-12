# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Leader ticks → follower radians (spec B, B13; owner O4).

The interim leader is provisioned like the follower — the same windows, ``Homing_Offset`` 0 at the same jig
pose (appendix protocol §6.5) — so a leader tick is the follower tick of the same pose, and the radians
follow with the follower's signs: the identity map. ``MAPS`` keeps one row per leader design, each joint
``(scale, offset)`` in ticks, follower tick = scale · leader tick + offset; O4's lighter leader adds its own
row (IDEA-B2: SO-101's recipe is the calibrated identity, i.e. a per-joint offset). The result is the
recorded action, before any clamp (main spec §8.3 ``LeaderSample.action_rad``).

**The seam** (leader design O4 §6.3). A single-turn servo reads 0…4095; the follower's joint-2 and joint-3 windows
end at tick 4095 (+π), where a limp arm laid forward rests, and one tick further the servo reads 0. Every follower
tick is therefore taken as the representative nearest its window's centre (``unwrap_tick``): unchanged for every tick
inside every window, and a reading up to half a turn past either end stays past THAT end — 0 on joint 2 is π plus one
tick, never −π (which the relay would have sent as the shoulder's goal 0 in one step). The representation flips only
in the middle of each joint's unreachable arc (joints 2/3 at tick 1023, the arm folded into its base).

**Continuity within a session** (verification of B14, round 2: the owner's rollover fix extended to every joint). The
centre rule still flips where a joint's own reading crosses half a turn from its centre — joints 1 and 5 at ±180°,
which a student can turn the leader through. ``ContinuousMap`` therefore unwraps each reading against the previous
ACCEPTED one (numpy.unwrap's rule: a step larger than half a turn is taken as the step the other way), however long
the time between them, and uses the centre rule only for the first reading of a session (``reset``, at PREPARE). It
never re-centres inside a session: every real discontinuity already ends the session (a failed leader port, the
engine's silence, the board's stream watchdog after 1 s), and re-centring after a stall with a joint more than half a
turn from its centre would jump the goal to the other window end. Only a hand turning a joint more than half a turn
inside one stall shorter than a second defeats it, and then the clamp holds a window end — a still mismatch, never
a sweep. The follower-window clamp holds a leader turned past a window end at that end.
"""

from __future__ import annotations

from typing import Optional

from edubotics_boardproto import arm_spec_gen as spec
from edubotics_boardproto import convert

MAPS = {
    "interim_identity": ((1, 0),) * 6,
}
ACTIVE = "interim_identity"


def follower_radians(leader_ticks, design: Optional[str] = None) -> Optional[list]:
    """The follower joint values (radians, follower joint order) of six leader ticks; None when one is missing.
    ``design`` None: the row ``ACTIVE`` names when the call is made."""
    if leader_ticks is None or len(leader_ticks) != len(convert.JOINT_SIGNS) or None in leader_ticks:
        return None
    rows = MAPS[ACTIVE if design is None else design]
    return [convert.tick_to_rad(unwrap_tick(scale * tick + offset, joint), sign)
            for joint, (tick, (scale, offset), sign) in enumerate(zip(leader_ticks, rows, convert.JOINT_SIGNS))]


def unwrap_tick(tick: int, joint: int) -> int:
    """``tick`` as the representative nearest the centre of the follower's window of ``joint`` (0-based)."""
    lo, hi = spec.WINDOWS[joint]
    return nearest_tick(tick, (lo + hi) // 2)


def nearest_tick(tick: int, ref: int) -> int:
    """The representative of ``tick`` (one turn = ``TICKS_PER_REV``) nearest ``ref``."""
    half = spec.TICKS_PER_REV // 2
    return ref + (tick - ref + half) % spec.TICKS_PER_REV - half


class ContinuousMap:
    """The leader map of one session, continuous at every joint (see the module docstring). Not thread-safe: the arm
    link calls it under the leader's lock, from PREPARE and from the relay."""

    def __init__(self, design: Optional[str] = None):
        self.design = design
        self.reset()

    def reset(self) -> None:
        """A new session (PREPARE): the next reading is taken by the window-centre rule."""
        self._ticks: Optional[list] = None          # the follower ticks of the last accepted reading, unwrapped

    def follower_radians(self, leader_ticks) -> Optional[list]:
        """The follower joint values of six leader ticks; None (nothing accepted, the state kept) when one is
        missing."""
        if leader_ticks is None or len(leader_ticks) != len(convert.JOINT_SIGNS) or None in leader_ticks:
            return None
        rows = MAPS[ACTIVE if self.design is None else self.design]
        raw = [scale * tick + offset for tick, (scale, offset) in zip(leader_ticks, rows)]
        if self._ticks is None:
            ticks = [unwrap_tick(r, joint) for joint, r in enumerate(raw)]
        else:
            ticks = [nearest_tick(r, prev) for r, prev in zip(raw, self._ticks)]
        self._ticks = ticks
        return [convert.tick_to_rad(t, sign) for t, sign in zip(ticks, convert.JOINT_SIGNS)]
