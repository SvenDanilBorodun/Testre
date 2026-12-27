# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One calibration folder per Windows account inside the kit root (spec C, C4-08a; Appendix 4 B6, owner R17). The
standard library only.

The arm model and the tower guard act on a stored arm check, and a school PC has many accounts. So each account has its
own folder ``<kit root>\\calib\\<sid>``, which every account may read and nobody but its owner, Administrators and SYSTEM
may change. The per-machine installer makes the three folders above it and the kit's two files, once, elevated:

    python -X utf8 -I -m edubotics_proc.kit_calib --apply-installer-acl <kit root>

What another account of the PC can do, and what not:

* It can make the folder with OUR name first, before we do. Then its owner is not the account its name says
  (``owner_mismatch``); nothing in it is read or written, and we take the next name, ``<sid>.2`` to ``<sid>.9``. With all
  nine taken there is no calibration folder (``Blocked``): a nuisance, said in German, never a wrong arm check.
* It can not put another folder or a junction in the place of ours once it is there: that takes the right to delete ours
  or a child of ``calib``, which only our account and Administrators have. So nothing can change between a verdict and the
  use of the folder but what our own account does. What is asked of one folder is asked of ONE open handle.
* It can loosen the access list of its own folder, as every owner can; so the list is judged at every use, and our own
  folder's is put back.

Our own folder has a list of its own from the moment it is made, and takes nothing from above: a school's image may let a
teachers' group write in every profile, and Python's ``mkdir(mode=0o700)`` hands down entries as well. Judged like one
somebody else made, such a folder would lock a whole class out.

``SYSTEM`` is what the file system is asked: its owner, its access list, whether it is a reparse point. On POSIX, which is
development only, the owner is the user id and the access list the mode.

**Which of the accounts' calibrations is the newest** (C4-11). No clock says it: a school PC's is behind or ahead, a copy and
a backup write what times they like, and the store itself writes a record anew whenever its target flag changes. What says it
is what its account had SEEN. One account has the robot at a time (``owner.lock``), and at each start it writes down the
fingerprints of all records that lie there (``seen.json``, in its own folder, in the order it first saw them). What it
measures afterwards is newer than all of them, and none of them can say that of it: nobody has seen a record that is not
measured yet. So a forger can call his own newer than what is there, as he can measure anew, and never than what comes.
A record counts from the moment the store has written it whole, also while it still waits beside its place (``WAITING``).
A folder that could not be read at a start is written down as well (``blind``): that an account had not seen a record says
nothing then. An account without a list, or one whose last start could write none, had been blind to everybody (``EVERYBODY``).
Only where nothing is known of two (each measured while the other's folder could not be read, a folder put back from a copy,
two of one session the power cut off) the time in the document is asked, which no copying changes. It can be wrong, and then
no later start can know better: what decided is all there ever was to know (``Choice.proven``).

