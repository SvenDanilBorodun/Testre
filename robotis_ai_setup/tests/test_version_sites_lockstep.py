# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
# Proprietary and confidential. Licensed under the EduBotics End-User Licence Agreement; see LICENSE at the repository root.
"""The four product-version sites agree, judged exactly as the release judges them.

release.yml::version-preflight refuses a tag whose name differs from the
VERSION file, or whose three fallback literals (the installer's AppVersion, the
GUI's and the Pi agent's `return "X.Y.Z"`) differ from it — but it runs only
when a tag is pushed. A partial bump that lands on a branch would sit unnoticed
until then, and a literal that reads LOW sends every Pi and Windows GUI into a
forced-update loop. This test applies the preflight's own three source greps to
the tree on every push (Phase 0, spec A WP-A6)."""

import os
import re
import unittest

_REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


def _read(*parts):
    with open(os.path.join(_REPO, *parts), encoding="utf-8-sig") as fh:
        return fh.read()


def _first_return_literal(text):
    """`grep -oE 'return "[0-9]+\\.[0-9]+\\.[0-9]+"' | head -1 | grep -oE '[0-9]+…'`."""
    m = re.search(r'return "([0-9]+\.[0-9]+\.[0-9]+)"', text)
    return m.group(1) if m else ""


class VersionSitesLockstepTest(unittest.TestCase):

    def setUp(self):
        self.version = "".join(_read("VERSION").split())

    def test_the_version_file_is_x_y_z(self):
        self.assertRegex(self.version, r"^[0-9]+\.[0-9]+\.[0-9]+$")

    def test_the_installer_app_version(self):
        # `grep -E '^AppVersion=' … | head -1 | cut -d= -f2 | tr -d '[:space:]'`
        lines = [ln for ln in _read("robotis_ai_setup", "installer", "robotis_ai_setup.iss").splitlines()
                 if ln.startswith("AppVersion=")]
        self.assertTrue(lines, "the .iss has no plain 'AppVersion=X.Y.Z' line")
        self.assertEqual("".join(lines[0].split("=", 2)[1].split()), self.version)

    def test_the_gui_fallback_literal(self):
        self.assertEqual(_first_return_literal(_read("robotis_ai_setup", "gui", "app", "constants.py")),
                         self.version)

    def test_the_pi_agent_fallback_literal(self):
        self.assertEqual(_first_return_literal(_read("robotis_ai_setup", "pi_agent", "constants.py")),
                         self.version)

    def test_the_greps_are_still_the_releases(self):
        """If release.yml's preflight changes its greps, this test must follow."""
        rel = _read(".github", "workflows", "release.yml")
        self.assertIn("grep -E '^AppVersion=' robotis_ai_setup/installer/robotis_ai_setup.iss | head -1 "
                      "| cut -d= -f2 | tr -d '[:space:]'", rel)
        for path in ("robotis_ai_setup/gui/app/constants.py", "robotis_ai_setup/pi_agent/constants.py"):
            self.assertIn("grep -oE 'return \"[0-9]+\\.[0-9]+\\.[0-9]+\"' %s | head -1 "
                          "| grep -oE '[0-9]+\\.[0-9]+\\.[0-9]+'" % path, rel)


if __name__ == "__main__":
    unittest.main()
