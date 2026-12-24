# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Ends a test that never ends, on Windows (spec C, C5-08). A pytest plugin: ``native/tests/conftest.py`` and the server
suite's register it there for every test they run, its fixtures and their ends included.

Nothing Python offers ends every wait on Windows: a call that keeps the interpreter stops every Python thread, and a
library that stands still while Windows loads it stops ``ExitProcess`` too, so neither a timer thread nor faulthandler's
``exit=True`` would. So at the limit faulthandler's C thread writes every thread's stack, and a process of its own, started
by the first test, names the test and ends this one from outside (``TerminateProcess``, which waits for nothing in it). The
run is over then, red, after minutes instead of hours. (Under pytest-xdist with ``--max-worker-restart=0``, as the legs run
it: a worker that is started anew gets the test that ended the last one again.) On POSIX a signal does it: ``timeout_guard``
of ``robotis_ai_setup/tests``, ``daten_timeout`` of the server suite.
"""

import contextlib
import faulthandler
import json
import os
import subprocess
import sys

import pytest

LIMIT_S = 600.0                        # of a test whose module names none (``TEST_TIMEOUT_S``)
DUMP_S = 5.0                           # from the stacks to the test's name
# One line per change: [seconds, what to say], or null when the test is over. The end of the stream is the end of the tests'
# process. The end waits for nobody: a pipe that nobody empties would hold up the words for ever. Everything is imported
# before the first read (a thread's wait on stdin holds up Windows' loader).
_WATCHDOG = '''
import json, os, sys, threading
def later(seconds, do, *given):
    timer = threading.Timer(seconds, do, given)
    timer.daemon = True
    timer.start()
    return timer
timers = []
for line in sys.stdin:
    for timer in timers:
        timer.cancel()
    watch = json.loads(line)
    timers = [later(watch[0], os.write, 2, watch[1].encode()),
              later(watch[0] + 1, os.kill, int(sys.argv[1]), 9)] if watch else []
'''
_watchdog = None                       # this process's one
_stderr = None                         # the run's own stderr, not the file pytest puts in its place during a test
_watching = False


def _tell(config, watch):
    global _watchdog, _stderr
    if _watchdog is None or _watchdog.poll() is not None:
        if _stderr is None:
            with config.pluginmanager.getplugin("capturemanager").global_and_fixture_disabled():
                _stderr = os.dup(2)
        _watchdog = subprocess.Popen([sys.executable, "-I", "-S", "-c", _WATCHDOG, str(os.getpid())],
                                     stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=_stderr,
                                     cwd=os.path.dirname(sys.executable))         # nobody removes a folder it stands in
    _watchdog.stdin.write(json.dumps(watch).encode() + b"\n")
    _watchdog.stdin.flush()


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_protocol(item):
    global _watching
    limit = getattr(getattr(item, "module", None), "TEST_TIMEOUT_S", None) or LIMIT_S
    _tell(item.config, [limit + DUMP_S, f"\n{item.nodeid} ran longer than {limit:g} s (a wait that never ends): its process "
                        "ends here, and every thread stood where it is shown above\n"])
    faulthandler.dump_traceback_later(limit, file=_stderr)
    _watching = True
    try:
        return (yield)
    finally:
        _over(item.config)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_logfinish(nodeid, location):
    """Before the server suite's conftest sets faulthandler's one timer for what follows the last test."""
    _over(None)


def _over(config):
    global _watching
    if _watching:
        _watching = False
        faulthandler.cancel_dump_traceback_later()
        with contextlib.suppress(OSError):            # somebody ended it: the next test starts another
            _tell(config, None)


def pytest_report_header(config):
    return f"hang guard: a test may take {LIMIT_S:g} s, or its module's TEST_TIMEOUT_S"
