# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The rosbridge 2.4.2 subset of the robot tier (spec C, C4-06; Appendix 1 A5, R15, R19).

The bus half runs in this process (``edubotics_runtime`` needs no shim). Everything a client sees runs against
``differential/rosbridge_transcript.py``'s subset host - the runtime, the transcript's fixture node and the robot
tier's internal HTTP server in one child process - through the same aiohttp client that recorded the reference
(real rosbridge 2.4.2 and web_video_server 2.1.1 in the A6 image, ``fixtures/rosbridge_reference/``): every case's
properties equal the reference's, but for the cases ``INTENTIONAL_CASES`` names, which equal ``SUBSET_EXPECTED``
instead and each name an entry of ``characterisation/INTENTIONAL.py`` (acceptance 1, 8). With
``EDUBOTICS_REFERENCE_CHECK=1`` the reference is recorded again and must still answer the fixtures.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import sys
import time

import pytest

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent / "engine"
FIXTURES = HERE / "fixtures" / "rosbridge_reference"
ROSLIB_CHECK = HERE / "js" / "roslib_client.mjs"
APP_ROSLIB = HERE.parents[1] / "physical_ai_tools" / "physical_ai_manager" / "node_modules" / "roslib"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(HERE / "differential"))
sys.path.insert(0, str(HERE / "characterisation"))
import rosbridge_transcript as transcript  # noqa: E402
from INTENTIONAL import INTENTIONAL  # noqa: E402
import transcripts as characterisation  # noqa: E402

NINTH_CALL_S = 0.1          # acceptance 2: answered within 100 ms; measured 2-6 ms on a workstation
CLOSED_WITHIN_S = 1.0       # a connection's end frees what it held; measured within 0.05 s on a workstation
DROPPED_WITHIN_S = 10.0     # a client past the send backlog is gone: 2 x rosbridge.CLOSE_S; measured 0.012 s
SOCKET_END_S = 30.0         # the dropped socket ends once its buffered bytes are read: measured at once
PULL_TIMEOUT_S = 1800       # the 7.2 GB image, as test_reference_drift.py
NODE_TIMEOUT_S = 120        # the roslib check took 2.5 s on a workstation, the subset host's start included

# What the subset answers where it differs from the reference on purpose (each case's entry: INTENTIONAL.py).
SUBSET_EXPECTED = {
    "client_publish_refused": {"leader_received": 0, "frames": [], "alive": True},
    "malformed_flood": {"closed": True, "close_code": 1008},
    "six_second_call": {
        "six": {"frame": {"op": "service_response", "service": "/transcript/six",
                          "values": {"success": True, "message": "six"}, "result": True, "id": "call-1"},
                "after_s": 6},
        "with_timeout": {"frame": {"op": "service_response", "service": "/transcript/six",
                                   "values": {"success": True, "message": "six"}, "result": True, "id": "t"},
                         "after_s": 6}},
    "missing_service_client_only": {
        "frame": {"op": "service_response", "service": "/transcript/client_only",
                  "values": "Service /transcript/client_only does not exist", "result": False, "id": "call-1"},
        "at_once": True},
    "large_message": {"ops": ["publish"], "sizes": [transcript.LARGE_CHARS]},
    "compression_png": {"ops": ["publish"], "count": 1},
    "mjpeg_waits_for_first_frame": {"status": 200, "ended_within_2s": False, "parts": 0},
    "mjpeg_only_ros_compressed": {"statuses": {"mjpeg": 404, "png": 404, "vp8": 404, "h264": 404}},
    "mjpeg_max_fps": {"status": 200, "parts_50_to_60": False, "parts_25_to_32": True},
    "mjpeg_response_headers": {"status": 200, "version": "1.1", "transfer_encoding": "chunked", "connection": None,
                               "access_control_allow_origin": None, "pragma": "no-cache"},
}


def _reference() -> dict:
    return {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted(FIXTURES.glob("*.json"))}


@pytest.fixture(scope="module")
def host():
    with transcript.SubsetHost() as running:
        asyncio.run(transcript.ready(running.target))
        yield running


@pytest.fixture(scope="module")
def observed(host):
    """Every case of the transcript, once, against the subset host."""
    observations, failures = asyncio.run(transcript.observe(host.target, list(transcript.CASES)))
    assert not failures, "\n".join(failures.values())
    return observations


# --- the bus: the subset is another participant ----------------------------------------------------------------------

def _bus():
    from edubotics_runtime.context import ContextHandle
    return ContextHandle([]).bus


class _Browser:
    """A subscription handle of another participant (what the subset's handles are)."""

    @staticmethod
    def make(bus, msg_type, topic, profile, participant="rosbridge_websocket"):
        from edubotics_runtime.bus import SubscriptionHandle

        class Handle(SubscriptionHandle):
            pass
        Handle.participant = participant
        return Handle(bus, None, msg_type, topic, profile)


