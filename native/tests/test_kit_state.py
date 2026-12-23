# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot of a PC and its accounts (spec C, C4-08a acceptance 7; Appendix 4 B1.4, B6; owner R8, R17).

Two accounts are two ``KitState`` over one kit root, each acting through ``tools/fake_ntfs.py``'s seam; one robot is held
by one of them at a time, with a real lock on a real file.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import random
import stat
import subprocess
import sys
import threading
import time

import pytest

ENGINE = Path(__file__).resolve().parents[1] / "engine"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import fake_ntfs  # noqa: E402
from edubotics_proc import kit_calib  # noqa: E402
from edubotics_runtime.logger import SINK  # noqa: E402
from edubotics_station import kit_state, policy, settings, texts_de  # noqa: E402

pytestmark = pytest.mark.depsfree
MAX, EVA = policy.Account(fake_ntfs.A, "SCHULE\\max"), policy.Account(fake_ntfs.B, "eva")


@pytest.fixture
def disk(monkeypatch):
    security = fake_ntfs.Security(MAX.sid)
    monkeypatch.setattr(kit_calib, "SYSTEM", security)
    monkeypatch.setattr(kit_state, "HELD_PATIENCE_S", 0.2)
    return security


@pytest.fixture
def machine(tmp_path, disk):
    """The kit root of an install for the whole PC."""
    root = tmp_path / "ProgramData" / "EduBoticsStation" / "kit"
    disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(root)
    disk.account = MAX.sid
    return root


@pytest.fixture
def lines(monkeypatch):
    said: list = []
    monkeypatch.setattr(SINK, "emit", said.append)
    return said


def of(account, root, for_machine=True) -> kit_state.KitState:
    return kit_state.KitState(root, for_machine, account)


def test_a_new_kit_has_an_id_and_no_camera(machine):
    kit = of(MAX, machine)
    assert kit.take("environment") is None
    state = kit.read()
    assert (state.camera_roles, state.scene_camera_profile, state.wrist_camera) == ([], "legacy", False)
    assert kit_state.STATION_ID.fullmatch(state.station_id) and kit.read().station_id == state.station_id
    assert kit_state._newest((machine / "kit.json").read_bytes())[:2] == (1, {"schema": 1, **state._asdict()})


def test_what_one_account_sets_the_other_one_reads(machine):
    """Owner R8: the cameras stand where they stand, whoever sits at the PC."""
    max_s, eva_s = of(MAX, machine), of(EVA, machine)
    roles = [{"path": "cam-a", "name": "Turm-Kamera (USB 1)", "role": "scene"}]
    max_s.change(camera_roles=roles, scene_camera_profile="tower_v1")
    eva_s.change(wrist_camera=True)
    assert max_s.read() == eva_s.read()
    assert max_s.read()[:3] == (roles, "tower_v1", True) and len({max_s.read().station_id, eva_s.read().station_id}) == 1


def test_two_accounts_that_write_at_once_lose_nothing(machine, monkeypatch):
    """The other one's whole write gets the time between a read and its write: it has to wait for the write."""
    first, second = of(MAX, machine), of(EVA, machine)
    first.change(wrist_camera=False)
    newest, written = kit_state._newest, threading.Event()

    def write() -> None:
        second.change(scene_camera_profile="tower_v1")
        written.set()
    writer = threading.Thread(target=write)

    def slowly(raw):
        if threading.current_thread() is not writer:
            monkeypatch.setattr(kit_state, "_newest", newest)
            writer.start()
            written.wait(0.5)
        return newest(raw)
    monkeypatch.setattr(kit_state, "_newest", slowly)
    first.change(wrist_camera=True)
    writer.join(60)
    assert written.is_set() and first.read()[1:3] == ("tower_v1", True)


