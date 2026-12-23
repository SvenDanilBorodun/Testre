# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot of this PC, whoever sits at it (spec C, C4-08a; Appendix 4 B1.4, B6, owner R8, R17). The standard library
only.

What belongs to the robot and not to an account lies in the kit root: ``kit.json`` (which camera stands where, the
tower's profile, the camera on the wrist, the station's id for the cloud), ``owner.lock`` and a calibration folder per
account (``edubotics_proc.kit_calib``). In an install for the whole PC that is ONE folder under ``%ProgramData%`` for all
accounts, made by the installer: any user can make a folder there, so one that is not Administrators' is refused and never
made here. In an install of one account the station makes it, under that account's profile.

Every account may change ``kit.json``, which is what the page lets each of them do anyway; so it is read as something
anybody wrote: whatever is no value of its kind is the default.

One station holds the robot at a time: ``owner.lock`` stays open while the app runs, shared for reading only, so a second
account's station cannot open it for itself but can read in it whose robot it is. Windows lets go of it when the process
ends, however it ends.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import string
import sys
import time
from typing import NamedTuple, Optional

from edubotics_proc import kit_calib
from edubotics_runtime.logger import Logger
from edubotics_station import settings, texts_de

ROLES = ("scene", "gripper")
TOWER, LEGACY = "tower_v1", "legacy"
STATION_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")      # what the cloud takes as a ``pi_id`` (services/pi_tickets.py)
HELD_PATIENCE_S = 1.0                    # a scanner reading owner.lock has it for a moment; an account has it for a lesson
POLL_S = 0.05
NAME_MAX = 100                           # DOMAIN\account: 15 + 1 + 20 on Windows, 64 more for an Entra name
_LOGGER = Logger("edubotics_station")


class Kit(NamedTuple):
    camera_roles: list                   # [{"path", "name", "role"}]
    scene_camera_profile: str
    wrist_camera: bool
    station_id: str


class Untrusted(Exception):
    """The kit root, or this account's folder in it, cannot be used; the text is for the student."""


def scene_camera_profile_of(value) -> str:
    """The profile as every reader of ``EDUBOTICS_SCENE_CAMERA_PROFILE`` reads it (``test_scene_profile_value_table.py``)."""
    return TOWER if isinstance(value, str) and value.strip(string.whitespace + "\"'").lower() == TOWER else LEGACY