@pytest.mark.stack
def test_a_browser_subscription_of_another_type_never_refuses_the_nodes_publisher():
    """In ROS the subset's subscriptions belong to another DDS participant (rosbridge's own process): a topic may
    carry another type there, which never matches and never stops the node from creating its publisher. On the
    bus a wrong-typed browser subscription made before the node's publisher (``/sim/joint_states`` is created when
    a simulation starts) must not make ``create_publisher`` raise inside the node."""
    from edubotics_idl.build import REGISTRY
    from edubotics_runtime.bus import PublisherHandle, SubscriptionHandle
    from edubotics_runtime.qos import QoSProfile

    bus = _bus()
    string, joint_state = REGISTRY.resolve("std_msgs/String"), REGISTRY.resolve("sensor_msgs/JointState")
    wrong = _Browser.make(bus, string, "/sim/joint_states", QoSProfile(depth=10))
    publisher = PublisherHandle(bus, None, joint_state, "/sim/joint_states", QoSProfile(depth=10))
    own = SubscriptionHandle(bus, None, joint_state, "/sim/joint_states", QoSProfile(depth=10))
    stream = _Browser.make(bus, joint_state, "/sim/joint_states", QoSProfile(depth=1), participant="web_video_server")
    publisher.publish(joint_state(name=["joint1"]))
    assert own.has_data() and stream.has_data() and not wrong.has_data()
    assert publisher.get_subscription_count() == 2 and own.get_publisher_count() == 1
    assert wrong.get_publisher_count() == 0
    assert [cls.__name__ for cls in bus.topic_types("/sim/joint_states")] == ["JointState", "String"]


@pytest.mark.stack
def test_within_the_nodes_own_participant_one_type_per_topic_stays():
    from edubotics_idl.build import REGISTRY
    from edubotics_runtime.bus import PublisherHandle, SubscriptionHandle
    from edubotics_runtime.errors import RCLError
    from edubotics_runtime.qos import QoSProfile

    bus = _bus()
    string, joint_state = REGISTRY.resolve("std_msgs/String"), REGISTRY.resolve("sensor_msgs/JointState")
    SubscriptionHandle(bus, None, string, "/x", QoSProfile(depth=1))
    _Browser.make(bus, joint_state, "/x", QoSProfile(depth=1))
    with pytest.raises(RCLError):
        PublisherHandle(bus, None, joint_state, "/x", QoSProfile(depth=1))
    with pytest.raises(RCLError):
        _Browser.make(bus, REGISTRY.resolve("std_msgs/Bool"), "/x", QoSProfile(depth=1))


@pytest.mark.stack
def test_the_graph_reads_answer_every_participant():
    from edubotics_idl.build import REGISTRY
    from edubotics_runtime.bus import PublisherHandle, ServiceHandle
    from edubotics_runtime.qos import DurabilityPolicy, QoSProfile

    bus = _bus()
    string = REGISTRY.resolve("std_msgs/String")
    latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    PublisherHandle(bus, None, string, "/a", latched)
    PublisherHandle(bus, None, string, "/a", QoSProfile(depth=5))
    assert [profile.durability for profile in bus.publisher_profiles("/a")] == [
        DurabilityPolicy.TRANSIENT_LOCAL, DurabilityPolicy.VOLATILE]
    assert bus.publisher_profiles("/b") == [] and bus.topic_types("/b") == []
    set_bool = REGISTRY.resolve("std_srvs/srv/SetBool")
    assert bus.service_type("/s") is None
    server = ServiceHandle(bus, None, set_bool, "/s", QoSProfile(depth=10))
    assert bus.service_type("/s") is set_bool
    server.destroy_when_not_in_use()
    assert bus.service_type("/s") is None


# --- what a client sees -----------------------------------------------------------------------------------------------

@pytest.mark.stack
def test_missing_service_answer_is_json_equal(observed):
    """Row 1 (revision 7: JSON-equal after parsing, not byte-equal - 2.4.2's ujson escapes ``/``), keys in the order
    op, service, values, result, id, the value CONFIRMED on real rosbridge (the reference fixture)."""
    expected = {"op": "service_response", "service": "/nope/service",
                "values": "Service /nope/service does not exist", "result": False, "id": "c1"}
    answer = observed["missing_service"]["absolute"]
    reference = _reference()["missing_service"]["observation"]["absolute"]
    assert answer["frame"] == reference["frame"] == expected
    assert list(answer["frame"]) == list(reference["frame"]) == ["op", "service", "values", "result", "id"]


@pytest.mark.stack
def test_the_transcript_differs_from_the_reference_only_by_intentional_entries(observed, record_property):
    """Acceptance 1 and 8: every case's properties equal the recorded reference's, but the intentional ones, which
    answer what ``SUBSET_EXPECTED`` says - and differ from the reference (an entry that would not differ is unused)."""
    reference = _reference()
    assert set(reference) == set(transcript.CASES), "record every case (rosbridge_transcript.py --record)"
    differing, wrong = [], []
    for case in sorted(transcript.CASES):
        mine = transcript.properties(case, observed[case])
        theirs = transcript.properties(case, reference[case]["observation"])
        if case in transcript.INTENTIONAL_CASES:
            if mine != SUBSET_EXPECTED[case]:
                wrong.append(f"{case}: the subset answered {mine}, expected {SUBSET_EXPECTED[case]}")
            if mine == theirs:
                wrong.append(f"{case}: no difference from the reference, but INTENTIONAL_CASES names it")
        elif mine != theirs:
            differing.append(f"{case}:\n  subset    {mine}\n  reference {theirs}")
    record_property("cases", len(transcript.CASES))
    assert not differing, "differences without an INTENTIONAL entry:\n" + "\n".join(differing)
    assert not wrong, "\n".join(wrong)
    assert set(SUBSET_EXPECTED) == set(transcript.INTENTIONAL_CASES)