**A file that is a whole JSON document is what it says it is, always.** Of anything else (cut off, empty, not to be opened) only
the lists can say what lay there last (``stand_ins``, as of a folder that cannot be read); where they do not, it is ignored and
named (``ruined``). Nothing is guessed from what is left in it, and nothing said about it ever touches a whole one: a date that
two of them shared had once made one arm check the copy of another, and it was deleted (2026-12-25).
"""

from __future__ import annotations

from concurrent.futures import Future
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import struct
import sys
import threading
import time
from typing import Iterator, NamedTuple, Optional

ADMINISTRATORS, LOCAL_SYSTEM, CREATOR_OWNER = "S-1-5-32-544", "S-1-5-18", "S-1-3-0"
# Users may read what lies in the kit root and in the folder above it, and make, rename and delete nothing: any user can
# make a folder in %ProgramData%, and its owner could rename the kit root away.
KIT_ROOT_SDDL = "O:BAG:BAD:PAI(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)(A;OICI;0x1200a9;;;BU)"
# The kit's two files, which the installer makes: users may read them and write IN them (FILE_WRITE_DATA), no more. Without
# the right to delete, to change the access list or the attributes, no account can take them from the others: not by one
# made elsewhere and moved in, not by „Schreibgeschützt“, not by encrypting it for itself (EncryptFile asks for the
# attributes). Such a file does not open for GENERIC_WRITE: ``kit_state`` asks for the two rights it needs.
KIT_FILE_SDDL = "O:BAG:BAD:PAI(A;;FA;;;BA)(A;;FA;;;SY)(A;;0x12008b;;;BU)"
KIT_FILES = ("owner.lock", "kit.json")
# Users may read everything and make a folder in ``calib`` itself, nothing else; what somebody made is theirs to change.
KIT_CALIB_SDDL = "O:BAG:BAD:PAI(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)(A;OICI;0x1200a9;;;BU)(A;;0x4;;;BU)(A;OICIIO;0x1301bf;;;CO)"
# A folder of one account: a user root outside the profile (policy.DataRoot), a calibration folder. In a kit the accounts
# of a PC share, all of them read each other's arm check.
PRIVATE_SDDL = "D:P(A;OICI;FA;;;{sid})(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
OTHERS_READ_SDDL = "(A;OICI;0x1200a9;;;BU)"
# Read and execute, as FILE_GENERIC_* and as GENERIC_*. Every other right in an entry for a stranger is one too many.
READ_ONLY = 0x1200A9 | 0x80000000 | 0x20000000
READS = 0x1 | 0x80000000 | 0x10000000        # FILE_READ_DATA, GENERIC_READ, GENERIC_ALL
INHERIT_ONLY, INHERITED = 0x08, 0x10
ALLOWED, DENIED = 0, 1                       # ACCESS_ALLOWED_ACE_TYPE, ACCESS_DENIED_ACE_TYPE
SPARE_NAMES = range(2, 10)
IN_THE_WAY_DE = ("EduBotics kann nicht installiert werden: „{path}“ stammt von einem Benutzer dieses PCs und lässt sich nicht "
                 "wegräumen. Bitte den PC neu starten und EduBotics dann noch einmal installieren. Hilft das nicht, bitte "
                 "„{path}“ von Hand löschen.")
KIT_FILE_MAX = 1 << 15                       # kit_state's two slots
SETTLED = ("ok", "name", "reparse", "owner_mismatch", "dacl")
NOT_OURS = ("reparse", "owner_mismatch", "owner_unreadable")        # the owner of a folder can always ask for its list
PATIENCE_S, POLL_S = 1.0, 0.05               # a scanner or a backup that has it for a moment
# Who may write in a folder and is no stranger: its owner by Windows' name for whoever owns it (OWNER RIGHTS), and the
# administrators of a PC under other names (TrustedInstaller; the Domain and Enterprise Admins of a school's domain, which
# joining it makes administrators). No account a PC makes itself has a number below 1000.
_NO_STRANGER = re.compile(r"S-1-3-4|S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464|S-1-5-21(?:-[0-9]+){3}-51[29]")
# Whoever has an account: Everyone, Local, Interactive, Authenticated Users, Users, Guests, a domain's Users and Guests.
_EVERYBODY = re.compile(r"S-1-1-0|S-1-2-0|S-1-5-4|S-1-5-11|S-1-5-32-54[56]|S-1-5-21(?:-[0-9]+){3}-51[34]")
_NAME = re.compile(r"(S-1(?:-[0-9]+){2,}|[0-9]+)(?:\.[2-9])?")      # a SID; on POSIX a user id

# The calibrations of a folder, by their kind: the names of autocal/store.py, which writes them.
CALIBRATION = "calibration"
RECORDS = {"arm_check": "arm_check.json", "camera_only": "camera_only.json"}
VOLATILE = "target_removed"                  # the one key the store changes in a record that stays the same one
SEEN = "seen.json"
# What the store writes whole before it puts it in its place (``tempfile.mkstemp``'s names): of a record, and of any file.
WAITING = re.compile(r"\.(arm_check|camera_only)\.json\.\w+\.tmp")
UNPLACED = re.compile(r"\.\w+\.json\.\w+\.tmp")
WAITING_MAX = 8                              # of one folder: there is one, or none
KEPT = re.compile(r"(arm_check|camera_only)\.arm-[0-9a-f]{16}\.json")        # of another arm, until that is back (``store.kept_name``)
KEPT_MAX = 64
OTHERS_MAX = 16                              # arms a list knows the newest of, beside the last one: with 300 accounts 2 KB each
VOID = re.compile(r"\.(.+)\.[0-9a-f]{16}\.void")                    # ``void_name``: the first group is the file it is about
NO_LIST = "seen.missing"                     # a start could write no list: who measures after it had seen nothing
EVERYBODY = "*"                              # among the folders of ``blind``: all of them
# Of ``List.code`` (texts_de.CALIBRATION_DE): why this one holds, true for as long as the same one does.
STANDING = ("own", "adopted", "replaced", "older")
FILE_MAX = 1 << 18                           # a record has 3 KB, a list of 300 accounts 110
OWN_S = 10.0
ANSWER_S = 5.0                               # an open waits for as long as somebody else's oplock says: then without it
ALL_S = 40.0                                 # all folders of a PC together, of READY_S = 120 s a tier has to be up
NEVER = 1 << 30                              # a place no list is long enough for
LATE = "no time was left"                    # why a folder is unread that was not asked
_FINGERPRINT = re.compile(r"[0-9a-f]{64}")
UTC = re.compile(r"[0-9]{4}(?:-[0-9]{2}){2}T[0-9]{2}(?::[0-9]{2}){2}Z")


class Ace(NamedTuple):
    kind: int
    flags: int
    mask: int
    sid: str


class Facts(NamedTuple):
    """What the file system says of one path; ``dacl`` ``None`` is a list that is not there: everybody may do anything."""

    folder: bool
    reparse: bool
    owner: Optional[str]
    dacl: Optional[list]


class Record(NamedTuple):
    """One calibration as it was read, once, through a handle whose owner and list were judged on that handle: a whole JSON
    document. Or one that lists alone know of (``lost``)."""

    folder: str                              # the name of the calibration folder it lies in
    kind: str                                # of RECORDS
    raw: Optional[bytes]
    data: Optional[dict]                     # None: nobody can read it
    fingerprint: str
    seen: dict                               # {fingerprint: its place} of its account's list
    blind: frozenset                         # the folders its account could not read when it made this one
    copy_of: Optional[str]                   # the folder it was copied from; it is nobody's measurement
    waits: str = ""                          # the file's name, when it is not in its place: it never came there, or it is another arm's
    stands_in: bool = False                  # another account's, known by our copy or by lists alone
    lost: str = ""                           # why nobody can read it: "behind" a folder that is shut, or "unfit", ruined
    date: str = ""                           # of a lost one, what the lists have
    of_board: str = ""

    @property
    def place(self) -> tuple:
        """Which file it is: no two of one look are the same."""
        return self.folder, self.kind, self.waits, self.stands_in, self.fingerprint

    @property
    def created_utc(self) -> str:
        given = self.data.get("created_utc") if self.data is not None else self.date
        return given if isinstance(given, str) and UTC.fullmatch(given) else ""

    @property
    def board(self) -> str:
        """The number of the board it was measured with; empty: it says none."""
        given = self.data.get("board") if self.data is not None else self.of_board
        return given if isinstance(given, str) else ""

    def is_for(self, board: Optional[str]) -> bool:
        """Whether it is of the arm with this ``board``; ``None``: nobody knows which arm is there, and each can be."""
        return board is None or self.board == board

    def had_seen(self, other: "Record") -> bool:
        """Its account had, before it made this one."""
        return self.seen.get(other.fingerprint, NEVER) < self.seen.get(self.fingerprint, NEVER)

    def is_newer_than(self, other: "Record") -> bool:
        """Its account had seen the other one, or the other's would have seen this one, had it been there. One that stands in cannot
        say the second: nobody knows whether it lay there still when the other one was made. Nor can one that its keeper knows."""
        if self.had_seen(other) or other.had_seen(self):
            return self.had_seen(other) and not (self.stands_in and other.had_seen(self))
        return not (self.stands_in or other.stands_in and self.fingerprint in other.seen or other.blind & {self.folder, EVERYBODY})


class List(NamedTuple):
    """An account's ``seen.json``."""

    seen: tuple = ()                         # fingerprints, in the order it first saw them
    holds: Optional[dict] = None             # {"fingerprint", "folder"}: what its last start took, and whose it is
    code: str = ""                           # why that one (edubotics_robot.kit_state)
    copies: dict = {}                        # {fingerprint: folder} of what was copied into its folder, and from where
    unread: tuple = ()                       # the folders its last start could not read
    late: tuple = ()                         # those of them there was no time for: the next start begins with them
    blind: dict = {}                         # {fingerprint: folders} of its own records that were made after such a start
    dates: dict = {}                         # {fingerprint: (created_utc, folder, board)} of ``seen``: for one that is lost
    proven: bool = False                     # that ``holds`` was the newest of all that start could read (``Choice.proven``)
    others: tuple = ()                       # what ``of_arm`` says of the arms that were there before the last one, the last of them last:
    # each with its ``board`` and ``over``, the places in ``seen`` of what it had been proven to be newer than

    def of_arm(self, board: Optional[str]) -> Optional[dict]:
        """What was the newest of the arm with this ``board`` when that was last there: ``fingerprint``, ``folder`` and ``code``."""
        if self.holds is not None and self.is_for(self.holds["fingerprint"], board):
            return self.holds | {"code": self.code}
        return next((its for its in self.others if its["board"] == board), None)

    def is_for(self, mark: str, board: Optional[str]) -> bool:
        """``Record.is_for``, of one that this list knows."""
        return board is None or self.board_of(mark) == board

    def leaves_open(self, mark: str) -> bool:
        """Of its own folder: whether ``mark`` can be what lies there now, for all this list knows. Not when a start with its arm had
        seen it and called something else the newest: then it was put away. A start with another arm puts nothing of it away."""
        if mark not in self.seen:
            return True
        if self.holds is not None and self.board_of(self.holds["fingerprint"]) == self.board_of(mark):
            return self.holds["fingerprint"] == mark
        its = self.of_arm(self.board_of(mark))
        if its is not None:
            return self.seen.index(mark) not in its["over"]
        return self.holds is not None or self.code == "other_arm"

    def board_of(self, mark: str) -> str:
        return self.dates[mark][2] if mark in self.dates else ""


class Found(NamedTuple):
    """What lies in the calibration folders of a PC. A folder in ``unread`` is there and could not be read."""

    records: list
    lists: dict                              # {folder: List}
    unread: dict                             # {folder: why}, for an IT
    ruins: dict                              # {folder: a mark for each file in it that is no whole document}


class Choice(NamedTuple):
    record: Optional[Record]                 # ``None``: there is none
    verdict: str                             # "ok"; "contract_changed", "unfit" or "behind" (a folder that cannot be read): nothing
    # uses it, and nothing older either; "none"; "other_arm": there are some, and none is of the arm at the cable
    proven: bool = True                      # that it is the newest; else dates decided, or that this one can be used


