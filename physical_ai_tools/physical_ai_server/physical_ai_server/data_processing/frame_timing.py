#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The timing column of a dataset: how old everything in a frame is (spec C, C5-01; owner N5).

One float32 feature, ``edubotics.timing``, outside the ``observation.*`` and ``action`` names, so LeRobot
(``dataset_to_policy_features``) and the cloud API skip it and a policy trains as without it. Only a robot whose config says
``record_timing_column`` writes it: a new feature would keep every older dataset from being continued.

The standard library only: the node, the DataManager and the fence's fixture read it, the deps-free tests by its path."""

from __future__ import annotations

from typing import List, Sequence

KEY = 'edubotics.timing'
UNKNOWN = -1.0          # no age is negative; NaN would go into the dataset's statistics


def names(cameras: Sequence[str]) -> List[str]:
    """``slot_s``: the frame's instant since the take began. ``*_age_s``: how long before that instant it was true, by the
    likeliest time of it, not the earliest. The action's is the middle between the question to the leader and its answer, so it
    is off by half of what the answer took at most, either way: 2 ms as a rule, and in a single frame of a computer that is
    full up to a quarter of a second. The column does not say by how much; the recorder judges a take by the earliest
    (``capture_timeline.TakeIntegrity``). A picture's time is when it can have been here at the quickest (``capture_timeline.ClockMap``), so how long the camera itself
    takes is not in it. ``*_repeat``: 1.0 when the camera's picture is the one of the frame before."""
    out = ['slot_s', 'state_age_s', 'action_age_s']
    for camera in cameras:
        out += [f'{camera}_image_age_s', f'{camera}_repeat']
    return out


def values(decision: dict, run_entered: float, cameras: Sequence[str]) -> List[float]:
    """Of one decided slot (``capture_timeline``'s decision)."""
    g = decision['g']
    leader = decision.get('lea')
    out = [g - run_entered, g - decision['fol'][2], UNKNOWN if leader is None else g - leader[2]]
    for camera in cameras:
        chosen = decision['cams'][camera]
        out += [g - chosen['item'][2], 1.0 if chosen['repeat'] else 0.0]
    return out


def unknown(cameras: Sequence[str]) -> List[float]:
    """Of a frame nobody can date: the sampler failed, and the tick took what was there."""
    return [UNKNOWN] * len(names(cameras))
