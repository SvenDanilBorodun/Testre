# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The destroyable handle every entity of the runtime sits on (rclpy's ``Destroyable``, spec C, C4-04).

The vendored executor enters each handle with ``with entity.handle:`` while it builds a wait set and reads
``handle.pointer`` to find what became ready. As in rclpy 7.1.4 (CONFIRMED in the reference image): a handle in
use is destroyed only when its last user leaves, ``destroy_when_not_in_use()`` twice is harmless, entering a
handle whose destruction was requested raises ``InvalidHandle``, and a destroyed handle's ``pointer`` is 0, so a
timer that ``TimerManager.stop`` destroyed but left in ``node.timers`` is skipped, never called.
"""

from __future__ import annotations

import itertools
import threading

from edubotics_runtime.errors import InvalidHandle

_POINTERS = itertools.count(1)
DESTROYED_TEXT = "cannot use Destroyable because destruction was requested"


class Handle:
    """A use-counted handle; subclasses free what they hold in ``_destroy``."""

    def __init__(self) -> None:
        self._use_lock = threading.Lock()
        self._uses = 0
        self._destroy_requested = False
        self._destroyed = False
        self._pointer = next(_POINTERS)

    def __enter__(self):
        with self._use_lock:
            if self._destroy_requested:
                raise InvalidHandle(DESTROYED_TEXT)
            self._uses += 1
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        with self._use_lock:
            self._uses -= 1
            now = self._destroy_requested and self._uses == 0 and not self._destroyed
            if now:
                self._destroyed = True
        if now:
            self._destroy()

    def destroy_when_not_in_use(self) -> None:
        with self._use_lock:
            if self._destroy_requested:
                return
            self._destroy_requested = True
            now = self._uses == 0
            if now:
                self._destroyed = True
        if now:
            self._destroy()

    @property
    def pointer(self) -> int:
        return 0 if self._destroyed else self._pointer

    def _destroy(self) -> None:
        """Free what the handle holds (called once, outside the use lock)."""


class WaitableHandle(Handle):
    """A handle a wait set can wait on: it wakes every wait set currently blocked on it (``_notify``)."""

    def __init__(self) -> None:
        super().__init__()
        self._waiters_lock = threading.Lock()
        self._waiters: set = set()

    def add_waiter(self, wait_set) -> None:
        with self._waiters_lock:
            self._waiters.add(wait_set)

    def remove_waiter(self, wait_set) -> None:
        with self._waiters_lock:
            self._waiters.discard(wait_set)

    def _notify(self) -> None:
        with self._waiters_lock:
            waiters = list(self._waiters)
        for wait_set in waiters:
            wait_set.wake()
