# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``native/protocol/reference_paths.py`` is the one place naming today's reference files (spec B §8.8;
review CI-22).

Two groups, every listed path exists: ``PATHS``, the V1 driver files the arm spec and the vectors derive
from (render.py reads them; a scratch tree that re-renders copies exactly these), and ``PRODUCT_PATHS``, the
server package, Daten and GUI files the Windows spikes and the rail fixture read. No other Python module
under ``native/`` and no ``robotis_ai_setup/tests/test_native_*.py`` spells a driver file name in any string
constant (AST scan), or a product file name or a path into the server package or the GUI app in its code
(docstrings may name them), so spec C's moves (C7-06) change one file. The school-PC spike kit carries the
module and every path a spike asks it for.
"""

from __future__ import annotations

import ast
import glob
import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_PROTOCOL = os.path.join(_REPO, "native", "protocol")
sys.path.insert(0, _PROTOCOL)

import reference_paths  # noqa: E402

REQUIRED = ("DRIVER_NODE", "DRIVER_BUS", "DRIVER_GEOMETRY", "PROVISION_TOOL", "CAPTURE_TIMELINE")
PRODUCT_REQUIRED = ("SERVER_PACKAGE_PARENT", "SERVER_PACKAGE", "SERVER_NODE", "DATA_CONVERTER", "V1_SERVER_CONFIG",
                    "DATASET_PATHS", "HUB_SYNC", "DATEN_SMOKE", "RECORD_FSM_SMOKE", "WIN_CAMERA", "CODE_RUNNER_JAVA")
SKIP_DIRS = {"build", "__pycache__", "node_modules"}
# The directories a path into today's product is built from, as consecutive path components.
PRODUCT_ROOTS = (("physical_ai_tools", "physical_ai_server"), ("robotis_ai_setup", "gui", "app"),
                 ("robotis_ai_setup", "docker", "code_runner"))
KIT = os.path.join(_REPO, "native", "spikes", "windows", "schoolpc", "make_kit.sh")
SPIKES = os.path.join(_REPO, "native", "spikes")


def _modules():
    for dirpath, dirnames, filenames in os.walk(os.path.join(_REPO, "native")):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name.endswith(".py"):
                yield os.path.join(dirpath, name)
    yield from glob.glob(os.path.join(_REPO, "robotis_ai_setup", "tests", "test_native_*.py"))


def spike_references():
    """The names the spikes ask ``spike_common.reference`` for."""
    names = set()
    for path in glob.glob(os.path.join(SPIKES, "**", "*.py"), recursive=True):
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=path)
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "reference"
                    and len(node.args) == 1 and isinstance(node.args[0], ast.Constant)):
                names.add(node.args[0].value)
    return names


def kit_paths():
    """The paths make_kit.sh hands ``git archive``: the continued lines after its ``--``."""
    with open(KIT, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    start = next(i for i, line in enumerate(lines) if line.rstrip().endswith('"$commit" -- \\')) + 1
    out = set()
    for line in lines[start:]:
        out.add(line.strip().rstrip("\\").strip())
        if not line.rstrip().endswith("\\"):
            return out
    raise AssertionError("make_kit.sh's git archive list does not end")


def _docstrings(tree):
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                out.add(id(first.value))
    return out


def _spells_a_product_root(node):
    """A call whose consecutive string arguments are the components of a product directory, or a constant
    holding one as a slash path."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return any("/".join(root) in node.value for root in PRODUCT_ROOTS)
    if isinstance(node, ast.Call):
        args = [a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else None for a in node.args]
        for root in PRODUCT_ROOTS:
            for i in range(len(args) - len(root) + 1):
                if tuple(args[i:i + len(root)]) == root:
                    return True
    return False


