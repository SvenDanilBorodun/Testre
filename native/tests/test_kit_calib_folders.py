# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One calibration folder per Windows account (spec C, C4-08a acceptance 7b; Appendix 4 B6, owner R17).

The tower guard and the arm model read the arm check, so a folder counts only when nobody but its owner can have written
in it. Everywhere through the seam (``tools/fake_ntfs.py``); the Windows half of ``kit_calib`` through ctypes' real
marshalling against its functions in Python; and by two real accounts on the Windows leg
(``test_kit_acl_two_accounts.py``).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
import time

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "engine"))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import fake_dll  # noqa: E402
import fake_ntfs  # noqa: E402
from edubotics_proc import kit_calib  # noqa: E402
from edubotics_proc.kit_calib import Ace, Facts  # noqa: E402
from fake_ntfs import A, B  # noqa: E402

pytestmark = pytest.mark.depsfree
SPEC = REPO / "docs" / "specs" / "2026-11-20-native-app-firmware" / "SPEC-C-appendix-system-api.md"
USERS, EVERYONE = "S-1-5-32-545", "S-1-1-0"
TRUSTED_INSTALLER = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
MODIFY, READ = 0x1301BF, 0x1200A9


@pytest.fixture
def disk(monkeypatch):
    security = fake_ntfs.Security(A)
    monkeypatch.setattr(kit_calib, "SYSTEM", security)
    return security


@pytest.fixture
def kit(tmp_path, disk):
    """A kit root as the per-machine installer leaves it."""
    root = tmp_path / "EduBoticsStation" / "kit"
    disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(root)
    disk.account = A
    return root


def test_the_access_lists_are_the_spec_s():
    text = SPEC.read_text("utf-8")
    for sddl in (kit_calib.KIT_ROOT_SDDL, kit_calib.KIT_CALIB_SDDL, kit_calib.KIT_FILE_SDDL):
        assert f"`{sddl}`" in text


def test_what_the_access_lists_grant():
    """Read out of the constants themselves: a user of the PC may add a folder to ``calib`` and nothing else anywhere, may
    write in the kit's two files, and can delete, replace, lock away and mark nothing that is not theirs."""
    root, calib = fake_ntfs.parse(kit_calib.KIT_ROOT_SDDL), fake_ntfs.parse(kit_calib.KIT_CALIB_SDDL)
    assert root[0] == calib[0] == kit_calib.ADMINISTRATORS and root[2] and calib[2], "Administrators', and protected"
    add_file, add_folder, delete, delete_child, write_dac, write_owner = 0x2, 0x4, 0x10000, 0x40, 0x40000, 0x80000
    here = {name: [ace.mask for ace in entries if ace.sid == USERS and not ace.flags & 0x08]
            for name, (_, entries, _) in (("root", root), ("calib", calib))}
    root_mask, calib_mask = (sum({bit for mask in masks for bit in (1 << n for n in range(32)) if mask & bit})
                             for masks in here.values())
    assert root_mask == READ, "nothing can be made in it, moved into it or taken out of it"
    assert calib_mask & add_folder and not calib_mask & (add_file | delete | delete_child | write_dac | write_owner)
    below = [ace for ace in calib[1] if ace.sid == USERS and ace.flags & 0x02]
    assert [ace.mask for ace in below] == [READ], "in every account's folder the others may read, and only read"
    owner, entries, protected = fake_ntfs.parse(kit_calib.KIT_FILE_SDDL)
    (file_mask,) = [ace.mask for ace in entries if ace.sid == USERS]
    read_data, write_data, append, write_ea, write_attributes, synchronize = 0x1, 0x2, 0x4, 0x10, 0x100, 0x100000
    assert owner == kit_calib.ADMINISTRATORS and protected and file_mask & (read_data | write_data | synchronize)
    assert not file_mask & (append | write_ea | write_attributes | delete | write_dac | write_owner)


def test_an_account_gets_its_own_folder_and_every_account_a_folder_of_its_own(kit, disk):
    first = kit_calib.ensure_own_folder(kit, A, True)
    assert first == kit / "calib" / A and disk.facts(first).owner == A and kit_calib.folder_verdict(first) == "ok"
    disk.account = B
    second = kit_calib.ensure_own_folder(kit, B, True)
    assert second == kit / "calib" / B and kit_calib.folder_verdict(first) == kit_calib.folder_verdict(second) == "ok"
    disk.account = A
    assert kit_calib.ensure_own_folder(kit, A, True) == first, "the same one at every start"


def test_the_owner_is_the_account_also_when_the_app_was_started_as_administrator(kit, disk):
    """Windows gives a folder an elevated process makes to Administrators unless the descriptor of the creation says
    otherwise, and afterwards it takes a right the account does not have."""
    disk.account = kit_calib.ADMINISTRATORS
    assert disk.facts(kit_calib.ensure_own_folder(kit, A, True)).owner == A


@pytest.mark.parametrize("squatted", [1, 2, 8])
def test_a_folder_somebody_else_made_under_our_name_is_left_alone(kit, disk, squatted):
    names = [A, *(f"{A}.{number}" for number in range(2, 10))][:squatted]
    disk.account = B
    for name in names:
        disk.make_folder(kit / "calib" / name, "")
        (kit / "calib" / name / "forged").write_text("B's")
    disk.account = A
    own = kit_calib.ensure_own_folder(kit, A, True)
    assert own.name == f"{A}.{squatted + 1}" and kit_calib.folder_verdict(own) == "ok"
    for name in names:
        assert kit_calib.folder_verdict(kit / "calib" / name) == "owner_mismatch"
        assert os.listdir(kit / "calib" / name) == ["forged"]


def test_all_nine_names_taken_is_a_refusal(kit, disk):
    disk.account = B
    for name in [A, *(f"{A}.{number}" for number in range(2, 10))]:
        disk.make_folder(kit / "calib" / name, "")
    disk.account = A
    with pytest.raises(kit_calib.Blocked):
        kit_calib.ensure_own_folder(kit, A, True)
    assert len(os.listdir(kit / "calib")) == 9


# What a folder in a real profile, or under a school's image, can hand down to what is made in it.
TEACHERS = "S-1-5-21-1111111111-222222222-333333333-1105"
ABOVE = {"Windows' own profile": "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;" + A + ")",
         "Python's mode 0o700 (CPython, posixmodule.c)": "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;OW)",
         "a teachers' group that may write": f"D:P(A;OICI;FA;;;SY)(A;OICI;0x1301bf;;;{TEACHERS})(A;OICI;FA;;;{A})",
         "a data disk's root": "D:P(A;OICI;FA;;;BA)(A;OICI;0x1301bf;;;S-1-5-11)(A;OICI;0x1200a9;;;BU)",
         "the maker's primary group": "D:P(A;OICIIO;FA;;;CO)(A;OICIIO;FA;;;S-1-3-1)", "nobody at all": "D:P"}


@pytest.mark.parametrize("above", ABOVE.values(), ids=ABOVE)
@pytest.mark.parametrize("shared", [False, True])
def test_what_lies_above_decides_nothing_about_our_own_folder(tmp_path, disk, above, shared):
    """A false „blocked“ locks a class out, and one entry a school's image hands down would be enough. So the folder has
    its own list from its first moment: no entry from above ever stands in it, and nobody has a moment to write in it."""
    disk.make_folder(tmp_path / "profile", above)
    kit = tmp_path / "profile" / "EduBoticsStation" / "kit"
    (kit / "calib").mkdir(parents=True)
    own = kit_calib.ensure_own_folder(kit, A, shared)
    assert own == kit / "calib" / A and kit_calib.folder_verdict(own) == "ok" and os.listdir(kit / "calib") == [A]
    entries = disk.facts(own).dacl
    assert {ace.sid for ace in entries} == {A, kit_calib.ADMINISTRATORS, kit_calib.LOCAL_SYSTEM, *([USERS] if shared else [])}
    assert not [ace for ace in entries if ace.sid == USERS and ace.mask & ~READ], "the others of the PC may only read"
    disk.grant(own, TEACHERS, MODIFY, 3)
    assert kit_calib.ensure_own_folder(kit, A, shared) == own and disk.facts(own).dacl == entries, "and is put back whole"


def test_a_refusal_says_which_entry_it_was(kit, disk, monkeypatch):
    """„Bitte die IT ansprechen“ alone helps no IT."""
    disk.account = B
    disk.make_folder(kit / "calib" / A, "")
    disk.account = A
    disk.make_folder(kit / "calib" / f"{A}.2", f"O:{A}D:P(A;OICI;0x1301bf;;;{TEACHERS})(A;OICI;FA;;;BA)")

    def refused(path, sddl):
        raise PermissionError(5, "Zugriff verweigert")
    monkeypatch.setattr(disk, "set_security", refused)
    with pytest.raises(kit_calib.Blocked) as blocked:
        kit_calib.ensure_own_folder(kit, A, True)
    first, second = str(blocked.value).split(" | ")
    assert first == f"{kit / 'calib'}: {A}: owner_mismatch, owner {B}"
    assert second.startswith(f".2: dacl, and the list cannot be set: PermissionError 5, owner {A}")
    assert "in the way: " in second
    way = second.partition("in the way: ")[2]
    assert f"{TEACHERS} may 0x1301bf" in way and kit_calib.ADMINISTRATORS not in way, "whom the IT has to look at"


def test_nine_foreign_folders_are_one_short_line(kit, disk):
    """It was 9 000 characters of the same access list, and a red test's name was lost behind it on GitHub."""
    disk.account = B
    for name in (A, *(f"{A}.{number}" for number in range(2, 10))):
        disk.make_folder(kit / "calib" / name, f"O:{B}")
    disk.account = A
    with pytest.raises(kit_calib.Blocked) as blocked:
        kit_calib.ensure_own_folder(kit, A, True)
    assert str(blocked.value) == f"{kit / 'calib'}: {A}, " + ", ".join(f".{n}" for n in range(2, 10)) + f": owner_mismatch, owner {B}"


def test_the_next_name_is_for_a_folder_that_is_not_ours(kit, disk, monkeypatch):
    """Ours that cannot be repaired, or a disk that is full, is no reason to make eight more."""
    own = kit_calib.ensure_own_folder(kit, A, True)
    disk.grant(own, USERS, MODIFY)

    def refused(path, sddl):
        raise PermissionError(5, "Zugriff verweigert")
    monkeypatch.setattr(disk, "set_security", refused)
    with pytest.raises(kit_calib.Blocked):
        kit_calib.ensure_own_folder(kit, A, True)
    assert os.listdir(kit / "calib") == [A]

    def full(path, sddl):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(kit_calib, "PATIENCE_S", 0.1)
    monkeypatch.setattr(disk, "make_folder", full)
    with pytest.raises(kit_calib.Blocked) as blocked:
        kit_calib.ensure_own_folder(kit, A, True)
    assert "OSError 28" in str(blocked.value) and str(blocked.value).count(" | ") == 0


