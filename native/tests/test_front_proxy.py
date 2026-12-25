# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The station front's relays (spec C, C4-07 acceptance 7, 10, 13; Appendix 4 B2, B3).

Both ends are real wherever one exists: the robot tier is ``rosbridge_transcript.SubsetHost`` (the tier's own internal
HTTP server, rosbridge subset and MJPEG source behind a fixture node) and once the whole real tier with its sidecar;
the Daten sidecar is its own HTTP server and routes over a stand-in library; the page is React's own code in Node
(``utils/mjpegStream.js`` with its reader, ``utils/rosConnectionManager.js`` with the app's roslib,
``features/editDataset/api/datenHttp.js``). What no real tier does on request - a pause of 3 s after a part, a reset
in the middle of a body - a stand-in on a real socket does.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import gc
import gzip
import json
import os
import socket
import subprocess
import sys
import threading
import time

import pytest

import reads
from test_front_local_zone import (ANSWER_S, REPO, UPGRADE, Answer, RunningFront, StandInHop, accept_websocket,
                                   answer_handshake, exchange, upgrade)
from test_front_no_token_in_logs import station_log  # noqa: F401  (a fixture)
from test_mjpeg_source import FRAMES, JS, NODE_TIMEOUT_S, RATE, _node, _react_urls, transcript
from test_robot_tier_boot import Tier, is_daten_port, product_python  # noqa: F401  (a fixture)
from edubotics_proc.internal_zone import HEADER
from edubotics_station import ports, proxy
from edubotics_station.front import STOP_S

sys.path.insert(0, str(REPO / "physical_ai_tools" / "physical_ai_server"))
from physical_ai_server.daten import http_server, link_tokens  # noqa: E402

pytestmark = pytest.mark.stack

SECRET = "aB3_" + "x" * 39 + "-Z9"
PART_WITHIN_S = 0.1      # acceptance 13; measured 1-2 ms on a workstation
CLOSED_WITHIN_S = 1.0    # acceptance 13; measured 1-3 ms on a workstation
STREAM = "/video/stream?quality=70&type=ros_compressed&default_transport=compressed&topic=/scene/image_raw&t=1-1"
NOBODY = 1               # a port nothing listens on: the system never hands it out, as it does every port it has freed
RECONNECT_S = 30.0       # rosConnectionManager retries after 1 s, then every 2 s


def tier_up(front: RunningFront, port: int, secret: str = SECRET) -> None:
    front.hops.open(secret)
    front.hops.tier_event({"event": "ready", "internal_port": port, "ingest_port": None})


def daten_at(front: RunningFront, port, code=None) -> None:
    front.hops.tier_event({"event": "port", "name": "daten", "port": port, "code": code})


@pytest.fixture
def front(tmp_path):
    with RunningFront(tmp_path) as running:
        yield running


@pytest.fixture(scope="module")
def host():
    with transcript.SubsetHost() as running:
        asyncio.run(transcript.ready(running.target))
        yield running


def host_port(host) -> int:
    return int(host.target.bridge_url.rsplit(":", 1)[1].split("/")[0])


def client_headers(front: RunningFront) -> dict:
    return {"Cookie": front.cookie, "Origin": front.origin}


# ── /video/stream (acceptance 13) ────────────────────────────────────────────────────────────────────────────

PART = b"Content-type: image/jpeg\r\nContent-Length: 5\r\n\r\nframe\r\n--boundarydonotcross\r\n"


class PausingSource(StandInHop):
    """One part, then a pause of 3 s, then the next; how each connection ended and when."""

    def __init__(self) -> None:
        super().__init__(self._stream)
        self.sent: list[float] = []
        self.gone = threading.Event()
        self.gone_at = None
        self.writers: list = []

    async def _stream(self, reader, writer, head) -> None:
        self.writers.append(writer)
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: multipart/x-mixed-replace;boundary=boundarydonotcross\r\n"
                     b"Transfer-Encoding: chunked\r\n\r\n")
        wait = asyncio.create_task(reader.read())
        while True:
            self.sent.append(time.monotonic())
            writer.write(b"%x\r\n%s\r\n" % (len(PART), PART))
            done, _ = await asyncio.wait({wait}, timeout=3.0)
            if done:
                self.gone_at = time.monotonic()
                self.gone.set()
                return


def open_stream(front: RunningFront) -> socket.socket:
    client = socket.create_connection(("127.0.0.1", front.port), timeout=ANSWER_S)
    client.sendall(front.head(STREAM))
    return client


def read_until(client: socket.socket, wanted: bytes, count: int = 1) -> bytes:
    return reads.until(lambda: client.recv(65536), lambda got: got.count(wanted) >= count)


