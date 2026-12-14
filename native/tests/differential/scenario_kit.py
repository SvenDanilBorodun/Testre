# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the differential scenarios share (spec C, C4-04): the standard library only, so it runs on both sides."""

from __future__ import annotations

import threading
import time


class Concurrency:
    """Counts how many callbacks run at once, overall and per label."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._live: dict[str, int] = {}
        self.max_by_label: dict[str, int] = {}
        self.max_total = 0
        self.calls: dict[str, int] = {}
        self.threads: set = set()

    def run(self, label: str, seconds: float) -> None:
        """Be a callback labelled ``label`` that works for ``seconds``."""
        with self._lock:
            self._live[label] = self._live.get(label, 0) + 1
            self.max_by_label[label] = max(self.max_by_label.get(label, 0), self._live[label])
            self.max_total = max(self.max_total, sum(self._live.values()))
            self.calls[label] = self.calls.get(label, 0) + 1
            self.threads.add(threading.get_ident())
        time.sleep(seconds)
        with self._lock:
            self._live[label] -= 1


def spin_in_thread(executor) -> threading.Thread:
    thread = threading.Thread(target=executor.spin, daemon=True, name="scenario-spin")
    thread.start()
    return thread


def spin_for(executor, seconds: float, step: float = 0.01) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        executor.spin_once(timeout_sec=step)


def wait_until(predicate, timeout: float, step: float = 0.005) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(step)
    return predicate()


def ms(seconds: float) -> float:
    return round(seconds * 1000.0, 3)
