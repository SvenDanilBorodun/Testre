# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The MJPEG source of the robot tier: web_video_server 2.1.1's ``ros_compressed`` stream (spec C, C4-06;
Appendix 4 B3; owner OD-CAM-5).

``GET <STREAM_PATH>?type=ros_compressed&topic=<topic>[&max_fps=<n>]`` streams the bus topic ``<topic>/compressed``
(``sensor_msgs/msg/CompressedImage``; web_video_server's ``compressed`` transport appends the suffix, and React
sends the BARE topic). ``topic`` is percent-decoded once by the query parser (for a hand-typed URL; React sends it
raw); ``quality``, ``default_transport`` and ``t`` are ignored. Any other ``type``, and a ``topic`` that is no ROS
name, is 404 (INTENTIONAL: web_video_server answers ``mjpeg`` and ``png`` with 200 and never answers ``vp8`` or
``h264`` for a compressed topic).

The wire is web_video_server's, measured in the reference image: ``Content-Type:
multipart/x-mixed-replace;boundary=boundarydonotcross``, the body opening with ``--boundarydonotcross\\r\\n``, then
per part ``Content-type: image/jpeg`` (``image/png`` for a PNG frame; a frame of another format is dropped, as
there), ``X-Timestamp`` and ``Content-Length`` before the frame's bytes, never re-encoded, and
``\\r\\n--boundarydonotcross\\r\\n`` after them. Each stream is its own subscription (RELIABLE, VOLATILE, depth 1, as
web_video_server's), of another bus participant: frames published before the stream opened never come, and a
stream opened before its topic has a publisher waits for the first frame (INTENTIONAL: web_video_server ends such
a stream after about 0.2 s); React's reader gives up after 8 s and reconnects.

The rate (INTENTIONAL, owner OD-CAM-5): ``max_fps`` is ``DEFAULT_MAX_FPS`` 15, a URL ``max_fps`` of 1 to 30
overrides it, any other value is 15. ``RateRule``: a frame becomes a part when its arrival is at least
``1/max_fps - T/2`` after the arrival of the stream's last part, ``T`` the median of the stream's last ``INTERVALS``
inter-arrival times (``1/max_fps`` while fewer than ``INTERVALS_KNOWN`` are known); the first frame at once. So a
30 fps camera streams 15.0 parts a second, a 15 fps one every frame, where the literal „one part per 66 ms" gives
11.6 and 9.4 (simulated); and a topic up to 1.5 x ``max_fps`` keeps every frame (20 fps at 15 keeps 20, the owner's
table): the rule thins, it does not cap at ``max_fps``; a stream sends at most about 1.5 x ``max_fps`` parts a
second. A part is always the newest frame: one that waits while the client is slow is replaced by a newer one, never
queued. Each stream ends with its client (the server cancels a handler whose connection is lost), its subscription
with it.
"""

from __future__ import annotations

import asyncio
import collections
import statistics
import threading
import time

from aiohttp import web

from edubotics_idl.build import REGISTRY
from edubotics_runtime import names
from edubotics_runtime import qos as _qos
from edubotics_runtime.bus import SubscriptionHandle
from edubotics_runtime.logger import Logger

PARTICIPANT = "web_video_server"
STREAM_TYPE = "ros_compressed"
BOUNDARY = "boundarydonotcross"
DEFAULT_MAX_FPS = 15
MAX_FPS_LIMIT = 30
INTERVALS = 30
INTERVALS_KNOWN = 5
CONTENT_TYPE = f"multipart/x-mixed-replace;boundary={BOUNDARY}"
CACHE_CONTROL = "no-cache, no-store, must-revalidate, pre-check=0, post-check=0, max-age=0"
_DELIMITER = f"--{BOUNDARY}\r\n".encode("ascii")
_LOGGER = Logger(PARTICIPANT)


def max_fps_of(value) -> int:
    """A URL's ``max_fps``: an integer 1 to 30 written in decimal digits, else ``DEFAULT_MAX_FPS``."""
    if isinstance(value, str) and value.isascii() and value.isdigit() and 1 <= int(value) <= MAX_FPS_LIMIT:
        return int(value)
    return DEFAULT_MAX_FPS


def part_type(image_format: str):
    """web_video_server's choice by ``format``: ``image/jpeg``, ``image/png``, or ``None`` (dropped)."""
    if "jpeg" in image_format or "jpg" in image_format:
        return "image/jpeg"
    if "png" in image_format:
        return "image/png"
    return None


class RateRule:
    """Which arrivals become parts (module docstring); arrival times in seconds, injected."""

    def __init__(self, max_fps: int) -> None:
        self.period = 1.0 / max_fps
        self._intervals = collections.deque(maxlen=INTERVALS)
        self._previous = None
        self._last_part = None

    def accept(self, arrival: float) -> bool:
        if self._previous is not None:
            self._intervals.append(arrival - self._previous)
        self._previous = arrival
        typical = statistics.median(self._intervals) if len(self._intervals) >= INTERVALS_KNOWN else self.period
        if self._last_part is None or arrival - self._last_part >= self.period - typical / 2:
            self._last_part = arrival
            return True
        return False


class _StreamReader(SubscriptionHandle):
    """One stream's bus subscription: the rate rule decides at each arrival, on the publisher's thread; an accepted
    frame replaces the one still waiting and wakes the stream's writer on the event loop."""

    participant = PARTICIPANT

    def __init__(self, bus, loop, topic: str, rule: RateRule) -> None:
        self._loop = loop
        self._rule = rule
        self._lock = threading.Lock()
        self._waiting = None
        self.wake = asyncio.Event()
        self.ended = False
        profile = _qos.QoSProfile(depth=1, reliability=_qos.ReliabilityPolicy.RELIABLE)
        super().__init__(bus, None, REGISTRY.resolve("sensor_msgs/msg/CompressedImage"), topic, profile)

    def deliver(self, message, info) -> None:
        arrival = time.monotonic()
        with self._lock:
            if not self._rule.accept(arrival):
                return
            self._waiting = message
        try:
            self._loop.call_soon_threadsafe(self.wake.set)
        except RuntimeError:                  # the loop is closed: the robot tier is ending
            pass

    def take(self):
        with self._lock:
            message, self._waiting = self._waiting, None
        return message


class MjpegSource:
    """The stream endpoint; ``bus_of()`` answers the live context's bus, or ``None`` (then 503)."""

    def __init__(self, bus_of) -> None:
        self._bus_of = bus_of
        self.streams: set = set()
        self._dropped_formats: set = set()

    async def handle(self, request: web.Request) -> web.StreamResponse:
        query = request.query
        if query.get("type") != STREAM_TYPE:
            raise web.HTTPNotFound()
        try:
            topic = names.resolve(query.get("topic", ""))
        except Exception:   # noqa: BLE001 - no ROS name (or one the runtime refuses): nothing to stream
            raise web.HTTPNotFound() from None
        bus = self._bus_of()
        if bus is None:
            raise web.HTTPServiceUnavailable()
        reader = _StreamReader(bus, asyncio.get_running_loop(), topic + "/compressed",
                               RateRule(max_fps_of(query.get("max_fps"))))
        self.streams.add(reader)
        try:
            response = web.StreamResponse(headers={"Content-Type": CONTENT_TYPE, "Cache-Control": CACHE_CONTROL,
                                                   "Pragma": "no-cache"})
            await response.prepare(request)
            await response.write(_DELIMITER)
            while not reader.ended:
                await reader.wake.wait()
                reader.wake.clear()
                message = reader.take()
                if message is not None:
                    await self._send(response, message)
        finally:
            self.streams.discard(reader)
            reader.destroy_when_not_in_use()
        return response

    async def _send(self, response: web.StreamResponse, message) -> None:
        kind = part_type(message.format)
        if kind is None:
            if message.format not in self._dropped_formats:
                self._dropped_formats.add(message.format)
                _LOGGER.warning(f"a frame of the format {message.format!r} is no JPEG or PNG: dropped")
            return
        data = bytes(message.data)
        head = (f"Content-type: {kind}\r\nX-Timestamp: {time.monotonic():.6f}\r\n"
                f"Content-Length: {len(data)}\r\n\r\n").encode("ascii")
        await response.write(head + data + b"\r\n" + _DELIMITER)

    async def close_all(self) -> None:
        """End every stream (its client reads the end of the response)."""
        for reader in list(self.streams):
            reader.ended = True
            reader.wake.set()
