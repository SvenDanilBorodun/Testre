# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The rosbridge transcript: one client, two servers (spec C, C4-06; Appendix 1 A5, A6, R15).

    python rosbridge_transcript.py --record [--out DIR] [CASE ...]   record the reference (Docker, the A6 image)
    python3 rosbridge_transcript.py --serve reference                inside the image: the fixture node
    python -X utf8 -I rosbridge_transcript.py --serve subset         the subset host (stdin: the internal secret)

The REFERENCE is real rosbridge 2.4.2 and web_video_server 2.1.1 in the image ``REFERENCE_IMAGE`` names (local,
never pulled here), started as the bringup launch starts them (rosbridge with no parameter, web_video_server on
``0.0.0.0:8080``), beside this file's FIXTURE node under real rclpy 7.1.4; the container publishes both ports on
``127.0.0.1`` only. The SUBSET HOST is the same fixture node under the compatibility runtime with the robot tier's
internal HTTP server (``edubotics_robot.internal_http``: the rosbridge subset and the MJPEG source) in one process;
it reads the internal secret as its first stdin line, prints ``READY <port>`` and stops at the end of its stdin.

Every case (``CASES``) runs through ONE client (aiohttp) against a ``Target`` and answers an observation: the frames
it received with their times, the fixture's probes, the HTTP answers of the stream. ``properties(case,
observation)`` reduces it to what the comparison may assert (Appendix 1 A4: never an interleaving or a time below
its class); ``test_rosbridge_subset.py`` holds the subset's properties to the recorded reference's, and a case whose
properties differ must name its entry of ``native/tests/characterisation/INTENTIONAL.py`` (``INTENTIONAL_CASES``).
The fixture node imports only ``rclpy`` and message names, so it runs unchanged on both sides; the client never
publishes or advertises on the bus (the subset refuses that, row 10), so every action of the fixture goes through
its service ``/transcript/do``. Into ``fixtures/rosbridge_reference/`` the recorder writes only from committed code
(the tree may differ from its commit in ``native/tests/fixtures/`` alone); ``--out`` skips that check.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
from pathlib import Path
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
FIXTURES = REPO / "native" / "tests" / "fixtures" / "rosbridge_reference"
REFERENCE_IMAGE_FILE = HERE / "REFERENCE_IMAGE"
ROS_PACKAGES = ("ros-jazzy-rosbridge-server", "ros-jazzy-rosbridge-library", "ros-jazzy-web-video-server",
                "ros-jazzy-rclpy", "ros-jazzy-rcl")
READY_MARK = "READY "

FIXTURE_NODE = "rosbridge_transcript_fixture"
DO = "/transcript/do"
LATCHED = "/transcript/latched"
LATE = "/transcript/late"            # latched, its publisher made after a page subscribed (as home_glide_state's)
FAST = "/transcript/fast"
IMAGE = "/transcript/image"
CAMERA = "/transcript/cam"
SCENE = "/scene/image_raw"                       # the product's camera topic (React's stream URLs, acceptance 6)
PREVIEW = "/edubotics/calibration_preview"       # the calibration preview, RELIABLE depth 1 since 2.41.7
BEST_EFFORT_CAMERA = "/transcript/becam"         # a camera published BEST_EFFORT, which a stream never matches
LARGE = "/transcript/large"
JOINTS = "/transcript/joints"
LEADER = "/leader/joint_trajectory"
TASK_STATUS = "/task/status"
CLIENT_ONLY = "/transcript/client_only"
LARGE_CHARS = 1_200_000            # row 18: above rosbridge's max_message_size 1 000 000
SLOW_S, SIX_S, THREE_S = 1.5, 6.0, 3.0

# How long the client waits (the reference runs emulated on an arm64 workstation, so its timings are an
# emulator's): a frame that should come gets ANSWER_S, a silence is judged over QUIET_S.
ANSWER_S = 20.0
QUIET_S = 1.0
# A stream request whose status line has not come after HEADERS_S is observed as unanswered (web_video_server
# 2.1.1 sends nothing for a `mjpeg` stream of a topic without raw images).
HEADERS_S = 5.0
# Starting the container, rosbridge, web_video_server and the fixture under emulation: 8-12 s on a workstation.
START_S = 120.0
STOP_WAIT_S = 30.0       # the subset host's own stop is bounded by internal_http.STOP_S (10 s)


# --- the fixture node (both sides) ---------------------------------------------------------------------------------

def jpeg_like(index: int) -> bytes:
    """A distinct frame per index, framed like a JPEG (SOI ... EOI); the stream passes bytes through, never decodes."""
    return b"\xff\xd8" + bytes([index % 256]) * (200 + index) + b"\xff\xd9"


