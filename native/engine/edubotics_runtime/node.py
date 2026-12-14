# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The node (spec C, C4-04; Appendix 1 A1 rule 3): rclpy 7.1.4's ``Node`` narrowed to what the package calls.

What the vendored executor reads is rclpy's: the entity collections in creation order (``timers``,
``subscriptions``, ``guards``, ``clients``, ``services``, ``waitables``), one ``MutuallyExclusiveCallbackGroup``
per node as the default group (R1), ``add_entity`` on the group of every entity, and the settable
``executor`` property ``add_node`` calls. The namespace is ``/``. A public name of rclpy's ``Node`` the runtime
does not serve raises ``NotImplementedError`` naming it (never a silent no-op); any other name raises
``AttributeError`` as usual.

Runtime-only (A1 rule 4): a node registered with ``cospin.register(node, with_node=name)`` contributes its
entities to the collections of the live node called ``name`` (so whichever executor spins that node spins it,
and it leaves with it), and its ``executor`` is that node's.
"""

from __future__ import annotations

from edubotics_runtime import names as _names
from edubotics_runtime import qos as _qos
from edubotics_runtime.bus import ClientHandle, PublisherHandle, ServiceHandle, SubscriptionHandle
from edubotics_runtime.clock import Clock, ClockType, S_TO_NS
from edubotics_runtime.entities import Client, Publisher, Service, Subscription
from edubotics_runtime.errors import NotInitializedException, not_served
from edubotics_runtime.guard_condition import GuardCondition
from edubotics_runtime.handle import Handle
from edubotics_runtime.logger import Logger
from edubotics_runtime.parameters import Parameters, overrides
from edubotics_runtime.rclpy_api import refuse
from edubotics_runtime.timer import Timer


class NodeHandle(Handle):
    """``_rclpy.Node``: the node's name in its context."""

    def __init__(self, name: str, context_handle) -> None:
        super().__init__()
        self.__name = name
        self.context = context_handle

    def get_node_name(self) -> str:
        return self.__name

    def get_namespace(self) -> str:
        return "/"


