# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A test that never ends costs minutes on Windows, not the leg (spec C, C5-08): ``tools/hang_guard.py``, held on every
platform by the calls no signal and no Python thread can end, and on Windows by the one that hung a run for 70 minutes, a
library that never finishes loading. Each case is a pytest of its own with a bound of its own."""

from __future__ import annotations

import ast
import contextlib
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import time

import pytest

REPO = Path(__file__).resolve().parents[2]
TOOLS = REPO / "native" / "tests" / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(REPO / "native" / "protocol"))
import hang_guard  # noqa: E402
import reference_paths  # noqa: E402

CHILD_BOUND_S = 60
LIMIT_S, NAMED_S, ENDED_S = 1.5, 1.0, 1.0              # the stacks, the test's name, the end

CONFTEST = f"""
    import sys
    sys.path.insert(0, {str(TOOLS)!r})
    import hang_guard
    hang_guard.LIMIT_S, hang_guard.DUMP_S = {LIMIT_S}, {NAMED_S}
    def pytest_configure(config):
        config.pluginmanager.register(hang_guard)
"""
# A second thread waits too: a hang is often between two of them.
HANGS = """
    import ctypes, pathlib, sys, threading, time
    import pytest
    def the_other_thread():
        threading.Event().wait()
    threading.Thread(target=the_other_thread, daemon=True).start()
    def hangs():
        pathlib.Path(__file__).with_name('since').write_text(str(time.time()))
        {hangs}
    @pytest.fixture(scope='module')
    def something():
        yield
        {in_the_end}
    def test_it_passes_first(something):
        pass
    def test_hangs():
        {in_the_test}
