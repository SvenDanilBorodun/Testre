# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every request's one way through the station (spec C, C4-07; Appendix 4 B2, B3).

``Front.serve`` takes a listening socket (``net.listen_exclusive``'s) and answers on it with aiohttp's low-level server:
an application would answer ``Expect`` with ``100 Continue`` before any rule could run (as in the robot tier,
``internal_http``). The order is the rules' own: a ``Host`` that is not this zone's closes the connection without a byte
(nginx's 444); ``/__session`` exchanges the one-time key; any other path needs the window's cookie, 401 with no body;
then the ``Origin``, 403; only then does the path mean anything. A route of B3 is matched as it was sent, so a path
spelled any other way is the page.

The four security headers go out from ``_Request``, the one place every response passes on its way to the wire, so also
the parser's own 400 and a file that is gone. Values and cache rules are nginx.conf's. INTENTIONAL: a method a path
does not take is 405, where nginx's ``limit_except`` can only say 403; both are no code the page reads.

A connection that sends no whole head stays open, as on the robot tier (docs/KNOWN-ISSUES.md).
"""

from __future__ import annotations

import asyncio
import functools
from pathlib import Path

from aiohttp import web

from edubotics_proc.internal_zone import ROSBRIDGE_PATH, SECRET_PATTERN, STREAM_PATH
from edubotics_runtime.logger import Logger
from edubotics_station import proxy, session, static, zones

SECURITY_HEADERS = {"X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
                    "Referrer-Policy": "strict-origin-when-cross-origin",
                    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()"}
SECRET_PATHS = (proxy.DATEN_PREFIX, session.PATH)       # their URL holds a secret: never sent on as a Referer
SYSTEM_PREFIX = "/api/system/"
STOP_S = 0.5                # at the stop aiohttp waits this long, twice, for what still runs; a picture never ends
_LOGGER = Logger("edubotics_station")


class _Request(web.BaseRequest):
    async def _prepare_hook(self, response: web.StreamResponse) -> None:
        response.headers.update(SECURITY_HEADERS)
        if self.raw_path.startswith(SECRET_PATHS):
            response.headers["Referrer-Policy"] = "no-referrer"


class Front:
    """The page's server: the build in ``web_root`` for the window that brings ``key``; ``hops`` leads to the robot."""

    def __init__(self, web_root: Path, key: str) -> None:
        self.hops = proxy.Hops()
        self.system_api = None                      # ``/api/system/`` (``system_api.SystemApi``), once there is one
        self._session = session.HostSession(key)
        self._files = static.StaticFiles(web_root)
        if self._files.missing:
            _LOGGER.error(f"{len(self._files.missing)} files of the build are missing: {self._files.missing[:5]}")
        self._server = self._runner = None

    async def serve(self, listener) -> None:
        """Answer on ``listener``, a socket of 127.0.0.1, as the local zone."""
        zone = zones.LocalZone(listener.getsockname()[1])
        await self.hops.start()
        loop = asyncio.get_running_loop()
        self._server = web.Server(functools.partial(self._answer, zone), access_log=None, handler_cancellation=True,
                                  request_factory=lambda *parts: _Request(*parts, loop))
        self._runner = web.ServerRunner(self._server, handle_signals=False, shutdown_timeout=STOP_S)
        await self._runner.setup()
        await web.SockSite(self._runner, listener).start()

    async def stop(self) -> None:
        await self._runner.cleanup()
        await self.hops.stop()

    def new_session(self, key) -> bool:
        """The window died with its cookie, and the next one brings ``key`` (C4-12): from now on nothing of the old session
        opens anything, its key neither, and what it still has open is closed. The robot behind it goes on. ``False``, and
        nothing has changed, for what is no one-time key. On the front's loop."""
        if not isinstance(key, str) or not SECRET_PATTERN.fullmatch(key):
            return False
        self._session = session.HostSession(key)
        for connection in self._server.connections:
            connection.force_close()
        return True

    async def _answer(self, zone: zones.LocalZone, request: web.BaseRequest) -> web.StreamResponse:
        path = request.raw_path.partition("?")[0]
        if not zone.is_ours(request.headers):
            _LOGGER.warning("a request for another host was closed")
            if request.transport is not None:
                request.transport.close()
            return web.Response()                       # never written: the transport is closed
        if path == session.PATH:
            return self._open_session(zone, request)
        if not self._session.holds(request.headers):
            _LOGGER.warning("a request without the window's session was refused")
            return web.Response(status=401)
        if not zone.admits_origin(request.method, path, request.headers):
            _LOGGER.warning("a request of another origin was refused")
            return web.Response(status=403)
        if not path.startswith("/"):
            return web.Response(status=400)
        if path.startswith(SYSTEM_PREFIX) and self.system_api is not None:
            return await self.system_api.answer(request, path.removeprefix(SYSTEM_PREFIX[:-1]), zone.name)
        if path.startswith((SYSTEM_PREFIX, "/pair/")):
            return _json({"error": "not_found"}, 404)
        relay = {ROSBRIDGE_PATH: self.hops.rosbridge, STREAM_PATH: self.hops.stream}.get(path)
        if request.method != "GET" and (request.method != "HEAD" or relay is not None):
            return web.Response(status=405, headers={"Allow": "GET" if relay is not None else "GET, HEAD"})
        if relay is not None:
            return await relay(request)
        if path.startswith(proxy.DATEN_PREFIX):
            return await self.hops.daten(request)
        if path == "/pi-mode.json":
            return _json(zone.marker)
        return self._files.response(request.path, zone.marker)

    def _open_session(self, zone: zones.LocalZone, request: web.BaseRequest) -> web.Response:
        """``/__session?k=<key>&next=<path>``: the window's cookie for the one-time key, and on to ``next``."""
        if request.method != "GET":
            return web.Response(status=405, headers={"Allow": "GET"})
        target = session.next_path(request.query)
        if target is None:
            return web.Response(status=400)
        keys = request.query.getall("k", [])
        cookie = self._session.redeem(keys[0]) if len(keys) == 1 else None
        if cookie is None:
            _LOGGER.warning("a session was asked for with a wrong or a used key")
            return web.Response(status=403)
        return web.Response(status=303, headers={"Location": zone.origin + target, "Set-Cookie": cookie,
                                                 "Cache-Control": "no-store"})


def _json(content: dict, status: int = 200) -> web.Response:
    return web.json_response(content, status=status, headers={"Cache-Control": "no-store"})
