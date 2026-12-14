# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""rclpy's ``Publisher``, ``Subscription``, ``Service`` and ``Client`` over the bus's handles (spec C, C4-04).

Each carries what the vendored executor reads (``handle``, ``callback``, ``callback_group``,
``_executor_event``, a subscription's ``msg_type``, ``raw`` and ``_callback_type``, a service's and a client's
``srv_type``, a client's ``get_pending_request``) and the methods the package calls. A future comes from the
vendored ``rclpy.task``.
"""

from __future__ import annotations

import enum
import inspect
import threading
import time

from edubotics_runtime.bus import ServiceInfo
from edubotics_runtime.rclpy_api import refuse


class Publisher:
    """rclpy's ``rclpy.publisher.Publisher``."""

    def __getattr__(self, name: str):
        refuse("Publisher", name)

    def __init__(self, publisher_impl, msg_type, topic: str, qos_profile, callback_group) -> None:
        self.__publisher = publisher_impl
        self.msg_type = msg_type
        self.topic = topic
        self.qos_profile = qos_profile
        self.event_handlers = []

    def publish(self, msg) -> None:
        with self.handle:
            if isinstance(msg, self.msg_type):
                self.__publisher.publish(msg)
            elif isinstance(msg, bytes):
                raise NotImplementedError("raw publishing is not served by the EduBotics runtime")
            else:
                raise TypeError("Expected {}, got {}".format(self.msg_type, type(msg)))

    def get_subscription_count(self) -> int:
        with self.handle:
            return self.__publisher.get_subscription_count()

    @property
    def topic_name(self) -> str:
        with self.handle:
            return self.__publisher.get_topic_name()

    @property
    def handle(self):
        return self.__publisher

    def destroy(self) -> None:
        self.__publisher.destroy_when_not_in_use()


class Subscription:
    """rclpy's ``rclpy.subscription.Subscription``."""

    def __getattr__(self, name: str):
        refuse("Subscription", name)

    class CallbackType(enum.Enum):
        MessageOnly = 0
        WithMessageInfo = 1

    def __init__(self, subscription_impl, msg_type, topic: str, callback, callback_group, qos_profile,
                 raw: bool) -> None:
        self.__subscription = subscription_impl
        self.msg_type = msg_type
        self.topic = topic
        self.callback = callback
        self.callback_group = callback_group
        self._executor_event = False
        self.qos_profile = qos_profile
        self.raw = raw
        self.event_handlers = []

    def get_publisher_count(self) -> int:
        with self.handle:
            return self.__subscription.get_publisher_count()

    @property
    def handle(self):
        return self.__subscription

    def destroy(self) -> None:
        self.handle.destroy_when_not_in_use()

    @property
    def topic_name(self) -> str:
        with self.handle:
            return self.__subscription.get_topic_name()

    @property
    def callback(self):
        return self._callback

    @callback.setter
    def callback(self, value) -> None:
        self._callback = value
        self._callback_type = Subscription.CallbackType.MessageOnly
        try:
            inspect.signature(value).bind(object())
            return
        except TypeError:
            pass
        try:
            inspect.signature(value).bind(object(), object())
            self._callback_type = Subscription.CallbackType.WithMessageInfo
        except TypeError:
            raise RuntimeError("Subscription.__init__(): callback should be either be callable with one "
                               "argument(to get only the message) or two (to get message and message info)")


class Service:
    """rclpy's ``rclpy.service.Service``."""

    def __getattr__(self, name: str):
        refuse("Service", name)

    def __init__(self, service_impl, srv_type, srv_name: str, callback, callback_group, qos_profile) -> None:
        self.__service = service_impl
        self.srv_type = srv_type
        self.srv_name = srv_name
        self.callback = callback
        self.callback_group = callback_group
        self._executor_event = False
        self.qos_profile = qos_profile

    def send_response(self, response, header) -> None:
        if not isinstance(response, self.srv_type.Response):
            raise TypeError()
        with self.handle:
            if not isinstance(header, ServiceInfo):
                raise TypeError()
            self.__service.service_send_response(response, header.request_id)

    @property
    def handle(self):
        return self.__service

    def destroy(self) -> None:
        self.__service.destroy_when_not_in_use()


class Client:
    """rclpy's ``rclpy.client.Client``: ``call_async``, ``wait_for_service`` and what the executor needs."""

    def __getattr__(self, name: str):
        refuse("Client", name)

    def __init__(self, context, client_impl, srv_type, srv_name: str, qos_profile, callback_group) -> None:
        self.context = context
        self.__client = client_impl
        self.srv_type = srv_type
        self.srv_name = srv_name
        self.qos_profile = qos_profile
        self._pending_requests: dict = {}
        self.callback_group = callback_group
        self._executor_event = False
        self._lock = threading.Lock()

    def call_async(self, request):
        from rclpy.task import Future
        if not isinstance(request, self.srv_type.Request):
            raise TypeError()
        with self._lock:
            with self.handle:
                sequence_number = self.__client.send_request(request)
            if sequence_number in self._pending_requests:
                raise RuntimeError(f"Sequence ({sequence_number}) conflicts with pending request")
            future = Future()
            self._pending_requests[sequence_number] = future
            future.add_done_callback(self.remove_pending_request)
        return future

    def get_pending_request(self, sequence_number: int):
        with self._lock:
            return self._pending_requests[sequence_number]

    def remove_pending_request(self, future) -> None:
        with self._lock:
            for sequence, pending in self._pending_requests.items():
                if future is pending:
                    del self._pending_requests[sequence]
                    break

    def service_is_ready(self) -> bool:
        with self.handle:
            return self.__client.service_server_is_available()

    def wait_for_service(self, timeout_sec=None) -> bool:
        """rclpy 7.1.4's own polling: 0.25 s steps until a server exists or the timeout is used up."""
        sleep_time = 0.25
        if timeout_sec is None:
            timeout_sec = float("inf")
        while self.context.ok() and not self.service_is_ready() and timeout_sec > 0.0:
            time.sleep(sleep_time)
            timeout_sec -= sleep_time
        return self.service_is_ready()

    @property
    def handle(self):
        return self.__client

    def destroy(self) -> None:
        self.__client.destroy_when_not_in_use()
