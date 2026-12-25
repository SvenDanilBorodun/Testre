# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Which stored calibration this start takes (spec C, C4-11; Appendix 4 B6, owner R17, OQ-C4).

The arm model, the tower guard and the arrival trim act on the calibration that lies in this account's folder, and one arm
is measured by whoever sits at it. So before the node is imported ``admit_arm_check`` puts the newest one there that any
account of the PC measured: an arm check or, since a skip acts for the whole kit, the record a skip leaves. Which one is the
newest is ``edubotics_proc.kit_calib``'s to say, and it asks no clock.

**The newest is in force, or none.** Once this PC knows of a newer one nothing older counts, whether the newest is damaged,
outside a gate or cannot be brought in: somebody measured again, perhaps because the arm or the tower had been changed, and
an arm check takes four minutes (D-20261224-the-newest-calibration-or-none).

**What is judged is what is used.** A file is read once, and those bytes are judged: by today's own store
(``store.arm_check_of``), then by the gates that judged the measurement, ``arm_check.gate_readings`` over what the record
says. What the store lets through and no product can have written (a text for a number, a NaN, a lens no gate would have
passed) is refused here. No bound is written down in this file. Another account's bytes, and no others, are then brought in.

**Afterwards one record lies in the folder, or none.** The other kind never stays beside it: the store would answer an old
arm check before a newer skip. What this account measured itself is set aside, never deleted, under a name made of its
content; a copy is deleted, for its original is somebody else's. The order of the steps is what a power switch in the middle
needs (``_take``): what is new is brought in beside everything, then ``seen.json`` says what will lie there and which of it
are copies, then the places change. The next start comes to the same record from every point in between.

**What gives no answer decides nothing.** Only while our own folder cannot be read, so that nobody knows whether there is
something newer, does what lies in it hold as it did (``kept``). Files that cannot be moved stay where they are, and the store
is told what counts (``store.remember``). What is said is made from what counts at the end, never from what was meant
(``word``).

**A measurement counts from the moment it is written whole.** The store writes a file beside its place and renames it, and
Windows lets nobody rename over a file that another program has: a session can end between the two. ``kit_calib.survey``
counts such a file like one in its place, for every account and by the same order, and the next start of its own account
finishes what the store began. A step that has failed and told the student so is another thing: its file is deleted, or has a
note beside it (``kit_calib.void_name``), and never counts.

A newest record of another contract is put in place all the same: the node then says that the calibration belongs to another
version, and not that there never was one. Nothing older counts beside it either.

**A calibration is one arm's** (D-20261224-notice-another-arm). The bridge says the number of the board at the cable, every record
carries the one it was measured with, and the newest is looked for among this arm's. What this account measured with another arm
is kept under a name of its own until that arm is back.

Nothing here refuses a program, moves the arm or stops a start. The station has the sentences (``edubotics_station.texts_de``).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import threading
import time
import traceback
import types

from edubotics_proc import kit_calib
from edubotics_runtime.logger import Logger

INCOMING = "incoming"
HELD_S = 3.0                                 # a scanner that has one of our own files; all waits of a start together
BOARD_S = 10.0                               # for the board to say which arm it is: without that the newest of all is taken
AGAIN_S = 10.0                               # for the newest, when it lies in a folder somebody has just now
GONE_MAX = 200                               # how many records that lie nowhere any more an account remembers
WATCH_S = 1.0                                # how soon the page hears of a calibration that was just measured
# What Roboter Studio says where it asks for an arm check (``store.none_because``), by the station's word.
WHY_NONE = {"other_arm": "new_arm", "arm_changed": "other_arm",
            **dict.fromkeys(("missing", "behind", "unfit", "shut"), "not_taken")}
ROUNDING = 1e-9                              # what is computed again from a record differs by less than 1e-15
BOARD = re.compile("[0-9a-f]{12}")           # ``board_finding.number_of``; a record of a board without one has no such key
_LOGGER = Logger("edubotics_robot")

# What a record of today's product holds, by its kind (``arm_check.calibration_dict``, ``camera_only.run``): a list has that
# many entries, a set is a list of any length, a pattern a text of that form, a tuple names what may stand there. A key that is
# not named is left alone: a later version may write one.
_POSE = {"rvec": [float] * 3, "t": [float] * 3}
_BOTH = {
    "v": int, "fixture_id": str, "contract_hash": str, "profile_id": str, "camera_profile_id": (str, None),
    "image_size": [int] * 2, "created_utc": kit_calib.UTC, "kb": dict.fromkeys(("f", "aspect", "cx", "cy", "k1", "k2"), float),
    "print_scale": float, "tilt": [float] * 2, "mat_pose": [float] * 3, "camera_pose_mat": _POSE, "lens_w": [float] * 3,
    "fixture_xy_mat": [[float] * 2] * 8, "fixture_px": [[float] * 2] * 8, "tower_pose": [float] * 3, "tower_fit_rms_m": float,
    "target_removed": bool}
