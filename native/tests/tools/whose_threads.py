# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whose a thread is (``conftest.py`` takes the hooks from here).

One process runs every test file, so a thread that one test leaves behind ends in another one. Where an error in a thread turns
a test red (``test_sandbox_*.py``), it was that other one, which had done nothing: a station's supervisor of an earlier file in
a test of the sandbox, a camera's thread in the next program (2026-12-24).

A thread belongs to the test it began in, or to the fixture that began it, for as long as that one lives; what a thread begins
is its own beginner's. Whoever is over and still has one is red itself, with the thread's name and where it began. What such a
thread says afterwards is nobody else's."""

from __future__ import annotations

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
# Until the arm bridge's branch (PR 218), which ends what these rigs begin: the supervisor of a station, the pipes of the
# previews, the runtime's sleepers. What they leave is nobody else's error meanwhile, and they are not red for it.
STILL_FORGET = {
    "test_camera_pictures.py", "test_capture_handover.py", "test_capture_hangs.py", "test_hand_over.py", "test_runtime_surface.py",
    "test_sandbox_station.py", "test_session_end.py", "test_station_lifecycle.py", "test_station_sandbox.py",
    "test_system_api_contract.py", "test_system_scene_profile.py"}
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
    places = []
    while frame is not None and len(places) < 4 and "_pytest" not in frame.f_code.co_filename:
        if frame.f_code.co_filename not in HERE:
            places.append(f"{frame.f_code.co_filename}:{frame.f_lineno} ({frame.f_code.co_name})")
        frame = frame.f_back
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
        if beginning(said.thread).owner not in _over:
            hears(said)

    def as_before() -> None:
        threading.Thread.start, threading.excepthook = start, hears
    threading.Thread.start, threading.excepthook = begin, heard
    session.config.add_cleanup(as_before)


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
        forgets = item.path.name in STILL_FORGET
        begun, collected = time.monotonic(), False
        while not forgets and left() and (waited := time.monotonic() - begun) < WITHIN_S:
            if waited > WITHIN_S / 10 and not collected:             # a rig in a circle of references is the collector's
                gc.collect()
                collected = True
            time.sleep(0.005)
    finally:
        _over.update(over)                               # from here on nobody hears them
    collect_thread_exception(item.config)                # and what they said until here is still this test's
    behind = [] if forgets else left()
    stand = sys._current_frames()
    assert not behind, "left behind in the process of all that follow:\n" + "\n".join(
        f"  the thread {thread.name!r}, {beginning(thread)}\n    and is now at {_where(stand.get(thread.ident))}" for thread in behind)
    return result
