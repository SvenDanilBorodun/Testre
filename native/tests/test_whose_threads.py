# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whose a thread is (``tools/whose_threads.py``), planted: whoever leaves one behind is red itself and says which and from
where, and the test it ends in is not."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys

import pytest

TESTS = Path(__file__).resolve().parent

pytestmark = pytest.mark.depsfree
CONFTEST = f"""
import importlib.util, sys
spec = importlib.util.spec_from_file_location("ours", {str(TESTS / "conftest.py")!r})
ours = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ours)
globals().update({{name: getattr(ours, name) for name in dir(ours) if name.startswith("pytest_")}})
sys.modules["whose_threads"].WITHIN_S = 0.5
"""
PLANTED = """
import gc, socket, threading, time
import pytest
pytestmark = pytest.mark.depsfree
GO = threading.Event()

def runs(target, name):
    threading.Thread(target=target, name=name, daemon=True).start()

def ends_with_an_error():
    GO.wait()
    raise SystemExit

def fails():
    time.sleep(0.1)
    raise LookupError

@pytest.fixture(scope="module")
def ends_it():
    over = threading.Event()
    runs(over.wait, "the fixture's")
    yield
    over.set()

@pytest.fixture(scope="module")
def forgets_it():
    runs(threading.Event().wait, "forgotten")

@pytest.fixture(scope="module")
def serves():
    asked, served, over = threading.Event(), threading.Event(), threading.Event()
    def serve():
        asked.wait()
        runs(over.wait, "one served")
        served.set()
    runs(serve, "the server")
    yield lambda: (asked.set(), served.wait())
    over.set()

@pytest.fixture(scope="session")
def ends_when_told():
    runs(ends_with_an_error, "of the session")

@pytest.fixture
def ends_badly():
    yield
    runs(fails, "beside it")
    runs(ends_with_an_error, "after it")
    time.sleep(0.3)
    raise KeyError("its own end")

"""
LEAVES = {
    "a thread": ("def test_it(): runs(ends_with_an_error, 'cam-scene')", r"'cam-scene', begun at .*planted.py:\d+ [(]runs[)]\n.*[(]test_it[)]\n.*now at .*[(]ends_with_an_error[)]"),
    "a thread of a thread": ("def test_it(): runs(lambda: runs(ends_with_an_error, 'grandchild'), 'child')", "'grandchild', begun at "),
    "an error while it is waited for": ("def test_it(): runs(fails, 'late')", "Exception in thread late"),
    "one that ends in time": ("def test_it(): runs(lambda: time.sleep(0.1), 'in time')", ""),
    "one that the collector ends": ("def test_it():\n    gc.disable()\n    ours, theirs = socket.socketpair()\n    held = [ours]\n"
                                    "    held.append(held)\n    runs(lambda: theirs.recv(1), 'of a circle')", ""),
    "one of the process": ("def test_it(): runs(GO.wait, 'edubotics-log-sink')", ""),
    "one its fixture ends": ("def test_it(ends_it): pass", ""),
    "one that a fixture's thread begins while the test is on": ("def test_it(serves): serves()", "")}


