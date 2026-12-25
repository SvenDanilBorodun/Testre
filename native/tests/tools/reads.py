# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Reading a stream until something is in it.

``while wanted not in got: got += client.recv(4096)`` has two ways to go on for ever, and a run then names no test. A stream that
is over gives nothing, at once and again and again. And one with a sign of life in it never runs into its socket's timeout."""

from __future__ import annotations

import time

WITHIN_S = 60.0


def until(read, there, within_s: float = WITHIN_S) -> bytes:
    """What ``read()`` gives until ``there(got)``. A read that takes too long itself is ended by its socket."""
    got, end = b"", time.monotonic() + within_s
    while not there(got):
        assert time.monotonic() < end, f"not within {within_s:.0f} s; the last of {len(got)} bytes: {got[-300:]!r}"
        more = read()
        assert more, f"the stream is over; the last of {len(got)} bytes: {got[-300:]!r}"
        got += more
    return got
