# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What both ends of the station's internal hops agree on (spec C, C4-06, C4-07; Appendix 4 B2). The standard library
only: the station's front never loads the robot's stack, so that the window comes up when that stack does not.

The station relays the page's ``ROSBRIDGE_PATH`` and ``STREAM_PATH`` to the robot tier path for path and carries
``HEADER`` exactly once with the tier's internal secret on every request of a hop. A secret - the internal one, and the
one-time key the host hands the station - is one line of ``SECRET_PATTERN`` on a child's stdin
(``spawn.spawn_child(stdin_lines=...)`` writes it, ``read_secret`` reads it): 43 to 128 characters of base64url, as
``secrets.token_urlsafe(32)`` makes, so it fits a header and a URL.
"""

from __future__ import annotations

import re

HEADER = "X-EduBotics-Internal"
ROSBRIDGE_PATH = "/rosbridge"
STREAM_PATH = "/video/stream"
SECRET_PATTERN = re.compile(r"[A-Za-z0-9_-]{43,128}")
SECRET_LINE_BYTES = 256


def read_secret(stream) -> str:
    """The first line of ``stream`` (binary), without its end (``\\n`` or ``\\r\\n``); ``ValueError`` when there is
    none or it is not exactly one line of ``SECRET_PATTERN`` (a ``\\r`` inside it is no line end: the part before it is
    no secret the parent sent). The one read a process makes of its stdin."""
    lines = stream.readline(SECRET_LINE_BYTES).splitlines()
    secret = lines[0].decode("ascii", "replace") if len(lines) == 1 else ""
    if not SECRET_PATTERN.fullmatch(secret):
        raise ValueError("no internal secret (43 to 128 characters of base64url) as the first line of stdin")
    return secret
