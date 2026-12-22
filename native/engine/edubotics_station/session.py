# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The window's session with the station (spec C, C4-07; Appendix 4 B2).

The host mints a one-time key per station start, hands it over on the station's stdin and opens its window at
``PATH?k=<key>&next=<url-encoded path>``. ``redeem`` takes the key once and answers the window's cookie: 256 random bits
of the station's own, so neither the key in the window's first URL nor a process list ever holds the session.
"""

from __future__ import annotations

import hmac
import re
import secrets

PATH = "/__session"
COOKIE = "edubotics_host_session"
# A path of this origin in printable ASCII: no second slash or backslash that makes a browser read a host, no tab or
# line break, which a browser drops from a URL before it reads it.
_NEXT = re.compile(r"/(?!/)[\x21-\x5b\x5d-\x7e]*")


def _same(given: str, wanted: str) -> bool:
    return hmac.compare_digest(given.encode("utf-8", "surrogateescape"), wanted.encode("ascii"))


class HostSession:
    """The one session of a station's life."""

    def __init__(self, key: str) -> None:
        self._key = key
        self._value = secrets.token_urlsafe(32)

    def redeem(self, given: str):
        """The ``Set-Cookie`` value for the unspent one-time key, which is then spent; ``None`` for anything else."""
        if self._key is None or not _same(given, self._key):
            return None
        self._key = None
        return f"{COOKIE}={self._value}; HttpOnly; SameSite=Strict; Path=/"

    def holds(self, headers) -> bool:
        """Whether a request carries the window's cookie, whatever else its ``Cookie`` headers hold."""
        pairs = (part.strip().partition("=") for header in headers.getall("Cookie", []) for part in header.split(";"))
        return any(_same(value, self._value) for name, _, value in pairs if name == COOKIE)


def next_path(query):
    """The decoded query's one ``next``, or ``None`` when it is no path of this origin."""
    given = query.getall("next", [])
    return given[0] if len(given) == 1 and _NEXT.fullmatch(given[0]) else None
