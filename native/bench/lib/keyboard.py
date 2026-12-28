# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one way a bench program asks the operator (spec B, B17), also ``sitting.py``.

What was typed before a question could be read answers nothing: neither a line typed while the arm still worked, nor the second
Enter of a double press. And what sets the arm in motion, puts it under power or lets it go is never answered by an Enter alone:
the question names a word of its own (``go``). Between a yes and a no there is no third answer (``yes``).

``KEYBOARD`` is the process's one reader of stdin; ``ask`` is the default of every program's ``ask`` parameter. It has one way to read: a
thread takes the line, and the main thread waits for it in short slices, so that Ctrl+C ends every question. (A read in the main thread
of a Windows console need not end with it: since 3.13.16 and 3.14.8 Python starts it over when it looks for the Ctrl+C a moment too soon.)
The two share no lock: a Ctrl+C in the middle of ``Condition.wait`` comes out as a ``RuntimeError``, and one in ``Condition.__enter__`` leaves
its lock taken for good. What crosses over is a list's append, a flag and a ``SimpleQueue``, each whole or not at all.

The thread reads while a question is open and is idle otherwise, so that a program ``sitting.py`` starts has the console alone. A program
that takes lines while the arm moves (a meter's reading, a plug event) calls ``KEYBOARD.listen()`` first: every line is then read as it is
typed, and ``drain`` hands them over. ``sitting.py`` never listens: it would take the lines of the program it started.
No other file of the bench reads the keyboard (``test_native_bench_fences.py``).
"""

from __future__ import annotations

import _thread
import queue
import re
import sys
import time

from . import record

READ_S = 0.5                     # nobody reads a question and answers it sooner: what comes before that was meant for another one
LOOK_EVERY_S = 0.02
GONE_AFTER = 20                  # so many empty answers of a terminal in a second: nobody is there any more
TOO_SOON = "(That was typed before this question could be read. It answers nothing.)\n"
WORD = re.compile(r"Type (\S+) and Enter")


class Keyboard:
    """``stream`` (None: stdin), ``out`` (None: stdout) and ``clock`` are a test's to replace."""

    def __init__(self, stream=None, out=None, clock=time.monotonic):
        self._stream, self._out, self._clock = stream, out, clock
        self._t0 = clock()
        self._lines = []                 # (arrival number, run time, text) of what answered no question yet
        self._arrived = 0
        self._wanted = self._listens = False         # the thread reads now (a Ctrl+C ends the question and leaves its read open); it always does
        self._eof = self._reads = False
        self._asked = queue.SimpleQueue()            # one word for each line the thread is to read

    def _now(self):
        return self._clock() - self._t0

    def _forget(self):
        """Everything typed and not read yet, a half-typed line too, is thrown away; not while the thread reads the console."""
        stream = self._stream or sys.stdin
        if self._wanted or not stream.isatty():
            return
        try:
            import msvcrt  # noqa: PLC0415 - Windows
        except ImportError:
            import termios  # noqa: PLC0415
            termios.tcflush(stream.fileno(), termios.TCIFLUSH)
            return
        while msvcrt.kbhit():
            msvcrt.getwch()

    # ── the one reader ──────────────────────────────────────────────────────
    def listen(self):
        """From now on every line is read as it is typed, and not only while a question is open. It returns when the thread has the console: a question
        asked before that would empty it beside the thread's read."""
        if not self._listens:
            self._forget()
            self._listens = True
            self._want()
            while not (self._wanted or self._eof):
                time.sleep(LOOK_EVERY_S)

    def _want(self):
        """The thread reads the next line."""
        if not self._reads:
            self._reads = _thread.start_new_thread(self._read, (self._stream or sys.stdin,))
        if not self._wanted:
            self._asked.put(None)

    @staticmethod
    def _line(stream):
        """The next line as it was typed; "" only at the end of the input. A terminal gives an empty answer that is no end: on Windows a Ctrl+C
        ends the read with nothing (CPython's ``read_console_w`` before 3.13.16), and Ctrl+D or Ctrl+Z is a slip of the hand. One that is gone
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
        while not self._eof:
            if not self._listens:
                self._asked.get()
            self._wanted = True
            line = self._line(stream)
            self._wanted = self._listens         # before the line is there: who takes it finds the console free
            if line:
                self._lines.append((self._arrived, self._now(), line.strip()))
                self._arrived += 1
            else:
                self._eof = True

    def drain(self):
        """Every line typed so far that answered no question, as ``(run time, text)`` in the order typed."""
        out = []
        while self._lines:
            out.append(self._lines.pop(0))
        return [(round(t, 3), text) for _number, t, text in out]

    # ── questions ───────────────────────────────────────────────────────────
    def ask(self, question):
        """``question`` printed, then the first line typed once it could be read. Ctrl+C ends the wait; a closed input is ``EOFError``."""
        return self.ask_while(question, None)

    def ask_while(self, question, poll):
        """``ask``, with ``poll()`` called while the answer is awaited (each call a loop period of the caller's own work, as RG-H1's
        hold reads on)."""
        with record.signals_through():
            return self._answer(question, poll)

    def _answer(self, question, poll):
        out = self._out or sys.stdout
        while True:
            self._forget()
            number = self._arrived           # every line received so far was typed before the question
            out.write(question)
            out.flush()
            asked = self._now()
            arrived, text = self._typed(number, poll)
            if arrived - asked >= READ_S:
                return text
            out.write(TOO_SOON)

    def _typed(self, number, poll):
        """(run time, text) of the first line from ``number`` on."""
        self._want()
        while True:
            over = self._eof                     # looked at first: a last line may come before the end
            for at, (n, arrived, text) in enumerate(self._lines):
                if n >= number:
                    del self._lines[at]
                    return arrived, text
            if over:
                raise EOFError("stdin closed")
            if poll is None:
                time.sleep(LOOK_EVERY_S)         # which a Ctrl+C ends, also on Windows
            else:
                poll()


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
