# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whose a thread is (``conftest.py`` takes the hooks from here).

One process runs every test file, so a thread that one test leaves behind ends in another one, and an error in it turned that one
red, which had done nothing: a station's supervisor of an earlier file in a test of the sandbox, a camera's thread in the next
program (2026-12-24). And each one that is left reserves 8 MB on GitHub's machines: at two thousand of them Linux refused the
next ``fork`` (PR 218).

A thread belongs to the test it began in, or to the fixture that began it, for as long as that one lives; what a thread begins
is its own beginner's. Whoever is over and still has one is red itself, with the thread's name, where it began and where it
is now. What such a thread says afterwards is nobody else's. What it does may be: a red test beside which one still runs says so, with
its name and whose it was (a goal of an arm „jumped“ in a test that had done nothing, 2026-12-27). ``SystemExit`` is no error, as for Python itself, but in ``test_sandbox_*.py``."""

from __future__ import annotations

import atexit
import gc
import sys
import threading
import time
from typing import NamedTuple, Optional

from _pytest.threadexception import collect_thread_exception
import pytest

WITHIN_S = 10.0                  # who is just about to end may do so
THE_PROCESS_S = {                # these end with the process and not before, whoever begins them
    "edubotics-log-sink": "the log's one writer, which the first line starts",
    "stderr": "log_drain.Aside: whoever writes to a stream that nobody may read",
    "station-last-resort": "what ends a station that hangs",
    "tqdm_monitor": "tqdm's, one for all its bars"}
HERE = (__file__, threading.__file__)


class Beginning(NamedTuple):
    owner: Optional[pytest.Item | pytest.Collector]      # None: before the first test
    fixture: str                                         # "": the test itself
    where: str

    def __str__(self) -> str:
        return f"begun {f'by the fixture {self.fixture!r} ' if self.fixture else ''}at {self.where}"


_now: list = [(None, "")]
_over: set = set()


def _where(frame) -> str:
    """The four innermost places that led to it, the nearest first, up to pytest's own."""
    places, first = [], frame
    while frame is not None and len(places) < 4 and "_pytest" not in frame.f_code.co_filename:
        if frame.f_code.co_filename not in HERE:
            places.append(f"{frame.f_code.co_filename}:{frame.f_lineno} ({frame.f_code.co_name})")
        frame = frame.f_back
    if not places and first is not None:                 # nothing but ``threading`` itself: an event nobody sets
        places = [f"{first.f_code.co_filename}:{first.f_lineno} ({first.f_code.co_name})"]
    return "\n      from ".join(places)


def beginning(thread: threading.Thread) -> Beginning:
    return getattr(thread, "_beginning", Beginning(None, "", "?"))


def pytest_sessionstart(session: pytest.Session) -> None:
    """After every plugin's ``pytest_configure``: pytest's own ``excepthook`` is the one asked."""
    start, hears = threading.Thread.start, threading.excepthook

    def begin(thread: threading.Thread) -> None:
        by = threading.current_thread()
        owner, fixture = beginning(by)[:2] if hasattr(by, "_beginning") else _now[-1]
        if thread.name in THE_PROCESS_S:
            owner = None
        thread._beginning = Beginning(owner, fixture, _where(sys._getframe(1)))
        start(thread)

    def heard(said) -> None:
        test = _now[1][0] if len(_now) > 1 else None
        of_the_sandbox = test is not None and test.path.name.startswith("test_sandbox_")
        if beginning(said.thread).owner in _over or said.exc_type is SystemExit and not of_the_sandbox:
            return
        hears(said)

    def as_before() -> None:
        threading.Thread.start, threading.excepthook = start, hears
    threading.Thread.start, threading.excepthook = begin, heard
    session.config.add_cleanup(as_before)
    atexit.register(_what_they_write_is_written)


def _what_they_write_is_written() -> None:
    """The last there is before Python ends. Whoever of ``THE_PROCESS_S`` is cut off in the middle of a line keeps the lock of
    ``stderr``, and Python aborts for it (exit 134) though every test had passed (2026-12-25)."""
    writers = [getattr(getattr(thread, "_target", None), "__self__", None) for thread in threading.enumerate()
               if thread.name in THE_PROCESS_S]
    end = time.monotonic() + WITHIN_S
    while any(writer.pending() for writer in writers if hasattr(writer, "pending")) and time.monotonic() < end:
        time.sleep(0.005)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item: pytest.Item):
    _now.append((item, ""))
    try:
        return (yield)
    finally:
        _now.pop()


@pytest.hookimpl(wrapper=True)
def pytest_fixture_setup(fixturedef, request: pytest.FixtureRequest):
    _now.append((request.node, fixturedef.argname))
    try:
        return (yield)
    finally:
        _now.pop()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item: pytest.Item, nextitem: Optional[pytest.Item]):
    over = set(item.listchain()) - set(nextitem.listchain() if nextitem else ())

    def left() -> list:
        return [thread for thread in threading.enumerate() if beginning(thread).owner in over]
    try:
        result = yield
        begun, collected = time.monotonic(), False
        while left() and (waited := time.monotonic() - begun) < WITHIN_S:
            if waited > WITHIN_S / 10 and not collected:             # a rig in a circle of references is the collector's
                gc.collect()
                collected = True
            time.sleep(0.005)
    except BaseException as error:                       # red already, and what its threads said is no later test's either
        _over.update(over)
        try:
            collect_thread_exception(item.config)
        except Exception as said:                        # noqa: BLE001 - said beside the first
            error.add_note(f"and in a thread: {said}")
        raise
    _over.update(over)                                   # from here on nobody hears them
    collect_thread_exception(item.config)                # and what they said until here is still this test's
    behind = left()
    stand = sys._current_frames()
    assert not behind, "left behind in the process of all that follow:\n" + "\n".join(
        f"  the thread {thread.name!r}, {beginning(thread)}\n    and is now at {_where(stand.get(thread.ident))}" for thread in behind)
    return result


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    if call.excinfo is not None and not call.excinfo.errisinstance(pytest.skip.Exception):
        beside: dict = {}
        for thread in threading.enumerate():
            owner = beginning(thread).owner
            if owner in _over and owner not in item.listchain():
                beside.setdefault(owner.nodeid, []).append(thread.name)
        for whose, names in beside.items():
            call.excinfo.value.add_note(f"BESIDE THIS TEST RAN WHAT {whose} HAD LEFT BEHIND: {len(names)} threads, {sorted(set(names))}. "
                                        "First see whether it is red without them.")
    return (yield)
