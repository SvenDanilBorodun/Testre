# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The last lines of a native process (spec C, C4-05, C4-07). The standard library only.

The log sink writes from a daemon thread (``edubotics_runtime.logger``), so a process that returns from ``main()`` loses
what is still queued, and one that ends while the writer holds ``stderr``'s lock aborts. ``drain`` waits until nothing
is pending, ``WITHIN_S`` at most: longer only when nobody reads its stderr.
"""

from __future__ import annotations

import time

WITHIN_S = 2.0
POLL_S = 0.01


def drain(pending) -> None:
    """Wait until ``pending()`` is 0 (``SINK.pending``)."""
    end = time.monotonic() + WITHIN_S
    while pending() and time.monotonic() < end:
        time.sleep(POLL_S)
