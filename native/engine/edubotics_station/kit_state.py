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

One station holds the robot at a time, while something of it runs or looks for the arms: a class that switches users
does not lose it to whoever locked the screen first. ``owner.lock`` is open meanwhile, shared for reading only, so a second
account's station cannot open it for itself but can read in it whose robot it is. Windows lets go of it when the process
ends, however it ends. That another account HAS the file and that nobody can open it are two different things to say.

In an install for the whole PC both files are the installer's: an account may write in them and can neither delete,
replace, lock away nor mark them (``kit_calib.KIT_FILE_SDDL``), or one student would take the robot from all others.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import string
import sys
import threading
import time
from typing import NamedTuple, Optional

from edubotics_proc import kit_calib
from edubotics_runtime.logger import Logger
from edubotics_station import settings, texts_de

ROLES = ("scene", "gripper")
TOWER, LEGACY = "tower_v1", "legacy"
STATION_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")      # what the cloud takes as a ``pi_id`` (services/pi_tickets.py)
HELD_PATIENCE_S = 1.0                    # a scanner reading owner.lock has it for a moment; an account has it for a lesson
ASKED_PATIENCE_S = 0.1                   # two stations that ask at the same moment whose robot it is
POLL_S = 0.02
NAME_MAX = 100                           # DOMAIN\account: 15 + 1 + 20 on Windows, 64 more for an Entra name
CAMERA_PATH_MAX, CAMERA_NAME_MAX = 800, 200                  # Windows' own are 200 and 60 characters long
SLOT = kit_calib.KIT_FILE_MAX // 2
READ, WRITE, ALL_OTHERS = 0x1, 0x2, 0x7               # FILE_READ_DATA, FILE_WRITE_DATA; the same as sharing, and deleting
LOCK_AT = 0x7FFF_FFF0                    # the byte whose lock is the right to write: far behind what the file holds
_LOGGER = Logger("edubotics_station")


class Kit(NamedTuple):
    camera_roles: list                   # [{"path", "name", "role"}]
    scene_camera_profile: str
    wrist_camera: bool
    station_id: str


class Untrusted(Exception):
    """The kit root, a file of it or this account's folder in it cannot be used; the text is for the student."""


def scene_camera_profile_of(value) -> str:
    """The profile as every reader of ``EDUBOTICS_SCENE_CAMERA_PROFILE`` reads it (``test_scene_profile_value_table.py``)."""
    return TOWER if isinstance(value, str) and value.strip(string.whitespace + "\"'").lower() == TOWER else LEGACY