SHAPES = {
    "arm_check": _BOTH | {
        "joint_offsets_rad": [float] * 5, "axis_tilts_rad": [float] * 6, "mount": _POSE, "droop_envelope_rad": [float] * 5,
        "droop_warning": (None, {"joint": int, "deg": int}), "notes": {str},
        "quality": {"poses_used": int, "rms_px": float, "holdout_rms_px": float, "holdout_p95_mm": float, "field_tags": int,
                    "sharpness": (float, None)}},
    "camera_only": _BOTH | {
        "kind": str, "lens_source": str,
        "quality": {"rms_px": float, "field_tags": int, "sharpness": (float, None), "lens_source": str, "lens_offset_mm": float,
                    "lens_along_mm": float}}}


def admit_arm_check(control, arm=None) -> None:
    """Choose, put it in its place, and tell the station what holds: now, and again when this account measures, or when another
    arm is connected. ``arm``: the bridge to it, which says the number of its board; a tier without one compares nothing."""
    from physical_ai_server.workflow.autocal import store

    if arm is not None:
        arm.tell_the_board_to(store.connected)               # and whenever it is another one
        arm.wait_for_the_board(BOARD_S)
    folder = Path(os.environ["EDUBOTICS_CALIB_DIR"])
    if kit_calib.folder_verdict(folder) == "name":           # a developer's own folder
        _LOGGER.info(f"{folder.name} is no account's calibration folder: nothing is chosen")
        return
    account = Account(folder, os.environ["EDUBOTICS_ROBOT_TYPE"])
    try:
        word = account.choose()
    except Exception:                    # noqa: BLE001 - nobody's lesson ends because of a choice; what lies there holds
        _LOGGER.error(f"which calibration to take could not be decided:\n{traceback.format_exc()}")
        try:
            word = account.kept()
        except Exception:                # noqa: BLE001 - and then none does
            _LOGGER.error(f"nor what this account's folder holds:\n{traceback.format_exc()}")
            word = {**account.word(True), "code": "shut"}
    control.send("arm_check", **word)
    threading.Thread(target=account.watch, args=(control,), daemon=True, name="edubotics-calibration").start()


