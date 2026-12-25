# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one way a link leaves the app (spec C, C4-12). The window never opens a second one: whatever the page wants to open comes
here as an address, and two kinds of it go on.

* ``https`` with a host, no credentials, in printable ASCII without what could end a quotation, 2048 characters at most (the rules
  of the cloud's ``legal_links``, ``test_host_links.py`` holds them equal): the account's own browser.
* one file of the app itself, the Kamera-Tafel, which the page can only link to and a browser may not fetch (it has no session):
  the program this PC opens a PDF with, and the file is the installed one, never the address.

Everything else is refused: a program of Windows (``ms-settings:``), a file, plain http, another page of our own.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
from urllib.parse import urlsplit

URL_MAX = 2048
_CLEAN = re.compile(r"[\x21\x23-\x26\x28-\x3b\x3d\x3f-\x5b\x5d-\x5f\x61-\x7e]+")          # none of " ' < > \ `
BUNDLED = {"/kamera_tafel.pdf": "kamera_tafel.pdf"}


def target_of(url: str, origin: str, web: Path):
    """What Windows is told to open for ``url``: an address or a file; ``None``: nothing."""
    if len(url) > URL_MAX or not _CLEAN.fullmatch(url):
        return None
    if origin and url.startswith(origin):
        name = BUNDLED.get(url[len(origin):])
        return None if name is None else str(web / name)
    try:
        parts = urlsplit(url)
        parts.port   # noqa: B018 - raises for one that is none
    except ValueError:
        return None
    clean = parts.scheme == "https" and parts.hostname and parts.username is None and parts.password is None
    return url if clean else None


def open_it(target: str) -> None:
    """``OSError`` when this PC opens nothing for it. It may take seconds: never on the window's thread."""
    os.startfile(target)
