# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A process and everything it had started, ended together: on Windows the app's kill-on-close job does that, elsewhere
nobody. A robot tier that is killed left its upload worker and that one's resource tracker behind, 70 MB for every kill. ``psutil`` is
loaded when it is asked: the suite without the native stack collects its users as well."""

from __future__ import annotations

import contextlib
import sys
import time

WITHIN_S = 15.0


def started_by(pid: int, itself: bool = False) -> list:
    """Every process below that one, or those that it started ``itself``, as ``psutil`` knows them: a number that is somebody
    else's by then is not taken for one."""
    import psutil

    try:
        return psutil.Process(pid).children(recursive=not itself)
    except psutil.NoSuchProcess:
        return []


def command_of(process) -> str:
    """``""`` when it is gone."""
    import psutil

    try:
        return " ".join(process.cmdline())
    except psutil.Error:
        return ""


def end_these(processes: list) -> None:
    import psutil

    for process in processes:
        with contextlib.suppress(psutil.NoSuchProcess):
            process.kill()
    assert not psutil.wait_procs(processes, WITHIN_S)[1]


def end(pid: int) -> None:
    """Killed, as by the task manager. It stands still first, so nobody starts while they are counted. Whoever is its parent
    waits for it."""
    import psutil

    with contextlib.suppress(psutil.NoSuchProcess):
        top = psutil.Process(pid)
        if sys.platform != "win32":
            top.suspend()
        below = started_by(pid)
        top.kill()
        end_these(below)


@contextlib.contextmanager
def standing_still(pid: int):
    """That process gets no processor inside the ``with``, and goes on after it, also when the test failed there. On every system."""
    import psutil

    process = psutil.Process(pid)
    process.suspend()
    try:
        yield
    finally:
        process.resume()


def nobody_is_left(mark) -> None:
    """No process anywhere has ``mark``, the test's own folder, in its environment: asked of all of them, not of a list
    somebody kept."""
    import psutil

    def left() -> list:
        found = []
        for process in psutil.process_iter():
            # Another account's, or gone by now; on macOS psutil makes a SystemError of one that ends as it is asked.
            with contextlib.suppress(psutil.Error, OSError, SystemError):
                if any(str(mark) in value for value in process.environ().values()):
                    found.append((process.pid, command_of(process)[-120:]))
        return found
    end_at = time.monotonic() + WITHIN_S
    while found := left():
        assert time.monotonic() < end_at, found
        time.sleep(0.1)