def test_a_moment_in_which_our_folder_cannot_be_asked_costs_a_moment(kit, disk, monkeypatch):
    """A scanner, a backup: with a name each time, a start would lose its arm check for a day."""
    own, asked, facts = kit_calib.ensure_own_folder(kit, A, True), [], disk.facts

    def busy(path):
        asked.append(path)
        if len(asked) < 4:
            raise PermissionError(5, "Zugriff verweigert")
        return facts(path)
    monkeypatch.setattr(disk, "facts", busy)
    assert kit_calib.ensure_own_folder(kit, A, True) == own and os.listdir(kit / "calib") == [A]


WRITES = {"write data": 0x2, "append or add a folder": 0x4, "write attributes": 0x100, "write extended attributes": 0x10,
          "delete": 0x10000, "delete a child": 0x40, "change permissions": 0x40000, "take the owner": 0x80000,
          "generic write": 0x40000000, "generic all": 0x10000000, "a right nobody knows": 0x02000000, "modify": MODIFY}


@pytest.mark.parametrize("mask", WRITES.values(), ids=WRITES)
@pytest.mark.parametrize("sid, flags", [(USERS, 0), (EVERYONE, 0), (B, 0x03), (USERS, 0x09), (USERS, 0x0B)])
def test_a_folder_others_may_change_is_not_trusted(kit, disk, mask, sid, flags):
    """Also an entry for what is made in it later (inherit-only): the arm check is made in it later."""
    own = kit_calib.ensure_own_folder(kit, A, True)
    disk.grant(own, sid, mask, flags)
    assert kit_calib.folder_verdict(own) == "dacl"


@pytest.mark.parametrize("facts, verdict", [
    ({"reparse": True}, "reparse"), ({"folder": False}, "reparse"), ({"owner": None}, "owner_unreadable"),
    ({"owner": B}, "owner_mismatch"), ({"owner": kit_calib.ADMINISTRATORS}, "owner_mismatch"), ({"dacl": None}, "dacl"),
    ({"dacl": [Ace(9, 0, READ, USERS)]}, "dacl"), ({"dacl": [Ace(0, 0, MODIFY, kit_calib.CREATOR_OWNER)]}, "dacl"),
    ({"dacl": [Ace(0, 0x0B, MODIFY, "S-1-3-1")]}, "dacl"),                             # CREATOR GROUP: „Domain Users“
    ({"dacl": [Ace(0, 3, 0x1F01FF, "S-1-3-4")]}, "ok"),                                 # OWNER RIGHTS is the owner
    ({"dacl": []}, "ok"), ({"dacl": [Ace(1, 0, 0x1F01FF, USERS)]}, "ok"),
    ({"dacl": [Ace(0, 0x0B, MODIFY, kit_calib.CREATOR_OWNER)]}, "ok"),
    ({"dacl": [Ace(0, 3, 0x1F01FF, sid) for sid in (A, kit_calib.ADMINISTRATORS, kit_calib.LOCAL_SYSTEM)]}, "ok"),
    ({"dacl": [Ace(0, 3, READ, USERS), Ace(0, 0x0B, 0xA0000000, USERS)]}, "ok")])
def test_each_verdict(kit, disk, facts, verdict):
    own = kit_calib.ensure_own_folder(kit, A, True)
    disk.change(own, **facts)
    assert kit_calib.folder_verdict(own) == verdict


@pytest.mark.parametrize("name", ["calibration", "S-1", "S-1-5-21-1.1", "S-1-5-21-1.10", "S-1-5-21-1.2.2", " " + A, A + " ",
                                  "s-1-5-21-1", f"{A}.bak", "S-1-5-21-１"])
def test_a_name_that_is_no_account_s_is_not_even_looked_at(kit, disk, monkeypatch, name):
    monkeypatch.setattr(disk, "facts", lambda path: pytest.fail("it was opened"))
    assert kit_calib.folder_verdict(kit / "calib" / name) == "name"


def test_a_folder_that_cannot_be_asked_is_not_trusted(kit, disk, monkeypatch):
    own = kit_calib.ensure_own_folder(kit, A, True)

    def refused(path):
        raise PermissionError(5, "Zugriff verweigert")
    monkeypatch.setattr(disk, "facts", refused)
    assert kit_calib.folder_verdict(own) == "owner_unreadable"


def test_an_own_folder_with_a_loosened_access_list_is_repaired(kit, disk):
    own = kit_calib.ensure_own_folder(kit, A, True)
    (own / "arm_check.json").write_text("A's")
    disk.grant(own, USERS, MODIFY, 3)
    assert kit_calib.ensure_own_folder(kit, A, True) == own
    assert kit_calib.folder_verdict(own) == "ok" and (own / "arm_check.json").read_text() == "A's"


def test_a_repair_that_changed_nothing_is_none(kit, disk, monkeypatch):
    """A disk that takes the call and keeps no list: the folder is judged again, never believed."""
    own = kit_calib.ensure_own_folder(kit, A, True)
    disk.grant(own, USERS, MODIFY, 3)
    monkeypatch.setattr(disk, "set_security", lambda path, sddl: None)
    with pytest.raises(kit_calib.Blocked, match="dacl"):
        kit_calib.ensure_own_folder(kit, A, True)


def test_an_account_nobody_can_name_any_more_is_still_the_owner(kit, disk):
    """A deleted account, a domain out of reach: the SID is compared, never a name."""
    gone = "S-1-12-1-111111111-2222222222-3333333333-444444444"          # an Entra account's
    disk.account = gone
    assert kit_calib.folder_verdict(kit_calib.ensure_own_folder(kit, gone, True)) == "ok"


def test_the_untrusted_folders_are_counted_with_their_reasons(kit, disk):
    kit_calib.ensure_own_folder(kit, A, True)
    (kit / "calib" / "alt").mkdir()
    disk.account = B
    disk.make_folder(kit / "calib" / f"{A}.2", "")
    assert kit_calib.untrusted_folders(kit) == [(f"{A}.2", "owner_mismatch"), ("alt", "name")]
    assert kit_calib.untrusted_folders(kit / "nowhere") == []


# ── a data root the school's IT chose ─────────────────────────────────────────────────────────────────────────

def test_a_private_folder_is_the_account_s_alone(tmp_path, disk):
    path = tmp_path / "Daten" / "max"
    assert kit_calib.ensure_private_folder(path, A) and kit_calib.ensure_private_folder(path, A)
    facts = disk.facts(path)
    assert facts.owner == A and {ace.sid for ace in facts.dacl} == {A, kit_calib.ADMINISTRATORS, kit_calib.LOCAL_SYSTEM}


def test_a_private_folder_somebody_else_made_or_may_write_in_is_none(tmp_path, disk):
    path = tmp_path / "max"
    disk.account = B
    disk.make_folder(path, "")
    disk.account = A
    assert not kit_calib.ensure_private_folder(path, A)
    disk.change(path, owner=kit_calib.ADMINISTRATORS, dacl=[Ace(0, 3, MODIFY, A)])
    assert kit_calib.ensure_private_folder(path, A), "the IT made it and gave it to the account"
    for admins in (f"{TEACHERS.rpartition('-')[0]}-512", f"{TEACHERS.rpartition('-')[0]}-519", TRUSTED_INSTALLER, "S-1-3-4"):
        disk.grant(path, admins, 0x1F01FF, 3)
        assert kit_calib.ensure_private_folder(path, A), "administrators under another name, and the owner"
    for other in (USERS, TEACHERS, f"{TEACHERS.rpartition('-')[0]}-513", "S-1-5-32-551", "S-1-15-2-1"):
        there = disk.facts(path).dacl
        disk.grant(path, other, MODIFY, 3)
        assert not kit_calib.ensure_private_folder(path, A)
        assert f"in the way: {other} may 0x1301bf" in kit_calib.described(path, A)
        disk.change(path, dacl=there)
    disk.change(path, dacl=[], reparse=True)
    assert not kit_calib.ensure_private_folder(path, A)


@pytest.mark.parametrize("sid", ["S-1-1-0", "S-1-5-11", USERS, "S-1-5-4", "S-1-2-0", "S-1-5-32-546",
                                 "S-1-5-21-1111111111-222222222-333333333-513", "S-1-5-21-1111111111-222222222-333333333-514"])
@pytest.mark.parametrize("mask", [READ, 0x80000000], ids=["read", "generic read"])
@pytest.mark.parametrize("ours", [True, False])
def test_a_private_folder_is_not_everybody_s_to_read(tmp_path, disk, sid, ours, mask):
    """Recordings of children lie in it. One of our own is closed; one the IT made is not used while whoever has an account
    can read in it. A group the IT named, the teachers', is the IT's decision."""
    path = tmp_path / "max"
    disk.make_folder(path, "")
    disk.change(path, owner=A if ours else kit_calib.ADMINISTRATORS, dacl=[Ace(0, 3, 0x1F01FF, A), Ace(0, 3, mask, sid)])
    assert kit_calib.ensure_private_folder(path, A) is ours
    assert not [ace for ace in disk.facts(path).dacl if ace.sid == sid] or not ours
    if not ours:
        assert f"in the way: {sid} may {mask:#x}" in kit_calib.described(path, A, private=True)
        disk.change(path, dacl=[Ace(0, 3, 0x1F01FF, A), Ace(0, 3, READ, TEACHERS)])
        assert kit_calib.ensure_private_folder(path, A)


def test_a_folder_that_gives_no_answer_is_not_moved_away(kit, disk, monkeypatch):
    """Everything this account has measured lies in it. Whose it is could not be asked just then: that is no verdict."""
    disk.account = A
    inside = kit_calib.ensure_own_folder(kit, A, True) / "calibration"
    inside.mkdir()
    (inside / "arm_check.json").write_text("{}")
    facts, answers = disk.facts, [False, True, False, True]      # the second is ``set_security``'s own

    def asked(path):
        if Path(path) == inside and answers and not answers.pop(0):
            raise PermissionError(13, "held", str(path))
        return facts(path)
    monkeypatch.setattr(disk, "facts", asked)
    kit_calib.ensure_own_folder(kit, A, True)
    assert not answers and os.listdir(inside) == ["arm_check.json"] and os.listdir(inside.parent) == ["calibration"]


def test_a_private_folder_of_our_own_that_is_open_is_closed(tmp_path, disk):
    """Made by hand under ``D:\\``, where every account may change what lies there."""
    path = tmp_path / "max"
    disk.make_folder(path, "")
    disk.grant(path, "S-1-5-11", MODIFY, 3)
    assert kit_calib.ensure_private_folder(path, A)
    assert not [ace for ace in disk.facts(path).dacl if ace.sid == "S-1-5-11"] and disk.facts(path).owner == A


def test_a_private_folder_that_cannot_be_made_is_none(tmp_path, disk):
    (tmp_path / "file").write_text("")
    assert not kit_calib.ensure_private_folder(tmp_path / "file" / "max", A)


