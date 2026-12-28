# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The installer's window as a teacher goes through it (spec C, C7-01): what stands on each page, a picture of it, and the click that leads on."""

from __future__ import annotations

import ctypes
from pathlib import Path
import struct
import time

import boxes

ACCEPTS, LEADS_ON = "Ich &akzeptiere die Vereinbarung", ("&Weiter", "&Installieren", "&Fertigstellen")
BM_GETCHECK, WM_GETTEXT, WM_COMMAND = 0xF0, 0x0D, 0x111


def controls(handle) -> list:
    """(handle, class, text) of everything that can be seen on the page."""
    from ctypes import wintypes

    user32, found = ctypes.WinDLL("user32"), []
    each = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def look(child, _) -> bool:
        kind, text = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(4096)
        if user32.IsWindowVisible(wintypes.HWND(child)):
            user32.GetClassNameW(wintypes.HWND(child), kind, 64)
            user32.SendMessageW(wintypes.HWND(child), WM_GETTEXT, 4096, text)
            found.append((child, kind.value, text.value))
        return True
    user32.EnumChildWindows(wintypes.HWND(handle), each(look), 0)
    return found


def picture(handle, path: Path) -> None:
    """The window as it is drawn, as a bitmap."""
    from ctypes import wintypes

    user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    for function in (user32.GetWindowDC, gdi32.CreateCompatibleDC, gdi32.CreateCompatibleBitmap, gdi32.SelectObject):
        function.restype = ctypes.c_void_p
    rect = wintypes.RECT()
    user32.GetWindowRect(wintypes.HWND(handle), ctypes.byref(rect))
    width, height = rect.right - rect.left, rect.bottom - rect.top
    screen = ctypes.c_void_p(user32.GetWindowDC(wintypes.HWND(handle)))
    memory = ctypes.c_void_p(gdi32.CreateCompatibleDC(screen))
    bitmap = ctypes.c_void_p(gdi32.CreateCompatibleBitmap(screen, width, height))
    before = ctypes.c_void_p(gdi32.SelectObject(memory, bitmap))
    user32.PrintWindow(wintypes.HWND(handle), memory, 2)                     # PW_RENDERFULLCONTENT
    gdi32.SelectObject(memory, before)
    head = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
    info, pixels = ctypes.create_string_buffer(head), ctypes.create_string_buffer(width * height * 4)
    gdi32.GetDIBits(memory, bitmap, 0, height, pixels, info, 0)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memory)
    user32.ReleaseDC(wintypes.HWND(handle), screen)
    path.write_bytes(b"BM" + struct.pack("<IHHI", 54 + len(pixels.raw), 0, 0, 54) + head + pixels.raw)


def click(control) -> None:
    """As Windows tells a window of a click on one of its controls (BN_CLICKED), whichever window is in front."""
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.GetParent.restype = wintypes.HWND
    user32.PostMessageW(wintypes.HWND(user32.GetParent(wintypes.HWND(control))), WM_COMMAND, 0, wintypes.HWND(control))


def go_through(pids, pictures: Path, within_s: float = 180.0) -> list:
    """Clicks what leads on until the window is gone; what stood on each page where something was clicked."""
    from ctypes import wintypes

    user32, said, end = ctypes.WinDLL("user32"), [], time.monotonic() + within_s
    begun, page = False, []
    while (windows := boxes.windows_of(pids(), "TWizardForm")) or not begun:
        if time.monotonic() >= end:
            if windows:
                picture(windows[0], pictures / "stuck.bmp")
            raise AssertionError(f"it goes no further after {len(said)} pages: {len(windows)} windows, {[control[1:] for control in page]}")
        begun = begun or bool(windows)
        time.sleep(0.3)
        page = controls(windows[0]) if windows else []
        accept = next((child for child, _, text in page if text == ACCEPTS), None)
        if accept is not None and not user32.SendMessageW(wintypes.HWND(accept), BM_GETCHECK, 0, 0):
            click(accept)
            continue
        on = next((child for child, _, text in page if text.removesuffix(" >") in LEADS_ON and user32.IsWindowEnabled(wintypes.HWND(child))), None)
        if on is not None:
            said.append("\n".join(text for _, _, text in page if text))
            picture(windows[0], pictures / f"page-{len(said)}.bmp")
            click(on)
    return said