class InTheWay(OSError):
    """What a user made cannot be moved out of the installer's way; the text is for whoever installs."""


class Blocked(Exception):
    """No folder can be this account's: each name is somebody else's, or cannot be made. The text is for the log."""


def folder_verdict(path) -> str:
    """``ok``, or why nothing in a calibration folder may be read: ``name``, ``reparse``, ``owner_unreadable``,
    ``owner_mismatch``, ``dacl``."""
    if _NAME.fullmatch(Path(path).name) is None:
        return "name"
    try:
        return _folder_verdict(path, SYSTEM.facts(path))
    except OSError:
        return "owner_unreadable"


def _folder_verdict(path, facts: Facts) -> str:
    if facts.reparse or not facts.folder:
        return "reparse"
    if facts.owner is None:
        return "owner_unreadable"
    if facts.owner != sid_of(Path(path).name):
        return "owner_mismatch"
    return "ok" if _only_the_owner_writes(facts, facts.owner) else "dacl"


def sid_of(folder: str) -> str:
    """The account whose calibration folder has this name."""
    return folder.partition(".")[0]


def described(path, sid=None, private: bool = False) -> str:
    """Owner and access list of ``path`` in one line, for the log, and which entries are in the way of its being the
    account ``sid``'s (its owner's): with it an IT can help."""
    try:
        facts = SYSTEM.facts(path)
    except OSError as error:
        return _named(error)
    if facts.dacl is None:
        return f"owner {facts.owner}, no access list: everybody may do anything"
    entries = [(f"{ace.sid or 'an entry of kind ' + str(ace.kind)} {'may not' if ace.kind == DENIED else 'may'} {ace.mask:#x}"
                + (" (from above)" if ace.flags & INHERITED else ""), _in_the_way(ace, sid or facts.owner, private))
               for ace in facts.dacl]
    way = "; ".join(text for text, stranger in entries if stranger)
    return (f"owner {facts.owner}{', a link' if facts.reparse else ''}, "
            + "; ".join(text for text, _ in entries) + (f"; in the way: {way}" if way else ""))


def _named(error: OSError) -> str:
    return f"{type(error).__name__} {getattr(error, 'winerror', None) or getattr(error, 'errno', None) or 'no answer'}"


def file_verdict(path, sid: str) -> str:
    """``ok``, or why a file in the account ``sid``'s folder is not to be read, in ``folder_verdict``'s words. The folder's own
    verdict says nothing about it: a file that is MOVED in keeps the list it had."""
    try:
        facts = SYSTEM.facts(path)
    except OSError:
        return "owner_unreadable"
    if facts.reparse or facts.folder:
        return "reparse"
    return _inside_verdict(facts, sid)


def _inside_verdict(facts: Facts, sid: str) -> str:
    """What lies in an account's folder is Administrators' where that account's app ran with their rights: Windows gives a new
    file to the group then. Nobody else can give one to it, and who is in it may change every file anyway."""
    if facts.owner not in (sid, ADMINISTRATORS, LOCAL_SYSTEM):
        return "owner_mismatch"
    return "ok" if _only_the_owner_writes(facts, sid) else "dacl"


def _only_the_owner_writes(facts: Facts, owner: str, private: bool = False) -> bool:
    return facts.dacl is not None and not any(_in_the_way(ace, owner, private) for ace in facts.dacl)


def _in_the_way(ace: Ace, owner, private: bool = False) -> bool:
    """Whether this entry lets somebody else change what lies in a folder of ``owner``, or, in a ``private`` one, lets
    everybody with an account read it. A group somebody named is that somebody's decision."""
    if ace.kind != ALLOWED:
        return ace.kind != DENIED
    if ace.sid in (owner, ADMINISTRATORS, LOCAL_SYSTEM) or _NO_STRANGER.fullmatch(ace.sid):
        return False
    if private and ace.mask & READS and _EVERYBODY.fullmatch(ace.sid):
        return True
    return bool(ace.mask & ~READ_ONLY) and not (ace.sid == CREATOR_OWNER and ace.flags & INHERIT_ONLY)


def ensure_own_folder(kit_root, sid: str, shared: bool) -> Path:
    """This account's folder, made at the first call; ``Blocked`` when there can be none. ``shared``: the other accounts of
    the PC may read in it. The next name is for a folder that is somebody else's, never for one of ours that cannot be
    asked for a moment or cannot be repaired."""
    own, tried = PRIVATE_SDDL.format(sid=sid) + (OTHERS_READ_SDDL if shared else ""), {}
    for name in (sid, *(f"{sid}.{number}" for number in SPARE_NAMES)):
        path, end = Path(kit_root, "calib", name), time.monotonic() + PATIENCE_S
        while (verdict := _take(path, sid, own)) not in SETTLED and time.monotonic() < end:
            time.sleep(POLL_S)
        if verdict == "ok":
            _mend_inside(path / CALIBRATION, sid, own)
            return path
        # A foreign folder's owner says it all; a list of ten entries for each of nine names buried every other line of the log.
        why = described(path) if verdict not in NOT_OURS else described(path).partition(", ")[0]
        tried.setdefault(f"{verdict}, {why}", []).append(name.removeprefix(sid) or name)
        if verdict not in NOT_OURS:
            break
    raise Blocked(f"{Path(kit_root, 'calib')}: " + " | ".join(f"{', '.join(names)}: {why}" for why, names in tried.items()))


def _take(path, sid: str, own: str) -> str:
    """Make the folder, or judge the one that is there; one of ours that was loosened gets its list again."""
    try:
        SYSTEM.make_folder(path, f"O:{sid}" + own)
    except OSError as error:
        return "it cannot be made: " + _named(error)
    verdict = folder_verdict(path)
    if verdict == "dacl":
        try:
            SYSTEM.set_security(path, own)
        except OSError as error:
            return "dacl, and the list cannot be set: " + _named(error)
        verdict = folder_verdict(path)
    return verdict


def _mend_inside(path: Path, sid: str, own: str) -> None:
    """The folder the store writes in, once somebody loosened it by hand: its list again, or, for what is no folder of this
    account, another name. Left as it is, nothing that is measured into it would ever count."""
    end = time.monotonic() + PATIENCE_S
    while inside_verdict(path.parent, sid) != "ok" and time.monotonic() < end:
        with contextlib.suppress(OSError):       # somebody has it: once more, and then the start goes on without it
            SYSTEM.set_security(path, own)
            if inside_verdict(path.parent, sid) not in ("ok", "owner_unreadable"):
                SYSTEM.move(path, path.with_name(f"{path.name}.untrusted-{secrets.token_hex(8)}"))
                return
        time.sleep(POLL_S)


def inside_verdict(folder, sid: str = "") -> str:
    """``ok`` when the folder the store writes in is one and only its account may write there, or when it is not made yet;
    else why not, in ``folder_verdict``'s words."""
    try:
        facts = SYSTEM.facts(Path(folder, CALIBRATION))
    except FileNotFoundError:
        return "ok"
    except OSError:
        return "owner_unreadable"
    if facts.reparse or not facts.folder:
        return "reparse"
    return _inside_verdict(facts, sid or sid_of(Path(folder).name))


