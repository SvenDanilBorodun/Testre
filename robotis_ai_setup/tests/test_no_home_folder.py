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
WORD = r"""\w[^\\/\s"'`<>{}()\[\]%$*|:;,]*"""
NAME = rf"({WORD}(?: {WORD})*(?=[\\/])|{WORD})"           # with a blank in it only where the path goes on behind it
# As macOS, Windows (also escaped in JSON, with slashes, in small letters) and Linux write it, Windows' way into a Linux
# included, and as Claude Code spells a project's folder. „/home/“ behind a word is an address of the web or of an API.
HOME = re.compile(rf"[\\/]Users[\\/]+{NAME}|(?i:[a-z]:[\\/]+users[\\/]+){NAME}|(?<![\w.])/home/{NAME}|\\home\\+{NAME}"
                  r"|-Users-([A-Za-z0-9._~]+)-")
SEARCH = r"[\\/-]Users[\\/-]|[A-Za-z]:[\\/]+[Uu][Ss][Ee][Rr][Ss][\\/]|[\\/]home[\\/]"
NOBODY = {
    "Shared", "Public", "x", "u", "m", "M", "S", "max", "MAX~1.M", "Max Muster", "Jörg", "Jörg Müller", "ANNA.MUSTER",
    "ANNAMU~1", "ein.sehr.langer.name", "edu-lehrer", "edu-schueler", "school-standard-user",
    "O",                                          # O'Brien, up to the quote
    "runner", "runneradmin", "ubuntu", "pi",      # the accounts of GitHub's runners and of the robot's own computers
    "ebspike1",                                   # the account the Windows spikes make on GitHub's runner
}
KNOWN = {
    ("CLAUDE.md", "svend"),                       # the stub above a former checkout; goes with the next edit of that file
    ("docs/CLAUDE-CHANGELOG.md", "svend"),        # frozen byte for byte (test_claude_md_snapshot_tool.py)
}


def names_in(text):
    return {name.rstrip(".") for found in HOME.findall(text) for name in found if name} - NOBODY


class NoHomeFolder(unittest.TestCase):
    def test_no_tracked_file_names_one(self):
        said = subprocess.run(["git", "grep", "-alzE", SEARCH], cwd=REPO, capture_output=True)
        self.assertEqual((said.returncode, said.stderr), (0, b""))
        files = [f for f in said.stdout.decode("utf-8").split("\0") if f]
        self.assertIn("robotis_ai_setup/gui/app/constants.py", files, "the search finds nothing any more")
        found = {(f, name) for f in files for name in names_in((REPO / f).read_text(encoding="utf-8", errors="replace"))}
        self.assertEqual(found, KNOWN)

    def test_every_spelling_is_seen(self):
        users, home = "Users", "home"
        for path in (f"/{users}/anna/Desktop", f"C:\\{users}\\anna\\x", f"C:\\\\{users}\\\\anna\\\\x", f"C:/{users}/anna/x",
                     f"C:\\\\\\\\{users}\\\\\\\\anna\\\\\\\\x", f"/{home}/anna/x", f"/private/tmp/-{users}-anna-Desktop/x",
                     f"c:\\{users.lower()}\\anna\\x", f"d:/{users.lower()}/anna/x", f"\\\\wsl.localhost\\Ubuntu\\{home}\\anna\\x",
                     f"\\\\\\\\wsl$\\\\Ubuntu\\\\{home}\\\\anna\\\\x", f"cd /{users}/anna", f'"/{home}/anna"', f"in C:\\{users}\\anna."):
            self.assertEqual(names_in(path), {"anna"}, path)
            self.assertTrue(re.search(SEARCH, path), path)
        self.assertEqual(names_in(f"C:\\{users}\\Anna Muster\\x and /{users}/ben or c"), {"Anna Muster", "ben"})
        self.assertEqual(names_in(f"C:\\{users}\\ÄNNA~1.M\\x"), {"ÄNNA~1.M"})

    def test_a_placeholder_or_an_address_is_none(self):
        users, home = "Users", "home"
        for path in ("~/Desktop/x", f"C:\\{users}\\%USERNAME%\\x", f"/{users}/<name>/x", f"/{home}/$USER/x", "/users/login/",
                     f"https://example.org/{home}/anna/", f"GET /api/{home}/anna", f"/{home}/runner/work", f"/{home}/pi/x",
                     f"C:\\{users}\\runneradmin\\x", f"/{home}/ubuntu/x", f"C:\\{users}\\Public\\x", f"/{users}/…"):
            self.assertEqual(names_in(path), set(), path)


if __name__ == "__main__":
    unittest.main()
