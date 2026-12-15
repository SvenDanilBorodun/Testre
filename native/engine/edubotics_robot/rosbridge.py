# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The rosbridge 2.4.2 subset of the robot tier: ``subscribe``, ``unsubscribe``, ``call_service`` (spec C, C4-06;
Appendix 1 A5, R15, R19).

The reference is the Windows product's ``rosbridge_websocket`` (rosbridge_suite 2.4.2 in the A6 image; its
``rosbridge_library`` is the primary source of every rule here, and ``native/tests/differential/
rosbridge_transcript.py`` holds this module to it). A WebSocket client sends one JSON object per message:

* ``subscribe`` (``topic``; optional ``type``, ``throttle_rate``, ``queue_length``, ``fragment_size`` - integers -,
  ``compression``): the client's string keys the subscription and names its frames, the bus reads the name rclpy
  expands it to (``transcript/x`` is ``/transcript/x``; one client holding both spellings gets each message twice),
  and a name rcl refuses - or a ``~`` name - holds nothing (one log line); one bus subscription per topic for every
  client (``_MultiSubscriber``, rosbridge's), made with rosbridge's QoS (depth 10, VOLATILE and BEST_EFFORT;
  TRANSIENT_LOCAL and RELIABLE when every publisher of the topic latches; BEST_EFFORT when one is best-effort). A
  topic's type comes from the graph, asked by the string as sent, as 2.4.2's lookup is (a relative name has no type
  there: an untyped one nobody holds is not established); a given ``type`` is loaded in either spelling
  (``pkg/Name``, ``pkg/msg/Name``) and must be the graph's: a wrong FIRST subscription of a topic is refused
  (``TypeConflictException``, logged, nothing sent), a wrong one after a right one is logged and receives the topic
  like the right one, as in 2.4.2. Every later ``subscribe`` op, also of a client that holds
  the topic under another id, gets a second, short-lived subscription whose first message - a latched topic's
  replay - goes to the new subscribers only. Per client and topic the ids merge to ONE stream at the minimum
  ``throttle_rate`` and the minimum ``queue_length`` (``_Throttle``: pass, a leading-edge throttle, or a FIFO of the
  newest N at most one per interval); a ``publish`` frame has exactly ``op``, ``topic``, ``msg``. ``compression``
  is treated as ``none`` (one WARNING per client; INTENTIONAL, no shipped client asks for another).
* ``unsubscribe`` (``topic``, ``id``): the id leaves the merge (no id: every id); the last one ends the client's
  stream, the last client the bus subscription (R19: ``get_subscription_count`` counts it only while held).
* ``call_service`` (``service``, ``args``, ``id``): the service's type comes from the graph (a ``type`` field is
  ignored), the request is filled from ``args`` (an object; a list maps onto the fields in order; anything else is
  no args) with the IDL defaults, and every call is a task of this module's event loop with no pool bound and **no
  time limit** (owner R14, INTENTIONAL: the reference answers „Timeout exceeded…" after 5.0 s while the handler runs
  on; a ``timeout`` field is ignored). A missing service is answered at once, also where the reference's graph
  lists a client-only name (INTENTIONAL).

Refused with one WARNING per client and op, no effect on the bus and no frame: every publishing op (``advertise``,
``publish``, the service-server and action ops, ``fragment``, ``png``; the VB-03 hole: 2.4.2 lets a page publish on
the command rail). An unknown op, a message without ``op``, a bad field: no frame, one log line, as in 2.4.2. A
message that is no JSON object: no frame; 8 of them within 10 s close the connection (INTENTIONAL, stricter). A
message longer than rosbridge's 1 000 000 characters goes as ONE frame (INTENTIONAL: 2.4.2 fragments it and roslib
1.4.1 drops fragments). Floats that are not finite are ``null`` everywhere, also in fixed-size arrays (2.4.2 writes
bare ``NaN`` there, which ``JSON.parse`` refuses). The conversion is ``edubotics_idl.convert``, rosbridge's own.