# ── the installer ────────────────────────────────────────────────────────────────────────────────────────────

def aside_of(path: Path) -> list:
    return [name for name in os.listdir(path.parent) if name.startswith(path.name + ".untrusted-")]


def test_nobody_can_take_the_names_the_installer_moves_things_to(tmp_path, disk):
    """Any user makes folders in %ProgramData%: with a hundred of the right names the installation of a school stopped."""
    root = tmp_path / "EduBoticsStation" / "kit"
    disk.account = B
    disk.make_folder(root.parent, "")
    for number in range(120):
        disk.make_folder(tmp_path / f"EduBoticsStation.untrusted-{number}", "")
    disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(root)
    assert disk.facts(root.parent).owner == kit_calib.ADMINISTRATORS and len(aside_of(root.parent)) == 121


def test_the_installer_makes_the_three_folders_administrators_own(kit, disk):
    for path in (kit.parent, kit, kit / "calib"):
        facts = disk.facts(path)
        assert facts.owner == kit_calib.ADMINISTRATORS and facts.folder and not facts.reparse
    assert not [ace for ace in disk.facts(kit.parent).dacl if ace.sid == USERS and ace.mask & ~READ]


def test_the_installer_makes_the_kit_s_two_files(kit, disk):
    """No account may make them: whoever did could give them a list of his own."""
    for name in ("owner.lock", "kit.json"):
        facts = disk.facts(kit / name)
        assert facts == Facts(False, False, kit_calib.ADMINISTRATORS, fake_ntfs.parse(kit_calib.KIT_FILE_SDDL)[1])
        assert (kit / name).stat().st_size == kit_calib.KIT_FILE_MAX, "a full disk never stops a change"
    assert sorted(os.listdir(kit)) == ["calib", "kit.json", "owner.lock"]


@pytest.mark.parametrize("how", ["an older one", "marked read-only", "a link", "a second name of a file of the PC", "a folder"])
@pytest.mark.parametrize("name", ["owner.lock", "kit.json"])
def test_the_installer_takes_over_what_stands_in_a_file_s_place(tmp_path, kit, disk, name, how):
    """What a user made is moved aside, never repaired: its maker may hold it open. Nothing of what it says goes along, and
    what a link or a second name points at gets neither the kit's open list nor a reader."""
    path, victim = kit / name, tmp_path / "Passwort.txt"
    victim.write_text("geheim")
    path.unlink()
    del disk.facts_of[str(path)]
    disk.account = B
    if how == "a link":
        os.symlink(victim, path) if os.name == "posix" else fake_ntfs.link(path, tmp_path)         # a junction on Windows
        disk.facts_of[str(path)] = Facts(False, True, B, [])
    elif how.startswith("a second name"):
        os.link(victim, path)
        disk.facts_of[str(path)] = Facts(False, False, kit_calib.ADMINISTRATORS, [])
    elif how == "a folder":
        disk.make_folder(path, "")
    else:
        path.write_text('{"wrist_camera": true}')
        path.chmod(0o444 if how == "marked read-only" else 0o644)
        disk.facts_of[str(path)] = Facts(False, False, B, [Ace(0, 0, 0x1F01FF, B)])
    disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(kit)
    assert disk.facts(path).owner == kit_calib.ADMINISTRATORS and disk.facts(path).dacl == fake_ntfs.parse(
        kit_calib.KIT_FILE_SDDL)[1] and len(aside_of(path)) == 1
    assert path.read_bytes() == b" " * kit_calib.KIT_FILE_MAX
    assert victim.read_text() == "geheim" and str(victim) not in disk.facts_of
    path.write_bytes(b"ours")
    kit_calib.apply_installer_acl(kit)
    assert path.read_bytes() == b"ours" and len(aside_of(path)) == 1, "an update keeps what is ours"


@pytest.mark.parametrize("which", ["kit", "calib", "owner.lock"])
def test_the_installer_takes_over_what_a_user_shut_to_everybody(tmp_path, kit, disk, monkeypatch, which):
    """Its owner cannot even be read by an administrator: that is no reason to stop the installation of a school. What
    this disk cannot say is whether Windows lets him move it: ``StandInWindows`` below, and the probe on the leg."""
    path, facts, renamed, move = kit if which == "kit" else kit / which, disk.facts, [], disk.move

    def shut(asked):
        if Path(asked) == path and not renamed:
            raise PermissionError(5, "Zugriff verweigert")
        return facts(asked)

    def noted(old, new):
        renamed.append(old)
        move(old, new)
    monkeypatch.setattr(disk, "facts", shut)
    monkeypatch.setattr(disk, "move", noted)
    disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(kit)
    assert renamed == [path] and facts(path).owner == kit_calib.ADMINISTRATORS


def test_what_no_administrator_can_move_ends_the_installation_with_what_to_do(tmp_path, kit, disk, monkeypatch):
    """A program of that user has a file in it open: Windows moves no such folder, whoever asks."""
    def held(old, new):
        raise PermissionError(5, "Zugriff verweigert")
    disk.change(kit, owner=B)
    monkeypatch.setattr(disk, "move", held)
    disk.account = kit_calib.ADMINISTRATORS
    with pytest.raises(kit_calib.InTheWay) as said:
        kit_calib.apply_installer_acl(kit)
    assert str(said.value) == kit_calib.IN_THE_WAY_DE.format(path=kit)


@pytest.mark.parametrize("facts, verdict", [
    ({}, "ok"), ({"owner": B}, "owner_mismatch"), ({"owner": kit_calib.ADMINISTRATORS}, "ok"),
    ({"owner": kit_calib.LOCAL_SYSTEM}, "ok"), ({"owner": None}, "owner_mismatch"), ({"dacl": [Ace(0, 0, MODIFY, USERS)]}, "dacl"), ({"dacl": None}, "dacl"), ({"reparse": True}, "reparse"),
    ({"folder": True}, "reparse")])
def test_a_file_in_a_folder_is_judged_by_itself(kit, disk, facts, verdict):
    """One that is moved in keeps the list it had: the folder's own „ok“ says nothing about it. Administrators' is what an app
    writes that was started with their rights; nobody else can give them a file."""
    own = kit_calib.ensure_own_folder(kit, A, True)
    check = own / "arm_check.json"
    check.write_text("{}")
    disk.facts_of[str(check)] = Facts(False, False, A, [Ace(0, 0x10, 0x1F01FF, A)])._replace(**facts)
    assert kit_calib.file_verdict(check, A) == verdict and kit_calib.folder_verdict(own) == "ok"
    assert kit_calib.file_verdict(own / "nowhere", A) == "owner_unreadable"


def test_the_installer_unmarks_a_file_of_its_own(kit, disk, monkeypatch):
    """An administrator's „Schreibgeschützt“ on ``kit.json``: no account could write in it, nor take the mark away."""
    (kit / "kit.json").chmod(0o444)
    disk.account, done = kit_calib.ADMINISTRATORS, []
    unmark, set_security = os.chmod, disk.set_security
    monkeypatch.setattr(disk, "set_security", lambda path, sddl: done.append("list") or set_security(path, sddl))
    monkeypatch.setattr(kit_calib.os, "chmod", lambda path, mode: done.append("mark") or unmark(path, mode))
    kit_calib.apply_installer_acl(kit)
    assert (kit / "kit.json").stat().st_mode & 0o200
    assert done == ["list", "mark"] * 5, "the list first: with an old one that names nobody the mark cannot be taken away"


def test_the_installer_keeps_what_is_there_when_it_runs_again(kit, disk):
    own = kit_calib.ensure_own_folder(kit, A, True)
    disk.change(kit, dacl=[])
    disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(kit)
    assert own.is_dir() and (kit / "kit.json").exists() and len(os.listdir(kit.parent.parent)) == 1
    assert disk.facts(kit).dacl == fake_ntfs.parse(kit_calib.KIT_ROOT_SDDL)[1]


@pytest.mark.parametrize("which", ["parent", "kit", "calib", "a link", "a file"])
def test_the_installer_never_repairs_a_folder_a_user_made_first(tmp_path, disk, which):
    """Its maker may hold it open with every right, and such a handle keeps them whatever the access list says later. So
    it is moved out of the way and a new one is made."""
    root = tmp_path / "EduBoticsStation" / "kit"
    disk.account = kit_calib.ADMINISTRATORS
    if which in ("kit", "calib"):
        disk.make_folder(root.parent, kit_calib.KIT_ROOT_SDDL)
    if which == "calib":
        disk.make_folder(root, kit_calib.KIT_ROOT_SDDL)
    disk.account = B
    squatted = {"kit": root, "calib": root / "calib"}.get(which, root.parent)
    if which == "a link":
        (tmp_path / "elsewhere").mkdir()
        fake_ntfs.link(squatted, tmp_path / "elsewhere")
    elif which == "a file":
        squatted.write_text("B's")
        disk.facts_of[str(squatted)] = Facts(False, False, B, [])
    else:
        disk.make_folder(squatted, "")
        (squatted / "forged").write_text("B's")
    disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(root)
    assert disk.facts(squatted).owner == kit_calib.ADMINISTRATORS and not fake_ntfs.is_link(squatted)
    assert not (squatted / "forged").exists() and not (tmp_path / "elsewhere" / "kit").exists()
    assert len(aside_of(squatted)) == 1


@pytest.mark.skipif(os.name != "posix" or os.getuid() == 0, reason="a folder nobody may rename, by its mode")
def test_the_installer_s_command_says_in_german_what_is_in_its_way(tmp_path):
    """The per-machine installer (C7-01) shows the last line and ends."""
    above = tmp_path / "ProgramData"
    (above / "EduBoticsStation").mkdir(parents=True)
    above.chmod(0o555)
    try:
        run = subprocess.run([sys.executable, "-m", "edubotics_proc.kit_calib", "--apply-installer-acl",
                              str(above / "EduBoticsStation" / "kit")], cwd=Path(kit_calib.__file__).parents[1], capture_output=True, text=True, timeout=60)
    finally:
        above.chmod(0o755)
    cause, sentence = run.stderr.splitlines()
    assert run.returncode == 1 and sentence == kit_calib.IN_THE_WAY_DE.format(path=above / "EduBoticsStation")
    assert cause.startswith("kit_calib: [Errno 13]")


@pytest.mark.skipif(os.name == "posix" and os.getuid() == 0, reason="root is an administrator")
def test_the_installer_s_command_without_an_administrator_s_rights(tmp_path):
    """The per-machine installer runs it elevated (C7-01), as the Windows leg's administrator does; anybody else gets one
    line and exit 1."""
    file = Path(kit_calib.__file__)
    module = (f"import runpy, sys; sys.path.insert(0, {str(file.parents[1])!r}); sys.argv[1:] = sys.argv[1:]; "
              "runpy.run_module('edubotics_proc.kit_calib', run_name='__main__', alter_sys=True)")
    root = tmp_path / "EduBoticsStation" / "kit"
    for command in (["-c", module], [str(file)]):
        run = subprocess.run([sys.executable, "-X", "utf8", "-I", *command, "--apply-installer-acl", str(root)],
                             capture_output=True, text=True, timeout=60)
        assert run.returncode == 1 and len(run.stderr.splitlines()) == 1 and "could not be prepared" in run.stderr, run
    assert not (root / "calib").exists()


