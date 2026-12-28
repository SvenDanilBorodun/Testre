# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The built app as it lies on the disk (spec C, C7-01); ``.github/workflows/native-build.yml`` builds it and names its folder."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "native" / "packaging"), str(REPO / "native" / "engine")]
import stage_app  # noqa: E402
from edubotics_station import robot_env  # noqa: E402

# Where one account's app lies, for the longest profile a recording fits below (robot_env.ROOT_MAX is of „<profile>\AppData\Local\EduBoticsStation“).
PROFILE = robot_env.ROOT_MAX - len("\\AppData\\Local\\EduBoticsStation")
LONGEST = 259 - PROFILE - len("\\AppData\\Local\\Programs\\EduBotics Station\\app-10.10.100b\\")


@pytest.fixture(scope="module")
def app() -> Path:
    return Path(os.environ["EDUBOTICS_APP"])


@pytest.mark.depsfree
def test_the_room_for_a_path_is_what_windows_leaves():
    assert 40 <= PROFILE <= 45 and 145 <= LONGEST <= 170


@pytest.mark.app
def test_it_is_what_head_says(app):
    assert stage_app.differences(app) == []


@pytest.mark.app
def test_every_path_fits_below_the_longest_profile(app):
    """No school PC opens a path of more than 259 characters unless an administrator switched it on."""
    paths = sorted((path.relative_to(app).as_posix() for path in app.rglob("*")), key=len, reverse=True)
    print(len(paths[0]), paths[0])
    assert len(paths) > 5000 and len(paths[0]) <= LONGEST


@pytest.mark.app
def test_nothing_in_it_names_the_machine_that_built_it(app):
    here = [str(REPO).lower(), str(app.resolve().parent).lower()]
    texts = [path for path in app.rglob("*") if path.suffix in ("._pth", ".pth", ".json", ".cfg", ".txt", ".ini") or path.name == "python313._pth"]
    assert len(texts) > 100
    assert [str(path) for path in texts if any(name in path.read_text("utf-8", "replace").lower() for name in here)] == []


@pytest.mark.app
def test_one_opencv_lies_in_each_package_folder(app):
    """Two under one name in one process: whichever came first would open the cameras."""
    found = {site: sorted(path.name.rsplit("-", 1)[0] for path in (app / site).glob("opencv*.dist-info")) for site in stage_app.SITES}
    assert {site: [name.rsplit("-", 1)[0] for name in names] for site, names in found.items()} == {
        "site": ["opencv_python_headless"], "site-capture": ["opencv_python"]}


@pytest.mark.app
def test_it_says_what_it_is(app):
    said = json.loads((app / "build.json").read_text("utf-8"))
    assert said["version"] == (REPO / "VERSION").read_text("ascii").strip() and len(said["commit"]) == 40 and said["signed"] is False
