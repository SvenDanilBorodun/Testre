# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The context's deadline threads: the ONE place the runtime paces with time (spec C, C4-04; IDEA-C1 condition d).

The vendored executor blocks in ``WaitSet.wait``, which never waits with a timeout (``Condition.wait`` and
``Event.wait`` with a timeout follow the process's timer resolution, Appendix 1 R11). A wait that must end at a
deadline (its earliest timer's next call, or a ``spin_once`` timeout) registers it here, and a sleeper thread
sleeps toward it with ``time.sleep`` alone (on CPython 3.13 a high-resolution waitable timer on Windows) and
then wakes the wait.

``time.sleep`` cannot be interrupted, so one thread could not serve a deadline that arrives while it sleeps
toward a later one (the sensor loop's ``spin_once(0.1)`` against the main executor's 33 ms record tick). So a
deadline earlier than every target a sleeper sleeps toward gets a sleeper of its own: an idle one (they wait
untimed for work) or a new one; when deadlines arrive in order one thread serves them all. A sleeper that wakes
fires every due deadline, then takes the earliest one no other sleeper covers, or goes idle. Once the context is
shut down none stays idle: it ends, and a deadline that still comes (a node's last work) gets a new one.
"""

from __future__ import annotations

import heapq
import itertools
import threading
import time


class Deadline:
    """One registered deadline; ``cancel`` makes a sleeper skip it."""

    __slots__ = ("at_ns", "wake", "cancelled")

    def __init__(self, at_ns: int, wake) -> None:
        self.at_ns = at_ns
        self.wake = wake
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


class DeadlineService:
    """The deadline threads of one context (``name`` names them)."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._cond = threading.Condition()
        self._heap: list = []
        self._order = itertools.count()
        self._targets: dict[int, int | None] = {}   # sleeper id -> the deadline it sleeps toward (None: idle)
        self._idle = 0
        self._handed_over = 0                        # idle sleepers notified but not yet awake
        self._sleepers = itertools.count(1)
        self._over = False

    def add(self, at_ns: int, wake) -> Deadline:
        """Call ``wake()`` once ``time.monotonic_ns()`` has reached ``at_ns`` (unless cancelled first)."""
        deadline = Deadline(at_ns, wake)
        with self._cond:
            heapq.heappush(self._heap, (at_ns, next(self._order), deadline))
            if not any(target is not None and target <= at_ns for target in self._targets.values()):
                if self._idle > self._handed_over:
                    self._handed_over += 1
                    self._cond.notify()
                else:
                    sleeper = next(self._sleepers)
                    self._targets[sleeper] = None
                    threading.Thread(target=self._sleep, args=(sleeper,), daemon=True,
                                     name=f"edubotics-deadline-{self._name}-{sleeper}").start()
        return deadline

    def close(self) -> None:
        """The context is shut down."""
        with self._cond:
            self._over = True
            self._cond.notify_all()

    def sleepers(self) -> int:
        """How many sleeper threads this context has (for the tests)."""
        with self._cond:
            return len(self._targets)

    def _uncovered(self, sleeper: int):
        """The earliest live deadline when no OTHER sleeper sleeps toward it or an earlier one, else None (that
        sleeper wakes first and then covers every later deadline); the lock is held."""
        while self._heap and self._heap[0][2].cancelled:
            heapq.heappop(self._heap)
        if not self._heap:
            return None
        at_ns = self._heap[0][0]
        if any(target is not None and target <= at_ns for other, target in self._targets.items() if other != sleeper):
            return None
        return at_ns

    def _sleep(self, sleeper: int) -> None:
        while True:
            with self._cond:
                target = self._uncovered(sleeper)
                while target is None:
                    if self._over:
                        del self._targets[sleeper]
                        return
                    self._idle += 1
                    self._cond.wait()
                    self._idle -= 1
                    if self._handed_over:
                        self._handed_over -= 1
                    target = self._uncovered(sleeper)
                self._targets[sleeper] = target
            remaining = target - time.monotonic_ns()
            if remaining > 0:
                time.sleep(remaining / 1e9)
            due = []
            with self._cond:
                self._targets[sleeper] = None
                now = time.monotonic_ns()
                while self._heap and self._heap[0][0] <= now:
                    deadline = heapq.heappop(self._heap)[2]
                    if not deadline.cancelled:
                        due.append(deadline)
            for deadline in due:
                deadline.wake()