@pytest.mark.depsfree
def test_every_intentional_entry_is_used_and_every_case_names_one_that_exists():
    """``INTENTIONAL.py`` holds exactly the entries the two transcripts' cases name (rosbridge's and t01/t02)."""
    used = (set(transcript.INTENTIONAL_CASES.values()) | set(characterisation.INTENTIONAL_CASES.values())
            | {entry for _, entry in characterisation.INTENTIONAL_PROPERTIES.values()}
            | {entry for _, entry in characterisation.DATEN_GAP.values()})       # applied on Windows only (E2E-14)
    assert used <= set(INTENTIONAL), sorted(used - set(INTENTIONAL))
    assert set(INTENTIONAL) - used == set(), f"unused INTENTIONAL entries: {sorted(set(INTENTIONAL) - used)}"


@pytest.mark.depsfree
def test_the_reference_fixtures_come_from_the_pinned_image():
    pinned = transcript.reference_image()
    for case, fixture in _reference().items():
        assert fixture["image"]["ref"] == pinned and pinned in fixture["image"]["repo_digests"], case
        packages = " ".join(fixture["ros_packages"])
        assert "ros-jazzy-rosbridge-server 2.4.2-" in packages and "ros-jazzy-web-video-server 2.1.1-" in packages
        assert fixture["recorded_by"] == "native/tests/differential/rosbridge_transcript.py --record"


@pytest.mark.stack
def test_a_six_second_call_answers_its_real_result(observed):
    """Acceptance 2, owner R14: the reference answered 'Timeout exceeded…' at its 5.0 s default (and at a sent
    ``timeout``); the subset answers the handler's own result when it returns, after 6 s."""
    reference = _reference()["six_second_call"]["observation"]
    assert reference["six"]["frame"]["values"] == "Timeout exceeded while waiting for service response"
    assert 4.5 <= reference["six"]["after"] < 6.0
    for answer in observed["six_second_call"].values():
        assert answer["frame"]["result"] is True and answer["frame"]["values"] == {"success": True, "message": "six"}
        assert answer["after"] >= transcript.SIX_S


@pytest.mark.stack
def test_a_ninth_slow_call_does_not_delay_a_stop(host, record_property):
    """Acceptance 2 (row 5): every call is a task of the subset's event loop with no pool bound - with eight calls
    of 3 s in flight a ninth is answered within 100 ms, and the eight end together after about 3 s."""
    async def run():
        import aiohttp
        async with aiohttp.ClientSession() as session:
            link = await transcript.Link.open(session, host.target)
            started = time.monotonic()
            slow = [asyncio.ensure_future(link.call("/transcript/three", {}, id=f"slow-{n}")) for n in range(8)]
            await asyncio.sleep(0.3)
            ninth = await link.call("/transcript/set_bool", {}, id="ninth")
            answers = await asyncio.gather(*slow)
            took = time.monotonic() - started
            await link.close()
            return ninth, answers, took
    ninth, answers, took = asyncio.run(run())
    record_property("ninth_call_s", ninth["after"])
    record_property("eight_calls_s", round(took, 3))
    assert ninth["frame"]["values"] == {"success": True, "message": "fast"}
    assert ninth["after"] < NINTH_CALL_S, ninth
    assert all(a is not None and a["frame"]["values"] == {"success": True, "message": "three"} for a in answers)
    assert took < 2 * transcript.THREE_S, took          # concurrent: eight in series would take 24 s


@pytest.mark.stack
def test_task_status_is_not_replayed(observed):
    """Acceptance 3: ``/task/status`` is VOLATILE: a subscription made 1 s after a tick receives nothing until the
    next tick, which it receives."""
    assert observed["task_status_is_not_replayed"] == {"replayed": 0, "next_tick": "transcript"}


@pytest.mark.stack
def test_a_client_publish_reaches_no_subscriber_and_logs_one_warning(observed, host):
    """Acceptance 4 (row 10): advertise and publish on ``/leader/joint_trajectory`` reach no subscriber on the bus
    (the fixture's own subscription counts 0, where the reference delivered both), no frame comes back, the
    connection lives on; each refused op is logged once per client, as a WARNING (publish was sent twice)."""
    assert observed["client_publish_refused"]["leader_received"] == 0
    assert _reference()["client_publish_refused"]["observation"]["leader_received"] == 2
    refused = [line for line in host.lines if "is refused" in line]
    clients = {re.search(r"\[Client ([0-9a-f-]+)\]", line).group(1) for line in refused}
    assert len(clients) == 1, refused
    ops = [re.search(r"the op '(\w+)' is refused", line).group(1) for line in refused]
    assert sorted(ops) == sorted({"advertise", "publish", "unadvertise", "advertise_service", "unadvertise_service",
                                  "service_response", "fragment", "png", "send_action_goal", "cancel_action_goal",
                                  "advertise_action", "unadvertise_action", "action_feedback", "action_result"})
    assert all(line.startswith("[WARN] [rosbridge_websocket]: ") for line in refused), refused


@pytest.mark.stack
def test_a_compression_is_served_as_none_with_one_warning(observed, host):
    """Row 21 (INTENTIONAL ``rosbridge_compression_is_none``): ``compression: png`` gets plain ``publish`` frames
    and one WARNING for the client."""
    assert observed["compression_png"]["ops"] == ["publish"]
    warned = [line for line in host.lines if "is served as 'none'" in line]
    assert len(warned) == 1 and warned[0].startswith("[WARN] [rosbridge_websocket]: "), warned