@pytest.mark.parametrize("ending", ["the source ends", "the source is killed"])
def test_video_stream_relay(front, record_property, ending):
    """Acceptance 13: a part reaches the client within 100 ms while the source pauses 3 s after it; a client that
    closes frees the hop within 1 s; a source that ends or dies ends the client's response within 1 s, and the next
    connection reaches the restarted one."""
    source = PausingSource()
    tier_up(front, front.run(source.start()))
    with open_stream(front) as client:
        got = read_until(client, b"--boundarydonotcross\r\n")
        first = time.monotonic() - source.sent[0]
        assert b"frame" in got and got.count(PART) == 1
        read_until(client, PART)
        second = time.monotonic() - source.sent[1]
        record_property("part_ms", [round(first * 1000, 2), round(second * 1000, 2)])
        assert first < PART_WITHIN_S and second < PART_WITHIN_S
        closing = time.monotonic()
    assert source.gone.wait(CLOSED_WITHIN_S)
    record_property("hop_closed_ms", round((source.gone_at - closing) * 1000, 2))
    assert source.gone_at - closing < CLOSED_WITHIN_S

    with open_stream(front) as client:
        read_until(client, PART)

        async def end():
            writer = source.writers[-1]
            if ending == "the source is killed":
                writer.transport.abort()                    # a reset, as a killed process leaves
            else:
                writer.write(b"0\r\n\r\n")
                writer.close()
            return time.monotonic()
        ended = front.run(end())
        with_rest = b""
        try:
            while chunk := client.recv(65536):
                with_rest += chunk
        except ConnectionError:
            pass
        took = time.monotonic() - ended
        record_property("client_ended_ms", round(took * 1000, 2))
        assert took < CLOSED_WITHIN_S and PART not in with_rest
    restarted = PausingSource()
    tier_up(front, front.run(restarted.start()))
    with open_stream(front) as client:
        read_until(client, PART)
    assert len(source.heads) == 2 and len(restarted.heads) == 1
    front.run(source.stop())
    front.run(restarted.stop())


def test_the_stop_ends_what_never_ends_by_itself(tmp_path, record_property):
    """A picture and rosbridge last as long as the page wants them; the station's stop waits twice ``STOP_S`` for
    them and then ends both and their hops."""
    async def answer(reader, writer, head):
        if "Upgrade" not in head:
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: image/jpeg\r\n\r\n" + PART)
            await reader.read()
        else:
            await accept_websocket(reader, writer, head)
        ended.append(head.split()[1].split("?")[0])
    ended: list[str] = []
    with RunningFront(tmp_path) as front:
        hop = StandInHop(answer)
        tier_up(front, front.run(hop.start()))
        with open_stream(front) as picture, socket.create_connection(("127.0.0.1", front.port), ANSWER_S) as page:
            read_until(picture, PART)
            page.sendall(front.head("/rosbridge", headers=UPGRADE, origin="ours"))
            read_until(page, b"\r\n\r\n")
            started = time.monotonic()
            front.run(front.front.stop())
            took = time.monotonic() - started
            record_property("stop_s", round(took, 3))
            assert took < 2 * STOP_S + 2.0
            assert picture.recv(1000) in (b"", b"0\r\n\r\n") and page.recv(1000)[:1] in (b"", b"\x88")
        front.run(asyncio.sleep(0.1))
        assert sorted(ended) == ["/rosbridge", "/video/stream"]
        front.run(hop.stop())


def test_no_number_of_open_pictures_blocks_the_next_request(front):
    """Pictures and rosbridge stay open for a lesson: a pool that counts them (aiohttp's default stops at 100) would let
    a request wait until one ends."""
    source = PausingSource()
    tier_up(front, front.run(source.start()))
    pictures = []
    try:
        for _ in range(101):
            pictures.append(open_stream(front))
            read_until(pictures[-1], PART)
        assert len(source.heads) == 101
    finally:
        for picture in pictures:
            picture.close()
    front.run(source.stop())


def test_only_what_the_hop_needs_crosses_it(front):
    """The path and query byte for byte, the internal header exactly once with the station's secret - a page's own
    copy never crosses - and nothing of the window: no cookie, no Origin, no Referer."""
    async def answer(reader, writer, head):
        if "Upgrade: websocket" in head:
            await accept_websocket(reader, writer, head)
        else:
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
    hop = StandInHop(answer)
    port = front.run(hop.start())
    tier_up(front, port)
    daten_at(front, port)
    page = [f"{HEADER}: forged", f"{HEADER.lower()}: forged", "Referer: http://x/daten-api/v1/ds/T/a", "X-Real-IP: 1",
            f"Connection: close, {HEADER}", "Accept: image/webp"]
    raw = "/daten-api/v1/lib/v1.a%2Eb-_/library?ns=a%2Cb&hub=1&x=%C3%A4"
    front.ask(raw, headers=[*page, "Range: bytes=0-0", 'If-None-Match: "e"'], origin="ours")
    front.ask(STREAM, headers=page, origin="ours")
    upgrade(front, origin="ours")
    daten, stream, bridge = hop.heads
    assert daten.startswith(f"GET {raw} HTTP/1.1\r\n") and stream.startswith(f"GET {STREAM} HTTP/1.1\r\n")
    assert bridge.startswith("GET /rosbridge HTTP/1.1\r\n")
    for head in hop.heads:
        names = [line.split(":")[0].lower() for line in head.split("\r\n")[1:] if line]
        assert [line for line in head.split("\r\n") if line.lower().startswith(HEADER.lower())] \
            == [f"{HEADER}: {SECRET}"]
        assert not {"cookie", "origin", "referer", "x-real-ip"} & set(names), head
        assert f"Host: 127.0.0.1:{port}" in head and "forged" not in head
    assert "Range: bytes=0-0" in daten and 'If-None-Match: "e"' in daten
    assert "Connection: close" in daten          # an idle connection would hold one of the sidecar's 32 places
    front.run(hop.stop())


