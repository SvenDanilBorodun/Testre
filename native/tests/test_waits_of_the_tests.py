# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the tests themselves wait with: ``tools/asked_to_wait.py`` sees a product's waits, ``tools/reads.py`` never reads for ever."""

from __future__ import annotations

import itertools
import multiprocessing
from pathlib import Path
import queue
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
from asked_to_wait import AskedToWait, Wait, tries  # noqa: E402
import reads  # noqa: E402

pytestmark = pytest.mark.depsfree


def runs(target) -> threading.Thread:
    thread = threading.Thread(target=target, name="it", daemon=True)
    thread.start()
    return thread


def stays() -> None:
    threading.Event().wait()


def test_every_way_to_wait_is_seen_with_what_was_asked_for():
    over, full = threading.Event(), queue.Queue(1)
    with AskedToWait() as asked:
        time.sleep(0.01)
        over.wait(0.02)
        with pytest.raises(queue.Empty):
            full.get(timeout=0.3)
        thread = runs(over.wait)
        thread.join(0.04)
        over.set()
        thread.join()
        child = multiprocessing.get_context("spawn").Process(target=stays, name="a child")
        child.start()
        child.join(0.05)
    child.kill()
    child.join()
    assert [wait for wait in asked.waits if wait.what != "condition"] == [
        Wait("sleep", 0.01, False), Wait("the end of it", 0.04, False), Wait("the end of it", None, True),
        Wait("the end of a child", 0.05, False)]
    event, *queues = [wait.seconds for wait in asked.waits if wait.what == "condition" and not wait.came]
    # One that comes back early (on Windows by up to a tick) is asked again for the rest: the queue's are held together, not counted.
    assert event == 0.02 and 0.2 < sum(queues) < 0.4, queues
    assert asked.in_vain_s() == pytest.approx(0.01 + 0.02 + 0.04 + 0.05 + sum(queues))


def test_another_thread_s_waits_are_its_own_and_everything_is_put_back():
    before = time.sleep, threading.Condition.wait, threading.Thread.join
    go, over = threading.Event(), threading.Event()
    other = runs(lambda: (go.wait(), time.sleep(0.01), over.set()))
    with AskedToWait() as mine, AskedToWait(other) as its:
        go.set()
        end = time.monotonic() + 30
        while not over.is_set():                             # not a wait: it would be seen
            assert time.monotonic() < end, "the other one is gone"
    other.join()
    assert mine.waits == [] and [wait for wait in its.waits if wait.what == "sleep"] == [Wait("sleep", 0.01, False)]        # „go“ may be one too
    assert (time.sleep, threading.Condition.wait, threading.Thread.join) == before


def test_a_second_try_is_for_a_workstation(monkeypatch):
    monkeypatch.setenv("EDUBOTICS_NATIVE_STACK", "1")
    assert tries(5) == 1
    monkeypatch.delenv("EDUBOTICS_NATIVE_STACK")
    assert tries(5) == 5


def test_a_stream_that_is_over_or_goes_on_without_it_is_red_and_not_for_ever():
    given = iter([b"a", b"bc", b"d"])
    assert reads.until(lambda: next(given), lambda got: b"c" in got) == b"abc"
    with pytest.raises(AssertionError, match="the stream is over; the last of 1 bytes: b'a'"):
        reads.until(itertools.chain([b"a"], itertools.repeat(b"")).__next__, lambda got: b"c" in got)
    with pytest.raises(AssertionError, match="not within 0 s"):
        reads.until(lambda: time.sleep(0.01) or b": ping", lambda got: b"c" in got, within_s=0.1)
