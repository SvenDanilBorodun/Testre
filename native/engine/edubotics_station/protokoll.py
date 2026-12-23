# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every line of the station's processes (spec C, C4-08a acceptance 11; Appendix 4 B1.3). The standard library only.

``pump`` reads one output of one child until its end, whatever the child writes: a child nobody reads blocks on its own
stderr, and the arm loses its heartbeat with it. A line goes into ``<logs>/<process>.log``, all of them, and into the
ring the System page shows, only a German one with a marker (``MARKERS``), without the logger's prefix in front of it.
Before either, a line loses what nobody may read in a file: a Hugging Face token (``hf_token_store``'s own scrubber) and,
with the whole line, a link of the Daten tab or a pairing code (``SECRET_PATHS``).

A line is cut at ``LINE_MAX`` characters and the rest counted, never written: a child that writes no line end fills no
memory and no disk. The cut falls in front of the last run of the characters a token is made of, or the scrubber would
meet half of one and leave it.

``tee`` puts the station's own stderr through the same rules, so its German lines are in the ring as well, and a
traceback in its file.
"""

from __future__ import annotations

import codecs
import collections
from datetime import datetime
import os
from pathlib import Path
import re
import threading
import time

import edubotics_sources

MARKERS = ("[FEHLER]", "[WARNUNG]", "[STOPP]", "[OK]", "[DATEN]", "[CLOUD]", "[TECHNIK]")
LOGGER_PREFIX = re.compile(r"\[(?:INFO|WARN|ERROR|FATAL)\] \[[^\]]*\]: ")      # edubotics_runtime.logger's
OWN_INFO = "[INFO] "                         # German behind the logger's prefix; without one it is the prefix itself
SECRET_PATHS = ("/daten-api/", "/pair/")
RING_LINES = 800                             # the Pi agent's Protokoll
RING_LINE_MAX = 2000                         # the longest German sentence of today is 600 characters
LINE_MAX = 64 * 1024                         # a control event's bound; the longest traceback line is a path
FILE_BYTES = 2_000_000                       # about a school day of the robot tier's lines
FILES = 4
HELD_RETRY_S = 60.0                          # a file another program holds is not renamed: how often it is tried again
CR = chr(13)                                 # read here and written nowhere (test_robot_tier_boot.py::SOCKET_CRLF)
_TOKEN_RUN = re.compile(r"[0-9A-Za-z_.:-]*\Z")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
scrub = edubotics_sources.load(edubotics_sources.TOKEN_STORE)._scrub


class _Lines:
    """The lines of a text that comes in pieces, each at most ``LINE_MAX`` characters long. ``\\n``, ``\\r\\n`` and ``\\r``
    end one (the line-end rule of ``native-engine.md``)."""

    def __init__(self) -> None:
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._held = ""
        self._cut = 0                        # how many characters of the running line are gone
        self._after_cr = False

    def feed(self, data: bytes, final: bool = False):
        text = self._decoder.decode(data, final)
        if text and self._after_cr:
            text = text.removeprefix("\n")
            self._after_cr = False
        self._after_cr = self._after_cr or text.endswith(CR)
        *ended, rest = re.split(r"\r\n|\r|\n", text)
        for part in ended:
            self._keep(part)
            yield self._line()
        self._keep(rest)
        if final and (self._held or self._cut):
            yield self._line()

    def _keep(self, part: str) -> None:
        kept = "" if self._cut else part[:LINE_MAX - len(self._held)]
        self._held += kept
        self._cut += len(part) - len(kept)

    def _line(self) -> str:
        line, cut, self._held, self._cut = self._held, self._cut, "", 0
        if cut:
            whole = _TOKEN_RUN.sub("", line)
            line = f"{whole} … ({cut + len(line) - len(whole)} characters more)"
        return line


class _File:
    """One process's log: appended to, renamed at ``FILE_BYTES``, at most ``FILES`` of them. No failure reaches the
    caller: what could not be written is counted and said once it can be again."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()            # a child has two streams
        self._lost = 0
        self._next_rename = 0.0

    def write(self, line: str) -> None:
        with self._lock:
            self._write(line)

    def _write(self, line: str) -> None:
        stamp = datetime.now().isoformat(" ", "milliseconds")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._make_room()
            with open(self._path, "a", encoding="utf-8", newline="\n") as file:
                if self._lost:
                    file.write(f"{stamp} {self._lost} lines were not written: the disk is full or the file held\n")
                file.write(f"{stamp} {line}\n")
            self._lost = 0
        except OSError:
            self._lost += 1

    def _make_room(self) -> None:
        try:
            if self._path.stat().st_size < FILE_BYTES or time.monotonic() < self._next_rename:
                return
        except FileNotFoundError:
            return
        self._next_rename = time.monotonic() + HELD_RETRY_S
        try:
            for number in range(FILES - 1, 0, -1):
                older = self._path if number == 1 else self._path.with_name(f"{self._path.name}.{number - 1}")
                if older.exists():
                    os.replace(older, self._path.with_name(f"{self._path.name}.{number}"))
        except OSError:                      # somebody has one open: the file grows until the next try
            return
        self._next_rename = 0.0


class Protokoll:
    """The ring and the log files of one station."""

    def __init__(self, logs: Path) -> None:
        self._logs = logs
        self._lock = threading.Lock()                         # the ring's, held for a moment: the page's loop takes it too
        self._files: dict = {}
        self._ring: collections.deque = collections.deque(maxlen=RING_LINES)
        self._number = 0

    def add(self, line: str, process: str) -> None:
        """One line of ``process``, without its end."""
        if any(path in line for path in SECRET_PATHS):
            return
        line = scrub(_CONTROL.sub("", line))
        said = LOGGER_PREFIX.sub("", line, count=1)
        german = said.startswith(MARKERS) or (said != line and said.startswith(OWN_INFO))
        with self._lock:
            file = self._files.setdefault(process, _File(self._logs / f"{process}.log"))
            if german:
                self._number += 1
                self._ring.append((self._number, said[:RING_LINE_MAX]))
        file.write(line)                         # a disk that takes its time holds this child alone

    def since(self, number: int) -> list:
        """``[(number, line), …]`` of the ring after ``number``."""
        with self._lock:
            return [entry for entry in self._ring if entry[0] > number]

    def pump(self, stream, process: str) -> None:
        """Every line of a child's binary ``stream`` until it ends."""
        lines = _Lines()
        while True:
            try:
                data = stream.read1(65536) if hasattr(stream, "read1") else stream.read(65536)
            except (OSError, ValueError):    # closed under the read: the child is gone
                data = b""
            for line in lines.feed(data, final=not data):
                self.add(line, process)
            if not data:
                return

    def tee(self, stream, process: str) -> "_Tee":
        """A text stream that writes to ``stream`` and has its lines here."""
        return _Tee(self, stream, process)


class _Tee:
    def __init__(self, protokoll: Protokoll, stream, process: str) -> None:
        self._protokoll, self._stream, self._process = protokoll, stream, process
        self._lines = _Lines()
        self._lock = threading.Lock()

    def write(self, text: str) -> int:
        with self._lock:
            for line in self._lines.feed(text.encode("utf-8", "replace")):
                self._protokoll.add(line, self._process)
        return len(text) if self._stream is None else self._stream.write(text)

    def flush(self) -> None:
        if self._stream is not None:
            self._stream.flush()

    def __getattr__(self, name: str):
        return getattr(self._stream, name)
