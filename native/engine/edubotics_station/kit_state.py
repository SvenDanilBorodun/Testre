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

Every account may write in ``kit.json``, so what lies there may be anybody's: what is read out of it is exactly what this
program could have written, and everything else is as if it were not there (``_kit_in``). There is no list of what is
wrong with a content, which would miss the next one, nor of the exceptions that a reader meets: ``suppress(Exception)``.

One station holds the robot at a time, while something of it runs or looks for the arms: a class that switches users
does not lose it to whoever locked the screen first. ``owner.lock`` is open meanwhile, shared for reading only, so a second
account's station cannot open it for itself but can read in it whose robot it is. Windows lets go of it when the process
ends, however it ends. That another account HAS the file and that nobody can open it are two different things to say.

Behind the name stands a word that changes exactly when the robot changes hands (``robot``): what a station saw of the arm is
true of the robot as it was under that word, and under no other. It is drawn at random by whoever takes the robot from
somebody else, before anything of the robot is asked or moved, and stays when the lock is let go of or its owner dies. Never
a time: two accounts can have the robot one after the other within one tick of a file system's clock.

An arm outlives the station that drove it: its board holds it for minutes, and by then another account may stand beside it.
So who lets go of the robot leaves in ``owner.lock``, far behind the name, until when (``arm_watch.ArmWatch.until``), and
whoever takes it over knows it from there. Who takes it writes since when: that is what a station leaves that died with the
robot, and maybe with an arm. Whatever else stands there is a note nobody finished, and no all clear. The moments are
``time.monotonic``'s, which all processes of a PC share until it is started anew; the calendar beside them tells only then
whether a night lies between.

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
from edubotics_station import arm_watch, calibration, settings, texts_de

ROLES = ("scene", "gripper")
TOWER, LEGACY = "tower_v1", "legacy"
STATION_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")      # what the cloud takes as a ``pi_id`` (services/pi_tickets.py)
HELD_PATIENCE_S = 1.0                    # a scanner reading owner.lock has it for a moment; an account has it for a lesson
ASKED_PATIENCE_S = 0.1                   # two stations that ask at the same moment whose robot it is
POLL_S = 0.02
NAME_MAX = 100                           # DOMAIN\account: 15 + 1 + 20 on Windows, 64 more for an Entra name
CAMERA_PATH_MAX, CAMERA_NAME_MAX = 500, 100                  # Windows' own are 200 and 60; at 12 bytes a letter two fit a slot
ARRIVED_MAX = (1 << 64) - 1              # a time of Windows (FILETIME)
SURE = ("alone", "counted", "twin", "serial", "nobody")      # how sure it is which camera it is: edubotics_capture/roles.py
SLOT = kit_calib.KIT_FILE_MAX // 2
ROUND = 1 << 32                          # the numbers of the slots go round, so that every one has a next one (RFC 1982)
HOLDER = 2048                            # the one line of owner.lock; behind it the word
WORD = 32
ARM_AT = 2 * HOLDER                      # what the last one who had the robot left of its arm, as long a line
READ, WRITE, ALL_OTHERS = 0x1, 0x2, 0x7               # FILE_READ_DATA, FILE_WRITE_DATA; the same as sharing, and deleting
LOCK_AT = 0x7FFF_FFF0                    # the byte whose lock is the right to write: far behind what the file holds
_LOGGER = Logger("edubotics_station")


