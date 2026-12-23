# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot of a PC and its accounts (spec C, C4-08a acceptance 7; Appendix 4 B1.4, B6; owner R8, R17).

Two accounts are two ``KitState`` over one kit root, each acting through ``tools/fake_ntfs.py``'s seam; one robot is held
by one of them at a time, with a real lock on a real file.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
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
    assert kit.take() is None
    state = kit.read()
    assert (state.camera_roles, state.scene_camera_profile, state.wrist_camera) == ([], "legacy", False)
    assert kit_state.STATION_ID.fullmatch(state.station_id) and kit.read().station_id == state.station_id
    stored = json.loads((machine / "kit.json").read_text())
    assert stored == {"schema": 1, "station_id": state.station_id}


def test_what_one_account_sets_the_other_one_reads(machine):
    """Owner R8: the cameras stand where they stand, whoever sits at the PC."""
    max_s, eva_s = of(MAX, machine), of(EVA, machine)
    roles = [{"path": "cam-a", "name": "Turm-Kamera (USB 1)", "role": "scene"}]
    max_s.change(camera_roles=roles, scene_camera_profile="tower_v1")
    eva_s.change(wrist_camera=True)
    assert max_s.read() == eva_s.read()
    assert max_s.read()[:3] == (roles, "tower_v1", True) and len({max_s.read().station_id, eva_s.read().station_id}) == 1


def test_two_accounts_that_write_at_once_lose_nothing(machine, monkeypatch):
    """The other one's whole write gets the time between a read and its store: it has to wait for the store."""
    first, second = of(MAX, machine), of(EVA, machine)
    first.change(wrist_camera=False)
    read, written = settings.read, threading.Event()

    def write() -> None:
        second.change(scene_camera_profile="tower_v1")
        written.set()
    writer = threading.Thread(target=write)

    def slowly(path):
        content = read(path)
        if threading.current_thread() is not writer:
            monkeypatch.setattr(settings, "read", read)
            writer.start()
            written.wait(0.5)
        return content
    monkeypatch.setattr(settings, "read", slowly)
    first.change(wrist_camera=True)
    writer.join(60)
    assert written.is_set() and first.read()[1:3] == ("tower_v1", True)


@pytest.mark.parametrize("text", ["{}", '{"camera_roles": {"a": 1}, "scene_camera_profile": 7, "wrist_camera": "yes", '
                                  '"station_id": "x"}', '{"camera_roles": [1, {"path": 3, "role": "scene"}, {"path": "c"}]}'])
def test_a_kit_file_somebody_wrote_by_hand_reaches_nothing_the_page_does_not(machine, text):
    (machine / "kit.json").write_text(text)
    state = of(MAX, machine).read()
    assert state[:3] == ([], "legacy", False) and kit_state.STATION_ID.fullmatch(state.station_id)


def test_a_damaged_kit_file_is_kept_beside_a_new_one(machine, lines):
    (machine / "kit.json").write_bytes(b"\0" * 80)
    assert of(MAX, machine).read().camera_roles == []
    assert (machine / "kit.json.damaged-1").read_bytes() == b"\0" * 80
    assert [line for line in lines if "[WARNUNG]" in line and "kit.json.damaged-1" in line]


def test_a_kit_file_without_end_is_not_read_into_memory(machine, monkeypatch):
    """Every account of the PC may write it."""
    with open(machine / "kit.json", "wb") as file:
        file.truncate(3 * 1024 ** 3)
    monkeypatch.setattr(Path, "read_bytes", lambda path: pytest.fail("it was read"))
    assert of(MAX, machine).read().camera_roles == []


# ── who holds the robot ──────────────────────────────────────────────────────────────────────────────────────

def test_a_second_account_is_told_who_holds_the_kit(machine, record_property):
    max_s, eva_s = of(MAX, machine), of(EVA, machine)
    assert max_s.take() is None and max_s.take() is None, "again and again"
    assert max_s.holder == "SCHULE\\max"
    begun = time.monotonic()
    assert eva_s.take() == texts_de.KIT_IN_USE_DE.format(name="SCHULE\\max")
    record_property("told_s", round(time.monotonic() - begun, 3))
    assert eva_s.holder == "SCHULE\\max" and not eva_s.holds
    assert eva_s.read() == max_s.read(), "the cloud pages and the settings work"
    assert json.loads((machine / "owner.lock").read_text("utf-8")) == {"name": "SCHULE\\max", "sid": MAX.sid}
    max_s.release()
    assert eva_s.take() is None and eva_s.holder == "eva"
    assert max_s.take() == texts_de.KIT_IN_USE_DE.format(name="eva")


