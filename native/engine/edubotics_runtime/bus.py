# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The in-process bus of one context: topics with rmw's queue and latching rules, services and clients (spec C,
C4-04; Appendix 1 R9a, R9b, R9e, R18, R19).

A topic carries one type within one participant: a publisher or a subscription of another type than the topic's
live entities of its participant is refused with rmw's ``RCLError``, as Fast-DDS refuses it within one participant
(scenario ``topic_type_mismatch``). Every entity the context's nodes create is of ONE participant (``participant``
``None``); the robot tier's rosbridge subset and MJPEG source stand for processes of their own in ROS, so their
handles name another participant (C4-06), where a topic may carry another type, as it may across DDS participants.
A publisher matches every subscription of its topic, its type and compatible QoS (``qos.compatible``); its
``publish`` hands each matched subscription its own typed copy (``wire.copy``: the message as the wire would
deliver it, or a refusal naming the field), returns without waiting for any subscriber (Appendix 1 A1 rule 4: the
arm link's reader thread and the calibration threads publish from outside the executor) and wakes the wait
sets blocked on those subscriptions. A subscription queue keeps the newest ``depth`` messages (KEEP_LAST drops
the oldest). A TRANSIENT_LOCAL writer keeps its newest ``depth`` messages and replays the newest min(writer
depth, reader depth) to a TRANSIENT_LOCAL RELIABLE reader when it matches (``qos.receives_history``); a VOLATILE
or BEST_EFFORT reader gets nothing from before it existed (R18: there is no discovery, a subscription exists from
its creation). ``get_subscription_count`` counts the matched subscriptions.

A service request goes to every live server of the name (as a DDS request topic does) and a response to the
client that sent it; the client keeps the first response per sequence number. The request and the response are
typed copies too.

Runtime-only graph reads (Appendix 1 A1 rule 4; the subset's ``get_topic_names_and_types``,
``get_publishers_info_by_topic`` and ``get_service_names_and_types``): ``topic_types``, ``publisher_profiles`` and
``service_type`` answer every participant's live entities.
"""

from __future__ import annotations

import collections
import itertools
import threading
import time

from edubotics_runtime import qos as _qos
from edubotics_runtime import wire
from edubotics_runtime.errors import RCLError
from edubotics_runtime.handle import Handle, WaitableHandle

_WRITERS = itertools.count(1)


class _Queue:
    """A bounded FIFO (``None``: unbounded) that drops its oldest entry when full."""

    def __init__(self, depth) -> None:
        self._items = collections.deque(maxlen=depth)
        self._lock = threading.Lock()

    def push(self, item) -> None:
        with self._lock:
            self._items.append(item)

    def pop(self):
        with self._lock:
            return self._items.popleft() if self._items else None

    def __bool__(self) -> bool:
        with self._lock:
            return bool(self._items)


class PublisherHandle(Handle):
    """``_rclpy.Publisher``."""

    participant = None

    def __init__(self, bus: "Bus", node_handle, msg_type, topic: str, profile) -> None:
        super().__init__()
        self._bus = bus
        self._node = node_handle
        self.msg_type = msg_type
        self.topic = topic
        self.qos = profile
        self._sequence = itertools.count(1)
        self._history = collections.deque(maxlen=_qos.keeps(profile)) if _qos.latches(profile) else None
        self._history_lock = threading.Lock()
        bus.add_publisher(self)

    def publish(self, message) -> None:
        if not self._bus.context.ok():
            raise RCLError("Failed to publish: publisher's context is invalid")
        sent = wire.copy(message)
        info = {"source_timestamp": time.time_ns(), "publication_sequence_number": next(self._sequence)}
        if self._history is not None:
            with self._history_lock:
                self._history.append((sent, info))
        for subscription in self._bus.matched_subscriptions(self):
            subscription.deliver(sent, info)

    def latched(self, reader_depth) -> list:
        """The newest min(writer depth, reader depth) messages a late TRANSIENT_LOCAL reader receives."""
        with self._history_lock:
            history = list(self._history or ())
        return history if reader_depth is None else history[-reader_depth:]

    def get_subscription_count(self) -> int:
        return len(self._bus.matched_subscriptions(self))

    def get_topic_name(self) -> str:
        return self.topic

    def _destroy(self) -> None:
        self._bus.remove_publisher(self)


class SubscriptionHandle(WaitableHandle):
    """``_rclpy.Subscription``. ``at_once``, which rclpy does not have, is for whoever must tell the sender what became of its
    message: it is asked in the publisher's own thread, before ``publish`` returns, and with ``True`` the message is dealt with.
    It gets the message the other readers get, so it changes nothing in it; what it raises, ``publish`` raises."""

    participant = None
    at_once = None

    def __init__(self, bus: "Bus", node_handle, msg_type, topic: str, profile) -> None:
        super().__init__()
        self._bus = bus
        self._node = node_handle
        self.msg_type = msg_type
        self.topic = topic
        self.qos = profile
        self._queue = _Queue(_qos.keeps(profile))
        bus.add_subscription(self)

    def deliver(self, message, info) -> None:
        if self.at_once is not None and self.at_once(message):
            return
        self._queue.push((wire.copy(message), {**info, "received_timestamp": time.time_ns(),
                                               "reception_sequence_number": None}))
        self._notify()

    def has_data(self) -> bool:
        return bool(self._queue)

    def take_message(self, msg_type, raw: bool):
        if raw:
            raise NotImplementedError("raw subscriptions are not served by the EduBotics runtime")
        return self._queue.pop()

    def get_publisher_count(self) -> int:
        return self._bus.publisher_count(self)

    def get_topic_name(self) -> str:
        return self.topic

    def _destroy(self) -> None:
        self._bus.remove_subscription(self)


class RequestId:
    """``rmw_request_id_t``: the writer (a client) and its sequence number."""

    __slots__ = ("writer_guid", "sequence_number")

    def __init__(self, writer_guid: int, sequence_number: int) -> None:
        self.writer_guid = writer_guid
        self.sequence_number = sequence_number


class ServiceInfo:
    """``rmw_service_info_t``: what a taken request or response carries."""

    __slots__ = ("request_id", "source_timestamp", "received_timestamp")

    def __init__(self, request_id: RequestId, source_timestamp: int) -> None:
        self.request_id = request_id
        self.source_timestamp = source_timestamp
        self.received_timestamp = time.time_ns()


class ServiceHandle(WaitableHandle):
    """``_rclpy.Service``."""

    def __init__(self, bus: "Bus", node_handle, srv_type, name: str, profile) -> None:
        super().__init__()
        self._bus = bus
        self._node = node_handle
        self.srv_type = srv_type
        self.name = name
        self.qos = profile
        self._requests = _Queue(_qos.keeps(profile))
        bus.add_service(self)

    def deliver(self, request, request_id: RequestId, sent_at: int) -> None:
        self._requests.push((wire.copy(request), ServiceInfo(request_id, sent_at)))
        self._notify()

    def has_data(self) -> bool:
        return bool(self._requests)

    def service_take_request(self, request_type):
        taken = self._requests.pop()
        return (None, None) if taken is None else taken

    def service_send_response(self, response, request_id: RequestId) -> None:
        self._bus.respond(wire.copy(response), request_id)

    def _destroy(self) -> None:
        self._bus.remove_service(self)


class ClientHandle(WaitableHandle):
    """``_rclpy.Client``."""

    def __init__(self, bus: "Bus", node_handle, srv_type, name: str, profile) -> None:
        super().__init__()
        self._bus = bus
        self._node = node_handle
        self.srv_type = srv_type
        self.service_name = name
        self.qos = profile
        self.guid = next(_WRITERS)
        self._sequence = itertools.count(1)
        self._responses = _Queue(None)
        bus.add_client(self)

    def send_request(self, request) -> int:
        sequence = next(self._sequence)
        self._bus.request(self.service_name, wire.copy(request), RequestId(self.guid, sequence))
        return sequence

    def service_server_is_available(self) -> bool:
        return self._bus.has_service(self.service_name)

    def deliver(self, response, request_id: RequestId) -> None:
        self._responses.push((ServiceInfo(request_id, time.time_ns()), response))
        self._notify()

    def has_data(self) -> bool:
        return bool(self._responses)

    def take_response(self, response_type):
        taken = self._responses.pop()
        return (None, None) if taken is None else taken

    def _destroy(self) -> None:
        self._bus.remove_client(self)


class Bus:
    """The topics, services and clients of one context."""

    def __init__(self, context_handle) -> None:
        self.context = context_handle
        self._lock = threading.Lock()
        self._publishers: dict[str, list] = collections.defaultdict(list)
        self._subscriptions: dict[str, list] = collections.defaultdict(list)
        self._services: dict[str, list] = collections.defaultdict(list)
        self._clients: dict[int, ClientHandle] = {}

    @staticmethod
    def _match(publisher, subscription) -> bool:
        """The same type (across participants a topic may carry two, which DDS never matches) and compatible QoS."""
        return publisher.msg_type is subscription.msg_type and _qos.compatible(publisher.qos, subscription.qos)

    def _other_type(self, topic: str, msg_type, participant) -> bool:
        """Whether a live entity of ``topic`` in ``participant`` carries another type (DDS has one type per topic and
        participant)."""
        return any(entity.msg_type is not msg_type and entity.participant == participant
                   for entity in self._publishers[topic] + self._subscriptions[topic])

    def add_publisher(self, publisher) -> None:
        with self._lock:
            if self._other_type(publisher.topic, publisher.msg_type, publisher.participant):
                package, name = publisher.msg_type.__module__.split(".")[0], publisher.msg_type.__name__
                raise RCLError(f"Failed to create publisher: create_publisher() called for existing topic name "
                               f"rt{publisher.topic} with incompatible type {package}::msg::dds_::{name}_")
            self._publishers[publisher.topic].append(publisher)

    def remove_publisher(self, publisher) -> None:
        with self._lock:
            self._publishers[publisher.topic].remove(publisher)

    def add_subscription(self, subscription) -> None:
        with self._lock:
            if self._other_type(subscription.topic, subscription.msg_type, subscription.participant):
                raise RCLError("Failed to create subscription: invalid allocator")
            self._subscriptions[subscription.topic].append(subscription)
            writers = [p for p in self._publishers[subscription.topic] if self._match(p, subscription)]
        if _qos.receives_history(subscription.qos):
            for writer in writers:
                for message, info in writer.latched(_qos.keeps(subscription.qos)):
                    subscription.deliver(message, info)

    def remove_subscription(self, subscription) -> None:
        with self._lock:
            self._subscriptions[subscription.topic].remove(subscription)

    def matched_subscriptions(self, publisher) -> list:
        with self._lock:
            return [s for s in self._subscriptions[publisher.topic] if self._match(publisher, s)]

    def publisher_count(self, subscription) -> int:
        with self._lock:
            return sum(1 for p in self._publishers[subscription.topic] if self._match(p, subscription))

    def topic_publisher_count(self, topic: str) -> int:
        """Every live publisher of ``topic``, whatever its QoS (rcl's ``rcl_count_publishers`` over the graph)."""
        with self._lock:
            return len(self._publishers.get(topic, ()))

    def topic_types(self, topic: str) -> list:
        """The types of ``topic``'s live publishers and subscriptions, every participant's, each once, in their
        order of creation."""
        with self._lock:
            entities = list(self._publishers.get(topic, ())) + list(self._subscriptions.get(topic, ()))
        return list(dict.fromkeys(entity.msg_type for entity in entities))

    def publisher_profiles(self, topic: str) -> list:
        """The QoS profile of each live publisher of ``topic``, in their order of creation."""
        with self._lock:
            return [publisher.qos for publisher in self._publishers.get(topic, ())]

    def service_type(self, name: str):
        """The service type of the oldest live server of ``name``, or ``None`` when none serves it."""
        with self._lock:
            servers = self._services.get(name, ())
            return servers[0].srv_type if servers else None

    def add_service(self, service) -> None:
        with self._lock:
            self._services[service.name].append(service)

    def remove_service(self, service) -> None:
        with self._lock:
            self._services[service.name].remove(service)

    def has_service(self, name: str) -> bool:
        with self._lock:
            return bool(self._services[name])

    def add_client(self, client) -> None:
        with self._lock:
            self._clients[client.guid] = client

    def remove_client(self, client) -> None:
        with self._lock:
            self._clients.pop(client.guid, None)

    def request(self, name: str, request, request_id: RequestId) -> None:
        with self._lock:
            servers = list(self._services[name])
        sent_at = time.time_ns()
        for server in servers:
            server.deliver(request, request_id, sent_at)

    def respond(self, response, request_id: RequestId) -> None:
        with self._lock:
            client = self._clients.get(request_id.writer_guid)
        if client is not None:
            client.deliver(response, request_id)