def offenders_in(sources):
    """``(where, text)`` pairs: every place that names a reference path itself instead of taking it from
    ``reference_paths``."""
    driver = {os.path.basename(rel) for rel in reference_paths.PATHS.values()}
    product = {os.path.basename(rel) for name, rel in reference_paths.PRODUCT_PATHS.items()
               if name not in reference_paths.DIRECTORIES}
    found = []
    for where, text in sources:
        tree = ast.parse(text, filename=where)
        docs = _docstrings(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                for name in driver:
                    if name in node.value:
                        found.append(f"{where}:{node.lineno}: {name}")
                if id(node) in docs:
                    continue
                for name in product:
                    if name in node.value:
                        found.append(f"{where}:{node.lineno}: {name}")
            if _spells_a_product_root(node) and id(node) not in docs:
                found.append(f"{where}:{node.lineno}: a path into today's product")
    return found


class ReferencePaths(unittest.TestCase):
    def test_every_listed_path_exists(self):
        for name in REQUIRED:
            self.assertIn(name, reference_paths.PATHS)
        for name in PRODUCT_REQUIRED:
            self.assertIn(name, reference_paths.PRODUCT_PATHS)
        self.assertFalse(set(reference_paths.PATHS) & set(reference_paths.PRODUCT_PATHS))
        self.assertLessEqual(reference_paths.DIRECTORIES, set(reference_paths.PRODUCT_PATHS))
        for group in (reference_paths.PATHS, reference_paths.PRODUCT_PATHS):
            for name, rel in group.items():
                with self.subTest(name=name):
                    self.assertEqual(getattr(reference_paths, name), rel)
                    self.assertFalse(os.path.isabs(rel))
                    self.assertNotIn("\\", rel)
                    check = os.path.isdir if name in reference_paths.DIRECTORIES else os.path.isfile
                    self.assertTrue(check(reference_paths.abspath(rel)), rel)

    def test_no_other_module_spells_a_reference_file(self):
        own = {os.path.abspath(reference_paths.__file__), os.path.abspath(__file__)}
        sources = []
        for path in _modules():
            if os.path.abspath(path) not in own:
                with open(path, encoding="utf-8") as fh:
                    sources.append((os.path.relpath(path, _REPO), fh.read()))
        self.assertGreater(len(sources), 5)
        self.assertEqual(offenders_in(sources), [], "take the path from native/protocol/reference_paths.py")

    def test_the_fence_sees_each_way_of_naming_one(self):
        driver = os.path.basename(reference_paths.DRIVER_NODE)
        product = os.path.basename(reference_paths.WIN_CAMERA)
        cases = {
            f'"""About {driver}."""\n': 1,                     # a driver file: not even in a docstring
            f'"""About {product}."""\n': 0,                    # a product file: a docstring may name it
            f'p = "{product}"\n': 1,
            f'p = f"{{d}}/{product}"\n': 1,
            'p = os.path.join(R, "physical_ai_tools", "physical_ai_server", "config")\n': 1,
            'p = "robotis_ai_setup/gui/app"\n': 1,
            'p = os.path.join(R, "robotis_ai_setup", "docker", "code_runner", "runner", "java")\n': 1,
            'roots = ("robotis_ai_setup", "physical_ai_tools")\n': 0,
            'p = reference_paths.abspath(reference_paths.SERVER_NODE)\n': 0,
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(len(offenders_in([("case", text)])), want)

    def test_the_school_pc_kit_carries_the_registry_and_every_path_a_spike_reads(self):
        archived = kit_paths()
        here = os.path.relpath(reference_paths.__file__, _REPO).replace(os.sep, "/")
        self.assertIn(here, archived)
        names = spike_references()
        self.assertGreaterEqual(len(names), 4)
        for name in sorted(names):
            with self.subTest(name=name):
                self.assertIn(name, reference_paths.PRODUCT_PATHS)
                rel = reference_paths.PRODUCT_PATHS[name]
                self.assertTrue(any(rel == a or rel.startswith(a + "/") or a.startswith(rel + "/")
                                    for a in archived), rel)


if __name__ == "__main__":
    unittest.main()