@pytest.mark.stack
def test_browser_subscription_counts(observed):
    """R19: ``get_subscription_count`` counts the subset's bus subscription while a browser holds the topic only."""
    assert observed["subscription_count"] == {"counts": [0, 1, 0]}


@pytest.mark.stack
def test_a_wrong_type_is_refused_first_and_received_later_as_in_2_4_2(observed):
    """The type check (conductor's ruling): a wrong-typed FIRST subscription of a topic is refused (logged, nothing
    sent); a wrong-typed one after a right one - by the same client or another - is logged and receives the topic,
    converted with the topic's own type. Both are what the reference answered."""
    first, later = observed["type_conflict_first"], observed["type_conflict_later"]
    assert first == {"wrong": 0, "still": 0, "right": ["latched-2"], "live": ["latched-3"]}
    assert later["holder_wrong_again"] == [{"data": "latched-3"}] and later["other_wrong"] == [{"data": "latched-3"}]
    assert later["holder_live"] == later["other_live"] == ["latched-4"]


async def _raw(port: int, head: bytes, until_blank_line: bool = False) -> bytes:
    """What the server answers ``head`` (``b""``: it closed the connection without a byte, by a FIN or a reset - a
    Windows socket closed with unread input resets)."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(head)
        await writer.drain()
        if until_blank_line:
            return await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
        return await asyncio.wait_for(reader.read(), 10)
    except ConnectionResetError:
        return b""
    finally:
        writer.close()


def _upgrade(path: str, header: str = "") -> bytes:
    return (f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n{header}\r\n").encode()


@pytest.mark.stack
def test_a_request_without_the_internal_secret_is_closed_before_the_upgrade(host):
    """Acceptance 5: a request the HTTP parser reads but that does not carry ``X-EduBotics-Internal`` exactly once
    with the secret - none, another value, the secret with a suffix or cut short, the header twice - is closed with
    no byte answered: no 101, no status line, no ``100 Continue`` for an ``Expect`` and no 417 for an unknown one,
    on every path and method. With the secret the upgrade happens. Each refusal logs one line that names no path."""
    from edubotics_robot import internal_http
    port = int(host.target.bridge_url.split(":")[2].split("/")[0])
    before = len(host.lines)
    secret, header, bridge = host.secret, internal_http.HEADER, internal_http.ROSBRIDGE_PATH
    wrong = f"{header}: {'x' * 43}\r\n"
    refused = (_upgrade(bridge), _upgrade(bridge, wrong), _upgrade(bridge, f"{header}: {secret}x\r\n"),
               _upgrade(bridge, f"{header}: {secret[:-1]}\r\n"), _upgrade(bridge, f"{wrong}{header}: {secret}\r\n"),
               _upgrade(bridge, f"{header}: {secret}\r\n{wrong}"), _upgrade(f"{bridge}?{header}={secret}"),
               b"GET /video/stream?type=ros_compressed&topic=/x HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n",
               _upgrade("/elsewhere"),
               b"GET /rosbridge HTTP/1.1\r\nHost: 127.0.0.1\r\nExpect: 100-continue\r\n\r\n",
               b"GET /video/stream HTTP/1.1\r\nHost: 127.0.0.1\r\nExpect: 100-continue\r\n\r\n",
               b"POST /rosbridge HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 5\r\nExpect: 100-continue\r\n\r\n",
               b"GET /rosbridge HTTP/1.1\r\nHost: 127.0.0.1\r\nExpect: foo\r\n\r\n",
               b"GET /nothing HTTP/1.1\r\nHost: 127.0.0.1\r\nExpect: foo\r\n\r\n",
               b"OPTIONS * HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
    for head in refused:
        assert asyncio.run(_raw(port, head)) == b"", head
    right = f"{internal_http.HEADER}: {host.secret}\r\nSec-WebSocket-Extensions: permessage-deflate\r\n"
    upgraded = asyncio.run(_raw(port, _upgrade(internal_http.ROSBRIDGE_PATH, right), True))
    assert upgraded.startswith(b"HTTP/1.1 101 Switching Protocols\r\n")
    assert b"sec-websocket-extensions" not in upgraded.lower()      # no deflate: rosbridge's use_compression off
    time.sleep(0.2)
    closed = [line for line in host.lines[before:] if "without the internal secret" in line]
    assert len(closed) == len(refused) and not any("/" in line.split("]: ", 1)[1] for line in closed), closed


@pytest.mark.stack
def test_a_request_the_parser_refuses_leaves_no_request_text_in_the_log(host):
    """aiohttp's parser answers a malformed or overlong head 400 before any route or check runs (the one answer a
    request without the secret can get); the tier logs one line naming the refusal's kind and never a byte of the
    request - neither the secret of a broken secret line nor a session cookie of an overlong line - and no
    traceback."""
    port = int(host.target.bridge_url.split(":")[2].split("/")[0])
    secret = host.secret
    heads = (f"GET /rosbridge HTTP/1.1\r\nHost: x\r\nX-EduBotics-Internal: {secret}\x01\r\n\r\n".encode(),
             (f"GET /rosbridge HTTP/1.1\r\nHost: x\r\nX-EduBotics-Internal: {secret}" + "b" * 9000
              + "\r\n\r\n").encode(),
             ("GET /rosbridge HTTP/1.1\r\nHost: x\r\nCookie: edubotics_host_session=SESSIONVALUE" + "a" * 9000
              + "\r\n\r\n").encode(),
             b"GARBAGE\r\n\r\n", b"GET /rosbridge HTTP/9.9\r\nHost: x\r\n\r\n", b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n")
    before = len(host.lines)
    for head in heads:
        answer = asyncio.run(_raw(port, head))
        assert answer == b"" or answer.startswith((b"HTTP/1.0 400 ", b"HTTP/1.1 400 ")), (head[:40], answer[:80])
    time.sleep(0.3)
    logged = host.lines[before:]
    assert not any(secret in line or "SESSIONVALUE" in line or "Traceback" in line
                   or "Error handling request" in line for line in logged), logged
    assert len([line for line in logged if "the HTTP parser refused" in line]) == len(heads), logged


@pytest.mark.stack
def test_a_topic_name_rcl_refuses_subscribes_nothing_and_logs_one_line(observed, host):
    """MINOR-5: ``""``, ``" "``, ``"/a b"``, a trailing ``/``, ``//`` and a ``~`` name (``topic_names``) deliver
    nothing, as from the reference, and each logs one line; the client holds no topic for one."""
    from edubotics_robot import rosbridge
    assert observed["topic_names"]["invalid"] == [] and observed["topic_names"]["alive"]
    refused = [line for line in host.lines
               if line.startswith("[ERROR] [rosbridge_websocket]: ") and "subscribe: " in line
               and ("name is invalid" in line or "is not served by the EduBotics runtime" in line)]
    assert len(refused) == 6, refused

    async def run():
        client = rosbridge._Client(rosbridge.RosbridgeSubset(lambda: None), None, None, None)
        for name in ("", " ", "/a b", "/t/", "//t", "~/x"):
            client.incoming(json.dumps({"op": "subscribe", "topic": name, "type": "std_msgs/msg/String"}))
        return dict(client.topics)
    assert asyncio.run(run()) == {}


@pytest.mark.stack
def test_a_closed_connection_leaves_no_topic_and_no_pending_call(host):
    """A client that goes frees what it held within 1 s: its topics (the bus subscriptions with them) and its
    pending calls (``internals`` counts every live call task of the subset; the reading itself is one)."""
    async def run():
        import aiohttp
        async with aiohttp.ClientSession() as session:
            case = transcript.Case(session, host.target)
            link = await case.link()
            await link.send({"op": "subscribe", "topic": transcript.FAST, "type": "std_msgs/msg/String", "id": "f"})
            await link.send({"op": "subscribe", "topic": transcript.LATCHED, "type": "std_msgs/msg/String"})
            await link.send({"op": "call_service", "service": "/transcript/six", "id": "pending"})
            await asyncio.sleep(0.3)
            held = await case.do("internals")
            await link.ws.close()
            await asyncio.sleep(CLOSED_WITHIN_S)
            after = await case.do("internals")
            probe = await case.do("probe")
            await case.close()
            return held, after, probe
    held, after, probe = asyncio.run(run())
    assert held["topics"] == [transcript.FAST, transcript.LATCHED] and held["clients"] == 2
    assert held["calls"] == 2                     # the six-second call and the reading's own /transcript/do
    assert after == {"clients": 1, "streams": 0, "topics": [], "calls": 1}      # only the reading's own call
    assert probe["fast_subscriptions"] == 0 and probe["latched_subscriptions"] == 0


@pytest.mark.stack
def test_before_the_context_and_after_it_both_endpoints_answer_503():
    from aiohttp import ClientSession
    from edubotics_robot import internal_http

    secret = "s" * 43
    server = internal_http.InternalServer(secret, bus_of=lambda: None)
    port = server.start()

    async def run():
        async with ClientSession(headers={internal_http.HEADER: secret}) as session:
            base = f"http://127.0.0.1:{port}"
            async with session.get(base + internal_http.ROSBRIDGE_PATH) as bridge:
                bridge_status = bridge.status
            async with session.get(base + internal_http.STREAM_PATH + "?type=ros_compressed&topic=/x") as stream:
                return bridge_status, stream.status
    try:
        assert asyncio.run(run()) == (503, 503)
    finally:
        server.stop()


@pytest.mark.stack
def test_the_stop_closes_every_client_and_ends_every_stream(record_property):
    """``InternalServer.stop``: a WebSocket client reads the close 1001, a stream client the end of its response,
    within ``STOP_S``."""
    from aiohttp import ClientSession, WSMsgType
    from edubotics_robot import internal_http

    secret, bus = "s" * 43, _bus()
    server = internal_http.InternalServer(secret, bus_of=lambda: bus)
    port = server.start()

    async def run():
        async with ClientSession(headers={internal_http.HEADER: secret}) as session:
            base = f"http://127.0.0.1:{port}"
            ws = await session.ws_connect(base + internal_http.ROSBRIDGE_PATH)
            stream = await session.get(base + internal_http.STREAM_PATH + "?type=ros_compressed&topic=/x")
            await stream.content.readexactly(len(b"--boundarydonotcross\r\n"))
            started = time.monotonic()
            stopping = asyncio.get_running_loop().run_in_executor(None, server.stop)
            message = await asyncio.wait_for(ws.receive(), internal_http.STOP_S)
            rest = await asyncio.wait_for(stream.content.read(), internal_http.STOP_S)
            await stopping
            return message, rest, time.monotonic() - started
    message, rest, took = asyncio.run(run())
    record_property("stop_s", round(took, 3))
    assert message.type == WSMsgType.CLOSE and message.data == 1001
    assert rest == b"" and took < internal_http.STOP_S


@pytest.mark.stack
def test_a_frame_never_holds_a_bare_nan_or_infinity():
    """Row 17: ``null`` everywhere, also in a fixed-size float array (2.4.2 writes bare ``NaN`` there, which
    ``JSON.parse`` refuses)."""
    import math
    from edubotics_idl import convert
    from edubotics_idl.build import REGISTRY
    from edubotics_robot import rosbridge

    odometry = REGISTRY.resolve("nav_msgs/Odometry")()
    odometry.pose.covariance[0] = math.nan
    odometry.pose.covariance[1] = math.inf
    odometry.pose.pose.position.x = -math.inf
    text = rosbridge.dumps({"op": "publish", "topic": "/o", "msg": convert.extract_values(odometry)})
    assert "NaN" not in text and "Infinity" not in text
    values = json.loads(text)["msg"]["pose"]
    assert values["covariance"][:3] == [None, None, 0.0] and values["pose"]["position"]["x"] is None
    assert rosbridge.dumps({"a": [1.5, "ü/"]}) == '{"a":[1.5,"\\u00fc/"]}'


@pytest.mark.stack
def test_both_type_spellings_load_one_class():
    from edubotics_robot import rosbridge

    one = rosbridge.message_class("sensor_msgs/msg/CompressedImage")
    assert rosbridge.message_class("sensor_msgs/CompressedImage") is one
    assert rosbridge.message_class("/sensor_msgs//msg/CompressedImage/") is one
    for wrong in ("std_srvs/srv/SetBool", "a/b/c/d", "CompressedImage"):
        with pytest.raises(ValueError):
            rosbridge.message_class(wrong)


def roslib_missing():
    """Why the roslib check cannot run here, or ``None``."""
    if shutil.which("node") is None:
        return "node is not on the PATH"
    if not (APP_ROSLIB / "package.json").is_file():
        return ("the app's node_modules is not installed (cd physical_ai_tools/physical_ai_manager && npm ci "
                "--ignore-scripts)")
    return None


def absent(why: str):
    """Skip the roslib check, or fail it where ``EDUBOTICS_REQUIRE_ROSLIB=1`` says it must run (the proof's Linux
    leg)."""
    if os.environ.get("EDUBOTICS_REQUIRE_ROSLIB") == "1":
        pytest.fail(f"the roslib check must run (EDUBOTICS_REQUIRE_ROSLIB=1), but {why}")
    pytest.skip(f"{why}: the roslib check runs where the app's roslib is installed")


@pytest.mark.depsfree
def test_a_required_roslib_check_fails_instead_of_skipping(monkeypatch):
    for value, outcome in (("1", pytest.fail.Exception), ("", pytest.skip.Exception), ("0", pytest.skip.Exception),
                           ("true", pytest.skip.Exception)):
        monkeypatch.setenv("EDUBOTICS_REQUIRE_ROSLIB", value)
        try:                                        # a skip that escaped would skip this test, never fail it
            absent("node is not on the PATH")
            raised = None
        except BaseException as error:              # noqa: BLE001 - pytest's outcomes are BaseExceptions
            raised = error
        assert type(raised) is outcome and "node is not on the PATH" in str(raised), (value, raised)


@pytest.mark.stack
def test_roslib_1_4_1_subscribes_calls_and_unsubscribes(host, record_property):
    """The roslib check: ``node native/tests/js/roslib_client.mjs`` - the app's own roslib 1.4.1 from its
    ``node_modules``, through a relay that adds the internal header as the station does."""
    missing = roslib_missing()
    if missing:
        absent(missing)
    port = int(host.target.bridge_url.split(":")[2].split("/")[0])
    started = time.monotonic()
    result = subprocess.run(["node", str(ROSLIB_CHECK), str(port), host.secret], capture_output=True, text=True,
                            timeout=NODE_TIMEOUT_S, stdin=subprocess.DEVNULL)
    record_property("roslib_check_s", round(time.monotonic() - started, 3))
    assert result.returncode == 0, result.stdout + result.stderr
    out = json.loads(result.stdout.strip().splitlines()[-1])
    assert out["ok"] is True and out["roslib"] == "1.4.1", out


@pytest.mark.stack
@pytest.mark.skipif(os.environ.get("EDUBOTICS_REFERENCE_CHECK") != "1",
                    reason="the reference re-check runs only with EDUBOTICS_REFERENCE_CHECK=1 (Appendix 1 A6)")
def test_the_reference_still_answers_the_transcript(tmp_path):
    """The recorded transcript is still what the pinned reference image answers: every case recorded again, its
    properties equal to the checked-in fixture's, the image and the ROS packages the same."""
    image = transcript.reference_image()
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True, check=False).returncode != 0:
        subprocess.run(["docker", "pull", "--platform", "linux/amd64", image], check=True, timeout=PULL_TIMEOUT_S)
    transcript.record(tmp_path, list(transcript.CASES), require_clean=False)
    recorded, drift = _reference(), []
    for case in sorted(transcript.CASES):
        fresh = json.loads((tmp_path / f"{case}.json").read_text(encoding="utf-8"))
        old = recorded[case]
        if fresh["image"]["id"] != old["image"]["id"] or fresh["ros_packages"] != old["ros_packages"]:
            drift.append(f"{case}: image or packages changed")
        if transcript.properties(case, fresh["observation"]) != transcript.properties(case, old["observation"]):
            drift.append(f"{case}: {transcript.properties(case, fresh['observation'])}")
    assert not drift, "\n".join(drift)


