"""A per-test time limit for the Daten 2.0 tests that wait on threads, sockets
or processes (V1-3, the pytest twin of robotis_ai_setup/tests/timeout_guard.py):
a wait the code under test never ends FAILS within the limit instead of hanging
the run until the CI job's own timeout.

Not a test module; a test module opts in by importing the fixture:
``from daten_timeout import per_test_time_limit  # noqa: F401`` (an autouse
fixture imported into a module applies to every test in it). The limit is the
module's ``TEST_TIMEOUT_S`` when set, else ``DEFAULT_TIMEOUT_S``.

``SIGALRM`` raises ``TestTimedOut`` in the main thread wherever the test waits;
it derives from ``BaseException`` so the product's ``except Exception`` cannot
swallow it, and it re-fires every ``REFIRE_S`` until the test has returned.
POSIX main thread only.

Windows has no such signal, and nothing inside a process can end every wait there
(spec C, C5-08): a call that keeps the interpreter stops every Python thread, and a
library that stands still while Windows loads it stops ``ExitProcess`` too, so
neither a timer thread nor faulthandler's ``exit=True`` would end it. So
``WATCHDOG``: at the limit faulthandler's C thread writes every thread's stack, and
``DUMP_S`` later a process of its own names the test and ends this one from outside
(``TerminateProcess``, which waits for nothing in it). Under pytest-xdist the rest of
the run goes on: the controller reports the test as failed and starts another worker.
That one is handed the test again (``--dist loadfile`` puts a dead worker's file back
whole, and gives up after four dead workers per process), so it fails there at once.
"""

import contextlib
import faulthandler
import json
import os
import signal
import subprocess
import sys
import threading

import pytest

DEFAULT_TIMEOUT_S = 120.0
REFIRE_S = 5.0
WATCHDOG = not hasattr(signal, 'SIGALRM')
DUMP_S = 5.0                           # from the stacks to the end of the process


class TestTimedOut(BaseException):
    """A test ran past its time limit (a hang turned into a failure)."""

    __test__ = False                                  # not a test class


@pytest.fixture(autouse=True)
def per_test_time_limit(request):
    limit = getattr(request.module, 'TEST_TIMEOUT_S', DEFAULT_TIMEOUT_S)
    name = request.node.nodeid
    if limit and WATCHDOG:
        with _watched(request, name, limit):
            yield
        return
    if not limit or threading.current_thread() is not threading.main_thread():
        yield
        return

    def fire(signum, frame):
        raise TestTimedOut(f'{name} ran longer than {limit:g} s (a wait that never ends)')
    previous = signal.signal(signal.SIGALRM, fire)
    signal.setitimer(signal.ITIMER_REAL, float(limit), REFIRE_S)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


# One line per change: [seconds, the test, what to say, the run's note of ended tests or null], or null when the test is
# over. The end of the stream is the end of the tests' process. It imports nothing after its first read (a thread's
# wait on stdin holds up Windows' loader).
_WATCHDOG = '''
import json, os, sys, threading
def end(test, says, note):
    try:
        os.write(2, says.encode())
        if note:
            with open(note, "a", encoding="utf-8") as f:
                f.write(test + "\\n")
    finally:
        os.kill(int(sys.argv[1]), 9)
timer = None
for line in sys.stdin:
    if timer is not None:
        timer.cancel()
    watch = json.loads(line)
    timer = watch and threading.Timer(watch[0], end, watch[1:])
    if timer:
        timer.daemon = True
        timer.start()
'''
_watchdog = None                       # this process's one, started by its first guarded test
_stderr = None                         # the run's own stderr, not the file pytest puts in its place during a test


def _tell(request, watch):
    global _watchdog, _stderr
    if _watchdog is None or _watchdog.poll() is not None:
        if _stderr is None:
            with request.config.pluginmanager.getplugin('capturemanager').global_and_fixture_disabled():
                _stderr = os.dup(2)
        _watchdog = subprocess.Popen([sys.executable, '-I', '-S', '-c', _WATCHDOG, str(os.getpid())],
                                     stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=_stderr)
    _watchdog.stdin.write(json.dumps(watch).encode() + b'\n')
    _watchdog.stdin.flush()


@contextlib.contextmanager
def _watched(request, test, limit):
    note = None
    if hasattr(request.config, 'workerinput'):        # the folder all workers of one run share
        note = request.getfixturevalue('tmp_path_factory').getbasetemp().parent / 'ended-for-a-hang.txt'
        if note.is_file() and test in note.read_text(encoding='utf-8').splitlines():
            pytest.fail(f'{test} ended a worker of this run (a wait that never ends): its stacks are in the output')
    _tell(request, [limit + DUMP_S, test, f'\n{test} ran longer than {limit:g} s (a wait that never ends): its process '
                    'ends here, and every thread stood where it is shown above\n', note and str(note)])
    faulthandler.dump_traceback_later(limit, file=_stderr)
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()
        with contextlib.suppress(OSError):            # it was ended: the next test starts another
            _tell(request, None)