def untrusted_folders(kit_root) -> list:
    """``[(name, verdict), …]`` of what lies in ``calib`` and is not used."""
    try:
        names = sorted(os.listdir(Path(kit_root, "calib")))
    except OSError:
        return []
    verdicts = ((name, folder_verdict(Path(kit_root, "calib", name))) for name in names)
    return [(name, verdict) for name, verdict in verdicts if verdict != "ok"]


# ── the calibrations ─────────────────────────────────────────────────────────────────────────────────────────

def fingerprint(data: dict) -> str:
    """Of a record, whatever its target flag says and however it is written down."""
    kept = {name: value for name, value in data.items() if name != VOLATILE}
    return hashlib.sha256(json.dumps(kept, sort_keys=True).encode("ascii")).hexdigest()


def survey(calib, own: str = "", seconds: Optional[float] = None) -> Found:
    """Every record of every trusted folder under ``calib``, read once, in at most ``seconds`` (``ALL_S``). ``OSError``: the
    folder itself cannot be read.

    A file that somebody has for a moment is asked for again for ``PATIENCE_S``, all of them together: a scanner costs a start
    one second and not one for each account. The folder called ``own`` gets ``OWN_S``: without it nothing can be chosen. No
    look at a folder can hold it for good. On a disk too slow for all of them the account's own come first, then the one it
    has a copy of, then one of those that gave no answer, each time another, then those the last start had no time for, and the
    silent ones last: so each start gets further, no folder is left out for ever, and what never answers costs the others little."""
    names, found = [name for name in sorted(os.listdir(calib)) if _NAME.fullmatch(name)], Found([], {}, {}, {})
    began, held, silent = time.monotonic(), {}, []

    def ask(name: str) -> None:
        held.pop(name, None)
        left, whole = began + (ALL_S if seconds is None else seconds) - time.monotonic(), OWN_S if name == own else ANSWER_S
        try:
            if left > 0:
                records, found.lists[name], ruins = within(min(whole, left), lambda: _folder(Path(calib, name)))
                found.records.extend(records)
                if ruins:
                    found.ruins[name] = ruins
                return
            why = LATE
        except TimeoutError as error:
            why = _named(error) if left >= whole else LATE
        except Exception as error:       # noqa: BLE001 - whatever another account wrote ends no start
            why = _named(error)
            if getattr(error, "winerror", None) in (32, 33):
                held[name] = why
                return
        found.unread[name] = f"{why}, nor was there an answer before" if why == LATE and name in silent else why
    first = [name for name in names if own and sid_of(name) == sid_of(own)]
    for name in sorted(first, key=lambda name: name != own):
        ask(name)
    last = found.lists.get(own, List())
    source = last.holds["folder"] if last.holds else ""
    silent += [name for name in last.unread if name not in last.late]
    once_more = silent[-1:] if seconds is None else []       # the lists are in the order they were asked: the other end is next
    place = {name: place for place, name in enumerate(last.unread)}
    for name in sorted((name for name in names if name not in first), key=lambda name: (
            name != source, name not in once_more, name not in last.late, name in silent, place.get(name, 0))):
        ask(name)
    while held:
        late = time.monotonic() - began
        for name in [name for name in held if late >= (OWN_S if name == own else PATIENCE_S)]:
            found.unread[name] = held.pop(name)
        if held:
            time.sleep(POLL_S)
            for name in list(held):
                ask(name)
    return found


def within(seconds: float, action):
    """What ``action`` returns, from a thread that is left behind when there is no answer in time."""
    answer: Future = Future()

    def run() -> None:
        try:
            answer.set_result(action())
        except BaseException as error:       # noqa: BLE001 - whoever asked is told
            answer.set_exception(error)
    threading.Thread(target=run, daemon=True, name="kit-calib").start()
    return answer.result(seconds)


def _folder(path: Path) -> tuple:
    """``(records, List, the marks of its ruins)`` of one account; none of one that is not trusted. Its folder and the one inside stay open meanwhile,
    so nobody puts another one or a link in their place between the verdict and the read."""
    raws, names, sid = {}, [], sid_of(path.name)

    def trusted(facts: Facts) -> bool:
        return not facts.reparse and not facts.folder and _inside_verdict(facts, sid) == "ok"
    with contextlib.suppress(FileNotFoundError), SYSTEM.held(path) as facts:
        verdict = _folder_verdict(path, facts)
        if verdict == "owner_unreadable":
            raise PermissionError(f"{path}: whose it is cannot be read")
        if verdict != "ok":
            return [], List(), []
        with SYSTEM.held(path / CALIBRATION) as facts:
            if facts.reparse or not facts.folder or _inside_verdict(facts, sid) != "ok":
                return [], List(), []
            names = os.listdir(path / CALIBRATION)
            waiting = sorted(name for name in names if WAITING.fullmatch(name))[:WAITING_MAX]
            kept = sorted(name for name in names if KEPT.fullmatch(name))[:KEPT_MAX]
            for name in (*RECORDS.values(), SEEN, *waiting, *kept):
                with contextlib.suppress(FileNotFoundError):
                    raws[name] = SYSTEM.read(path / CALIBRATION / name, trusted, FILE_MAX)
    own = _list(raws[SEEN]) if SEEN in raws else List()      # a file somebody put there knows nothing, and nobody of it
    if NO_LIST in names:
        own = own._replace(unread=(*own.unread, EVERYBODY))
    seen, records, ruins = {mark: place for place, mark in enumerate(own.seen)}, [], []
    for name in raws:
        waiting, kept = WAITING.fullmatch(name), KEPT.fullmatch(name)
        if name == SEEN or void_name(name, raws[name] or b"") in names:
            continue
        data, mark = _document(raws[name])
        if data is None:
            if not waiting:                                  # else the power went while it was written
                ruins.append(hashlib.sha256(f"{path.name}/{name}/".encode() + (raws[name] or b"")).hexdigest())
        elif not (waiting or kept) or mark not in [record.fingerprint for record in records]:              # else it is in its place by now
            blind = own.blind.get(mark, ()) if mark in seen else own.unread
            records.append(Record(path.name, (waiting or kept)[1] if waiting or kept else name.removesuffix(".json"), raws[name], data,
                                  mark, seen, frozenset(blind), own.copies.get(mark), name if waiting or kept else ""))
    return records, own, ruins


def record_of(folder: str, kind: str, raw: bytes) -> Record:
    """What lies in one place, for whoever read it alone: nothing is known of the lists."""
    data, mark = _document(raw)
    return Record(folder, kind, raw, data, mark, {}, frozenset(), None)


def void_name(name: str, raw: bytes) -> str:
    """The note that a file belongs to a step that has failed: ``autocal/store.py``'s."""
    return f".{name}.{hashlib.sha256(b'\n'.join(raw.splitlines())).hexdigest()[:16]}.void"


def _document(raw: Optional[bytes]) -> tuple:
    """The object in a file, as ``json.load`` of a text file has it, and its fingerprint. Anything else, one nested without end
    included, has none."""
    with contextlib.suppress(ValueError, RecursionError):
        data = json.loads(raw.decode("utf-8")) if raw is not None else None
        if isinstance(data, dict):
            return data, fingerprint(data)
    return None, ""


