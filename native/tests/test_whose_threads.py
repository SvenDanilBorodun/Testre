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


@pytest.mark.parametrize("raises, is_error", [("SystemExit", False), ("LookupError", True), ("SystemExit then LookupError", True)])
def test_an_error_is_one_in_every_file_and_the_end_of_a_thread_is_none(tmp_path, raises, is_error):
    """An error on the way out of a ``SystemExit`` too: by its type, for its text has both names in it."""
    first, _, then = raises.partition(" then ")
    end = f"raise {first}" if not then else f"\n        try: raise {first}\n        finally: raise {then}"
    red, output = _run(tmp_path, "test_planted.py", f"def test_it():\n    def ends(): {end}\n    runs(ends, 'its own')\n    time.sleep(0.2)\n")
    assert red == {"test_it": "FAILED" if is_error else "PASSED"}, output
