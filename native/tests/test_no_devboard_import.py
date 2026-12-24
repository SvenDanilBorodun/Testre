# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""No program a student gets reaches for spec B's soft board, its bench tools or the tests (spec C, C4-09, acceptance 12): a
stand-in for the arm in the product would be an app that moves nothing and says that all is well."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

NATIVE = Path(__file__).resolve().parents[1]
SHIPPED = ("engine", "capture", "host", "sandbox", "armlink", "protocol")
NEVER = {"edubotics_devboard", "bench", "fake_link", "board_rig", "bridge_rig", "real_tier", "station_children"}


def named(tree: ast.AST) -> set:
    """Every module a file imports, and every one it could by a name written into it."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            found |= {node.module or "", *(alias.name for alias in node.names)}
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.replace(".", "").isidentifier() \
                and node.value != "bench":       # alone it is a kind of host in spec B's protocol
            found.add(node.value)
    return {part for name in found for part in name.split(".")}


@pytest.mark.depsfree
def test_no_shipped_module_names_the_soft_board_or_the_bench():
    files = [path for root in SHIPPED for path in (NATIVE / root).rglob("*.py") if "tests" not in path.parts]
    assert len(files) > 80 and {path.relative_to(NATIVE).parts[0] for path in files} >= {"engine", "armlink", "protocol"}
    wrong = {str(path.relative_to(NATIVE)): sorted(NEVER & named(ast.parse(path.read_text("utf-8")))) for path in files}
    assert {path: names for path, names in wrong.items() if names} == {}


@pytest.mark.depsfree
@pytest.mark.parametrize("text", ["import edubotics_devboard.softboard", "from edubotics_devboard import rig", "from . import bench",
                                  "import_module('edubotics_devboard.armlink_rig')", "from native.bench import bench_arm"])
def test_the_scan_sees_each_way_to_name_one(text):
    assert NEVER & named(ast.parse(text))
