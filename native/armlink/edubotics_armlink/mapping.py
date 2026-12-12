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
"""

from __future__ import annotations

from typing import Optional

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
    return [convert.tick_to_rad(scale * tick + offset, sign)
            for tick, (scale, offset), sign in zip(leader_ticks, rows, convert.JOINT_SIGNS)]
