# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The read-fail latch of the kernel's watchdogs (appendix protocol §5.5, G11), the Python reference of
``native/firmware/core/watchdog.c``'s ``bp_read_fail_update``, and a cycle-level timeline of it (the
``read_fail`` vector family).

A cycle with a servo missing starts (or continues) a miss window; BUS_FAULT latches once now − first
miss ≥ READ_FAIL_STOP (1.0 s, the driver's READ_FAIL_STOP_S); a full read clears it (after that cycle's
STATE). The heartbeat, stream and idle clocks of watchdog.c are proven on the soft board's injected
clock (test_native_kernel_scenarios.py), not by vectors.
"""

from __future__ import annotations

from .. import arm_spec_gen as spec

RF_NONE, RF_LATCH, RF_CLEAR = 0, 1, 2
READ_FAIL_US = round(spec.READ_FAIL_STOP_S * 1_000_000)


class ReadFail:
    def __init__(self):
        self.since_us = -1

    def update(self, now_us: int, missed_mask: int, latched: bool) -> int:
        if missed_mask == 0:
            self.since_us = -1
            return RF_CLEAR if latched else RF_NONE
        if self.since_us < 0:
            self.since_us = now_us
        if not latched and now_us - self.since_us >= READ_FAIL_US:
            return RF_LATCH
        return RF_NONE


def read_fail_timeline(cycle_times, missed):
    """The cycle indices at which BUS_FAULT latches and clears for per-cycle miss flags: [(i, 'latch'|
    'clear')]. ``cycle_times[i]`` is cycle i's read completion; ``missed[i]`` its missing-servo mask."""
    rf, latched, out = ReadFail(), False, []
    for i, (t, m) in enumerate(zip(cycle_times, missed)):
        v = rf.update(t, m, latched)
        if v == RF_LATCH:
            latched = True
            out.append((i, "latch"))
        elif v == RF_CLEAR:
            latched = False
            out.append((i, "clear"))
    return out
