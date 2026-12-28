# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The real app under Program Files on a PC an administrator has just broken in one way (spec C, C7-01), as the pupil who sits down there:
``.github/workflows/native-build.yml`` breaks it and then names one of these tests. Each reads what a pupil or a teacher reads."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "sandbox")]
from test_installed_app import boxes, click, family, place, self_test, texts_de, until_it_says  # noqa: E402,F401  (fixtures)
from edubotics_sandbox import texts_de as sandbox_texts  # noqa: E402

pytestmark = pytest.mark.pupil


def test_without_webview2_the_window_says_what_the_teacher_does(place, click):  # noqa: F811
    code, lines = self_test(place)               # first: beside an app that runs it leaves the window out
    assert code == 1 and "Evergreen Bootstrapper" in lines[-1] and texts_de.BUTTONS_DE["retry"] not in lines[-1], lines
    above, below = texts_de.PANELS_DE["webview2 missing"]
    assert below in " ".join(until_it_says(click(), above).split())


def test_with_the_container_shut_the_app_works_and_says_what_does_not(place):  # noqa: F811
    code, lines = self_test(place)
    programs = next(line for line in lines if line.startswith(texts_de.PARTS_DE["programs"]))
    assert code == 0 and "Blöcke funktionieren weiter" in programs, lines
    assert programs.split(": ", 1)[1] in vars(sandbox_texts).values() or "starten auf diesem PC nicht" in programs


def test_where_smart_app_control_is_on_an_unsigned_app_says_so_and_starts_nothing(click):  # noqa: F811
    process = click()
    said = " ".join(boxes.answer(lambda: family.pids_of(process.pid), boxes.OK).split())
    assert texts_de.SAC_BLOCKS_PILOT_DE in said and process.wait(60) == 0


def test_the_check_for_a_person_ends_as_a_text_to_send(place):  # noqa: F811
    """„EduBotics V1 prüfen“ of the start menu."""
    process = subprocess.Popen([str(place / "EduBotics.exe"), "--pruefen"])
    try:
        assert texts_de.CHECK_BEGINS_DE.split(".")[0] in " ".join(boxes.answer(lambda: [process.pid], boxes.OK).split())
        assert process.wait(600) == 0
        report = Path(os.environ["TEMP"], "EduBotics-Prüfung.txt")
        text = report.read_text("utf-8")
        print(text)
        assert text.splitlines()[-1].startswith("EduBotics ") and os.environ["USERNAME"].lower() not in text.lower()
        shown = subprocess.run(["tasklist.exe", "/FI", f"USERNAME eq {os.environ['USERNAME']}", "/FO", "CSV"], capture_output=True, text=True).stdout
        assert "notepad" in shown.lower(), shown
    finally:
        family.end(process.pid)
        subprocess.run(["taskkill.exe", "/F", "/FI", f"USERNAME eq {os.environ['USERNAME']}", "/IM", "notepad.exe"], capture_output=True)


def test_a_file_a_rule_of_the_school_blocks_is_called_blocked(place):  # noqa: F811
    """The numbers Windows gives for it are Microsoft's to choose, and nobody has written them down: here they are met."""
    code, lines = self_test(place)
    assert code == 1 and lines[-1] == texts_de.POLICY_BLOCK_DE, lines
    assert any("site/av/stream" in line and "error " in line for line in lines), lines


def test_a_program_a_rule_of_the_school_blocks_is_said_at_the_click(place):  # noqa: F811
    process = subprocess.Popen([str(place / "EduBotics.exe")])
    try:
        said = " ".join(boxes.answer(lambda: [process.pid], boxes.OK).split())
        assert texts_de.POLICY_BLOCK_DE in said, said
        assert process.wait(60) == 4
    finally:
        family.end(process.pid)