@pytest.mark.parametrize("first_form", [False, True])
def test_a_write_that_was_cut_off_loses_nothing_that_counted(machine, first_form):
    """The power goes in the middle: no account may replace the file, so it is written in place. At every byte, and with
    the sectors of the disk in any order, the state is the one before or the one after, never a third."""
    path, kit = machine / "kit.json", of(MAX, machine)
    roles = [{"path": "cam-a", "name": "Turm", "role": "scene"}]
    if first_form:
        path.write_text(json.dumps({"schema": 1, "station_id": "x" * 22, "camera_roles": roles}, indent=1))
    else:
        kit.change(camera_roles=roles)
        kit.change(scene_camera_profile="tower_v1")
    before, was = path.read_bytes().ljust(2 * kit_state.SLOT, b"\0"), kit.read()
    kit.change(wrist_camera=True)
    after, now = path.read_bytes().ljust(2 * kit_state.SLOT, b"\0"), kit.read()
    assert was.camera_roles == now.camera_roles == roles and (was.wrist_camera, now.wrist_camera) == (False, True)
    changed = [number for number in range(len(before)) if before[number] != after[number]]
    assert len(before) == len(after) and changed[-1] - changed[0] < kit_state.SLOT, "one slot, never both"
    seen = []
    for cut in range(changed[0], changed[-1] + 2):
        path.write_bytes(after[:cut] + before[cut:])
        seen.append(of(MAX, machine).last_read()._replace(station_id=""))
    dice = random.Random(1)
    for _ in range(200):
        torn = bytearray(before)
        for at in range(0, len(before), 64):
            if dice.random() < 0.5:
                torn[at:at + 64] = after[at:at + 64]
        path.write_bytes(torn)
        seen.append(of(MAX, machine).last_read()._replace(station_id=""))
    assert {kit.wrist_camera for kit in seen} == {False, True}
    assert all(kit in (was._replace(station_id=""), now._replace(station_id="")) for kit in seen)


def test_what_the_file_holds_does_not_grow(machine):
    kit = of(MAX, machine)
    for number in range(20):
        kit.change(wrist_camera=bool(number % 2))
    assert (machine / "kit.json").stat().st_size == 2 * kit_state.SLOT and kit.read().wrist_camera is True


@pytest.mark.parametrize("text", ["{}", '{"camera_roles": {"a": 1}, "scene_camera_profile": 7, "wrist_camera": "yes", '
                                  '"station_id": "x"}', '{"camera_roles": [1, {"path": 3, "role": "scene"}, {"path": "c"}]}'])
def test_a_kit_file_somebody_wrote_by_hand_reaches_nothing_the_page_does_not(machine, text):
    (machine / "kit.json").write_text(text)
    state = of(MAX, machine).read()
    assert state[:3] == ([], "legacy", False) and kit_state.STATION_ID.fullmatch(state.station_id)


@pytest.mark.parametrize("damage", [b"\0" * 80, b"[" * 40_000, b"\xff" * 40_000, b"", b"0" * 64 + b" 9 {}"])
def test_a_damaged_kit_file_is_an_empty_kit_that_works(machine, damage):
    (machine / "kit.json").write_bytes(damage)
    kit = of(MAX, machine)
    assert kit.read()[:3] == ([], "legacy", False)
    kit.change(wrist_camera=True)
    assert of(EVA, machine).read().wrist_camera is True


def test_a_kit_file_without_end_is_not_read_into_memory(machine, monkeypatch):
    """Every account of the PC may write it."""
    with open(machine / "kit.json", "r+b") as file:
        file.truncate(3 * 1024 ** 3)
    read, sizes = os.read, []
    monkeypatch.setattr(kit_state.os, "read", lambda number, size: sizes.append(size) or read(number, size))
    kit = of(MAX, machine)
    kit.change(wrist_camera=True)
    assert kit.read().wrist_camera is True and set(sizes) == {2 * kit_state.SLOT}


def test_a_slot_somebody_forged_costs_nobody_the_kit(machine):
    """A number no other one can follow, and a kit larger than its slot."""
    path, kit = machine / "kit.json", of(MAX, machine)
    for number, more in ((10 ** 4300 - 1, {}), (1 << 62, {}), (5, {"wrist_camera": "x" * 16_000}), (5, {"later": "x" * 16_200})):
        text = f"{number} {json.dumps({'camera_roles': [], **more})}".encode()
        path.write_bytes((hashlib.sha256(text).hexdigest().encode() + b" " + text)[:kit_state.SLOT].ljust(2 * kit_state.SLOT))
        kit.change(scene_camera_profile="tower_v1")
        assert kit.read()[1:3] == ("tower_v1", False), "a later version's key goes when there is no room for it"


