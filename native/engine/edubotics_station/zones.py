# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whose requests a listener of the station takes (spec C, C4-07; Appendix 4 B2).

The zone belongs to the ACCEPTING SOCKET (``Front.serve`` makes it from the listener's own address), never to anything a
request says. ``LocalZone`` is the window of the account that started the station: a page at exactly
``http://127.0.0.1:<P>``. The rules are the Windows product's nginx ones, stricter where that server could not be:

* ``is_ours``: exactly one ``Host``, spelled ``127.0.0.1:<P>``. A page whose name was re-pointed at 127.0.0.1 after it
  loaded (DNS rebinding) is same-origin with that name and cannot choose another ``Host``. ``localhost`` is not ours:
  it tries ``[::1]`` first, where another account of the PC can listen (spike S12).
* ``admits_origin``: what opens a WebSocket (no CORS protects one: the browser sends the handshake and the cookie from
  any page) and the control plane's path need exactly our own ``Origin``; any other request that is no plain read is
  refused with a foreign one. The cookie is no answer to either: browsers send it to and from every port of 127.0.0.1.
"""

from __future__ import annotations

from edubotics_proc import net
from edubotics_proc.internal_zone import ROSBRIDGE_PATH


class LocalZone:
    """The zone of a listener on ``127.0.0.1:<port>``."""

    name = "local"
    marker = {"pi": False, "station": "windows"}         # what a page of this zone is told of its host (utils/piMode.js)

    def __init__(self, port: int) -> None:
        self.host = f"{net.LOOPBACK}:{port}"
        self.origin = f"http://{self.host}"

    def is_ours(self, headers) -> bool:
        return headers.getall("Host", []) == [self.host]

    def admits_origin(self, method: str, path: str, headers) -> bool:
        given = headers.getall("Origin", [])
        if "Upgrade" in headers or path == ROSBRIDGE_PATH:
            return given == [self.origin]
        return method in ("GET", "HEAD") or given in ([], [self.origin])
