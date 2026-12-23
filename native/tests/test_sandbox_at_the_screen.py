# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``tools/sandbox_at_the_screen.py`` is one evening of a person at a school PC: here its programs run without one, shortly,
so that it is not found broken there. What they can do is recorded, never judged; a session without a desktop proves
nothing about one with it."""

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
            program = rig.run(text, language)
            record_property(what, json.dumps([program.said, program.end, program.errors[-3:]], ensure_ascii=False))
            assert program.said and program.said[-1] == "Ende", (what, program.story())
            assert program.end == {"ev": "exited", "code": 0}, (what, program.story())
