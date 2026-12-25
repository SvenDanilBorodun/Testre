# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's clock (spec B, FX-E3): ``monotonic_ns`` and ``sleep``, injectable.

``SYSTEM`` is ``time.monotonic_ns``, the clock the engine's ``time.monotonic`` reads too (main spec §8.4).
``FakeClock`` stands still until a test moves it; ``sleep`` moves it, so a logic test never waits.
``BoardClock`` says when a sample of the board was true.
"""

from __future__ import annotations

import time


class SystemClock:
    def monotonic_ns(self) -> int:
        return time.monotonic_ns()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


class FakeClock:
    """Simulated time in integer ns; nothing moves it but ``advance`` and ``sleep``."""

    def __init__(self, start_ns: int = 0):
        self.now_ns = int(start_ns)

    def monotonic_ns(self) -> int:
        return self.now_ns

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("time does not run backwards")
        self.now_ns += int(round(seconds * 1e9))

    def sleep(self, seconds: float) -> None:
        self.advance(seconds)


class BoardClock:
    """When the board took a sample, on this PC's clock. The moment it was FETCHED does not say that: while the program
    stands still the samples lie in the port, and a port that is full keeps the oldest. The board stamps each one with its
    own time, and the shortest way that one ever took is the distance of the two clocks. ``DRIFT`` is far more than two
    quartzes run apart; so a way that was short long ago is forgotten, and a backlog that grows is still seen as one."""

    DRIFT = 0.001

    def __init__(self):
        self._boot_id = self._board_ns = self._fetched_ns = self._ahead_ns = None

    def taken_ns(self, board_us: int, fetched_ns: int, boot_id: int) -> int:
        """Never after ``fetched_ns``. A board that restarted has a new clock."""
        board_ns = board_us * 1000
        ahead_ns = fetched_ns - board_ns
        if boot_id == self._boot_id and board_ns >= self._board_ns:
            ahead_ns = min(ahead_ns, self._ahead_ns + int((fetched_ns - self._fetched_ns) * self.DRIFT))
        self._boot_id, self._board_ns, self._fetched_ns, self._ahead_ns = boot_id, board_ns, fetched_ns, ahead_ns
        return board_ns + ahead_ns


SYSTEM = SystemClock()