# ── Windows' own bytes ───────────────────────────────────────────────────────────────────────────────────────

def sid_bytes(sid: str) -> bytes:
    _, revision, authority, *rest = sid.split("-")
    return (struct.pack("<BB", int(revision), len(rest)) + int(authority).to_bytes(6, "big")
            + b"".join(struct.pack("<I", int(part)) for part in rest))


def acl_bytes(entries) -> bytes:
    body = b""
    for kind, flags, mask, sid in entries:
        ace = struct.pack("<I", mask) + sid_bytes(sid)
        body += struct.pack("<BBH", kind, flags, 4 + len(ace)) + ace
    return struct.pack("<BBHHH", 2, 0, 8 + len(body), len(entries), 0) + body


@pytest.mark.parametrize("sid", [A, B, USERS, EVERYONE, kit_calib.CREATOR_OWNER, kit_calib.LOCAL_SYSTEM,
                                 "S-1-12-1-4294967295-0-1-2"])
def test_a_sid_is_read_from_its_bytes(sid):
    assert kit_calib.sid_text(sid_bytes(sid) + b"what follows it") == sid


def test_an_access_list_is_read_from_its_bytes():
    entries = [Ace(0, 3, 0x1F01FF, A), Ace(1, 0x10, 2, USERS)]
    assert kit_calib.aces(acl_bytes(entries)) == entries
    assert kit_calib.aces(acl_bytes([])) == []


def test_an_entry_of_another_kind_is_kept_by_its_kind_alone():
    """An object or callback entry has other fields in front of its SID: nobody guesses what it grants."""
    other = struct.pack("<BBH", 9, 0, 12) + b"\xff" * 8
    data = acl_bytes([Ace(0, 0, READ, USERS)])
    data = struct.pack("<BBHHH", 2, 0, len(data) + 12, 2, 0) + data[8:] + other
    assert [ace.kind for ace in kit_calib.aces(data)] == [0, 9]


class StandInWindows(fake_dll.FakeDll):
    """What ``kernel32.dll`` and ``advapi32.dll`` do for ``kit_calib.Windows``."""

    HANDLE = 0x7FFB_0000_1234

    def __init__(self) -> None:
        self.paths = {}                       # path -> [attributes, owner bytes, acl bytes or None]
        self.contents = {}
        self.calls, self.open, self.memory = [], [], {}
        self.shut, self.privileges, self.has = set(), set(), set(self.GRANTS)               # an administrator's token

    def _held(self, data: bytes) -> int:
        import ctypes

        buffer = ctypes.create_string_buffer(data, len(data))
        self.memory[ctypes.addressof(buffer)] = buffer
        return ctypes.addressof(buffer)

    def do_CreateFileW(self, path, access, share, security, creation, flags, template):
        import ctypes

        if creation == 1:                     # CREATE_NEW
            if path in self.paths:
                self.last_error = 5 if self.paths[path][0] & 0x10 else 80        # Windows' own two numbers (run 51448699529)
                return ctypes.c_void_p(-1).value
            _, _, sid, acl = self._described(struct.unpack("<IxxxxQi", ctypes.string_at(security, 20))[1])
            self.paths[path] = [0x80, sid, acl]
            self.open.append(path)
            return self.HANDLE
        self.calls.append(("CreateFileW", path, access, share, creation, flags))
        if path not in self.paths:
            self.last_error = 2
            return ctypes.c_void_p(-1).value
        if path in self.shut and (access | 0x100080) & ~(self.granted() if flags & 0x02000000 else 0):
            self.last_error = 5               # it always asks for SYNCHRONIZE and FILE_READ_ATTRIBUTES as well
            return ctypes.c_void_p(-1).value
        self.open.append(path)
        return self.HANDLE

    # Microsoft's „Privilege Constants“, whatever the list of a file says: FILE_GENERIC_READ, READ_CONTROL and FILE_TRAVERSE;
    # FILE_GENERIC_WRITE, WRITE_DAC, WRITE_OWNER and DELETE
    GRANTS = {"SeBackupPrivilege": 0x1200A9, "SeRestorePrivilege": 0x1F0116}

    def granted(self) -> int:
        rights = 0
        for name in self.privileges:
            rights |= self.GRANTS[name]
        return rights

    def do_OpenProcessToken(self, process, access, token):
        assert (process, access) == (2 ** 64 - 1, 0x20)                    # this process; TOKEN_ADJUST_PRIVILEGES
        token[0] = self.HANDLE
        self.open.append("token")
        return 1

    def do_LookupPrivilegeValueW(self, system, name, luid):
        import ctypes

        ctypes.memmove(luid, struct.pack("<Q", 0x1_0000_0000 + sorted(self.GRANTS).index(name)), 8)
        return 1

    def do_AdjustTokenPrivileges(self, token, all_of_them, new, length, old, returned):
        import ctypes

        assert (token, all_of_them, old, returned) == (self.HANDLE, 0, None, None)
        count, luid, attributes = struct.unpack("<IQI", ctypes.string_at(new, 16))
        assert (count, attributes) == (1, 2)                                                # SE_PRIVILEGE_ENABLED
        name = sorted(self.GRANTS)[luid - 0x1_0000_0000]
        self.privileges |= {name} & self.has
        self.last_error = 0 if name in self.has else 1300                                   # a success all the same
        return 1

    def do_SetFileInformationByHandle(self, handle, kind, buffer, size):
        import ctypes

        assert (handle, kind) == (self.HANDLE, 3)
        data = ctypes.string_at(buffer, size)
        replace, root, length = struct.unpack_from("<IxxxxQI", data)
        assert (replace, root) == (0, 0) and size >= 24 + length and data[20 + length:22 + length] == b"\0\0"
        self.paths[data[20:20 + length].decode("utf-16-le")] = self.paths.pop(self.open[-1])
        return 1

    def do_GetFileInformationByHandleEx(self, handle, kind, buffer, size):
        import ctypes

        assert (handle, kind, size) == (self.HANDLE, 9, 8)
        ctypes.memmove(buffer, struct.pack("<II", self.paths[self.open[-1]][0], 0xA0000003), 8)
        return 1

    def do_GetSecurityInfo(self, handle, kind, wanted, owner, group, dacl, sacl, descriptor):
        assert (handle, kind, wanted) == (self.HANDLE, 1, 0x5) and not group and not sacl
        _, sid, acl = self.paths[self.open[-1]]
        whole = self._held(sid + (acl or b""))
        descriptor[0] = whole
        owner[0] = whole
        dacl[0] = whole + len(sid) if acl is not None else None
        return 0

    def do_GetFileSizeEx(self, handle, size):
        import ctypes

        ctypes.memmove(size, struct.pack("<q", len(self.contents[self.open[-1]])), 8)
        return 1

    def do_ReadFile(self, handle, buffer, length, got, overlapped):
        import ctypes

        assert handle == self.HANDLE and not overlapped
        self.calls.append(("ReadFile", self.open[-1], length))
        data = self.contents[self.open[-1]][:length]
        ctypes.memmove(buffer, data, len(data))
        ctypes.memmove(got, struct.pack("<I", len(data)), 4)
        return 1

    def do_ConvertStringSidToSidW(self, sid, binary):
        if not sid.startswith("S-1-"):
            return 0
        binary[0] = self._held(sid_bytes(sid))
        return 1

    def do_LookupAccountSidW(self, system, binary, name, name_size, domain, domain_size, use):
        import ctypes

        assert system is None and all(ctypes.string_at(size, 4) == struct.pack("<I", 257) for size in (name_size, domain_size))
        if self.memory[binary].raw != sid_bytes(A):
            self.last_error = 1332                                                          # ERROR_NONE_MAPPED
            return 0
        ctypes.memmove(name, ctypes.create_unicode_buffer("Jörg"), 5 * ctypes.sizeof(ctypes.c_wchar))
        return 1

    def do_CloseHandle(self, handle):
        assert handle == self.HANDLE
        self.open.pop()
        return 1

    def do_LocalFree(self, address):
        if address:
            del self.memory[address]                       # KeyError: freed twice, or never handed out
        return None

    def do_ConvertStringSecurityDescriptorToSecurityDescriptorW(self, sddl, revision, descriptor, size):
        assert revision == 1
        owner, dacl, _ = fake_ntfs.parse(sddl)
        sid = sid_bytes(owner) if owner else b""
        descriptor[0] = self._held(struct.pack("<I", len(sid)) + sid + (acl_bytes(dacl) if dacl is not None else b""))
        return 1

    def _described(self, descriptor) -> tuple:
        data = self.memory[descriptor].raw
        (length,) = struct.unpack_from("<I", data)
        return descriptor + 4, descriptor + 4 + length if len(data) > 4 + length else None, data[4:4 + length], data[4 + length:]

    def do_GetSecurityDescriptorOwner(self, descriptor, owner, given):
        address, _, sid, _ = self._described(descriptor)
        owner[0] = address if sid else None
        return 1

    def do_GetSecurityDescriptorDacl(self, descriptor, there, dacl, given):
        dacl[0], there[0] = self._described(descriptor)[1], 1
        return 1

    def do_CreateDirectoryW(self, path, attributes):
        import ctypes

        length, descriptor, inherit = struct.unpack("<IxxxxQi", ctypes.string_at(attributes, 20))
        assert (length, inherit) == (24, 0)
        if path in self.paths:
            self.last_error = 183
            return 0
        if path.endswith("full"):
            self.last_error = 112
            return 0
        _, _, sid, acl = self._described(descriptor)
        self.paths[path] = [0x10, sid, acl or acl_bytes([])]
        return 1

    def do_SetNamedSecurityInfoW(self, path, kind, what, owner, group, dacl, sacl):
        import ctypes

        assert kind == 1 and not group and not sacl
        entry = self.paths[path]
        if what & 1:
            entry[1] = ctypes.string_at(owner, 8 + 4 * ctypes.string_at(owner, 2)[1])
        entry[2] = ctypes.string_at(dacl, struct.unpack("<H", ctypes.string_at(dacl, 4)[2:])[0])
        self.calls.append(("SetNamedSecurityInfoW", path, what))
        return 0 if path != "refused" else 5


@pytest.fixture
def windows(monkeypatch):
    stand_in = StandInWindows().install(monkeypatch)
    monkeypatch.setattr(kit_calib.os.path, "lexists", lambda path: path in stand_in.paths)
    return stand_in, kit_calib.Windows()


