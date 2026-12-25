# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whose calibration the robot of this PC works with: ``/status.kit.arm_check`` (spec C, C4-11; Appendix 4 B4, B6, owner R17).

The robot tier chooses it (``edubotics_robot.kit_state``) and says what then lies in the folder and why (``heard``); that is
what the page shows until something newer is known. Before a tier ran, the station looks itself (``look``), by the same order
and without the gates: they need numpy, which the station does without. So it says of another account's only that the next
start will take it if it is fit.

Nobody but who holds the robot reads the files: Windows lets no program replace a file another one has open, and the account
that has the robot may just be writing down five minutes of its arm's motion.
"""

from __future__ import annotations

import datetime
from pathlib import Path
import threading
from typing import Optional

from edubotics_proc import kit_calib
from edubotics_runtime.logger import Logger
import edubotics_sources
from edubotics_station import texts_de

NAME_S = 2.0                                 # a domain's account is asked of its server, which may be out of reach
LOOK_S = 5.0                                 # „Arme verbinden“ and a start wait for it, and it serves the page alone
_FIXTURE = edubotics_sources.load(edubotics_sources.SCENE_FIXTURE)
_CONTRACT = _FIXTURE.contract_hash()
_LOGGER = Logger("edubotics_station")


class Calibration:
    """The last that is known of it, from any thread."""

    def __init__(self, kit_root: Path, sid: str) -> None:
        self._calib, self._sid = Path(kit_root) / "calib", sid
        self._newest: Optional[dict] = None
        self._shown: Optional[dict] = None
        self._found = None                       # the last look at the folders

    def look(self) -> bool:
        """What the next start will find, whichever arm it is. ``False``: none is there."""
        try:
            self._found = kit_calib.survey(self._calib, self._sid, LOOK_S)
        except OSError as error:
            _LOGGER.error(f"the calibration folders cannot be read ({type(error).__name__})")
            self._found = self._newest = self._shown = None
            return False
        return self._choose(self._found, None)

    def board_is(self, number: Optional[str]) -> None:
        """The arm that was looked at after the calibrations were, by its board's number; ``None``: nobody knows it."""
        if number is not None and self._found is not None:
            self._choose(self._found, number)

    def _choose(self, found, board: Optional[str]) -> bool:
        from edubotics_station import robot_env              # which imports this module

        kit = {"fixture_id": _FIXTURE.FIXTURE_ID, "contract_hash": _CONTRACT, "profile_id": robot_env.ROBOT_TYPE}
        record, verdict, proven = kit_calib.select(
            found.records + kit_calib.stand_ins(found, self._sid, board),
            lambda record: "ok" if record.data.get("contract_hash") == _CONTRACT else "contract_changed", kit, board)
        lists = [own for folder, own in found.lists.items() if kit_calib.sid_of(folder) == self._sid]
        mine = [its for own in lists if (its := own.of_arm(board))]
        word = {"unread": [*found.unread, *kit_calib.ruined(found, kit, record)], "proven": proven}
        if record is None:
            gone = any(kit_calib.is_gone(found, its) for its in mine) or any(own.holds is None and own.code == "gone" for own in lists)
            word |= {"present": False, "code": verdict if verdict == "other_arm" else "gone" if gone else "none"}
        else:
            last = next((its["code"] for its in mine if its["fingerprint"] == record.fingerprint), "")
            here = any(kit_calib.sid_of(one.folder) == self._sid and one.fingerprint == record.fingerprint for one in found.records)
            if last == "unfit" and verdict == "ok":
                verdict = "unfit"                            # the gates had their say then
            word |= {"present": verdict == "ok", "kind": record.kind, "created_utc": record.created_utc or None,
                     "folder": record.folder}
            if verdict != "ok":
                word["code"] = verdict
            elif here and last in kit_calib.STANDING:
                word["code"] = last
            else:                                            # a start has still to judge it and to bring it in
                word["code"] = "own" if kit_calib.sid_of(record.folder) == self._sid else "next"
        self._newest = word
        self._show(word)
        return word["present"]

    def heard(self, word: dict) -> None:
        """What the robot tier did, for the page and, once, for the Protokoll. Whoever tells it does not wait for a name."""
        self._newest = word

        def tell() -> None:
            shown = self._show(word)
            if (word.get("changed") or word.get("unread")) and shown["message"]:
                _LOGGER.warning("[WARNUNG] " + shown["message"])
        threading.Thread(target=tell, daemon=True, name="station-calibration").start()

    def said(self) -> Optional[dict]:
        """``None``: nobody has looked yet."""
        return self._shown

    def _show(self, word: dict) -> dict:
        shown = self._as_shown(word)
        if self._newest is word:                 # a name took so long that something newer is known
            self._shown = shown
        return shown

    def _as_shown(self, word: dict) -> dict:
        folder, unread = word.get("folder"), word.get("unread")
        sid = kit_calib.sid_of(folder) if folder else None
        name = self._name(sid) if sid else None
        skip = f" ({texts_de.CALIBRATION_SKIP_DE})" if word.get("kind") == "camera_only" else ""
        message = texts_de.CALIBRATION_DE[word["code"]].format(name=_shown(name, sid or ""), day=_day(word.get("created_utc")) + skip)
        if word["present"] and not word.get("proven", True):
            message = f"{message} {texts_de.CALIBRATION_UNSURE_DE}".strip()
        elif word["code"] == "adopted" and not unread:
            message += " " + texts_de.CALIBRATION_NEWEST_DE
        if word["code"] == "behind":                         # the sentence speaks of that one already
            unread = [name for name in unread if name != folder]
        if unread:
            message = f"{message} {texts_de.CALIBRATION_UNREAD_DE.format(names=self._names(unread))}".strip()
        return {"present": word["present"], "kind": word.get("kind"), "created_utc": word.get("created_utc"), "account": name,
                "sid_tail": sid.rpartition("-")[2] if sid and name is None else None, "own": sid == self._sid,
                "code": word["code"], "message": message}

    def _names(self, folders) -> str:
        """Three accounts by name; an IT finds the others in the log."""
        sids = list(dict.fromkeys(map(kit_calib.sid_of, folders)))
        return ", ".join(_shown(self._name(sid), sid) for sid in sids[:3]) + (" …" if len(sids) > 3 else "")

    def _name(self, sid: str) -> Optional[str]:
        try:
            return kit_calib.within(NAME_S, lambda: kit_calib.SYSTEM.name_of(sid))
        except OSError:
            return None


def _shown(name: Optional[str], sid: str) -> str:
    return f"„{name}“" if name else texts_de.CALIBRATION_OF_NOBODY_DE.format(tail=sid.rpartition("-")[2])


def _day(created_utc: Optional[str]) -> str:
    """„ vom 24.12.2026“, by this PC's calendar; nothing for a record that does not say."""
    try:
        at = datetime.datetime.strptime(created_utc or "", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        return f" vom {at.astimezone():%d.%m.%Y}"
    except (ValueError, OverflowError, OSError):
        return ""