class Kit(NamedTuple):
    camera_roles: list                   # [{"path", "name", "arrived", "sure", "role"}]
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
        self.calibration = calibration.Calibration(self.root, account.sid)
        self._looked_at: Optional[tuple] = None               # ``robot()`` when the calibrations were looked at
        self._taking = threading.Lock()                       # a look and a reset ask at the same moment
        self._held = None
        self._robot: Optional[tuple] = None                   # ``robot()`` while this account had it last
        self._untold = False                                  # what it left of the arm could not be written into the lock
        self._died = (b"", 0.0)                               # what a dead station left, and when it was first seen
        self.arm = arm_watch.ArmWatch()                       # what this station knows of the arm: its supervisor's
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
            if new := self._held is None:
                refusal = self._take()
                if refusal is not None:
                    return refusal
            self._users.add(user)
        if new:                                              # not under the lock: the page asks who has the robot
            self.calibration.look()
            self._looked_at = self.robot()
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
        try:
            if not self._untold_in(self._held):               # before a word of ours makes an empty lock look written
                self.arm.was_left(self._left_in(self._held))
            self._take_from_whoever_had_it()
        except OSError as error:                              # a full disk: nobody else would know that the arm had moved
            os.close(self._held)
            self._held = None
            self._say_blocked(path, error)
            self.refused = texts_de.KIT_LOCK_BLOCKED_DE.format(path=path)
            return self.refused
        self.refused = ""
        self.untrusted_folders = len(kit_calib.untrusted_folders(self.root))
        self._write_into_the_lock(ARM_AT, _arm_line("had_since", time.monotonic(), time.time()))
        self._name_the_holder(_holder_line(line_of(self.account.name, NAME_MAX), self.account.sid))
        return None

    def release(self, user=None) -> None:
        """``user`` needs it no more, or nobody does; the others of the PC may have it once the last one let go."""
        with self._taking:
            self._users = set() if user is None else self._users - {user}
            if self._held is not None and not self._users:
                left_s = self.arm.left_s()
                self._untold = not self._write_into_the_lock(ARM_AT, b" " * HOLDER if not left_s else _arm_line(
                    "until", time.monotonic() + left_s, time.time() + left_s))
                self._name_the_holder(b" " * HOLDER)          # a program that has the file next is nobody's lesson
                os.close(self._held)
                self._held = None

    def robot(self) -> Optional[tuple]:
        """The robot as it is until somebody else has it: equal to an earlier answer exactly when nobody had in between.
        ``None``: it cannot be read, and is equal to nothing that was seen."""
        with self._taking:
            if self._held is not None:
                return self._robot
            try:
                number = _open_as_it_is(self.root / "owner.lock", READ, READ | WRITE, False)
            except OSError:
                return None
            try:
                return _robot_in(number)
            except OSError:
                return None
            finally:
                os.close(number)

    def calibration_said(self, robot: Optional[tuple]) -> Optional[dict]:
        """Whose calibration is in force, for the page; ``None`` once somebody else has had the ``robot`` since this was looked at,
        or told by our own tier: they may have measured anew."""
        return self.calibration.said() if robot is not None and robot == self._looked_at else None

    def _take_from_whoever_had_it(self) -> None:
        """A file that was put back from a copy is another one, whatever stands in it."""
        if self._robot is None or _robot_in(self._held) != self._robot:
            os.lseek(self._held, HOLDER, os.SEEK_SET)
            word = secrets.token_hex(WORD // 2).encode("ascii")
            if os.write(self._held, word) != WORD:
                raise OSError(errno.ENOSPC, "the word was cut off")
            self._robot = _robot_in(self._held)

    def arm_left_s(self) -> Optional[float]:
        """For how many seconds yet the board alone may hold the arm, by whoever had the robot last; 0.0 while somebody else has
        it, which is theirs to say. ``None``: this station has it, or its lock cannot be written or read: its own watch knows."""
        with self._taking:
            if self._held is not None:
                return None
            try:
                number = self._ask_for_the_lock()
            except OSError:
                return None
            if number is None:
                return 0.0
            try:
                return None if self._untold_in(number) else self._left_in(number)
            except OSError:
                return None
            finally:
                os.close(number)

    def _untold_in(self, number: int) -> bool:
        """What this station could not write down is of the robot it left: whoever had that since left a note of their own."""
        return self._untold and _robot_in(number) == self._robot

    def _left_in(self, number: int) -> float:
        """What the last one who had the robot left of the arm: nothing, where the note is blank and no name stands over it.
        Anything else that names no moment (a name nobody took away, half a line, whatever anybody wrote there) is a word nobody
        gave, and no „all is well“: the arm may be held from the moment on that this was seen first."""
        name, note, now = _bytes_at(number, 0), _bytes_at(number, ARM_AT), time.monotonic()
        if not (name + note).strip(b" "):
            return 0.0
        what, at, utc = "nobody knows", now, 0.0
        with contextlib.suppress(Exception):
            (said, moment), (_, date) = json.loads(note).items()
            if said in ("had_since", "until") and _arm_line(said, moment, date) == note:
                what, at, utc = said, moment, date
        if at > now + (arm_watch.LETS_GO_S if what == "until" else 0.0):
            left_s = arm_watch.LETS_GO_S - now                # the PC was started since: by then that station was gone
            return max(0.0, min(left_s, utc - time.time()) if what == "until" else left_s)
        if what == "until":
            return max(0.0, at - now)
        if self._died[0] != name + note:                      # it died having the robot, and nobody knows when
            self._died = name + note, now
        return max(0.0, arm_watch.LETS_GO_S - (now - self._died[1]))

    def holder(self) -> Optional[str]:
        """The account that has the robot at this moment, ``None`` when nobody has."""
        with self._taking:
            if self._held is not None:
                return self.account.name
            try:
                number = self._ask_for_the_lock()
            except OSError:
                return None
            if number is None:
                return _name_in(self.root / "owner.lock")
            os.close(number)
            return None

    def _ask_for_the_lock(self) -> Optional[int]:
        """The lock's file, for the moment of a question; ``None`` while somebody has the robot."""
        path, end = self.root / "owner.lock", time.monotonic() + ASKED_PATIENCE_S
        while True:
            try:
                return _hold(path, make=False)
            except OSError as error:
                if not _is_held(error):
                    raise
            if time.monotonic() >= end:
                return None
            time.sleep(POLL_S)

    def _name_the_holder(self, line: bytes) -> None:
        self._write_into_the_lock(0, line)

    def _write_into_the_lock(self, at: int, line: bytes) -> bool:
        with contextlib.suppress(OSError):                    # a full disk: the lock holds without a name in it
            os.lseek(self._held, at, os.SEEK_SET)
            return os.write(self._held, line) == len(line)
        return False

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
    # ``kit.json`` is written in place, since no account may replace it: two slots, each with a number, the newer one counts,
    # and a change writes the other one. A write that was cut off is no slot, and what counted before still counts.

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
                counts = _newest(os.read(number, 2 * SLOT))
            finally:
                os.close(number)
        except FileNotFoundError:
            counts = None
        except OSError as error:
            raise self._unread(path, error) from error
        self.seen = Kit([], LEGACY, False, self._spare_id) if counts is None else counts[1]
        if counts is None:                                    # the first look at a new kit gives the robot its id
            with contextlib.suppress(settings.Unreadable, Untrusted):
                self.seen = self.change()
        return self.seen

    def change(self, since: Optional[Kit] = None, **values) -> Optional[Kit]:
        """Set ``values`` and keep everything else, whoever writes at the same time. ``since`` is what they rest on, for whoever
        read it and waited since: ``None`` and nothing written once the kit is another one. ``ValueError`` for one that could not
        be read again: nothing is written then."""
        return self._write(lambda kit: kit._replace(**values) if since in (None, kit) else None)

    def camera_is(self, role: str, was: tuple, camera: Optional[dict]) -> None:
        self._write(lambda kit: kit._replace(camera_roles=with_camera(kit.camera_roles, role, was, camera)))

    def _write(self, edit) -> Optional[Kit]:
        """``edit`` makes the new kit out of the one that counts now, or ``None`` for none."""
        if not self._usable(make=True):
            self._say_the_root()
            raise Untrusted(texts_de.KIT_ROOT_BLOCKED_DE)
        path = self.root / "kit.json"
        try:
            number = _patiently(lambda: _open(path, ALL_OTHERS, make=not self.for_machine))
            try:
                _patiently(lambda: _lock(number, True))
                raw = os.read(number, 2 * SLOT)
                counts = _newest(raw)
                at, kit, slot = counts or (0, Kit([], LEGACY, False, self._spare_id), 1)
                kit, at = edit(kit), (at + 1) % ROUND
                if kit is not None:
                    line = _slot(at, kit)
                    if _kit_in(line) != (at, kit):
                        raise ValueError("a kit nobody could read again")
                    os.lseek(number, (1 - slot) * SLOT, os.SEEK_SET)
                    if os.write(number, line) != SLOT:
                        raise OSError(errno.ENOSPC, f"{path} was not written whole")
                    os.fsync(number)
                _lock(number, False)
            finally:
                os.close(number)
        except OSError as error:
            raise self._unread(path, error) from error
        if kit is not None and counts is None and raw.strip(b" "):
            _LOGGER.warning("[WARNUNG] " + texts_de.KIT_DAMAGED_DE)
        return kit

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
            _LOGGER.warning(f"a calibration folder is not used: {line_of(name, NAME_MAX)}: {verdict}, "
                            + kit_calib.described(self.root / "calib" / name))
        if untrusted:
            _LOGGER.warning("[WARNUNG] " + texts_de.KIT_UNTRUSTED_FOLDERS_DE.format(folders=", ".join(
                f"„{line_of(name, NAME_MAX)}“ ({texts_de.VERDICTS_DE[verdict]})" for name, verdict in untrusted)))
        return own

    def named_folder(self) -> Path:
        """Where ``own_folder`` is unless somebody made that name first; nothing is made."""
        return self.root / "calib" / self.account.sid

    def reset(self) -> bool:
        """Forget the cameras, the profile, the id and this account's calibration. Whether another account's is still there, and
        so in force."""
        calib = self.root / "calib"
        for name in (self.account.sid, *(f"{self.account.sid}.{number}" for number in kit_calib.SPARE_NAMES)):
            if kit_calib.folder_verdict(calib / name) in ("ok", "dacl"):
                shutil.rmtree(calib / name)
        self._spare_id = secrets.token_urlsafe(16)
        self._write(lambda kit: Kit([], LEGACY, False, self._spare_id))
        return self.calibration.look()


def _is_id(value) -> bool:
    return isinstance(value, str) and STATION_ID.fullmatch(value) is not None


def line_of(given, most: int) -> str:
    """A text somebody else wrote, as one line that can be shown, written and read again; ``""`` for what is no text."""
    return "".join(filter(str.isprintable, given))[:most].strip() if isinstance(given, str) else ""


def camera_of(path, name, arrived, sure) -> Optional[dict]:
    """A camera as the page can show and the kit can keep it, or ``None``."""
    if not path or path != line_of(path, CAMERA_PATH_MAX) or type(arrived) is not int or not 0 <= arrived <= ARRIVED_MAX \
            or sure not in SURE:
        return None
    return {"path": path, "name": line_of(name, CAMERA_NAME_MAX), "arrived": arrived, "sure": sure}


def with_camera(roles: list, role: str, was: tuple, camera: Optional[dict]) -> list:
    """``roles`` once the capture process knows that the entry of ``role`` for the plugging-in ``was`` is ``camera``
    (``camera_of``'s). An entry of another one is a newer word, the student's, and stays."""
    return [{**camera, "role": role} if camera and (entry["role"], entry["path"], entry["arrived"]) == (role, *was) else entry
            for entry in roles]


def shown(roles: list) -> list:
    """What the page gets of them: the ones of which it is known which camera they are."""
    return [{"path": entry["path"], "name": entry["name"], "role": entry["role"]} for entry in roles if entry["sure"] != "nobody"]


def _kit(given) -> Kit:
    """The kit nearest to ``given``: one that this program could have written stays what it is, and nothing else does."""
    given = given if isinstance(given, dict) else {}
    roles: dict = {}
    for entry in given.get("camera_roles") if isinstance(given.get("camera_roles"), list) else []:
        entry = entry if isinstance(entry, dict) else {}
        camera = camera_of(entry.get("path"), entry.get("name"), entry.get("arrived"), entry.get("sure"))
        role = entry.get("role")
        if camera and role in ROLES and camera["path"] not in {taken["path"] for taken in roles.values()}:
            roles.setdefault(role, {**camera, "role": role})
    return Kit(list(roles.values()), scene_camera_profile_of(given.get("scene_camera_profile")),
               given.get("wrist_camera") is True, given["station_id"] if _is_id(given.get("station_id")) else "")


def _slot(number: int, kit: Kit) -> bytes:
    text = f"{number} {json.dumps({'schema': 1, **kit._asdict()})}".encode("ascii")
    return (hashlib.sha256(text).hexdigest().encode("ascii") + b" " + text + b"\n").ljust(SLOT)


def _kit_in(slot: bytes) -> Optional[tuple]:
    """``(number, kit)`` when these are the very bytes ``_slot`` writes for the two, else ``None``. The writer is the one
    definition of a slot, for the reader as well: a letter that cannot be written, a length in another unit, a number without
    a next one, one key twice, a sum that does not fit all differ from it.

    So does a key a later version adds, and an older app beside it on the same PC takes the newer file for none at all: only
    showing its status, it writes its own over it. That app is out by then and nobody repairs it. **A form that changes after
    the first release gets a file of its own**, and the new app reads this one as well."""
    with contextlib.suppress(Exception):
        _, number, text = slot.split(b" ", 2)
        number, kit = int(number), _kit(json.loads(text))
        if 0 <= number < ROUND and _is_id(kit.station_id) and len(slot) == SLOT and _slot(number, kit) == slot:
            return number, kit
    return None


def _newest(raw: bytes) -> Optional[tuple]:
    """``(number, kit, slot)`` of the one that counts: of two the one whose number is less than half a round ahead."""
    found = [(*counts, slot) for slot in (0, 1) if (counts := _kit_in(raw[slot * SLOT:(slot + 1) * SLOT])) is not None]
    if not found:
        return None
    return found[-1] if 0 < (found[-1][0] - found[0][0]) % ROUND < ROUND // 2 else found[0]


def _robot_in(number: int) -> tuple:
    """``KitState.robot`` of an open lock: the file itself, and the word in it."""
    os.lseek(number, HOLDER, os.SEEK_SET)
    file = os.fstat(number)
    return file.st_dev, file.st_ino, os.read(number, WORD)


def _holder_line(name: str, sid: str) -> bytes:
    return json.dumps({"name": name, "sid": sid}).encode("ascii").ljust(HOLDER)


def _arm_line(what: str, at: float, utc: float) -> bytes:
    return json.dumps({what: float(at), "utc": float(utc)}, allow_nan=False).encode("ascii").ljust(HOLDER)


def _name_in(path: Path) -> str:
    """The account a lock's file names, by ``_kit_in``'s rule: the file is anybody's to write while nobody holds it, and the
    name is shown to a student."""
    with contextlib.suppress(Exception):
        with open(path, "rb") as file:
            raw = file.read(HOLDER)
        given = json.loads(raw)
        name = line_of(given["name"], NAME_MAX)
        if name and _holder_line(name, given["sid"]) == raw:
            return name
    return texts_de.UNKNOWN_ACCOUNT_DE


def _bytes_at(number: int, at: int) -> bytes:
    """One line of the lock; a disk that does not give it says nothing, which is not blank."""
    try:
        os.lseek(number, at, os.SEEK_SET)
        return os.read(number, HOLDER)
    except OSError:
        return b"?"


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
