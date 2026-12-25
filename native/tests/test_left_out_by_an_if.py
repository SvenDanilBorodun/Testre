# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a platform does not run is said by a skip with its reason, never by an ``if``. A test that an ``if`` leaves out is in no
report: four tests with an arm were missing on Windows without a word, and a run that was counted test by test found them
(2026-12-24)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TEST_FILES = sorted([*(REPO / "native" / "tests").rglob("*.py"), *(REPO / "robotis_ai_setup" / "tests").glob("test_native_*.py")])

pytestmark = pytest.mark.depsfree


def _asks_for_the_platform(node: ast.AST, names: set) -> bool:
    text = ast.unparse(node)
    return "sys.platform" in text or "os.name" in text or any(
        isinstance(part, ast.Name) and part.id in names for part in ast.walk(node))


def platform_ifs(source: str) -> list:
    """The lines outside every function where an ``if`` asks for the platform, by ``sys.platform`` or a name made of it."""
    tree, found = ast.parse(source), []
    names = {target.id for node in tree.body if isinstance(node, ast.Assign) and _asks_for_the_platform(node.value, set())
             and not isinstance(node.value, ast.Call) for target in node.targets if isinstance(target, ast.Name)}
    todo = list(tree.body)
    while todo:
        node = todo.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            todo += getattr(node, "decorator_list", [])
            continue
        if isinstance(node, (ast.If, ast.IfExp)) and _asks_for_the_platform(node.test, names):
            found.append(node.lineno)
        todo += ast.iter_child_nodes(node)
    return sorted(found)


def test_no_test_is_left_out_without_a_word():
    assert len(TEST_FILES) > 150
    found = {path.relative_to(REPO).as_posix(): lines for path in TEST_FILES if (lines := platform_ifs(path.read_text("utf-8")))}
    assert found == {}, "say it by pytest.param(…, marks=pytest.mark.skipif(…, reason=…)), or a skip with its reason"


@pytest.mark.parametrize("source, lines", [
    ("import sys\nX = ['a'] if sys.platform == 'win32' else ['a', 'b']", [2]),
    ("import sys\nARMS = {}\nif sys.platform != 'win32':\n    ARMS['a board'] = 1", [3]),
    ("import os\nclass Case:\n    if os.name == 'nt':\n        def test_it(self): ...", [3]),
    ("import sys\nWINDOWS = sys.platform == 'win32'\n@pytest.mark.parametrize('x', [1] if WINDOWS else [1, 2])\ndef test_it(x): ...", [3]),
    ("import sys\nWINDOWS = sys.platform == 'win32'\ndef test_it():\n    if WINDOWS:\n        return", []),
    ("import sys\n@pytest.mark.skipif(sys.platform == 'win32', reason='why')\ndef test_it(): ...", []),
    ("CODE = '''\nif sys.platform == 'win32':\n    pass\n'''", [])])
def test_the_scan_sees_each_way_to_leave_one_out(source, lines):
    assert platform_ifs(source) == lines