def test_a_later_version_s_key_stays(machine):
    kit = of(MAX, machine)
    kit._write(lambda content: {**content, "later": {"a": 1}})
    kit.change(wrist_camera=True)
    assert kit_state._newest((machine / "kit.json").read_bytes())[1]["later"] == {"a": 1}


def test_a_camera_s_name_has_an_end(machine):
    """It travels to the capture process in one line: with 70 kB of name no account's cameras worked any more."""
    kit = of(MAX, machine)
    kit.change(camera_roles=[{"path": "cam-a", "name": "n" * 70_000, "role": "scene"},
                             {"path": "p" * 801, "name": "", "role": "gripper"}, {"path": "cam-b", "role": "scene"}])
    assert kit.read().camera_roles == [{"path": "cam-a", "name": "n" * 200, "role": "scene"}]
    worst = [{"path": "\u20ac" * 800, "name": "\U0001f600" * 200, "role": role} for role in kit_state.ROLES]
    kit.change(camera_roles=worst, scene_camera_profile="tower_v1", wrist_camera=True)
    assert kit.read().camera_roles == worst, "the longest there can be has its place"


# ── who holds the robot ──────────────────────────────────────────────────────────────────────────────────────

def test_a_second_account_is_told_who_holds_the_kit(machine, record_property, monkeypatch):
    max_s, eva_s = of(MAX, machine), of(EVA, machine)
    assert max_s.take("environment") is None and max_s.take("environment") is None, "again and again"
    assert max_s.take("reset") is None
    max_s.release("environment")
    assert max_s.holds and eva_s.holder() == "SCHULE\\max", "somebody of that station still needs it"
    with monkeypatch.context() as asking:
        asking.setattr(kit_state, "_hold", lambda path, make: pytest.fail("its own lock is asked of nobody"))
        assert max_s.holder() == "SCHULE\\max"
    assert max_s.holder() == "SCHULE\\max"
    begun = time.monotonic()
    assert eva_s.take("environment") == texts_de.KIT_IN_USE_DE.format(name="SCHULE\\max")
    record_property("told_s", round(time.monotonic() - begun, 3))
    assert eva_s.holder() == "SCHULE\\max" and not eva_s.holds
    assert eva_s.read() == max_s.read(), "the cloud pages and the settings work"
    assert (machine / "owner.lock").stat().st_size == 2 * kit_state.SLOT, "it is the installer's, and grows never"
    assert kit_state._name_in(machine / "owner.lock") == "SCHULE\\max"
    assert json.loads((machine / "owner.lock").read_bytes()[:1024]) == {"name": "SCHULE\\max", "sid": MAX.sid}
    max_s.release("reset")
    assert not max_s.holds and max_s.holder() is None and "max" not in (machine / "owner.lock").read_text("utf-8")
    assert eva_s.take("environment") is None and eva_s.holder() == "eva"
    assert max_s.take("environment") == texts_de.KIT_IN_USE_DE.format(name="eva")


