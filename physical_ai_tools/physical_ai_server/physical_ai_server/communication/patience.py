#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The recorder waits for what is late, not for what is lost (spec C, C5-01; D-20261225-late-arm-readings-are-a-hole).

A sampler (``capture_timeline``) decides a frame once every source has something from after its instant, or a tenth of a
second later with what there is, and gives up what is a quarter of a second overdue. On a PC with too much to do the
readings come later than that, all of them, each with its own time. So a robot whose readings carry their own time is not
decided by the present but by a moment that stays behind it for as long as something is under way: ``Patience`` names that
moment, and the sampler, which is given nothing but a moment and the histories, is as it was.

Three things hold for the moment, in this order: it never goes back; it is ``WAIT_MAX_S`` behind the present at most, and
what is still missing then is a hole (``TakeIntegrity``); it stays within ``MARGIN_S`` of the newest reading of the source
that is furthest behind, so no frame is decided without it, and moves on by no more slots than the sampler decides in one
tick, so none is given up while it catches up. When nothing is late it is the present.

The standard library only, like the sampler."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

Item = Tuple[int, float, float, Any]             # (seq, arrival, t, msg), as in capture_timeline

# The board stops the arm when it hears nothing from the robot tier for a second (SPEC-B 8.3), and then nobody leads any
# more: whatever stands still for longer has ended the take already. The rings hold 2.1 s of a 30 Hz camera and 2.5 s of
# the arm.
WAIT_MAX_S = 1.0


class Patience:
    def __init__(self, sampler) -> None:
        self._step = sampler.MAX_SLOTS_PER_TICK * sampler.T
        self._margin = sampler.MARGIN_S
        self._moment: Optional[float] = None
        self.longest_s = 0.0                     # how far behind the present it was at most; the node begins it anew per take

    def as_of(self, now: float, cams: Dict[str, List[Item]], follower: List[Item],
              leader: Optional[List[Item]]) -> tuple:
        """``decide_due``'s four arguments: the moment, and the histories as they would have been then."""
        now = float(now)
        if self._moment is None:                 # the sampler's grid begins at the present
            self._moment = now
            return now, cams, follower, leader
        newest = [items[-1][2] for items in (*cams.values(), follower, leader) if items]
        moment = min([now, self._moment + self._step] + [t + self._margin for t in newest])
        moment = self._moment = max(moment, now - WAIT_MAX_S, self._moment)
        self.longest_s = max(self.longest_s, now - moment)
        if moment >= now:
            return now, cams, follower, leader
        return (moment, {name: _by_then(items, moment) for name, items in cams.items()}, _by_then(follower, moment),
                None if leader is None else _by_then(leader, moment))


def _by_then(items: List[Item], moment: float) -> List[Item]:
    """What came after the moment counts as come at it: the sampler looks for holes only among what has come, and would
    take the newest picture and overlook the hole before it."""
    return [item if item[1] <= moment else (item[0], moment, item[2], item[3]) for item in items or []]
