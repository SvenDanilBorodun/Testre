# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot tier's internal HTTP server: the rosbridge subset and the MJPEG source (spec C, C4-06; Appendix 4 B2,
the internal zone).

aiohttp's low-level server (``web.Server``: no application, no router, no ``Expect`` handling) serves ``GET``
``ROSBRIDGE_PATH`` (WebSocket, ``rosbridge.RosbridgeSubset``) and ``GET`` ``STREAM_PATH`` (``mjpeg.MjpegSource``)
from OUR socket on ``127.0.0.1`` and a free port (``edubotics_proc.net.listen_exclusive``, handed over as
``web.SockSite``), on an event loop of its own thread, so neither the node's executor nor the bus waits for a
client. The port goes to the station in the tier's ``ready`` event (``internal_port``). Its only client is the
station, which relays the page's ``/rosbridge`` and ``/video/stream`` here path for path: EVERY request the HTTP
parser reads must carry ``HEADER`` exactly once with the tier's internal secret, compared constant-time before
anything else runs; one without it is closed without an answer (no ``101``, no ``100 Continue``, no status) and
logged without its path. A head the parser refuses (malformed, overlong) is answered 400 by aiohttp before any
check can run, and logged as one line naming the refusal's kind: aiohttp's own log line would quote up to 100
bytes of the head - the secret, a session cookie (``_ServerLog``). The secret is the first line of the tier's stdin
(``read_secret``; the station mints 256 bits per start and ``spawn_child`` writes it). The header, the two paths and
the secret's shape are ``edubotics_proc.internal_zone``'s, which the station's front reads too.

A handler whose connection is lost is cancelled (``handler_cancellation``): a stream that waits for a frame and a
pending ``call_service`` end with their client. ``stop`` ends every client (WebSocket close 1001, the end of each
stream), closes the listener and the loop. ``bus_of`` answers the default context's bus while it is up: before the
node's ``rclpy.init()`` and after its shutdown both endpoints answer 503.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
from pathlib import Path
import threading
import traceback

from aiohttp import web
from aiohttp.http_exceptions import HttpProcessingError

from edubotics_proc import listening_loop, net
from edubotics_proc.internal_zone import HEADER, ROSBRIDGE_PATH, SECRET_PATTERN, STREAM_PATH, read_secret  # noqa: F401
from edubotics_robot.mjpeg import MjpegSource
from edubotics_robot.rosbridge import RosbridgeSubset
from edubotics_runtime.logger import Logger

START_S = 30.0       # the server was up within 0.5 ms on a workstation; the Windows leg is unmeasured
STOP_S = 10.0        # a WebSocket closed, a stream ended and the loop closed within 1 ms on a workstation
_LOGGER = Logger("internal_http")


class _ServerLog(logging.Handler):
    """aiohttp's server log as one line of the tier's log per record, without the record's arguments or its
    exception's text (module docstring)."""

    def emit(self, record: logging.LogRecord) -> None:
        error = record.exc_info[1] if record.exc_info else None
        if isinstance(error, HttpProcessingError):
            _LOGGER.warning(f"a request the HTTP parser refused was answered {error.code} ({type(error).__name__})")
        elif error is not None or record.levelno >= logging.WARNING:
            frames = traceback.extract_tb(error.__traceback__) if error is not None else []
            where = f" at {Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else ""
            kind = type(error).__name__ if error is not None else "no exception"
            _LOGGER.error(f"a request failed in the internal HTTP server ({kind}{where})")


_SERVER_LOG = logging.getLogger("edubotics_robot.internal_http")
_SERVER_LOG.propagate = False
_SERVER_LOG.setLevel(logging.DEBUG)       # aiohttp logs a first request's bad method at DEBUG: it is a refusal too
_SERVER_LOG.addHandler(_ServerLog())


def live_bus():
    """The default context's bus while the context is up, else ``None``."""
    from edubotics_runtime.context import get_default_context

    context = get_default_context()
    return context.handle.bus if context.ok() else None


