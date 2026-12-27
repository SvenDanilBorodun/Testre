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

So „Jetzt speichern" and „Beenden" are pressed while the last frames before them are not decided yet, and what the student
did in those belongs to the take. A press counts for the moment it was made: the take goes on until a frame behind it comes up.

And who is asked for it afterwards: a tick that comes late, which the node judges for itself anyway
(``_record_tick_on_time``) and says here, is the recorder's own stand-still, seen on its own clock. A hole that those cover for
the most part, and that would be none without them, is the PC's; any other is the camera's or the arm's, which somebody can put right.

The standard library only, like the sampler."""

from __future__ import annotations

from collections import deque
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

Item = Tuple[int, float, float, Any]             # (seq, arrival, t, msg), as in capture_timeline

# The board stops the arm when it hears nothing from the robot tier for a second (SPEC-B 8.3), and then nobody leads any
# more: whatever stands still for longer has ended the take already. The rings hold 2.1 s of a 30 Hz camera and 2.5 s of
# the arm.
WAIT_MAX_S = 1.0
# A leader that is silent ends the session after 2 s (signal_status.SOURCE_STOPPED_S), once the ticks come in time again.
LATELY_S = 5.0


class Patience:
    def __init__(self, sampler) -> None:
        self._step = sampler.MAX_SLOTS_PER_TICK * sampler.T
        self._margin = sampler.MARGIN_S
        self._moment: Optional[float] = None
        self.longest_s = 0.0                     # how far behind the present it was at most; the node begins it anew per take
        self._press: Optional[tuple] = None      # (when, in which take, "save" or "finish")
        self._pressing = threading.Lock()        # the command and the record tick are two threads
        # (from, to) of each tick that came late: at 30 frames a second a take of two minutes in which every one does.
        self._stood_still: deque = deque(maxlen=2048)

    def as_of(self, now: float, cams: Dict[str, List[Item]], follower: List[Item],
              leader: Optional[List[Item]]) -> tuple:
        """``decide_due``'s four arguments: the moment, and the histories as they would have been then."""
        now = float(now)
        cams = {name: _on_their_usual_way(items or [], self._margin) for name, items in cams.items()}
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

    def stood_still(self, since: float, to: float) -> None:
        """The recorder's tick at ``to`` came late behind the one at ``since``, by the node's rule."""
        self._stood_still.append((since, to))

    def gap_source(self, integrity) -> Optional[Tuple[str, Optional[str]]]:
        """``TakeIntegrity.gap_source`` with ``('pc', None)`` for a take whose every hole the recorder's own stand-stills explain."""
        if integrity.gap_source() is None:
            return None
        return next((whose for whose, begins, ends in integrity.holes()
                     if not self._explains(begins, ends, integrity.gap_threshold_s)), ('pc', None))

    def _explains(self, begins: float, ends: float, bar: float) -> bool:
        """One tick a little late in a hole that is just long enough is not its reason: hence most of it."""
        stood = 0.0
        for since, to in reversed(self._stood_still):    # asked after every frame, and none before the hole matters
            if to <= begins:
                break
            stood += max(0.0, min(ends, to) - max(begins, since))
        return stood > (ends - begins) / 2 and ends - begins - stood < bar

    def who_stopped(self, stopped: tuple, nobody_leads: str, now: float) -> tuple:
        """The source that fell silent, or ``('pc', None)`` for a leader that is there and leads nobody any more because the PC
        stood still for longer than the board waits. What the arm link says of the leader stays the leader's."""
        if stopped[0] == 'leader' and nobody_leads == 'teleop_off' and any(
                to - since >= WAIT_MAX_S and now - to < LATELY_S for since, to in self._stood_still):
            return ('pc', None)
        return stopped

    def press(self, kind: str, recorder, youngest_s: float) -> bool:
        """In a take that is old enough to be saved: remembered, and True. False: it takes effect at once, as ever. A second press
        may ask for the end of the session as well; the take ends where the first one was."""
        now, take = time.monotonic(), recorder.run_entered_mono
        if recorder.get_status() != 'run' or take is None or now - take < youngest_s:
            return False
        with self._pressing:
            at, of, asked = self._press or (now, take, kind)
            self._press = (at, of, 'finish' if 'finish' in (asked, kind) else kind) if of == take else (now, take, kind)
        return True

    def ends_the_take(self, recorder, moment: float) -> bool:
        """In the record tick, under the recorder's lock: a press takes effect once ``moment`` is behind it. A take that is over
        by itself, discarded or full, takes „Jetzt speichern" along; „Beenden" was meant for the session."""
        with self._pressing:
            if self._press is None:
                return False
            at, of, kind = self._press
            its_take = recorder.get_status() == 'run' and recorder.run_entered_mono == of
            if its_take and moment <= at:
                return False
            self._press = None
        if kind == 'finish':
            recorder.record_finish()
        elif its_take:
            recorder.record_early_save()
        return True


def _on_their_usual_way(items: List[Item], margin: float) -> List[Item]:
    """A picture that came late counts as come after its camera's usual way, and that is asked of the ones that came in time: the
    grid rule asks the last 60 (``capture_timeline._camera_delay``), and after some stand-stills most of those were late."""
    in_time = sorted(arrival - t for _, arrival, t, _ in items if arrival - t <= margin)
    if len(in_time) == len(items):
        return items
    usual = in_time[len(in_time) // 2] if in_time else 0.0
    return [item if item[1] - item[2] <= margin else (item[0], item[2] + usual, item[2], item[3]) for item in items]


def _by_then(items: List[Item], moment: float) -> List[Item]:
    """What came after the moment counts as come at it: the sampler looks for holes only among what has come, and would
    take the newest picture and overlook the hole before it."""
    return [item if item[1] <= moment else (item[0], moment, item[2], item[3]) for item in items or []]