The subset is another participant of the bus (``bus.py``): its handles never make the node's own entities of a
topic's other type fail, as rosbridge's process never does in ROS. Every message is converted and every frame is
written on this module's event loop (the internal HTTP server's thread); a publisher only queues for it. A client
that does not read its frames is closed once ``SEND_BACKLOG_BYTES`` wait for it (``roslib`` reconnects): its topics
go at once, its close frame waits at most ``CLOSE_S`` for the client's answer and then the connection is aborted.
"""

from __future__ import annotations

import asyncio
import collections
import json
import math
import threading
import time
import uuid

from aiohttp import WSMsgType, web

from edubotics_idl import convert
from edubotics_idl.build import REGISTRY
from edubotics_runtime import names
from edubotics_runtime import qos as _qos
from edubotics_runtime.bus import ClientHandle, SubscriptionHandle
from edubotics_runtime.logger import Logger

PARTICIPANT = "rosbridge_websocket"
READER_DEPTH = 10                       # rosbridge's MultiSubscriber QoS depth
MALFORMED_LIMIT = 8
MALFORMED_WINDOW_S = 10.0
MAX_FRAME_BYTES = 10 * 1024 * 1024      # what a client may send: tornado's websocket_max_message_size
SEND_BACKLOG_BYTES = 64 * 1024 * 1024
CLOSE_MALFORMED = 1008                  # policy violation
CLOSE_BACKLOG = 1013                    # try again later
CLOSE_GOING_AWAY = 1001
CLOSE_S = 5.0                           # a close's wait for the client's answer: ms on loopback; one that reads
                                        # nothing never answers and is then aborted
OPERATIONS = ("subscribe", "unsubscribe", "call_service")
REFUSED = frozenset({"advertise", "unadvertise", "publish", "advertise_service", "unadvertise_service",
                     "service_response", "fragment", "png", "send_action_goal", "cancel_action_goal",
                     "advertise_action", "unadvertise_action", "action_feedback", "action_result"})
SUBSCRIBE_FIELDS = ((True, "topic", (str,)), (False, "type", (str,)), (False, "throttle_rate", (int,)),
                    (False, "fragment_size", (int,)), (False, "queue_length", (int,)), (False, "compression", (str,)))
UNSUBSCRIBE_FIELDS = ((True, "topic", (str,)),)
CALL_FIELDS = ((True, "service", (str,)), (False, "fragment_size", (int, type(None))), (False, "compression", (str,)))
_LOGGER = Logger(PARTICIPANT)


class ArgumentError(Exception):
    """rosbridge's ``MissingArgumentException`` / ``InvalidArgumentException``."""


class TopicNotEstablishedException(Exception):
    def __init__(self, topic: str) -> None:
        super().__init__(f"Cannot infer topic type for topic {topic} as it is not yet advertised")


class TypeConflictException(Exception):
    def __init__(self, topic: str, orig_type: str, new_type: str) -> None:
        super().__init__(f"Tried to register topic {topic} with type {new_type} but it is already established with "
                         f"type {orig_type}")


class InvalidServiceException(Exception):
    def __init__(self, service: str) -> None:
        super().__init__(f"Service {service} does not exist")


def check_fields(message: dict, fields) -> None:
    """rosbridge's ``Capability.basic_type_check`` (a JSON ``true`` passes as an int, as Python's ``bool`` is one)."""
    for mandatory, name, kinds in fields:
        if mandatory and name not in message:
            raise ArgumentError(f"Expected a {name} field but none was found.")
        if name in message and not isinstance(message[name], kinds):
            raise ArgumentError(f"Expected field {name} to be one of {kinds}. Invalid value: {message[name]}")


def canonical(msg_type) -> str:
    """``pkg/msg/Name``: the graph's name of a message class."""
    return f"{msg_type.__module__.split('.')[0]}/msg/{msg_type.__name__}"


def message_class(type_string: str):
    """rosbridge's ``ros_loader.get_message_class``: ``pkg/Name`` or ``pkg/msg/Name`` (empty parts ignored)."""
    parts = [part for part in type_string.split("/") if part]
    if len(parts) not in (2, 3) or (len(parts) == 3 and parts[1] == "srv"):
        raise ValueError(f"{type_string} is not a valid type string")
    return REGISTRY.message(parts[0], parts[-1])


