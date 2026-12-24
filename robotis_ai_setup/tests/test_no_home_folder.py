# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""No tracked file names somebody's home folder: the repository is public, and the folder says who sits at the PC.

Write `~`, `%USERPROFILE%`, `<scratchpad>` or a path inside the repository. A tool that records where its input lay
records the end of the path. An account that belongs to nobody (a made-up pupil, a test runner's own) is in NOBODY.
"""

import re
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NAME = r"""([^\\/\s"'`<>{}()\[\]%$*|:;,]+)"""
# As macOS, Windows (also escaped in JSON, and with slashes) and Linux write it, and as Claude Code spells a project's folder.
HOME = re.compile(rf"[\\/]Users[\\/]+{NAME}[\\/]|/home/{NAME}/|-Users-([A-Za-z0-9._~]+)-")
NOBODY = {
    "Shared", "x", "u", "m", "S", "max", "MAX~1.M", "Jörg", "ANNA.MUSTER", "ein.sehr.langer.name", "edu-lehrer",
    "edu-schueler", "school-standard-user",
    "ebspike1",                                   # the account the Windows spikes make on GitHub's runner
}
KNOWN = {
    ("CLAUDE.md", "svend"),                       # the stub above a former checkout; goes with the next edit of that file
    ("docs/CLAUDE-CHANGELOG.md", "svend"),        # frozen byte for byte (test_claude_md_snapshot_tool.py)
}


def names_in(text):
    return {name for found in HOME.findall(text) for name in found if name} - NOBODY


class NoHomeFolder(unittest.TestCase):
    def test_no_tracked_file_names_one(self):
        said = subprocess.run(["git", "grep", "-alzE", r"[\\/-]Users[\\/-]|/home/"], cwd=REPO, capture_output=True)
        self.assertEqual((said.returncode, said.stderr), (0, b""))
        files = [f for f in said.stdout.decode("utf-8").split("\0") if f]
        self.assertIn("robotis_ai_setup/gui/app/constants.py", files, "the search finds nothing any more")
        found = {(f, name) for f in files for name in names_in((REPO / f).read_text(encoding="utf-8", errors="replace"))}
        self.assertEqual(found, KNOWN)

    def test_every_spelling_is_seen_and_a_placeholder_is_none(self):
        users, home = "Users", "home"
        for path in (f"/{users}/anna/Desktop", f"C:\\{users}\\anna\\x", f"C:\\\\{users}\\\\anna\\\\x", f"C:/{users}/anna/x",
                     f"C:\\\\\\\\{users}\\\\\\\\anna\\\\\\\\x", f"/{home}/anna/x", f"/private/tmp/-{users}-anna-Desktop/x"):
            self.assertEqual(names_in(path), {"anna"}, path)
        self.assertEqual(names_in(f"C:\\{users}\\ÄNNA~1.M\\x"), {"ÄNNA~1.M"})
        for path in ("~/Desktop/x", f"C:\\{users}\\%USERNAME%\\x", f"/{users}/<name>/x", f"/{home}/$USER/x", "/users/login/"):
            self.assertEqual(names_in(path), set(), path)


if __name__ == "__main__":
    unittest.main()