class Account:
    """This account's calibration folder, under a kit's ``calib``."""

    def __init__(self, folder: Path, robot_type: str) -> None:
        from physical_ai_server import robot_profiles
        from physical_ai_server.workflow import scene_fixture
        from physical_ai_server.workflow.autocal import store

        self.folder, self.calibration = Path(folder), Path(folder) / kit_calib.CALIBRATION
        self._store_module, self._arm_key = store, scene_fixture.arm_key
        self._store = store.Store(str(folder))
        self._profile = robot_profiles.resolve(robot_type).profile_id
        self._kit = {"fixture_id": scene_fixture.FIXTURE_ID, "contract_hash": scene_fixture.contract_hash(),
                     "profile_id": self._profile}
        self._size = (int(scene_fixture.CAPTURE["width"]), int(scene_fixture.CAPTURE["height"]))
        self._found = kit_calib.Found([], {}, {}, {})                        # the last look
        self._standing: list = []            # what it knows of files that cannot be read
        self._now = kit_calib.List()         # what the last choice meant
        self._newest = kit_calib.Choice(None, "none")
        self._kept: tuple = ()               # the fingerprint of what stayed because nothing could be chosen
        self._unasked: set = set()           # of the two kinds: what lies there gave no answer yet, and counts for nothing until then
        self._lies: dict = {}                # {kind: object} of what counts in the two places
        self._said: dict = {}
        self._judged: dict = {}              # {(kind, the file's bytes): verdict}
        self._board = store.board()          # the arm this start chooses for; None: nobody knows which it is

    # ── the choice ─────────────────────────────────────────────────────────

    def choose(self) -> dict:
        """What the station is told: ``word``."""
        from physical_ai_server.utils import platform_compat

        own, end = self.folder.name, time.monotonic() + AGAIN_S
        while True:
            try:
                self._found = found = kit_calib.survey(self.folder.parent, own)
            except OSError as error:
                _LOGGER.error(f"the calibration folders cannot be read ({_named(error)})")
                return self.kept()
            self._standing = kit_calib.stand_ins(found, kit_calib.sid_of(own), self._board)
            self._newest = kit_calib.select(found.records + self._standing, self._verdict, self._kit, self._board)
            if own in found.unread or self._newest.verdict != "behind" or time.monotonic() >= end:
                break
            time.sleep(kit_calib.POLL_S)                     # it is there, and nobody here has it: it is worth a wait
        if own not in found.unread and (verdict := kit_calib.inside_verdict(self.folder)) != "ok":
            found.unread[own] = f"others may write where the store does, or nobody knows ({verdict}), and it cannot be closed"
        if own in found.unread:
            _LOGGER.error(f"this account's own calibration folder cannot be read ({found.unread[own]}): what lies there stays")
            return self.kept()
        was = found.lists[own]
        shutil.rmtree(self.folder / INCOMING, ignore_errors=True)            # of a start that was cut off
        with platform_compat.patience(HELD_S):
            self._take(found, was)
            shutil.rmtree(self.folder / INCOMING, ignore_errors=True)
        if found.unread:
            _LOGGER.warning("it was chosen without the calibrations of these folders, which could not be read: "
                            + ", ".join(f"{name} ({why})" for name, why in found.unread.items()))
        rubbish = kit_calib.ruined(found, self._kit, self._newest.record)
        if rubbish:
            _LOGGER.warning(f"what lies in these folders is no calibration anybody knows of: {', '.join(rubbish)}")
        return self.word((self._now.code, self._now.holds) != (was.code, was.holds), [*found.unread, *rubbish])

    def kept(self) -> dict:
        """Nothing could be chosen, and nobody knows whether there is something newer: what lies in this account's folder holds as
        it did, if it is fit. What is measured now counts as measured by somebody who had seen nothing."""
        self._note_no_list()
        self._unasked, self._newest, self._now, end = (
            set(kit_calib.RECORDS), kit_calib.Choice(None, "none"), kit_calib.List(), time.monotonic() + HELD_S)
        for kind in kit_calib.RECORDS:
            self._store_module.remember(str(self._path(kind)), None)
        while self._ask() and time.monotonic() < end:
            time.sleep(kit_calib.POLL_S)
        return self.word(True)

    def _ask(self) -> bool:
        """Judge what lies in the two places and has given no answer so far; whether there still is such a one."""
        before = len(self._unasked)
        for kind in tuple(self._unasked):
            def judge(raw: bytes, kind=kind):
                record = kit_calib.record_of(self.folder.name, kind, raw)
                void = os.path.lexists(self.calibration / kit_calib.void_name(kit_calib.RECORDS[kind], raw))
                fit = record.data is not None and not void and self._verdict(record) != "unfit"
                self._lies[kind] = record.data if fit else None
                return self._lies[kind]
            if self._store_module.settle(str(self._path(kind)), judge):
                self._unasked.discard(kind)
        if len(self._unasked) == before and self._kept:
            return bool(self._unasked)
        if self._lies.get("arm_check") and self._lies.get("camera_only"):    # two steps, and the power went between them: which
            self._lies.pop("arm_check")                                      # is newer nobody knows, and the skip's is the careful one
            self._store_module.remember(str(self._path("arm_check")), None)
        data, _ = self._in_force()
        ours = kit_calib.Record(self.folder.name, "", None, data or {}, mark := self._mark(data), {}, frozenset(), None)
        board = ours.board or None
        known = [record for record in self._found.records + kit_calib.stand_ins(self._found, kit_calib.sid_of(self.folder.name), board)
                 if kit_calib.is_of_the_kit(record, self._kit) and record.is_for(board)]
        newer = next((one for one in kit_calib.originals(known) if mark and one.had_seen(ours)), None)
        if newer is not None:                                # our folder says nothing, and another's says that this one is old
            self._newest = kit_calib.Choice(newer, self._verdict(newer))
            self._lies = {}
            for kind in kit_calib.RECORDS:
                self._store_module.remember(str(self._path(kind)), None)
            self._unasked, mark = set(), ""
        self._kept = (mark,)
        return bool(self._unasked)

    def _verdict(self, record) -> str:
        """``ok``, ``contract_changed`` or ``unfit``: today's store over the bytes that will be used, then the gates."""
        if (record.kind, record.raw) not in self._judged:
            self._judged[record.kind, record.raw] = self._judge(record)
        return self._judged[record.kind, record.raw]

    def _judge(self, record) -> str:
        judge = self._store_module.camera_only_of if record.kind == "camera_only" else self._store_module.arm_check_of
        try:
            got = judge(record.data, self._profile, self._size)
            why = why_not(record.kind, got.data, self._arm_key(self._profile)) if got.status in ("ok", "other_arm") else got.status
        except Exception as error:   # noqa: BLE001 - whatever a file holds: no product wrote one that cannot be judged
            why = f"it cannot be judged ({type(error).__name__}: {error})"[:300]
        if why in ("", "contract_changed"):
            return why or "ok"
        _LOGGER.warning(f"the {record.kind} of {record.folder} is not used: {why}")
        return "unfit"

    def _seen(self, was, found) -> tuple:
        """Every record this account has seen, in the order it first saw them. What it measured itself since its last start
        goes in first: everything else that is new was made after that session had ended. Then what is known by a copy alone,
        which is older than what lies there itself, and last the newest. What stands before one of an account's own it had seen
        when it made that; what stands behind says nothing, for it can be hearsay (``Record.lost``) of long ago."""
        known = list(kit_calib.originals(found.records + self._standing))[::-1]
        stands = {record.fingerprint for record in known}
        there = [*(record for record in found.records if record.copy_of is not None and record.fingerprint not in stands), *known]
        new = sorted((record for record in there if record.fingerprint not in was.seen),
                     key=lambda record: record.folder != self.folder.name)
        marks = [*(mark for of_it in found.ruins.values() for mark in of_it), *(record.fingerprint for record in new)]
        seen = list(dict.fromkeys([*was.seen, *marks]))
        lies_there = {*(record.fingerprint for record in there), *marks}
        forgotten = set([mark for mark in seen if mark not in lies_there][:-GONE_MAX])
        return tuple(mark for mark in seen if mark not in forgotten)

    def _list(self, found, was, aside: list):
        """``seen.json`` as this start leaves it."""
        winner, mine = self._newest.record, [record for record in found.records if record.folder == self.folder.name]
        here = [record.fingerprint for record in mine if record.copy_of is None]                # what was measured stays that
        copies = {} if winner is None or self._newest.verdict in ("unfit", "behind") or winner.fingerprint in here else {
            winner.fingerprint: winner.folder}
        if not copies.items() <= was.copies.items():
            copies |= {record.fingerprint: record.copy_of for record in mine if record.copy_of is not None}
        else:
            copies = was.copies
        seen = self._seen(was, found)
        dates = was.dates | {record.fingerprint: (record.created_utc, record.copy_of or record.folder, record.board)
                             for record in found.records if record.created_utc and kit_calib.is_of_the_kit(record, self._kit)}
        return kit_calib.List(
            seen, None if winner is None else {"fingerprint": winner.fingerprint, "folder": winner.folder},
            self._reason(found, was, aside), copies, tuple(found.unread),
            tuple(name for name, why in found.unread.items() if why == kit_calib.LATE),
            {record.fingerprint: tuple(sorted(record.blind)) for record in mine if record.blind and record.copy_of is None},
            {mark: dates[mark] for mark in seen if mark in dates}, winner is not None and self._newest.proven,
            self._others(found, was, {mark: place for place, mark in enumerate(seen)}))

    def _others(self, found, was, places: dict) -> tuple:
        """What was the newest of each arm but this one, for the day it is back: what the list had of them, and what its last start
        took, if that was another one's."""
        others = [its | {"over": [was.seen[place] for place in its["over"]]} for its in was.others]
        if was.holds is not None:
            mark = was.holds["fingerprint"]
            others.append(was.holds | {"board": was.board_of(mark), "code": was.code, "over": [
                one for one, place in kit_calib.around(found, was, mark).items() if place < 0]})
        winner = self._newest.record
        this = self._board if winner is None else winner.board
        return tuple(its | {"over": [places[mark] for mark in its["over"] if mark in places]}
                     for its in others if its["board"] != this)[-kit_calib.OTHERS_MAX:]

    # ── the files ──────────────────────────────────────────────────────────

    def _take(self, found, was) -> None:
        """Make the newest the one record of this folder, or none: what is older than it is not in force any more, whether or not
        this start can bring it in, and whether or not anybody can use it.

        First it is brought in beside everything, and the list says what is there and which of it are copies. Then goes what is
        older: this account's own under another name, a copy for good. Then the newest takes its place, over a copy with one
        rename. The next start comes to the same from every point in between, and from where a step could not be done; the
        store is told what counts meanwhile. One of our own that nobody can use stays where it is: it is what tells every
        account that there is something newer, until somebody measures.

        What this account measured with another arm is neither older nor newer: it gets a name of its own where the winner needs
        the place, is found by it at every start, and is in force again when its arm is back."""
        from physical_ai_server.utils import platform_compat

        (winner, verdict, _), own = self._newest, [record for record in found.records if record.folder == self.folder.name]
        mine = {record.kind: record for record in own if not record.waits}
        there = winner is not None and _is_there(winner, mine)
        # Only lists know of it: what lies here stays for the day when it can be read, and counts for nothing until then. So does
        # all there is when none of it is for this arm.
        stays = verdict == "other_arm" or winner is not None and bool(winner.lost)

        def another_arm_s(record) -> bool:
            return winner is not None and record.board != winner.board

        def word_for(record) -> str:
            if record is not None and another_arm_s(record):
                return "arm"
            return "rejected" if record is None or self._verdict(record) == "unfit" else "superseded"
        # what lies in a place and has to go: the word of its new name, "" for a copy, which has an original
        goes = {kind: "" if kind in mine and mine[kind].copy_of else word_for(mine.get(kind))
                for kind in kit_calib.RECORDS if not stays and os.path.lexists(self._path(kind)) and not (
                    there and winner.kind == kind)}
        losers = [record for record in own if record.waits and record is not winner and not stays and not another_arm_s(record)]
        self._now = self._list(found, was, [word for word in [*goes.values(), *map(word_for, losers)] if word])
        usable = verdict in ("ok", "contract_changed")
        comes, staged = usable and not there, None
        if comes and winner in own:
            staged = self.calibration / winner.waits         # one rename finishes what the store began
        elif comes:
            staged = self.folder / INCOMING / kit_calib.RECORDS[winner.kind]
            comes = self._tried("bring in the new calibration", self._stage, staged, winner.raw)
        if self._now != was:
            if self._tried("write down what was seen", self._store_module._atomic_write_json,
                           str(self.calibration / kit_calib.SEEN), {"v": 1, **self._now._asdict()}):
                self._tried("delete an old note", platform_compat.unlink_with_retry, self.calibration / kit_calib.NO_LIST)
            else:
                self._note_no_list()
                comes = comes and winner in own              # else a copy nobody could tell from ours
        for kind, word in goes.items():
            if word:
                gone = self._tried(f"set the {kind} aside", self._set_aside, mine.get(kind), self._path(kind), kind, word)
                comes = comes and (gone or kind != winner.kind)              # a measurement is never overwritten
            elif not (comes and kind == winner.kind):
                self._tried(f"delete the copy of an old {kind}", platform_compat.unlink_with_retry, self._path(kind))
        for record in losers:
            self._tried(f"set {record.waits} aside", self._set_aside, record, self.calibration / record.waits, record.kind,
                        word_for(record))
        if comes:
            there = self._tried("put the new calibration in its place", platform_compat.replace_with_retry, staged,
                                self._path(winner.kind))
            self._store_module._fsync_dir(str(self.calibration))
        self._lies = {winner.kind: winner.data} if there and usable else {}
        for kind in kit_calib.RECORDS:
            self._store_module.remember(str(self._path(kind)), self._lies.get(kind))
        self._sweep({record.waits for record in own if record.waits})

    def _sweep(self, kept: set) -> None:
        """What else the store began to write and never finished, and what belongs to a step that has failed, its note last."""
        from physical_ai_server.utils import platform_compat

        try:
            names = os.listdir(self.calibration)
        except OSError:
            return
        for name in names:
            path = self.calibration / name
            if kit_calib.UNPLACED.fullmatch(name) and name not in kept:
                self._tried(f"delete {name}", platform_compat.unlink_with_retry, path)
        for name in names:
            if (void := kit_calib.VOID.fullmatch(name)) and not os.path.lexists(self.calibration / void[1]):
                self._tried(f"delete {name}", platform_compat.unlink_with_retry, self.calibration / name)

    def _path(self, kind: str) -> Path:
        return self.calibration / kit_calib.RECORDS[kind]

    def _tried(self, what: str, action, *given):
        """What ``action`` returns, or True; ``None``: it could not be done."""
        try:
            return action(*given) or True
        except OSError as error:
            _LOGGER.error(f"could not {what} ({_named(error)})")
            return None

    def _stage(self, path: Path, raw: bytes) -> None:
        """The bytes that were judged, on the disk before anything points to them."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self.calibration.mkdir(exist_ok=True)
        with open(path, "wb") as file:
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())

    def _set_aside(self, record, path: Path, kind: str, word: str) -> Path:
        """Under a name of its content. A name that is there is the same bytes: nothing is ever put over it, for what lies in the
        place by now can be another start's. What the look did not read (it is too long, or others may write in it) gets a name
        nobody has."""
        from physical_ai_server.utils import platform_compat

        name = secrets.token_hex(8) if record is None or record.raw is None else hashlib.sha256(record.raw).hexdigest()[:16]
        target = Path(self._store_module.kept_name(str(self._path(kind)), record.raw)) if word == "arm" else (
            self.calibration / f"{kind}.{word}-{name}.json")
        if os.path.lexists(target):
            platform_compat.unlink_with_retry(path)
        else:
            platform_compat.replace_with_retry(path, target)
        _LOGGER.warning(f"this account's {kind} was set aside as {target.name}")
        return target

    def _note_no_list(self) -> None:
        """This start could write no list, so what is measured now must not pass for older than what lies there."""
        try:
            self.calibration.mkdir(parents=True, exist_ok=True)
            with open(self.calibration / kit_calib.NO_LIST, "x", encoding="ascii"):
                pass
        except FileExistsError:
            pass
        except OSError as error:
            _LOGGER.error(f"nor can it be noted that no list was written ({_named(error)})")

    # ── what is said ───────────────────────────────────────────────────────

    def _reason(self, found, was, aside: list) -> str:
        """Why this one, in one word, which stays as long as the same one holds."""
        winner, verdict, _ = self._newest
        held = was.of_arm(self._board)                       # of another arm it says nothing about this one's
        code = held["code"] if held else "" if was.holds else was.code
        gone = kit_calib.is_gone(found, held)
        if verdict == "other_arm":
            return verdict
        if winner is None:
            return "gone" if gone or held is None and code == "gone" else "none"
        if verdict != "ok":
            return verdict
        before = held["fingerprint"] if held else None
        if winner.fingerprint == before and code in kit_calib.STANDING:
            return code
        if gone and before in was.seen and winner.fingerprint in was.seen[:was.seen.index(before)]:
            return "older"                                   # this one had lost to it
        if winner.folder == self.folder.name:
            return "own"
        return "replaced" if "superseded" in aside else "adopted"

    def word(self, changed: bool = False, unread=()) -> dict:
        """What the station is told: what the node finds in this folder now, and why that one."""
        (data, status), (newest, verdict, proven) = self._in_force(), self._newest
        mark, said = self._mark(data), {"present": data is not None, "kind": None, "created_utc": None, "folder": None, "proven": True}
        if data is not None:
            said |= {"kind": "camera_only" if self._store_module.is_camera_only(data) else "arm_check",
                     "created_utc": data["created_utc"], "folder": self.folder.name, "code": "own"}          # measured since
            if self._kept == (mark,):
                said |= {"folder": None, "code": "kept"}
            elif newest is not None and mark == newest.fingerprint:
                said |= {"folder": newest.folder, "code": self._now.code, "proven": proven}
        elif newest is not None:                             # and it is not in force
            said |= {"kind": newest.kind, "created_utc": newest.created_utc or None, "folder": newest.folder,
                     "code": "missing" if verdict == "ok" else self._now.code or verdict}
        else:
            said["code"] = "shut" if self._kept == ("",) else self._now.code or "none"
        # What the node has is another arm's, or this one came after the choice: a new start takes this arm's, if there is one.
        chosen_for = self._board or (newest.board if newest is not None else None)
        if data is None and said["code"] != "shut" and (status == "other_arm" or (
                verdict != "none" and self._store_module.board() not in (None, chosen_for))):
            said = dict.fromkeys(said) | {"present": False, "code": "arm_changed", "proven": True}
        self._store_module.none_because(WHY_NONE.get(said["code"], "none"))
        self._said = said
        return said | {"changed": changed or not said["proven"] or said["code"] not in (*kit_calib.STANDING, "none", "gone", "kept", "shut"),
                       "unread": list(unread)}

    @staticmethod
    def _mark(data) -> str:
        return kit_calib.fingerprint(data) if data is not None else ""

    def _in_force(self) -> tuple:
        """What the node works with, or None, and the store's word for it: today's store over what counts in the two places."""
        store = self._store_module
        try:
            got = store.baseline_of(store.arm_check_of(self._lies.get("arm_check"), self._profile, self._size),
                                    store.camera_only_of(self._lies.get("camera_only"), self._profile, self._size))
        except Exception as error:   # noqa: BLE001 - whatever it is, it is no calibration
            _LOGGER.error(f"what lies in this account's folder cannot be judged ({type(error).__name__})")
            return None, "none"
        return got.data if got.status == "ok" else None, got.status

    def watch(self, control) -> None:
        """Tell the station when this account measured: the store counts its writes. The files are read once it has been quiet:
        a skip and an arm check are two steps, and between them neither holds. What gave no answer at the start is asked again."""
        told = last = self._store_module.version()
        while True:
            time.sleep(WATCH_S)
            if self._unasked:
                self._ask()
            now, before = self._store_module.version(), last
            last = now
            if now != told and now == before:
                # the store knows what it wrote, also while another program has the file
                self._lies = {"arm_check": self._store.read(self._profile).data,
                              "camera_only": self._store.read_camera_only(self._profile).data}
                told, said, word = now, self._said, self.word()
                if self._said != said:
                    control.send("arm_check", **word)


def _is_there(record, mine: dict) -> bool:
    """This account's folder holds the very same one already, measured here or copied."""
    return record.kind in mine and mine[record.kind].fingerprint == record.fingerprint


