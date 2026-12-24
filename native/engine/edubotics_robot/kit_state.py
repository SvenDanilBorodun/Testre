# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Which stored calibration this start takes (spec C, C4-11; Appendix 4 B6, owner R17, OQ-C4).

The arm model, the tower guard and the arrival trim act on the calibration that lies in this account's folder, and one arm
is measured by whoever sits at it. So before the node is imported ``admit_arm_check`` puts the newest one there that any
account of the PC measured and that is fit to be used: an arm check or, since a skip acts for the whole kit, the record a
skip leaves. Which one is the newest is ``edubotics_proc.kit_calib``'s to say, and it asks no clock.

**What is judged is what is used.** Another account's file is read once; its bytes go into a file under ``incoming/``, today's
own ``Store`` answers over them there, and from there they go into their place. What the store lets through and no
product can have written (a text for a number, a NaN, a lens no gate would have passed) is refused here, by the gates that
judged the measurement: ``arm_check.gate_readings`` over what the record says. No bound is written down in this file.

**Afterwards one record lies in the folder, or none.** The other kind never stays beside it: the store would answer an old
arm check before a newer skip. What this account measured itself is set aside, never deleted, under a name made of its
content; a copy is deleted, for its original is somebody else's. The order of the steps is what a power switch in the middle
needs: a copy that is no longer meant goes first, then ``seen.json`` says what will lie there, then this account's own go
aside, then the new one takes the place. The next start comes to the same record from every point in between.

**A measurement counts from the moment it is written whole.** The store writes a file beside its place and renames it, and
Windows lets nobody rename over a file that another program has: a session can end between the two. ``kit_calib.survey``
counts such a file like one in its place, for every account and by the same order, and the next start of its own account
finishes what the store began.

A record of another contract is no candidate beside a valid one. Where there is no valid one it is put in place all the same:
the node then says that the calibration belongs to another version, and not that there never was one.

Nothing here refuses a program, moves the arm or stops a start. What cannot be read or written is said (``word``), and what
lies in the folder then holds. The station has the sentences (``edubotics_station.texts_de``).
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import threading
import time
import types

from edubotics_proc import kit_calib
from edubotics_runtime.logger import Logger

INCOMING = "incoming"
HELD_S = 3.0                                 # a scanner that has one of our own files; all waits of a start together
GONE_MAX = 200                               # how many records that lie nowhere any more an account remembers
WATCH_S = 1.0                                # how soon the page hears of a calibration that was just measured
ROUNDING = 1e-9                              # what is computed again from a record differs by less than 1e-15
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


def admit_arm_check(control) -> None:
    """Choose, put it in its place, and tell the station what holds: now, and again when this account measures."""
    folder = Path(os.environ["EDUBOTICS_CALIB_DIR"])
    if kit_calib.folder_verdict(folder) == "name":           # a developer's own folder
        _LOGGER.info(f"{folder.name} is no account's calibration folder: nothing is chosen")
        return
    account = Account(folder, os.environ["EDUBOTICS_ROBOT_TYPE"])
    control.send("arm_check", **account.choose())
    threading.Thread(target=account.watch, args=(control,), daemon=True, name="edubotics-calibration").start()