class KitState:
    """The kit root as one account's station sees it. ``holder`` and ``untrusted_folders`` are what was seen last."""

    def __init__(self, root: Path, for_machine: bool, account) -> None:
        self.root, self.for_machine, self.account = Path(root), for_machine, account
        self.holder: Optional[str] = None
        self.untrusted_folders = 0
        self._held = None
        self._spare_id = secrets.token_urlsafe(16)            # until one is stored
        self.seen = Kit([], LEGACY, False, self._spare_id)    # what was read last

    # ── the robot ──────────────────────────────────────────────────────────

    @property
    def holds(self) -> bool:
        return self._held is not None

    def take(self) -> Optional[str]:
        """Hold the robot from now on; the German reason why not."""
        if self.holds:
            return None
        if not self._usable(make=True):
            self.holder = None
            self._say_the_root()
            return texts_de.KIT_ROOT_BLOCKED_DE
        path, end = self.root / "owner.lock", time.monotonic() + HELD_PATIENCE_S
        while True:
            try:
                self._held = _hold(path)
                break
            except OSError as error:
                refused = error
            if time.monotonic() >= end:
                _LOGGER.warning(f"owner.lock could not be taken ({type(refused).__name__}: {refused})")
                self.holder = _name_in(path)
                return texts_de.KIT_IN_USE_DE.format(name=self.holder)
            time.sleep(POLL_S)
        self.holder = self.account.name
        self.untrusted_folders = len(kit_calib.untrusted_folders(self.root))
        with contextlib.suppress(OSError):                    # a full disk: the lock holds without a name in it
            os.ftruncate(self._held, 0)
            os.lseek(self._held, 0, os.SEEK_SET)
            os.write(self._held, json.dumps({"name": self.account.name, "sid": self.account.sid}).encode("utf-8"))
        return None

    def release(self) -> None:
        if self.holds:
            os.close(self._held)
            self._held = None

    def _say_the_root(self) -> None:
        for path in (self.root.parent, self.root, self.root / "calib"):
            _LOGGER.error(f"the kit root is not Administrators' or cannot be asked: {path}: {kit_calib.described(path)}")

    def _usable(self, make: bool = False) -> bool:
        """Whether the root is the installer's, or this account's own."""
        try:
            if self.for_machine:
                return all(kit_calib.is_administrators(path) for path in (self.root.parent, self.root, self.root / "calib"))
            if make:
                (self.root / "calib").mkdir(parents=True, exist_ok=True)
            return True
        except OSError:
            return False

    # ── what is set on the page ────────────────────────────────────────────

    def last_read(self) -> Kit:
        """``read``, and what it answered before while the file cannot be read: for the page, which only shows it."""
        with contextlib.suppress(settings.Unreadable):
            self.read()
        return self.seen

    def read(self) -> Kit:
        if not self._usable():
            return Kit([], LEGACY, False, self._spare_id)
        content = settings.read(self.root / "kit.json")
        if not _is_id(content.get("station_id")):
            with contextlib.suppress(OSError, settings.Unreadable, Untrusted):
                content = self.change()
        self.seen = _kit(content, self._spare_id)
        return self.seen

    def change(self, **values) -> dict:
        """Set ``values`` and keep everything else, whoever writes at the same time."""
        if not self._usable(make=True):
            raise Untrusted(texts_de.KIT_ROOT_BLOCKED_DE)
        path = self.root / "kit.json"
        with settings.locked(path):
            content = {**settings.read(path), **values}
            if not _is_id(content.get("station_id")):
                content["station_id"] = self._spare_id
            settings.store(path, content)
        return content

    # ── calibration ────────────────────────────────────────────────────────

    def own_folder(self) -> Path:
        """This account's calibration folder, made at its first start of the robot's environment."""
        if not self._usable(make=True):
            raise Untrusted(texts_de.KIT_ROOT_BLOCKED_DE)
        try:
            own = kit_calib.ensure_own_folder(self.root, self.account.sid, self.for_machine)
        except kit_calib.Blocked as blocked:
            _LOGGER.error(f"no calibration folder can be this account's: {blocked}")
            raise Untrusted(texts_de.KIT_CALIB_FOLDER_BLOCKED_DE.format(path=self.named_folder())) from None
        untrusted = kit_calib.untrusted_folders(self.root)
        self.untrusted_folders = len(untrusted)
        for name, verdict in untrusted:
            _LOGGER.warning(f"a calibration folder is not used: {name[:NAME_MAX]}: {verdict}, "
                            + kit_calib.described(self.root / "calib" / name))
        if untrusted:
            _LOGGER.warning("[WARNUNG] " + texts_de.KIT_UNTRUSTED_FOLDERS_DE.format(folders=", ".join(
                f"„{name[:NAME_MAX]}“ ({texts_de.VERDICTS_DE[verdict]})" for name, verdict in untrusted)))
        return own

    def named_folder(self) -> Path:
        """Where ``own_folder`` is unless somebody made that name first; nothing is made."""
        return self.root / "calib" / self.account.sid

    def reset(self) -> bool:
        """Forget the cameras, the profile, the id and this account's calibration. Whether another account's arm check is
        still there, and so in force."""
        calib = self.root / "calib"
        for name in (self.account.sid, *(f"{self.account.sid}.{number}" for number in kit_calib.SPARE_NAMES)):
            if kit_calib.folder_verdict(calib / name) in ("ok", "dacl"):
                shutil.rmtree(calib / name)
        self._spare_id = secrets.token_urlsafe(16)
        path = self.root / "kit.json"
        with settings.locked(path):
            settings.store(path, {"station_id": self._spare_id})
        with os.scandir(calib) as entries:
            return any(kit_calib.folder_verdict(entry.path) == "ok" and Path(entry.path, "calibration", "arm_check.json").exists()
                       for entry in entries)


def _is_id(value) -> bool:
    return isinstance(value, str) and STATION_ID.fullmatch(value) is not None


def _kit(content: dict, spare_id: str) -> Kit:
    given = content.get("camera_roles")
    roles = [{"path": entry["path"], "name": entry["name"] if isinstance(entry.get("name"), str) else "",
              "role": entry["role"]} for entry in (given if isinstance(given, list) else [])
             if isinstance(entry, dict) and isinstance(entry.get("path"), str) and entry.get("role") in ROLES]
    station_id = content.get("station_id")
    return Kit(roles, scene_camera_profile_of(content.get("scene_camera_profile")), content.get("wrist_camera") is True,
               station_id if _is_id(station_id) else spare_id)


def _name_in(path: Path) -> str:
    """The account a lock's file names, as one short line; the file is anybody's to write while nobody holds it."""
    try:
        with open(path, "rb") as file:
            name = json.loads(file.read(4096))["name"]
        name = "".join(letter for letter in name if letter.isprintable())[:NAME_MAX].strip()
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        name = ""
    return name or texts_de.UNKNOWN_ACCOUNT_DE


def _hold(path: Path) -> int:
    """The descriptor of the lock's file while this process has it for itself; ``OSError`` when another one has."""
    if sys.platform != "win32":
        import fcntl

        number = os.open(path, os.O_RDWR | os.O_CREAT, 0o666)
        try:
            fcntl.flock(number, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(number)
            raise
        return number
    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                     wintypes.DWORD, wintypes.HANDLE)
    handle = kernel32.CreateFileW(str(path), 0xC0000000, 0x1, None, 4, 0x80, None)
    # GENERIC_READ | GENERIC_WRITE; FILE_SHARE_READ and no other sharing; OPEN_ALWAYS; FILE_ATTRIBUTE_NORMAL
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    return msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY)
