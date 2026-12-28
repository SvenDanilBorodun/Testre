# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The dependency-free part of ``native/tests`` on python-tests' interpreter (spec C, C4-01).

Spec C's native tests run with pytest from ``native/tests`` (the proof workflow's two legs run them
all on the native stack). Those marked ``depsfree`` read files only, and this bridge runs exactly
them, ``python -m pytest native/tests -m depsfree``, in a child of the interpreter that runs this
module: python-tests' Python 3.12 with numpy 1.26.4 (acceptance 0), so a pull request that breaks a
lock, the interpreter pin or the registry fails there too, without the native stack.

The spec names this bridge ``test_native_c_suite.py``. Since 2026-12-11 every ``test_native_*``
module runs in ci.yml's native-tests job (``.github/scripts/unit_test_partition.py``), whose
interpreter has no pytest; this name keeps it in python-tests, which acceptance 0 names.

Every ``depsfree`` test must pass and none may skip: the count of passed tests is at least the
number of ``@pytest.mark.depsfree`` tests the files declare.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NATIVE_TESTS = REPO / "native" / "tests"


def _declared_depsfree() -> int:
    count = 0
    for path in sorted(NATIVE_TESTS.glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test"):
                if any(ast.unparse(d) == "pytest.mark.depsfree" for d in node.decorator_list):
                    count += 1
    return count


def _summary(result: subprocess.CompletedProcess) -> str:
    """pytest's last line, from stdout alone: a daemon thread of a test may still write to stderr after it."""
    return result.stdout.strip().splitlines()[-1]


def _what_is_red(result: subprocess.CompletedProcess) -> str:
    """The red ones by name and why, then the end of it all: the product's own log lines had pushed both out of it."""
    lines = result.stdout.splitlines()
    named = [line[:400] for line in lines if line.startswith(("FAILED ", "ERROR "))]
    why = [line[:400] for line in lines if line.startswith("E  ")]
    return "\n".join([*named, *why[:60], "...", (result.stdout + result.stderr)[-3000:]])


class TheDepsfreeNativeTestsPassHere(unittest.TestCase):
    def test_the_red_ones_are_named_however_much_the_product_says(self):
        said = "E   assert 1 == 2\nFAILED native/tests/test_a.py::test_b - assert 1 == 2\n1 failed\n"
        result = subprocess.CompletedProcess([], 1, stdout=said, stderr="[ERROR] a line of the station\n" * 5000)
        told = _what_is_red(result).splitlines()
        self.assertEqual(told[:2], ["FAILED native/tests/test_a.py::test_b - assert 1 == 2", "E   assert 1 == 2"])
        self.assertLess(len("\n".join(told)), 4000)

    def test_a_line_on_stderr_is_never_the_summary(self):
        late = "[WARN] [edubotics_station]: the school's proxy script gave no answer"
        result = subprocess.CompletedProcess([], 0, stdout="....\n4 passed in 0.10s\n", stderr=late + "\n")
        self.assertEqual(_summary(result), "4 passed in 0.10s")

    def test_python_m_pytest_native_tests_m_depsfree(self):
        if importlib.util.find_spec("pytest") is None:
            self.fail("pytest is not installed: ci.yml's python-tests installs it, and this bridge needs it")
        declared = _declared_depsfree()
        self.assertGreater(declared, 0, "native/tests declares no depsfree test")
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "native/tests", "-m", "depsfree", "-q", "-rfEs", "-p", "no:cacheprovider"],
            cwd=REPO, capture_output=True, text=True, timeout=1800)      # 566 s at a load of 30 (2026-12-28), and three times that
        self.assertEqual(result.returncode, 0, _what_is_red(result))
        summary = _summary(result)
        passed = re.search(r"(\d+) passed", summary)
        self.assertIsNotNone(passed, summary)
        self.assertGreaterEqual(int(passed.group(1)), declared, summary)
        for word in ("skipped", "failed", "error", "xfail"):
            self.assertNotIn(word, summary)


if __name__ == "__main__":
    unittest.main()
