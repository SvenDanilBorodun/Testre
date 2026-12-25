# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The address the window is sent to, with its one-time key (spec C, C4-12; Appendix 4 B2). The standard library only.

A key is made for each station and for each new session, goes to the station over its stdin or its channel, and stands in one
address. It is in no log line and on no command line.

``fresh`` is the word that makes the page forget the last student (``utils/bootScrub.js``). It is one for the whole start of the
app and goes along until the page has shown that it has forgotten: ``LATCH`` answers the word then. After that it is left out:
the page remembers in its ``sessionStorage`` that it did, which a new window does not have, so the same word would sign out the
student who is working.
"""

from __future__ import annotations

import secrets
import urllib.parse

LATCH = "sessionStorage.getItem('edubotics_boot_scrub')"         # bootScrub.js's BOOT_SCRUB_KEY


class Session:
    def __init__(self, version: str) -> None:
        self._version = version
        self._fresh = secrets.token_hex(16)
        self._key = None

    def new_key(self) -> str:
        """The next address's key, for the station."""
        self._key = secrets.token_urlsafe(32)
        return self._key

    def url(self, port: int) -> str:
        """Where the window goes now. Each key is good for one address."""
        key, self._key = self._key, None
        if key is None:
            raise RuntimeError("no key was made for this address")
        said = {"_v": self._version, **({"fresh": self._fresh} if self._fresh else {})}
        after = urllib.parse.quote("/?" + urllib.parse.urlencode(said), safe="")
        return f"http://127.0.0.1:{port}/__session?k={key}&next={after}"

    def page_said(self, latch) -> None:
        """What ``LATCH`` came to on a page that has loaded."""
        if latch == self._fresh:
            self._fresh = ""