class Node:
    """rclpy's ``rclpy.node.Node``."""

    def __init__(self, node_name: str, *, context=None, cli_args=None, namespace=None,
                 use_global_arguments: bool = True, enable_rosout: bool = True,
                 start_parameter_services: bool = True, parameter_overrides=None,
                 allow_undeclared_parameters: bool = False,
                 automatically_declare_parameters_from_overrides: bool = False,
                 enable_logger_service: bool = False) -> None:
        from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
        from edubotics_runtime.context import get_default_context
        if namespace not in (None, "", "/"):
            raise not_served("Node", "namespace")
        for option, value in (("cli_args", cli_args), ("parameter_overrides", parameter_overrides)):
            if value:
                raise not_served("Node", option)
        for option, value in (("allow_undeclared_parameters", allow_undeclared_parameters),
                              ("automatically_declare_parameters_from_overrides",
                               automatically_declare_parameters_from_overrides)):
            if value:
                raise not_served("Node", option)
        self._context = get_default_context() if context is None else context
        self._publishers: list = []
        self._subscriptions: list = []
        self._clients: list = []
        self._services: list = []
        self._timers: list = []
        self._guards: list = []
        self._default_callback_group = MutuallyExclusiveCallbackGroup()
        self.__executor_weakref = None
        self.__cospun_with = None
        self.__name = node_name
        if not self._context.ok():
            raise NotInitializedException("cannot create node")
        with self._context.handle:
            self.__node = NodeHandle(node_name, self._context.handle)
            self._context.handle.add_node(self)
        self._logger = Logger(node_name)
        self._clock = Clock(clock_type=ClockType.ROS_TIME)
        self.__parameters = Parameters(overrides(self._context.handle.parameter_files, node_name))

    def _register_cospin(self, host_name: str) -> None:
        """Spin with the node called ``host_name`` (``cospin.register``; runtime-only)."""
        if self.__executor_weakref is not None:
            raise RuntimeError(f"node {self.__name!r} is already added to an executor")
        self.__cospun_with = host_name
        self._context.handle.register_cospin(self, host_name)
        host = self._context.find_node(host_name)
        if host is not None:
            host._wake_executor()

    def __getattr__(self, name: str):
        refuse("Node", name)

    # --- what the vendored executor reads ------------------------------------------------------------------

    def __cospun(self) -> list:
        return self._context.handle.cospun_with(self.__name)

    def __collection(self, attribute: str):
        yield from getattr(self, attribute)
        for node in self.__cospun():
            yield from getattr(node, attribute)

    @property
    def publishers(self):
        yield from self.__collection("_publishers")

    @property
    def subscriptions(self):
        yield from self.__collection("_subscriptions")

    @property
    def clients(self):
        yield from self.__collection("_clients")

    @property
    def services(self):
        yield from self.__collection("_services")

    @property
    def timers(self):
        yield from self.__collection("_timers")

    @property
    def guards(self):
        yield from self.__collection("_guards")

    @property
    def waitables(self):
        yield from ()

    @property
    def executor(self):
        if self.__cospun_with is not None:
            host = self._context.find_node(self.__cospun_with)
            return None if host is None else host.executor
        return self.__executor_weakref() if self.__executor_weakref else None

    @executor.setter
    def executor(self, new_executor) -> None:
        import weakref
        if self.__cospun_with is not None:
            if new_executor is not None:    # the vendored add_node added it before it set this property: undo that
                with new_executor._nodes_lock:
                    new_executor._nodes.discard(self)
            raise RuntimeError(f"node {self.__name!r} spins with {self.__cospun_with!r} (cospin.register): it "
                               "is never added to an executor itself")
        current = self.executor
        if current == new_executor:
            return
        if current is not None:
            current.remove_node(self)
        if new_executor is None:
            self.__executor_weakref = None
        else:
            new_executor.add_node(self)
            self.__executor_weakref = weakref.ref(new_executor)

    def _wake_executor(self) -> None:
        executor = self.executor
        if executor:
            executor.wake()

    @property
    def context(self):
        return self._context

    @property
    def default_callback_group(self):
        return self._default_callback_group

    @property
    def handle(self):
        return self.__node

    @handle.setter
    def handle(self, value) -> None:
        raise AttributeError("handle cannot be modified after node creation")

    # --- identity, clock, logger, parameters ---------------------------------------------------------------

    def get_name(self) -> str:
        with self.handle:
            return self.handle.get_node_name()

    def get_namespace(self) -> str:
        with self.handle:
            return self.handle.get_namespace()

    def get_clock(self) -> Clock:
        return self._clock

    def get_logger(self) -> Logger:
        return self._logger

    def declare_parameter(self, name: str, value=None, descriptor=None, ignore_override: bool = False):
        if descriptor is not None:
            raise not_served("Node.declare_parameter", "descriptor")
        return self.__parameters.declare(name, value, ignore_override)

    def has_parameter(self, name: str) -> bool:
        return self.__parameters.has(name)

    def get_parameter(self, name: str):
        return self.__parameters.get(name)

    # --- entities -------------------------------------------------------------------------------------------

    def __add(self, collection: list, entity, callback_group=None):
        if callback_group is not None:
            callback_group.add_entity(entity)
        collection.append(entity)
        self._wake_executor()
        return entity

    def create_publisher(self, msg_type, topic: str, qos_profile, *, callback_group=None,
                         event_callbacks=None, qos_overriding_options=None):
        for option, value in (("event_callbacks", event_callbacks), ("qos_overriding_options", qos_overriding_options)):
            if value is not None:
                raise not_served("Node.create_publisher", option)
        profile = _qos.from_qos_or_depth(qos_profile)
        callback_group = callback_group or self.default_callback_group
        with self.handle:
            handle = PublisherHandle(self._context.handle.bus, self.handle, msg_type, _names.resolve(topic), profile)
        return self.__add(self._publishers, Publisher(handle, msg_type, topic, profile, callback_group))

    def create_subscription(self, msg_type, topic: str, callback, qos_profile, *, callback_group=None,
                            event_callbacks=None, qos_overriding_options=None, raw: bool = False):
        for option, value in (("event_callbacks", event_callbacks), ("qos_overriding_options", qos_overriding_options)):
            if value is not None:
                raise not_served("Node.create_subscription", option)
        profile = _qos.from_qos_or_depth(qos_profile)
        callback_group = callback_group or self.default_callback_group
        with self.handle:
            handle = SubscriptionHandle(self._context.handle.bus, self.handle, msg_type, _names.resolve(topic),
                                        profile)
        subscription = Subscription(handle, msg_type, topic, callback, callback_group, profile, raw)
        return self.__add(self._subscriptions, subscription, callback_group)

    def create_client(self, srv_type, srv_name: str, *, qos_profile=None, callback_group=None):
        profile = qos_profile if qos_profile is not None else _qos.QoSProfile(depth=10)
        callback_group = callback_group or self.default_callback_group
        with self.handle:
            handle = ClientHandle(self._context.handle.bus, self.handle, srv_type,
                                  _names.resolve(srv_name, is_service=True), profile)
        client = Client(self.context, handle, srv_type, srv_name, profile, callback_group)
        return self.__add(self._clients, client, callback_group)

    def create_service(self, srv_type, srv_name: str, callback, *, qos_profile=None, callback_group=None):
        profile = qos_profile if qos_profile is not None else _qos.QoSProfile(depth=10)
        callback_group = callback_group or self.default_callback_group
        with self.handle:
            handle = ServiceHandle(self._context.handle.bus, self.handle, srv_type,
                                   _names.resolve(srv_name, is_service=True), profile)
        service = Service(handle, srv_type, srv_name, callback, callback_group, profile)
        return self.__add(self._services, service, callback_group)

    def create_timer(self, timer_period_sec: float, callback, callback_group=None, clock=None,
                     autostart: bool = True) -> Timer:
        callback_group = callback_group or self.default_callback_group
        timer = Timer(callback, callback_group, int(float(timer_period_sec) * S_TO_NS),
                      self._clock if clock is None else clock, context=self.context, autostart=autostart)
        return self.__add(self._timers, timer, callback_group)

    def create_guard_condition(self, callback, callback_group=None) -> GuardCondition:
        callback_group = callback_group or self.default_callback_group
        guard = GuardCondition(callback, callback_group, context=self.context)
        return self.__add(self._guards, guard, callback_group)

    def __destroy(self, collection: list, entity) -> bool:
        if entity not in collection:
            return False
        collection.remove(entity)
        entity.destroy()
        self._wake_executor()
        return True

    def destroy_publisher(self, publisher) -> bool:
        return self.__destroy(self._publishers, publisher)

    def destroy_subscription(self, subscription) -> bool:
        return self.__destroy(self._subscriptions, subscription)

    def destroy_client(self, client) -> bool:
        return self.__destroy(self._clients, client)

    def destroy_service(self, service) -> bool:
        return self.__destroy(self._services, service)

    def destroy_timer(self, timer) -> bool:
        return self.__destroy(self._timers, timer)

    def destroy_guard_condition(self, guard) -> bool:
        return self.__destroy(self._guards, guard)

    def count_publishers(self, topic_name: str) -> int:
        """The publishers of ``topic_name`` (resolved like every name) in this context, of every node, this one's
        included (scenario ``count_publishers``)."""
        return self._context.handle.bus.topic_publisher_count(_names.resolve(topic_name))

    def destroy_node(self) -> None:
        for collection in (self._publishers, self._subscriptions, self._clients, self._services, self._timers,
                           self._guards):
            while collection:
                self.__destroy(collection, collection[0])
        if self.__cospun_with is not None:
            self._context.handle.unregister_cospin(self)
        self._context.handle.remove_node(self)
        self.__node.destroy_when_not_in_use()
        self._wake_executor()
