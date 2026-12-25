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
import queue
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
from fake_dll import FakeDll  # noqa: E402
import sandbox_at_the_screen  # noqa: E402
import sandbox_rig  # noqa: E402


@pytest.mark.windows
def test_the_programs_for_the_screen_run_to_their_end(monkeypatch, tmp_path, record_property):
    with sandbox_at_the_screen.AppWindow() as window, sandbox_rig.rig(monkeypatch, tmp_path) as rig:
        record_property("window_of_ours", bool(window.handle))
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


class User32(FakeDll):
    """One thread's message queue, as Microsoft describes ``PostThreadMessageW`` and ``GetMessageW``."""

    def __init__(self, handle: int) -> None:
        self.handle, self.posted, self.destroyed = handle, queue.Queue(), []

    def do_CreateWindowExW(self, *asked) -> int:
        return self.handle

    def do_GetMessageW(self, message, window, first, last) -> int:
        return int(self.posted.get() != (window, 0x12))              # 0 for WM_QUIT, of the thread and not of one window

    def do_TranslateMessage(self, message) -> int:
        return 0

    do_DispatchMessageW = do_TranslateMessage

    def do_PostThreadMessageW(self, thread, message, *more) -> int:
        self.posted.put((None, message))
        self.told = thread
        return 1

    def do_DestroyWindow(self, window) -> int:
        self.destroyed.append(window)
        return 1


@pytest.mark.depsfree
@pytest.mark.parametrize("handle", [0x7FF612340010, 0], ids=["a window", "no window could be made"])
def test_our_own_window_ends_with_whoever_opened_it(monkeypatch, handle):
    """Its thread waits for messages, and no Mac has it: PR 242's Windows run was the first to say that it stayed for ever."""
    user32 = User32(handle).install(monkeypatch)
    with sandbox_at_the_screen.AppWindow() as window:
        assert window.handle == handle and (window._thread.is_alive() or not handle)
        user32.posted.put((handle, 0x100))                           # a key, which ends nothing
    assert not window._thread.is_alive() and user32.destroyed == [handle] * bool(handle)
    assert not handle or user32.told == window._thread.native_id & 0xFFFFFFFF


@pytest.mark.depsfree
def test_a_window_that_does_not_end_is_said(monkeypatch):
    user32, window = User32(5).install(monkeypatch), sandbox_at_the_screen.AppWindow()
    monkeypatch.setattr(window, "WITHIN_S", 0.2)
    monkeypatch.setattr(User32, "do_PostThreadMessageW", lambda *asked: 0)
    with pytest.raises(AssertionError, match="the window's own thread does not end"):
        window.close()
    user32.posted.put((None, 0x12))
    window._thread.join(30.0)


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
