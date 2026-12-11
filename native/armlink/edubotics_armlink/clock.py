# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's clock (spec B, FX-E3): ``monotonic_ns`` and ``sleep``, injectable.

``SYSTEM`` is ``time.monotonic_ns``, the clock the engine's ``time.monotonic`` reads too (main spec §8.4).
``FakeClock`` stands still until a test moves it; ``sleep`` moves it, so a logic test never waits.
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


SYSTEM = SystemClock()