"""
A_WAIT = "threading.Event().wait()"
# Python runs nothing any more, no handler and no other thread.
KEEPS_THE_INTERPRETER = "ctypes.PyDLL('kernel32').Sleep(0xFFFFFFFF) if sys.platform == 'win32' else ctypes.PyDLL(None).pause()"
# What a library does that waits for something while Windows loads it: the process can start no thread and cannot end itself
# (ExitProcess waits for the same lock).
NEVER_FINISHES_LOADING = (
    "ctypes.WinDLL('ntdll').LdrLockLoaderLock(0, None, ctypes.byref(ctypes.c_size_t())); threading.Event().wait()")


def _pytest(folder: Path, text: str, *options: str, stderr=None) -> tuple:
    """The child's exit code (``None``: still there after its bound), and everything it and its watchdog wrote."""
    (folder / "conftest.py").write_text(textwrap.dedent(CONFTEST), "utf-8")
    (folder / "test_child.py").write_text(textwrap.dedent(text), "utf-8")
    output = folder / "output.txt"
    with open(output, "wb") as out:                      # no pipe: a watchdog would hold it open
        child = subprocess.Popen([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rA", *options, str(folder)],
                                 cwd=folder, stdin=subprocess.DEVNULL, stdout=out, stderr=stderr or out)
    try:
        code = child.wait(CHILD_BOUND_S)
    except subprocess.TimeoutExpired:
        child.kill()
        code = None
    return code, output.read_text("utf-8", "replace")


def _ended(folder: Path, code) -> None:
    """From outside, and when it was time."""
    assert code == (9 if sys.platform == "win32" else -9)
    took = time.time() - float((folder / "since").read_text())
    assert LIMIT_S < took < 3 * (LIMIT_S + NAMED_S + ENDED_S), "not at its limit"


IN_BOTH_PLACES = pytest.mark.parametrize("where", ["in_the_test", "in_the_end"])


@pytest.mark.depsfree
@IN_BOTH_PLACES
@pytest.mark.parametrize("hangs", [A_WAIT, KEEPS_THE_INTERPRETER], ids=["a wait", "a call that keeps the interpreter"])
def test_what_never_returns_is_ended_named_and_shown_with_every_thread(tmp_path, hangs, where):
    """Also the end of a module's fixture, which the last test of the module carries."""
    code, out = _pytest(tmp_path, HANGS.format(hangs=hangs, **{"in_the_test": "pass", "in_the_end": "pass", where: "hangs()"}))
    _ended(tmp_path, code)
    assert "test_child.py::test_hangs ran longer than 1.5 s" in out, out[-3000:]
    stacks = out[out.index("Timeout (0:00:01.5"):]
    assert " in hangs" in stacks and " in the_other_thread" in stacks, out[-3000:]
    assert "passed" not in out, "the process is gone, no summary follows"


@pytest.mark.windows
@IN_BOTH_PLACES
def test_a_library_that_never_finishes_loading_is_ended_like_any_other(tmp_path, where):
    test_what_never_returns_is_ended_named_and_shown_with_every_thread(tmp_path, NEVER_FINISHES_LOADING, where)


@pytest.mark.depsfree
def test_the_end_waits_for_nobody_who_reads_what_is_said(tmp_path):
    reads, writes = os.pipe()
    os.set_blocking(writes, False)
    try:
        while True:                                      # until no byte more fits in it
            os.write(writes, b"x")
    except BlockingIOError:
        os.set_blocking(writes, True)
    code, _ = _pytest(tmp_path, HANGS.format(hangs=A_WAIT, in_the_test="hangs()", in_the_end="pass"), stderr=writes)
    _ended(tmp_path, code)
    os.close(reads)
    os.close(writes)


@pytest.mark.stack
def test_under_xdist_the_run_ends_with_it_red_and_named(tmp_path):
    """As the server suite runs on the legs."""
    code, out = _pytest(tmp_path, HANGS.format(hangs=KEEPS_THE_INTERPRETER, in_the_test="hangs()",
                                               in_the_end="pass"), "-n", "1", "--dist", "loadfile", "--max-worker-restart=0")
    assert code == 1 and "1 failed, 1 passed" in out, f"{code}: {out[-3000:]}"
    assert "crashed while running 'test_child.py::test_hangs'" in out, out[-3000:]


@pytest.mark.depsfree
def test_a_test_within_its_limit_is_left_alone(tmp_path):
    """Its watch ends with it: the next test has a limit of its own, its module's when it names one, and what follows the
    last one (a run's report, its workers' end) has none."""
    code, out = _pytest(tmp_path, """
        import time, hang_guard
        def test_one():
            time.sleep(1)
        def test_two():
            time.sleep(1)
            hang_guard._watchdog.kill()                 # a watchdog somebody ended is started again
            hang_guard._watchdog.wait()
        def test_three(request):
            assert hang_guard._watchdog.poll() is None
            request.config.add_cleanup(lambda: time.sleep(5))
    """)
    assert code == 0 and "3 passed" in out and "Timeout" not in out, f"{code}: {out[-3000:]}"
    (tmp_path / "conftest.py").unlink()
    code, out = _pytest(tmp_path, """
        import time
        TEST_TIMEOUT_S = 30
        def test_one():
            time.sleep(5)
    """)
    assert code == 0 and "1 passed" in out and "Timeout" not in out, f"{code}: {out[-3000:]}"


@pytest.mark.windows
def test_every_test_of_this_run_is_watched(pytestconfig):
    import hang_guard
    assert pytestconfig.pluginmanager.is_registered(hang_guard) and hang_guard._watching


def _own_bounds(path: Path) -> tuple:
    """The guard's limit for the tests of a module, and every bound in seconds that the module sets itself."""
    names, tree = {}, ast.parse(path.read_text("utf-8"))

    def seconds(node):
        with contextlib.suppress(Exception):
            value = eval(compile(ast.Expression(node), str(path), "eval"), {"__builtins__": {}}, names)
            return value if isinstance(value, (int, float)) else None

    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and (value := seconds(node.value)) is not None:
            names[node.targets[0].id] = value
    given = [seconds(part.value) for part in ast.walk(tree) if isinstance(part, ast.keyword) and part.arg in ("timeout", "bound_s")]
    return names.pop("TEST_TIMEOUT_S", hang_guard.LIMIT_S), [
        value for value in (*given, *(names[n] for n in names if n.endswith(("BOUND_S", "TIMEOUT_S")))) if value]


@pytest.mark.depsfree
def test_the_guard_comes_after_every_bound_a_test_has_itself():
    """That one ends its child alone, says what stood still and lets the run go on. (Three tests of the server suite had
    the guard's own 600 s.)"""
    files = [*REPO.glob("native/tests/**/test_*.py"), *REPO.glob(f"{reference_paths.SERVER_PACKAGE_PARENT}/test/test_*.py")]
    bounds = {path.name: _own_bounds(path) for path in files}
    assert sum(len(own) for _, own in bounds.values()) > 150
    assert {name: max(own) for name, (limit, own) in bounds.items() if own and max(own) >= limit} == {}
