# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The context: init and shutdown, the default context, and what one context holds (spec C, C4-04).

``Context`` behaves as rclpy 7.1.4's (``init`` once, ``ok``, ``shutdown`` raising when not initialised,
``try_shutdown``, ``on_shutdown`` callbacks), and the module functions as ``rclpy.utilities``': ``shutdown()``
and ``try_shutdown()`` of the default context leave a fresh, uninitialised default context behind (CONFIRMED in
the reference image). A shutdown runs the ``on_shutdown`` callbacks, among them each executor's ``wake``, so
every waiting ``spin`` and ``spin_once`` ends exactly as under rclpy (whose SIGINT handler wakes them through
their signal-handler guard conditions instead): the vendored ``SingleThreadedExecutor`` raises
``ExternalShutdownException`` from a wait the shutdown ended, and a wait set or timer made after it raises
``RCLError`` (Appendix 1 R14).

``ContextHandle`` holds the context's bus (``bus.Bus``), its deadline threads, its live nodes by name (unique
per context, Appendix 1 R12; ``Context.find_node`` is runtime-only, A1 rule 4), the nodes registered to spin
with another (``cospin``) and the ``--params-file`` list of ``rclpy.init(args=...)``.
"""

from __future__ import annotations

import itertools
import sys
import threading
import weakref
from inspect import ismethod
from weakref import WeakMethod

from edubotics_runtime.deadline import DeadlineService
from edubotics_runtime.handle import Handle
from edubotics_runtime.parameters import check_files

_CONTEXTS = itertools.count(1)


def parse_ros_arguments(args) -> list[str]:
    """The ``--params-file`` paths of ``args`` (what follows ``--ros-args``); any other ROS argument is refused."""
    args = list(args)
    if "--ros-args" not in args:
        return []
    files, rest = [], args[args.index("--ros-args") + 1:]
    while rest:
        token = rest.pop(0)
        if token == "--":
            break
        if token == "--params-file" and rest:
            files.append(rest.pop(0))
        else:
            raise NotImplementedError(f"the ROS argument {token!r} is not served by the EduBotics runtime "
                                      "(spec C, Appendix 1 A1 rule 6)")
    return files


class ContextHandle(Handle):
    """``_rclpy.Context``: the state behind one initialised context."""

    def __init__(self, args) -> None:
        super().__init__()
        self._state_lock = threading.Lock()
        self._ok = True
        self.parameter_files = parse_ros_arguments(args)
        check_files(self.parameter_files)
        self.deadlines = DeadlineService(str(next(_CONTEXTS)))
        self._nodes: dict[str, weakref.ref] = {}
        self._cospin: dict[str, list] = {}
        from edubotics_runtime.bus import Bus
        self.bus = Bus(self)

    def ok(self) -> bool:
        with self._state_lock:
            return self._ok

    def get_domain_id(self) -> int:
        return 0

    def shutdown(self) -> None:
        with self._state_lock:
            self._ok = False
        self.deadlines.close()

    def add_node(self, node) -> None:
        name = node.get_name()
        with self._state_lock:
            other = self._nodes.get(name)
            if other is not None and other() is not None:
                raise RuntimeError(f"a node named {name!r} already exists in this context: names are unique per "
                                   "context (spec C, Appendix 1 R12)")
            self._nodes[name] = weakref.ref(node)

    def remove_node(self, node) -> None:
        with self._state_lock:
            ref = self._nodes.get(node.get_name())
            if ref is not None and ref() is node:
                del self._nodes[node.get_name()]

    def find_node(self, name: str):
        with self._state_lock:
            ref = self._nodes.get(name)
        return None if ref is None else ref()

    def register_cospin(self, node, host_name: str) -> None:
        with self._state_lock:
            self._cospin.setdefault(host_name, []).append(node)

    def unregister_cospin(self, node) -> None:
        with self._state_lock:
            for nodes in self._cospin.values():
                if node in nodes:
                    nodes.remove(node)

    def cospun_with(self, host_name: str) -> list:
        with self._state_lock:
            return list(self._cospin.get(host_name, ()))


class Context:
    """rclpy's ``rclpy.context.Context``."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._callbacks: list = []
        self.__context = None

    @property
    def handle(self):
        return self.__context

    def destroy(self) -> None:
        if self.__context:
            self.__context.destroy_when_not_in_use()

    def init(self, args=None, *, initialize_logging: bool = True, domain_id=None) -> None:
        with self._lock:
            if domain_id is not None and domain_id < 0:
                raise RuntimeError(f"Domain id ({domain_id}) should not be lower than zero.")
            if self.__context is not None:
                raise RuntimeError("Context.init() must only be called once")
            self.__context = ContextHandle(args if args is not None else sys.argv)

    def ok(self) -> bool:
        with self._lock:
            if self.__context is None:
                return False
            with self.__context:
                return self.__context.ok()

    def _call_on_shutdown_callbacks(self) -> None:
        for entry in self._callbacks:
            callback = entry() if isinstance(entry, WeakMethod) else entry
            if callback is not None:
                callback()
        self._callbacks = []

    def shutdown(self) -> None:
        if self.__context is None:
            raise RuntimeError("Context must be initialized before it can be shutdown")
        with self.__context, self._lock:
            self.__context.shutdown()
            self._call_on_shutdown_callbacks()

    def try_shutdown(self) -> None:
        if self.__context is None:
            return
        with self.__context, self._lock:
            if self.__context.ok():
                self.__context.shutdown()
                self._call_on_shutdown_callbacks()

    def _remove_callback(self, weak_method) -> None:
        self._callbacks.remove(weak_method)

    def on_shutdown(self, callback) -> None:
        if not callable(callback):
            raise TypeError("callback should be a callable, got {}", type(callback))
        entry = WeakMethod(callback, self._remove_callback) if ismethod(callback) else callback
        if self.__context is None:
            with self._lock:
                self._callbacks.append(entry)
            return
        with self.__context, self._lock:
            if not self.__context.ok():
                callback()
            else:
                self._callbacks.append(entry)

    def get_domain_id(self) -> int:
        if self.__context is None:
            raise RuntimeError("Context must be initialized before it can have a domain id")
        with self.__context, self._lock:
            return self.__context.get_domain_id()

    def find_node(self, name: str):
        """The live node called ``name`` in this context, or ``None`` (runtime-only, Appendix 1 A1 rule 4)."""
        if self.__context is None:
            return None
        return self.__context.find_node(name)

    def __enter__(self) -> "Context":
        self.init()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.try_shutdown()


_default_context = None
_default_lock = threading.Lock()


def get_default_context(*, shutting_down: bool = False) -> Context:
    """rclpy's ``rclpy.utilities.get_default_context``."""
    global _default_context
    with _default_lock:
        if _default_context is None:
            _default_context = Context()
        if shutting_down:
            old, _default_context = _default_context, None
            return old
        return _default_context


def timeout_sec_to_nsec(timeout_sec) -> int:
    """rclpy's ``rclpy.utilities.timeout_sec_to_nsec``: ``None`` or negative is -1 (block), else nanoseconds."""
    if timeout_sec is None or timeout_sec < 0:
        return -1
    return int(float(timeout_sec) * 1000 * 1000 * 1000)


def ok(*, context=None) -> bool:
    return (get_default_context() if context is None else context).ok()


def shutdown(*, context=None) -> None:
    (get_default_context(shutting_down=True) if context is None else context).shutdown()


def try_shutdown(*, context=None) -> None:
    global _default_context
    if context is not None:
        context.try_shutdown()
        return
    with _default_lock:
        if _default_context is None:
            _default_context = Context()
        _default_context.try_shutdown()
        if not _default_context.ok():
            _default_context = None