def _list(raw: Optional[bytes]) -> List:
    """What an account says it had seen. One with a damaged list had been blind to everybody, for all anybody knows."""
    data = _document(raw)[0] or {}
    seen, holds, code = data.get("seen"), data.get("holds"), data.get("code")
    if not isinstance(seen, list) or not all(isinstance(mark, str) and _FINGERPRINT.fullmatch(mark) for mark in seen):
        return List(unread=(EVERYBODY,))
    if not (isinstance(holds, dict) and set(holds) == {"fingerprint", "folder"} and _is_a_copy(
            holds["fingerprint"], holds["folder"])):
        holds = None
    copies, blind, dates = (value if isinstance(value, dict) else {} for value in map(data.get, ("copies", "blind", "dates")))
    return List(tuple(seen), holds, code if isinstance(code, str) else "",
                {mark: folder for mark, folder in copies.items() if _is_a_copy(mark, folder)}, _names_in(data.get("unread")),
                _names_in(data.get("late")), {mark: _names_in(names) for mark, names in blind.items()},
                {mark: tuple(given) for mark, given in dates.items() if len(_names_in(given)) == 3 and UTC.fullmatch(given[0])},
                data.get("proven") is True, _others(data.get("others"), len(seen)))


def _others(given, places: int) -> tuple:
    keys = {"board", "fingerprint", "folder", "code", "over"}
    return tuple(its for its in (given if isinstance(given, list) else ()) if (
        isinstance(its, dict) and set(its) == keys and _is_a_copy(its["fingerprint"], its["folder"]) and isinstance(its["code"], str)
        and isinstance(its["board"], str) and isinstance(its["over"], list) and all(
            type(place) is int and 0 <= place < places for place in its["over"])))


def _is_a_copy(mark, folder) -> bool:
    return isinstance(mark, str) and isinstance(folder, str) and bool(_FINGERPRINT.fullmatch(mark) and _NAME.fullmatch(folder))


def _names_in(given) -> tuple:
    return tuple(name for name in given if isinstance(name, str)) if isinstance(given, list) else ()


def is_behind(found: Found, folder: str, mark: str) -> bool:
    """Whether ``mark`` can lie in that folder although it was not read there: the folder cannot be read at all, or a file in it is
    ruined and its own account's list leaves it open that it was this one."""
    return folder in found.unread or folder in found.ruins and found.lists[folder].leaves_open(mark)


def stand_ins(found: Found, sid: str, board: Optional[str] = None) -> list:
    """What is known of what lies there and cannot be read. A copy of ``sid`` stands in the place of its original, if its last start
    had called that the newest: any other one is a leftover, and something newer was known. Where there is no such copy, the
    lists of all accounts still say that something is there: the one that they call the newest of the arm with this ``board``, and
    once that is gone, or where they never saw that arm, the last of its that they had seen in such a folder."""
    out, said = [], {}
    for record in found.records:
        own = found.lists[record.folder]
        if (record.copy_of is not None and record.fingerprint in own.copies and sid_of(record.folder) == sid
                and own.holds and own.holds["fingerprint"] == record.fingerprint and is_behind(found, record.copy_of, record.fingerprint)):
            out.append(record._replace(folder=record.copy_of, copy_of=None, waits="", stands_in=True,
                                       seen=around(found, own, record.fingerprint), blind=frozenset(own.unread)))
    here = {record.fingerprint for record in (*found.records, *out) if record.copy_of is None}
    for folder, own in found.lists.items():
        its = own.of_arm(board)
        last = {its["folder"]: its["fingerprint"]} if its else {}
        if is_gone(found, its) or its is None and (own.holds or own.code == "other_arm"):
            last = {own.dates[mark][1]: mark for mark in own.seen if mark in own.dates and own.is_for(mark, board)}
        for of, mark in last.items():
            if mark not in here and is_behind(found, of, mark):
                said.setdefault((of, mark), []).append((own, own.blind.get(mark, ()) if folder == of else own.unread))
    for (of, mark), lists in said.items():
        seen: dict = {}
        for own, _ in lists:
            for one, place in around(found, own, mark).items():
                seen[one] = min(place, seen.get(one, place))
        date, _, its = next((own.dates[mark] for own, _ in lists if mark in own.dates), ("", "", ""))
        out.append(Record(of, "arm_check", None, None, mark, seen, frozenset.intersection(*(frozenset(blind) for _, blind in lists)),
                          None, stands_in=True, lost="behind" if of in found.unread else "unfit", date=date, of_board=its))
    return out


def around(found: Found, own: List, mark: str) -> dict:
    """What a list that is not its maker's says of ``mark``, as places that can be laid beside another list's: -1 for what is older, 1 for
    what it knows and cannot tell. Older is everything its last start could read and knew for one of the kit's (``List.dates``),
    if that start had proven this one to be the newest; of an arm that was there before, what was written down then. The order of
    the list itself is no proof: two that were new at one start stand there by their dates."""
    was = next((its for its in own.others if its["fingerprint"] == mark), None)
    if was is not None:
        older = {own.seen[place] for place in was["over"]}
    elif own.proven and own.holds is not None and own.holds["fingerprint"] == mark:
        older = own.dates.keys() - {record.fingerprint for record in found.records if record.folder in own.unread}
    else:
        older = set()
    return {one: -1 if one in older else 1 for one in own.seen} | {mark: 0}


def is_of_the_kit(record: Record, kit: dict) -> bool:
    """Whether it says that it is a calibration of this kit, or a start had taken it. ``kit``: today's ``fixture_id``,
    ``contract_hash`` and ``profile_id``. Anything else is another kit's or no calibration, and nobody loses a lesson over it."""
    if record.data is None:
        return True
    if any(record.data.get(key, kit[key]) != kit[key] for key in ("fixture_id", "profile_id")):
        return False
    return bool(record.created_utc) and any(record.data.get(key) == kit[key] for key in ("fixture_id", "contract_hash"))


def originals(records, fit=lambda record: True) -> Iterator[Record]:
    """What was measured, the newest first; a copy never is. Two that each call themselves the newer one prove nothing: one of
    the two lists is not true. Only what the two say of each other counts, never what a third one says of both. Where nothing
    says which of two is the newer one, a copy that stands in stays in force; else their dates decide. But when neither account
    could see the other's, one that is ``fit`` comes before one that is not, whatever date that has: whoever measures anew has
    done with it, also after a start that could write no list. In a circle that preference is the first to go, then what is a
    guess."""
    left = sorted((record for record in records if record.copy_of is None), key=lambda record: record.folder)
    newer = [[one.is_newer_than(other) for other in left] for one in left]

    def is_said(one: int, other: int) -> bool:
        return _is_said(left[one], left[other], newer[one][other], newer[other][one])

    def is_proven(one: int, other: int) -> bool:
        return is_said(one, other) and not newer[other][one] and not _is_a_guess(left[one], left[other])

    def beats_it(one: int, other: int) -> bool:
        return is_said(one, other) or not (newer[one][other] or newer[other][one]) and one != other and fit(
            left[one]) and not fit(left[other])
    beats = [[other for other in range(len(left)) if beats_it(one, other)] for one in range(len(left))]
    beaten = [0] * len(left)
    for losers in beats:
        for loser in losers:
            beaten[loser] += 1
    waiting = set(range(len(left)))
    while waiting:
        top = [one for one in sorted(waiting) if not beaten[one]]
        if not top:
            circle = _top_of(beats, waiting)
            top = next(filter(None, ([one for one in circle if not any(link(other, one) for other in circle)]
                                     for link in (is_said, is_proven))), circle)
        best = max(top, key=lambda one: (left[one].stands_in and left[one].data is not None, left[one].created_utc,
                                         left[one].kind == "camera_only"))
        waiting.discard(best)
        for loser in beats[best]:
            beaten[loser] -= 1
        yield left[best]


