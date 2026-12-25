# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Time a process can count its patience by: a PC that sleeps uses none of it up (spec C, C4-08a). The standard library only."""

from __future__ import annotations

import time

SLICE_S = 1.0            # the longest wait between two looks; what one takes longer is sleep, not time


class AwakeClock:
    """The seconds this process was awake: a wait that took longer than two slices was a PC asleep or a process that
    stood still, and counts as two. Monotonic time goes on in both (Windows' performance counter counts through sleep)."""

    def __init__(self, monotonic=time.monotonic) -> None:
        self._monotonic = monotonic
        self._last = monotonic()
        self._awake = 0.0

    def now(self) -> float:
        seen = self._monotonic()
        self._awake += min(seen - self._last, 2 * SLICE_S)
        self._last = seen
        return self._awake
