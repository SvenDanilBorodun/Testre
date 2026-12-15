# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The MJPEG source of the robot tier (spec C, C4-06 acceptance 6, 6b, 6c; Appendix 4 B3; owner OD-CAM-5).

The URLs are React's own: ``utils/mjpegStream.js::videoStreamUrl`` and ``withStreamToken`` run in Node
(``js/stream_urls.mjs``), never typed here; the stream is read by React's own parser in Node
(``js/mjpeg_reader.mjs``: ``createMjpegParser`` with ``boundaryFromContentType``). The source runs in
``differential/rosbridge_transcript.py``'s subset host, whose fixture node publishes the frames (``jpeg_like``) on the
product's topics. The rate rule is a pure function of the arrival times and is simulated with injected time.
"""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import sys
import time

import pytest

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent / "engine"
JS = HERE / "js"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(HERE / "differential"))
import rosbridge_transcript as transcript  # noqa: E402

NODE_TIMEOUT_S = 120     # each Node harness ran within 1.5 s on a workstation
READ_S = 10.0            # what the Node reader waits for its frames; they came within 1.2 s on a workstation
FREED_WITHIN_S = 1.0     # acceptance 6b: a closed client leaves no stream and no subscription after 1 s
FRAMES = 10
RATE = 10.0              # acceptance 6: published at no more than 15 a second, so every frame becomes a part


def _node() -> str:
    node = shutil.which("node")
    assert node is not None, "Node.js runs the app's own stream code here (acceptance 6, 6b): install node"
    return node


def _react_urls() -> list[str]:
    result = subprocess.run([_node(), str(JS / "stream_urls.mjs")], capture_output=True, text=True,
                            timeout=NODE_TIMEOUT_S, stdin=subprocess.DEVNULL)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.fixture(scope="module")
def host():
    with transcript.SubsetHost() as running:
        asyncio.run(transcript.ready(running.target))
        yield running


def _base(host) -> str:
    return host.target.stream_url.rsplit("/video/stream", 1)[0]


async def _read(host, path: str, publish=None, seconds: float = 3.0) -> dict:
    """GET ``path`` on the subset host; ``publish`` (an action of the fixture) runs once the head arrived."""
    import aiohttp
    async with aiohttp.ClientSession() as session:
        case = transcript.Case(session, host.target)
        try:
            async with session.get(_base(host) + path, headers=host.target.headers) as response:
                body = bytearray()
                if response.status == 200:
                    if publish is not None:
                        await case.do(*publish[:1], **publish[1])
                    end = time.monotonic() + seconds
                    while time.monotonic() < end:
                        try:
                            chunk = await asyncio.wait_for(response.content.readany(), end - time.monotonic())
                        except asyncio.TimeoutError:
                            break
                        if not chunk:
                            break
                        body.extend(chunk)
                return {"status": response.status, "content_type": response.headers.get("Content-Type"),
                        "parts": transcript.parts(bytes(body)).get("parts", [])}
        finally:
            await case.close()


def _frames(topic: str, count: int = FRAMES):
    return ("frames", {"topic": topic, "rate": RATE, "count": count})


@pytest.mark.stack
def test_react_stream_url(host):
    """Acceptance 6: React's three URLs - the scene camera bare and with its suffix (quality 70), the calibration
    preview - each with ``&t=1-1``: the first two stream ``/scene/image_raw/compressed`` byte for byte, the third
    ``/edubotics/calibration_preview/compressed`` (RELIABLE depth 1), also when the stream opened before the first
    frame; a hand-typed suffixed topic streams nothing, a percent-encoded topic is decoded once, and any ``type``
    but ``ros_compressed`` is 404."""
    urls = _react_urls()
    assert [url.split("?")[0] for url in urls] == ["/video/stream"] * 3 and all(u.endswith("&t=1-1") for u in urls)
    expected = [transcript.jpeg_like(i) for i in range(FRAMES)]
    for url in urls[:2]:
        seen = asyncio.run(_read(host, url, _frames(transcript.SCENE)))
        assert seen["status"] == 200 and [p["data"] for p in seen["parts"]] == expected, url
        assert {p["content_type"] for p in seen["parts"]} == {"image/jpeg"}
    waited = asyncio.run(_read(host, urls[2], seconds=0.5))
    assert waited["status"] == 200 and waited["parts"] == []
    preview = asyncio.run(_read(host, urls[2], _frames(transcript.PREVIEW)))
    assert [p["data"] for p in preview["parts"]] == expected
    by_hand = asyncio.run(_read(host, "/video/stream?type=ros_compressed&topic=/scene/image_raw/compressed",
                                _frames(transcript.SCENE, 3), seconds=1.5))
    assert by_hand["status"] == 200 and by_hand["parts"] == []
    encoded = asyncio.run(_read(host, "/video/stream?type=ros_compressed&topic=%2Fscene%2Fimage_raw",
                                _frames(transcript.SCENE)))
    assert [p["data"] for p in encoded["parts"]] == expected
    for kind in ("mjpeg", "png", "vp8", "h264", "ros", "", "ROS_COMPRESSED"):
        assert asyncio.run(_read(host, f"/video/stream?type={kind}&topic=/scene/image_raw"))["status"] == 404, kind
    for topic in ("", "bad%20name", "/a//b", "~/x"):
        assert asyncio.run(_read(host, f"/video/stream?type=ros_compressed&topic={topic}"))["status"] == 404, topic


@pytest.mark.stack
def test_a_stream_opened_before_the_first_frame_waits_for_it(host):
    """A stream opened while its topic has no frame yet waits (INTENTIONAL ``mjpeg_waits_for_first_frame``) and then
    streams what comes."""
    async def run():
        import aiohttp
        async with aiohttp.ClientSession() as session:
            case = transcript.Case(session, host.target)
            async with session.get(_base(host) + "/video/stream?type=ros_compressed&topic=" + transcript.PREVIEW,
                                   headers=host.target.headers) as response:
                await asyncio.sleep(2.0)
                await case.do(*_frames(transcript.PREVIEW, 3)[:1], **_frames(transcript.PREVIEW, 3)[1])
                body = bytearray()
                end = time.monotonic() + 3.0
                while time.monotonic() < end and len(transcript.parts(bytes(body)).get("parts", [])) < 3:
                    body.extend(await asyncio.wait_for(response.content.readany(), end - time.monotonic()))
            await case.close()
            return transcript.parts(bytes(body))["parts"]
    assert [p["data"] for p in asyncio.run(run())] == [transcript.jpeg_like(i) for i in range(3)]


def _reader(host, url: str, wanted: int) -> subprocess.Popen:
    from edubotics_robot import internal_http
    return subprocess.Popen([_node(), str(JS / "mjpeg_reader.mjs"), _base(host) + url, internal_http.HEADER,
                             host.secret, str(wanted), str(READ_S)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            stdin=subprocess.DEVNULL, text=True)


@pytest.mark.stack
def test_the_react_reader_reads_it(host, record_property):
    """Acceptance 6b: React's own parser, with the boundary read from the response's Content-Type, yields every
    published frame byte for byte with 0 resyncs."""
    url = _react_urls()[0]
    reader = _reader(host, url, FRAMES)
    assert reader.stdout.readline().strip() == "OPEN"

    async def publish():
        import aiohttp
        async with aiohttp.ClientSession() as session:
            case = transcript.Case(session, host.target)
            await case.do(*_frames(transcript.SCENE)[:1], **_frames(transcript.SCENE)[1])
            await case.close()
    started = time.monotonic()
    asyncio.run(publish())
    out, err = reader.communicate(timeout=NODE_TIMEOUT_S)
    record_property("react_reader_s", round(time.monotonic() - started, 3))
    assert reader.returncode == 0, err
    result = json.loads(out.strip().splitlines()[-1])
    assert result["status"] == 200 and result["contentType"] == "multipart/x-mixed-replace;boundary=boundarydonotcross"
    assert [base64.b64decode(f) for f in result["frames"]] == [transcript.jpeg_like(i) for i in range(FRAMES)]
    assert result["resyncs"] == 0


def _held(host) -> dict:
    async def read():
        import aiohttp
        async with aiohttp.ClientSession() as session:
            case = transcript.Case(session, host.target)
            internals, probe = await case.do("internals"), await case.do("probe")
            await case.close()
            return {"streams": internals["streams"], "subscriptions": probe["camera_subscriptions"][transcript.SCENE]}
    return asyncio.run(read())


@pytest.mark.stack
@pytest.mark.parametrize("when", ["waiting", "streaming"])
def test_a_closed_client_frees_its_stream(host, when, record_property):
    """Acceptance 6b: a client that closes its connection - while the topic is silent and the handler waits for a
    first frame, or while it streams - leaves no stream and no bus subscription after 1 s."""
    async def run():
        import aiohttp
        async with aiohttp.ClientSession() as session:
            case = transcript.Case(session, host.target)
            response = await session.get(_base(host) + "/video/stream?type=ros_compressed&topic=" + transcript.SCENE,
                                         headers=host.target.headers)
            if when == "streaming":                 # five frames: the publisher is done before the next test
                await case.do("frames", topic=transcript.SCENE, rate=RATE, count=5)
                await response.content.readany()
            await asyncio.sleep(0.2)
            held = (await case.do("internals"))["streams"]
            response.close()
            await case.close()
            return held
    assert _held(host) == {"streams": 0, "subscriptions": 0}
    held = asyncio.run(run())
    started = time.monotonic()
    time.sleep(FREED_WITHIN_S)
    assert held == 1
    assert _held(host) == {"streams": 0, "subscriptions": 0}
    record_property("freed_within_s", round(time.monotonic() - started, 3))


@pytest.mark.stack
def test_four_streams_of_one_session(host):
    """Acceptance 6b: four concurrent streams (what one page holds) all stream; the source caps nothing."""
    async def run():
        import aiohttp
        async with aiohttp.ClientSession() as session:
            case = transcript.Case(session, host.target)
            responses = [await session.get(_base(host) + "/video/stream?type=ros_compressed&topic="
                                           + transcript.SCENE + f"&t=1-{n}", headers=host.target.headers)
                         for n in range(4)]
            await case.do("frames", topic=transcript.SCENE, rate=RATE, count=5)
            bodies = []
            for response in responses:
                body = bytearray()
                end = time.monotonic() + 5.0
                while time.monotonic() < end and len(transcript.parts(bytes(body)).get("parts", [])) < 5:
                    body.extend(await asyncio.wait_for(response.content.readany(), end - time.monotonic()))
                bodies.append([p["data"] for p in transcript.parts(bytes(body))["parts"]])
                response.close()
            await case.close()
            return bodies
    assert asyncio.run(run()) == [[transcript.jpeg_like(i) for i in range(5)]] * 4


def _simulate(rate_hz: float, max_fps: int, seconds: float, jitter_s: float = 0.005, seed: int = 7):
    """Arrival times of a camera at ``rate_hz`` with uniform jitter, through ``RateRule``: the parts' arrivals."""
    from edubotics_robot.mjpeg import RateRule

    rule, randomness = RateRule(max_fps), random.Random(seed)
    arrivals = [n / rate_hz + randomness.uniform(-jitter_s, jitter_s) for n in range(int(seconds * rate_hz))]
    return arrivals, [t for t in arrivals if rule.accept(t)]


