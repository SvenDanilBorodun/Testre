"""V1-3: ``daten_timeout.per_test_time_limit`` turns a test that waits forever
into a failure within its limit, and the next test runs. Each hanging module runs
in a child pytest with a hard timeout, so a broken guard fails here instead of
hanging.

Where there is SIGALRM the test fails in its process, through ``except Exception``
and through a bare ``except:``. Windows' guard (spec C, C5-08) ends the process: it
is held here on every platform, by the calls no signal and no Python thread can end,
and on Windows by the one that hung a run for 70 minutes, a library that never
finishes loading.
"""

import json
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import textwrap

import pytest

from physical_ai_server.utils import platform_compat as PC

HERE = Path(__file__).resolve().parent
CHILD_BOUND_S = 60


def _pytest(tmp_path, text, *options):
    """The child pytest's exit code and everything it, its workers and its watchdog wrote."""
    shutil.copy(HERE / 'daten_timeout.py', tmp_path / 'daten_timeout.py')
    (tmp_path / 'test_hangs.py').write_text(textwrap.dedent(text), encoding='utf-8')
    output = tmp_path / 'output.txt'
    with open(output, 'wb') as out:                      # no pipe: a worker that hangs would hold it open
        p = PC.start_worker(subprocess.Popen, [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', '-rA',
                                               *options, str(tmp_path)], 10, cwd=str(tmp_path), stdout=out, stderr=out)
    try:
        code = p.wait(CHILD_BOUND_S)
    except subprocess.TimeoutExpired:
        code = f'still there after {CHILD_BOUND_S} s'
    finally:
        PC.kill_tree(p)
    return code, output.read_text(encoding='utf-8', errors='replace')


if hasattr(signal, 'SIGALRM'):                          # Windows' guard is WATCHDOG, below
    def test_a_wait_that_never_ends_fails_within_the_limit(tmp_path):
        code, out = _pytest(tmp_path, '''
            import time
            import daten_timeout
            from daten_timeout import per_test_time_limit  # noqa: F401
            daten_timeout.REFIRE_S = 0.2
            TEST_TIMEOUT_S = 0.3

            def test_poll():
                while True:
                    time.sleep(0.01)

            def test_swallowed_by_except_exception():
                while True:
                    try:
                        time.sleep(0.05)
                    except Exception:              # the product's own broad handler
                        pass

            def test_swallowed_once_by_a_bare_except():
                swallowed = []
                while True:
                    try:
                        time.sleep(0.05)
                    except:                        # the worst case: it catches the first firing
                        swallowed.append(1)
                        if len(swallowed) > 1:
                            raise

            def test_the_next_test_runs():
                assert True
        ''')
        assert code == 1, f'{code}: {out[-3000:]}'
        assert '3 failed, 1 passed' in out, out[-3000:]
        assert out.count('TestTimedOut') >= 3, out[-3000:]


# The guard Windows has, forced on every platform. A second thread waits too: a hang is often between two of them.
WATCHED = '''
    import ctypes, sys, threading, time
    import daten_timeout
    from daten_timeout import per_test_time_limit  # noqa: F401
    daten_timeout.WATCHDOG, daten_timeout.DUMP_S = True, 1.0
    TEST_TIMEOUT_S = 1.5

    def the_other_thread():
        threading.Event().wait()
    threading.Thread(target=the_other_thread, daemon=True).start()

    def test_it_passes_first():
        pass

    def test_hangs():
        {hangs}

    def test_the_next_test_runs():
        time.sleep(2 * TEST_TIMEOUT_S)                  # a time limit of its own
'''
HANGS = {
    'a wait': 'threading.Event().wait()',
    # Python runs nothing any more, no handler and no other thread.
    'a call that keeps the interpreter': (
        "ctypes.PyDLL('kernel32').Sleep(0xFFFFFFFF)" if sys.platform == 'win32' else 'ctypes.PyDLL(None).pause()'),
}
if sys.platform == 'win32':
    # What a library does that waits for something while Windows loads it: the process can start no thread and cannot
    # end itself (ExitProcess waits for the same lock).
    HANGS['a library that never finishes loading'] = (
        "ctypes.WinDLL('ntdll').LdrLockLoaderLock(0, None, ctypes.byref(ctypes.c_size_t())); threading.Event().wait()")


@pytest.mark.parametrize('hangs', HANGS.values(), ids=HANGS)
def test_the_watchdog_ends_what_never_returns_names_it_and_shows_every_thread(tmp_path, hangs):
    code, out = _pytest(tmp_path, WATCHED.format(hangs=hangs), '-k', 'not next')
    assert code == (9 if sys.platform == 'win32' else -9), f'{code}: {out[-3000:]}'
    assert 'test_hangs.py::test_hangs ran longer than 1.5 s' in out, out[-3000:]
    stacks = out[out.index('Timeout (0:00:01.5'):]
    assert ' in test_hangs' in stacks and ' in the_other_thread' in stacks, out[-3000:]
    assert '1 passed' not in out, 'the process is gone, no summary follows'


def test_under_xdist_a_hang_costs_its_own_test_alone(tmp_path):
    """As the native legs run: the controller reports the ended worker as that test's failure and starts another, which
    is handed the test again. Without the note it hung in five workers in turn, and the tests behind it never ran."""
    pytest.importorskip('xdist')
    code, out = _pytest(tmp_path, WATCHED.format(hangs=HANGS['a call that keeps the interpreter']).replace(
        'time.sleep(2 * TEST_TIMEOUT_S)', 'time.sleep(TEST_TIMEOUT_S / 2)'), '-n', '1', '--dist', 'loadfile')
    assert code == 1 and '1 failed, 2 passed, 1 error' in out, f'{code}: {out[-3000:]}'
    assert "crashed while running 'test_hangs.py::test_hangs'" in out, out[-3000:]
    assert 'test_hangs.py::test_hangs ended a worker of this run' in out, out[-3000:]


def test_a_test_within_its_limit_is_left_alone(tmp_path):
    """Its watch ends with it: the next test has a limit of its own, and what follows the last one has none."""
    code, out = _pytest(tmp_path, '''
        import time
        import daten_timeout
        from daten_timeout import per_test_time_limit  # noqa: F401
        daten_timeout.WATCHDOG, daten_timeout.DUMP_S = True, 0.1
        TEST_TIMEOUT_S = 1.5

        def test_one():
            time.sleep(1)

        def test_two():
            time.sleep(1)

        class TestLast:
            @classmethod
            def teardown_class(cls):
                time.sleep(3)

            def test_three(self):
                daten_timeout._watchdog.kill()          # a watchdog somebody ended is started again
                daten_timeout._watchdog.wait()

            def test_four(self):
                assert daten_timeout._watchdog.poll() is None
    ''')
    assert code == 0 and '4 passed' in out and 'Timeout' not in out, f'{code}: {out[-3000:]}'


def test_the_default_limit_is_generous():
    import daten_timeout
    assert daten_timeout.DEFAULT_TIMEOUT_S == 120.0
    assert json.dumps(daten_timeout.REFIRE_S) == '5.0'
    assert daten_timeout.WATCHDOG is (sys.platform == 'win32') and daten_timeout.DUMP_S == 5.0