def _is_said(one: Record, other: Record, claims: bool, denies: bool) -> bool:
    """Whether ``one`` is the newer, of two that each may claim it: of one session by its clock, else only if the other does not."""
    if claims and denies and one.folder == other.folder:
        return (one.created_utc, one.kind) > (other.created_utc, other.kind)
    return claims and not denies


def _is_a_guess(one: Record, other: Record) -> bool:
    """Two of one account, each measured after a start that could write nothing down: its list had only their dates to go by."""
    return one.folder == other.folder and EVERYBODY in one.blind and EVERYBODY in other.blind


def _is_proven(newest: Record, records) -> bool:
    """Whether all the others are older by what the lists say, one behind the other, and none is said to be newer; not by a date
    or a preference alone."""
    def says(one: Record, other: Record) -> bool:
        return _is_said(one, other, one.is_newer_than(other), other.is_newer_than(one))
    behind, open_ = [record for record in records if record.copy_of is None and record != newest], [newest]
    if any(says(other, newest) for other in behind):
        return False
    while open_ and behind:
        one, older, left = open_.pop(), [], []
        for other in behind:
            (older if says(one, other) and not _is_a_guess(one, other) else left).append(other)
        behind, open_ = left, open_ + older
    return not behind


def _top_of(beats: list, waiting: set) -> list:
    """Those of ``waiting`` that go round in a circle, each beaten by another of them and by nobody else."""
    def below(one: int) -> set:
        reached, open_ = set(), [one]
        while open_:
            new = [other for other in beats[open_.pop()] if other in waiting and other not in reached]
            reached.update(new)
            open_ += new
        return reached
    under = {one: below(one) for one in waiting}
    return [one for one in sorted(waiting) if all(other in under[one] for other in waiting if one in under[other])]


def is_gone(found: Found, holds: Optional[dict]) -> bool:
    """Whether what an account held (``List.holds``) lies in its account's folder no more, as far as anybody can tell."""
    return holds is not None and not is_behind(found, holds["folder"], holds["fingerprint"]) and holds["fingerprint"] not in {
        record.fingerprint for record in found.records if record.copy_of is None}


def select(records, judge, kit: dict, board: Optional[str] = None) -> Choice:
    """The newest of the arm with this ``board``, and what ``judge`` calls it: „ok“, „contract_changed“ or „unfit“. What is older
    than one that nobody can use is not taken in its stead: somebody measured again, perhaps because the arm or the tower had
    been changed. What was measured with another arm is another matter, and neither newer nor older; without a ``board`` nobody
    knows which arm it is, and the newest of all is taken."""
    ours, verdicts = [record for record in records if is_of_the_kit(record, kit)], {}
    known = [record for record in ours if record.is_for(board)]

    def verdict(record: Record) -> str:
        if record.place not in verdicts:
            verdicts[record.place] = record.lost or judge(record)
        return verdicts[record.place]
    newest = next(originals(known, lambda record: verdict(record) == "ok"), None)
    if newest is None:
        return Choice(None, "other_arm" if any(record.copy_of is None and not record.is_for(board) for record in ours) else "none")
    return Choice(newest, verdict(newest), _is_proven(newest, known))


def ruined(found: Found, kit: dict, newest: Optional[Record]) -> list:
    """Whose files are there and can be read no more, or are no calibration of this kit, for whoever looks into it: one of them can
    have been newer than what was chosen. Not one that lay there as it is when this was measured, unless its account has or can
    have started since: that puts such a file away, so this is another one."""
    def was_met(folder: str, mark: str) -> bool:
        its = found.lists[folder]
        return (newest is not None and newest.seen.get(mark, NEVER) < newest.seen.get(newest.fingerprint, NEVER)
                and newest.fingerprint not in its.seen and EVERYBODY not in its.unread)
    marks = [(folder, mark) for folder, of_it in found.ruins.items() for mark in of_it] + [
        (record.folder, record.fingerprint) for record in found.records if record.copy_of is None and not is_of_the_kit(record, kit)]
    return list(dict.fromkeys(folder for folder, mark in marks if not was_met(folder, mark) and not (
        newest is not None and newest.lost and newest.folder == folder)))


def ensure_private_folder(path, sid: str) -> bool:
    """Whether ``path`` is, or now became, a folder nobody but the account ``sid`` can write in and not everybody can read:
    made by it, or by the IT for it. An open one of its own is closed."""
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        SYSTEM.make_folder(path, f"O:{sid}" + PRIVATE_SDDL.format(sid=sid))
        facts = SYSTEM.facts(path)
        if facts.owner == sid and not facts.reparse and not _only_the_owner_writes(facts, sid, private=True):
            SYSTEM.set_security(path, PRIVATE_SDDL.format(sid=sid))
            facts = SYSTEM.facts(path)
    except OSError:
        return False
    return (facts.folder and not facts.reparse and facts.owner in (sid, ADMINISTRATORS, LOCAL_SYSTEM)
            and _only_the_owner_writes(facts, sid, private=True))


def is_administrators(path) -> bool:
    """A real folder that no standard user can have made."""
    facts = SYSTEM.facts(path)
    return facts.folder and not facts.reparse and facts.owner in (ADMINISTRATORS, LOCAL_SYSTEM)


def is_administrators_file(path) -> bool:
    """A plain file that no standard user can have made. One with a second name is somebody's link to a file of the PC,
    which would get the kit's open list."""
    facts = SYSTEM.facts(path)
    return (not facts.folder and not facts.reparse and facts.owner in (ADMINISTRATORS, LOCAL_SYSTEM)
            and os.lstat(path).st_nlink == 1)


def apply_installer_acl(kit_root) -> None:
    """The kit root, ``calib``, the folder above both and the kit's two files, as the per-machine installer leaves them; run
    elevated. What is there and is not Administrators' was made by a user, who may still hold it open with every right a
    new access list would take away: it is moved aside, and a new one made. What it says is a user's word, and stays there."""
    root = Path(kit_root)
    root.parent.parent.mkdir(parents=True, exist_ok=True)
    for path, sddl in ((root.parent, KIT_ROOT_SDDL), (root, KIT_ROOT_SDDL), (root / "calib", KIT_CALIB_SDDL)):
        _make(path, sddl, SYSTEM.make_folder, is_administrators)
    for name in KIT_FILES:
        if _make(root / name, KIT_FILE_SDDL, SYSTEM.make_file, is_administrators_file):
            with open(root / name, "wb") as file:
                file.write(b" " * KIT_FILE_MAX)              # its whole length: a full disk never stops a change


def _make(path: Path, sddl: str, make, is_ours) -> bool:
    """Whether it was made anew; ``PermissionError`` without an administrator's rights."""
    def ours() -> bool:
        try:
            return is_ours(path)
        except OSError:                          # whoever made it shut the administrators out as well
            return False
    new = False
    for _ in range(100):                         # a user can put the next one there at once
        if new := make(path, sddl):
            break
        if ours():
            SYSTEM.set_security(path, sddl)
            os.chmod(path, os.stat(path).st_mode | stat.S_IWRITE)               # Windows: not read-only
            break
        try:
            SYSTEM.move(path, path.with_name(f"{path.name}.untrusted-{secrets.token_hex(8)}"))     # nobody takes it first
        except OSError as error:
            raise InTheWay(IN_THE_WAY_DE.format(path=path)) from error
    if not ours():
        raise PermissionError(f"{path} is not Administrators': this needs an administrator's rights")
    return new


# ── what the file system is asked ────────────────────────────────────────────────────────────────────────────

