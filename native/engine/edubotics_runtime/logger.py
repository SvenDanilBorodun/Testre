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
a record never raises into its caller and never blocks it. It queues at most ``QUEUE_LINES`` lines; what does
not fit while ``stderr`` is not read is dropped, counted and reported as ONE line once the writer has drained
the queue (a flood that goes on while it drains adds to that one count). Where a line goes after that (the
rotating log, the German Protokoll) is the parent's business (Appendix 4 B1.3).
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
        self._writer = None

    def emit(self, line: str) -> None:
        try:
            self._lines.put_nowait(line)
        except queue.Full:
            with self._lock:
                self._dropped += 1
        if self._writer is None:
            with self._lock:
                if self._writer is None:
                    self._writer = threading.Thread(target=self._write, daemon=True, name="edubotics-log-sink")
                    self._writer.start()

    def _write(self) -> None:
        while True:
            line = self._lines.get()
            self._put(line)
            if not self._lines.empty():
                continue                 # report what was dropped once, when the queue has drained
            with self._lock:
                dropped, self._dropped = self._dropped, 0
            if dropped:
                self._put(f"[WARN] [{OVERFLOW_LOGGER}]: {dropped} log lines were dropped while stderr was not read")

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
