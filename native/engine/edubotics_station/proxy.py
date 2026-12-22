# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The station's hops to the robot tier and the Daten sidecar (spec C, C4-07; Appendix 4 B2, B3).

Both listen on a port of 127.0.0.1 the system chose, behind the internal secret the station mints for each robot tier.
The supervisor (C4-08a) says what is there, from any thread: ``open`` with the secret before it starts a tier,
``tier_event`` with every control event of that tier (``ready`` carries the tier's port, ``port`` the sidecar's, in
either order and again after each of its restarts), ``close`` once the tier is gone. A hop with no port, or with nobody
behind it, answers 502, for Daten the ``sidecar_down`` its page retries.

What crosses a hop is a list, not what is left after a filter: the method, the path and query byte for byte, the few
request headers that change a file's answer, and ``HEADER`` with the secret; back come the status, the headers that
describe the body, and the body as it arrives. The window's cookie, its Origin and its Referer never leave the front,
and a page's own ``HEADER`` never reaches a hop. Every hop is a connection of its own, straight to loopback: the
environment's proxy settings are the internet's, and a kept one would hold one of the sidecar's 32 places. Not a byte
goes out on it before its listener is known to be this account's (``_OwnListeners``): a sidecar that dies frees its port
a few milliseconds before the station hears of it, any account of the PC may bind it, and the secret opens the arm.

``/rosbridge`` is connected to the tier first and to the page second, so a page is never told of a robot that is not
there. Messages cross both ways as they come, unread. When the tier's socket closes, the page's is closed with 1012
(Service Restart) and ``rosConnectionManager`` comes back; when the page goes, the tier's side closes with it.
"""

from __future__ import annotations

import asyncio

import aiohttp
from aiohttp import web
from yarl import URL

from edubotics_proc import net
from edubotics_proc.internal_zone import HEADER, ROSBRIDGE_PATH
from edubotics_runtime.logger import Logger
from edubotics_station import ports

DATEN_PREFIX = "/daten-api/"
CONNECT_S = 10.0          # on loopback in 1 ms; Windows needs about 2 s to be told that nobody listens (unmeasured)
DATEN_READ_S = 120.0      # nginx's proxy_read_timeout of the same location
CLOSE_S = 5.0             # a WebSocket's wait for the other side's close frame (rosbridge.CLOSE_S)
REQUEST_HEADERS = ("Range", "If-Range", "If-None-Match", "If-Modified-Since")
RESPONSE_HEADERS = ("Content-Type", "Content-Encoding", "Content-Length", "Content-Range", "Accept-Ranges", "ETag",
                    "Cache-Control", "Pragma", "Retry-After")
_LOGGER = Logger("edubotics_station")


class _OwnListeners(aiohttp.TCPConnector):
    async def _create_connection(self, req, traces, timeout):
        connection = await super()._create_connection(req, traces, timeout)
        ours = False
        try:
            ours = ports.listener_account(req.url.port) == ports.user_sid()
        finally:
            if not ours:
                connection.close()
        if not ours:
            raise aiohttp.ClientConnectionError("the port is not this account's any more")
        return connection


class Hops:
    """Where the current robot tier and its Daten sidecar are, and the relays to them."""

    def __init__(self) -> None:
        self._secret = None
        self._tier = None
        self._daten = None
        self._client = None

    def open(self, secret: str) -> None:
        """A robot tier is being started with ``secret``: no port is known yet."""
        self._tier = self._daten = None
        self._secret = secret

    def tier_event(self, event: dict) -> None:
        if event["event"] == "ready":
            self._tier = event["internal_port"]
        elif event["event"] == "port" and event["name"] == "daten":
            self._daten = event["port"]

    def close(self) -> None:
        """The robot tier is gone."""
        self._tier = self._daten = None

    async def start(self) -> None:
        self._client = aiohttp.ClientSession(
            connector=_OwnListeners(force_close=True, limit=0),
            timeout=aiohttp.ClientTimeout(total=None, sock_connect=CONNECT_S), auto_decompress=False,
            skip_auto_headers=("Accept", "Accept-Encoding", "User-Agent"))

    async def stop(self) -> None:
        await self._client.close()

    async def stream(self, request: web.BaseRequest) -> web.StreamResponse:
        """One camera picture, part by part as it comes, for as long as both sides stay."""
        return await self._relay(request, self._tier, None, web.Response(status=502))

    async def daten(self, request: web.BaseRequest) -> web.StreamResponse:
        down = web.json_response({"error": "sidecar_down"}, status=502, headers={"Cache-Control": "no-store"})
        return await self._relay(request, self._daten, DATEN_READ_S, down)

    async def _relay(self, request, port, read_s, down) -> web.StreamResponse:
        if port is None:
            return down
        headers = {name: request.headers[name] for name in REQUEST_HEADERS if name in request.headers}
        try:
            answer = await self._client.request(
                request.method, _url(port, request.raw_path), headers={**headers, HEADER: self._secret},
                allow_redirects=False, timeout=aiohttp.ClientTimeout(total=None, sock_connect=CONNECT_S,
                                                                     sock_read=read_s))
        except (aiohttp.ClientError, TimeoutError) as error:
            _LOGGER.warning(f"a hop gave no answer ({type(error).__name__})")
            return down
        async with answer:
            response = web.StreamResponse(status=answer.status, headers={
                name: answer.headers[name] for name in RESPONSE_HEADERS if name in answer.headers})
            if read_s is None:
                response.force_close()              # the end of a picture is the end of its connection, as nginx's is
            await response.prepare(request)
            try:
                async for chunk in answer.content.iter_any():
                    await response.write(chunk)
            except (aiohttp.ClientError, TimeoutError):
                if request.transport is not None:   # cut short: never ended as if it were whole
                    request.transport.close()
        return response

    async def rosbridge(self, request: web.BaseRequest) -> web.StreamResponse:
        page = web.WebSocketResponse(compress=False, max_msg_size=0, timeout=CLOSE_S, decode_text=False)
        if not page.can_prepare(request):
            return web.Response(status=400)
        if self._tier is None:
            return web.Response(status=502)
        try:
            tier = await self._client.ws_connect(
                _url(self._tier, ROSBRIDGE_PATH), headers={HEADER: self._secret}, max_msg_size=0, decode_text=False,
                timeout=aiohttp.ClientWSTimeout(ws_close=CLOSE_S))
        except (aiohttp.ClientError, TimeoutError) as error:
            _LOGGER.warning(f"the robot tier accepted no rosbridge connection ({type(error).__name__})")
            return web.Response(status=502)
        async with tier:
            await page.prepare(request)
            pumps = [asyncio.create_task(_pump(page, tier)), asyncio.create_task(_pump(tier, page))]
            try:
                await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for pump in pumps:
                    pump.cancel()                   # a pump that failed is quiet after it: its side was gone
                await asyncio.wait(pumps)
            await page.close(code=aiohttp.WSCloseCode.SERVICE_RESTART)
        return page


def _url(port: int, raw_path: str) -> URL:
    return URL(f"http://{net.LOOPBACK}:{port}{raw_path}", encoded=True)


async def _pump(source, sink) -> None:
    """Every message of ``source`` to ``sink`` until one of them is gone. A sink that reads slowly holds its source
    back: the tier then sees its own backlog and judges it (``rosbridge.SEND_BACKLOG_BYTES``)."""
    async for message in source:
        if message.type is aiohttp.WSMsgType.ERROR:
            return
        await sink.send_frame(message.data, message.type)