def dumps(value) -> str:
    """The wire text of a frame: compact JSON, ASCII (as ujson writes it), never a bare ``NaN`` or ``Infinity``."""
    try:
        return json.dumps(value, separators=(",", ":"), allow_nan=False)
    except ValueError:
        return json.dumps(_finite(value), separators=(",", ":"), allow_nan=False)


def _finite(value):
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: _finite(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_finite(item) for item in value]
    return value


def _profile(durability, reliability) -> _qos.QoSProfile:
    return _qos.QoSProfile(depth=READER_DEPTH, durability=durability, reliability=reliability)


class _Reader(SubscriptionHandle):
    """A bus subscription of the subset: what the bus delivers is queued (its newest ``depth``, as a subscription
    keeps) and taken on the event loop, one message per delivery, in delivery order. The message is the
    publisher's own copy (``wire.copy``), which nothing writes: the subset only reads it."""

    participant = PARTICIPANT

    def __init__(self, bus, loop, msg_type, topic: str, profile, on_message) -> None:
        self._loop = loop
        self._on_message = on_message
        self._waiting = collections.deque(maxlen=_qos.keeps(profile))
        self._waiting_lock = threading.Lock()
        self.closed = False
        super().__init__(bus, None, msg_type, topic, profile)

    def deliver(self, message, info) -> None:
        with self._waiting_lock:
            self._waiting.append(message)
        try:
            self._loop.call_soon_threadsafe(self._take)
        except RuntimeError:                  # the loop is closed: the robot tier is ending
            pass

    def _take(self) -> None:
        if self.closed:
            return
        with self._waiting_lock:
            message = self._waiting.popleft() if self._waiting else None
        if message is not None:
            self._on_message(message)

    def close(self) -> None:
        self.closed = True
        self.destroy_when_not_in_use()


class _Outgoing:
    """A message converted once for every client (rosbridge's ``OutgoingMessage``)."""

    def __init__(self, message) -> None:
        self._message = message
        self._values = None

    def values(self) -> dict:
        if self._values is None:
            self._values = convert.extract_values(self._message)
        return self._values


