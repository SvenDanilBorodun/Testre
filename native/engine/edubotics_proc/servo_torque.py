# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whether the arm is under power, by what its servos say (spec C, C4-09): for the arm bridge and for the station's look.

STATE's ``torque_mask`` is what the board BELIEVES: what it switched on and has not switched off. It says 0 beside a stiff arm when
another program had switched the servos on, or when a servo refused the board's own torque-off. HEALTH carries each servo's own
Torque_Enable. The board reads one servo in each cycle and sends all six ten times a second, so what HEALTH says is 0.16 s old at
most.

``True``: the board believes a servo under power, or one was read so. ``False``: every one was read as off, since the board
let go of it and within ``READ_WITHIN_S``. ``None``: neither, so nobody knows; for a moment after every „off“, for a read
from before it says nothing. No sentence calls an arm limp by a ``None``.

``whole`` is the other question, and the only one a torque hangs on (``torque.Power.let_go``): ALL six are under power, by the
board's belief or by what every one says. An arm of which one servo holds is stiff for whoever lifts it, and the other five
nobody has let go of.

A servo that answers the read of its temperature and not the one after it keeps its old Torque_Enable under a young age, and the
age is in cycles, which a cycle that takes too long stretches. HEALTH counts both since the one before it, and in ten cycles
each servo is read: so one with a count above 0 is not used, and one with none is a new read of all six. A cycle that begins
too late stretches the age as well and is counted by nobody, but the HEALTH then comes too late: such a one is not used either.
Once STATE says what was READ, this is gone."""

from __future__ import annotations

from typing import Optional

SERVOS = 6
CYCLE_S = 0.01
HEALTH_WITHIN_S = 0.105          # of the one before it: ten cycles, and half of one
READ_WITHIN_S = 0.5              # with one message lost it is 0.36 s
ALL = (1 << SERVOS) - 1


class ServoTorque:
    """Fed on one thread, in the order the board said it."""

    def __init__(self) -> None:
        self._begin()

    def _begin(self) -> None:
        self._boot_id, self._said_at, self._believed = None, float("-inf"), False
        self._let_go_at = float("-inf")
        self._health_at = float("-inf")          # the last one's date, whatever it was good for
        self._read: dict = {}                    # servo: (whether it was on, when), on the board's clock
        self.whole = False                       # by the last ``state``: all six are under power

    def health(self, given) -> None:
        """Spec B's HEALTH."""
        since, self._health_at = given.board_us / 1e6 - self._health_at, given.board_us / 1e6
        if given.bus_missed or given.bus_corrupt or given.cycle_overruns or not 0 < since <= HEALTH_WITHIN_S:
            return
        for number, servo in enumerate(given.servos):        # one that was never read has the greatest age there is, 655 s
            self._read[number] = (servo["torque_enable"] != 0, given.board_us / 1e6 - servo["age_cycles"] * CYCLE_S)

    def let_go(self) -> None:
        """The board confirmed an „off“. It may have believed the arm limp before, and then its STATE does not change."""
        self._believed = True

    def state(self, board_s: float, boot_id: int, torque_mask: int) -> Optional[bool]:
        """Whether a servo is under power now."""
        if self._boot_id not in (None, boot_id) or board_s < self._said_at:
            self._begin()
        self._boot_id, self._said_at = boot_id, board_s
        self.whole = torque_mask == ALL
        if torque_mask:
            self._believed = True
            return True
        if self._believed:                       # the servos of this very cycle were read before it let go of them
            self._believed, self._let_go_at = False, board_s + CYCLE_S / 2
        read = [on for on, at in self._read.values() if self._let_go_at <= at <= board_s <= at + READ_WITHIN_S]
        self.whole = len(read) == SERVOS and all(read)
        return True if any(read) else False if len(read) == SERVOS else None