def test_the_windows_half_asks_one_handle_and_frees_what_it_was_given(windows):
    stand_in, system = windows
    entries = [Ace(0, 3, 0x1F01FF, A), Ace(0, 0x0B, MODIFY, kit_calib.CREATOR_OWNER)]
    stand_in.paths = {"folder": [0x10, sid_bytes(A), acl_bytes(entries)], "junction": [0x410, sid_bytes(B), None],
                      "file": [0x80, sid_bytes(USERS), acl_bytes([])]}
    assert system.facts("folder") == Facts(True, False, A, entries)
    assert system.facts("junction") == Facts(True, True, B, None)
    assert system.facts("file") == Facts(False, False, USERS, [])
    assert {call[2:] for call in stand_in.calls} == {(0x20080, 7, 3, 0x02200000)}, "the junction itself, never its target"
    with pytest.raises(OSError):
        system.facts("nowhere")
    assert not stand_in.memory and not stand_in.open


def test_the_windows_half_reads_what_it_judged(windows):
    """Owner, list and content through ONE handle: between two opens the owner of the file can put another one there."""
    stand_in, system = windows
    stand_in.paths["record"], stand_in.contents["record"] = [0x80, sid_bytes(A), acl_bytes([])], b"what stands there"
    judged = []
    assert system.read("record", lambda facts: judged.append(facts) or True, 100) == b"what stands there"
    assert judged == [Facts(False, False, A, [])]
    assert stand_in.calls == [("CreateFileW", "record", 0x80000000, 7, 3, 0x02200000), ("ReadFile", "record", 17)]
    stand_in.calls.clear()
    assert system.read("record", lambda facts: False, 100) is None and system.read("record", lambda facts: True, 16) is None
    assert [call[0] for call in stand_in.calls] == ["CreateFileW"] * 2, "nothing of it is read"
    stand_in.contents["record"] = b""
    assert system.read("record", lambda facts: True, 16) == b""
    with pytest.raises(FileNotFoundError):
        system.read("nowhere", lambda facts: True, 16)
    assert not stand_in.open and not stand_in.memory


def test_the_windows_half_holds_a_folder_while_it_looks_into_it(windows):
    """Without FILE_SHARE_DELETE nobody renames or replaces it; that counts only for a handle that may list it."""
    stand_in, system = windows
    stand_in.paths["folder"] = [0x10, sid_bytes(A), acl_bytes([])]
    with system.held("folder") as facts:
        assert facts == Facts(True, False, A, []) and stand_in.open == ["folder"]
    assert stand_in.calls == [("CreateFileW", "folder", 0x20081, 3, 3, 0x02200000)] and not stand_in.open


def test_the_windows_half_knows_the_name_of_an_account(windows):
    stand_in, system = windows
    assert (system.name_of(A), system.name_of(B), system.name_of("nobody's")) == ("Jörg", None, None) and not stand_in.memory


@pytest.mark.parametrize("attributes", [0x10, 0x410, 0x80], ids=["a folder", "a junction", "a file"])
def test_the_windows_half_sees_what_stands_in_a_file_s_place(windows, attributes):
    """Windows says „exists“ of a file and „access denied“ of a folder: neither is a reason to end the installation."""
    stand_in, system = windows
    stand_in.paths["lock"] = [attributes, sid_bytes(B), acl_bytes([])]
    assert system.make_file("lock", kit_calib.KIT_FILE_SDDL) is False
    assert not stand_in.memory and not stand_in.open


def test_the_windows_half_moves_what_a_user_shut_to_everybody(windows):
    """Its list names no administrator, so ``os.rename`` is refused (WinError 5 on the leg). An administrator may back up and
    restore any file; so he opens it for that, itself and not what a junction points to, and gives it another name."""
    stand_in, system = windows
    stand_in.paths["C:\\x\\kit"] = [0x410, sid_bytes(B), acl_bytes([])]
    stand_in.shut = {"C:\\x\\kit"}
    system.move("C:\\x\\kit", "C:\\x\\kit.untrusted-ä")
    assert list(stand_in.paths) == ["C:\\x\\kit.untrusted-ä"] and not stand_in.open and not stand_in.memory
    assert stand_in.calls == [("CreateFileW", "C:\\x\\kit", 0x110000, 7, 3, 0x02200000)]
    for has in (set(), {"SeBackupPrivilege"}, {"SeRestorePrivilege"}):
        stand_in.paths["C:\\x\\kit"], stand_in.has, stand_in.privileges = [0x10, sid_bytes(B), acl_bytes([])], has, set()
        with pytest.raises(OSError):
            system.move("C:\\x\\kit", "C:\\x\\z")
        assert not stand_in.open, "a user who starts the command himself is refused, as by Windows"


def test_the_windows_half_makes_repairs_and_describes(windows):
    stand_in, system = windows
    assert system.make_file("lock", kit_calib.KIT_FILE_SDDL) is True and not system.facts("lock").folder
    assert system.facts("lock").dacl == fake_ntfs.parse(kit_calib.KIT_FILE_SDDL)[1]
    assert system.make_file("lock", kit_calib.KIT_FILE_SDDL) is False and not stand_in.open
    assert system.make_folder("new", f"O:{A}") is True and system.facts("new").owner == A
    assert system.make_folder("new", f"O:{B}") is False and system.facts("new").owner == A
    with pytest.raises(OSError):
        system.make_folder("full", f"O:{A}")
    system.set_security("new", kit_calib.KIT_CALIB_SDDL)
    assert system.facts("new") == Facts(True, False, kit_calib.ADMINISTRATORS, fake_ntfs.parse(kit_calib.KIT_CALIB_SDDL)[1])
    system.set_security("new", f"D:P(A;OICI;FA;;;{A})")
    assert system.facts("new") == Facts(True, False, kit_calib.ADMINISTRATORS, [Ace(0, 3, 0x1F01FF, A)])
    assert [call[2] for call in stand_in.calls if call[0] == "SetNamedSecurityInfoW"] == [
        0x80000005, 0x80000004], "every list is protected, and an owner without the right to name one keeps the owner"
    stand_in.paths["refused"] = [0x10, sid_bytes(A), acl_bytes([])]
    with pytest.raises(OSError):
        system.set_security("refused", f"D:P(A;OICI;FA;;;{A})")
    assert not stand_in.memory and not stand_in.open


# ── the calibrations in the folders ──────────────────────────────────────────────────────────────────────────

KIT = {"fixture_id": "tower_v1", "contract_hash": "0" * 64, "profile_id": "v1_studio"}


def put(kit, disk, sid: str, at: str, seen=(), holds=None, kind="arm_check", **more) -> str:
    """A record of ``sid`` and the list beside it; the record's fingerprint. What ``edubotics_robot.kit_state`` makes of them is
    ``test_kit_admit.py``'s, over real records."""
    disk.account = sid
    folder = kit_calib.ensure_own_folder(kit, sid, True) / kit_calib.CALIBRATION
    folder.mkdir(exist_ok=True)
    record = {"created_utc": at, **more}
    (folder / kit_calib.RECORDS[kind]).write_text(json.dumps(record))
    (folder / kit_calib.SEEN).write_text(json.dumps({"v": 1, "seen": list(seen), "holds": holds, "code": "own"}))
    return kit_calib.fingerprint(record)


def newest(kit) -> list:
    return [(record.folder, record.created_utc) for record in kit_calib.originals(kit_calib.survey(kit / "calib").records)]


def test_the_newest_is_the_one_whose_account_had_seen_the_others(kit, disk):
    first = put(kit, disk, A, "2030-01-01T00:00:00Z")
    second = put(kit, disk, B, "2020-01-01T00:00:00Z", seen=[first])
    assert newest(kit) == [(B, "2020-01-01T00:00:00Z"), (A, "2030-01-01T00:00:00Z")]
    put(kit, disk, A, "2010-01-01T00:00:00Z", seen=[first, second])
    assert [folder for folder, _ in newest(kit)] == [A, B]
    assert put(kit, disk, B, "2020-01-01T00:00:00Z", seen=[first, second], target_removed=True) == second
    assert [folder for folder, _ in newest(kit)] == [A, B], "in its own list stands a record behind what it was newer than"


def test_two_lists_that_contradict_each_other_prove_nothing(kit, disk):
    first, second = (kit_calib.fingerprint({"created_utc": f"20{year}-01-01T00:00:00Z"}) for year in (10, 20))
    put(kit, disk, A, "2010-01-01T00:00:00Z", seen=[second])
    put(kit, disk, B, "2020-01-01T00:00:00Z", seen=[first])
    assert [folder for folder, _ in newest(kit)] == [B, A], "the time in the document"


def test_of_two_in_one_second_the_skip_s_is_the_careful_one(kit, disk):
    """An arm check and a skip of one session, the power gone between the store's two steps: the guard keeps its larger distance."""
    put(kit, disk, A, "2030-01-01T00:00:00Z")
    put(kit, disk, A, "2030-01-01T00:00:00Z", kind="camera_only")
    assert [record.kind for record in kit_calib.originals(kit_calib.survey(kit / "calib").records)] == ["camera_only", "arm_check"]


@pytest.mark.parametrize("given", [7, None, "", "gestern", "2099-01-01T00:00:00Z" + " " * 100_000, ["2099-01-01T00:00:00Z"], {}])
def test_a_date_that_is_none_is_the_oldest(kit, disk, given):
    """It goes to the page as well."""
    put(kit, disk, A, "2010-01-01T00:00:00Z")
    put(kit, disk, B, given)
    assert newest(kit) == [(A, "2010-01-01T00:00:00Z"), (B, "")]


@pytest.mark.parametrize("unread, blind", [(7, {}), ("S-1-5-21", 3), ([[1], {}, None, B], []), (None, "x"), (True, {"x": 7, "y": [[1]], "z": None})])
def test_folders_that_are_none_in_a_list_are_none(kit, disk, unread, blind):
    """Every account writes its own list, and every other account's start reads it."""
    put(kit, disk, A, "2030-01-01T00:00:00Z")
    path = kit / "calib" / A / "calibration" / "seen.json"
    path.write_text(json.dumps({"v": 1, "seen": [], "holds": None, "code": "", "unread": unread, "blind": blind}))
    disk.change(path, owner=A)
    found = kit_calib.survey(kit / "calib")
    assert found.unread == {} and [record.blind for record in found.records] == [frozenset({B} if isinstance(unread, list) else ())]
    assert newest(kit) == [(A, "2030-01-01T00:00:00Z")]


def test_its_place_in_the_list_says_what_came_before_it(kit, disk):
    """What stands behind a record in its own account's list was seen later: no claim to be newer than that."""
    first, second = (kit_calib.fingerprint({"created_utc": f"20{year}-01-01T00:00:00Z"}) for year in (30, 20))
    put(kit, disk, A, "2030-01-01T00:00:00Z", seen=[first, second])
    put(kit, disk, B, "2020-01-01T00:00:00Z", seen=[first])
    assert [folder for folder, _ in newest(kit)] == [B, A]
    put(kit, disk, A, "2030-01-01T00:00:00Z", seen=[second, first])
    put(kit, disk, B, "2020-01-01T00:00:00Z", seen=[])
    assert [folder for folder, _ in newest(kit)] == [A, B]