def test_what_a_hop_says_about_its_body_reaches_the_page_and_nothing_else(front):
    """The Daten page waits out ``Retry-After``, asks for ranges and keeps by ``ETag``; whatever else a hop says stays
    in the front."""
    about = {"Content-Type": "video/mp4", "Content-Length": "2", "Content-Range": "bytes 0-1/9", "Pragma": "x",
             "Accept-Ranges": "bytes", "ETag": '"e"', "Cache-Control": "private, max-age=300", "Retry-After": "2"}
    other = {"Set-Cookie": "a=1", "Access-Control-Allow-Origin": "*", "Location": "/x", "X-Else": "1", "Server": "hop"}

    async def answer(reader, writer, head):
        lines = [f"{name}: {value}" for name, value in {**about, **other}.items()]
        writer.write(("\r\n".join(["HTTP/1.1 503 Busy", *lines, "", "ok"])).encode())
    hop = StandInHop(answer)
    front.hops.open(SECRET)
    daten_at(front, front.run(hop.start()))
    got = front.ask("/daten-api/v1/health")
    assert (got.status, got.body) == (503, b"ok")
    assert {name: got.one(name) for name in about} == about
    assert [got.one(name) for name in other if name != "Server"] == [None] * 4 and got.one("Server") != "hop"
    front.run(hop.stop())


def test_an_answer_a_hop_compressed_arrives_as_it_was_sent(front):
    """The front never asks for it and never undoes it: the length a hop states is that of the bytes it sends."""
    plain = b'{"summary": "' + b"W" * 5000 + b'"}'
    packed = gzip.compress(plain)

    async def answer(reader, writer, head):
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Encoding: gzip\r\n"
                     b"Content-Length: %d\r\n\r\n" % len(packed) + packed)
    hop = StandInHop(answer)
    front.hops.open(SECRET)
    daten_at(front, front.run(hop.start()))
    got = front.ask("/daten-api/v1/health", headers=["Accept-Encoding: gzip"])
    assert (got.one("Content-Length"), got.one("Content-Encoding")) == (str(len(packed)), "gzip")
    assert gzip.decompress(got.body) == plain and "accept-encoding" not in hop.heads[0].lower()
    front.run(hop.stop())