@pytest.mark.stack
def test_a_client_that_reads_nothing_is_closed_once_its_backlog_passes_the_bound(monkeypatch):
    """A client that stops reading: what waits for it is counted, and past ``SEND_BACKLOG_BYTES`` the connection is
    closed with 1013 without waiting for a drain, its frames dropped and its connection aborted after the close, so
    the robot tier's memory never holds an unbounded queue (rosbridge's tornado buffers without a bound)."""
    from edubotics_robot import rosbridge

    monkeypatch.setattr(rosbridge, "SEND_BACKLOG_BYTES", 1000)
    events = []

    class StuckSocket:
        async def close(self, code, drain=True):
            events.append(("close", code, drain))

    class Transport:
        def abort(self):
            events.append(("abort",))

    async def run():
        client = rosbridge._Client(rosbridge.RosbridgeSubset(lambda: None), None, StuckSocket(), Transport())
        client.topics["/t"] = rosbridge._ClientTopic(client, "/t")
        frame = {"op": "publish", "topic": "/t", "msg": {"data": "x" * 100}}
        sent = 0
        for _ in range(1000):                       # far past the bound: a client never closed fails, never hangs
            if client._closing:
                break
            client.send(frame)
            sent += 1
        held = dict(client.topics)                  # before the close task ran: the topic went at once
        await client._closed
        return sent, client._backlog, len(client._outbox), held
    sent, backlog, waiting, held = asyncio.run(run())
    assert held == {}
    frame_bytes = len(rosbridge.dumps({"op": "publish", "topic": "/t", "msg": {"data": "x" * 100}}))
    assert events == [("close", rosbridge.CLOSE_BACKLOG, False), ("abort",)]
    assert sent == 1000 // frame_bytes + 1 and backlog == 0 and waiting == 0


