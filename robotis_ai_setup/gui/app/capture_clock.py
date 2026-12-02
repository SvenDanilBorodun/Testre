# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""The capture clock of the camera bridge and the phone receiver (release 2.41.6).

A frame's wire ``capture_ns`` is ``capture_clock_ns()``: the monotonic
high-resolution counter (``time.perf_counter_ns``, QueryPerformanceCounter on
Windows) plus ONE offset to the unix epoch, taken once when this module is
imported. So the stamp is still about unix-epoch nanoseconds on the wire (the
ingest node and the recorder are unchanged), but unlike ``time.time_ns()`` it
never steps back when Windows corrects its wall clock and is not quantised to
the wall clock's ~15.6 ms tick: the recorder's ``ClockMap`` places every frame
where it was captured. Freshness gates keep ``time.monotonic()``.
"""

import time

_EPOCH_OFFSET_NS = time.time_ns() - time.perf_counter_ns()


def capture_clock_ns() -> int:
    """Nanoseconds since the unix epoch, from the monotonic counter (never steps)."""
    return time.perf_counter_ns() + _EPOCH_OFFSET_NS