@pytest.mark.parametrize("said", [b"", b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nab"], ids=["nothing", "a part"])
def test_a_daten_answer_that_stops_coming_is_given_up(front, monkeypatch, said):
    """nginx's ``proxy_read_timeout``: a sidecar that hangs gives the page an answer it can retry, or an end it can see,
    and frees the hop. (A picture has no such limit: ``test_video_stream_relay`` pauses it for 3 s.)"""
    monkeypatch.setattr(proxy, "DATEN_READ_S", 0.3)
    given_up = threading.Event()

    async def hangs(reader, writer, head):
        writer.write(said)
        await reader.read()
        given_up.set()
    hop = StandInHop(hangs)
    front.hops.open(SECRET)
    daten_at(front, front.run(hop.start()))
    if said:
        assert exchange(front.port, front.head("/daten-api/v1/health")).endswith(b"\r\n\r\nab")
    else:
        answer = front.ask("/daten-api/v1/health")
        assert (answer.status, json.loads(answer.body)) == (502, {"error": "sidecar_down"})
    assert given_up.wait(ANSWER_S)
    front.run(hop.stop())


def test_a_connection_that_never_comes_about_is_given_up(tmp_path, monkeypatch):
    """A listener whose process hangs takes no connection once its queue is full. Every hop gives up after
    ``CONNECT_S``, the bridge's handshake too."""
    monkeypatch.setattr(proxy, "CONNECT_S", 0.3)

    async def never(sock, address):
        await asyncio.sleep(3600)
    with RunningFront(tmp_path) as front:
        monkeypatch.setattr(front.loop, "sock_connect", never)
        tier_up(front, NOBODY)
        daten_at(front, NOBODY)
        assert front.ask("/daten-api/v1/health").status == 502
        assert front.ask(STREAM).status == 502
        assert upgrade(front, origin="ours").status == 502


def test_a_redirect_of_a_hop_is_not_followed(front):
    """The secret goes to the hop's own port and nowhere a hop's answer points to."""
    async def nothing(reader, writer, head):
        pass
    elsewhere = StandInHop(nothing)

    async def away(reader, writer, head):
        writer.write(f"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:{trap}/\r\nContent-Length: 0\r\n\r\n".encode())
    hop = StandInHop(away)
    trap = front.run(elsewhere.start())
    front.hops.open(SECRET)
    daten_at(front, front.run(hop.start()))
    answer = front.ask("/daten-api/v1/health")
    assert (answer.status, answer.all("Location"), elsewhere.heads) == (302, [], [])
    front.run(hop.stop())
    front.run(elsewhere.stop())


def test_the_hop_never_goes_through_a_proxy(tmp_path, monkeypatch):
    """A school's proxy, which ``school_proxy.py`` puts into this very process's environment, is for the internet: no hop
    takes it, and it never hears the internal secret."""
    proxied = []

    async def proxy(reader, writer, head):
        proxied.append(head)
    trap = StandInHop(proxy)

    async def answer(reader, writer, head):
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
    hop = StandInHop(answer)
    with RunningFront(tmp_path) as front:
        where = f"http://127.0.0.1:{front.run(trap.start())}"
        for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
            monkeypatch.setenv(name, where)
        for name in ("NO_PROXY", "no_proxy"):                 # which would spare loopback by itself
            monkeypatch.delenv(name, raising=False)
        daten_port = front.run(hop.start())
        tier_up(front, daten_port)
        daten_at(front, daten_port)
        assert front.ask("/daten-api/v1/health").body == b"ok" and front.ask(STREAM).body == b"ok"
        assert upgrade(front, origin="ours").status == 502       # it asked the hop, which speaks no rosbridge
        assert len(hop.heads) == 3
        front.run(trap.stop())
        front.run(hop.stop())
    assert proxied == []


def test_react_reads_the_real_stream_through_the_front(front, host):
    """``videoStreamUrl``'s URLs and the page's own reader over the front, the tier's own MJPEG source behind it: each
    frame byte for byte, in order, without a resync."""
    tier_up(front, host_port(host), host.secret)
    expected = [transcript.jpeg_like(i) for i in range(FRAMES)]
    for url in _react_urls()[:2]:
        reader = subprocess.Popen([_node(), str(JS / "mjpeg_reader.mjs"), front.origin + url, "Cookie", front.cookie,
                                   str(FRAMES), "20"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  stdin=subprocess.DEVNULL)
        try:
            assert reader.stdout.readline().strip() == b"OPEN"

            async def publish():
                import aiohttp
                async with aiohttp.ClientSession() as session:
                    case = transcript.Case(session, host.target)
                    try:
                        await case.do("frames", topic=transcript.SCENE, rate=RATE, count=FRAMES)
                    finally:
                        await case.close()
            asyncio.run(publish())
            output, errors = reader.communicate(timeout=NODE_TIMEOUT_S)
        finally:
            if reader.poll() is None:
                reader.kill()
                reader.communicate()
        assert reader.returncode == 0, errors
        result = json.loads(output)
        assert result["status"] == 200 and result["resyncs"] == 0
        assert [base64.b64decode(frame) for frame in result["frames"]] == expected, url


@pytest.mark.parametrize("method", ["POST", "HEAD", "PUT"])
def test_the_stream_and_the_bridge_are_read_with_get_only(front, method):
    for path in (STREAM, "/rosbridge"):
        assert front.ask(path, method=method, origin="ours").status == 405


# ── /rosbridge (acceptance 7) ────────────────────────────────────────────────────────────────────────────────

async def _call(ws, service: str, args: dict, cid: str = "c") -> dict:
    await ws.send_str(json.dumps({"op": "call_service", "service": service, "args": args, "id": cid}))
    async with asyncio.timeout(ANSWER_S * 3):                # another topic's messages may come all the while
        while True:
            message = json.loads((await asyncio.wait_for(ws.receive(), ANSWER_S)).data)
            if message.get("id") == cid:
                return message


def test_the_bridge_relays_both_ways_whole(front, host):
    """Text both ways through the real rosbridge subset, a message of 3 MB as the ONE frame it is, and a page that
    leaves frees its topics in the tier."""
    import aiohttp
    tier_up(front, host_port(host), host.secret)

    async def scenario():
        async with aiohttp.ClientSession() as session:
            ws = await session.ws_connect(f"ws://{front.host}/rosbridge", headers=client_headers(front),
                                          max_msg_size=0)
            answer = await _call(ws, "/transcript/set_bool", {"data": False})
            assert answer["result"] is True and answer["values"]["message"] == "fast"
            await ws.send_str(json.dumps({"op": "subscribe", "topic": "/transcript/latched",
                                          "type": "std_msgs/msg/String"}))
            latched = json.loads((await asyncio.wait_for(ws.receive(), ANSWER_S)).data)
            assert latched["msg"]["data"].startswith("latched-")
            big = "ä" * 1_500_000
            large = await _call(ws, "/nope/" + big, {})
            assert large["values"].count("ä") == len(big)
            await ws.close()
            case = transcript.Case(session, host.target)
            try:
                end = time.monotonic() + CLOSED_WITHIN_S
                while (held := await case.do("internals")).get("topics") and time.monotonic() < end:
                    await asyncio.sleep(0.01)
                assert held["topics"] == [], held
            finally:
                await case.close()
    asyncio.run(scenario())


def test_the_bridge_changes_no_message(front):
    """A binary message stays binary both ways, and neither side is offered compression: the two are one PC apart, and
    the tier's own backlog limit counts the bytes it was given."""
    async def answer(reader, writer, head):
        answer_handshake(writer, head)
        writer.write(b"\x82\x03a\x00\xff")
        opcode, length = await reader.readexactly(2)
        await reader.readexactly(4 + (length & 0x7F))
        writer.write(b"\x81\x04" + f"{opcode:02x}{length & 0x7F:02x}".encode())
        await reader.read()
    hop = StandInHop(answer)
    tier_up(front, front.run(hop.start()))
    with socket.create_connection(("127.0.0.1", front.port), timeout=ANSWER_S) as page:
        page.sendall(front.head("/rosbridge", origin="ours", headers=(
            *UPGRADE, "Sec-WebSocket-Extensions: permessage-deflate; client_max_window_bits")))
        head, _, rest = read_until(page, b"\r\n\r\n").partition(b"\r\n\r\n")
        assert b"extensions" not in head.lower() and "extensions" not in hop.heads[0].lower()
        rest += reads.until(lambda: page.recv(100), lambda got: len(rest + got) >= 5)
        assert rest == b"\x82\x03a\x00\xff"
        page.sendall(b"\x82\x82" + bytes(4) + b"\xff\x00")
        assert read_until(page, b"8202") == b"\x81\x048202"
    front.run(hop.stop())


@pytest.mark.parametrize("ending", ["closed", "killed"])
def test_a_tier_that_goes_closes_the_page_with_1012(tmp_path, ending, record_property):
    """Acceptance 7: open for as long as the tier's socket is, then closed with 1012 (Service Restart)."""
    import aiohttp

    async def scenario(front, hop):
        async with aiohttp.ClientSession() as session:
            ws = await session.ws_connect(f"ws://{front.host}/rosbridge", headers=client_headers(front))
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(ws.receive(), 0.5)
            since = time.monotonic()
            ending = asyncio.run_coroutine_threadsafe(hop.end(), front.loop)
            closed = await asyncio.wait_for(ws.receive(), ANSWER_S)
            took = time.monotonic() - since
            assert (closed.type, closed.data) == (aiohttp.WSMsgType.CLOSE, 1012)
            await asyncio.wrap_future(ending)
            return took

    class Ending(StandInHop):
        def __init__(self) -> None:
            super().__init__(self._hold)

        async def _hold(self, reader, writer, head):
            self.writer = writer
            await accept_websocket(reader, writer, head)

        async def end(self):
            if ending == "closed":
                self.writer.write(b"\x88\x02\x03\xe9")          # a close frame, 1001 (the tier's own stop)
                await asyncio.sleep(0.05)
                self.writer.close()
            else:
                self.writer.transport.abort()
    with RunningFront(tmp_path) as front:
        hop = Ending()
        tier_up(front, front.run(hop.start()))
        took = asyncio.run(scenario(front, hop))
        record_property("closed_ms", round(took * 1000, 2))
        assert took < CLOSED_WITHIN_S
        front.run(hop.stop())


def test_a_handshake_that_is_none_never_reaches_the_tier(front):
    hop = StandInHop(accept_websocket)
    tier_up(front, front.run(hop.start()))
    for headers in ((), UPGRADE[:2], ("Connection: Upgrade", "Upgrade: h2c"), (*UPGRADE[:2], "Sec-WebSocket-Key: x")):
        assert front.ask("/rosbridge", headers=headers, origin="ours").status == 400, headers
    assert hop.heads == []
    front.run(hop.stop())


def test_no_tier_refuses_the_handshake(front):
    """Before „Umgebung starten" and after a tier's end: 502 and never a 101, which the page would take for a
    connected robot."""
    for prepare in (lambda: None, lambda: tier_up(front, NOBODY), front.hops.close, lambda: front.hops.open(SECRET)):
        prepare()
        assert upgrade(front, origin="ours").status == 502
        assert front.ask(STREAM).status == 502


def test_a_new_tier_is_never_sought_at_the_old_ones_port(front):
    """``open`` forgets both ports at once: the old tier's socket may still answer while the next one starts."""
    async def answer(reader, writer, head):
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
    old = StandInHop(answer)
    port = front.run(old.start())
    tier_up(front, port)
    daten_at(front, port)
    assert front.ask(STREAM).status == 200 and front.ask("/daten-api/v1/health").status == 200
    front.hops.open("s" * 43)
    assert front.ask(STREAM).status == 502 and front.ask("/daten-api/v1/health").status == 502
    assert len(old.heads) == 2
    front.run(old.stop())


def _roslib_or_skip() -> None:
    """The rule of C4-06's roslib check: skipped without the app's node_modules, but where the proof requires them."""
    if (REPO / "physical_ai_tools/physical_ai_manager/node_modules/roslib").is_dir():
        return
    assert os.environ.get("EDUBOTICS_REQUIRE_ROSLIB") != "1", "npm ci in physical_ai_manager first"
    pytest.skip("physical_ai_manager/node_modules is not installed")


def test_the_page_reconnects_after_a_tier_restart(front):
    """``rosConnectionManager`` with the app's roslib over the front: connected and answered, closed with 1012 when
    the tier dies, connected and answered again by the next tier on its new port and secret - without a reload."""
    _roslib_or_skip()
    with transcript.SubsetHost() as first:
        asyncio.run(transcript.ready(first.target))
        tier_up(front, host_port(first), first.secret)
        page = subprocess.Popen([_node(), str(JS / "front_page.mjs"), "rosbridge", front.origin, front.cookie],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        said: list = []
        arrived = threading.Condition()

        def pump():
            for line in page.stdout:
                with arrived:
                    said.append(json.loads(line))
                    arrived.notify_all()
        threading.Thread(target=pump, daemon=True).start()

        def wait_for(count):
            with arrived:
                assert arrived.wait_for(lambda: len(said) >= count, RECONNECT_S), said
        try:
            wait_for(1)
            first.child.kill()
            wait_for(2)
            with transcript.SubsetHost() as second:
                asyncio.run(transcript.ready(second.target))
                tier_up(front, host_port(second), second.secret)
                with arrived:
                    assert arrived.wait_for(lambda: any(e.get("connected") == 2 for e in said), RECONNECT_S), said
        finally:
            page.stdin.close()
            page.wait(NODE_TIMEOUT_S)
    fast = {"success": True, "message": "fast"}
    assert said[0] == {"connected": 1, "answer": fast} and said[1] == {"closed": 1012}
    assert next(e for e in said if e.get("connected") == 2) == {"connected": 2, "answer": fast}


def test_a_page_that_breaks_the_protocol_ends_the_relay_quietly(front, station_log):  # noqa: F811
    """Bytes that are no frame: the page is told so (1002) and the tier's side closes with it. No error is logged:
    whatever ended the relay's two tasks, nobody is left to ask them for it."""
    gc.collect()                                  # what earlier tests left
    lines, _ = station_log
    ended = threading.Event()

    async def until_the_end(reader, writer, head):
        await accept_websocket(reader, writer, head)
        ended.set()
    hop = StandInHop(until_the_end)
    tier_up(front, front.run(hop.start()))
    with socket.create_connection(("127.0.0.1", front.port), timeout=ANSWER_S) as page:
        page.sendall(front.head("/rosbridge", headers=UPGRADE, origin="ours"))
        read_until(page, b"\r\n\r\n")
        page.sendall(b"\xff\xff")
        assert read_until(page, b"\x03\xea").startswith(b"\x88")      # a close frame, 1002
    assert ended.wait(ANSWER_S)
    front.run(asyncio.sleep(0.1))
    gc.collect()                                  # a task's unasked error is logged when the task is freed
    assert not [line for line in lines if line.startswith("[ERROR]")], lines
    front.run(hop.stop())


@pytest.mark.parametrize("path", ["/rosbridge", STREAM])
def test_a_page_that_does_not_read_holds_its_source_back(front, record_property, path):
    """Nothing piles up in the front: the source's own writes stop, so the tier judges its backlog and its newest
    frame as if the page were connected to it."""
    chunk = 1 << 20
    sent = [0]
    held = threading.Event()

    async def flood(reader, writer, head):
        if path == STREAM:
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: image/jpeg\r\n\r\n")
        else:
            answer_handshake(writer, head)
        while sent[0] < 200:
            writer.write((b"" if path == STREAM else b"\x82\x7f" + chunk.to_bytes(8, "big")) + bytes(chunk))
            try:
                await asyncio.wait_for(writer.drain(), 1.0)
            except TimeoutError:
                held.set()
                break
            sent[0] += 1
        writer.transport.abort()
    hop = StandInHop(flood)
    tier_up(front, front.run(hop.start()))
    with socket.create_connection(("127.0.0.1", front.port), timeout=ANSWER_S) as page:
        page.sendall(front.head(path, headers=UPGRADE if path != STREAM else (), origin="ours"))
        assert held.wait(ANSWER_S * 3), f"{sent[0]} MB taken without a reader"
    record_property("held_after_mb", sent[0])
    assert sent[0] < 64
    front.run(hop.stop())


# ── /daten-api/ (acceptance 10) ──────────────────────────────────────────────────────────────────────────────

LINK = bytes(range(32))
CLIP = bytes(range(256)) * 400


class _NotFound(Exception):
    code = "not_found"


class _Library:
    """The sidecar's library with one dataset of one clip."""

    def path_of(self, dataset_id):
        return dataset_id

    def summary(self, dataset_id, gate=None):
        return {"v": 1, "id": dataset_id, "name": "Würfel"}

    def clip(self, dataset_id, episode, camera, gate=None):
        if episode:
            raise _NotFound()
        return CLIP, '"etag"'


@pytest.fixture
def sidecar():
    """The Daten sidecar's own HTTP server and routes (``http_server.Server``), native: behind the internal secret."""
    server = http_server.Server(("127.0.0.1", 0), http_server.Sidecar(LINK, _Library(), None,
                                                                     internal_secret=SECRET.encode()))
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join(ANSWER_S)


def test_daten_reaches_the_reported_port(front, sidecar):
    """Acceptance 10: 502 ``sidecar_down`` until a port is known, the sidecar's own answers and bytes from then on, 502
    again at ``port null``, and the next port without a restart of anything."""
    port = sidecar.server_address[1]
    token = link_tokens.mint(LINK, link_tokens.dataset_scope("lena/omx_f_wuerfel"))
    clip = f"/daten-api/v1/ds/{token}/episode/0/video/0.mp4"

    def down():
        answer = front.ask("/daten-api/v1/health")
        assert (answer.status, json.loads(answer.body)) == (502, {"error": "sidecar_down"})
        assert answer.one("Content-Type") == "application/json; charset=utf-8"
    down()
    front.hops.open(SECRET)
    down()
    front.hops.tier_event({"event": "port", "name": "ingest", "port": port, "code": None})
    down()
    daten_at(front, port)
    front.hops.tier_event({"event": "port", "name": "ingest", "port": None, "code": None})
    assert json.loads(front.ask("/daten-api/v1/health").body) == {"v": 1}
    whole = front.ask(clip)
    assert (whole.status, whole.body, whole.one("Content-Type"), whole.one("ETag")) \
        == (200, CLIP, "video/mp4", '"etag"')
    assert whole.one("Cache-Control") == http_server.MEDIA_CACHE and whole.one("Accept-Ranges") == "bytes"
    part = front.ask(clip, headers=["Range: bytes=5-9"])
    assert (part.status, part.body, part.one("Content-Range")) == (206, CLIP[5:10], f"bytes 5-9/{len(CLIP)}")
    assert front.ask(clip, headers=['If-None-Match: "etag"']).status == 304
    asked = front.ask(clip, method="HEAD")
    assert (asked.status, asked.body, asked.one("Content-Length")) == (200, b"", str(len(CLIP)))
    assert front.ask(clip, headers=["Range: bytes=999999-"]).status == 416
    another = link_tokens.mint(LINK[::-1], link_tokens.dataset_scope("lena/omx_f_wuerfel"))
    forged = front.ask(f"/daten-api/v1/ds/{another}/summary")
    assert (forged.status, json.loads(forged.body)) == (403, {"error": "token_invalid"})
    for method in ("POST", "PUT", "DELETE", "OPTIONS"):
        assert front.ask(clip, method=method, origin="ours").status == 405
    daten_at(front, None)
    down()
    daten_at(front, NOBODY)
    down()
    daten_at(front, None, "sidecar_unavailable")
    down()
    daten_at(front, port)
    assert front.ask(clip).body == CLIP
    front.hops.close()
    down()


def test_the_page_reads_daten_through_the_front(front, sidecar):
    """React's own Daten client: each answer as it reads them today, the outage as the code it retries on."""
    token = link_tokens.mint(LINK, link_tokens.dataset_scope("lena/omx_f_wuerfel"))

    def page():
        result = subprocess.run([_node(), str(JS / "front_page.mjs"), "daten", front.origin, front.cookie, token],
                                capture_output=True, text=True, encoding="utf-8", timeout=NODE_TIMEOUT_S,
                                stdin=subprocess.DEVNULL)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)
    front.hops.open(SECRET)
    daten_at(front, sidecar.server_address[1])
    assert page() == {"healthy": True, "summary": {"v": 1, "id": "lena/omx_f_wuerfel", "name": "Würfel"},
                      "refused": {"code": "token_invalid", "status": 403}, "clip": {"status": 206, "code": ""},
                      "noClip": {"status": 404, "code": "not_found"}, "statuses": [200, 200, 403, 206, 404]}
    daten_at(front, None)
    down = {"code": "sidecar_down", "status": 502}
    assert page() == {"healthy": False, "summary": down, "refused": down, "clip": down, "noClip": down,
                      "statuses": [502] * 5}


def test_a_port_whose_owner_nobody_can_name_is_left_again(front, monkeypatch):
    """Windows may refuse to say who listens: no byte is sent, the page gets its 502, and no connection stays open."""
    ended = []

    async def listening(reader, writer):
        ended.append(await reader.read())
        writer.close()
    hop = front.run(asyncio.start_server(listening, "127.0.0.1", 0))
    port = hop.sockets[0].getsockname()[1]
    tier_up(front, port)
    daten_at(front, port)

    def refused(port):
        raise OSError(5, "Access is denied")
    monkeypatch.setattr(ports, "listener_account", refused)
    for _ in range(5):
        assert front.ask("/daten-api/v1/health").status == 502
        assert front.ask(STREAM).status == 502
    assert upgrade(front, origin="ours").status == 502
    end = time.monotonic() + ANSWER_S
    while len(ended) < 11 and time.monotonic() < end:
        time.sleep(0.01)
    assert ended == [b""] * 11
    front.loop.call_soon_threadsafe(hop.close)


def test_a_port_another_account_took_over_hears_no_secret(front, monkeypatch):
    """A sidecar that dies frees its port milliseconds before the station hears of it, and any account of the PC may
    bind it: a page's request in between would hand it the internal secret, which opens the arm, and a link token.
    The connection is made, and not one byte is sent on it."""
    heard = []

    async def listening(reader, writer):
        try:
            heard.append(await reader.read())
        except ConnectionError:
            heard.append(b"")
        writer.close()
    thief = front.run(asyncio.start_server(listening, "127.0.0.1", 0))
    port = thief.sockets[0].getsockname()[1]
    tier_up(front, port)
    daten_at(front, port)
    monkeypatch.setattr(ports, "listener_account", lambda port: "S-1-5-21-1-2-3-1002")
    assert front.ask("/daten-api/v1/health").status == 502
    assert front.ask(STREAM).status == 502 and upgrade(front, origin="ours").status == 502
    monkeypatch.setattr(ports, "listener_account", lambda port: None)       # nobody any more
    assert front.ask("/daten-api/v1/health").status == 502
    deadline = time.monotonic() + ANSWER_S
    while len(heard) < 4 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert heard == [b""] * 4
    front.loop.call_soon_threadsafe(thief.close)


@pytest.mark.parametrize("answer, seen", [
    (b"", "502"), (b"HTTP/1.1 200 OK\r\nContent-Le", "502"), (b"nonsense\r\n\r\n", "502"),
    (b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n0123456789", "cut")])
def test_a_hop_that_breaks_never_looks_complete(front, answer, seen):
    """Before its head came: 502, which the page retries. In the middle of a body the head has named the length of:
    the connection ends short of it - never kept open, where the page would wait for the rest."""
    async def broken(reader, writer, head):
        writer.write(answer)
    hop = StandInHop(broken)
    front.hops.open(SECRET)
    daten_at(front, front.run(hop.start()))
    started = time.monotonic()
    raw = exchange(front.port, front.head("/daten-api/v1/health"), quiet_s=1.5)        # a kept-alive connection
    got = Answer(raw)
    if seen == "502":
        assert (got.status, json.loads(got.body)) == (502, {"error": "sidecar_down"})
    else:
        assert (got.status, got.body, got.one("Content-Length")) == (200, b"0123456789", "100")
        assert time.monotonic() - started < 1.5, "the connection stayed open"
    front.run(hop.stop())


# ── the whole real tier ──────────────────────────────────────────────────────────────────────────────────────

def test_the_real_tier_behind_the_front(front, product_python, tmp_path):  # noqa: F811
    """The robot tier as the station starts it, its control events handed to the front as they come: the page gets
    today's node over ``/rosbridge`` and the real sidecar over ``/daten-api/``; after ``shutdown`` the socket is
    closed with 1012 and both hops are down."""
    import aiohttp

    from test_robot_tier_boot import SECRET as TIER_SECRET
    tier = Tier(tmp_path, python=product_python)
    try:
        front.hops.open(TIER_SECRET)
        tier.wait_ready()
        end = time.monotonic() + ANSWER_S * 3
        while not any(is_daten_port(event) for event in tier.events):
            assert time.monotonic() < end, tier.events
            event = tier.parent.receive(ANSWER_S)
            assert event is not None, tier.tail()
            tier.events.append(event)
        for event in tier.events:
            front.hops.tier_event(event)
        health = front.ask("/daten-api/v1/health")
        assert (health.status, json.loads(health.body)) == (200, {"v": 1})

        async def page():
            async with aiohttp.ClientSession() as session:
                ws = await session.ws_connect(f"ws://{front.host}/rosbridge", headers=client_headers(front))
                await ws.send_str(json.dumps({"op": "subscribe", "topic": "/heartbeat", "type": "std_msgs/msg/Empty"}))
                beat = json.loads((await asyncio.wait_for(ws.receive(), ANSWER_S)).data)
                assert beat == {"op": "publish", "topic": "/heartbeat", "msg": {}}
                tier.parent.send("shutdown")
                closed = await asyncio.wait_for(_closed(ws), ANSWER_S * 3)
                assert closed == 1012

        async def _closed(ws):
            async for _ in ws:
                pass
            return ws.close_code
        asyncio.run(page())
        assert front.ask("/daten-api/v1/health").status == 502
    finally:
        with contextlib.suppress(OSError):         # a tier killed before its own end leaves the node's worker behind
            tier.parent.send("shutdown")
        with contextlib.suppress(subprocess.TimeoutExpired):
            tier.process.wait(ANSWER_S * 3)
        tier.kill()