@pytest.mark.stack
def test_a_close_that_hangs_is_bounded_and_aborted_also_at_the_stop(monkeypatch):
    """A close frame can wait for a drain that never comes (the writer paused by a client that reads nothing, the
    frame crossing aiohttp's output limit), outside aiohttp's own close timeout: a client's close and the server's
    ``close_all`` end after ``CLOSE_S`` and abort the connection."""
    from edubotics_robot import rosbridge

    monkeypatch.setattr(rosbridge, "CLOSE_S", 0.2)
    aborted = []

    class HangingSocket:
        async def close(self, code, drain=True):
            await asyncio.Event().wait()

    class Transport:
        def abort(self):
            aborted.append(True)

    async def run():
        subset = rosbridge.RosbridgeSubset(lambda: None)
        alone = rosbridge._Client(subset, None, HangingSocket(), Transport())
        await asyncio.wait_for(alone.close(rosbridge.CLOSE_BACKLOG), 5)
        subset.clients.add(rosbridge._Client(subset, None, HangingSocket(), Transport()))
        await asyncio.wait_for(subset.close_all(), 5)
    asyncio.run(run())
    assert aborted == [True, True]


def _masked_text_frame(text: str) -> bytes:
    """One client WebSocket text frame (RFC 6455 5.2: a client masks its payload)."""
    payload, mask = text.encode("utf-8"), os.urandom(4)
    size = len(payload)
    head = bytes([0x81]) + (bytes([0x80 | size]) if size < 126 else bytes([0x80 | 126]) + size.to_bytes(2, "big"))
    return head + mask + bytes(byte ^ mask[n % 4] for n, byte in enumerate(payload))


