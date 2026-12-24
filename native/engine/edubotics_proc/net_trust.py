# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whom the engine's HTTPS calls trust: the operating system's certificate store (spec C, C4-07's scope, P17; E2E-09).

A school that inspects its traffic answers every call with a certificate of its own authority, and puts that authority
into Windows' store. The Hub's client knows certifi's list only, and Python 3.13 checks a chain more strictly than
Windows does (``VERIFY_X509_STRICT``), so such a certificate fails even where Windows trusts it. ``truststore`` hands the
judgement to Windows itself, host name included. It asks for no revocation list, so a filter that blocks one stops
nothing. What a library adds from certifi's list stays good as well (httpx for the Hub, ``cloud_client.py`` for the
cloud): Windows may lack an authority until Windows Update, which a school may block, has brought it.
"""

from __future__ import annotations

import ssl

PythonsOwnContext = ssl.SSLContext           # what the hook replaces: „Netzwerk prüfen“ asks it whether a school inspects


def trust_the_system_store() -> None:
    """Call it first in every process that makes HTTPS calls: aiohttp makes its TLS contexts when it is imported, and
    those stay what they are."""
    import truststore

    truststore.inject_into_ssl()
