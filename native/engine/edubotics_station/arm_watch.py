# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whether somebody holds the arm: a dead man's switch, and the one place that says what a robot tier owes the station
about it (spec C, C4-08b; the tier's half is C4-09's, laying the arm down is C5-04's).

The board holds an arm under power for 300 s after the last heartbeat and then lets go of it (spec B §8.5). Nobody announces
that: a cable that is pulled, a tier that hangs, a line that is lost give no event. So the arm counts as held only while the
tier has said so lately, and everything else is „nobody holds it“; the board has the same switch, for the same reason.

**What a tier says**, in EVERY ``arm_state`` (``Supervisor`` names the other fields):

=================== ====================================================================================================
``held``            ``true``: within the last second (the board's own ``T_LINK``) the tier sent a heartbeat AND something came
                    from the board, over an arm link whose follower is ``ok``. One that was handed over has reached nobody
                    yet: an arm link that hangs takes them all. ``false``: anything else - the cable is out, the board or the
                    arm link is gone or hangs, the node's loop does not turn, the tier sends none while it ends. Read off the
                    last of both, never off „it began once“.
``torqued``         ``true`` BEFORE the arm is put under power, which waits until the station has taken the line, and the line
                    says ``held: true`` as well: an arm that nobody holds is not put under power. ``false`` only when all
                    six servos were read as off (``edubotics_proc.servo_torque``; the board's own belief is not enough);
                    ``null`` while nobody has read them, for a moment after every „off“ too. What was limp stays limp until
                    somebody says ``true``, also over the end of a tier: so one that lays the arm down says so first.
``follower_state``  ``ok`` only while the board is there.
=================== ====================================================================================================

**When:** at once when one of the three changes, and at least every ``WORD_S`` although nothing changed, from the moment the
arm link is connected until the process ends: before ``ready`` too, and while a recording is finalized after ``shutdown``.

**What the station makes of it:**

=================================================== ======================= ==============================================
the tier                                            the arm is              for how long
=================================================== ======================= ==============================================
says ``held``                                       held
says ``held: false``, follower not ``ok``           ``CUT_OFF``             from ``BLIP_S`` on, until the board has let go
says ``held: false``, follower ``ok``               ``ALONE``               the same
has said nothing for ``SILENT_S`` (from ``ready``   ``SILENT``              as long as it lives and is silent: it may hold
on, if it never spoke)                                                      the arm, and nobody knows since when not
is gone                                             ``ALONE``               until the board has let go, counted from the
                                                                            last of the pair; from the first ``false`` if
                                                                            that was its last word, ``WORD_S`` ago at most
is not there; a look finds the arm under power      ``ALONE``               ``LETS_GO_S``
is not there; the station that had the robot        ``ALONE``               what that one left of the time (``kit_state``);
before, any account's, left the arm so, or died,                            ``LETS_GO_S`` where nobody can tell
or left a note nobody can read
any of them, but the arm was limp the last time     limp: nothing to say
somebody knew
=================================================== ======================= ==============================================

Then the station looks once (``over``): a board that somebody started anew meanwhile holds for another 300 s, which no clock
of ours can know.
"""

from __future__ import annotations

import threading
import time
from typing import Optional

from edubotics_runtime.logger import Logger

WORD_S = 5.0                 # a tier speaks at least this often
STALL_S = 10.0               # ASSUMED, no school PC has been measured (docs/KNOWN-ISSUES.md): how long one keeps a sound process
#                              from speaking. What another program holds is given up after 5 s here (settings.PATIENCE_S); twice that
# Twice the longest a sound tier can be silent. Upwards the board is the bound: of its 300 s a student still has 270 minus the
# page's own 15 to read it and get to the arm.
SILENT_S = 2 * (WORD_S + STALL_S)
BLIP_S = 5.0                 # a link that is mended within 2 s (C4-09's ``MENDED_S``) is no news; twice that, and a little
# The longest the board holds on: 300 s, of which it counts only 95 % for the time before and in a restart of its own
# (``BP_IDLE_RTC_PCT``), so 316 s after the last heartbeat; and the station hears of an end a moment late.
LETS_GO_S = 330.0

ALONE, CUT_OFF, SILENT = "alone", "cut off", "silent"
_LOGGER = Logger("edubotics_station")


class ArmWatch:
    """Told from any thread, asked from any thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tier: Optional[int] = None         # the number of the one that lives
        self._limp = False                       # as far as anybody knows
        self._held: Optional[bool] = None        # the living tier's last word; None: it has said none
        self._heard: Optional[float] = None      # when; without a word, when it was ready; None: neither, or no tier
        self._from = 0.0                         # the end of the blip
        self._saw_it = False                     # the living tier's link has had the follower: else there is nothing to cut
        self._cut = False
        self._pair_ends = False                  # the tier is gone and its arm link is not: it may still hold the arm
        self.until: Optional[float] = None       # the board has let go of an arm nobody holds; None: nobody knows of one

    def alone(self) -> str:
        """``ALONE``, ``CUT_OFF`` or ``SILENT``; ``""`` while somebody holds the arm, or it is limp."""
        with self._lock:
            now = time.monotonic()
            if self._limp:
                return ""
            if self._heard is not None and now - self._heard > SILENT_S:
                return SILENT
            if self.until is None or not self._from <= now < self.until:
                return ""
            return CUT_OFF if self._cut else ALONE

    def _nobody_holds_it(self, blip: float = 0.0) -> None:
        """From now on, as far as anybody can tell: the last heartbeat was no later."""
        now = time.monotonic()
        self.until, self._from = now + LETS_GO_S, now + blip

    # ── the pair ───────────────────────────────────────────────────────────
    def tier_starts(self, number: int) -> None:
        with self._lock:
            self._tier, self._held, self._heard = number, None, None
            self._saw_it = self._pair_ends = False

    def tier_never_was(self) -> None:
        """It could not be started: nothing changed for the arm."""
        with self._lock:
            self._tier = None

    def tier_is_ready(self, number: int) -> None:
        with self._lock:
            if number == self._tier and self._heard is None:
                self._heard = time.monotonic()

    def word(self, number: int, event: dict) -> None:
        """An ``arm_state``, as it is read: not when the supervisor comes to it, which may be starting a process."""
        with self._lock:
            if number != self._tier:
                return
            now, torqued = time.monotonic(), event.get("torqued")
            there = event.get("follower_state", "ok") == "ok"
            held = there and event.get("held") is True          # not said is „no“
            comes_on = torqued is True and self._limp           # the board counts from a torque-on as well
            if isinstance(torqued, bool):
                self._limp = not torqued
            quiet = 0.0 if self._heard is None else now - self._heard
            if quiet > WORD_S + STALL_S:         # the PC slept, or STALL_S is too short for it
                _LOGGER.warning(f"the robot tier said nothing of its arm for {quiet:.0f} s")
            was, gap = self._held, quiet > SILENT_S
            self._held, self._heard = held, now
            self._saw_it, self._cut = self._saw_it or there, self._saw_it and not there
            if held:
                self.until = None
            elif was or gap or comes_on or self.until is None or now >= self.until and torqued:
                told = gap or self.until is not None and self._from <= now < self.until
                self._nobody_holds_it(0.0 if told else BLIP_S)

    def tier_is_gone(self) -> None:
        with self._lock:
            if self._tier is None:
                return
            now, knew = time.monotonic(), self._said_since_when()
            self._tier, self._held, self._heard = None, None, None
            if knew:                             # since the first ``false``, or since the tier before this one
                self._from = min(self._from, now)
            else:
                self._cut, self._pair_ends = False, True
                self._nobody_holds_it()

    def _said_since_when(self) -> bool:
        """Whether ``until`` counts for a tier that ends now: it never spoke, or its last word was a „no“, which still counts."""
        return self.until is not None and (
            self._heard is None or self._held is False and time.monotonic() - self._heard <= WORD_S)

    def pair_is_gone(self) -> None:
        with self._lock:
            if self._pair_ends:
                self._pair_ends = False
                self._nobody_holds_it()

    # ── without one ────────────────────────────────────────────────────────
    def looked(self, torqued: Optional[bool]) -> None:
        """What a look saw of the arm's power. It is no heartbeat, so it lengthens nothing."""
        with self._lock:
            if torqued is None:
                return
            self._limp = not torqued
            if torqued and (self.until is None or time.monotonic() >= self.until):
                self._cut = False
                self._nobody_holds_it()

    def over(self) -> bool:
        """Once, when the board has let go of an arm that nobody took since: what became of it, only a look can tell."""
        with self._lock:
            if self._tier is not None or self.until is None or time.monotonic() < self.until:
                return False
            self.until = None
            return not self._limp

    # ── from one station to the next (``kit_state``) ───────────────────────
    def left_s(self) -> float:
        """For how many seconds yet the board alone may hold the arm once this station lets go of the robot; 0.0 when it is limp,
        or nobody knows of one. Whatever still counts of a pair ends with that, whether or not anybody saw it end."""
        with self._lock:
            now, until = time.monotonic(), self.until
            if self._pair_ends or self._tier is not None and not self._said_since_when():
                until = now + LETS_GO_S
            return 0.0 if self._limp or until is None else max(0.0, until - now)

    def was_left(self, seconds: float) -> None:
        """By whoever had the robot before this station did, another account's or one that died; 0.0: nothing, whatever this one
        had left before."""
        with self._lock:
            self.until = None
            if seconds > 0.0:
                self._limp = self._cut = False
                self._nobody_holds_it()
                self.until -= LETS_GO_S - seconds