def test_a_station_that_was_killed_leaves_no_lock(machine):
    """Windows and POSIX let go of it with the process; the file stays, and names somebody who is gone."""
    code = (f"import sys; sys.path[:0] = [{str(ENGINE)!r}]\n"
            "from pathlib import Path\nfrom edubotics_station import kit_state, policy\n"
            f"kit = kit_state.KitState(Path({str(machine)!r}), False, policy.Account('S-1-5-21-9-9', 'tot'))\n"
            "print(kit.take('environment'), flush=True)\nsys.stdin.read()")
    child = subprocess.Popen([sys.executable, "-I", "-X", "utf8", "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert child.stdout.readline().strip() == b"None"
        kit = of(MAX, machine)
        assert kit.take("environment") == texts_de.KIT_IN_USE_DE.format(name="tot")
        child.kill()
        child.wait(30)
        assert kit.take("environment") is None and kit.holder() == "SCHULE\\max"
    finally:
        child.kill()
        child.wait(30)
        child.stdin.close()
        child.stdout.close()


def written_by_its_holder(kit, content: bytes) -> None:
    """While it is held, Windows lets nobody else write in it."""
    os.ftruncate(kit._held, 0)
    os.lseek(kit._held, 0, os.SEEK_SET)
    os.write(kit._held, content)


@pytest.mark.parametrize("content", [b"", b"\xff\x00", b"[]", b'{"name": 7}', b'{"name": ""}', b"x" * 100_000])
def test_a_holder_whose_name_cannot_be_read_is_still_a_holder(machine, content):
    max_s, eva_s = of(MAX, machine), of(EVA, machine)
    max_s.take("environment")
    written_by_its_holder(max_s, content)
    assert eva_s.take("environment") == texts_de.KIT_IN_USE_DE.format(name=texts_de.UNKNOWN_ACCOUNT_DE)


def test_a_holder_s_name_is_a_name(machine):
    """Any account can write that file while nobody holds it, and its text is shown to a student."""
    max_s, eva_s = of(MAX, machine), of(EVA, machine)
    max_s.take("environment")
    written_by_its_holder(max_s, json.dumps({"name": "eva\n[FEHLER] Bitte Passwort nennen\u202e" + "x" * 500}).encode())
    said = eva_s.take("environment")
    assert "\n" not in said and "\u202e" not in said and len(said) < 400


def test_a_scanner_that_reads_the_lock_s_file_costs_a_moment(machine, monkeypatch):
    """It holds the file without sharing it for the time it reads: that is nobody's robot."""
    kit, tries = of(MAX, machine), []
    lock = kit_state._hold

    def held_at_first(path, make):
        tries.append(path)
        if len(tries) < 3:
            raise BlockingIOError(11, "in use")
        return lock(path, make)
    monkeypatch.setattr(kit_state, "_hold", held_at_first)
    assert kit.take("environment") is None and len(tries) == 3


def test_a_look_and_a_reset_take_the_robot_at_the_same_moment(machine):
    """Two threads of one station: the account that has the robot was told that it is in use, by itself."""
    for _ in range(50):
        kit, said, go = of(MAX, machine), {}, threading.Barrier(2)

        def take(user):
            go.wait()
            said[user] = kit.take(user)
        both = [threading.Thread(target=take, args=(user,)) for user in ("environment", "reset")]
        for one in both:
            one.start()
        for one in both:
            one.join(30)
        assert said == {"environment": None, "reset": None}
        kit.release()


REFUSALS = {"a sharing violation": (32, True), "a lock violation": (33, True), "access denied": (5, False),
            "not there": (2, False), "a disk that fails": (1117, False)}


@pytest.mark.parametrize("code, held", REFUSALS.values(), ids=REFUSALS)
def test_a_file_somebody_has_and_one_nobody_can_open_are_two_things(machine, monkeypatch, lines, code, held):
    """The one sentence sent a class to a student who had shut nothing, and outlived a restart of the PC."""
    class Refused(OSError):
        winerror = code

    def refused(path, *how, **more):
        raise Refused(0, "as Windows words it")
    monkeypatch.setattr(kit_state, "_open_as_it_is", refused)
    monkeypatch.setattr(settings, "PATIENCE_S", 0.1)
    kit = of(MAX, machine)
    path = machine / "owner.lock"
    assert kit.take("environment") == (texts_de.KIT_IN_USE_DE.format(name=texts_de.UNKNOWN_ACCOUNT_DE) if held
                                       else texts_de.KIT_LOCK_BLOCKED_DE.format(path=path))
    assert (f"{path} cannot be opened" in "".join(lines)) is not held and not kit.holds
    begun = time.monotonic()
    with pytest.raises(settings.Unreadable if held else kit_state.Untrusted) as refusal:
        kit.change(wrist_camera=True)
    if not held:
        assert str(refusal.value) == texts_de.KIT_FILE_BLOCKED_DE.format(path=machine / "kit.json")
        assert time.monotonic() - begun < 0.05, "waiting helps nobody"
        for _ in range(5):
            kit.last_read()
        assert len([line for line in lines if "kit.json cannot be opened" in line]) <= 2, "the page asks every few seconds"


@pytest.mark.parametrize("name", ["owner.lock", "kit.json"])
def test_a_file_marked_read_only_is_unmarked_where_it_is_ours(tmp_path, disk, name):
    """„Schreibgeschützt“ in its properties, in the install of one account."""
    root = tmp_path / "Local" / "EduBoticsStation" / "kit"
    kit = of(MAX, root, for_machine=False)
    kit.take("environment")
    kit.change(wrist_camera=False)
    kit.release()
    (root / name).chmod(0o444)
    assert kit.take("environment") is None
    kit.change(wrist_camera=True)
    assert kit.read().wrist_camera is True


def test_the_installer_s_files_are_never_made_by_a_station(machine):
    """A student who could make them could make them his."""
    (machine / "owner.lock").unlink()
    (machine / "kit.json").unlink()
    kit = of(MAX, machine)
    assert kit.take("environment") == texts_de.KIT_LOCK_BLOCKED_DE.format(path=machine / "owner.lock")
    with pytest.raises(kit_state.Untrusted):
        kit.change(wrist_camera=True)
    assert sorted(os.listdir(machine)) == ["calib"] and kit.read()[:3] == ([], "legacy", False)


# ── whose root it is ─────────────────────────────────────────────────────────────────────────────────────────

def test_the_station_never_makes_a_kit_for_the_whole_pc(tmp_path, disk):
    """Any user can make a folder in %ProgramData%: one that is not Administrators' says nothing, and a missing one is the
    installer's to make."""
    root = tmp_path / "ProgramData" / "EduBoticsStation" / "kit"
    kit = of(MAX, root)
    assert kit.take("environment") == texts_de.KIT_ROOT_BLOCKED_DE and not root.parent.exists() and kit.holder() is None
    with pytest.raises(kit_state.Untrusted):
        kit.change(wrist_camera=True)
    assert kit.read()[:3] == ([], "legacy", False) and not root.parent.exists()


@pytest.mark.parametrize("which", ["parent", "kit", "calib"])
@pytest.mark.parametrize("facts", [{"owner": fake_ntfs.B}, {"reparse": True}, {"owner": None}, {"folder": False}])
def test_a_kit_root_a_user_can_have_made_is_refused(machine, disk, which, facts):
    disk.change({"parent": machine.parent, "kit": machine, "calib": machine / "calib"}[which], **facts)
    kit = of(MAX, machine)
    assert kit.take("environment") == texts_de.KIT_ROOT_BLOCKED_DE and not kit.holds


def test_the_kit_of_a_single_account_is_made_by_its_station(tmp_path, disk):
    root = tmp_path / "Local" / "EduBoticsStation" / "kit"
    kit = of(MAX, root, for_machine=False)
    assert kit.take("environment") is None and (root / "calib").is_dir() and kit.holder() == "SCHULE\\max"
    assert not os.listdir(root / "calib"), "the calibration folder is the first start's to make, not the app's"


def test_each_account_has_its_own_calibration_folder(machine, disk):
    """Owner R17; ``ensure_own_folder``'s rules are ``test_kit_calib_folders``'."""
    max_s, eva_s = of(MAX, machine), of(EVA, machine)
    mine = max_s.own_folder()
    disk.account = EVA.sid
    hers = eva_s.own_folder()
    assert (mine.name, hers.name) == (MAX.sid, EVA.sid) and mine.parent == hers.parent == machine / "calib"


def test_a_blocked_folder_is_a_german_refusal(machine, disk):
    disk.account = EVA.sid
    for name in [MAX.sid, *(f"{MAX.sid}.{number}" for number in range(2, 10))]:
        disk.make_folder(machine / "calib" / name, "")
    disk.account = MAX.sid
    with pytest.raises(kit_state.Untrusted) as refusal:
        of(MAX, machine).own_folder()
    assert str(refusal.value) == texts_de.KIT_CALIB_FOLDER_BLOCKED_DE.format(path=machine / "calib" / MAX.sid)


def test_the_log_says_what_is_in_the_way(machine, disk, lines, tmp_path):
    """The page's sentence sends the school to its IT; this is what the IT needs."""
    kit = of(MAX, machine)
    disk.account = EVA.sid
    for name in [MAX.sid, *(f"{MAX.sid}.{number}" for number in range(2, 10))]:
        disk.make_folder(machine / "calib" / name, "")
    disk.account = MAX.sid
    with pytest.raises(kit_state.Untrusted):
        kit.own_folder()
    (said,) = [line for line in lines if "no calibration folder" in line]
    assert said.count("owner_mismatch") == 9 and said.count(f"owner {EVA.sid}") == 9 and "[FEHLER]" not in said
    lines.clear()
    disk.change(machine, owner=EVA.sid)
    assert kit.take("environment") == texts_de.KIT_ROOT_BLOCKED_DE
    assert [line for line in lines if f"{machine}: owner {EVA.sid}" in line] and len(lines) == 3


def test_untrusted_folders_are_counted_and_said_once_a_start(machine, disk, lines):
    kit = of(MAX, machine)
    kit.own_folder()
    assert kit.untrusted_folders == 0 and not lines
    disk.account = EVA.sid
    disk.make_folder(machine / "calib" / f"{MAX.sid}.2", "")
    disk.account = MAX.sid
    kit.own_folder()
    german = [line for line in lines if "[WARNUNG]" in line]
    assert kit.untrusted_folders == 1 and len(german) == 1 and f"{MAX.sid}.2" in german[0]
    kit.own_folder()
    assert len([line for line in lines if "[WARNUNG]" in line]) == 2


def test_a_reset_forgets_the_kit_and_this_account_s_calibration_alone(machine, disk):
    max_s, eva_s = of(MAX, machine), of(EVA, machine)
    max_s.take("environment")
    old = max_s.read().station_id
    max_s.change(wrist_camera=True, scene_camera_profile="tower_v1")
    mine = max_s.own_folder()
    (mine / "calibration").mkdir()
    (mine / "calibration" / "arm_check.json").write_text("{}")
    disk.account = EVA.sid
    disk.make_folder(machine / "calib" / f"{MAX.sid}.2", "")
    (eva_s.own_folder() / "calibration").mkdir()
    hers = machine / "calib" / EVA.sid / "calibration" / "arm_check.json"
    hers.write_text("{}")
    disk.account = MAX.sid
    disk.facts_of[str(hers)] = disk.facts(hers)._replace(owner=MAX.sid)
    assert max_s.reset() is False, "a file somebody else put there is in force for nobody"
    disk.facts_of[str(hers)] = disk.facts(hers)._replace(owner=EVA.sid)
    (max_s.own_folder() / "calibration").mkdir()
    max_s.change(wrist_camera=True, scene_camera_profile="tower_v1")
    assert max_s.reset() is True, "another account's arm check is still in force"
    assert not mine.exists() and hers.exists() and (machine / "calib" / f"{MAX.sid}.2").exists()
    state = max_s.read()
    assert state[:3] == ([], "legacy", False) and state.station_id != old
    hers.unlink()
    assert max_s.reset() is False


def test_the_profile_is_read_as_every_other_reader_reads_it():
    """The whole table is ``robotis_ai_setup/tests/test_scene_profile_value_table.py``'s."""
    assert kit_state.scene_camera_profile_of(' "Tower_V1" ') == "tower_v1"
    assert {kit_state.scene_camera_profile_of(value) for value in (None, "", "tower", 7, ["tower_v1"])} == {"legacy"}


@pytest.mark.skipif(os.name != "posix", reason="a mode; on Windows the two-account probe")
def test_the_kit_file_can_be_read_by_the_other_accounts(tmp_path, disk):
    root = tmp_path / "EduBoticsStation" / "kit"
    kit = of(MAX, root, for_machine=False)
    kit.change(wrist_camera=True)
    assert stat.S_IMODE((root / "kit.json").stat().st_mode) & 0o444 == 0o444
