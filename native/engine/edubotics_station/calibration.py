# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whose calibration the robot of this PC works with: ``/status.kit.arm_check`` (spec C, C4-11; Appendix 4 B4, B6, owner R17).

The robot tier chooses it (``edubotics_robot.kit_state``) and says which one it took and why (``heard``); that is what the
page shows until something newer is known. Before a tier ran, the station looks itself (``look``), by the same order and
without the gates: they need numpy, which the station does without, so a file no product wrote is found out by the next start.

Nobody but who holds the robot reads the files: Windows lets no program replace a file another one has open, and the account
that has the robot may just be writing down five minutes of its arm's motion.
"""

from __future__ import annotations

from pathlib import Path
import threading
from typing import Optional

from edubotics_proc import kit_calib
from edubotics_runtime.logger import Logger
import edubotics_sources
from edubotics_station import texts_de

NAME_S = 2.0                                 # a domain's account is asked of its server, which may be out of reach
_CONTRACT = edubotics_sources.load(edubotics_sources.SCENE_FIXTURE).contract_hash()
_LOGGER = Logger("edubotics_station")


class Calibration:
    """The last that is known of it, from any thread."""

    def __init__(self, kit_root: Path, sid: str) -> None:
        self._calib, self._sid = Path(kit_root) / "calib", sid
        self._newest: Optional[dict] = None
        self._shown: Optional[dict] = None

    def look(self) -> bool:
        """Whose the next start will take. ``False``: none is there."""
        try:
            found = kit_calib.survey(self._calib)
        except OSError as error:
            _LOGGER.error(f"the calibration folders cannot be read ({type(error).__name__})")
            self._newest = self._shown = None
            return False
        record, verdict = kit_calib.select(found.records, lambda record: "ok" if record.data.get("contract_hash") == _CONTRACT
                                           else "contract_changed")
        mine = [own for folder, own in found.lists.items() if kit_calib.sid_of(folder) == self._sid]
        if record is None:
            code = next((own.code for own in mine if own.holds is None and own.code), "gone" if any(
                own.holds for own in mine) else "none")
            word = {"present": False, "code": code, "unread": list(found.unread)}
        else:
            own = kit_calib.sid_of(record.folder) == self._sid
            code = next((own.code for own in mine if own.holds and own.holds["fingerprint"] == record.fingerprint),
                        "own" if own else "adopted")
            word = {"present": verdict == "ok", "kind": record.kind, "created_utc": record.created_utc, "folder": record.folder,
                    "code": code if verdict == "ok" else verdict, "unread": list(found.unread)}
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
            if refused := word.get("refused"):
                _LOGGER.warning("[WARNUNG] " + texts_de.CALIBRATION_REFUSED_DE.format(names=self._names(refused)))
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
        folder, day = word.get("folder"), word.get("created_utc") or ""
        sid = kit_calib.sid_of(folder) if folder else None
        name = self._name(sid) if sid else None
        message = texts_de.CALIBRATION_DE.get(word["code"], "").format(
            name=_shown(name, sid or ""), day=".".join(reversed(day[:10].split("-"))))
        if unread := word.get("unread"):
            message = f"{message} {texts_de.CALIBRATION_UNREAD_DE.format(names=self._names(unread))}".strip()
        return {"present": word["present"], "kind": word.get("kind"), "created_utc": word.get("created_utc"), "account": name,
                "sid_tail": sid.rpartition("-")[2] if sid and name is None else None, "own": sid == self._sid,
                "code": word["code"], "message": message}

    def _names(self, folders) -> str:
        """Three of them by name; an IT finds the others in the log."""
        sids = [kit_calib.sid_of(folder) for folder in folders[:3]]
        return ", ".join(_shown(self._name(sid), sid) for sid in sids) + (" …" if len(folders) > 3 else "")

    def _name(self, sid: str) -> Optional[str]:
        try:
            return kit_calib.within(NAME_S, lambda: kit_calib.SYSTEM.name_of(sid))
        except OSError:
            return None


def _shown(name: Optional[str], sid: str) -> str:
    return f"„{name}“" if name else texts_de.CALIBRATION_OF_NOBODY_DE.format(tail=sid.rpartition("-")[2])
