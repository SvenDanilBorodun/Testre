# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``_rclpy.WaitSet``: what the vendored executor waits on (spec C, C4-04; IDEA-C1 condition d).

rcl's ``rcl_wait`` semantics over the runtime's handles: an entity is ready when a subscription, service or
client holds data, a guard condition was triggered (the wait takes the trigger, as rmw does), or a timer is due
(``rcl_timer_is_ready``); a wait returns at once when something is ready or the timeout is 0. Otherwise it
blocks UNTIMED on its own condition: an entity that gets data or a trigger wakes it, and its deadline (the
earliest timer's next call, or a positive timeout) is served by the context's deadline threads
(``deadline.py``), which sleep with ``time.sleep``. This file holds the one blocking wait of the timer path.
"""

from __future__ import annotations

import threading
import time

from edubotics_runtime.errors import CONTEXT_INVALID, RCLError

KINDS = ("subscription", "guard_condition", "timer", "client", "service")


class WaitSet:
    """``WaitSet(n_subs, n_gcs, n_timers, n_clients, n_services, n_events, context_handle)``."""

    def __init__(self, n_subscriptions, n_guard_conditions, n_timers, n_clients, n_services, n_events,
                 context_handle) -> None:
        if not context_handle.ok():
            raise RCLError("failed to initialize wait set: " + CONTEXT_INVALID)
        self._context = context_handle
        self._entities = {kind: [] for kind in KINDS}
        self._ready = {kind: [] for kind in KINDS}
        self._cond = threading.Condition()
        self._woken = False

    def clear_entities(self) -> None:
        for kind in KINDS:
            self._entities[kind].clear()
            self._ready[kind].clear()

    def add_subscription(self, handle) -> None:
        self._entities["subscription"].append(handle)

    def add_guard_condition(self, handle) -> None:
        self._entities["guard_condition"].append(handle)

    def add_timer(self, handle) -> None:
        self._entities["timer"].append(handle)

    def add_client(self, handle) -> None:
        self._entities["client"].append(handle)

    def add_service(self, handle) -> None:
        self._entities["service"].append(handle)

    def wake(self) -> None:
        """An entity of this wait set got data, a trigger or a new deadline, or a deadline passed."""
        with self._cond:
            self._woken = True
            self._cond.notify_all()

    def _anything_ready(self) -> bool:
        return (any(h.has_data() for kind in ("subscription", "client", "service") for h in self._entities[kind])
                or any(h.peek_triggered() for h in self._entities["guard_condition"])
                or any(h.is_timer_ready() for h in self._entities["timer"]))

    def wait(self, timeout_ns: int) -> None:
        """Block until an entity is ready, or ``timeout_ns`` passed (negative: no timeout; 0: do not block)."""
        everything = [h for kind in KINDS for h in self._entities[kind]]
        self._woken = False
        for handle in everything:
            handle.add_waiter(self)
        deadline = None
        try:
            if timeout_ns != 0 and not self._anything_ready():
                due = [t for t in (h.next_call_ns() for h in self._entities["timer"]) if t is not None]
                if timeout_ns > 0:
                    due.append(time.monotonic_ns() + timeout_ns)
                if due:
                    deadline = self._context.deadlines.add(min(due), self.wake)
                with self._cond:
                    while not self._woken:
                        self._cond.wait()
        finally:
            if deadline is not None:
                deadline.cancel()
            for handle in everything:
                handle.remove_waiter(self)
        for kind in ("subscription", "client", "service"):
            self._ready[kind] = [h.pointer for h in self._entities[kind] if h.has_data()]
        self._ready["guard_condition"] = [h.pointer for h in self._entities["guard_condition"] if h.take_triggered()]
        self._ready["timer"] = [h.pointer for h in self._entities["timer"] if h.is_timer_ready()]

    def get_ready_entities(self, kind: str) -> list:
        if kind not in self._ready:
            raise RuntimeError(f"'{kind}' is not a known entity")
        return list(self._ready[kind])