async def _reset(writer) -> None:
    """Close a connection with a reset, as a crashed or killed browser tab does (``SO_LINGER`` 0)."""
    writer.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    writer.transport.abort()


@pytest.mark.stack
def test_a_client_that_vanishes_while_frames_flow_leaves_no_trace(host):
    """A WebSocket client and a stream client whose connections are reset while frames flow to them (a killed tab):
    the tier frees both and writes no traceback, no aiohttp 'Error handling request', no unretrieved task
    exception into its log."""
    from edubotics_robot import internal_http
    port = int(host.target.bridge_url.split(":")[2].split("/")[0])
    secret = f"{internal_http.HEADER}: {host.secret}\r\n"

    async def run():
        import aiohttp
        async with aiohttp.ClientSession() as session:
            case = transcript.Case(session, host.target)
            bridge_reader, bridge = await asyncio.open_connection("127.0.0.1", port)
            bridge.write(_upgrade(internal_http.ROSBRIDGE_PATH, secret))
            await bridge_reader.readuntil(b"\r\n\r\n")
            bridge.write(_masked_text_frame(json.dumps({"op": "subscribe", "topic": transcript.FAST,
                                                        "type": "std_msgs/msg/String"})))
            stream_reader, stream = await asyncio.open_connection("127.0.0.1", port)
            stream.write(f"GET {internal_http.STREAM_PATH}?type=ros_compressed&topic={transcript.SCENE} HTTP/1.1\r\n"
                         f"Host: 127.0.0.1\r\n{secret}\r\n".encode())
            await stream_reader.readuntil(b"\r\n\r\n")
            await case.do("fast", rate=100.0, count=200)
            await case.do("frames", topic=transcript.SCENE, rate=30.0, count=60)
            await asyncio.sleep(0.5)
            await _reset(bridge)
            await _reset(stream)
            await asyncio.sleep(2.5)                  # the publishers go on for 2 s after the resets
            held = await case.do("internals")
            await case.close()
            return held
    before = len(host.lines)
    held = asyncio.run(run())
    time.sleep(0.5)
    noise = [line for line in host.lines[before:]
             if any(mark in line for mark in ("Traceback", "Error handling request", "never retrieved", "Exception"))]
    assert not noise, "\n".join(host.lines[before:])
    assert held["streams"] == 0 and held["clients"] == 1 and transcript.FAST not in held["topics"]


