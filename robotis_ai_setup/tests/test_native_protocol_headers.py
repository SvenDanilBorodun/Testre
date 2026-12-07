# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every source file under ``native/`` carries the proprietary header (spec B, B01 acceptance 7).

``test_licence_headers.py`` judges only files that carry a header; this one requires it, on
generated files too (``render.py`` writes it). ``build`` directories are skipped like there.
"""

from __future__ import annotations

import os
import re
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_NATIVE = os.path.join(_REPO, "native")
EXTENSIONS = {".py", ".c", ".h", ".sh", ".ps1"}
SKIP_DIRS = {"node_modules", "build", "dist", ".git", "__pycache__", "output"}
HEAD_LINES = 30
PROPRIETARY_FIRST = re.compile(r"Copyright \d{4} Sven Danil Borodun \(EduBotics\)\. All rights reserved\.")
PROPRIETARY_TEXT = "Licence Agreement; see LICENSE at the repository root."


def _sources():
    for dirpath, dirnames, filenames in os.walk(_NATIVE):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if os.path.splitext(name)[1] in EXTENSIONS:
                yield os.path.join(dirpath, name)


class EveryNativeSourceHasTheProprietaryHeader(unittest.TestCase):
    def test_every_source_file(self):
        files = list(_sources())
        self.assertGreater(len(files), 10)
        for path in files:
            with self.subTest(file=os.path.relpath(path, _REPO)):
                with open(path, encoding="utf-8") as fh:
                    head = "".join(fh.readline() for _ in range(HEAD_LINES))
                self.assertRegex(head, PROPRIETARY_FIRST)
                self.assertIn(PROPRIETARY_TEXT, head)
                self.assertNotIn("Apache License", head)


if __name__ == "__main__":
    unittest.main()