@pytest.mark.stack
def test_the_rate_rule():
    """Acceptance 6c (OD-CAM-5): 30 fps with +-5 ms of jitter gives 15.0 +- 0.1 parts a second, never two parts closer
    than ``1/15 - T/2``; at 15 fps every frame is a part; with ``max_fps=30`` every frame of a 30 fps camera;
    ``max_fps`` 0, 31 or ``x`` behaves as 15; the first frame at once."""
    from edubotics_robot import mjpeg

    arrivals, parts = _simulate(30.0, 15, 60.0)
    assert parts[0] == arrivals[0]
    steady = [t for t in parts if t >= 1.0]
    assert abs((len(steady) - 1) / (steady[-1] - steady[0]) - 15.0) <= 0.1
    typical = statistics.median(b - a for a, b in zip(arrivals, arrivals[1:]))
    assert min(b - a for a, b in zip(parts[5:], parts[6:])) >= 1 / 15 - typical / 2
    for rate, max_fps in ((15.0, 15), (30.0, 30)):
        arrivals, parts = _simulate(rate, max_fps, 20.0)
        assert parts == arrivals, (rate, max_fps)
    for given, expected in (("0", 15), ("31", 15), ("x", 15), ("", 15), (None, 15), ("15.5", 15), ("-5", 15),
                            ("+5", 15), (" 5", 15), ("1", 1), ("30", 30), ("٣", 15)):
        assert mjpeg.max_fps_of(given) == expected, given


