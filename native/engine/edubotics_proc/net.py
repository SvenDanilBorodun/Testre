# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one way the native engine listens on a port (spec C, C4-06; Appendix 4 B2). The standard library only.

``listen_exclusive`` makes the listening socket a server is HANDED (aiohttp ``web.SockSite``); no code of
``native/engine`` binds, listens or lets a server create its own socket (``test_exclusive_listener.py``'s AST fence).
On Windows it sets ``SO_EXCLUSIVEADDRUSE`` before ``bind`` and never ``SO_REUSEADDR``: with ``SO_REUSEADDR`` another
socket may bind the same address and port and take its connections (Microsoft, "Using SO_REUSEADDR and
SO_EXCLUSIVEADDRUSE"), and Python's ``socketserver`` sets it (``allow_reuse_address``). Elsewhere it sets no option:
a POSIX listener is not shared without ``SO_REUSEPORT``, which nothing here sets. The address is an IPv4 literal,
never a name (``localhost`` may resolve to ``::1``, which is not bound); the socket is not inherited by a child
(PEP 446) and is closed when the bind or the listen fails.
"""

from __future__ import annotations

import ipaddress
import socket
import sys

LOOPBACK = "127.0.0.1"
BACKLOG = 128      # pending connections; a robot tier has one station, the station one window and its few tabs


def listen_exclusive(host: str = LOOPBACK, port: int = 0) -> socket.socket:
    """A TCP socket listening on ``host:port`` (``port`` 0: a free one, read it with ``getsockname``)."""
    ipaddress.IPv4Address(host)               # ValueError for anything but an IPv4 literal
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((host, port))
        sock.listen(BACKLOG)
    except BaseException:
        sock.close()
        raise
    return sock