class Account:
    """This account's calibration folder, under a kit's ``calib``."""

    def __init__(self, folder: Path, robot_type: str) -> None:
        from physical_ai_server import robot_profiles
        from physical_ai_server.workflow import scene_fixture
        from physical_ai_server.workflow.autocal import store

        self.folder, self.calibration = Path(folder), Path(folder) / kit_calib.CALIBRATION
        self._store_module, self._contract = store, scene_fixture
        self._store = store.Store(str(folder))
        self._profile = robot_profiles.resolve(robot_type).profile_id
        self._size = (int(scene_fixture.CAPTURE["width"]), int(scene_fixture.CAPTURE["height"]))
        self._holds: dict | None = None      # as in seen.json
        self._code = ""
        self._whose: dict = {}               # {fingerprint: folder} of what is not this account's own measurement
        self._said: dict = {}

    # ── the choice ─────────────────────────────────────────────────────────

    def choose(self) -> dict:
        """What the station is told: ``word``."""
        try:
            found = kit_calib.survey(self.folder.parent, self.folder.name)
        except OSError as error:
            _LOGGER.error(f"the calibration folders cannot be read ({_named(error)}): what lies in this account's stays")
            return self.word(unread=[self.folder.name]) | {"folder": None}
        if self.folder.name in found.unread:
            _LOGGER.error(f"this account's own calibration folder cannot be read ({found.unread[self.folder.name]}): what lies there "
                          "stays")
            return self.word(unread=found.unread) | {"folder": None}
        was = found.lists[self.folder.name]
        self._holds, self._code = was.holds, was.code
        self._whose = {was.holds["fingerprint"]: was.holds["folder"]} if was.holds else {}
        mine = {record.kind: record for record in found.records if record.folder == self.folder.name and not record.waits}
        records, refused = found.records + self._stand_in(mine, was, found.unread), []
        shutil.rmtree(self.folder / INCOMING, ignore_errors=True)            # of a start that was cut off

        @functools.cache
        def verdict_of(folder: str, kind: str, waits: str) -> str:
            record = next(record for record in records if (record.folder, record.kind, record.waits) == (folder, kind, waits))
            verdict = self._verdict(record, mine)
            if verdict == "none":
                refused.append(folder)
            elif verdict == "later":
                found.unread.setdefault(folder, "it could not be judged now")
            return verdict

        def judge(record) -> str:
            return verdict_of(record.folder, record.kind, record.waits)
        winner, verdict = kit_calib.select(records, judge)
        from physical_ai_server.utils import platform_compat

        with platform_compat.patience(HELD_S):
            waiting = [record for record in found.records if record.folder == self.folder.name and record.waits]
            aside = self._take(winner, mine, waiting, judge, self._seen(was, found), was)
        shutil.rmtree(self.folder / INCOMING, ignore_errors=True)
        if found.unread:
            _LOGGER.warning("it was chosen without the calibrations of these folders, which could not be read: "
                            + ", ".join(f"{name} ({why})" for name, why in found.unread.items()))
        changed = bool(aside) or (winner and winner.fingerprint) != (was.holds and was.holds["fingerprint"])
        return self.word(winner if verdict == "contract_changed" else None, changed, found.unread,
                         sorted(set(refused) - {self.folder.name}))

    def _stand_in(self, mine: dict, was, unread: dict) -> list:
        """Our copy, for its original that is there and cannot be read just now: it won over everything we had seen."""
        if was.holds is None or was.holds["folder"] not in unread:
            return []
        return [record._replace(folder=was.holds["folder"], copy_of=None, stands_in=True, blind=frozenset(was.unread),
                                seen={**dict.fromkeys(record.seen, -1), record.fingerprint: 0})
                for record in mine.values() if record.copy_of is not None]

    def _verdict(self, record, mine: dict) -> str:
        """``ok``, ``contract_changed`` or ``none``: today's store over the file that will be used, then the gates. ``later``: a
        full disk or a held file kept it from being judged, which says nothing about the record."""
        store, keys = self._store, {"arm_check": self._store_module.REQUIRED_KEYS,
                                    "camera_only": self._store_module.CAMERA_ONLY_REQUIRED_KEYS}[record.kind]
        if set(keys) <= set(record.data) and record.data["contract_hash"] != self._contract.contract_hash():
            return "contract_changed"                        # hundreds after an update of the app: none is written down
        path = self._path(record.kind)
        try:
            if not _is_there(record, mine):
                store = self._store_module.Store(str(self.folder / INCOMING))
                path = self.folder / INCOMING / kit_calib.CALIBRATION / kit_calib.RECORDS[record.kind]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(record.raw)
            read = store.read_camera_only if record.kind == "camera_only" else store.read
            got = read(self._profile, self._size)
            if got.status == "none":                         # the store says so of a file it could not open as well
                path.read_bytes()
            why = why_not(record.kind, got.data, self._contract.arm_key(self._profile)) if got.status == "ok" else got.status
        except OSError as error:
            _LOGGER.error(f"the {record.kind} of {record.folder} could not be judged now ({_named(error)})")
            return "later"
        except Exception as error:   # noqa: BLE001 - whatever a file holds: no product wrote one that cannot be judged
            why = f"it cannot be judged ({type(error).__name__}: {error})"[:300]
        if why in ("", "contract_changed"):
            return why or "ok"
        _LOGGER.warning(f"the {record.kind} of {record.folder} is not used: {why}")
        return "none"

    def _seen(self, was, found) -> kit_calib.List:
        """Every record this account has seen, in the order it first saw them. What it measured itself since its last start
        goes in first: everything else that is new was made after that session had ended."""
        there = [*reversed(list(kit_calib.originals(found.records))),
                 *(record for record in found.records if record.copy_of is not None)]
        new = sorted((record for record in there if record.fingerprint not in was.seen),
                     key=lambda record: record.folder != self.folder.name)
        seen = [*was.seen, *dict.fromkeys(record.fingerprint for record in new)]
        lies_there = {record.fingerprint for record in there}
        forgotten = set([mark for mark in seen if mark not in lies_there][:-GONE_MAX])
        return was._replace(seen=tuple(mark for mark in seen if mark not in forgotten), unread=tuple(found.unread), blind={
            record.fingerprint: tuple(sorted(record.blind)) for record in there
            if record.folder == self.folder.name and record.blind and record.copy_of is None})

    # ── the files ──────────────────────────────────────────────────────────

    def _take(self, winner, mine: dict, waiting: list, judge, now, was) -> list:
        """Make ``winner`` the one record of this folder; the words under which others were set aside. The module's text says why
        in this order."""
        from physical_ai_server.utils import platform_compat

        keep = winner.kind if winner is not None and _is_there(winner, mine) else None
        for kind, record in mine.items():
            if kind != keep and record.copy_of is not None:
                self._tried(f"delete the old copy of {record.copy_of}", platform_compat.unlink_with_retry, self._path(kind))
        aside = [(self._path(kind), kind, "rejected" if kind not in mine or mine[kind].data is None or judge(mine[kind]) == "none"
                  else "superseded") for kind in kit_calib.RECORDS
                 if kind != keep and os.path.lexists(self._path(kind)) and not (kind in mine and mine[kind].copy_of)]
        aside += [(self.calibration / record.waits, record.kind, "rejected" if judge(record) == "none" else "superseded")
                  for record in waiting if record is not winner and judge(record) != "later"]
        holds = None if winner is None else {"fingerprint": winner.fingerprint, "folder": winner.folder}
        self._code = self._why(winner, [word for *_, word in aside], was)
        if winner is None or keep is not None:
            staged = None
        elif winner in waiting:
            staged = self.calibration / winner.waits         # one rename finishes what the store began
        else:
            staged = self.folder / INCOMING / kit_calib.CALIBRATION / kit_calib.RECORDS[winner.kind]
            if not self._tried("bring in the new calibration", self._stage, staged, winner.raw):
                staged = None
        now = now._replace(holds=holds, code=self._code)
        if now != was and not self._tried("write down what was seen", self._store_module._atomic_write_json,
                                          str(self.calibration / kit_calib.SEEN), {"v": 1, **now._asdict()}) \
                and winner not in waiting:
            staged = None                                    # a copy nobody could tell from a measurement of our own
        self._holds = holds
        self._whose |= {holds["fingerprint"]: holds["folder"]} if holds else {}
        for path, kind, word in aside:
            self._tried(f"set the {kind} aside", self._set_aside, path, kind, word)
        if staged is not None and not os.path.lexists(self._path(winner.kind)):
            self._tried("put the new calibration in its place", platform_compat.replace_with_retry, staged, self._path(winner.kind))
            self._store_module._fsync_dir(str(self.calibration))
        with contextlib.suppress(FileNotFoundError):         # what else the store began to write and never finished
            for name in os.listdir(self.calibration):
                if kit_calib.UNPLACED.fullmatch(name) and name not in {record.waits for record in waiting}:
                    self._tried(f"delete {name}", platform_compat.unlink_with_retry, self.calibration / name)
        return aside

    def _path(self, kind: str) -> Path:
        return self.calibration / kit_calib.RECORDS[kind]

    def _tried(self, what: str, action, *given) -> bool:
        try:
            action(*given)
            return True
        except OSError as error:
            _LOGGER.error(f"could not {what} ({_named(error)})")
            return False

    def _stage(self, path: Path, raw: bytes) -> None:
        """The bytes that were judged, on the disk before anything points to them."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self.calibration.mkdir(exist_ok=True)
        with open(path, "wb") as file:
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())

    def _set_aside(self, path: Path, kind: str, word: str) -> None:
        """Under a name of its content: the same bytes twice are one file, and nothing else is ever in its way."""
        from physical_ai_server.utils import platform_compat

        with open(path, "rb") as file:
            raw = file.read(kit_calib.FILE_MAX + 1)
        name = hashlib.sha256(raw).hexdigest()[:16] if len(raw) <= kit_calib.FILE_MAX else secrets.token_hex(8)
        platform_compat.replace_with_retry(path, self.calibration / f"{kind}.{word}-{name}.json")
        _LOGGER.warning(f"this account's {kind} was set aside as {kind}.{word}-{name}.json")

    # ── what is said ───────────────────────────────────────────────────────

    def _why(self, winner, aside: list, was) -> str:
        """Why this one holds, in one word; it stays as long as the same one holds."""
        before = was.holds["fingerprint"] if was.holds else None
        if winner is None:
            return "rejected" if "rejected" in aside else "gone" if before else was.code
        if winner.fingerprint == before and not aside and was.code:
            return was.code
        if before in was.seen and winner.fingerprint in was.seen[:was.seen.index(before)]:
            return "older"                                   # the one that held is gone, and this one had lost to it
        if winner.folder == self.folder.name:
            return "own"
        return "replaced" if "superseded" in aside else "adopted"

    def word(self, stale=None, changed: bool = False, unread=(), refused=()) -> dict:
        """What the node will find in the folder, read as the node reads it."""
        said = {"present": False, "kind": None, "created_utc": None, "folder": None, "code": self._code or "none"}
        if stale is not None:
            said |= {"kind": stale.kind, "created_utc": stale.created_utc, "folder": stale.folder, "code": "contract_changed"}
        elif (data := self._in_force()) is not None:
            mark = kit_calib.fingerprint(data)
            folder = self._whose.get(mark, self.folder.name)
            said |= {"present": True, "kind": "camera_only" if self._store_module.is_camera_only(data) else "arm_check",
                     "created_utc": data["created_utc"], "folder": folder,
                     "code": self._code if self._holds and mark == self._holds["fingerprint"] else
                     "own" if folder == self.folder.name else "adopted"}
        self._said = said
        return said | {"changed": changed, "unread": list(unread), "refused": list(refused)}

    def _in_force(self):
        try:
            got = self._store.read_baseline(self._profile, self._size)
        except Exception as error:   # noqa: BLE001 - a file that could not be set aside
            _LOGGER.error(f"what lies in this account's folder cannot be read ({type(error).__name__})")
            return None
        return got.data if got.status == "ok" else None

    def watch(self, control) -> None:
        """Tell the station when this account measured: the store counts its writes. The files are read once it has been quiet:
        a skip and an arm check are two steps, and between them neither holds."""
        told = last = self._store_module.version()
        while True:
            time.sleep(WATCH_S)
            now, before = self._store_module.version(), last
            last = now
            if now != told and now == before:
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
    if wrong := _misshapen(data, SHAPES[kind]):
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
    readings = [("lens_w", float(np.abs(place - data["lens_w"]).max()), 0.0, ROUNDING),
                ("tower_pose", float(np.abs(np.subtract(tower, (*data["tower_pose"], data["tower_fit_rms_m"]))).max()), 0.0,
                 ROUNDING)]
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