@pytest.mark.stack
def test_a_part_is_the_newest_frame_never_a_queued_older_one():
    """While the writer is busy, an accepted frame replaces the one waiting: the writer takes the newest. Three
    frames 0.1 s apart (each accepted: before five intervals are known the bar is half of 1/15 s) arrive while the
    loop does not run; the writer then takes the third, and nothing after it."""
    from edubotics_idl.build import REGISTRY
    from edubotics_robot import mjpeg
    from edubotics_runtime.bus import PublisherHandle
    from edubotics_runtime.context import ContextHandle
    from edubotics_runtime.qos import QoSProfile, ReliabilityPolicy

    bus = ContextHandle([]).bus
    image = REGISTRY.resolve("sensor_msgs/msg/CompressedImage")
    publisher = PublisherHandle(bus, None, image, "/cam/compressed", QoSProfile(
        depth=5, reliability=ReliabilityPolicy.RELIABLE))

    async def run():
        reader = mjpeg._StreamReader(bus, asyncio.get_running_loop(), "/cam/compressed", mjpeg.RateRule(15))
        for index in range(3):
            publisher.publish(image(format="jpeg", data=transcript.jpeg_like(index)))
            time.sleep(0.1)
        await asyncio.sleep(0)
        taken = reader.take()
        reader.destroy_when_not_in_use()
        return bytes(taken.data), reader.take()
    newest, nothing = asyncio.run(run())
    assert newest == transcript.jpeg_like(2) and nothing is None


