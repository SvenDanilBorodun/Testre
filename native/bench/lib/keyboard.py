# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one way a bench program asks the operator (spec B, B17), also ``sitting.py``.

What was typed before a question could be read answers nothing: neither a line typed while the arm still worked, nor the second
Enter of a double press. And what sets the arm in motion, puts it under power or lets it go is never answered by an Enter alone:
the question names a word of its own (``go``). Between a yes and a no there is no third answer (``yes``).

``KEYBOARD`` is the process's one reader of stdin; ``ask`` is the default of every program's ``ask`` parameter. A program that takes
lines while the arm moves (a meter's reading, a plug event) calls ``KEYBOARD.listen()`` first: a thread then reads every line as it is
typed, and ``drain`` hands them over. ``sitting.py`` never listens: its thread would race the program it started for every line.
No other file of the bench reads the keyboard (``test_native_bench_fences.py``).
"""

from __future__ import annotations

import re
import sys
import threading
import time

from . import record

READ_S = 0.5                     # nobody reads a question and answers it sooner: what comes before that was meant for another one
GONE_AFTER = 20                  # so many empty answers of a terminal in a second: nobody is there any more
TOO_SOON = "(That was typed before this question could be read. It answers nothing.)\n"
WORD = re.compile(r"Type (\S+) and Enter")


class Keyboard:
    """``stream`` (None: stdin), ``out`` (None: stdout) and ``clock`` are a test's to replace."""

    def __init__(self, stream=None, out=None, clock=time.monotonic):
        self._stream, self._out, self._clock = stream, out, clock
        self._t0 = clock()
        self._lines = []                 # (arrival number, run time, text) of a listening keyboard
        self._arrived = 0
        self._eof = False
        self._changed = threading.Condition()
        self._thread = None

    def _now(self):
        return self._clock() - self._t0

    def _forget(self):
        """Everything typed and not read yet, a half-typed line too, is thrown away."""
        stream = self._stream or sys.stdin
        if not stream.isatty():
            return
        try:
            import msvcrt  # noqa: PLC0415 - Windows
        except ImportError:
            import termios  # noqa: PLC0415
            termios.tcflush(stream.fileno(), termios.TCIFLUSH)
            return
        while msvcrt.kbhit():
            msvcrt.getwch()

    # ── lines typed while a program works ──────────────────────────────────
    def listen(self):
        """From now on a thread reads every line as it is typed."""
        if self._thread is None:
            self._forget()
            self._thread = threading.Thread(target=self._read, args=(self._stream or sys.stdin,), name="bench-keyboard", daemon=True)
            self._thread.start()

    @staticmethod
    def _line(stream):
        """The next line as it was typed; "" only at the end of the input. A terminal gives an empty answer that is no end: on Windows a Ctrl+C
        ends the read of a thread with nothing (CPython's ``read_console_w``), and Ctrl+D or Ctrl+Z is a slip of the hand. One that is gone
        gives nothing else any more."""
        for _nothing in range(GONE_AFTER):
            try:
                line = stream.readline()
            except OSError:                  # the window was closed
                return ""
            if line or not stream.isatty():
                return line
            time.sleep(0.05)
        return ""

    def _read(self, stream):
        for line in iter(lambda: self._line(stream), ""):
            with self._changed:
                self._lines.append((self._arrived, self._now(), line.strip()))
                self._arrived += 1
                self._changed.notify_all()
        with self._changed:
            self._eof = True
            self._changed.notify_all()

    def drain(self):
        """Every line typed so far that answered no question, as ``(run time, text)`` in the order typed."""
        with self._changed:
            out, self._lines = self._lines, []
        return [(round(t, 3), text) for _number, t, text in out]

    # ── questions ───────────────────────────────────────────────────────────
    def ask(self, question):
        """``question`` printed, then the first line typed once it could be read. Ctrl+C ends the wait; a closed input is ``EOFError``."""
        return self.ask_while(question, None)

    def ask_while(self, question, poll):
        """``ask``, with ``poll()`` called while the answer is awaited (each call a loop period of the caller's own work, as RG-H1's
        hold reads on). Only a listening keyboard can do that."""
        with record.signals_through():
            return self._answer(question, poll)

    def _answer(self, question, poll):
        out = self._out or sys.stdout
        if self._thread is None:
            if poll is not None:
                raise ValueError("this keyboard does not listen")
            return self._ask_now(out, question)
        with self._changed:
            number = self._arrived       # every line received so far was typed before the question
        out.write(question)
        out.flush()
        asked = self._now()
        while True:
            with self._changed:
                while self._lines and self._lines[-1][0] >= number:
                    at = next(i for i, line in enumerate(self._lines) if line[0] >= number)
                    _n, t, text = self._lines.pop(at)
                    if t - asked >= READ_S:
                        return text
                    out.write(TOO_SOON)
                    out.flush()
                if self._eof:
                    raise EOFError("stdin closed")
                if poll is None:
                    self._changed.wait(0.1)      # in short slices, so that Ctrl+C ends the wait on Windows too
                    continue
            poll()

    def _ask_now(self, out, question):
        stream = self._stream or sys.stdin
        while True:
            self._forget()
            out.write(question)
            out.flush()
            asked = self._now()
            line = self._line(stream)
            if not line:
                raise EOFError("stdin closed")
            if self._now() - asked >= READ_S:
                return line.strip()
            out.write(TOO_SOON)


class Silent:
    """The lines of an operator who types nothing while the arm moves."""

    @staticmethod
    def drain():
        return []


KEYBOARD, SILENT = Keyboard(), Silent()


def ask(question):
    """The default ``ask`` of every program."""
    return KEYBOARD.ask(question)


def go(ask, question):
    """Returns once the word that ``question`` names („Type … and Enter") was typed, and not before."""
    word = WORD.search(question).group(1)
    while ask(question).strip().lower() != word:
        question = f"Nothing was done: only {word} goes on here. Type {word} and Enter, or press Ctrl+C to stop: "


def yes(ask, question):
    """True for y, False for n; anything else is asked again."""
    while True:
        said = ask(question).strip().lower()
        if said in ("y", "yes", "n", "no"):
            return said[0] == "y"
        question = f"Only y or n answers this. {question}" if not question.startswith("Only y") else question


def choose(ask, question, words):
    """The one of ``words`` that was typed; anything else is asked again."""
    while True:
        said = ask(question).strip().lower()
        if said in words:
            return said
        question = f"Please type {' or '.join(words)}, then Enter: "


__all__ = ["KEYBOARD", "Keyboard", "READ_S", "SILENT", "ask", "choose", "go", "yes"]