class Fixture:
    """The fixture node: the services, topics and probes the cases use, built from ``rclpy`` names only."""

    def __init__(self) -> None:
        from rclpy.callback_groups import ReentrantCallbackGroup
        from rclpy.node import Node
        from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
        from physical_ai_interfaces.msg import TaskStatus
        from physical_ai_interfaces.srv import DatenCommand, SendCommand, WorkshopJog
        from sensor_msgs.msg import CompressedImage, JointState
        from std_msgs.msg import String
        from std_srvs.srv import SetBool
        from trajectory_msgs.msg import JointTrajectory

        self.types = {"String": String, "CompressedImage": CompressedImage, "JointState": JointState,
                      "TaskStatus": TaskStatus}
        node = self.node = Node(FIXTURE_NODE)
        group = ReentrantCallbackGroup()
        reliable = ReliabilityPolicy.RELIABLE
        self.latched = node.create_publisher(String, LATCHED, QoSProfile(
            depth=1, reliability=reliable, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        self.fast = node.create_publisher(String, FAST, 10)
        self.image = node.create_publisher(CompressedImage, IMAGE, 10)
        self.cameras = {topic: node.create_publisher(CompressedImage, topic + "/compressed", QoSProfile(
            depth=depth, reliability=reliability)) for topic, depth, reliability in (
                (CAMERA, 5, reliable), (SCENE, 5, reliable), (PREVIEW, 1, reliable),
                (BEST_EFFORT_CAMERA, 5, ReliabilityPolicy.BEST_EFFORT))}
        self.camera = self.cameras[CAMERA]
        # Latched and reliable: rosbridge's subscription is then RELIABLE too (a 1.2 MB sample to its default
        # BEST_EFFORT one was lost in the reference, a transport loss and no rule of rosbridge's).
        self.large = node.create_publisher(String, LARGE, QoSProfile(
            depth=1, reliability=reliable, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        self.joints = node.create_publisher(JointState, JOINTS, 10)
        self.status = node.create_publisher(TaskStatus, TASK_STATUS, 10)
        self.leader_received = 0
        node.create_subscription(JointTrajectory, LEADER, self._on_leader, 10, callback_group=group)
        self.client_only = node.create_client(SetBool, CLIENT_ONLY)
        for name, delay, message in (("/transcript/set_bool", 0.0, "fast"), ("/transcript/slow", SLOW_S, "slow"),
                                     ("/transcript/six", SIX_S, "six"), ("/transcript/three", THREE_S, "three")):
            node.create_service(SetBool, name, self._set_bool(delay, message), callback_group=group)
        node.create_service(SendCommand, "/transcript/command", self._command, callback_group=group)
        node.create_service(WorkshopJog, "/transcript/jog", self._jog, callback_group=group)
        node.create_service(WorkshopJog, "/transcript/nan", self._nan, callback_group=group)
        node.create_service(DatenCommand, DO, self._do, callback_group=group)
        self.late = None
        self.extra = {}                       # action -> callable(args) -> dict (the subset host's internals)
        self.publish_latched("latched-1")

    def _on_leader(self, message) -> None:
        self.leader_received += 1

    @staticmethod
    def _set_bool(delay: float, message: str):
        def handle(request, response):
            if delay:
                time.sleep(delay)
            response.success = not request.data
            response.message = message
            return response
        return handle

    @staticmethod
    def _command(request, response):
        info = request.task_info
        response.success = bool(info.private_mode)
        response.message = json.dumps({"command": request.command, "fps": info.fps, "task_name": info.task_name,
                                       "tags": list(info.tags), "push_to_hub": info.push_to_hub})
        return response

    @staticmethod
    def _jog(request, response):
        response.success = True
        response.message = json.dumps({"mode": request.mode, "index": request.index,
                                       "delta": round(float(request.delta), 3), "type_of_delta": "float"})
        return response

    @staticmethod
    def _nan(request, response):
        response.success = True
        response.joints = [math.nan, math.inf, -math.inf, 1.5]
        response.world_x = math.nan
        response.world_y = math.inf
        response.world_z = 2.0
        response.message = "nan"
        return response

    def publish_latched(self, data: str) -> None:
        self.latched.publish(self.types["String"](data=data))

    def _image(self, index: int):
        message = self.types["CompressedImage"]()
        message.header.stamp.sec = 12 + index
        message.header.stamp.nanosec = 34
        message.header.frame_id = "transcript"
        message.format = "jpeg"
        message.data = jpeg_like(index)
        return message

    def _paced(self, rate: float, count: int, publish) -> None:
        def run():
            start = time.monotonic()
            for index in range(count):
                delay = start + index / rate - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                publish(index)
        threading.Thread(target=run, daemon=True, name="transcript-paced").start()

    def _do(self, request, response):
        try:
            args = json.loads(request.args_json or "{}")
            response.result_json = json.dumps(self.do(request.action, args))
            response.success = True
        except Exception as error:   # noqa: BLE001 - the case sees what failed
            response.success = False
            response.message = f"{type(error).__name__}: {error}"
        return response

    def do(self, action: str, args: dict) -> dict:
        if action in self.extra:
            return self.extra[action](args)
        if action == "probe":
            return {"leader_received": self.leader_received,
                    "fast_subscriptions": self.fast.get_subscription_count(),
                    "latched_subscriptions": self.latched.get_subscription_count(),
                    "camera_subscriptions": {topic: publisher.get_subscription_count()
                                             for topic, publisher in self.cameras.items()}}
        if action == "latched":
            self.publish_latched(args["data"])
        elif action == "fast":
            string = self.types["String"]
            self._paced(args["rate"], args["count"], lambda i: self.fast.publish(string(data=str(i))))
        elif action == "burst":
            string = self.types["String"]
            for index in range(args["count"]):
                self.fast.publish(string(data=str(index)))
        elif action == "image":
            self._paced(args.get("rate", 10.0), args["count"], lambda i: self.image.publish(self._image(i)))
        elif action == "frames":
            camera = self.cameras[args.get("topic", CAMERA)]
            self._paced(args["rate"], args["count"], lambda i: camera.publish(self._image(i)))
        elif action == "large":
            self.large.publish(self.types["String"](data="x" * LARGE_CHARS))
        elif action == "joints":
            joints = self.types["JointState"](name=["a", "b", "c"], position=[math.nan, math.inf, 0.25])
            joints.header.stamp.sec = 7
            self.joints.publish(joints)
        elif action == "late_publisher":
            from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
            self.late = self.node.create_publisher(self.types["String"], LATE, QoSProfile(
                depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        elif action == "late":
            self.late.publish(self.types["String"](data=args["data"]))
        elif action == "status":
            status = self.types["TaskStatus"]()
            status.robot_type = "transcript"
            self.status.publish(status)
        else:
            raise ValueError(f"unknown action {action!r}")
        return {}


def serve_reference() -> None:
    """Inside the image: the fixture under real rclpy until SIGTERM (rosbridge and web_video_server run beside)."""
    import rclpy
    from rclpy.executors import MultiThreadedExecutor

    rclpy.init()
    fixture = Fixture()
    executor = MultiThreadedExecutor(num_threads=16)
    executor.add_node(fixture.node)
    print(READY_MARK + "fixture", flush=True)
    try:
        executor.spin()
    except BaseException:   # noqa: BLE001 - SIGTERM ends the container
        pass


def _engine_paths() -> list[str]:
    spec_path = REPO / "native" / "protocol" / "reference_paths.py"
    import importlib.util
    spec = importlib.util.spec_from_file_location("reference_paths", spec_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return [str(REPO / "native" / "engine" / "compat_ros"), str(REPO / "native" / "engine"),
            str(Path(module.abspath(module.SERVER_PACKAGE_PARENT)))]


def serve_subset() -> None:
    """The subset host (module docstring); its own import path, set here (``-I`` ignores PYTHONPATH)."""
    for stream in (sys.stdout, sys.stderr):     # Windows' line ends on every platform (native-engine.md)
        stream.reconfigure(newline="\r\n")
    sys.path[:0] = _engine_paths()
    from edubotics_robot import internal_http
    secret = internal_http.read_secret(sys.stdin.buffer)
    import rclpy
    from rclpy.executors import MultiThreadedExecutor

    rclpy.init(args=[])
    fixture = Fixture()
    executor = MultiThreadedExecutor(num_threads=16)
    executor.add_node(fixture.node)
    spinner = threading.Thread(target=executor.spin, daemon=True, name="transcript-spin")
    spinner.start()
    server = internal_http.InternalServer(secret)

    def internals(args: dict) -> dict:
        """What the subset holds now, read on its own event loop: its clients, streams and bus topics, and its
        pending service calls (every live ``_Client._call`` task, whoever's client it was)."""
        import asyncio

        async def read():
            calls = [task for task in asyncio.all_tasks()
                     if getattr(task.get_coro(), "__qualname__", "") == "_Client._call"]
            return {"clients": len(server.rosbridge.clients), "streams": len(server.mjpeg.streams),
                    "topics": sorted(server.rosbridge.manager.topics), "calls": len(calls)}
        return asyncio.run_coroutine_threadsafe(read(), server.loop).result(10)
    fixture.extra["internals"] = internals
    port = server.start()
    print(READY_MARK + str(port), flush=True)
    sys.stdin.buffer.read()                     # the end of stdin is the stop
    server.stop()
    rclpy.try_shutdown()
    spinner.join(10)


# --- the client ------------------------------------------------------------------------------------------------------

class Target:
    """Where a case connects: the reference's ports, or the subset host's internal port with the secret."""

    def __init__(self, name: str, bridge_url: str, stream_url: str, headers: dict) -> None:
        self.name = name
        self.bridge_url = bridge_url
        self.stream_url = stream_url
        self.headers = headers

    @classmethod
    def reference(cls, bridge_port: int, stream_port: int) -> "Target":
        return cls("reference", f"http://127.0.0.1:{bridge_port}/", f"http://127.0.0.1:{stream_port}/stream", {})

    @classmethod
    def subset(cls, port: int, secret: str) -> "Target":
        from edubotics_robot import internal_http
        base = f"http://127.0.0.1:{port}"
        return cls("subset", base + internal_http.ROSBRIDGE_PATH, base + internal_http.STREAM_PATH,
                   {internal_http.HEADER: secret})


class SubsetHost:
    """The subset host as a child of the test process (module docstring): ``target`` once it is ready, its log
    lines (stdout and stderr, without their ends) in ``lines``; leaving ends its stdin and waits for it."""

    def __init__(self, python: str = sys.executable) -> None:
        self._python = python
        self.lines: list[str] = []
        self.child = None
        self.target = None

    def __enter__(self) -> "SubsetHost":
        import queue
        import secrets
        self.secret = secrets.token_urlsafe(32)
        self.child = subprocess.Popen([self._python, "-X", "utf8", "-I", str(Path(__file__)), "--serve", "subset"],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.child.stdin.write(self.secret.encode("ascii") + b"\n")
        self.child.stdin.flush()
        ready: queue.Queue = queue.Queue()
        for stream in (self.child.stdout, self.child.stderr):
            threading.Thread(target=self._pump, args=(stream, ready), daemon=True, name="subset-host-pump").start()
        try:
            port = ready.get(timeout=START_S)
        except queue.Empty:
            self.__exit__(None, None, None)
            raise RuntimeError("the subset host never got ready:\n" + "\n".join(self.lines[-40:])) from None
        self.target = Target.subset(port, self.secret)
        return self

    def _pump(self, stream, ready) -> None:
        for raw in stream:
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            self.lines.append(line)
            if line.startswith(READY_MARK):
                ready.put(int(line[len(READY_MARK):]))

    def __exit__(self, *exc) -> None:
        if self.child is None:
            return
        try:
            self.child.stdin.close()
        except OSError:
            pass
        try:
            self.child.wait(STOP_WAIT_S)
        except subprocess.TimeoutExpired:
            self.child.kill()
            self.child.wait(STOP_WAIT_S)


class Link:
    """One WebSocket client: every frame it received, with the seconds since the link opened."""

    def __init__(self, session, ws) -> None:
        import asyncio
        self.session = session
        self.ws = ws
        self.start = time.monotonic()
        self.frames: list = []
        self.closed = None
        self._calls = 0
        self._reader = asyncio.get_running_loop().create_task(self._read())

    @classmethod
    async def open(cls, session, target: Target) -> "Link":
        return cls(session, await session.ws_connect(target.bridge_url, headers=target.headers, autoclose=False))

    def now(self) -> float:
        return round(time.monotonic() - self.start, 3)

    async def _read(self) -> None:
        import aiohttp
        async for message in self.ws:
            if message.type == aiohttp.WSMsgType.TEXT:
                try:
                    self.frames.append({"t": self.now(), "frame": json.loads(message.data)})
                except ValueError:
                    self.frames.append({"t": self.now(), "text": message.data[:200]})
            elif message.type == aiohttp.WSMsgType.BINARY:
                self.frames.append({"t": self.now(), "binary": len(message.data)})
        self.closed = {"t": self.now(), "code": self.ws.close_code}

    async def send(self, value) -> None:
        await self.ws.send_str(value if isinstance(value, str) else json.dumps(value))

    def mark(self) -> int:
        """Where the frames received from now on begin (an action's frame may arrive before its call returns)."""
        return len(self.frames)

    async def until(self, predicate, timeout: float = ANSWER_S, since=None):
        """The first frame (``predicate(frame)``) received from ``since`` (default: now) on, or ``None`` after
        ``timeout`` s."""
        import asyncio
        seen = len(self.frames) if since is None else since
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for entry in self.frames[seen:]:
                if "frame" in entry and predicate(entry["frame"]):
                    return entry
            if self.closed is not None:
                return None
            await asyncio.sleep(0.01)
        return None

    async def quiet(self, seconds: float = QUIET_S, since=None) -> list:
        """What arrived from ``since`` (default: now) until ``seconds`` from now."""
        import asyncio
        seen = len(self.frames) if since is None else since
        await asyncio.sleep(seconds)
        return self.frames[seen:]

    async def call(self, service: str, args=None, wait_s: float = ANSWER_S, answer_id=None, **fields):
        """``call_service`` and its answer (``None`` when none came), the answer's ``t`` counted from the send; the
        answer is the one carrying ``answer_id`` (default: the id sent; ``id=None`` sends none)."""
        self._calls += 1
        cid = fields.pop("id", f"call-{self._calls}")
        message = {"op": "call_service", "service": service, **({} if cid is None else {"id": cid}), **fields}
        if args is not None:
            message["args"] = args
        sent = self.now()
        await self.send(message)
        wanted = cid if answer_id is None else answer_id
        entry = await self.until(lambda f: f.get("op") == "service_response" and f.get("id") == wanted, wait_s)
        return None if entry is None else {"after": round(entry["t"] - sent, 3), "frame": entry["frame"]}

    def publishes(self, entries=None, topic=None) -> list:
        return [e for e in (self.frames if entries is None else entries) if "frame" in e
                and e["frame"].get("op") in ("publish", "png", "fragment")
                and (topic is None or e["frame"].get("topic", topic) == topic)]

    async def close(self) -> None:
        await self.ws.close()
        self._reader.cancel()


class Case:
    """A case's shared state: the session, the target and a control link for ``/transcript/do``."""

    def __init__(self, session, target: Target) -> None:
        self.session = session
        self.target = target
        self.links: list = []
        self.control = None

    async def link(self) -> Link:
        link = await Link.open(self.session, self.target)
        self.links.append(link)
        return link

    async def do(self, action: str, **args) -> dict:
        if self.control is None:
            self.control = await self.link()
        answer = await self.control.call(DO, {"action": action, "args_json": json.dumps(args)})
        if answer is None or not answer["frame"].get("result") or not answer["frame"]["values"].get("success"):
            raise RuntimeError(f"/transcript/do {action} failed: {answer}")
        return json.loads(answer["frame"]["values"]["result_json"] or "{}")

    async def close(self) -> None:
        for link in self.links:
            await link.close()


def _answers(answers: dict) -> dict:
    return {key: (None if answer is None else {"after": answer["after"], "frame": answer["frame"]})
            for key, answer in answers.items()}


async def case_missing_service(case: Case) -> dict:
    link = await case.link()
    return _answers({"absolute": await link.call("/nope/service", id="c1"),
                     "relative": await link.call("nope/service", id="c2"),
                     "bad_field": await link.call("/nope/service", {"extra": 1}, id="c3")})


async def case_defaults_filled(case: Case) -> dict:
    link = await case.link()
    return _answers({"set_bool": await link.call("/transcript/set_bool", {}),
                     "no_args": await link.call("/transcript/set_bool"),
                     "command": await link.call("/transcript/command", {"command": 1, "task_info": {"fps": 15}})})


async def case_wrong_primitive(case: Case) -> dict:
    link = await case.link()
    calls = {"string_for_bool": ("/transcript/set_bool", {"data": "yes"}),
             "null_for_bool": ("/transcript/set_bool", {"data": None}),
             "list_for_bool": ("/transcript/set_bool", {"data": [True]}),
             "int_for_bool": ("/transcript/set_bool", {"data": 1}),
             "float_for_int": ("/transcript/jog", {"index": 1.5}),
             "bool_for_int": ("/transcript/jog", {"index": True}),
             "int_for_float": ("/transcript/jog", {"delta": 2}),
             "bool_for_float": ("/transcript/jog", {"delta": True}),
             "string_for_float": ("/transcript/jog", {"delta": "2"}),
             "nested_wrong": ("/transcript/command", {"task_info": {"fps": "x"}}),
             "message_for_primitive": ("/transcript/jog", {"mode": {"a": 1}})}
    return _answers({name: await link.call(service, args) for name, (service, args) in calls.items()})


async def case_unknown_field(case: Case) -> dict:
    link = await case.link()
    return _answers({"extra": await link.call("/transcript/set_bool", {"data": True, "extra": 1}),
                     "nested_extra": await link.call("/transcript/command", {"task_info": {"nope": 1}}),
                     "missing_service_first": await link.call("/nope/other", {"extra": 1})})


async def case_concurrent_calls(case: Case) -> dict:
    import asyncio
    link = await case.link()
    slow = asyncio.ensure_future(link.call("/transcript/slow", {}, id="slow"))
    await asyncio.sleep(0.05)
    fast = await link.call("/transcript/set_bool", {}, id="fast")
    slow = await slow
    order = [e["frame"]["id"] for e in link.frames if e.get("frame", {}).get("op") == "service_response"]
    return {"fast": fast, "slow": slow, "order": order}


async def case_latched_replay(case: Case) -> dict:
    await case.do("latched", data="latched-1")
    first = await case.link()
    await first.send({"op": "subscribe", "topic": LATCHED, "type": "std_msgs/msg/String", "id": "a"})
    stage1 = await first.quiet(1.5)
    await first.send({"op": "subscribe", "topic": LATCHED, "type": "std_msgs/msg/String", "id": "b"})
    stage2 = await first.quiet(1.5)
    second = await case.link()
    await second.send({"op": "subscribe", "topic": LATCHED, "type": "std_msgs/msg/String", "id": "c"})
    stage3 = await second.quiet(1.5)
    await case.do("latched", data="latched-2")
    await asyncio_sleep(1.5)
    return {"first_subscribe": stage1, "second_id_same_client": stage2, "second_client": stage3,
            "live_first": first.publishes(), "live_second": second.publishes()}


async def asyncio_sleep(seconds: float) -> None:
    import asyncio
    await asyncio.sleep(seconds)


async def case_throttle_merge(case: Case) -> dict:
    link = await case.link()
    await case.do("fast", rate=100.0, count=700)
    await link.send({"op": "subscribe", "topic": FAST, "type": "std_msgs/msg/String", "id": "slow",
                     "throttle_rate": 1000, "queue_length": 1})
    await asyncio_sleep(0.5)
    slow = await link.quiet(2.0)
    await link.send({"op": "subscribe", "topic": FAST, "type": "std_msgs/msg/String", "id": "fast",
                     "throttle_rate": 30, "queue_length": 0})
    await asyncio_sleep(0.3)
    merged = await link.quiet(2.0)
    await link.send({"op": "unsubscribe", "topic": FAST, "id": "fast"})
    await asyncio_sleep(0.5)
    back = await link.quiet(2.0)
    await link.send({"op": "unsubscribe", "topic": FAST, "id": "slow"})
    keys = sorted(link.publishes()[0]["frame"]) if link.publishes() else []
    return {"slow": len(link.publishes(slow)), "merged": len(link.publishes(merged)),
            "back": len(link.publishes(back)), "keys": keys}


async def case_throttle_float_dropped(case: Case) -> dict:
    link = await case.link()
    await case.do("fast", rate=100.0, count=200)
    await link.send({"op": "subscribe", "topic": FAST, "type": "std_msgs/msg/String", "id": "f",
                     "throttle_rate": 1000.0})
    await link.send({"op": "subscribe", "topic": FAST, "type": "std_msgs/msg/String", "id": "g",
                     "queue_length": "1"})
    return {"received": len(link.publishes(await link.quiet(1.5)))}


async def case_client_publish_refused(case: Case) -> dict:
    link = await case.link()
    before = await case.do("probe")
    await link.send({"op": "advertise", "topic": LEADER, "type": "trajectory_msgs/msg/JointTrajectory"})
    await asyncio_sleep(0.5)
    await link.send({"op": "publish", "topic": LEADER, "msg": {"joint_names": ["forged"]}})
    await asyncio_sleep(1.0)
    await link.send({"op": "publish", "topic": LEADER, "msg": {"joint_names": ["forged"]}})
    frames = await link.quiet(1.0)
    after = await case.do("probe")
    for op in ("unadvertise", "advertise_service", "unadvertise_service", "service_response", "fragment", "png",
               "send_action_goal", "cancel_action_goal", "advertise_action", "unadvertise_action",
               "action_feedback", "action_result"):
        await link.send({"op": op, "topic": LEADER, "service": "/x", "action": "/x", "id": op})
    frames += await link.quiet(1.0)
    alive = await link.call("/transcript/set_bool", {})
    return {"leader_received": after["leader_received"] - before["leader_received"], "frames": frames,
            "alive": alive is not None}


async def case_unknown_op(case: Case) -> dict:
    link = await case.link()
    for op in ("set_level", "status", "bogus", 7):
        await link.send({"op": op, "id": "u"})
    await link.send({"id": "no-op"})
    frames = await link.quiet()
    return {"frames": frames, "alive": (await link.call("/transcript/set_bool", {})) is not None}


async def case_subscribe_unpublished_typed(case: Case) -> dict:
    link = await case.link()
    await link.send({"op": "subscribe", "topic": "/transcript/nobody", "type": "std_msgs/msg/String", "id": "n"})
    return {"frames": await link.quiet(), "alive": (await link.call("/transcript/set_bool", {})) is not None}


async def case_subscribe_unknown_untyped(case: Case) -> dict:
    link = await case.link()
    await link.send({"op": "subscribe", "topic": "/transcript/unknown", "id": "n"})
    await link.send({"op": "unsubscribe", "topic": "/transcript/never", "id": "n"})
    await link.send({"op": "subscribe", "id": "no-topic"})
    await link.send({"op": "subscribe", "topic": LATCHED, "type": 5, "id": "bad-type"})
    return {"frames": await link.quiet(), "alive": (await link.call("/transcript/set_bool", {})) is not None}


async def case_malformed_frame(case: Case) -> dict:
    link = await case.link()
    await link.send("not json")
    await link.send("[1, 2]")
    await link.send("[" * 100000)                 # deeper than any JSON decoder recurses
    frames = await link.quiet()
    return {"frames": frames, "alive": (await link.call("/transcript/set_bool", {})) is not None}


async def case_malformed_flood(case: Case) -> dict:
    link = await case.link()
    for index in range(8):
        await link.send(f"not json {index}")
    await asyncio_sleep(1.5)
    return {"closed": link.closed is not None, "close_code": (link.closed or {}).get("code")}


async def case_six_second_call(case: Case) -> dict:
    link = await case.link()
    return {"six": await link.call("/transcript/six", {}),
            "with_timeout": await link.call("/transcript/six", {}, id="t", timeout=2.0)}


async def case_missing_service_client_only(case: Case) -> dict:
    link = await case.link()
    return {"client_only": await link.call(CLIENT_ONLY, {})}


async def case_nan_values(case: Case) -> dict:
    link = await case.link()
    await link.send({"op": "subscribe", "topic": JOINTS, "type": "sensor_msgs/msg/JointState", "id": "j"})
    await asyncio_sleep(0.5)
    mark = link.mark()
    await case.do("joints")
    joints = await link.until(lambda f: f.get("op") == "publish" and f.get("topic") == JOINTS, since=mark)
    return {"response": await link.call("/transcript/nan", {}), "joints": joints}


async def case_large_message(case: Case) -> dict:
    await case.do("large")
    link = await case.link()
    await link.send({"op": "subscribe", "topic": LARGE, "type": "std_msgs/msg/String", "id": "l"})
    frames = await link.quiet(3.0)
    return {"ops": [e["frame"]["op"] for e in frames if "frame" in e],
            "sizes": [len(e["frame"].get("data", "")) if e["frame"]["op"] == "fragment"
                      else len(e["frame"].get("msg", {}).get("data", "")) for e in frames if "frame" in e]}


async def case_positional_args(case: Case) -> dict:
    link = await case.link()
    return _answers({"longer_list": await link.call("/transcript/set_bool", [False, "extra", 3]),
                     "one_true": await link.call("/transcript/set_bool", [True]),
                     "not_a_list": await link.call("/transcript/set_bool", "notalist"),
                     "number": await link.call("/transcript/set_bool", 5),
                     "hash_id": await link.call("/transcript/set_bool#33", {}, id=None, answer_id="33")})


async def case_binary_and_time(case: Case) -> dict:
    link = await case.link()
    await link.send({"op": "subscribe", "topic": IMAGE, "type": "sensor_msgs/msg/CompressedImage", "id": "i"})
    await asyncio_sleep(0.5)
    mark = link.mark()
    await case.do("image", count=1)
    return {"image": await link.until(lambda f: f.get("op") == "publish", since=mark)}


async def case_compression_png(case: Case) -> dict:
    link = await case.link()
    await link.send({"op": "subscribe", "topic": LATCHED, "type": "std_msgs/msg/String", "id": "p",
                     "compression": "png"})
    frames = await link.quiet(1.5)
    return {"ops": [e["frame"]["op"] for e in frames if "frame" in e]}


async def case_two_spellings(case: Case) -> dict:
    link = await case.link()
    await link.send({"op": "subscribe", "topic": IMAGE, "type": "sensor_msgs/CompressedImage", "id": "a"})
    await link.send({"op": "subscribe", "topic": IMAGE, "type": "sensor_msgs/msg/CompressedImage", "id": "b"})
    await asyncio_sleep(1.0)
    mark = link.mark()
    await case.do("image", count=3, rate=2.0)
    images = link.publishes(await link.quiet(2.5, since=mark))
    latched = await case.link()
    await latched.send({"op": "subscribe", "topic": LATCHED, "type": "std_msgs/String", "id": "s"})
    replay = latched.publishes(await latched.quiet(1.5))
    return {"images": [e["frame"]["msg"]["header"]["stamp"]["sec"] for e in images],
            "latched_replay": len(replay),
            "call_wrong_type": await link.call("/transcript/set_bool", {}, type="std_msgs/msg/Bool"),
            "call_bad_type": await link.call("/transcript/set_bool", {}, type="nope")}


async def case_queue_semantics(case: Case) -> dict:
    link = await case.link()
    await link.send({"op": "subscribe", "topic": FAST, "type": "std_msgs/msg/String", "id": "edge",
                     "throttle_rate": 200, "queue_length": 0})
    await asyncio_sleep(0.5)
    mark = link.mark()
    await case.do("fast", rate=100.0, count=200)
    edge = link.publishes(await link.quiet(2.5, since=mark))
    await link.send({"op": "unsubscribe", "topic": FAST, "id": "edge"})
    await asyncio_sleep(1.0)
    queued = await case.link()
    await queued.send({"op": "subscribe", "topic": FAST, "type": "std_msgs/msg/String", "id": "q",
                       "throttle_rate": 300, "queue_length": 3})
    await asyncio_sleep(0.5)
    mark = queued.mark()
    await case.do("burst", count=10)
    burst = queued.publishes(await queued.quiet(2.5, since=mark))
    return {"edge_times": [e["t"] for e in edge], "burst": [(e["t"], e["frame"]["msg"]["data"]) for e in burst]}


async def case_type_conflict_first(case: Case) -> dict:
    link = await case.link()
    await link.send({"op": "subscribe", "topic": LATCHED, "type": "std_msgs/msg/Bool", "id": "wrong"})
    wrong = link.publishes(await link.quiet(1.5))
    mark = link.mark()
    await case.do("latched", data="latched-2")
    still = link.publishes(await link.quiet(1.0, since=mark))
    await link.send({"op": "subscribe", "topic": LATCHED, "type": "std_msgs/msg/String", "id": "right"})
    right = link.publishes(await link.quiet(1.5))
    mark = link.mark()
    await case.do("latched", data="latched-3")
    live = link.publishes(await link.quiet(1.0, since=mark))
    return {"wrong": len(wrong), "still": len(still), "right": [e["frame"]["msg"]["data"] for e in right],
            "live": [e["frame"]["msg"]["data"] for e in live]}


async def case_type_conflict_later(case: Case) -> dict:
    await case.do("latched", data="latched-3")
    holder = await case.link()
    await holder.send({"op": "subscribe", "topic": LATCHED, "type": "std_msgs/msg/String", "id": "right"})
    first = holder.publishes(await holder.quiet(1.5))
    await holder.send({"op": "subscribe", "topic": LATCHED, "type": "std_msgs/msg/Bool", "id": "wrong"})
    again = holder.publishes(await holder.quiet(1.5))
    other = await case.link()
    await other.send({"op": "subscribe", "topic": LATCHED, "type": "std_msgs/msg/Bool", "id": "wrong"})
    other_first = other.publishes(await other.quiet(1.5))
    await case.do("latched", data="latched-4")
    await asyncio_sleep(1.0)
    return {"holder_first": len(first), "holder_wrong_again": [e["frame"]["msg"] for e in again],
            "other_wrong": [e["frame"]["msg"] for e in other_first],
            "holder_live": [e["frame"]["msg"]["data"] for e in holder.publishes()[len(first) + len(again):]],
            "other_live": [e["frame"]["msg"]["data"] for e in other.publishes()[len(other_first):]]}


async def case_late_latched_publisher(case: Case) -> dict:
    """A latched topic whose publisher comes after the page subscribed: rosbridge's subscription was made VOLATILE
    (no publisher to judge by); a later subscribe op of the same client judges again (all publishers latch)."""
    link = await case.link()
    await link.send({"op": "subscribe", "topic": LATE, "type": "std_msgs/msg/String", "id": "a"})
    before = link.publishes(await link.quiet(1.0))
    await case.do("late_publisher")
    await asyncio_sleep(1.0)
    mark = link.mark()
    await case.do("late", data="late-1")
    live = link.publishes(await link.quiet(1.0, since=mark))
    await link.send({"op": "subscribe", "topic": LATE, "type": "std_msgs/msg/String", "id": "b"})
    again = link.publishes(await link.quiet(1.5))
    other = await case.link()
    await other.send({"op": "subscribe", "topic": LATE, "type": "std_msgs/msg/String", "id": "c"})
    second_client = other.publishes(await other.quiet(1.5))
    return {"before": len(before), "live": [e["frame"]["msg"]["data"] for e in live],
            "same_client_again": [e["frame"]["msg"]["data"] for e in again],
            "second_client": [e["frame"]["msg"]["data"] for e in second_client]}


async def case_topic_names(case: Case) -> dict:
    """A relative topic is the absolute one on the bus (rclpy expands it), while the client's own string keys its
    stream and names its frames, so one client holding both spellings gets every message twice; an untyped relative
    one joins a subscription another client holds under that string, and one nobody holds asks the graph by the
    string as sent; a name rcl refuses subscribes nothing."""
    await case.do("latched", data="names-1")
    link = await case.link()
    await link.send({"op": "subscribe", "topic": "transcript/latched", "type": "std_msgs/msg/String", "id": "r"})
    relative = await link.quiet(1.5)
    await link.send({"op": "subscribe", "topic": LATCHED, "type": "std_msgs/msg/String", "id": "a"})
    absolute = await link.quiet(1.5)
    mark = link.mark()
    await case.do("latched", data="names-2")
    live = await link.quiet(1.0, since=mark)
    untyped = await case.link()
    await untyped.send({"op": "subscribe", "topic": "transcript/latched", "id": "u"})
    untyped_frames = await untyped.quiet(1.0)
    unheld = await case.link()
    await unheld.send({"op": "subscribe", "topic": "transcript/fast", "id": "h"})
    await unheld.quiet(QUIET_S)
    mark = unheld.mark()
    await case.do("burst", count=3)
    unheld_frames = await unheld.quiet(1.0, since=mark)
    invalid = await case.link()
    for name in ("", " ", "/a b", LATCHED + "/", "//transcript/latched", "~/x"):
        await invalid.send({"op": "subscribe", "topic": name, "type": "std_msgs/msg/String", "id": f"n{name}"})
    invalid_frames = await invalid.quiet(1.0)

    def pairs(entries):
        return [[e["frame"]["topic"], e["frame"]["msg"]["data"]] for e in entries
                if e.get("frame", {}).get("op") == "publish"]
    return {"relative": pairs(relative), "absolute": pairs(absolute), "live": sorted(pairs(live)),
            "untyped": pairs(untyped_frames), "unheld": pairs(unheld_frames), "invalid": pairs(invalid_frames),
            "alive": (await invalid.call("/transcript/set_bool", {})) is not None}


async def case_task_status_is_not_replayed(case: Case) -> dict:
    await case.do("status")
    await asyncio_sleep(1.0)
    link = await case.link()
    await link.send({"op": "subscribe", "topic": TASK_STATUS, "type": "physical_ai_interfaces/msg/TaskStatus",
                     "id": "s"})
    replayed = link.publishes(await link.quiet(1.0))
    mark = link.mark()
    await case.do("status")
    tick = await link.until(lambda f: f.get("op") == "publish", since=mark)
    return {"replayed": len(replayed), "next_tick": None if tick is None else tick["frame"]["msg"]["robot_type"]}


async def case_subscription_count(case: Case) -> dict:
    counts = [(await case.do("probe"))["fast_subscriptions"]]
    link = await case.link()
    await link.send({"op": "subscribe", "topic": FAST, "type": "std_msgs/msg/String", "id": "c"})
    await asyncio_sleep(1.0)
    counts.append((await case.do("probe"))["fast_subscriptions"])
    await link.send({"op": "unsubscribe", "topic": FAST, "id": "c"})
    await asyncio_sleep(1.0)
    counts.append((await case.do("probe"))["fast_subscriptions"])
    return {"counts": counts}


async def case_call_without_service(case: Case) -> dict:
    link = await case.link()
    await link.send({"op": "call_service", "id": "x", "args": {}})
    await link.send({"op": "call_service", "service": 5, "id": "y"})
    return {"frames": await link.quiet(), "alive": (await link.call("/transcript/set_bool", {})) is not None}


async def _stream(case: Case, query: str, read_s: float, on_open=None) -> dict:
    """GET the stream; read for ``read_s`` (or until it ends): status, headers and the parts' bytes. A server that
    sends no status line within ``HEADERS_S`` is observed as ``{"status": None}``."""
    import asyncio
    url = f"{case.target.stream_url}?{query}"
    start = time.monotonic()
    request = case.session.get(url, headers=case.target.headers)
    try:
        response = await asyncio.wait_for(request.__aenter__(), HEADERS_S)
    except asyncio.TimeoutError:
        return {"status": None}
    async with response:
        result = {"status": response.status, "content_type": response.headers.get("Content-Type"),
                  "cache_control": response.headers.get("Cache-Control")}
        if response.status != 200:
            return result
        if on_open is not None:
            await on_open()
        body = bytearray()
        ended = None
        end = time.monotonic() + read_s
        while time.monotonic() < end:
            try:
                chunk = await asyncio.wait_for(response.content.readany(), max(0.01, end - time.monotonic()))
            except asyncio.TimeoutError:
                break
            if not chunk:
                ended = round(time.monotonic() - start, 3)
                break
            body.extend(chunk)
        result.update({"ended_after": ended, "body_b64": base64.b64encode(bytes(body)).decode("ascii")})
        return result


async def case_mjpeg_stream(case: Case) -> dict:
    async def publish():
        await asyncio_sleep(0.5)
        await case.do("frames", rate=10.0, count=10)
    return await _stream(case, f"type=ros_compressed&topic={CAMERA}&quality=70&default_transport=compressed&t=1-1",
                         3.0, publish)


async def case_mjpeg_best_effort_publisher(case: Case) -> dict:
    """web_video_server subscribes RELIABLE, which a BEST_EFFORT publisher never matches: no part comes."""
    async def publish():
        await asyncio_sleep(0.5)
        await case.do("frames", topic=BEST_EFFORT_CAMERA, rate=10.0, count=10)
    return await _stream(case, f"type=ros_compressed&topic={BEST_EFFORT_CAMERA}", 2.5, publish)


async def case_mjpeg_response_headers(case: Case) -> dict:
    """How the stream's response is framed: the HTTP version, the transfer coding, ``Connection`` and CORS."""
    import asyncio
    request = case.session.get(f"{case.target.stream_url}?type=ros_compressed&topic={CAMERA}",
                               headers=case.target.headers)
    response = await asyncio.wait_for(request.__aenter__(), HEADERS_S)
    async with response:
        return {"status": response.status, "version": f"{response.version.major}.{response.version.minor}",
                "transfer_encoding": response.headers.get("Transfer-Encoding"),
                "connection": response.headers.get("Connection"),
                "access_control_allow_origin": response.headers.get("Access-Control-Allow-Origin"),
                "pragma": response.headers.get("Pragma")}


async def case_mjpeg_waits_for_first_frame(case: Case) -> dict:
    return await _stream(case, "type=ros_compressed&topic=/transcript/nocam", 2.5)


async def case_mjpeg_only_ros_compressed(case: Case) -> dict:
    statuses = {}
    for kind in ("mjpeg", "png", "vp8", "h264"):
        statuses[kind] = (await _stream(case, f"type={kind}&topic={CAMERA}", 0.3))["status"]
    return {"statuses": statuses}


async def case_mjpeg_unknown_type(case: Case) -> dict:
    return {"bogus": (await _stream(case, f"type=bogus&topic={CAMERA}", 0.3))["status"]}


async def case_mjpeg_max_fps(case: Case) -> dict:
    async def publish():
        await asyncio_sleep(0.5)
        await case.do("frames", rate=30.0, count=60)
    return await _stream(case, f"type=ros_compressed&topic={CAMERA}", 3.5, publish)


CASES = {name[len("case_"):]: function for name, function in sorted(globals().items())
         if name.startswith("case_") and callable(function)}


async def observe(target: Target, cases) -> tuple[dict, dict]:
    """Run each case on a fresh session; answer ``({case: observation}, {case: why it failed})``."""
    import aiohttp
    import traceback
    observations, failures = {}, {}
    for name in cases:
        async with aiohttp.ClientSession() as session:
            case = Case(session, target)
            try:
                observations[name] = await CASES[name](case)
            except Exception:   # noqa: BLE001 - every case runs; the caller judges the failures
                failures[name] = traceback.format_exc()
            finally:
                await case.close()
    return observations, failures


# --- what is compared ------------------------------------------------------------------------------------------------

# A case whose properties differ between the reference and the subset names its INTENTIONAL entry here
# (native/tests/characterisation/INTENTIONAL.py holds the reason; test_rosbridge_subset.py holds the subset's own
# value of every such case).
INTENTIONAL_CASES = {
    "client_publish_refused": "client_publish_refused",
    "malformed_flood": "rosbridge_malformed_frames_close",
    "six_second_call": "rosbridge_no_call_time_limit",
    "missing_service_client_only": "rosbridge_missing_service_at_once",
    "large_message": "rosbridge_no_fragmentation",
    "compression_png": "rosbridge_compression_is_none",
    "mjpeg_waits_for_first_frame": "mjpeg_waits_for_first_frame",
    "mjpeg_only_ros_compressed": "mjpeg_only_ros_compressed",
    "mjpeg_max_fps": "mjpeg_max_fps",
    "mjpeg_response_headers": "mjpeg_response_framing",
}


def _answer(answer):
    """A service answer as compared: the frame (JSON-equal, keys in their order) and its time class."""
    if answer is None:
        return None
    return {"frame": answer["frame"], "keys": list(answer["frame"]), "at_once": answer["after"] < 0.5}


def _frames(entries) -> list:
    return [e.get("frame", e.get("text")) for e in entries]


def parts(body: bytes) -> dict:
    """The multipart body as web_video_server frames it: the boundary, and per part its header names and bytes."""
    marker = b"--boundarydonotcross\r\n"
    if not body.startswith(marker):
        return {"starts_with_boundary": False}
    found = []
    rest = body[len(marker):]
    while rest:
        head, separator, tail = rest.partition(b"\r\n\r\n")
        if not separator:
            break
        headers = dict(line.split(b": ", 1) for line in head.split(b"\r\n"))
        length = int(headers.get(b"Content-Length", b"-1"))
        if length < 0 or len(tail) < length + 2 + len(marker):
            break
        found.append({"headers": sorted(h.decode("ascii").lower() for h in headers),
                      "content_type": headers.get(b"Content-type", headers.get(b"Content-Type", b"")).decode(),
                      "data": tail[:length]})
        if tail[length:length + 2 + len(marker)] != b"\r\n" + marker:
            found[-1]["bad_delimiter"] = True
            break
        rest = tail[length + 2 + len(marker):]
    return {"starts_with_boundary": True, "parts": found}


def properties(name: str, observation: dict) -> dict:
    """What the comparison asserts of ``name``'s observation (Appendix 1 A4: classes, never interleavings)."""
    o = observation
    if name in ("missing_service", "defaults_filled", "wrong_primitive", "unknown_field", "positional_args"):
        return {key: _answer(answer) for key, answer in o.items()}
    if name == "concurrent_calls":
        return {"order": o["order"], "fast": _answer(o["fast"]),
                "slow": {"frame": o["slow"]["frame"], "after_class": 1.2 < o["slow"]["after"] < 4.0}}
    if name == "latched_replay":
        return {stage: [f["msg"]["data"] for f in _frames(o[stage])]
                for stage in ("first_subscribe", "second_id_same_client", "second_client")} | {
            "live_first": [e["frame"]["msg"]["data"] for e in o["live_first"]],
            "live_second": [e["frame"]["msg"]["data"] for e in o["live_second"]]}
    if name == "throttle_merge":
        return {"slow_1_to_3": 1 <= o["slow"] <= 3, "merged_25_to_70": 25 <= o["merged"] <= 70,
                "back_1_to_3": 1 <= o["back"] <= 3, "keys": o["keys"]}
    if name in ("throttle_float_dropped",):
        return o
    if name == "client_publish_refused":
        return {"leader_received": o["leader_received"], "frames": _frames(o["frames"]), "alive": o["alive"]}
    if name in ("unknown_op", "subscribe_unpublished_typed", "subscribe_unknown_untyped", "malformed_frame",
                "call_without_service"):
        return {"frames": _frames(o["frames"]), "alive": o["alive"]}
    if name == "malformed_flood":
        return o
    if name == "six_second_call":
        return {key: {"frame": answer["frame"], "after_s": round(answer["after"])} for key, answer in o.items()}
    if name == "missing_service_client_only":
        return {"frame": o["client_only"]["frame"], "at_once": o["client_only"]["after"] < 0.5}
    if name == "nan_values":
        return {"response": o["response"]["frame"], "joints": o["joints"]["frame"]}
    if name == "large_message":
        return o
    if name == "binary_and_time":
        return {"image": o["image"]["frame"]}
    if name == "compression_png":
        return {"ops": sorted(set(o["ops"])), "count": len(o["ops"])}
    if name == "two_spellings":
        return {"images": o["images"], "latched_replay": o["latched_replay"],
                "call_wrong_type": _answer(o["call_wrong_type"]), "call_bad_type": _answer(o["call_bad_type"])}
    if name == "queue_semantics":
        edge = o["edge_times"]
        gaps = [b - a for a, b in zip(edge, edge[1:])]
        burst = o["burst"]
        return {"edge_8_to_13": 8 <= len(edge) <= 13, "edge_gaps_at_least_150ms": all(g >= 0.15 for g in gaps),
                "burst_newest_three_last": [data for _, data in burst][-3:] == ["7", "8", "9"],
                "burst_at_most_4": len(burst) <= 4,
                "burst_gaps_at_least_200ms": all(b[0] - a[0] >= 0.2 for a, b in zip(burst, burst[1:]))}
    if name in ("type_conflict_first", "type_conflict_later", "task_status_is_not_replayed", "subscription_count",
                "late_latched_publisher", "topic_names", "mjpeg_response_headers"):
        return o
    if name == "mjpeg_stream":
        body = base64.b64decode(o.get("body_b64", ""))
        found = parts(body)
        return {"status": o["status"], "content_type": o["content_type"],
                "starts_with_boundary": found["starts_with_boundary"],
                "part_headers": sorted({tuple(p["headers"]) for p in found.get("parts", [])}),
                "part_types": sorted({p["content_type"] for p in found.get("parts", [])}),
                "frames_byte_equal": [p["data"] for p in found.get("parts", [])] == [jpeg_like(i) for i in range(10)]}
    if name == "mjpeg_best_effort_publisher":
        return {"status": o["status"], "ended": o["ended_after"] is not None,
                "parts": len(parts(base64.b64decode(o["body_b64"])).get("parts", []))}
    if name == "mjpeg_waits_for_first_frame":
        return {"status": o["status"], "ended_within_2s": o["ended_after"] is not None and o["ended_after"] < 2.0,
                "parts": len(parts(base64.b64decode(o["body_b64"])).get("parts", []))}
    if name in ("mjpeg_only_ros_compressed", "mjpeg_unknown_type"):
        return o
    if name == "mjpeg_max_fps":
        found = parts(base64.b64decode(o["body_b64"])).get("parts", [])
        return {"status": o["status"], "parts_50_to_60": 50 <= len(found) <= 60,
                "parts_25_to_32": 25 <= len(found) <= 32}
    raise KeyError(f"no properties for case {name!r}")


# --- recording the reference -----------------------------------------------------------------------------------------

def reference_image() -> str:
    return REFERENCE_IMAGE_FILE.read_text(encoding="utf-8").strip()


def dirty_outside_fixtures() -> list[str]:
    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=REPO,
                            capture_output=True, text=True, check=True)
    fixtures = "native/tests/fixtures/"
    return sorted(line[3:] for line in status.stdout.splitlines() if not line[3:].startswith(fixtures))


REFERENCE_COMMAND = (
    "source /opt/ros/jazzy/setup.bash && source \"$COLCON_WS/install/setup.bash\" && cd /tmp && "
    "(ros2 run rosbridge_server rosbridge_websocket > /tmp/rosbridge.log 2>&1 &) && "
    "(ros2 run web_video_server web_video_server --ros-args -p address:=0.0.0.0 -p port:=8080 "
    "> /tmp/web_video_server.log 2>&1 &) && "
    "dpkg-query -W -f '${Package} ${Version}\\n' " + " ".join(ROS_PACKAGES) + " | sed 's/^/PACKAGE /' && "
    "exec python3 /repo/native/tests/differential/rosbridge_transcript.py --serve reference")


class Reference:
    """The reference container: started, its ports read, its provenance kept, removed at the end."""

    def __init__(self, image: str) -> None:
        self.image = image
        self.container = None
        self.packages: list[str] = []

    def __enter__(self) -> "Reference":
        inspected = subprocess.run(["docker", "image", "inspect", self.image], capture_output=True, text=True,
                                   check=False)
        if inspected.returncode != 0:
            raise SystemExit(f"{self.image} is not a local image: this recorder never pulls")
        self.meta = json.loads(inspected.stdout)[0]
        run = subprocess.run(["docker", "run", "-d", "--rm", "--pull", "never", "--platform", "linux/amd64",
                              "-p", "127.0.0.1::9090", "-p", "127.0.0.1::8080", "-v", f"{REPO}:/repo:ro",
                              "--entrypoint", "/bin/bash", self.image, "-c", REFERENCE_COMMAND],
                             capture_output=True, text=True, check=True)
        self.container = run.stdout.strip()
        end = time.monotonic() + START_S
        while time.monotonic() < end:
            logs = subprocess.run(["docker", "logs", self.container], capture_output=True, text=True).stdout
            if READY_MARK + "fixture" in logs:
                self.packages = [line[len("PACKAGE "):] for line in logs.splitlines() if line.startswith("PACKAGE ")]
                break
            time.sleep(0.5)
        else:
            raise SystemExit(f"the reference container did not start: {self.logs()}")
        self.bridge_port = self._port(9090)
        self.stream_port = self._port(8080)
        return self

    def _port(self, inner: int) -> int:
        mapped = subprocess.run(["docker", "port", self.container, f"{inner}/tcp"], capture_output=True, text=True,
                                check=True).stdout.split()[0]
        return int(mapped.rpartition(":")[2])

    def logs(self) -> str:
        if self.container is None:
            return ""
        return subprocess.run(["docker", "logs", self.container], capture_output=True, text=True).stdout[-4000:]

    def __exit__(self, *exc) -> None:
        if self.container:
            subprocess.run(["docker", "rm", "-f", self.container], capture_output=True, check=False)


async def ready(target: Target) -> None:
    """Wait until the server answers ``/transcript/do probe`` (rosbridge sees the fixture's services)."""
    import asyncio
    import aiohttp
    end = time.monotonic() + START_S
    last = None
    while time.monotonic() < end:
        try:
            async with aiohttp.ClientSession() as session:
                case = Case(session, target)
                try:
                    await case.do("probe")
                    return
                finally:
                    await case.close()
        except Exception as error:   # noqa: BLE001 - the server is still starting
            last = error
        await asyncio.sleep(0.5)
    raise SystemExit(f"{target.name} never answered the probe: {last!r}")


def recorded_on() -> dict:
    import platform
    machine = platform.machine()
    return {"machine": machine, "system": platform.system(),
            "amd64_emulated": machine.lower() not in ("x86_64", "amd64")}


def record(out: Path, cases, require_clean: bool = True) -> None:
    import asyncio
    if require_clean:
        dirty = dirty_outside_fixtures()
        if dirty:
            raise SystemExit("commit first: the tree differs outside the fixtures in " + ", ".join(dirty))
    image = reference_image()
    with Reference(image) as reference:
        target = Target.reference(reference.bridge_port, reference.stream_port)
        asyncio.run(ready(target))
        observations, failures = asyncio.run(observe(target, cases))
        if failures and require_clean:
            raise SystemExit("cases failed, nothing written:\n" + "\n".join(failures.values()))
        head = {"image": {"ref": image, "id": reference.meta["Id"],
                          "repo_digests": reference.meta.get("RepoDigests", [])},
                "recorded_by": "native/tests/differential/rosbridge_transcript.py --record",
                "ros_packages": reference.packages, "recorded_on": recorded_on()}
    out.mkdir(parents=True, exist_ok=True)
    for name, observation in observations.items():
        (out / f"{name}.json").write_text(json.dumps({"case": name, **head, "observation": observation}, indent=1)
                                          + "\n", encoding="utf-8")
    if failures:
        raise SystemExit("cases failed (the others were written):\n" + "\n".join(failures.values()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--serve", choices=("reference", "subset"))
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--out", type=Path, help="write here instead of the fixtures (no clean-tree check)")
    parser.add_argument("cases", nargs="*")
    args = parser.parse_args()
    if args.serve == "reference":
        serve_reference()
    elif args.serve == "subset":
        serve_subset()
    elif args.record:
        record(args.out or FIXTURES, args.cases or list(CASES), require_clean=args.out is None)
    else:
        parser.error("--serve or --record")


if __name__ == "__main__":
    main()