@pytest.mark.parametrize("list_of_ours, first", [((0, 1), "2030"), ((1, 0), "2020")])
def test_our_list_says_what_came_after_the_copy_we_hold(kit, disk, monkeypatch, list_of_ours, first):
    """B's original cannot be read, and our copy stands in. C's we could not read when we took it, but had seen before: as our
    list has the two, so they were made, whatever C's own says and whatever the dates are."""
    C = f"{A.rpartition('-')[0]}-1077"
    marks = [put(kit, disk, B, "2020-01-01T00:00:00Z"), put(kit, disk, C, "2030-01-01T00:00:00Z")]
    put(kit, disk, A, "2020-01-01T00:00:00Z", seen=[marks[one] for one in list_of_ours],
        holds={"fingerprint": marks[0], "folder": B})
    path = kit / "calib" / A / "calibration" / "seen.json"
    path.write_text(json.dumps({**json.loads(path.read_text("utf-8")), "copies": {marks[0]: B}, "unread": [C]}))
    hold = disk.held
    monkeypatch.setattr(disk, "held", lambda at: (_ for _ in ()).throw(PermissionError(13, "denied")) if B in str(at) else hold(at))
    found = kit_calib.survey(kit / "calib", A)
    newest = next(kit_calib.originals(found.records + kit_calib.stand_ins(found, A)))
    assert newest.created_utc[:4] == first and newest.stands_in is (first == "2020")


def test_a_text_no_store_would_read_is_no_record(kit, disk):
    """A byte order mark in front: the store calls that no JSON, and so does the look."""
    put(kit, disk, A, "2030-01-01T00:00:00Z")
    path = kit / "calib" / A / "calibration" / "arm_check.json"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    (record,) = kit_calib.survey(kit / "calib").records
    assert record.data is None and kit_calib.select([record], lambda _: "ok", KIT) == kit_calib.Choice(None, "none")


# ── files that are damaged: what they had been, and what that says ───────────────────────────────────────────

C, D = (f"{A.rpartition('-')[0]}-{number}" for number in (1077, 1088))


def record(at: str, **more) -> dict:
    return {**KIT, "created_utc": at, **more}


def lay(kit, disk, sid: str, content, seen=(), dates=None, **listed) -> str:
    """A file of ``sid`` as it is (a record or bytes) and its list; the file's mark. ``dates``: {mark: (date, whose folder)}."""
    disk.account = sid
    folder = kit_calib.ensure_own_folder(kit, sid, True) / kit_calib.CALIBRATION
    folder.mkdir(exist_ok=True)
    raw = content if isinstance(content, bytes) else json.dumps(content).encode()
    (folder / "arm_check.json").write_bytes(raw)
    (folder / kit_calib.SEEN).write_text(json.dumps({"v": 1, "seen": list(seen), "dates": {
        mark: (*given, "")[:3] for mark, given in (dates or {}).items()}, **listed}))
    return kit_calib.record_of(sid, "arm_check", raw).fingerprint


def chosen(kit, sid="") -> tuple:
    """Whose is the newest, and whether it can be used: a record says so itself here."""
    found = kit_calib.survey(kit / "calib", sid)
    choice = kit_calib.select(found.records + (kit_calib.stand_ins(found, sid) if sid else []),
                              lambda one: "unfit" if "bad" in one.data else "ok", KIT)
    return choice.record and choice.record.folder, choice.verdict


def of(mark: str, folder: str) -> dict:
    return {"fingerprint": mark, "folder": folder}


X, Y = "a" * 64, "b" * 64


def test_a_date_alone_brings_nothing_to_the_front_that_nobody_can_use(kit, disk):
    """Both were measured after a start that could see nothing. The damaged one has a date to come."""
    lay(kit, disk, A, record("2030-01-01T00:00:00Z"), unread=["*"])
    lay(kit, disk, B, record("2099-01-01T00:00:00Z", bad=1), unread=["*"])
    assert chosen(kit) == (A, "ok")
    lay(kit, disk, B, json.dumps(record("2099-01-01T00:00:00Z")).encode()[:-1], unread=["*"])
    assert chosen(kit) == (A, "ok")
    lay(kit, disk, B, record("2099-01-01T00:00:00Z"), unread=["*"])
    assert chosen(kit) == (B, "ok"), "of two that are whole the date decides"


def test_three_that_beat_each_other_in_a_circle_are_still_newer_than_the_fourth(kit, disk):
    """One of the lists is not true, or a file is not what it had been. The fourth has the latest date of all."""
    marks = {sid: lay(kit, disk, sid, record(f"20{year}-01-01T00:00:00Z")) for sid, year in ((A, 30), (B, 31), (C, 32), (D, 60))}
    for sid, year, seen in ((A, 30, [B, D]), (B, 31, [C, D]), (C, 32, [A, D])):
        lay(kit, disk, sid, record(f"20{year}-01-01T00:00:00Z"), [marks[one] for one in seen])
    assert chosen(kit) == (C, "ok"), "of the three the date decides"


def test_what_a_ruined_file_had_been_is_the_last_that_any_list_knows_of_it(kit, disk):
    """D held its own X and then measured Y, which B saw; now it is rubbish, and B has measured. D had been blind."""
    lay(kit, disk, D, b"{", [X], holds=of(X, D), unread=["*"], blind={X: ["*"]})
    lay(kit, disk, B, record("2030-01-01T00:00:00Z"), [Y], {Y: ("2031-01-01T00:00:00Z", D)}, holds=of(X[:-1] + "0", B))
    assert chosen(kit) == (B, "ok")


def test_what_an_account_had_measured_before_its_reset_is_not_what_lies_there_now(kit, disk):
    """D was reset, took A's and its copy is rubbish now: the X that A's list has from D's folder is long gone."""
    newest = lay(kit, disk, A, record("2030-01-01T00:00:00Z"))
    lay(kit, disk, A, record("2030-01-01T00:00:00Z"), [newest, X], {newest: ("2030-01-01T00:00:00Z", A), X: ("2029-01-01T00:00:00Z", D)})
    lay(kit, disk, D, b"{", [newest], holds=of(newest, A), copies={newest: A})
    assert chosen(kit) == (A, "ok") == chosen(kit, D)


def test_a_file_that_was_damaged_twice_is_known_by_each_of_its_names(kit, disk):
    """B had seen it when it was damaged first, C knows what it had been then. Now it is cut off, with a date to come."""
    date, first = "2099-01-01T00:00:00Z", "c" * 64
    cut = json.dumps(record(date)).encode()[:-1]
    lay(kit, disk, D, cut)
    lay(kit, disk, B, record("2030-01-01T00:00:00Z"), [first])
    assert chosen(kit) == (D, "unfit"), "nobody knows of it yet"
    lay(kit, disk, C, record("2020-01-01T00:00:00Z"), [], {X: (date, D)}, was={first: [X]})
    assert chosen(kit) == (B, "ok")
    mark = lay(kit, disk, D, b"{", unread=["*"])
    lay(kit, disk, B, record("2030-01-01T00:00:00Z"), [X])
    lay(kit, disk, C, record("2020-01-01T00:00:00Z"), [], holds=of(mark, D), was={mark: [first], first: [X]})
    assert chosen(kit) == (B, "ok")


def test_a_ruined_file_is_no_blinder_than_what_it_had_been(kit, disk):
    """X was measured by an account that could see everything; its last start since then could not."""
    lay(kit, disk, D, b"{", [X], holds=of(X, D), unread=["*"])
    lay(kit, disk, B, record("2030-01-01T00:00:00Z"))
    assert chosen(kit) == (B, "ok")
    lay(kit, disk, D, b"{", [X], holds=of(X, D), unread=["*"], blind={X: ["*"]})
    assert chosen(kit) == (D, "unfit")


def test_a_list_of_somebody_else_says_nothing_of_a_record_that_is_whole(kit, disk):
    """D guesses the date of what B will measure, and claims that B's folder had that long ago, which A had seen."""
    date = "2030-01-01T00:00:00Z"
    lay(kit, disk, A, record("2029-01-01T00:00:00Z"), [X, Y])
    lay(kit, disk, B, record(date))
    lay(kit, disk, D, b"{", [X], {X: (date, B)})
    assert chosen(kit) == (B, "ok")
    lay(kit, disk, B, record(date, bad=1))
    assert chosen(kit) == (A, "ok"), "of one that nobody can use it does"


def test_a_ruined_file_is_named_until_somebody_measures_who_had_seen_it_so(kit, disk):
    """That it had been X is only what the lists make of it: D can have measured since. And X is not gone, it lies there ruined."""
    mark = lay(kit, disk, D, b"{", [X], holds=of(X, D))
    lay(kit, disk, B, record("2030-01-01T00:00:00Z"), [X])
    found = kit_calib.survey(kit / "calib")
    (newest,) = [one for one in found.records if one.folder == B]
    assert chosen(kit) == (B, "ok") and kit_calib.ruined(found, KIT, newest) == [D]
    assert not kit_calib.is_gone(found, of(X, D)) and kit_calib.is_gone(found, of(Y, D)) and not kit_calib.is_gone(found, None)
    lay(kit, disk, B, record("2030-01-01T00:00:00Z"), [X, mark])
    found = kit_calib.survey(kit / "calib")
    (newest,) = [one for one in found.records if one.folder == B]
    assert kit_calib.ruined(found, KIT, newest) == []


