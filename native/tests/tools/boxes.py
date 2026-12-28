# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Windows' message boxes, read and answered from outside (spec C, C7-01): what a person would do."""

from __future__ import annotations

import ctypes
import time

OK, CANCEL, YES, NO = 1, 2, 6, 7
BOX = "#32770"
WM_CLOSE, WM_COMMAND, WM_GETTEXT = 0x10, 0x111, 0x0D


def _user32():
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.FindWindowExW.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = (wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32.GetDlgItem.restype = wintypes.HWND
    user32.GetDlgItem.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_wchar_p)
    return user32


def windows_of(pids, kind: str) -> list:
    """The handles of the top windows of the class ``kind`` that belong to one of ``pids``."""
    user32, handle, owner, found = _user32(), None, ctypes.c_ulong(), []
    while handle := user32.FindWindowExW(None, handle, kind, None):
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value in pids:
            found.append(handle)
    return found


def text_of(handle) -> str:
    """What stands in the box, its title first."""
    user32, room, said = _user32(), ctypes.create_unicode_buffer(4096), []
    for one in (handle, *_children(user32, handle)):
        user32.SendMessageW(one, WM_GETTEXT, len(room), room)
        said.append(room.value)
    return "\n".join(text for text in said if text)


def _children(user32, handle) -> list:
    child, found = None, []
    while child := user32.FindWindowExW(handle, child, "Static", None):
        found.append(child)
    return found


def preselected(handle) -> int:
    """The button that Enter presses."""
    return _user32().SendMessageW(handle, 0x400, 0, None) & 0xFFFF            # DM_GETDEFID


def answer(pids, button: int, within_s: float = 60.0, enter=None) -> str:
    """Waits for a box of one of ``pids()`` and presses ``button``; what stood in it. ``enter``: the button that has to be preselected."""
    end = time.monotonic() + within_s
    while not (boxes := windows_of(pids(), BOX)) or "\n" not in (said := text_of(boxes[0])):         # its title comes first, its text a moment later
        assert time.monotonic() < end, "no box came"
        time.sleep(0.05)
    assert enter is None or preselected(boxes[0]) == enter, said
    if button == OK and not _user32().GetDlgItem(boxes[0], OK):
        button = CANCEL                          # so Windows numbers the button of a box that has only one: Esc presses it too
    _user32().PostMessageW(boxes[0], WM_COMMAND, button, 0)
    while boxes[0] in windows_of(pids(), BOX):
        assert time.monotonic() < end, "the box did not go"
        time.sleep(0.05)
    return said


def answer_all(pids, choose, within_s: float = 180.0) -> list:
    """Every box of ``pids()`` until none of them lives, each answered with ``choose(text)``; what stood in them."""
    said, end = [], time.monotonic() + within_s
    while living := pids():
        assert time.monotonic() < end, f"it does not end: {said}"
        if (found := windows_of(living, BOX)) and "\n" in (text := text_of(found[0])):
            said.append(" ".join(text.split()))
            answer(lambda: living, choose(said[-1]))
        time.sleep(0.05)
    return said


def press(handle, number: int) -> None:
    """A button of a window that is no box."""
    _user32().PostMessageW(handle, WM_COMMAND, number, 0)


def close(handle) -> None:
    """The X of a window."""
    _user32().PostMessageW(handle, WM_CLOSE, 0, 0)