def _named(error: OSError) -> str:
    return f"{type(error).__name__} {getattr(error, 'winerror', None) or error.errno}"


# ── is it fit to be used ─────────────────────────────────────────────────────────────────────────────────────

def why_not(kind: str, data: dict, arm: str) -> str:
    """``""`` for a record the product can have written, else what is wrong with it."""
    from physical_ai_server.workflow.autocal import arm_check, store

    if store.is_camera_only(data) is not (kind == "camera_only"):
        return "it is of the other kind"
    if wrong := _misshapen(data, SHAPES[kind]) or store.BOARD_KEY in data and _misshapen(data[store.BOARD_KEY], BOARD, ".board"):
        return f"no product writes {wrong}"
    failed = arm_check.failed_readings(_readings(kind, data, arm))
    return "outside the gates: " + arm_check.readings_text(failed) if failed else ""


def _misshapen(value, shape, where: str = "") -> str:
    """Where ``value`` is not of ``shape``; ``""`` when it is. Every number is finite."""
    if isinstance(shape, tuple):
        return "" if any(not _misshapen(value, one, where) for one in shape) else where
    if shape is None:
        return "" if value is None else where
    if isinstance(shape, re.Pattern):
        return "" if isinstance(value, str) and shape.fullmatch(value) else where
    if isinstance(shape, set):
        return "" if isinstance(value, list) and all(type(one) in shape for one in value) else where
    if isinstance(shape, dict):
        if not isinstance(value, dict) or not set(shape) <= set(value):
            return where or "a record without all its keys"
        return next(filter(None, (_misshapen(value[key], shape[key], f"{where}.{key}") if key in shape
                                  else _deep(value[key], f"{where}.{key}") for key in value)), "")
    if isinstance(shape, list):
        if not isinstance(value, list) or len(value) != len(shape):
            return where
        return next(filter(None, (_misshapen(one, kind, where) for one, kind in zip(value, shape))), "")
    return "" if type(value) is shape and (shape is not float or math.isfinite(value)) else where


