# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every artefact ``render.py`` writes is current (spec B, B01 acceptance 1).

An edit to ``bp_schema.py`` without re-rendering, or a hand edit of a generated file, fails
here byte for byte, and so does ``render.py --check``.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_PROTOCOL = os.path.join(_REPO, "native", "protocol")
sys.path.insert(0, _PROTOCOL)

import render  # noqa: E402


class GeneratedFilesAreCurrent(unittest.TestCase):
    def test_every_rendered_artifact_equals_the_checked_in_file(self):
        rendered = render.render_all()
        self.assertEqual(sorted(rendered), sorted([
            render.OUT_BP_MSGS_H, render.OUT_BP_MSGS_C, render.OUT_BP_CODES_H, render.OUT_FLAT_H,
            render.OUT_FLAT_C, render.OUT_PY_CODEC, render.OUT_PY_CODES, render.OUT_VECTORS]))
        for rel, text in rendered.items():
            with self.subTest(file=rel):
                with open(os.path.join(_REPO, rel), "rb") as fh:
                    self.assertEqual(fh.read(), text.encode("utf-8"), f"{rel} is stale: run render.py")

    def test_render_check_exits_zero(self):
        result = subprocess.run([sys.executable, os.path.join(_PROTOCOL, "render.py"), "--check"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_every_generated_file_says_so(self):
        for rel in render.render_all():
            with self.subTest(file=rel):
                with open(os.path.join(_REPO, rel), encoding="utf-8") as fh:
                    head = fh.read(2000)
                self.assertIn("GENERATED — do not edit", head)

    def test_check_finds_a_hand_edit(self):
        rendered = render.render_all()
        rendered[render.OUT_PY_CODES] = rendered[render.OUT_PY_CODES] + "# edited\n"
        self.assertEqual(render.drift(rendered), [render.OUT_PY_CODES])


if __name__ == "__main__":
    unittest.main()
