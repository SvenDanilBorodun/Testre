# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How long the paths of a recording get on a school's PC (spec C, C4-08a): Windows opens none of 260 characters.

``datasets`` names a lock after the whole path of its cache, inside that cache, so the folder counts twice. The station
chooses the folder and refuses a start whose recording would stop after its first episode (``robot_env.longest_path``,
``test_robot_env.py``); here that rule is held to what the recorder and the installed library really open.
"""

from __future__ import annotations

import json
import ntpath
from pathlib import Path, PureWindowsPath
import subprocess
import sys
import tempfile

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "engine"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from edubotics_station import robot_env  # noqa: E402
from test_robot_env import FITS, of_profile  # noqa: E402

pytestmark = pytest.mark.stack


def on_windows(path: str, top: str, windows_top: str) -> str:
    """Where the same file lies when the cache is ``windows_top``: ``datasets`` writes the whole path of the cache into a
    name inside it (``builder.py``), and Windows' ``join`` drops a drive that is the first part's own."""
    rest, here = path[len(top) + 1:], Path(top).as_posix().replace("/", "_").partition(":")
    here = here[2] or here[0]
    if rest.startswith(here):
        return ntpath.join(windows_top, PureWindowsPath(windows_top).as_posix().replace("/", "_") + rest[len(here):])
    return ntpath.join(windows_top, rest.replace("/", "\\"))


def test_the_longest_path_a_recording_really_opens(record_property):
    """The recorder's own writer and the installed ``datasets`` record, are reopened and read (``tools/recorded_paths.py``);
    what they opened is then laid under a school's folders. A new version of either that names a file otherwise fails here
    and not in a lesson."""
    with tempfile.TemporaryDirectory(prefix="p") as folder:                       # a short one: this is a real recording
        top = Path(folder).resolve()
        run = subprocess.run([sys.executable, str(REPO / "native" / "tests" / "tools" / "recorded_paths.py"),
                              str(REPO / "physical_ai_tools" / "physical_ai_server"), str(top / "data"), str(top / "c")], capture_output=True, text=True,
                             encoding="utf-8", timeout=300)
        assert run.returncode == 0, run.stderr[-3000:]
        seen = json.loads(run.stdout.splitlines()[-1])
        cache, dataset = str(top / "c"), str(top / "data" / "dataset")
    assert [path for path in seen["cache"] if path.endswith(".arrow")] and [path for path in seen["dataset"] if ".mp4" in path]
    for length, fits in FITS.items():
        root = of_profile(length)
        opened = {on_windows(path, cache, root + r"\c"): path for path in seen["cache"]}
        longest = max(opened, key=len)
        record_property(f"profile_{length}", len(longest))
        assert len(longest) == robot_env.longest_path(root), opened[longest]
        recorded = [ntpath.join(root, r"datasets\lena-schmidt\v1_studio_wuerfel\gen-01234567", path[len(dataset) + 1:])
                    for path in seen["dataset"]]
        assert max(map(len, recorded)) < len(longest), "a dataset's own files are the recorder's to refuse (new_dir)"
        assert (len(longest) <= 259) is fits