def sid_text(data: bytes) -> str:
    """The string form of a binary SID: revision, count, a six-byte authority, ``count`` numbers."""
    revision, count = data[0], data[1]
    authority = int.from_bytes(data[2:8], "big")
    return "-".join(map(str, ("S", revision, authority, *struct.unpack_from(f"<{count}I", data, 8))))


def aces(acl: bytes) -> list:
    """The entries of a binary access list. Of a kind that is neither allowed nor denied only the kind is kept: its fields
    lie elsewhere, and nobody guesses what it grants."""
    (count,) = struct.unpack_from("<H", acl, 4)
    found, at = [], 8
    for _ in range(count):
        kind, flags, size = struct.unpack_from("<BBH", acl, at)
        plain = kind in (ALLOWED, DENIED)
        found.append(Ace(kind, flags, struct.unpack_from("<I", acl, at + 4)[0] if plain else 0,
                         sid_text(acl[at + 8:at + size]) if plain else ""))
        at += size
    return found


class Posix:
    """Development: who owns a folder and what its mode lets others do. The user a mode names is root for Administrators."""

    def facts(self, path) -> Facts:
        return self._facts(os.lstat(path))

    def _facts(self, info) -> Facts:
        others = [Ace(ALLOWED, 0, 0x2, "others")] if info.st_mode & 0o022 else []
        owner = str(info.st_uid) if info.st_uid else ADMINISTRATORS
        return Facts(stat.S_ISDIR(info.st_mode), stat.S_ISLNK(info.st_mode), owner, others)

    @contextlib.contextmanager
    def held(self, path):
        yield self.facts(path)

    def read(self, path, trusted, most: int) -> Optional[bytes]:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return None
        number = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with open(number, "rb") as file:
            if not trusted(self._facts(os.fstat(number))):
                return None
            raw = file.read(most + 1)
        return raw if len(raw) <= most else None

    def name_of(self, sid: str) -> Optional[str]:
        import pwd

        with contextlib.suppress(KeyError, ValueError):
            return pwd.getpwuid(int(sid)).pw_name
        return None

    def make_folder(self, path, sddl: str) -> bool:
        try:
            os.mkdir(path)
        except FileExistsError:
            return False
        os.chmod(path, 0o755)
        return True

    def make_file(self, path, sddl: str) -> bool:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))
        except OSError:                          # on Windows, for the tests: „denied“ where a folder is in the way
            if os.path.lexists(path):
                return False
            raise
        os.chmod(path, 0o666)
        return True

    def move(self, path, new) -> None:
        os.rename(path, new)

    def set_security(self, path, sddl: str) -> None:
        os.chmod(path, 0o666 if sddl == KIT_FILE_SDDL else 0o755)