def test_only_our_own_true_copy_stands_in(kit, disk, monkeypatch):
    """C has a copy as well, and ours is damaged: nothing of that is the newest itself, and our list still says that it is there."""
    newest, older = record("2030-01-01T00:00:00Z"), lay(kit, disk, D, record("2029-01-01T00:00:00Z"))
    mark = lay(kit, disk, B, newest)
    held = {"seen": [older, mark], "dates": {mark: (newest["created_utc"], B)}, "holds": of(mark, B), "copies": {mark: B}}
    lay(kit, disk, C, newest, **held)
    hold = disk.held
    monkeypatch.setattr(disk, "held", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied")) if B in str(path) else hold(path))
    for ours, verdict in ((newest, "ok"), ({**newest, "changed": 1}, "unfit"), (b"{", "unfit")):
        lay(kit, disk, A, ours, **held)
        assert chosen(kit, A) == (B, verdict)


def test_two_lists_are_laid_beside_each_other_by_what_they_say_of_one(kit, disk, monkeypatch):
    """B's folder is shut and X lies in it. In both lists C's comes after X; in A's it is the first of all that A kept."""
    others = lay(kit, disk, C, record("2020-01-01T00:00:00Z"))

    def lists(ours: list, theirs: list) -> None:
        for sid, seen in ((A, ours), (D, theirs)):
            lay(kit, disk, sid, b"", seen, {X: ("2030-01-01T00:00:00Z", B)}, holds=of(Y, D))
            (kit / "calib" / sid / "calibration" / "arm_check.json").unlink()
    lay(kit, disk, B, record("2030-01-01T00:00:00Z"))
    hold = disk.held
    monkeypatch.setattr(disk, "held", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied")) if B in str(path) else hold(path))
    lists([X, others], ["1" * 64, "2" * 64, "3" * 64, X, others])
    assert chosen(kit, A) == (C, "ok")
    for ours, theirs in (([X, others], ["1" * 64, others, X]), (["1" * 64, others, X], [X, others])):
        lists(ours, theirs)
        assert chosen(kit, A) == (B, "unfit"), "one of them says that X was newer: the careful one counts"


def test_what_only_a_list_knows_of_has_no_claim_to_the_first_place(kit, disk, monkeypatch):
    """Nobody can use either of the two, and nothing says which is the newer one: the date decides, not that one is behind a door."""
    lay(kit, disk, D, record("2030-01-01T00:00:00Z", bad=1))
    lay(kit, disk, C, b"", [X], {X: ("2005-01-01T00:00:00Z", B)}, holds=of(X, B), unread=["*"])
    (kit / "calib" / C / "calibration" / "arm_check.json").unlink()
    lay(kit, disk, B, record("2005-01-01T00:00:00Z"))
    hold = disk.held
    monkeypatch.setattr(disk, "held", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied")) if B in str(path) else hold(path))
    assert chosen(kit, A) == (D, "unfit")


def test_what_a_list_had_seen_long_ago_is_no_newer_than_what_was_taken_since(kit, disk, monkeypatch):
    """B's folder is shut. C had once seen X in it, and what C took then is gone; A has taken Y from it since, and had never
    seen X: that X still lay there then nobody says."""
    newest = record("2020-01-01T00:00:00Z")
    lay(kit, disk, B, newest)
    mark = lay(kit, disk, A, newest)
    lay(kit, disk, A, newest, [mark], holds=of(mark, B), copies={mark: B})
    lay(kit, disk, C, b"", [X], {X: ("2019-01-01T00:00:00Z", B)}, holds=of(Y, C), unread=["*"])
    (kit / "calib" / C / "calibration" / "arm_check.json").unlink()
    hold = disk.held
    monkeypatch.setattr(disk, "held", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied")) if B in str(path) else hold(path))
    assert chosen(kit, A) == (B, "ok")


def test_whoever_met_the_other_one_later_knows_that_it_is_newer(kit, disk, monkeypatch):
    """A had taken C's while B's folder was shut, and heard of B's afterwards. B had measured first, then met C's: C's is shut now."""
    newest = record("2020-01-01T00:00:00Z")
    mark = lay(kit, disk, C, newest)
    of_b = lay(kit, disk, B, record("2030-01-01T00:00:00Z"))
    for blind, chosen_one in (([], (C, "ok")), ([C], (B, "ok"))):
        lay(kit, disk, B, record("2030-01-01T00:00:00Z"), [of_b, mark], blind={of_b: blind})
        lay(kit, disk, A, newest, [mark, of_b], {mark: (newest["created_utc"], C), of_b: ("2030-01-01T00:00:00Z", B)},
            holds=of(mark, C), copies={mark: C}, unread=[B])
        with pytest.MonkeyPatch.context() as patch:
            hold = disk.held
            patch.setattr(disk, "held", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied")) if C in str(path) else hold(path))
            assert chosen(kit, A) == chosen_one


def test_what_a_ruined_file_had_been_is_a_guess_and_breaks_no_order(kit, disk):
    """D had seen B's and measured. B's other file is rubbish, and the lists take it for one that D would have had to see."""
    of_b = lay(kit, disk, B, record("2030-01-01T00:00:00Z"))
    lay(kit, disk, B, record("2030-01-01T00:00:00Z"), [X], holds=of(X, B), blind={X: ["*"]})
    (kit / "calib" / B / "calibration" / "camera_only.json").write_text("{")
    lay(kit, disk, D, record("2002-01-01T00:00:00Z"), [of_b])
    assert chosen(kit) == (D, "ok")


def test_who_could_not_look_everywhere_proves_nothing_by_what_it_met_later(kit, disk, monkeypatch):
    """D had measured while B's folder was shut, and B had a copy of C's old one: D met it at its next start."""
    old = lay(kit, disk, C, record("2028-01-01T00:00:00Z"))
    of_d = lay(kit, disk, D, record("2011-01-01T00:00:00Z"))
    for blind, newest in (([B], (D, "ok")), ([], (C, "unfit"))):
        lay(kit, disk, D, record("2011-01-01T00:00:00Z"), [of_d, old], {old: ("2028-01-01T00:00:00Z", C)}, blind={of_d: blind})
        lay(kit, disk, A, b"", [old], {old: ("2028-01-01T00:00:00Z", C)}, holds=of(old, C), unread=[D])
        (kit / "calib" / A / "calibration" / "arm_check.json").unlink()
        with pytest.MonkeyPatch.context() as patch:
            hold = disk.held
            patch.setattr(disk, "held", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied")) if C in str(path) else hold(path))
            assert chosen(kit, A) == newest


def test_two_of_one_session_go_by_its_clock_also_beside_a_third(kit, disk, monkeypatch):
    """A measured, then skipped. C had seen the skip, not the arm check that a power cut left there, and measured: C's is shut."""
    first, then = record("2030-01-01T00:00:00Z"), {**record("2030-01-01T00:10:00Z"), "kind": "camera_only"}
    lay(kit, disk, A, first)
    (kit / "calib" / A / "calibration" / "camera_only.json").write_text(json.dumps(then))
    seen = [kit_calib.fingerprint(then), X]
    lay(kit, disk, D, b"", seen, {X: ("2020-01-01T00:00:00Z", C)}, holds=of(X, C), unread=[A])
    (kit / "calib" / D / "calibration" / "arm_check.json").unlink()
    lay(kit, disk, C, record("2020-01-01T00:00:00Z"))
    hold = disk.held
    monkeypatch.setattr(disk, "held", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied")) if C in str(path) else hold(path))
    assert chosen(kit, B) == (C, "unfit")


def test_what_is_damaged_is_no_newer_under_its_new_name(kit, disk, monkeypatch):
    """A had seen X in B's folder, then C's, then X again when it was damaged. B's is shut now."""
    of_c = lay(kit, disk, C, record("2020-01-01T00:00:00Z"), blind={}, unread=["*"])
    dates = {X: ("2030-01-01T00:00:00Z", B), "1" * 64: ("2030-01-01T00:00:00Z", B), of_c: ("2020-01-01T00:00:00Z", C)}
    lay(kit, disk, B, record("2030-01-01T00:00:00Z"))
    hold = disk.held
    monkeypatch.setattr(disk, "held", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied")) if B in str(path) else hold(path))
    for was, newest in (({"1" * 64: [X]}, (C, "ok")), ({}, (B, "unfit"))):
        lay(kit, disk, A, b"", [X, of_c, "1" * 64], dates, holds=of(Y, D), was=was)
        (kit / "calib" / A / "calibration" / "arm_check.json").unlink()
        assert chosen(kit, A) == newest


def test_that_one_can_be_used_is_no_proof(kit, disk, monkeypatch):
    """D's had seen C's, and a list says that what lies in B's folder is newer than D's. Of B's and C's nobody knows anything,
    and C's is the one of the two that can be used, with the latest date: it is the oldest of the three."""
    of_c = lay(kit, disk, C, record("2040-01-01T00:00:00Z"), unread=["*"])
    lay(kit, disk, C, record("2040-01-01T00:00:00Z"), blind={of_c: ["*"]})
    of_d = lay(kit, disk, D, record("2030-01-01T00:00:00Z"), [of_c])
    lay(kit, disk, A, b"", [of_d, X], {of_d: ("2030-01-01T00:00:00Z", D), X: ("2020-01-01T00:00:00Z", B)}, holds=of(X, B), unread=[C])
    (kit / "calib" / A / "calibration" / "arm_check.json").unlink()
    lay(kit, disk, B, record("2020-01-01T00:00:00Z"))
    hold = disk.held
    monkeypatch.setattr(disk, "held", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied")) if B in str(path) else hold(path))
    assert chosen(kit, A) == (B, "unfit")


def test_two_sessions_of_one_account_that_could_write_nothing_are_a_guess(kit, disk):
    """D measured X, C had seen it and measured, D measured again; in D's list the clock had put its two the wrong way round."""
    old, new = record("2034-01-01T00:00:00Z"), {**record("2027-01-01T00:00:00Z"), "kind": "camera_only"}
    lay(kit, disk, D, old)
    marks = [kit_calib.fingerprint(one) for one in (old, new)]
    of_c = lay(kit, disk, C, record("2034-01-01T00:00:01Z"), marks[:1])
    for blind, newest in ((["*"], marks[1]), ([C], of_c)):
        lay(kit, disk, D, old, marks[::-1], blind=dict.fromkeys(marks, blind))
        (kit / "calib" / D / "calibration" / "camera_only.json").write_text(json.dumps(new))
        assert next(kit_calib.originals(kit_calib.survey(kit / "calib").records)).fingerprint == newest, "one that saw had written it down"


def test_a_file_that_may_not_be_read_goes_by_what_it_had_been(kit, disk):
    """Others may write in it. The start that sees it so has to be able to say that it had seen it."""
    lay(kit, disk, D, record("2030-01-01T00:00:00Z"))
    lay(kit, disk, B, record("2031-01-01T00:00:00Z"), holds=of(X, D))
    disk.grant(kit / "calib" / D / "calibration" / "arm_check.json", USERS, 0x1301BF)
    (one,) = [one for one in kit_calib.survey(kit / "calib").records if one.folder == D]
    assert (one.raw, one.data, one.fingerprint, one.was) == (None, None, X, (X,))


def test_a_folder_that_is_shut_is_asked_of_our_list(kit, disk, monkeypatch):
    """What we held is gone, and what we had seen in B's folder came after C's: B's is shut now."""
    older = lay(kit, disk, C, record("2030-01-01T00:00:00Z"))
    lay(kit, disk, B, record("2020-01-01T00:00:00Z"))
    dates = {older: ("2030-01-01T00:00:00Z", C), X: ("2020-01-01T00:00:00Z", B), Y: ("2021-01-01T00:00:00Z", D)}
    ours = kit / "calib" / A / "calibration" / "arm_check.json"
    lay(kit, disk, A, b"", [older, X, Y], dates, holds=of(Y, D))
    ours.unlink()
    lay(kit, disk, D, b"")
    (kit / "calib" / D / "calibration" / "arm_check.json").unlink()
    hold = disk.held
    monkeypatch.setattr(disk, "held", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied")) if B in str(path) else hold(path))
    assert chosen(kit, A) == (B, "unfit")
    lay(kit, disk, A, b"", [X, older, Y], dates, holds=of(Y, D))
    ours.unlink()
    assert chosen(kit, A) == (C, "ok")
    lay(kit, disk, A, b"", [older, X], dates, holds=of(older, C))
    ours.unlink()
    assert chosen(kit, A) == (C, "ok"), "what we held had won over it"


# ── who is asked first, and for how long ─────────────────────────────────────────────────────────────────────

@pytest.fixture
def ever():
    """What never comes, until the test is over: then those who waited for it go home."""
    event = threading.Event()
    yield event
    event.set()
    for thread in threading.enumerate():
        if thread.name == "kit-calib":
            thread.join(30)


def asked(monkeypatch, *hangs, each=0.0, ever=None) -> list:
    """The folders in the order they are looked into; those of ``hangs`` never answer, the others after ``each`` seconds."""
    order, folder = [], kit_calib._folder

    def look(path):
        order.append(path.name)
        if path.name in hangs:
            ever.wait(30)
        time.sleep(each)
        return folder(path)
    monkeypatch.setattr(kit_calib, "_folder", look)
    return order


def test_our_own_folders_are_read_first_then_the_one_we_hold_a_copy_of(kit, disk, monkeypatch):
    """FAILS FIRST (checker's m1): in the order of their names, and out of time nothing that had been read was used."""
    sids = [f"{A.rpartition('-')[0]}-{number}" for number in range(1001, 1009)]
    marks = {sid: put(kit, disk, sid, "2030-01-01T00:00:00Z", whose=sid) for sid in sids}
    ours, source = sids[5], sids[6]
    put(kit, disk, ours, "2030-01-01T00:00:00Z", whose=source, holds={"fingerprint": marks[source], "folder": source})
    disk.account = ours
    second = kit / "calib" / f"{ours}.2"
    disk.make_folder(second, f"O:{ours}" + kit_calib.PRIVATE_SDDL.format(sid=ours) + kit_calib.OTHERS_READ_SDDL)
    order = asked(monkeypatch)
    kit_calib.survey(kit / "calib", ours)
    assert order[:3] == [ours, second.name, source] and sorted(order) == sorted([*sids, second.name])
    order.clear()
    kit_calib.survey(kit / "calib", second.name)
    assert order[:2] == [second.name, ours], "and this one's own list is the one of this folder"


def starts(kit, ours: str, seconds=None):
    """One look after the other, with what each leaves in the list of its account (``kit_state._list``)."""
    path, found = kit / "calib" / ours / "calibration" / "seen.json", kit_calib.Found([], {}, {})
    while True:
        late = [name for name, why in found.unread.items() if why == kit_calib.LATE]
        path.write_text(json.dumps({**json.loads(path.read_text("utf-8")), "unread": list(found.unread), "late": late}))
        yield (found := kit_calib.survey(kit / "calib", ours, seconds))


def test_a_slow_disk_misses_other_folders_at_the_next_start(kit, disk, monkeypatch, ever):
    """There is time for half of them. Those that were not reached, or cut short, come first at the next start; and one that
    had given no answer once is asked again some time, although there is never time for all."""
    sids = [f"{A.rpartition('-')[0]}-{number}" for number in range(1001, 1013)]
    for sid in sids:
        put(kit, disk, sid, "2030-01-01T00:00:00Z", whose=sid)
    ours, slept, read = sids[-1], sids[0], set()
    monkeypatch.setattr(kit_calib, "ANSWER_S", 0.5)
    monkeypatch.setattr(kit_calib, "ALL_S", 0.65)
    folder, asleep = kit_calib._folder, [True]

    def look(path):
        if path.name == slept and asleep:
            asleep.clear()                                   # a disk that had to wake up, once
            ever.wait(5)
        time.sleep(0.1)
        return folder(path)
    monkeypatch.setattr(kit_calib, "_folder", look)
    for number, found in enumerate(starts(kit, ours)):
        assert number < 30 and ours not in found.unread, "somebody is left out for ever"
        read |= {record.folder for record in found.records}
        if number == 0:
            assert [name for name, why in found.unread.items() if why != kit_calib.LATE] == [slept], "nor the one cut short"
        if read == set(sids):
            break
    assert number > 0


def test_our_own_folder_may_take_longer_to_answer(kit, disk, monkeypatch):
    """Without it nothing can be chosen."""
    for sid in (A, B):
        put(kit, disk, sid, "2030-01-01T00:00:00Z", whose=sid)
    monkeypatch.setattr(kit_calib, "ANSWER_S", 0.2)
    monkeypatch.setattr(kit_calib, "OWN_S", 10.0)
    asked(monkeypatch, each=0.6)
    found = kit_calib.survey(kit / "calib", A)
    assert [record.folder for record in found.records] == [A] and found.unread == {B: "TimeoutError no answer"}


def test_what_never_answers_costs_the_others_little(kit, disk, monkeypatch, ever):
    """Five folders that hang and seven that do not, and time for three that hang."""
    sids = [f"{A.rpartition('-')[0]}-{number}" for number in range(1001, 1013)]
    for sid in sids:
        put(kit, disk, sid, "2030-01-01T00:00:00Z", whose=sid)
    hung, fine, tried = sids[:5], set(sids[5:]), set()
    monkeypatch.setattr(kit_calib, "ANSWER_S", 0.6)
    monkeypatch.setattr(kit_calib, "ALL_S", 2.0)
    order = asked(monkeypatch, *hung, ever=ever)
    looks = starts(kit, sids[-1])
    next(looks), next(looks)                                 # until it is known who they are
    for _ in range(5):
        order.clear()
        found = next(looks)
        assert {record.folder for record in found.records} == fine and set(found.unread) == set(hung)
        assert order[1] in hung and set(order[2:len(fine) + 1]) < fine, "one of them, and then the others"
        tried.add(order[1])
    assert tried == set(hung), "each has its turn"
    order.clear()
    kit_calib.survey(kit / "calib", sids[-1], 2.0)
    assert set(order[:len(fine)]) == fine, "the page's look has no time for that"


def test_whatever_one_folder_does_to_us_the_others_count(kit, disk, monkeypatch):
    put(kit, disk, A, "2030-01-01T00:00:00Z")
    put(kit, disk, B, "2031-01-01T00:00:00Z")
    folder = kit_calib._folder

    def breaks(path):
        if path.name == B:
            raise ValueError("nobody thought of it")
        return folder(path)
    monkeypatch.setattr(kit_calib, "_folder", breaks)
    found = kit_calib.survey(kit / "calib")
    assert found.unread == {B: "ValueError no answer"} and [record.folder for record in found.records] == [A]


def test_a_ring_of_claims_ends(kit, disk):
    """Three lists of which each calls the next one older: no honest three do."""
    others = [B.replace("1002", str(number)) for number in (1003, 1004)]
    marks = [kit_calib.fingerprint({"created_utc": f"20{year}-01-01T00:00:00Z"}) for year in (10, 20, 30)]
    for number, sid in enumerate((A, *others)):
        put(kit, disk, sid, f"20{(10, 20, 30)[number]}-01-01T00:00:00Z", seen=[marks[(number + 1) % 3]])
    assert len(newest(kit)) == 3 and newest(kit)[0][0] == others[1]


LISTS = {"no JSON": "{", "a list": "[]", "marks that are none": '{"seen": ["x"]}', "a number in it": '{"seen": [7]}',
         "nested without end": "[" * 100_000, "an object": '{"seen": {"a": 1}}', "nothing": "",
         "a mark in capitals": json.dumps({"seen": ["A" * 64]}), "too long": '{"seen": []}' + " " * (1 << 18)}


@pytest.mark.parametrize("text", LISTS.values(), ids=LISTS)
def test_a_list_that_is_none_claims_nothing(kit, disk, text):
    """It says neither what its account had seen nor what it had not. What the others' lists say still counts: A had seen
    B's; and what A had not seen when it could read everybody was made since."""
    old = put(kit, disk, B, "2040-01-01T00:00:00Z")
    put(kit, disk, A, "2030-01-01T00:00:00Z", seen=[old])
    (kit / "calib" / B / kit_calib.CALIBRATION / kit_calib.SEEN).write_text(text)
    found = kit_calib.survey(kit / "calib")
    assert found.lists[B] == kit_calib.List(unread=("*",)) and [record.folder for record in kit_calib.originals(found.records)] == [A, B]
    put(kit, disk, A, "2050-01-01T00:00:00Z")
    (kit / "calib" / B / kit_calib.CALIBRATION / kit_calib.SEEN).write_text(text)
    assert [record.folder for record in kit_calib.originals(kit_calib.survey(kit / "calib").records)] == [B, A]


@pytest.mark.parametrize("holds", [7, {}, {"fingerprint": "x", "folder": A}, {"fingerprint": "0" * 64, "folder": 7},
                                   {"fingerprint": "0" * 64, "folder": "../x"}, {"fingerprint": "0" * 64}])
def test_a_mark_that_is_none_makes_no_copy(kit, disk, holds):
    put(kit, disk, B, "2020-01-01T00:00:00Z", holds=holds)
    assert kit_calib.survey(kit / "calib").lists[B] == kit_calib.List((), None, "own")


def test_a_folder_without_calibrations_is_no_error(kit, disk):
    kit_calib.ensure_own_folder(kit, A, True)
    (kit / "calib" / "alt").mkdir()
    found = kit_calib.survey(kit / "calib")
    assert found == kit_calib.Found([], {A: kit_calib.List()}, {})
    with pytest.raises(OSError):
        kit_calib.survey(kit / "nowhere")


def test_a_folder_whose_owner_nobody_can_read_is_unread_and_not_empty(kit, disk):
    own = kit_calib.ensure_own_folder(kit, A, True)
    disk.change(own, owner=None)
    assert list(kit_calib.survey(kit / "calib").unread) == [A]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX's answers, for development")
def test_the_survey_on_the_development_s_own_disk(tmp_path):
    system, me = kit_calib.Posix(), str(os.getuid())
    folder = tmp_path / "calib" / me
    (folder / kit_calib.CALIBRATION).mkdir(parents=True)
    record = folder / kit_calib.CALIBRATION / "arm_check.json"
    record.write_text("{}")
    found = kit_calib.survey(tmp_path / "calib")
    assert [one.data for one in found.records] == [{}] and found.unread == {}
    assert system.name_of(me) and system.name_of("99999999") is None and system.name_of("x") is None
    record.unlink()
    os.symlink(tmp_path, record)
    assert kit_calib.survey(tmp_path / "calib").records[0].data is None
    record.unlink()
    record.write_text("{}")
    record.chmod(0o666)
    assert kit_calib.survey(tmp_path / "calib").records[0].data is None
