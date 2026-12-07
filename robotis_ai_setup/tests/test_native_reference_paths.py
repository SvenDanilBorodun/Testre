# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``native/protocol/reference_paths.py`` is the one place naming today's reference files (spec B §8.8).

Every listed path exists, and no other Python module under ``native/`` and no
``robotis_ai_setup/tests/test_native_*.py`` spells one of their file names in a string
constant (AST scan), so spec C's move of the driver (C7-06) changes one file.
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
SKIP_DIRS = {"build", "__pycache__", "node_modules"}


def _modules():
    for dirpath, dirnames, filenames in os.walk(os.path.join(_REPO, "native")):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name.endswith(".py"):
                yield os.path.join(dirpath, name)
    yield from glob.glob(os.path.join(_REPO, "robotis_ai_setup", "tests", "test_native_*.py"))


class ReferencePaths(unittest.TestCase):
    def test_every_listed_path_exists(self):
        for name in REQUIRED:
            self.assertIn(name, reference_paths.PATHS)
        for name, rel in reference_paths.PATHS.items():
            with self.subTest(name=name):
                self.assertEqual(getattr(reference_paths, name), rel)
                self.assertFalse(os.path.isabs(rel))
                self.assertTrue(os.path.isfile(reference_paths.abspath(rel)), rel)

    def test_no_other_module_spells_a_reference_file(self):
        # The forbidden names come from the module itself, so this file needs no literal of them.
        names = {os.path.basename(rel) for rel in reference_paths.PATHS.values()}
        own = os.path.abspath(reference_paths.__file__)
        offenders = []
        scanned = 0
        for path in _modules():
            if os.path.abspath(path) == own:
                continue
            scanned += 1
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    for name in names:
                        if name in node.value:
                            offenders.append(f"{os.path.relpath(path, _REPO)}:{node.lineno}: {name}")
        self.assertGreater(scanned, 5)
        self.assertEqual(offenders, [], "take the path from native/protocol/reference_paths.py")


if __name__ == "__main__":
    unittest.main()
