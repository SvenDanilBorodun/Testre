# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Lessons of ``e2e/phase4.spec.mjs`` as tests of this suite, so that they are dealt to a part of the proof like every other (spec C, C4-12b).
On Linux in Chrome; on Windows in the app's own window, with the WebView2 the machine has.

A test file names its lessons in ``LESSONS`` and calls ``held``; ``test_phase4_lesson.py`` holds that every lesson is some file's."""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import student_build  # noqa: E402

E2E = HERE.parent / "e2e"
LESSON_S = 1200                          # above the spec's own bound for one, below ``hang_guard``'s
SPEC = "phase4.spec.mjs"


@pytest.fixture(scope="module")
def school(tmp_path_factory, request) -> dict:
    """What every lesson of a file has in common: Playwright, the student build, and on Windows the parts of the window."""
    work = tmp_path_factory.mktemp("school")
    given = {"e2e": student_build.packages_for(E2E, work)}
    given["WEB"] = student_build.build(work / "web", student_build.packages_for(student_build.MANAGER, work))
    if sys.platform == "win32":
        given["WINDOW"] = request.getfixturevalue("parts")
    return given


def _playwright(school: dict, *given, **environment) -> subprocess.CompletedProcess:
    argv = [shutil.which("node") or "node", str(school["e2e"] / "node_modules" / "@playwright" / "test" / "cli.js"), "test", SPEC, *given]
    return subprocess.run(argv, cwd=school["e2e"], env={**os.environ, "CI": "1", **environment}, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=LESSON_S)


def held(lesson: str, school: dict, folder: Path, python: Path, record_property, load: str = "calm", code: bool = False) -> None:
    """``load``: what the PC has to do besides, all the lesson long (``full_pc.KINDS``). ``code``: Python and Java run in it, on Windows in the
    product's sandbox. That is laid out once for all lessons, a download of Java included, or each would wait for it."""
    ours = {f"EDUBOTICS_E2E_{name}": str(value) for name, value in {
        **{name: value for name, value in school.items() if name.isupper()}, "REPO": student_build.REPO, "FOLDER": folder, "PYTHON": sys.executable,
        "APP_PYTHON": python, "LOAD": load}.items()}
    if code and sys.platform == "win32":
        import sandbox_rig

        ours["EDUBOTICS_E2E_SANDBOX"] = str(sandbox_rig.granted_runtime())
    ran = _playwright(school, "-g", re.escape(lesson) + "$", **ours)
    assert ran.returncode == 0, "\n".join((ran.stdout[-60000:], ran.stderr[-4000:]))
    (test,) = [test for spec in _specs(json.loads((folder / "lessons.json").read_text("utf-8"))) for test in spec["tests"]]
    assert test["results"][0]["status"] == "passed", "nobody held it"              # one that is skipped ends well, and so does one that has to fail
    record_property("seconds", round(test["results"][0]["duration"] / 1000, 1))
    for note in test["annotations"]:
        record_property(note["type"], note["description"])


def all_of_them(school: dict) -> list:
    return [spec["title"] for spec in _specs(json.loads(_playwright(school, "--list", "--reporter=json").stdout))]


def _specs(suite: dict) -> list:
    return [*suite.get("specs", []), *(spec for inner in suite.get("suites", []) for spec in _specs(inner))]


def named_in(folder: Path) -> list:
    """The ``LESSONS`` of every test file there."""
    return [title for path in sorted(folder.glob("test_phase4_*.py")) for statement in ast.parse(path.read_text("utf-8")).body
            if isinstance(statement, ast.Assign) and ast.unparse(statement.targets[0]) == "LESSONS" for title in ast.literal_eval(statement.value)]