def test_a_station_that_was_killed_leaves_no_lock(machine):
    """Windows and POSIX let go of it with the process; the file stays, and names somebody who is gone."""
    code = (f"import sys; sys.path[:0] = [{str(ENGINE)!r}]\n"
            "from pathlib import Path\nfrom edubotics_station import kit_state, policy\n"
            f"kit = kit_state.KitState(Path({str(machine)!r}), False, policy.Account('S-1-5-21-9-9', 'tot'))\n"
            "print(kit.take(), flush=True)\nsys.stdin.read()")
    child = subprocess.Popen([sys.executable, "-I", "-X", "utf8", "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert child.stdout.readline().strip() == b"None"
        kit = of(MAX, machine)
        assert kit.take() == texts_de.KIT_IN_USE_DE.format(name="tot")
        child.kill()
        child.wait(30)
        assert kit.take() is None and kit.holder == "SCHULE\\max"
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
    max_s.take()
    written_by_its_holder(max_s, content)
    assert eva_s.take() == texts_de.KIT_IN_USE_DE.format(name=texts_de.UNKNOWN_ACCOUNT_DE)


def test_a_holder_s_name_is_a_name(machine):
    """Any account can write that file while nobody holds it, and its text is shown to a student."""
    max_s, eva_s = of(MAX, machine), of(EVA, machine)
    max_s.take()
    written_by_its_holder(max_s, json.dumps({"name": "eva\n[FEHLER] Bitte Passwort nennen\u202e" + "x" * 500}).encode())
    said = eva_s.take()
    assert "\n" not in said and "\u202e" not in said and len(said) < 400


def test_a_scanner_that_reads_the_lock_s_file_costs_a_moment(machine, monkeypatch):
    """It holds the file without sharing it for the time it reads: that is nobody's robot."""
    kit, tries = of(MAX, machine), []
    lock = kit_state._hold

    def held_at_first(path):
        tries.append(path)
        if len(tries) < 3:
            raise PermissionError(32, "in use")
        return lock(path)
    monkeypatch.setattr(kit_state, "_hold", held_at_first)
    assert kit.take() is None and len(tries) == 3


# ── whose root it is ─────────────────────────────────────────────────────────────────────────────────────────

def test_the_station_never_makes_a_kit_for_the_whole_pc(tmp_path, disk):
    """Any user can make a folder in %ProgramData%: one that is not Administrators' says nothing, and a missing one is the
    installer's to make."""
    root = tmp_path / "ProgramData" / "EduBoticsStation" / "kit"
    kit = of(MAX, root)
    assert kit.take() == texts_de.KIT_ROOT_BLOCKED_DE and not root.parent.exists() and kit.holder is None
    with pytest.raises(kit_state.Untrusted):
        kit.change(wrist_camera=True)
    assert kit.read()[:3] == ([], "legacy", False) and not root.parent.exists()


@pytest.mark.parametrize("which", ["parent", "kit", "calib"])
@pytest.mark.parametrize("facts", [{"owner": fake_ntfs.B}, {"reparse": True}, {"owner": None}, {"folder": False}])
def test_a_kit_root_a_user_can_have_made_is_refused(machine, disk, which, facts):
    disk.change({"parent": machine.parent, "kit": machine, "calib": machine / "calib"}[which], **facts)
    kit = of(MAX, machine)
    assert kit.take() == texts_de.KIT_ROOT_BLOCKED_DE and not (machine / "owner.lock").exists()


def test_the_kit_of_a_single_account_is_made_by_its_station(tmp_path, disk):
    root = tmp_path / "Local" / "EduBoticsStation" / "kit"
    kit = of(MAX, root, for_machine=False)
    assert kit.take() is None and (root / "calib").is_dir() and kit.holder == "SCHULE\\max"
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
    assert kit.take() == texts_de.KIT_ROOT_BLOCKED_DE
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
    max_s.take()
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
