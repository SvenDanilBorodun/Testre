# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The bound on what a test file leaves in the process of the whole suite (``tools/leaves.py``), planted: one that keeps a
thread, a file or its memory for each of its tests is red by itself, on a workstation as well."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path.insert(0, str(TOOLS))
import leaves  # noqa: E402

pytestmark = pytest.mark.depsfree
CONFTEST = f"""
import sys
sys.path.insert(0, {str(TOOLS)!r})
import leaves
from leaves import nothing_is_left_behind
leaves.WITHIN_S = 0.5
"""
FILE = """
import os, threading, _thread
import pytest
KEPT = []

@pytest.mark.parametrize("n", range({n}))
def test_it(n):
    {does}
"""
LEAVES = {
    "threads": (leaves.THREADS + 1, "threading.Thread(target=threading.Event().wait, daemon=True, name=f'rig-{n}').start()", "threads ({'rig': "),
    "threads that threading did not begin": (leaves.THREADS + 1,
        "met = _thread.allocate_lock(); met.acquire(); _thread.start_new_thread(lambda: (met.release(), threading.Event().wait()), ()); met.acquire()",
        "threads ({'not of threading': "),
    "files": (leaves.FILES + 1, "KEPT.append(open(os.devnull))", "open files"),
    "memory": (9, "KEPT.append(os.urandom(50 << 20))", " MB"),
    "a circle": (leaves.FILES + 1, "a, b = [open(os.devnull)], []; a.append(b); b.append(a)", ""),
    "nothing": (3, "threading.Thread(target=len, args=((),)).start()", "")}


@pytest.mark.parametrize("what", [pytest.param(what, marks=pytest.mark.skipif(
    what == "files" and sys.platform == "win32", reason="Windows has no list of a process's open files")) for what in LEAVES])
def test_a_file_that_leaves_something_is_red_itself_and_not_the_next(tmp_path, what):
    times, does, said = LEAVES[what]
    (tmp_path / "conftest.py").write_text(CONFTEST, encoding="utf-8")
    (tmp_path / "test_a.py").write_text(FILE.format(n=times, does=does), encoding="utf-8")
    (tmp_path / "test_b.py").write_text(FILE.format(n=1, does="pass"), encoding="utf-8")
    ran = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-W", "ignore", str(tmp_path)],
                         capture_output=True, text=True, encoding="utf-8", timeout=120, cwd=tmp_path)
    red = [line for line in ran.stdout.splitlines() if line.startswith("ERROR")]
    assert (ran.returncode, len(red)) == ((1, 1) if said else (0, 0)), ran.stdout[-3000:]
    assert ("test_a.py leaves " in ran.stdout) is bool(said) and said in ran.stdout and f"{times + 1} passed" in ran.stdout
