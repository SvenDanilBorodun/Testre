# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The node logger and its sink (spec C, C4-04; Appendix 1 A1 rule 5).

The logger has rclpy's methods and nothing else: ``debug``, ``info``, ``warn``, ``warning``, ``error``,
``fatal``, each taking the message alone, so one of rclpy's keyword options (``throttle_duration_sec``,
``once``, ``skip_first``, which the package never uses) raises ``TypeError``. INFO and above are emitted, DEBUG
is dropped (rclpy's default level); a method answers ``True`` when it emitted, as rclpy's do.

The sink writes one line per record, ``[LEVEL] [<node name>]: <text>``, to ``sys.stderr`` from its own thread:
a record never raises into its caller and never blocks it beyond the sink's lock, which no write holds. It
queues at most ``QUEUE_LINES`` lines; what does not fit while ``stderr`` is not read is dropped, counted and
reported in an overflow line once the writer has drained the queue (a flood that goes on while it drains adds to
that count). ``emit`` queues a line or counts its drop, and the writer reads the queue's emptiness and takes the
count, each in ONE critical section of the lock; every put happens under it, so the emptiness the writer reads
there is exact. Hence every record is written, in emission order, or counted in exactly one overflow line; an
overflow line follows every record emitted before it was decided and precedes every record emitted after; and,
since a drop needs a full queue after the queue was last seen empty, ``n`` records produce at most
``n // (QUEUE_LINES + 1)`` overflow lines (``native/tests/tools/sink_report.py`` judges a sink's output by these
rules). Reading the emptiness outside the lock once let the writer report a flood's drops before the records
emitted ahead of them, and a second line later. Where a line goes after that (the rotating log, the German
Protokoll) is the parent's business (Appendix 4 B1.3).

The writer is a daemon thread, so what it has not written when the interpreter ends is lost (measured: of 10
lines logged just before a normal exit, 1 reached ``stderr``). ``pending()`` counts the lines emitted and not yet
written, the overflow report included; the robot tier waits for it to reach 0 before it exits
(``edubotics_robot.__main__``). Nothing here waits for it: the runtime's only pacing wait is the deadline
thread's (R11).
"""

from __future__ import annotations

import queue
import sys
import threading

from edubotics_runtime.rclpy_api import refuse

QUEUE_LINES = 2000
OVERFLOW_LOGGER = "edubotics_runtime"


class _Sink:
    def __init__(self) -> None:
        self._lines: queue.Queue = queue.Queue(maxsize=QUEUE_LINES)
        self._lock = threading.Lock()
        self._dropped = 0
        self._pending = 0
        self._writer = None

    def pending(self) -> int:
        """Lines emitted and not yet written (0 once the writer has drained the queue and reported an overflow)."""
        with self._lock:
            return self._pending

    def emit(self, line: str) -> None:
        with self._lock:                 # queued, or counted as dropped, at one instant the writer's check sees
            try:
                self._lines.put_nowait(line)
            except queue.Full:
                self._dropped += 1
            else:
                self._pending += 1
        if self._writer is None:
            with self._lock:
                if self._writer is None:
                    self._writer = threading.Thread(target=self._write, daemon=True, name="edubotics-log-sink")
                    self._writer.start()

    def _write(self) -> None:
        while True:
            line = self._lines.get()
            self._put(line)
            with self._lock:             # the queue's emptiness and the drops counted until now, at ONE instant
                dropped = 0
                if self._lines.empty():
                    dropped, self._dropped = self._dropped, 0
            if dropped:
                self._put(f"[WARN] [{OVERFLOW_LOGGER}]: {dropped} log lines were dropped while stderr was not read")
            with self._lock:             # only now: pending() counts a line until it and its report are written
                self._pending -= 1

    @staticmethod
    def _put(line: str) -> None:
        stream = sys.stderr
        if stream is None:
            return
        try:
            stream.write(line + "\n")
            stream.flush()
        except (OSError, ValueError):
            pass


SINK = _Sink()


class Logger:
    """rclpy's ``RcutilsLogger``, narrowed to what the package calls."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __getattr__(self, name: str):
        refuse("Logger", name)

    def _emit(self, level: str, message) -> bool:
        try:
            SINK.emit(f"[{level}] [{self.name}]: {message}")
        except Exception:  # noqa: BLE001 - a record never raises into its caller
            return False
        return True

    def debug(self, message) -> bool:
        return False

    def info(self, message) -> bool:
        return self._emit("INFO", message)

    def warning(self, message) -> bool:
        return self._emit("WARN", message)

    def warn(self, message) -> bool:
        return self._emit("WARN", message)

    def error(self, message) -> bool:
        return self._emit("ERROR", message)

    def fatal(self, message) -> bool:
        return self._emit("FATAL", message)
