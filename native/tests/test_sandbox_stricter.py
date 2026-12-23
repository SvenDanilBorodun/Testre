# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The same container without ALL APPLICATION PACKAGES, tried once on Windows (spec C, C6-03; the checker's N14): what Chromium
calls a less privileged app container. Windows opens a few machine-wide places to every container by that group, where one
program can leave a note for the next. The students' runtime names the container itself, so it needs the group for nothing;
whether Python, Java and Windows' own libraries do is what this measures. Nothing here is judged but that the try is one.

If both languages live with it, the product takes it and this file goes; if not, the places stay a written residual.
"""

from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import sandbox_rig  # noqa: E402
import test_sandbox_broker as lessons  # noqa: E402
import test_sandbox_escape_matrix as matrix  # noqa: E402

from edubotics_sandbox import self_test, win_api, win_spawn  # noqa: E402

pytestmark = pytest.mark.windows
ALL_APPLICATION_PACKAGES_POLICY, OPT_OUT = 0x2000F, 1        # PROC_THREAD_ATTRIBUTE_…, PROCESS_CREATION_…
PLACES = [r"K HKEY_LOCAL_MACHINE|SOFTWARE\Microsoft\MSLicensing\Store", r"K HKEY_LOCAL_MACHINE|SOFTWARE\Wow6432Node\Microsoft\MSLicensing",
          r"K HKEY_LOCAL_MACHINE|SYSTEM\Software\Microsoft\TIP", r"D C:\ProgramData\Microsoft\Windows\WER\ReportArchive",
          r"D C:\ProgramData\Microsoft\Windows\WER\ReportQueue", r"D C:\ProgramData\Microsoft\Windows\WER\Temp"]


@pytest.fixture(params=["as it is", "stricter"])
def rig(request, monkeypatch, tmp_path):
    """The product's start, with one attribute more in the second half."""
    taken = []
    if request.param == "stricter":
        calls = win_api.api()
        size, update = calls.InitializeProcThreadAttributeList, calls.UpdateProcThreadAttribute
        policy = win_api.DWORD(OPT_OUT)

        def one_more(block, flags, attribute, *rest):
            if attribute == win_spawn._SECURITY_CAPABILITIES:
                win_api.check(update(block, 0, ALL_APPLICATION_PACKAGES_POLICY, ctypes.byref(policy), 4, None, None), "the policy")
                taken.append(1)
            return update(block, flags, attribute, *rest)
        monkeypatch.setattr(calls, "InitializeProcThreadAttributeList",
                            lambda block, count, flags, wanted: size(block, count + 1, flags, wanted))
        monkeypatch.setattr(calls, "UpdateProcThreadAttribute", one_more)
    with sandbox_rig.rig(monkeypatch, tmp_path) as made:
        made.which = request.param
        yield made
    assert bool(taken) is (request.param == "stricter")


def test_measure_what_lives_in_it(rig, record_property):
    def note(what: str, program) -> None:
        record_property(f"{what}, {rig.which}", json.dumps([program.said[-14:], program.end, program.errors[-3:]], ensure_ascii=False))
    for language in self_test.LANGUAGES:
        record_property(f"self-test {language}, {rig.which}", str(self_test.judge(rig.broker, (language,))))
    for what, text in {"lesson": lessons.PYTHON_AS_TODAY, "pipes": lessons.PYTHON_PIPES, **lessons.WORKS}.items():
        program = rig.start(text)
        try:
            program.until(lambda: program.end["ev"] == "exited" if program.events else False, 30.0)
        except AssertionError:
            rig.ask({"ev": "kill", "run_id": program.run_id})
        note(what, program.wait())
    note("lesson in Java", rig.run(lessons.JAVA_AS_TODAY, "java"))


def test_measure_which_places_it_closes(rig, record_property):
    drives = [f"D {drive}" for drive in os.listdrives() if not matrix._has_access_lists(drive)]
    record_property(f"open, {rig.which}", str(matrix._search(rig, PLACES + drives)))
