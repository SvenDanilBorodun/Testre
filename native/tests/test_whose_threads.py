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
sys.path.insert(0, str(TESTS / "tools"))
import whose_threads  # noqa: E402

pytestmark = pytest.mark.depsfree
CONFTEST = f"""
import importlib.util, sys
spec = importlib.util.spec_from_file_location("ours", {str(TESTS / "conftest.py")!r})
ours = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ours)
globals().update({{name: getattr(ours, name) for name in dir(ours) if name.startswith("pytest_")}})
sys.modules["whose_threads"].WITHIN_S = 0.5
sys.modules["whose_threads"].STILL_FORGET.add("test_sandbox_forgetful.py")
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

"""
LEAVES = {
    "a thread": ("def test_it(): runs(ends_with_an_error, 'cam-scene')", r"'cam-scene', begun at .*planted.py:\d+ [(]runs[)]\n.*[(]test_it[)]\n.*now at .*[(]ends_with_an_error[)]"),
    "a thread of a thread": ("def test_it(): runs(lambda: runs(ends_with_an_error, 'grandchild'), 'child')", "'grandchild', begun at "),
    "an error while it is waited for": ("def test_it(): runs(fails, 'late')", "Exception in thread late"),
    "one that ends in time": ("def test_it(): runs(lambda: time.sleep(0.1), 'in time')", ""),
    "one that the collector ends": ("def test_it():\n    gc.disable()\n    ours, theirs = socket.socketpair()\n    held = [ours]\n"
                                    "    held.append(held)\n    runs(lambda: theirs.recv(1), 'of a circle')", ""),
    "one of the process": ("def test_it(): runs(GO.wait, 'edubotics-log-sink')", ""),
    "one its fixture ends": ("def test_it(ends_it): pass", "")}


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


def test_a_fixture_that_forgets_its_thread_is_named(tmp_path):
    """It lives as long as its file, so the file's last test says it."""
    red, output = _run(tmp_path, "test_sandbox_planted.py", "def test_it(forgets_it): pass\n\ndef test_the_last(): pass\n")
    assert red == {"test_it": "PASSED", "test_the_last": "ERROR"} and "'forgotten', begun by the fixture 'forgets_it' at " in output, output


def test_a_file_whose_rig_still_forgets_is_not_red_and_nobody_after_it(tmp_path):
    red, output = _run(tmp_path, "test_sandbox_forgetful.py", "def test_it(): runs(ends_with_an_error, 'known')\n\n"
                       "def test_the_next():\n    GO.set()\n    time.sleep(0.2)\n")
    assert set(red.values()) == {"PASSED"}, output


def test_the_list_of_rigs_that_forget_goes_with_their_repair():
    """The arm bridge's branch repairs them all, and brings a bound for each file (``tools/leaves.py``). With both here the list
    goes, and so does that bound's count of threads: this one says whose they are."""
    assert not (TESTS / "tools" / "leaves.py").exists() or not whose_threads.STILL_FORGET, "delete STILL_FORGET, and THREADS in leaves.py"
    assert all((TESTS / name).exists() for name in whose_threads.STILL_FORGET)