class _MultiSubscriber:
    """rosbridge's ``MultiSubscriber``: one topic's bus subscription for every client (module docstring)."""

    def __init__(self, bus, loop, topic: str, client_id: str, callback, type_string) -> None:
        types = sorted(bus.topic_types(topic), key=canonical)        # by the string as sent (module docstring)
        if type_string is None and not types:
            raise TopicNotEstablishedException(topic)
        if len(types) > 1:
            _LOGGER.warning(f"More than one topic type detected: {[canonical(t) for t in types]}")
        topic_type = types[0] if types else None
        msg_class = topic_type if type_string is None else message_class(type_string)
        if topic_type is not None and topic_type is not msg_class:
            raise TypeConflictException(topic, canonical(topic_type), canonical(msg_class))
        self._bus = bus
        self._loop = loop
        self.topic = topic
        self.bus_topic = names.resolve(topic)
        self.msg_class = msg_class
        self.durability = _qos.DurabilityPolicy.VOLATILE
        self.reliability = _qos.ReliabilityPolicy.BEST_EFFORT
        profiles = bus.publisher_profiles(self.bus_topic)
        if profiles and all(p.durability == _qos.DurabilityPolicy.TRANSIENT_LOCAL for p in profiles):
            self.durability = _qos.DurabilityPolicy.TRANSIENT_LOCAL
            self.reliability = _qos.ReliabilityPolicy.RELIABLE
        if any(p.reliability == _qos.ReliabilityPolicy.BEST_EFFORT for p in profiles):
            self.reliability = _qos.ReliabilityPolicy.BEST_EFFORT
        self.subscriptions = {client_id: callback}
        self.new_subscriptions: dict = {}
        self.new_reader = None
        self.reader = _Reader(bus, loop, msg_class, self.bus_topic, _profile(self.durability, self.reliability),
                              self._on_message)

    def verify_type(self, type_string: str) -> None:
        if message_class(type_string) is not self.msg_class:
            raise TypeConflictException(self.topic, canonical(self.msg_class), type_string)

    def subscribe(self, client_id: str, callback) -> None:
        self.new_subscriptions[client_id] = callback
        profiles = self._bus.publisher_profiles(self.bus_topic)
        if profiles and all(p.durability == _qos.DurabilityPolicy.TRANSIENT_LOCAL for p in profiles):
            self.durability = _qos.DurabilityPolicy.TRANSIENT_LOCAL
        if any(p.reliability == _qos.ReliabilityPolicy.BEST_EFFORT for p in profiles):
            self.reliability = _qos.ReliabilityPolicy.BEST_EFFORT
        if self.new_reader is None:
            self.new_reader = _Reader(self._bus, self._loop, self.msg_class, self.bus_topic,
                                      _profile(self.durability, self.reliability), self._on_new_message)

    def unsubscribe(self, client_id: str) -> None:
        self.new_subscriptions.pop(client_id, None)
        self.subscriptions.pop(client_id, None)

    def has_subscribers(self) -> bool:
        return bool(self.subscriptions) or bool(self.new_subscriptions)

    def unregister(self) -> None:
        self.reader.close()
        self.subscriptions.clear()
        if self.new_reader is not None:
            self.new_reader.close()
            self.new_reader = None

    def _on_message(self, message, callbacks=None) -> None:
        outgoing = _Outgoing(message)
        for callback in list(self.subscriptions.values() if callbacks is None else callbacks):
            try:
                callback(outgoing)
            except Exception as error:   # noqa: BLE001 - one client's failure is logged, as in rosbridge
                _LOGGER.error(f"Exception calling subscribe callback: {error}")

    def _on_new_message(self, message) -> None:
        self._on_message(message, list(self.new_subscriptions.values()))
        self.subscriptions.update(self.new_subscriptions)
        self.new_subscriptions = {}
        if self.new_reader is not None:
            self.new_reader.close()
            self.new_reader = None


class _Manager:
    """rosbridge's ``SubscriberManager``: the topics the subset holds, for every client of one robot tier."""

    def __init__(self) -> None:
        self.topics: dict[str, _MultiSubscriber] = {}

    def subscribe(self, bus, loop, client_id: str, topic: str, callback, type_string) -> None:
        if topic not in self.topics:
            self.topics[topic] = _MultiSubscriber(bus, loop, topic, client_id, callback, type_string)
        else:
            self.topics[topic].subscribe(client_id, callback)
        if type_string is not None:
            self.topics[topic].verify_type(type_string)

    def unsubscribe(self, client_id: str, topic: str) -> None:
        multi = self.topics.get(topic)
        if multi is None:
            return
        multi.unsubscribe(client_id)
        if not multi.has_subscribers():
            multi.unregister()
            del self.topics[topic]


class _Throttle:
    """rosbridge's ``MessageHandler`` family on the event loop: ``throttle_ms`` 0 and ``queue_length`` 0 pass every
    message; a throttle alone passes a message only ``throttle_ms`` after the last one (leading edge); a queue keeps
    the newest ``queue_length`` and sends the oldest of them once the throttle allows, one at a time."""

    def __init__(self, publish) -> None:
        self._publish = publish
        self._last = 0.0
        self._throttle_s = 0.0
        self._queue = None
        self._wake = asyncio.Event()
        self._drain = None

    def _remaining(self) -> float:
        return max(self._last + self._throttle_s - time.monotonic(), 0.0)

    def _send(self, message) -> None:
        self._last = time.monotonic()
        self._publish(message)

    def configure(self, throttle_ms: int, queue_length: int) -> None:
        self._throttle_s = throttle_ms / 1000.0
        if queue_length > 0:
            self._queue = collections.deque(self._queue or (), maxlen=queue_length)
            if self._drain is None:
                self._drain = asyncio.get_running_loop().create_task(self._drain_queue())
            self._wake.set()
        elif self._queue is not None:
            while self._queue and self._remaining() == 0:     # rosbridge's flush when the queue goes
                self._send(self._queue.popleft())
            self._queue = None
            self.finish()

    def handle(self, message) -> None:
        if self._queue is not None:
            self._queue.append(message)
            self._wake.set()
        elif self._throttle_s <= 0 or self._remaining() == 0:
            self._send(message)

    async def _drain_queue(self) -> None:
        while self._queue is not None:
            if not self._queue:
                self._wake.clear()
                await self._wake.wait()
                continue
            remaining = self._remaining()
            if remaining > 0:
                await asyncio.sleep(remaining)
                continue
            self._send(self._queue.popleft())

    def finish(self) -> None:
        if self._drain is not None:
            self._drain.cancel()
            self._drain = None