class InternalServer:
    """The internal HTTP server of one robot tier (module docstring)."""

    def __init__(self, secret: str, bus_of=live_bus, end_tier=lambda: True) -> None:
        if not SECRET_PATTERN.fullmatch(secret):
            raise ValueError("the internal secret is not 43 to 128 characters of base64url")
        self._secret = secret.encode("ascii")
        self.rosbridge = RosbridgeSubset(bus_of)
        self.mjpeg = MjpegSource(bus_of)
        self._endpoints = {("GET", ROSBRIDGE_PATH): self.rosbridge.handle, ("GET", STREAM_PATH): self.mjpeg.handle}
        self._end_tier = end_tier       # ends the tier when nobody can reach it; ``False`` while there is none to end
        self.not_reachable = False
        self.loop = None
        self._thread = None
        self._runner = None
        self._watching = None

    async def _handle(self, request: web.BaseRequest) -> web.StreamResponse:
        """Every request the parser reads: the secret first, then the endpoint of its method and exact path."""
        given = request.headers.getall(HEADER, [])
        if len(given) != 1 or not hmac.compare_digest(given[0].encode("utf-8", "surrogateescape"), self._secret):
            _LOGGER.warning("a request without the internal secret was closed")
            if request.transport is not None:
                request.transport.close()
            raise web.HTTPNotFound()          # never written: the transport is closed
        endpoint = self._endpoints.get((request.method, request.path))
        if endpoint is None:
            raise web.HTTPNotFound()
        return await endpoint(request)

    def start(self) -> int:
        """Bind, serve on the server's own thread, answer the port."""
        listener = net.listen_exclusive()
        port = listener.getsockname()[1]        # now: once it is served, the listener can be gone at any moment
        self.loop = listening_loop.new_event_loop()
        started = threading.Event()
        failure: list = []
        self._thread = threading.Thread(target=self._serve, args=(listener, started, failure), daemon=True,
                                        name="edubotics-internal-http")
        self._thread.start()
        if not started.wait(START_S) or failure:
            listener.close()
            raise RuntimeError(f"the internal HTTP server did not start: {failure or 'no answer'}")
        return port

    def _serve(self, listener, started: threading.Event, failure: list) -> None:
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._setup(listener))
        except BaseException as error:   # noqa: BLE001 - start() reports it
            failure.append(repr(error))
            started.set()
            return
        started.set()
        self.loop.run_forever()
        self.loop.run_until_complete(self.loop.shutdown_asyncgens())
        self.loop.close()

    async def _setup(self, listener) -> None:
        server = web.Server(self._handle, handler_cancellation=True, access_log=None, logger=_SERVER_LOG)
        self._runner = web.ServerRunner(server, handle_signals=False, shutdown_timeout=STOP_S / 2)
        await self._runner.setup()
        await web.SockSite(self._runner, listener).start()
        self._watching = self.loop.create_task(self._watch(listener))

    async def _watch(self, listener) -> None:
        """The station has one way to this server, the port of its ``ready``. Without it the node would go on, with a
        robot no new page can reach or stop, and the station would believe it healthy: the tier ends, as at ``shutdown``."""
        await listening_loop.ended(listener)
        self.not_reachable = True
        _LOGGER.error("the internal HTTP server's listener ended, the station cannot reach this tier: it stops")
        while not self._end_tier():
            await asyncio.sleep(listening_loop.WATCH_S)

    async def _shutdown(self) -> None:
        self._watching.cancel()
        await self.rosbridge.close_all()
        await self.mjpeg.close_all()
        await self._runner.cleanup()

    def stop(self) -> None:
        """End every client and the server (each half bounded by ``STOP_S``; one that overruns is logged)."""
        if self.loop is None or not self._thread.is_alive():
            return
        try:
            asyncio.run_coroutine_threadsafe(self._shutdown(), self.loop).result(STOP_S)
        except Exception as error:   # noqa: BLE001 - the tier is ending either way
            _LOGGER.warning(f"the internal HTTP server did not end its clients within {STOP_S} s ({error!r})")
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(STOP_S)
