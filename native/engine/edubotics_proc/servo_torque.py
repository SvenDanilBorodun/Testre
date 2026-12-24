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

A servo that answers the read of its temperature and not the one after it keeps its old Torque_Enable under a young age; only the
board can tell that. Once STATE says what was READ, ``state`` is ``bool(torque_mask | that)``, and the rest of this is gone."""

from __future__ import annotations

from typing import Optional

SERVOS = 6
CYCLE_S = 0.01
READ_WITHIN_S = 0.5              # with one message lost it is 0.26 s; twice that


class ServoTorque:
    """Fed on one thread, in the order the board said it."""

    def __init__(self) -> None:
        self._begin()

    def _begin(self) -> None:
        self._boot_id, self._said_at, self._believed = None, float("-inf"), False
        self._let_go_at = float("-inf")
        self._read: dict = {}                    # servo: (whether it was on, when), on the board's clock

    def health(self, board_s: float, servos) -> None:
        for number, servo in enumerate(servos):              # one that was never read has the greatest age there is, 655 s
            self._read[number] = (servo["torque_enable"] != 0, board_s - servo["age_cycles"] * CYCLE_S)

    def let_go(self) -> None:
        """The board confirmed an „off“. It may have believed the arm limp before, and then its STATE does not change."""
        self._believed = True

    def state(self, board_s: float, boot_id: int, torque_mask: int) -> Optional[bool]:
        """Whether a servo is under power now."""
        if self._boot_id not in (None, boot_id) or board_s < self._said_at:
            self._begin()
        self._boot_id, self._said_at = boot_id, board_s
        if torque_mask:
            self._believed = True
            return True
        if self._believed:                       # the servos of this very cycle were read before it let go of them
            self._believed, self._let_go_at = False, board_s + CYCLE_S / 2
        read = [on for on, at in self._read.values() if at >= self._let_go_at and board_s - at <= READ_WITHIN_S]
        return True if any(read) else False if len(read) == SERVOS else None