class _ClientTopic:
    """rosbridge's ``Subscription``: one client's ids on one topic, merged to one stream."""

    def __init__(self, client: "_Client", topic: str) -> None:
        self._client = client
        self.topic = topic
        self.ids: dict = {}
        self._handler = _Throttle(self._publish)

    def subscribe(self, sid, type_string, throttle_rate, queue_length, compression) -> None:
        self.ids[sid] = {"throttle_rate": throttle_rate, "queue_length": queue_length, "compression": compression}
        self._update()
        self._client.subscribe_on_bus(self.topic, self.on_message, type_string)

    def unsubscribe(self, sid) -> None:
        if sid is None:
            self.ids.clear()
        else:
            self.ids.pop(sid, None)
        if self.ids:
            self._update()

    def _update(self) -> None:
        self._handler.configure(min(i["throttle_rate"] for i in self.ids.values()),
                                min(i["queue_length"] for i in self.ids.values()))

    def on_message(self, outgoing: _Outgoing) -> None:
        self._handler.handle(outgoing)

    def _publish(self, outgoing: _Outgoing) -> None:
        try:
            values = outgoing.values()
        except Exception as error:   # noqa: BLE001 - rosbridge logs a callback that fails
            _LOGGER.error(f"Exception calling subscribe callback: {error}")
            return
        self._client.send({"op": "publish", "topic": self.topic, "msg": values})

    def finish(self) -> None:
        self._handler.finish()


class _Caller(ClientHandle):
    """One ``call_service``'s client on the bus (rosbridge makes one per call); the first response settles it."""

    def __init__(self, bus, loop, srv_type, name: str) -> None:
        self._loop = loop
        self.answer = loop.create_future()
        super().__init__(bus, None, srv_type, name, _qos.QoSProfile(depth=10))

    def deliver(self, response, request_id) -> None:
        try:
            self._loop.call_soon_threadsafe(self._settle, response)
        except RuntimeError:                  # the loop is closed: the robot tier is ending
            pass

    def _settle(self, response) -> None:
        if not self.answer.done():
            self.answer.set_result(response)


