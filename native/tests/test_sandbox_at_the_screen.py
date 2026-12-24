# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``tools/sandbox_at_the_screen.py`` is one evening of a person at a school PC: here its programs run without one, shortly,
so that it is not found broken there. What they can do is recorded and not judged, for a session without a desktop proves
nothing about one with it; but the tool must be able to say yes (run 51450109919: its hook was never laid, and it would
have told the owner „nein" for that reason)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import sandbox_at_the_screen  # noqa: E402
import sandbox_rig  # noqa: E402


@pytest.mark.windows
def test_the_programs_for_the_screen_run_to_their_end(monkeypatch, tmp_path, record_property):
    window = sandbox_at_the_screen.AppWindow()
    record_property("window_of_ours", bool(window.handle))
    with sandbox_rig.rig(monkeypatch, tmp_path) as rig:
        for what, language, text in sandbox_at_the_screen.programs(stay_s=1, full_s=1):
            alone = sandbox_at_the_screen.without_the_sandbox(rig.runtime, language, text)
            record_property(f"{what}, without the sandbox", json.dumps(alone, ensure_ascii=False))
            assert alone[-1] == "Ende", (what, alone)
            if language == "python":
                assert {"Eigenes Fenster: ja", "Tastatur abgehört: ja"} <= set(alone), alone
            program = rig.run(text, language)
            record_property(what, json.dumps([program.said, program.end, program.errors[-3:]], ensure_ascii=False))
            assert program.said and program.said[-1] == "Ende", (what, program.story())
            assert program.end == {"ev": "exited", "code": 0}, (what, program.story())


@pytest.mark.depsfree
def test_every_call_that_answers_a_handle_has_its_type():
    """ctypes takes an answer for 32 bits unless told: half an address is another window, or none."""
    handles = ("GetModuleHandleW", "FindWindowW", "CreateWindowExW", "GetForegroundWindow", "GetDC", "SetWindowsHookExW",
               "CreateCompatibleDC", "CreateCompatibleBitmap", "SelectObject", "LoadLibraryW", "GetDesktopWindow")
    text = sandbox_at_the_screen.PYTHON
    for name in handles:
        for line in (line for line in text.splitlines() if f".{name}(" in line):
            typed = f"('{name}', H," in text or f".{name}.restype" in text or f"{name}.restype" in text
            assert typed, line