class _Frames:
    """Stands in for a client: what ``_ClientTopic`` publishes, in order."""

    def __init__(self):
        self.sent = []

    def subscribe_on_bus(self, topic, callback, type_string):
        pass

    def send(self, frame):
        self.sent.append(frame["msg"]["n"])


class _Message:
    def __init__(self, n):
        self.n = n

    def values(self):
        return {"n": self.n}


@pytest.mark.stack
def test_the_ids_of_one_topic_merge_at_the_minimum_throttle_and_the_minimum_queue():
    """Rows 7-9 and 23: one client's ids on a topic are ONE stream at the smallest ``throttle_rate`` and the smallest
    ``queue_length``. Queues of 5 and 2 keep the newest 2 of a burst (the first of them at once, the next after the
    throttle); throttles of 1000 and 100 ms pass a second message 150 ms after the first."""
    from edubotics_robot import rosbridge

    async def run():
        queued, throttled = _Frames(), _Frames()
        topic = rosbridge._ClientTopic(queued, "/q")
        topic.subscribe("a", None, 1000, 5, "none")
        topic.subscribe("b", None, 1000, 2, "none")
        for n in range(10):
            topic.on_message(_Message(n))
        await asyncio.sleep(0.05)
        topic.finish()
        other = rosbridge._ClientTopic(throttled, "/t")
        other.subscribe("a", None, 1000, 0, "none")
        other.subscribe("b", None, 100, 0, "none")
        other.on_message(_Message(1))
        await asyncio.sleep(0.15)
        other.on_message(_Message(2))
        other.finish()
        return queued.sent, throttled.sent
    assert asyncio.run(run()) == ([8], [1, 2])


@pytest.mark.stack
def test_a_client_that_never_reads_is_dropped_and_frees_its_topic_at_once(host, record_property):
    """A real client that subscribes the latched 1.2 MB topic and then reads nothing: once more than
    ``SEND_BACKLOG_BYTES`` wait for it, its topic is freed at once, the close is bounded and its connection
    aborted, so it is gone from the subset within ``DROPPED_WITHIN_S`` and its socket reaches its end."""
    from edubotics_robot import internal_http, rosbridge
    port = int(host.target.bridge_url.split(":")[2].split("/")[0])
    sock = socket.create_connection(("127.0.0.1", port))
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    sock.sendall(_upgrade(internal_http.ROSBRIDGE_PATH, f"{internal_http.HEADER}: {host.secret}\r\n"))
    head = b""
    while b"\r\n\r\n" not in head:
        head += sock.recv(1)
    sock.sendall(_masked_text_frame(json.dumps({"op": "subscribe", "topic": transcript.LARGE,
                                                "type": "std_msgs/msg/String"})))
    publishes = rosbridge.SEND_BACKLOG_BYTES // transcript.LARGE_CHARS + 10

    async def run():
        import aiohttp
        async with aiohttp.ClientSession() as session:
            case = transcript.Case(session, host.target)
            for _ in range(publishes):
                await case.do("large")
            started = time.monotonic()
            while True:
                held = await case.do("internals")
                if held["clients"] == 1 and transcript.LARGE not in held["topics"]:
                    break
                if time.monotonic() - started > DROPPED_WITHIN_S:
                    break
                await asyncio.sleep(0.05)
            took = time.monotonic() - started
            await case.close()
            return held, took
    try:
        held, took = asyncio.run(run())
        record_property("dropped_after_s", round(took, 3))
        assert held["clients"] == 1 and transcript.LARGE not in held["topics"], held
        sock.settimeout(SOCKET_END_S)
        ended = False
        try:
            while sock.recv(1 << 20):
                pass
            ended = True
        except ConnectionResetError:
            ended = True
        except socket.timeout:
            pass
        assert ended, "the dropped client's socket never reached its end"
    finally:
        sock.close()
    assert any("bytes wait for this client" in line for line in host.lines)


@pytest.mark.stack
def test_the_subset_host_wrote_no_traceback(observed, host):
    """Every case and test against the subset host before this one (it runs last) - a message nested 100 000 deep
    (``malformed_frame``: counted as malformed, as 2.4.2 drops it without a word), the parser's refusals, a client
    dropped past its backlog - left no traceback and no aiohttp error in the tier's log."""
    noise = [line for line in host.lines
             if any(mark in line for mark in ("Traceback", "RecursionError", "Error handling request"))]
    assert not noise, noise
