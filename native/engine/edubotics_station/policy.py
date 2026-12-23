# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the school's IT and the kind of install decide (spec C, C4-08a; Appendix 4 B6). The standard library only.

An app under ``%ProgramFiles%`` was installed for the whole PC: its accounts share one robot kit, and only the IT updates
it, whatever a key says. The policy itself is ``HKLM\\SOFTWARE\\Policies\\EduBotics``, which no standard user can write and
which nothing here opens for writing: ``LanMode`` (1 opens the iPad's way in), ``UpdateMode`` and ``DataRoot``.

``DataRoot`` is a template for the account's folder (datasets, models, settings, logs). It must name the account, or the
students of a PC would share one, and it must lie on a disk that keeps what a recorder writes: a fixed NTFS volume of this
PC, in no folder another program copies away while it is written, in none of the older product's. The folder is the
account's alone (``kit_calib.ensure_private_folder``): elsewhere than in the profile every account of the PC may write by
default. The window's own profile stays in ``%LOCALAPPDATA%`` whatever the policy says: it holds the cloud login.
"""

from __future__ import annotations

from pathlib import Path
import re
import sys
from typing import NamedTuple

from edubotics_proc import kit_calib
from edubotics_station import texts_de

KEY = r"SOFTWARE\Policies\EduBotics"
NAMES = ("LanMode", "UpdateMode", "DataRoot")
FIXED = 3                                    # GetDriveType's DRIVE_FIXED
STATION = "EduBoticsStation"
OTHER_PRODUCT = "EduBotics"                  # the WSL product's folder under each of its three roots


class Account(NamedTuple):
    """The Windows account the station runs as."""

    sid: str
    name: str


class Volume(NamedTuple):
    kind: int                                # GetDriveType's
    file_system: str
    synced: bool                             # OneDrive, Nextcloud and the like copy what lies there


class Policy(NamedTuple):
    for_machine: bool
    lan_mode: bool
    update_mode: str
    user_root: Path
    webview: Path
    kit_root: Path


class Refused(Exception):
    """The app cannot start like this; the text is for the user, who shows it to the IT, ``why`` for the log."""

    def __init__(self, sentence: str, why: str = "") -> None:
        super().__init__(sentence)
        self.why = why


def read(app, environ, account: Account, *, registry=None, volume=None, paths=None) -> Policy:
    """``app``: a path inside the installed app; ``environ`` names Windows' folders. ``registry``, ``volume`` and ``paths``
    are Windows' answers and its kind of path."""
    paths = paths or Path
    keys = (registry or registry_values)()
    local = paths(environ["LOCALAPPDATA"])
    programs = [paths(environ[name]) for name in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)") if environ.get(name)]
    for_machine = any(paths(app).is_relative_to(folder) for folder in programs)
    root = local / STATION
    if keys.get("DataRoot", "") != "":
        root = _data_root(keys["DataRoot"], environ, account, programs, volume or volume_of, paths)
        if not kit_calib.ensure_private_folder(root, account.sid):
            raise Refused(texts_de.DATA_ROOT_NOT_PRIVATE_DE.format(path=root),
                          f"{root}: {kit_calib.described(root, account.sid, private=True)}")
    shared = paths(environ["ProgramData"]) if for_machine else local
    return Policy(for_machine, keys.get("LanMode") == 1,
                  "self" if not for_machine and keys.get("UpdateMode", "") in ("", "self") else "managed",
                  root, local / STATION / "webview", shared / STATION / "kit")


def _data_root(template, environ, account: Account, programs: list, volume, paths):
    def refuse(sentence: str):
        raise Refused(sentence.format(path=template))

    given = template.strip() if isinstance(template, str) else "%"
    expanded = re.sub("%USERNAME%", lambda _: account.name, re.sub("%USERSID%", account.sid, given, flags=re.I), flags=re.I)
    root = paths(expanded)
    if "%" not in expanded and root.drive.startswith("\\\\"):          # a share, or a device path that can name one
        refuse(texts_de.DATA_ROOT_DISK_DE)
    if "%" in expanded or not root.is_absolute() or ".." in root.parts:
        refuse(texts_de.DATA_ROOT_NO_PATH_DE)
    if expanded == given:
        refuse(texts_de.DATA_ROOT_SHARED_DE)
    others = [*programs, *(paths(environ[name]) for name in ("LOCALAPPDATA", "ProgramData") if environ.get(name))]
    if any(root.is_relative_to(folder / OTHER_PRODUCT) for folder in others):
        refuse(texts_de.DATA_ROOT_OTHER_PRODUCT_DE)
    where = volume(root)
    if where.synced:
        refuse(texts_de.DATA_ROOT_SYNCED_DE)
    if where.kind != FIXED or where.file_system != "NTFS":
        refuse(texts_de.DATA_ROOT_DISK_DE)
    return root


# ── Windows' answers ─────────────────────────────────────────────────────────────────────────────────────────

def registry_values() -> dict:
    """The policy's values as they stand there, ``{}`` without the key. In the 64-bit view, where the installer writes."""
    try:
        import winreg
    except ImportError:                      # development
        return {}
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KEY, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
    except FileNotFoundError:
        return {}
    values = {}
    with key:
        for name in NAMES:
            try:
                values[name] = winreg.QueryValueEx(key, name)[0]
            except FileNotFoundError:
                pass
    return values


def long_paths() -> bool:
    """Whether this PC opens a path of more than 259 characters: an administrator's switch, which ``python.exe`` asks for in
    its own manifest. A child sees it as it is at its start."""
    if sys.platform != "win32":
        return True
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as key:
            return winreg.QueryValueEx(key, "LongPathsEnabled")[0] == 1
    except OSError:
        return False


def volume_of(path) -> Volume:
    """The disk a path lies on, or would lie on once it is made."""
    if sys.platform != "win32":
        return Volume(FIXED, "NTFS", False)
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetVolumePathNameW.argtypes = (wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD)
    kernel32.GetDriveTypeW.argtypes = (wintypes.LPCWSTR,)
    kernel32.GetVolumeInformationW.argtypes = (
        wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, wintypes.DWORD)
    size = 32768                             # the longest path Windows has
    root, file_system = ctypes.create_unicode_buffer(size), ctypes.create_unicode_buffer(64)
    if not kernel32.GetVolumePathNameW(str(path), root, size):
        return Volume(1, "", False)                                                                   # DRIVE_NO_ROOT_DIR
    if not kernel32.GetVolumeInformationW(root.value, None, 0, None, None, None, file_system, len(file_system)):
        file_system.value = ""
    return Volume(kernel32.GetDriveTypeW(root.value), file_system.value, _is_synced(path))


def _is_synced(path) -> bool:
    """Whether the path lies under a folder some program registered with Windows as the copy of a cloud folder."""
    import ctypes

    there = next((folder for folder in (path, *path.parents) if folder.exists()), None)
    try:
        ask = ctypes.WinDLL("cldapi").CfGetSyncRootInfoByPath
    except (OSError, AttributeError):        # a Windows without the Cloud Files API has none
        return False
    ask.argtypes = (ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p)
    ask.restype = ctypes.c_int32
    information = (ctypes.c_int64 * 1)()     # CF_SYNC_ROOT_BASIC_INFO: the folder's id
    return there is not None and ask(str(there), 0, information, ctypes.sizeof(information), None) == 0