def _run(folder: Path, name: str, text: str) -> tuple:
    (folder / "conftest.py").write_text(CONFTEST, encoding="utf-8")
    (folder / name).write_text(PLANTED + text, encoding="utf-8")
    ran = subprocess.run([sys.executable, "-m", "pytest", "-rA", "-p", "no:cacheprovider", "--rootdir", str(folder), str(folder)],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    said = re.findall(r"^(PASSED|FAILED|ERROR) \S+::(\w+)", ran.stdout, re.MULTILINE)
    return {name: how for how, name in sorted(said, reverse=True)}, ran.stdout           # a test and its end are both said: the error


@pytest.mark.parametrize("what", LEAVES)
def test_whoever_leaves_a_thread_is_red_and_not_the_one_it_ends_in(tmp_path, what):
    test, said = LEAVES[what]
    red, output = _run(tmp_path, "test_sandbox_planted.py", test + "\n\ndef test_the_next():\n    GO.set()\n    time.sleep(0.2)\n")
    assert red == {"test_it": "ERROR" if said else "PASSED", "test_the_next": "PASSED"}, output
    assert re.search(said, output) and ("left behind" in output) is ("begun" in said), output


@pytest.mark.parametrize("last", ["def test_it(): says(1900)", "def test_it(): atexit.register(says, 1900)"], ids=["a test", "what runs after them all"])
@pytest.mark.parametrize("writes", ["logger.Logger('x').info", "log_drain.Aside(sys.__stderr__).write"])
def test_python_ends_after_the_last_line_and_not_in_the_middle_of_one(tmp_path, writes, last):
    """Cut off there, the writer keeps ``stderr``'s lock and Python aborts with exit 134, though every test has passed: 7 and 8 of 12 times."""
    engine = Path(__file__).resolve().parents[1] / "engine"
    (tmp_path / "conftest.py").write_text(CONFTEST, encoding="utf-8")
    (tmp_path / "test_planted.py").write_text(
        f"import atexit, sys\nimport pytest\npytestmark = pytest.mark.depsfree\nsys.path.insert(0, {str(engine)!r})\nfrom edubotics_proc import log_drain\nfrom edubotics_runtime import logger\n"
        f"WRITES = {writes}\ndef says(many):\n    for number in range(1, many + 1): WRITES(f'line {{number}} ' + 200 * 'y' + '\\n')\n{last}\n", encoding="utf-8")
    ran = subprocess.run([sys.executable, "-m", "pytest", "-q", "-s", "-p", "no:cacheprovider", "--rootdir", str(tmp_path), str(tmp_path)],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert ran.returncode == 0 and "1 passed" in ran.stdout, (ran.returncode, ran.stderr[-400:])
    assert "line 1900 " in ran.stderr


def test_a_red_beside_something_left_behind_says_so_and_no_other_does(tmp_path):
    red, output = _run(tmp_path, "test_planted.py", "def test_before(): assert 1 == 2\n\ndef test_it():\n    runs(GO.wait, 'cam-scene')\n    runs(GO.wait, 'page')\n\n"
                       "def test_well(): pass\n\ndef test_skipped(): pytest.skip()\n\ndef test_the_next(): assert 3 == 4\n\n"
                       "def test_the_last():\n    GO.set()\n    time.sleep(0.2)\n    assert 5 == 6\n")
    assert red == {"test_before": "FAILED", "test_it": "ERROR", "test_well": "PASSED", "test_the_next": "FAILED", "test_the_last": "FAILED"}, output
    own = said_beside(output)                # each test's own error: where ``CI`` is set, pytest's summary says all of it once more
    assert own == [("test_the_next", "test_planted.py::test_it")], output


def said_beside(output: str) -> list:
    """``(the test, whose threads)`` of each such word in the errors themselves, the lines that begin with „E“."""
    test, found = "", []
    for line in output.splitlines():
        if heading := re.fullmatch(r"_+ (?:ERROR at \w+ of )?(\w+)(?:\[.*\])? _+", line):
            test = heading[1]
        elif said := re.match(r"E .*BESIDE THIS TEST RAN WHAT (\S+) HAD LEFT BEHIND: 2 threads, \['cam-scene', 'page'\]", line):
            found.append((test, said[1]))
    return found


def test_the_look_for_that_word_sees_a_second_test_that_says_it_and_no_summary():
    said = "E       BESIDE THIS TEST RAN WHAT test_planted.py::test_it HAD LEFT BEHIND: 2 threads, ['cam-scene', 'page']. First see"
    one = f"_____ test_the_next _____\nE       assert 3 == 4\n{said}\n=== short test summary info ===\nFAILED x - AssertionError: assert 3 == 4\n{said[8:]}\n"
    assert said_beside(one) == [("test_the_next", "test_planted.py::test_it")]
    assert said_beside(f"{one}_____ test_the_last _____\nE       assert 5 == 6\n{said}\n") == [
        ("test_the_next", "test_planted.py::test_it"), ("test_the_last", "test_planted.py::test_it")]


def test_a_fixture_that_forgets_its_thread_is_named(tmp_path):
    """It lives as long as its file, so the file's last test says it."""
    red, output = _run(tmp_path, "test_sandbox_planted.py", "def test_it(forgets_it): pass\n\ndef test_the_last(): pass\n")
    assert red == {"test_it": "PASSED", "test_the_last": "ERROR"} and "'forgotten', begun by the fixture 'forgets_it' at " in output, output
    assert re.search(r"now at .*threading.py:\d+ [(]wait[)]", output), output


def test_the_end_of_a_test_that_fails_takes_its_threads_errors_along(tmp_path):
    red, output = _run(tmp_path, "test_sandbox_planted.py",
                       "def test_it(ends_badly): pass\n\ndef test_the_next():\n    GO.set()\n    time.sleep(0.2)\n")
    assert red == {"test_it": "ERROR", "test_the_next": "PASSED"} and "its own end" in output, output
    assert "and in a thread: Exception in thread beside it" in output, output


@pytest.mark.parametrize("name, raises, is_error", [
    ("test_planted.py", "SystemExit", False), ("test_planted.py", "LookupError", True),
    ("test_planted.py", "SystemExit then LookupError", True), ("test_sandbox_planted.py", "SystemExit", True)])
def test_an_error_is_one_in_every_file_and_the_end_of_a_thread_is_none(tmp_path, name, raises, is_error):
    """But in a test of the sandbox, where a program's own ``SystemExit`` may not get so far. An error on the way out of one is an
    error too: by its type, for its text has both names in it."""
    first, _, then = raises.partition(" then ")
    end = f"raise {first}" if not then else f"\n        try: raise {first}\n        finally: raise {then}"
    red, output = _run(tmp_path, name, f"def test_it():\n    def ends(): {end}\n    runs(ends, 'its own')\n    time.sleep(0.2)\n")
    assert red == {"test_it": "FAILED" if is_error else "PASSED"}, output


@pytest.mark.parametrize("begins", ["def test_it(ends_when_told)", "runs(ends_with_an_error, 'before any test')\n\ndef test_it()"])
def test_the_sandbox_hears_a_thread_that_is_no_test_s_own(tmp_path, begins):
    red, output = _run(tmp_path, "test_sandbox_planted.py", f"{begins}:\n    GO.set()\n    time.sleep(0.2)\n")
    assert red == {"test_it": "FAILED"}, output