@pytest.mark.stack
def test_a_frame_is_typed_by_its_format_as_web_video_server_does():
    """web_video_server 2.1.1 (``ros_compressed_streamer.cpp::sendImage``): a ``format`` naming jpeg or jpg is
    ``image/jpeg``, png ``image/png``, anything else is dropped."""
    from edubotics_robot import mjpeg

    for given, expected in (("jpeg", "image/jpeg"), ("jpg", "image/jpeg"), ("rgb8; jpeg compressed bgr8", "image/jpeg"),
                            ("png", "image/png"), ("rgb8; png compressed bgr8", "image/png"), ("rgb8", None),
                            ("", None), ("JPEG", None)):
        assert mjpeg.part_type(given) == expected, given


@pytest.mark.stack
def test_the_rate_rule_keeps_a_topic_up_to_one_and_a_half_times_max_fps_whole():
    """What the rule does, not what its name suggests: a topic up to 1.5 x ``max_fps`` keeps every frame (16, 18, 20 fps
    at 15: the owner's table in DECISIONS question 12 says 20 -> 20.0), a faster one is thinned (25 -> 12.5, 30 ->
    15.0, 35 -> 17.5, 60 -> 15.0); from 1 to 120 fps a stream sends at most 1.5 x ``max_fps`` (+0.1) parts a second.
    Cameras with +-2 ms of jitter; with +-5 ms a 20 fps camera loses the occasional frame to the half-period bar."""
    for rate, expected in ((16.0, 16.0), (18.0, 18.0), (20.0, 20.0), (25.0, 12.5), (30.0, 15.0), (35.0, 17.5),
                           (60.0, 15.0)):
        _, parts = _simulate(rate, 15, 60.0, jitter_s=0.002)
        steady = [t for t in parts if t >= 1.0]
        assert abs((len(steady) - 1) / (steady[-1] - steady[0]) - expected) <= 0.1, (rate, len(steady))
    for rate in range(1, 121):
        _, parts = _simulate(float(rate), 15, 20.0, jitter_s=0.002)
        steady = [t for t in parts if t >= 1.0]
        if len(steady) > 1:
            assert (len(steady) - 1) / (steady[-1] - steady[0]) <= 1.5 * 15 + 0.1, rate
