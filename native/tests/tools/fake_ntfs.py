# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Folders with owners and access lists on a disk that has none (spec C, C4-08a, owner R17).

``Security`` is the seam of ``edubotics_proc.kit_calib`` (``Windows`` is the other side) over real folders: who made one
and what its access list grants is kept beside them, by Windows' rules as far as the kit uses them: a new folder belongs
to the account the descriptor names, takes the inheritable entries of the one above it, and CREATOR OWNER becomes its
owner. ``account`` is whoever acts now, so one test is two accounts. What real Windows does is the two-account probe's
(``test_kit_acl_two_accounts.py``).
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from edubotics_proc import kit_calib  # noqa: E402
from edubotics_proc.kit_calib import Ace, Facts  # noqa: E402

ALIASES = {"BA": kit_calib.ADMINISTRATORS, "SY": kit_calib.LOCAL_SYSTEM, "BU": "S-1-5-32-545", "CO": kit_calib.CREATOR_OWNER,
           "OW": "S-1-3-4", "WD": "S-1-1-0"}
FLAGS = {"OI": 0x01, "CI": 0x02, "NP": 0x04, "IO": 0x08, "ID": 0x10}
A = "S-1-5-21-1111111111-222222222-333333333-1001"
B = "S-1-5-21-1111111111-222222222-333333333-1002"


def link(path, target) -> None:
    """What a standard user can put in a folder's place: a junction, on Windows; elsewhere a symbolic link."""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(path))
    else:
        os.symlink(target, path, target_is_directory=True)


def is_link(path) -> bool:
    return os.path.islink(path) or os.path.isjunction(path)


def parse(sddl: str) -> tuple:
    """``(owner, [Ace] or None, protected)`` of an SDDL text."""
    owner = re.match(r"O:(S-[0-9-]+|[A-Z]{2})", sddl)
    owner = owner and ALIASES.get(owner.group(1), owner.group(1))
    dacl = re.search(r"D:([A-Z]*)((?:\([^)]*\))*)", sddl)
    if dacl is None:
        return owner, None, False
    entries = []
    for text in re.findall(r"\(([^)]*)\)", dacl.group(2)):
        kind, flags, rights, _, _, sid = text.split(";")
        assert kind == "A"
        mask = 0x1F01FF if rights == "FA" else int(rights, 16)
        entries.append(Ace(0, sum(FLAGS[flag] for flag in re.findall("..", flags)), mask, ALIASES.get(sid, sid)))
    return owner, entries, "P" in dacl.group(1)


class Security:
    def __init__(self, account: str = A) -> None:
        self.account = account
        self.facts_of: dict = {}
        self.names = {A: "max", B: "eva"}

    def _key(self, path) -> str:
        return os.path.abspath(path)

    def _inherited(self, path, owner: str) -> list:
        above = Path(self._key(path)).parent
        entries = []
        for ace in self.facts(above).dacl or [] if above.name else []:
            if not ace.flags & FLAGS["CI"]:
                continue
            effective = Ace(ace.kind, FLAGS["ID"], ace.mask, owner if ace.sid == kit_calib.CREATOR_OWNER else ace.sid)
            entries += [effective, ace._replace(flags=ace.flags | FLAGS["IO"] | FLAGS["ID"])]
        return entries

    def facts(self, path) -> Facts:
        if not os.path.lexists(path):
            raise FileNotFoundError(path)
        known = self.facts_of.get(self._key(path))
        return known or Facts(os.path.isdir(path), is_link(path), *self._as_made(path))

    def _as_made(self, path) -> tuple:
        """Owner and list of what a program made without a word to this seam: inside an account's folder nobody else can."""
        above = next((self.facts_of[str(folder)].owner for folder in Path(self._key(path)).parents
                      if str(folder) in self.facts_of), None)
        owner = above if above and above.startswith(("S-1-5-21-", "S-1-12-")) else self.account
        return owner, self._inherited(path, owner)

    @contextlib.contextmanager
    def held(self, path):
        yield self.facts(path)

    def read(self, path, trusted, most: int):
        if not trusted(self.facts(path)) or os.path.getsize(path) > most:
            return None
        return Path(path).read_bytes()

    def name_of(self, sid: str):
        return self.names.get(sid)

    def make_folder(self, path, sddl: str) -> bool:
        try:
            os.mkdir(path)
        except FileExistsError:
            return False
        owner, dacl, _ = parse(sddl)
        owner = owner or self.account
        self.facts_of[self._key(path)] = Facts(True, False, owner, self._inherited(path, owner) if dacl is None else dacl)
        return True

    def make_file(self, path, sddl: str) -> bool:
        if not kit_calib.Posix().make_file(path, sddl):
            return False
        owner, dacl, _ = parse(sddl)
        self.facts_of[self._key(path)] = Facts(False, False, owner or self.account, dacl)
        return True

    def move(self, path, new) -> None:
        kit_calib.Posix().move(path, new)
        for key in [key for key in self.facts_of if key == self._key(path) or key.startswith(self._key(path) + os.sep)]:
            self.facts_of[self._key(new) + key[len(self._key(path)):]] = self.facts_of.pop(key)

    def set_security(self, path, sddl: str) -> None:
        """As Windows: the list is the owner's to set, or whose entry has WRITE_DAC; another owner takes WRITE_OWNER."""
        owner, dacl, _ = parse(sddl)
        facts = self.facts(path)
        mine = {self.account} | ({ALIASES["BU"]} if self.account.startswith("S-1-5-21-") else set())
        may = 0x40000 if facts.owner == self.account else 0
        for ace in facts.dacl or []:
            may |= ace.mask if ace.kind == kit_calib.ALLOWED and ace.sid in mine and not ace.flags & FLAGS["IO"] else 0
        if facts.dacl is not None and not may & 0x40000 or owner not in (None, facts.owner) and not may & 0x80000:
            raise PermissionError(5, "Access is denied", str(path))
        self.facts_of[self._key(path)] = facts._replace(owner=owner or facts.owner, dacl=dacl)

    # what a test does to a folder
    def change(self, path, **facts) -> None:
        self.facts_of[self._key(path)] = self.facts(path)._replace(**facts)

    def grant(self, path, sid: str, mask: int, flags: int = 0) -> None:
        self.change(path, dacl=[*self.facts(path).dacl, Ace(0, flags, mask, sid)])