def _deep(value, where: str, left: int = 8) -> str:
    """Of a key this version does not know only that it cannot end a reader, which has less room than we have here."""
    inside = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return where if not left else next(filter(None, (_deep(one, where, left - 1) for one in inside)), "")


def _readings(kind: str, data: dict, arm: str) -> list:
    """``[(name, value, lo, hi)]`` as ``arm_check.gate_readings`` has them: what the gates that let this record be written
    compared, computed again from the record alone; and that the parts of it belong to one measurement."""
    import numpy as np
    from physical_ai_server.workflow import scene_fixture
    from physical_ai_server.workflow.autocal import arm_check, camera_model, camera_only, chain, mat_check

    base = chain.BASE_AXIS_X[arm]
    rotation, translation, lens = arm_check.camera_of_record(data, arm)
    mat = mat_check.w_from_m(base, data["mat_pose"])
    corners = np.asarray(data["fixture_xy_mat"]) @ mat[:2, :2].T + mat[:2, 3]
    tower = scene_fixture.tower_pose_fit(corners, base)
    place = mat_check.camera_centre(rotation, translation)
    stands = corners.mean(axis=0) - np.mean(scene_fixture.fixture_corners_w(base), axis=0)[:2]
    readings = [("lens_w", float(np.abs(place - data["lens_w"]).max()), 0.0, ROUNDING),
                ("tower_pose", float(np.abs(np.subtract(tower, (*data["tower_pose"], data["tower_fit_rms_m"]))).max()), 0.0,
                 ROUNDING),
                # Where these tags put the tower the guard takes for its place. A wrong one is taken off the distance it keeps, so
                # it may be off by no more than that; a real kit's is by a fifth of it.
                ("tower_place", float(np.linalg.norm(stands)), 0.0, scene_fixture.TOWER_RESIDUAL_SERVER_M[arm]),
                ("tower_turn", abs(tower[0]), 0.0, arm_check.MAT_YAW_MAX_RAD)]
    field = float(camera_model.valid_theta(*lens[4:]))
    if kind == "arm_check":
        p = np.zeros(arm_check.N_PARAMS)
        p[:6], p[arm_check.S_D], p[arm_check.S_TILT] = lens, data["joint_offsets_rad"], data["axis_tilts_rad"]
        nominal = arm_check.mount_nominal(arm)                # the record has the mount itself, the gate its deviation
        p[arm_check.S_MOUNT_R] = chain.rvec_of(nominal[:3, :3].T @ chain.rodrigues(np.asarray(data["mount"]["rvec"])))
        p[arm_check.S_MOUNT_T] = nominal[:3, :3].T @ (np.asarray(data["mount"]["t"]) - nominal[:3, 3])
        p[arm_check.I_TA], p[arm_check.I_TB] = data["tilt"]
        p[arm_check.I_DX], p[arm_check.I_DY], p[arm_check.I_DPSI] = data["mat_pose"]
        p[arm_check.I_SCALE] = data["print_scale"]
        solved = types.SimpleNamespace(camera=lambda _: (rotation, translation, lens), base_axis_x=base)
        _, along, across, axis = arm_check.lens_reading(solved, p, tower[:3])
        held = p[[arm_check.I_D1, arm_check.I_D5, arm_check.I_J2B]]          # no arm check solves for these
        return readings + [("held", float(np.abs(held).max()), 0.0, 0.0),
                           ("droop", float(min(data["droop_envelope_rad"])), 0.0, math.inf)] + arm_check.gate_readings({
                               "p": p, "arm_key": arm, "rms_px": data["quality"]["rms_px"],
                               "holdout_rms_px": data["quality"]["holdout_rms_px"], "valid_theta": field, "tower_pose": tower,
                               "lens_along_m": along, "lens_across_m": across, "axis_rad": axis})
    if data["lens_source"] not in camera_only.LENS_SOURCES:
        return [("lens_source", None, 0.0, 0.0)]
    # The hand-held step judged its lens by the strict band; one that came from an arm check, by way of another skip or not, was
    # judged by that one's.
    readings += (arm_check.lens_band_readings(*lens) if data["lens_source"] == "handheld"
                 else arm_check.arm_check_lens_readings(arm, *lens[:5]))
    spec = scene_fixture.ARMS[arm]
    middle = np.array([(spec["zone_inner_m"] + spec["zone_outer_m"]) / 2, 0.0])
    shift = float(np.linalg.norm(mat[:2, :2] @ middle + mat[:2, 3] - (base, 0.0) - middle))
    along, across = mat_check.lens_against_tower(place, (0.0, 0.0), base, (0.0, 0.0, 0.0))
    seen_from = np.eye(4)
    seen_from[:3, :3] = rotation.T
    return readings + [
        ("lens_field", field, camera_model.LENS_FIELD_MIN_RAD, math.inf),
        ("print_scale", data["print_scale"], 1.0, 1.0), ("tilt", max(map(abs, data["tilt"])), 0.0, 0.0),
        ("rms", data["quality"]["rms_px"], 0.0, mat_check.RMS_MAX_PX),
        ("fixture_fit", tower[3], 0.0, scene_fixture.TOWER_FIT_MAX_M),
        ("mat_shift", shift, 0.0, mat_check.MAT_MISPLACED_M),
        ("mat_turn", abs(data["mat_pose"][2]), 0.0, math.radians(mat_check.MAT_MISPLACED_DEG)),
        ("lens_across", across, 0.0, scene_fixture.LENS_FOLLOW_MAX_M), ("lens_along", along, 0.0, arm_check.LENS_AXIAL_MAX_M),
        ("axis", camera_only.axis_angle(seen_from), 0.0, arm_check.AXIS_MAX_RAD)]