class KitState:
    """The kit root as one account's station sees it. ``untrusted_folders`` is what was seen last."""

    def __init__(self, root: Path, for_machine: bool, account) -> None:
        self.root, self.for_machine, self.account = Path(root), for_machine, account
        self.untrusted_folders = 0
        self._taking = threading.Lock()                       # a look and a reset ask at the same moment
        self._held = None
        self._users: set = set()
        self.refused = ""                                     # why nobody can have it, which does not pass by itself
        self._spare_id = secrets.token_urlsafe(16)            # until one is stored
        self._said = ""
        self.seen = Kit([], LEGACY, False, self._spare_id)    # what was read last

    # ── the robot ──────────────────────────────────────────────────────────

    @property
    def holds(self) -> bool:
        return self._held is not None

    def take(self, user) -> Optional[str]:
        """Hold the robot for ``user``, a part of this station by any name, until it lets go; the German reason why not."""
        with self._taking:
            if self._held is None:
                refusal = self._take()
                if refusal is not None:
                    return refusal
            self._users.add(user)
            return None

    def _take(self) -> Optional[str]:
        if not self._usable(make=True):
            self._say_the_root()
            self.refused = texts_de.KIT_ROOT_BLOCKED_DE
            return self.refused
        path, end = self.root / "owner.lock", time.monotonic() + HELD_PATIENCE_S
        while True:
            try:
                self._held = _hold(path, make=not self.for_machine)
                break
            except OSError as error:
                if not _is_held(error):
                    self._say_blocked(path, error)
                    self.refused = texts_de.KIT_LOCK_BLOCKED_DE.format(path=path)
                    return self.refused
            if time.monotonic() >= end:
                self.refused = ""
                return texts_de.KIT_IN_USE_DE.format(name=_name_in(path))
            time.sleep(POLL_S)
        self.refused = ""
        self.untrusted_folders = len(kit_calib.untrusted_folders(self.root))
        self._name_the_holder({"name": self.account.name, "sid": self.account.sid})
        return None

    def release(self, user=None) -> None:
        """``user`` needs it no more, or nobody does; the others of the PC may have it once the last one let go."""
        with self._taking:
            self._users = set() if user is None else self._users - {user}
            if self._held is not None and not self._users:
                self._name_the_holder({})                     # a program that has the file next is nobody's lesson
                os.close(self._held)
                self._held = None

    def holder(self) -> Optional[str]:
        """The account that has the robot at this moment, ``None`` when nobody has."""
        with self._taking:
            if self._held is not None:
                return self.account.name
            path, end = self.root / "owner.lock", time.monotonic() + ASKED_PATIENCE_S
            while True:
                try:
                    os.close(_hold(path, make=False))
                    return None
                except OSError as error:
                    if not _is_held(error):
                        return None
                if time.monotonic() >= end:
                    return _name_in(path)
                time.sleep(POLL_S)

    def _name_the_holder(self, who: dict) -> None:
        with contextlib.suppress(OSError):                    # a full disk: the lock holds without a name in it
            os.lseek(self._held, 0, os.SEEK_SET)
            os.write(self._held, json.dumps(who).encode("utf-8").ljust(1024))

    def _say_blocked(self, path: Path, error: OSError) -> None:
        """A file of the kit that is there and cannot be opened, though nobody uses the robot. Said once in the log, with what
        an IT needs."""
        said = f"{path} cannot be opened ({type(error).__name__}: {error}): {kit_calib.described(path)}"
        if said != self._said:
            self._said = said
            _LOGGER.error(said)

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
    #
    # ``kit.json`` is written in place, since no account may replace it: two slots, each a line ``<sha256> <number> <JSON>``
    # filled up with blanks. The one with the higher number counts; a change writes the other one. A write that was cut off
    # does not match its sum, and what counted before still counts.

    def last_read(self) -> Kit:
        """``read``, and what it answered before while the file cannot be read: for the page, which only shows it."""
        with contextlib.suppress(settings.Unreadable, Untrusted):
            self.read()
        return self.seen

    def read(self) -> Kit:
        if not self._usable():
            return Kit([], LEGACY, False, self._spare_id)
        path = self.root / "kit.json"
        try:
            number = _patiently(lambda: _open_as_it_is(path, READ, ALL_OTHERS, make=False))
            try:
                content = _newest(os.read(number, 2 * SLOT))[1]
            finally:
                os.close(number)
        except FileNotFoundError:
            content = {}
        except OSError as error:
            raise self._unread(path, error) from error
        if not _is_id(content.get("station_id")):
            with contextlib.suppress(settings.Unreadable, Untrusted):
                content = self.change()
        self.seen = _kit(content, self._spare_id)
        return self.seen

    def change(self, **values) -> dict:
        """Set ``values`` and keep everything else, whoever writes at the same time."""
        return self._write(lambda content: {**content, **values})

    def _write(self, edit) -> dict:
        if not self._usable(make=True):
            self._say_the_root()
            raise Untrusted(texts_de.KIT_ROOT_BLOCKED_DE)
        path = self.root / "kit.json"
        try:
            number = _patiently(lambda: _open(path, ALL_OTHERS, make=not self.for_machine))
            try:
                _patiently(lambda: _lock(number, True))
                at, content, slot = _newest(os.read(number, 2 * SLOT))
                content = edit(content)
                content = {**content, **_kit(content, self._spare_id)._asdict()}
                line = _slot(at + 1, content)
                os.lseek(number, (1 - slot) * SLOT, os.SEEK_SET)
                if os.write(number, line) != len(line):
                    raise OSError(errno.ENOSPC, f"{path} was not written whole")
                os.fsync(number)
                _lock(number, False)
            finally:
                os.close(number)
        except OSError as error:
            raise self._unread(path, error) from error
        return content

    def _unread(self, path: Path, error: OSError) -> Exception:
        if _is_held(error) or error.errno in (errno.ENOSPC, errno.EDQUOT):
            return settings.Unreadable(path)                  # „gleich noch einmal versuchen“, „Speicherplatz“
        self._say_blocked(path, error)
        return Untrusted(texts_de.KIT_FILE_BLOCKED_DE.format(path=path))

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
        self._write(lambda content: {"station_id": self._spare_id})
        with os.scandir(calib) as entries:
            return any(kit_calib.folder_verdict(entry.path) == "ok" and kit_calib.file_verdict(
                Path(entry.path, "calibration", "arm_check.json"), entry.name.partition(".")[0]) == "ok" for entry in entries)


def _is_id(value) -> bool:
    return isinstance(value, str) and STATION_ID.fullmatch(value) is not None


def _roles(given) -> list:
    """The camera roles that are ones: anybody may have written them, and they travel to the cameras in one line."""
    roles: dict = {}
    for entry in given if isinstance(given, list) else []:
        if (isinstance(entry, dict) and isinstance(entry.get("path"), str) and len(entry["path"]) <= CAMERA_PATH_MAX
                and entry.get("role") in ROLES):
            name = entry["name"][:CAMERA_NAME_MAX] if isinstance(entry.get("name"), str) else ""
            roles.setdefault(entry["role"], {"path": entry["path"], "name": name, "role": entry["role"]})
    return list(roles.values())


def _kit(content: dict, spare_id: str) -> Kit:
    station_id = content.get("station_id")
    return Kit(_roles(content.get("camera_roles")), scene_camera_profile_of(content.get("scene_camera_profile")),
               content.get("wrist_camera") is True, station_id if _is_id(station_id) else spare_id)