class Windows:
    """Microsoft's own calls. Each path is opened once, itself and not what a junction in its place points to."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        pointer, out = ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        for dll, name, restype, *argtypes in (
                (self._kernel32, "CreateFileW", wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, pointer,
                 wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE),
                (self._kernel32, "GetFileInformationByHandleEx", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int, pointer,
                 wintypes.DWORD),
                (self._kernel32, "SetFileInformationByHandle", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int, pointer,
                 wintypes.DWORD),
                (self._kernel32, "GetFileSizeEx", wintypes.BOOL, wintypes.HANDLE, pointer),
                (self._kernel32, "ReadFile", wintypes.BOOL, wintypes.HANDLE, pointer, wintypes.DWORD, pointer, pointer),
                (self._kernel32, "CreateDirectoryW", wintypes.BOOL, wintypes.LPCWSTR, pointer),
                (self._kernel32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE),
                (self._kernel32, "LocalFree", pointer, pointer),
                (self._advapi32, "OpenProcessToken", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD, out),
                (self._advapi32, "LookupPrivilegeValueW", wintypes.BOOL, wintypes.LPCWSTR, wintypes.LPCWSTR, pointer),
                (self._advapi32, "AdjustTokenPrivileges", wintypes.BOOL, wintypes.HANDLE, wintypes.BOOL, pointer, wintypes.DWORD,
                 pointer, pointer),
                (self._advapi32, "ConvertStringSidToSidW", wintypes.BOOL, wintypes.LPCWSTR, out),
                (self._advapi32, "LookupAccountSidW", wintypes.BOOL, wintypes.LPCWSTR, pointer, pointer, pointer, pointer,
                 pointer, pointer),
                (self._advapi32, "GetSecurityInfo", wintypes.DWORD, wintypes.HANDLE, ctypes.c_int, wintypes.DWORD, out, out,
                 out, out, out),
                (self._advapi32, "SetNamedSecurityInfoW", wintypes.DWORD, wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD,
                 pointer, pointer, pointer, pointer),
                (self._advapi32, "ConvertStringSecurityDescriptorToSecurityDescriptorW", wintypes.BOOL, wintypes.LPCWSTR,
                 wintypes.DWORD, out, pointer),
                (self._advapi32, "GetSecurityDescriptorOwner", wintypes.BOOL, pointer, out, pointer),
                (self._advapi32, "GetSecurityDescriptorDacl", wintypes.BOOL, pointer, ctypes.POINTER(wintypes.BOOL), out,
                 pointer)):
            function = getattr(dll, name)
            function.restype, function.argtypes = restype, argtypes

    def _must(self, done) -> None:
        import ctypes

        if not done:
            raise ctypes.WinError(ctypes.get_last_error())

    def _code(self, code: int) -> None:
        import ctypes

        if code:
            raise ctypes.WinError(code)

    @contextlib.contextmanager
    def _open(self, path, access: int, sharing: int = 0x7):
        import ctypes

        handle = self._kernel32.CreateFileW(str(path), access, sharing, None, 3, 0x02000000 | 0x00200000, None)
        # every sharing, OPEN_EXISTING; FILE_FLAG_BACKUP_SEMANTICS opens a folder, FILE_FLAG_OPEN_REPARSE_POINT the junction
        # itself
        if handle in (None, ctypes.c_void_p(-1).value):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield handle
        finally:
            self._kernel32.CloseHandle(handle)

    def facts(self, path) -> Facts:
        with self._open(path, 0x20000 | 0x80) as handle:                     # READ_CONTROL and FILE_READ_ATTRIBUTES
            return self._facts(handle)

    @contextlib.contextmanager
    def held(self, path):
        """The facts of a folder that nobody can rename, delete or replace until the block ends: without FILE_SHARE_DELETE,
        which counts for a handle that may list the folder (FILE_LIST_DIRECTORY) and not for one that only asks about it."""
        with self._open(path, 0x20000 | 0x80 | 0x1, 0x1 | 0x2) as handle:
            yield self._facts(handle)

    def read(self, path, trusted, most: int) -> Optional[bytes]:
        """What stands in a file, by the one handle its owner and list are judged on; ``None`` for one that is not ``trusted``
        or longer than ``most``."""
        import ctypes
        from ctypes import wintypes

        with self._open(path, 0x80000000) as handle:                         # GENERIC_READ
            size, got = ctypes.c_int64(), wintypes.DWORD()
            if not trusted(self._facts(handle)):
                return None
            self._must(self._kernel32.GetFileSizeEx(handle, ctypes.byref(size)))
            if size.value > most:
                return None
            buffer = ctypes.create_string_buffer(max(1, size.value))
            self._must(self._kernel32.ReadFile(handle, buffer, size.value, ctypes.byref(got), None))
            return buffer.raw[:got.value]

    def name_of(self, sid: str) -> Optional[str]:
        """The name of an account, ``None`` for one nobody knows here. A domain's is asked of its server, which may take long."""
        import ctypes
        from ctypes import wintypes

        binary, use = ctypes.c_void_p(), ctypes.c_int()
        name, domain = ctypes.create_unicode_buffer(257), ctypes.create_unicode_buffer(257)
        if not self._advapi32.ConvertStringSidToSidW(sid, ctypes.byref(binary)):
            return None
        try:
            found = self._advapi32.LookupAccountSidW(None, binary, name, ctypes.byref(wintypes.DWORD(257)), domain,
                                                     ctypes.byref(wintypes.DWORD(257)), ctypes.byref(use))
            return name.value if found else None
        finally:
            self._kernel32.LocalFree(binary)

    def _facts(self, handle) -> Facts:
        import ctypes

        descriptor = ctypes.c_void_p()
        try:
            tag = (ctypes.c_uint32 * 2)()                     # FILE_ATTRIBUTE_TAG_INFO: the attributes, the reparse tag
            self._must(self._kernel32.GetFileInformationByHandleEx(handle, 9, ctypes.byref(tag), ctypes.sizeof(tag)))
            owner, dacl = ctypes.c_void_p(), ctypes.c_void_p()
            self._code(self._advapi32.GetSecurityInfo(handle, 1, 0x1 | 0x4, ctypes.byref(owner), None, ctypes.byref(dacl), None,
                                                      ctypes.byref(descriptor)))      # SE_FILE_OBJECT; OWNER and DACL
            return Facts(bool(tag[0] & 0x10), bool(tag[0] & 0x400), _sid_at(owner.value), _acl_at(dacl.value))
        finally:
            self._kernel32.LocalFree(descriptor)

    def _described(self, sddl: str):
        """The security descriptor of an SDDL text; ``LocalFree`` it."""
        import ctypes

        descriptor = ctypes.c_void_p()
        self._must(self._advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl, 1, ctypes.byref(descriptor), None))                                                    # SDDL_REVISION_1
        return descriptor

    def make_folder(self, path, sddl: str) -> bool:
        """``False`` when something of that name is there. The owner stands in the descriptor of the CREATION: setting it
        later takes WRITE_OWNER, which nobody has on a folder an elevated process made for them."""
        return self._made(path, sddl, lambda attributes: self._kernel32.CreateDirectoryW(str(path), attributes))

    def make_file(self, path, sddl: str) -> bool:
        """As ``make_folder``, an empty file."""
        import ctypes

        def create(attributes) -> bool:
            handle = self._kernel32.CreateFileW(str(path), 0x40000000, 0x7, attributes, 1, 0x80, None)
            # GENERIC_WRITE, every sharing, CREATE_NEW, FILE_ATTRIBUTE_NORMAL
            if handle in (None, ctypes.c_void_p(-1).value):
                return False
            self._kernel32.CloseHandle(handle)
            return True
        return self._made(path, sddl, create)

    def _made(self, path, sddl: str, create) -> bool:
        import ctypes

        class SecurityAttributes(ctypes.Structure):
            _fields_ = [("length", ctypes.c_uint32), ("descriptor", ctypes.c_void_p), ("inherit", ctypes.c_int)]

        descriptor = self._described(sddl)
        try:
            if create(ctypes.byref(SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor, 0))):
                return True
            error = ctypes.WinError(ctypes.get_last_error())
            if os.path.lexists(path):            # whatever the number: 80, 183, or 5 where a folder stands in a file's place
                return False
            raise error
        finally:
            self._kernel32.LocalFree(descriptor)

    def move(self, path, new) -> None:
        """Give what stands there another name, whoever it belongs to and whatever list it has; run elevated. An administrator
        may back up and restore any file, and Windows then asks no list (FILE_FLAG_BACKUP_SEMANTICS): a rename by name does
        not say that it is for that, and is refused. One handle, on the thing itself and not on what a junction points to:
        nobody puts another one in its place in between."""
        import ctypes

        self._ask_no_list()
        handle = self._kernel32.CreateFileW(str(path), 0x10000 | 0x100000, 0x7, None, 3, 0x02000000 | 0x00200000, None)
        # DELETE, which a rename needs, and SYNCHRONIZE; the rest as in ``facts``
        if handle in (None, ctypes.c_void_p(-1).value):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            name = str(new).encode("utf-16-le")
            wanted = struct.pack("<IxxxxQI", 0, 0, len(name)) + name + bytes(4)        # FILE_RENAME_INFO, its name ended by NUL
            self._must(self._kernel32.SetFileInformationByHandle(handle, 3, wanted, len(wanted)))
        finally:
            self._kernel32.CloseHandle(handle)

    def _ask_no_list(self) -> None:
        """Switch on the two rights an elevated administrator's token has and does not use. Both: the second grants DELETE, and
        the first the FILE_READ_ATTRIBUTES every CreateFileW asks for as well. A token without them is refused later."""
        import ctypes

        token, luid = ctypes.c_void_p(), ctypes.create_string_buffer(8)
        self._must(self._advapi32.OpenProcessToken(-1, 0x20, ctypes.byref(token)))            # TOKEN_ADJUST_PRIVILEGES
        try:
            for name in ("SeBackupPrivilege", "SeRestorePrivilege"):
                self._must(self._advapi32.LookupPrivilegeValueW(None, name, luid))
                wanted = struct.pack("<I8sI", 1, luid.raw, 2)                                 # SE_PRIVILEGE_ENABLED
                self._must(self._advapi32.AdjustTokenPrivileges(token, False, wanted, 0, None, None))
        finally:
            self._kernel32.CloseHandle(token)

    def set_security(self, path, sddl: str) -> None:
        """The whole access list of ``sddl``, cut off from the folder above, and its owner if it names one; Windows hands
        the inheritable entries on to what lies in it."""
        import ctypes
        from ctypes import wintypes

        descriptor = self._described(sddl)
        try:
            owner, dacl, there, given = ctypes.c_void_p(), ctypes.c_void_p(), wintypes.BOOL(), wintypes.BOOL()
            self._must(self._advapi32.GetSecurityDescriptorOwner(descriptor, ctypes.byref(owner), ctypes.byref(given)))
            self._must(self._advapi32.GetSecurityDescriptorDacl(descriptor, ctypes.byref(there), ctypes.byref(dacl),
                                                                ctypes.byref(given)))
            what = 0x4 | 0x80000000 | (0x1 if owner else 0)          # the DACL, protected; the owner
            self._code(self._advapi32.SetNamedSecurityInfoW(str(path), 1, what, owner, None, dacl, None))
        finally:
            self._kernel32.LocalFree(descriptor)


def _sid_at(address) -> Optional[str]:
    import ctypes

    return sid_text(ctypes.string_at(address, 8 + 4 * ctypes.string_at(address, 2)[1])) if address else None


def _acl_at(address) -> Optional[list]:
    import ctypes

    return aces(ctypes.string_at(address, struct.unpack("<H", ctypes.string_at(address, 4)[2:])[0])) if address else None


SYSTEM = Windows() if sys.platform == "win32" else Posix()


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--apply-installer-acl":
        sys.exit("usage: python -X utf8 -I -m edubotics_proc.kit_calib --apply-installer-acl <kit root>")
    try:
        apply_installer_acl(sys.argv[2])
    except InTheWay as error:                    # its sentence is the last line, for the installer to show
        sys.exit(f"kit_calib: {error.__cause__}\n{error}")
    except OSError as error:
        sys.exit(f"kit_calib: {sys.argv[2]} could not be prepared: {error}")
