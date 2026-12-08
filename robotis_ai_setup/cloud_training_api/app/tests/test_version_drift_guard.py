# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The boot-time version-drift guard follows the two release lines (spec C,
C4-00, F-10).

``main.py::_warn_optional_secrets`` compares Railway's ``GUI_VERSION`` (what
W6 advertises to every Windows PC and Pi) with the in-tree ``VERSION`` file
that W2 stages into the image. Since the branch cut, ``main`` is the cloud's
own line (VERSION 3.0.0 and up) while the fleet stays on ``release/2.41``'s
2.41.x, so the plain comparison would warn at every boot and hide a real
drift. Re-keyed: with an in-tree major of 3 or higher the guard warns only
when ``GUI_VERSION`` is not a WSL client version (``2.x.y``); below 3 it
behaves as before.

Read from the source, like the docs-off test: importing ``app.main`` starts the
whole service. The guard runs with a ``__file__`` in a temporary repository
whose VERSION file it then finds, and ``/app/VERSION`` (the production image's
copy) is hidden, so the machine running the test cannot leak its own file in.
"""

from __future__ import annotations

import ast
import logging
import os
import pathlib
import re
import shutil
import tempfile
import unittest
from unittest import mock

MAIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
# Every module-level name of main.py the guard may use besides its imports.
_GUARD_NAMES = ("_warn_optional_secrets", "_version_drift_warning", "_WSL_CLIENT_VERSION_RE")


def _guard(file_path: str, log: logging.Logger):
    """``_warn_optional_secrets`` compiled on its own, with ``__file__`` set."""
    with open(MAIN, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), MAIN)
    body = []
    for node in tree.body:
        name = getattr(node, "name", None)
        if name is None and isinstance(node, ast.Assign) and len(node.targets) == 1:
            name = getattr(node.targets[0], "id", None)
        if name in _GUARD_NAMES:
            body.append(node)
    namespace = {"os": os, "pathlib": pathlib, "re": re, "logger": log, "__file__": file_path}
    exec(compile(ast.Module(body=body, type_ignores=[]), MAIN, "exec"), namespace)
    return namespace["_warn_optional_secrets"]


_REAL_IS_FILE = pathlib.Path.is_file


def _no_image_copy(self):
    return False if str(self) == "/app/VERSION" else _REAL_IS_FILE(self)


class VersionDriftGuard(unittest.TestCase):
    def setUp(self):
        root = tempfile.mkdtemp(prefix="drift-guard-")
        self.addCleanup(shutil.rmtree, root, True)
        self.repo = os.path.join(root, "repo")
        app = os.path.join(self.repo, "robotis_ai_setup", "cloud_training_api", "app")
        os.makedirs(app)
        self.main_py = os.path.join(app, "main.py")
        self.log = logging.getLogger("test_version_drift_guard")

    def _drift_lines(self, in_tree: str, gui_version: str) -> list[str]:
        with open(os.path.join(self.repo, "VERSION"), "w", encoding="utf-8") as fh:
            fh.write(in_tree + "\n")
        guard = _guard(self.main_py, self.log)
        env = {"GUI_VERSION": gui_version, "HF_TOKEN": "x", "GUI_RELEASE_REPO": "o/r"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(pathlib.Path, "is_file", _no_image_copy), \
                self.assertLogs(self.log, level="WARNING") as logs:
            self.log.warning("sentinel")  # assertLogs needs one record
            guard()
        return [r.getMessage() for r in logs.records if "drift" in r.getMessage()]

    def test_the_cloud_line_does_not_warn_about_the_fleets_2_41_version(self):
        for gui in ("2.41.6", "2.41.9", "2.41.12"):
            with self.subTest(gui=gui):
                self.assertEqual(self._drift_lines("3.0.0", gui), [])
        self.assertEqual(self._drift_lines("3.0.4", "2.41.9"), [])

    def test_the_cloud_line_warns_when_gui_version_is_not_a_wsl_client(self):
        for gui in ("3.0.0", "3.0.4", "2.41", "v2.41.9", "2.41.9-rc1", "latest"):
            with self.subTest(gui=gui):
                lines = self._drift_lines("3.0.0", gui)
                self.assertEqual(len(lines), 1, lines)
                self.assertIn(repr(gui), lines[0])

    def test_below_3_the_guard_behaves_as_before(self):
        self.assertEqual(self._drift_lines("2.41.6", "2.41.6"), [])
        for gui in ("2.41.5", "3.0.0"):
            with self.subTest(gui=gui):
                lines = self._drift_lines("2.41.6", gui)
                self.assertEqual(len(lines), 1, lines)
                self.assertIn("GUI_VERSION=%r on Railway but in-tree VERSION=%r" % (gui, "2.41.6"), lines[0])


if __name__ == "__main__":
    unittest.main()