def _slot(number: int, content: dict) -> bytes:
    """One slot; a key a later version added is kept as long as there is room for it."""
    for kept in (content, {name: content[name] for name in Kit._fields if name in content}):
        text = f"{number} {json.dumps({'schema': 1, **kept})}".encode("ascii")
        line = hashlib.sha256(text).hexdigest().encode("ascii") + b" " + text + b"\n"
        if len(line) <= SLOT:
            return line.ljust(SLOT)
    raise ValueError("a kit is larger than its slot")


def _newest(raw: bytes) -> tuple:
    """``(number, content, slot)`` of the slot that counts. A file of plain JSON, as an older version or a hand wrote it, is
    number 0 of the first one; whatever is neither is nothing."""
    found = [(0, {}, 1)]
    for slot in (0, 1):
        line = raw[slot * SLOT:(slot + 1) * SLOT].strip(b"\0 \n" + chr(13).encode())
        given, _, text = line.partition(b" ")
        with contextlib.suppress(ValueError, RecursionError):
            if given == hashlib.sha256(text).hexdigest().encode("ascii"):
                number, _, content = text.partition(b" ")
                if int(number) < 1 << 62:
                    found.append((int(number), json.loads(content), slot))
            elif slot == 0:
                found.append((0, json.loads(line), slot))
    return max((entry for entry in found if isinstance(entry[1], dict)), key=lambda entry: (entry[0], entry[2] == 0))


def _name_in(path: Path) -> str:
    """The account a lock's file names, as one short line; the file is anybody's to write while nobody holds it."""
    try:
        with open(path, "rb") as file:
            name = json.loads(file.read(4096))["name"]
        name = "".join(letter for letter in name if letter.isprintable())[:NAME_MAX].strip()
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        name = ""
    return name or texts_de.UNKNOWN_ACCOUNT_DE


def _patiently(action):
    """``action()``, tried again for ``settings.PATIENCE_S`` while another program has the file; any other refusal at once."""
    end = time.monotonic() + settings.PATIENCE_S
    while True:
        try:
            return action()
        except OSError as error:
            if not _is_held(error) or time.monotonic() >= end:
                raise
        time.sleep(POLL_S)


def _is_held(error: OSError) -> bool:
    """Somebody else has the file or its lock: ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION, and what ``_lock`` says."""
    return getattr(error, "winerror", None) in (32, 33) or isinstance(error, BlockingIOError)


def _hold(path: Path, make: bool) -> int:
    """The descriptor of the lock's file while this process has it for itself; ``_is_held`` when another one has."""
    number = _open(path, READ, make=make)
    if sys.platform != "win32":
        import fcntl

        try:
            fcntl.flock(number, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(number)
            raise
    return number


def _lock(number: int, take: bool) -> None:
    """Take the right to write from the other stations, or ``_is_held`` at once; or give it back (Windows names no time for
    doing that itself at the end of a file)."""
    if sys.platform == "win32":
        import msvcrt

        os.lseek(number, LOCK_AT, os.SEEK_SET)
        try:
            msvcrt.locking(number, msvcrt.LK_NBLCK if take else msvcrt.LK_UNLCK, 1)
        except OSError as error:                 # of an open file there is no other reason
            raise BlockingIOError(errno.EWOULDBLOCK, "another station writes it") from error
        os.lseek(number, 0, os.SEEK_SET)
    else:
        import fcntl

        fcntl.flock(number, fcntl.LOCK_EX | fcntl.LOCK_NB if take else fcntl.LOCK_UN)


def _open(path: Path, sharing: int, make: bool) -> int:
    """A descriptor to read and write IN a file of the kit. One that is marked read-only is unmarked, where that is this
    account's to do."""
    try:
        return _open_as_it_is(path, READ | WRITE, sharing, make)
    except PermissionError as refused:
        if _is_held(refused):                    # Python has one class for both
            raise
        try:
            os.chmod(path, 0o666)
        except OSError:
            raise refused from None
        return _open_as_it_is(path, READ | WRITE, sharing, make)


def _open_as_it_is(path: Path, access: int, sharing: int, make: bool) -> int:
    """``access`` and ``sharing``: ``READ``, ``WRITE``. Python's own ``open`` asks for more than an account has on the kit's
    files, and does not say whether somebody has the file or nobody may open it."""
    if sys.platform != "win32":
        return os.open(path, (os.O_RDWR if access & WRITE else os.O_RDONLY) | (os.O_CREAT if make else 0), 0o666)
    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                     wintypes.DWORD, wintypes.HANDLE)
    handle = kernel32.CreateFileW(str(path), access, sharing, None, 4 if make else 3, 0x80, None)
    # OPEN_ALWAYS or OPEN_EXISTING; FILE_ATTRIBUTE_NORMAL
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    return msvcrt.open_osfhandle(handle, (os.O_RDWR if access & WRITE else os.O_RDONLY) | os.O_BINARY)