class _Client:
    """One WebSocket connection: rosbridge's ``Protocol`` with the subset's operations."""

    def __init__(self, subset: "RosbridgeSubset", bus, ws: web.WebSocketResponse, transport) -> None:
        self._subset = subset
        self._bus = bus
        self._loop = asyncio.get_running_loop()
        self.ws = ws
        self._transport = transport
        self.client_id = str(uuid.uuid4())
        self.topics: dict[str, _ClientTopic] = {}
        self._calls: set = set()
        self._warned: set = set()
        self._malformed = collections.deque()
        self._outbox: collections.deque = collections.deque()
        self._backlog = 0
        self._wake = asyncio.Event()
        self._closing = False
        self._closed = None

    def log(self, level: str, text: str, lid=None) -> None:
        prefix = f"[Client {self.client_id}] [id: {lid}] " if lid is not None else f"[Client {self.client_id}] "
        getattr(_LOGGER, level)(prefix + text)

    async def run(self) -> None:
        writer = self._loop.create_task(self._write())
        try:
            async for message in self.ws:
                if message.type == WSMsgType.TEXT:
                    self.incoming(message.data)
                elif message.type == WSMsgType.BINARY:
                    try:
                        self.incoming(message.data.decode("utf-8"))
                    except UnicodeDecodeError:
                        self.malformed()
                if self._closing:
                    break
            if self._closed is not None:
                await self._closed
        finally:
            writer.cancel()

    def incoming(self, text: str) -> None:
        try:
            message = json.loads(text)
        except (ValueError, RecursionError):     # a value nested deeper than the decoder recurses is no message
            message = None
        if not isinstance(message, dict):
            self.malformed()
            return
        lid = message.get("id")
        op = message.get("op")
        if "op" not in message:
            self.log("error", "Received a message without an op. All messages require 'op' field with value one "
                     f"of: {list(OPERATIONS)}.", lid)
            return
        if not isinstance(op, str) or op not in OPERATIONS:
            if isinstance(op, str) and op in REFUSED:
                if op not in self._warned:
                    self._warned.add(op)
                    self.log("warning", f"the op {op!r} is refused: the robot's rosbridge only subscribes and calls "
                             "services")
                return
            self.log("error", f"Unknown operation: {op}.  Allowed operations: {list(OPERATIONS)}", lid)
            return
        try:
            getattr(self, "op_" + op)(message)
        except Exception as error:   # noqa: BLE001 - rosbridge logs a failed op and answers nothing
            self.log("error", f"{op}: {error}", lid)

    def malformed(self) -> None:
        now = time.monotonic()
        self._malformed.append(now)
        while self._malformed and now - self._malformed[0] > MALFORMED_WINDOW_S:
            self._malformed.popleft()
        if len(self._malformed) >= MALFORMED_LIMIT and not self._closing:
            self.log("warning", f"{MALFORMED_LIMIT} messages that are no JSON object within "
                     f"{MALFORMED_WINDOW_S:.0f} s: the connection is closed")
            self.close(CLOSE_MALFORMED)

    def op_subscribe(self, message: dict) -> None:
        check_fields(message, SUBSCRIBE_FIELDS)
        topic = message["topic"]
        names.resolve(topic)                    # a name rcl refuses holds nothing (``incoming`` logs it)
        compression = message.get("compression", "none")
        if compression != "none" and "compression" not in self._warned:
            self._warned.add("compression")
            self.log("warning", f"compression {compression!r} is served as 'none'")
        if topic not in self.topics:
            self.topics[topic] = _ClientTopic(self, topic)
        self.topics[topic].subscribe(message.get("id"), message.get("type"), message.get("throttle_rate", 0),
                                     message.get("queue_length", 0), compression)
        self.log("info", f"Subscribed to {topic}")

    def subscribe_on_bus(self, topic: str, callback, type_string) -> None:
        self._subset.manager.subscribe(self._bus, self._loop, self.client_id, topic, callback, type_string)

    def op_unsubscribe(self, message: dict) -> None:
        check_fields(message, UNSUBSCRIBE_FIELDS)
        topic = message["topic"]
        held = self.topics.get(topic)
        if held is None:
            return
        held.unsubscribe(message.get("id"))
        if not held.ids:
            self._unregister(topic)
        self.log("info", f"Unsubscribed from {topic}")

    def _unregister(self, topic: str) -> None:
        self._subset.manager.unsubscribe(self.client_id, topic)
        self.topics.pop(topic).finish()

    def op_call_service(self, message: dict) -> None:
        task = self._loop.create_task(self._call(message))
        self._calls.add(task)
        task.add_done_callback(self._calls.discard)

    async def _call(self, message: dict) -> None:
        try:
            check_fields(message, CALL_FIELDS)
        except ArgumentError as error:          # 2.4.2's call thread dies here: no answer
            self.log("error", f"call_service: {error}", message.get("id"))
            return
        service = message["service"]
        cid = message.get("id")
        if cid is None and "#" in service:      # rosbridge's deprecated form /service#id
            cid = service[service.find("#") + 1:]
        try:
            values = await self._call_values(service.split("#", 1)[0], message.get("args", []))
        except asyncio.CancelledError:
            raise
        except Exception as error:   # noqa: BLE001 - the client gets the text, as from rosbridge
            self.log("error", f"call_service {type(error).__name__}: {error}", cid)
            self._answer(cid, service, str(error), False)
            return
        self._answer(cid, service, values, True)

    async def _call_values(self, service: str, args) -> dict:
        name = names.resolve(service, is_service=True)
        srv_type = self._bus.service_type(name)
        if srv_type is None:
            raise InvalidServiceException(name)
        request = srv_type.Request()
        if isinstance(args, list):
            values = dict(zip(request.get_fields_and_field_types(), args))
        elif isinstance(args, dict):
            values = args
        else:
            values = {}
        convert.populate_instance(values, request)
        caller = _Caller(self._bus, self._loop, srv_type, name)
        try:
            caller.send_request(request)
            response = await caller.answer
        finally:
            caller.destroy_when_not_in_use()
        return convert.extract_values(response)

    def _answer(self, cid, service: str, values, result: bool) -> None:
        frame = {"op": "service_response", "service": service, "values": values, "result": result}
        if cid is not None:
            frame["id"] = cid
        self.send(frame)

    def send(self, frame: dict) -> None:
        if self._closing:
            return
        text = dumps(frame)
        self._outbox.append(text)
        self._backlog += len(text)
        self._wake.set()
        if self._backlog > SEND_BACKLOG_BYTES:
            self.log("warning", f"more than {SEND_BACKLOG_BYTES} bytes wait for this client: the connection is "
                     "closed")
            self.close(CLOSE_BACKLOG)

    async def _write(self) -> None:
        while True:
            while self._outbox:
                text = self._outbox.popleft()
                self._backlog -= len(text)
                try:
                    await self.ws.send_str(text)
                except ConnectionError:         # the connection went (or was aborted): the read loop ends it
                    return
            self._wake.clear()
            await self._wake.wait()

    def close(self, code: int) -> asyncio.Task:
        """Close with ``code``: the client's topics go at once (no frame is made for it any more), its close frame
        waits at most ``CLOSE_S`` for the client's answer, then the connection is aborted, which also ends the read
        loop of a client that reads nothing. Answers the closing task."""
        if self._closing:
            return self._closed
        self._closing = True
        self._outbox.clear()
        self._backlog = 0
        for topic in list(self.topics):
            self._unregister(topic)
        self._closed = self._loop.create_task(self._close(code))
        return self._closed

    async def _close(self, code: int) -> None:
        try:
            await asyncio.wait_for(self.ws.close(code=code, drain=False), CLOSE_S)
        except (TimeoutError, ConnectionError):
            pass
        finally:
            if self._transport is not None:
                self._transport.abort()

    def finish(self) -> None:
        """The connection ended: every topic and pending call of this client goes (rosbridge's ``finish``)."""
        for topic in list(self.topics):
            self._unregister(topic)
        for task in list(self._calls):
            task.cancel()


class RosbridgeSubset:
    """The subset's WebSocket endpoint; ``bus_of()`` answers the live context's bus, or ``None`` before
    ``rclpy.init()`` and after the shutdown (then a connection is answered 503)."""

    def __init__(self, bus_of) -> None:
        self._bus_of = bus_of
        self.manager = _Manager()
        self.clients: set[_Client] = set()

    async def handle(self, request: web.Request) -> web.StreamResponse:
        bus = self._bus_of()
        if bus is None:
            raise web.HTTPServiceUnavailable()
        ws = web.WebSocketResponse(compress=False, max_msg_size=MAX_FRAME_BYTES)
        await ws.prepare(request)
        client = _Client(self, bus, ws, request.transport)
        self.clients.add(client)
        _LOGGER.info(f"Client connected. {len(self.clients)} clients total.")
        try:
            await client.run()
        finally:
            self.clients.discard(client)
            client.finish()
            _LOGGER.info(f"Client disconnected. {len(self.clients)} clients total.")
        return ws

    async def close_all(self) -> None:
        await asyncio.gather(*(client.close(CLOSE_GOING_AWAY) for client in list(self.clients)))
