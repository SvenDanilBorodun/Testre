# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the long run (``edubotics_devboard.long_run``) reads of a process is what the process holds, on this system: a number
that misses a leak would call every day a good one. The run itself is started by hand."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devboard"))
from edubotics_devboard import children, long_run  # noqa: E402

pytestmark = pytest.mark.stack
# Asked by a line on its standard input for 20 MB of zeros in small pieces, 40 files and 5 threads, and then idle.
HOLDS_MORE = """
import multiprocessing.connection as connections, threading, time
from edubotics_armlink import ipc
orders, kept = ipc.connection_from_handle(int(sys.argv[1])), []
orders.send("ready")
while True:
    what = orders.recv()
    if what == "memory":
        kept += [bytearray(4096) for _ in range(5120)]
    elif what == "handles":
        kept += [open(sys.executable, "rb") for _ in range(40)]
    else:
        for _ in range(5):
            threading.Thread(target=time.sleep, args=(1e6,), daemon=True).start()
    orders.send("done")
"""


@pytest.fixture
def child():
    from multiprocessing import Pipe

    ours, theirs = Pipe()
    child = children.start_code(HOLDS_MORE, theirs.fileno(), ends=[theirs])
    theirs.close()
    assert ours.poll(30.0), child.said
    ours.recv()

    def hold(what):
        ours.send(what)
        assert ours.poll(30.0), child.said
        ours.recv()
        return long_run.holds(child.process.pid)
    yield lambda: long_run.holds(child.process.pid), hold
    child.kill()


@pytest.mark.parametrize("what, by, at_most", [("memory_kb", 20_480, 32_000), ("handles", 40, 44), ("threads", 5, 5)])
def test_what_a_process_takes_and_keeps_shows(child, what, by, at_most):
    """On Windows a thread IS handles, two of them in Python (82 to 92 for five, run 51733661267). So a thread that is never given back
    shows twice in the long run there, which is no false alarm: it asks whether a number goes on growing, and one that stays does not."""
    now, hold = child
    before = now()
    after = hold(what.removesuffix("_kb"))
    assert by <= after[what] - before[what] <= at_most, (before, after)
    its_own = 2 * by if what == "threads" and sys.platform == "win32" else 0
    others = {name for name in ("handles", "threads") if name != what and abs(after[name] - before[name] - its_own) > 2}
    assert not others, (before, after)


def test_the_process_that_is_asked_is_no_other():
    assert long_run.holds(os.getpid())["memory_kb"] > 5_000
