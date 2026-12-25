# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot of a PC and its accounts (spec C, C4-08a acceptance 7; Appendix 4 B1.4, B6; owner R8, R17).

Two accounts are two ``KitState`` over one kit root, each acting through ``tools/fake_ntfs.py``'s seam; one robot is held
by one of them at a time, with a real lock on a real file.
"""

from __future__ import annotations

import collections
import errno
import json
import os
from pathlib import Path
import random
import re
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
import hostile  # noqa: E402
from hostile import entry  # noqa: E402
from edubotics_proc import channel, kit_calib  # noqa: E402
from edubotics_runtime.logger import SINK  # noqa: E402
from edubotics_station import arm_watch, calibration, kit_state, policy, settings, texts_de  # noqa: E402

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


STATIONS: list = []


def of(account, root, for_machine=True) -> kit_state.KitState:
    STATIONS.append(kit_state.KitState(root, for_machine, account))
    return STATIONS[-1]


def dies(station) -> None:
    """Its descriptors go, and nothing is written."""
    os.close(station._held)
    station._held = None


@pytest.fixture(autouse=True)
def every_station_ends():
    yield
    while STATIONS:
        if STATIONS[-1]._held is not None:
            dies(STATIONS[-1])
        STATIONS.pop()


def test_a_new_kit_has_an_id_and_no_camera(machine):
    kit = of(MAX, machine)
    assert kit.take("environment") is None
    state = kit.read()
    assert (state.camera_roles, state.scene_camera_profile, state.wrist_camera) == ([], "legacy", False)
    assert kit_state.STATION_ID.fullmatch(state.station_id) and kit.read().station_id == state.station_id
    assert of(EVA, machine).read() == state, "and it is everybody's"


def test_what_one_account_sets_the_other_one_reads(machine):
    """Owner R8: the cameras stand where they stand, whoever sits at the PC."""
    max_s, eva_s = of(MAX, machine), of(EVA, machine)
    roles = [entry("cam-a", "scene", "Turm-Kamera (USB 1)")]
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


def test_a_write_that_was_cut_off_loses_nothing_that_counted(machine):
    """The power goes in the middle: no account may replace the file, so it is written in place. At every byte, and with
    the sectors of the disk in any order, the state is the one before or the one after, never a third."""
    path, kit = machine / "kit.json", of(MAX, machine)
    roles = [entry("cam-a", "scene", "Turm")]
    kit.change(camera_roles=roles)
    kit.change(scene_camera_profile="tower_v1")
    before, was = path.read_bytes(), kit.read()
    kit.change(wrist_camera=True)
    after, now = path.read_bytes(), kit.read()
    assert was.camera_roles == now.camera_roles == roles and (was.wrist_camera, now.wrist_camera) == (False, True)
    changed = [number for number in range(len(before)) if before[number] != after[number]]
    assert len(before) == len(after) and changed[-1] - changed[0] < kit_state.SLOT, "one slot, never both"
    seen = []
    for cut in range(changed[0], changed[-1] + 2):
        path.write_bytes(after[:cut] + before[cut:])
        seen.append(of(MAX, machine).last_read())
    dice = random.Random(1)
    for _ in range(200):
        torn = bytearray(before)
        for at in range(0, len(before), 64):
            if dice.random() < 0.5:
                torn[at:at + 64] = after[at:at + 64]
        path.write_bytes(torn)
        seen.append(of(MAX, machine).last_read())
    assert {kit.wrist_camera for kit in seen} == {False, True} and all(kit in (was, now) for kit in seen)


def test_what_the_file_holds_does_not_grow(machine):
    kit = of(MAX, machine)
    for number in range(20):
        kit.change(wrist_camera=bool(number % 2))
    assert (machine / "kit.json").stat().st_size == 2 * kit_state.SLOT and kit.read().wrist_camera is True


# ── what somebody else wrote into kit.json ───────────────────────────────────────────────────────────────────

def any_kit(dice: random.Random) -> dict:
    """What the page can ask to be kept."""
    paths = dice.sample(["cam-a", "\\\\?\\usb#vid_1&pid_2#x#{0f}\\global", "p" * kit_state.CAMERA_PATH_MAX, "Kamera ä \U0001f600"], 2)
    names = ["", "Turm-Kamera (USB 1)", "Kamera für „Szene“", "\U0001f600" * kit_state.CAMERA_NAME_MAX]
    cameras = [entry(path, role, dice.choice(names), dice.choice([0, 134_000_000_000_000_000, kit_state.ARRIVED_MAX]),
                     dice.choice(kit_state.SURE)) for path, role in zip(paths, kit_state.ROLES)]
    return {"camera_roles": dice.sample(cameras, dice.randrange(3)), "scene_camera_profile": dice.choice(["tower_v1", "legacy"]),
            "wrist_camera": dice.random() < 0.5, "station_id": "".join(dice.choices("abcXYZ019_-", k=dice.randrange(16, 65)))}


@pytest.fixture(scope="module")
def written(tmp_path_factory):
    """Slots of the product's own writer, the ones past the end of the numbers among them."""
    kit, dice = of(MAX, tmp_path_factory.mktemp("written") / "kit", for_machine=False), random.Random(3)

    def change(values: dict) -> bytes:
        kit.change(**values)
        return (kit.root / "kit.json").read_bytes()
    return hostile.Written(change, kit_state.SLOT, [any_kit(dice) for _ in range(40)])


EMPTY = ([], "legacy", False)


def test_whatever_lies_in_the_file_what_is_read_is_what_this_program_wrote(machine, written):
    """The rule, and what follows from it for every account, held over thousands of files. A slot that differs in ONE thing
    from one the writer wrote is not there, however right its sum is; the good one beside it counts, and of two good ones
    the newer. A change that comes back is there at the next read, for the other account as well, and changes nothing else."""
    path, dice = machine / "kit.json", random.Random(20)
    met = collections.Counter()
    for _ in range(3_000):
        what, raw, good = hostile.kit_file(dice, written, kit_state.SLOT)
        path.write_bytes(raw)
        kit = of(MAX, machine).read()
        if good is None:
            assert kit[:3] == EMPTY and kit_state.STATION_ID.fullmatch(kit.station_id), what
        else:
            assert kit._asdict() == good, what
        for account in (EVA, MAX):
            change = any_kit(dice)
            key = dice.choice(list(change))
            of(account, machine).change(**{key: change[key]})
            now = of(MAX if account is EVA else EVA, machine).read()
            assert now == kit._replace(**{key: change[key]}), (what, key)
            kit = now
        met.update(eval(what).values() if what != "both" else [what])                       # hostile's own words
    assert set(hostile.DEFECTS) | {"both", "no slot"} == set(met), "each kind of file was there"


def test_any_content_at_all_is_read_and_changed(machine):
    """Nothing of it is known: any JSON, right sums over anything, any bytes. What is read can be read again, and written."""
    path, dice = machine / "kit.json", random.Random(21)
    for _ in range(3_000):
        raw = b"".join(hostile.forged(dice.choice([1, 2, 77, *hostile.NUMBERS]), json.dumps(hostile.junk(dice)), kit_state.SLOT)
                       if dice.random() < 0.8 else dice.randbytes(dice.randrange(kit_state.SLOT)) for _ in range(dice.randrange(4)))
        path.write_bytes(raw)
        kit = of(MAX, machine).read()
        assert kit[:3] == EMPTY
        of(EVA, machine).change(wrist_camera=True)
        assert of(MAX, machine).read() == kit._replace(wrist_camera=True)


def test_a_reset_and_the_installer_lead_back_to_a_kit_that_works(machine, disk, written):
    path, dice = machine / "kit.json", random.Random(22)
    for number in range(300):
        what, raw, good = hostile.kit_file(dice, written, kit_state.SLOT)
        path.write_bytes(raw[:dice.choice([None, 0, 100, kit_state.SLOT, kit_state.SLOT + 7])])
        if number % 2:                                       # or a user made the file itself, before there was an installer
            disk.change(path, owner=EVA.sid)
        disk.account = kit_calib.ADMINISTRATORS
        kit_calib.apply_installer_acl(machine)
        disk.account = MAX.sid
        before = of(EVA, machine).read()
        of(EVA, machine).change(wrist_camera=not before.wrist_camera)
        assert of(MAX, machine).read() == before._replace(wrist_camera=not before.wrist_camera), what
        assert of(MAX, machine).reset() is False
        after = of(EVA, machine).read()
        assert after[:3] == EMPTY and after.station_id != before.station_id, what


def test_a_change_that_rests_on_an_older_kit_is_none(machine):
    """Whoever read the kit, waited and writes then: only while it is still that kit. The next one waits for nobody."""
    mine, other = of(MAX, machine), of(EVA, machine)
    read = mine.change(camera_roles=[entry("cam-a", "scene")], wrist_camera=True)
    assert mine.change(since=read, scene_camera_profile="tower_v1") == read._replace(scene_camera_profile="tower_v1")
    for since in (read, mine.read()._replace(station_id="a" * 22)):
        content = (machine / "kit.json").read_bytes()
        begun = time.monotonic()
        assert mine.change(since=since, camera_roles=[], scene_camera_profile="legacy") is None
        assert (machine / "kit.json").read_bytes() == content
        assert other.change(wrist_camera=True) and time.monotonic() - begun < kit_state.HELD_PATIENCE_S, "the file's lock is free"


def test_the_numbers_go_round(machine):
    """Every number has a next one. One account wrote the greatest there was, and nobody's change was ever kept again."""
    path, kit, size = machine / "kit.json", of(MAX, machine), kit_state.SLOT
    kit.change(wrist_camera=False)
    content = path.read_bytes()[:size].split(b" ", 2)[2].strip()
    for last in (2 ** 32 - 1, 2 ** 32 - 2, 2 ** 31, 2 ** 31 - 1, 0):
        for slots in ((last, None), (None, last), (last, (last - 1) % 2 ** 32), ((last - 1) % 2 ** 32, last)):
            path.write_bytes(b"".join(b" " * size if number is None else hostile.forged(number, content, size) for number in slots))
            for number in range(6):
                kit.change(wrist_camera=number % 2 == 0, scene_camera_profile=("tower_v1", "legacy")[number // 2 % 2])
                assert of(EVA, machine).read()[1:3] == (("tower_v1", "legacy")[number // 2 % 2], number % 2 == 0), (last, slots)


def test_the_form_of_a_slot_is_pinned(machine):
    """A slot counts only as this program writes it. So whoever changes a byte of the form, or adds a key, has every school
    assign its cameras anew, unless this form is read as well."""
    kit = of(MAX, machine)
    kit.change(station_id="a" * 22, wrist_camera=True, scene_camera_profile="tower_v1",
               camera_roles=[entry("cam-a", "scene", "Kamera für die Szene", 134_123_456_789_012_345)])
    assert (machine / "kit.json").read_bytes()[:kit_state.SLOT] == (
        b'551ed9e510cf19286b15c867154dbdcf5800cab07bfe71c0825716d9d75d16db 1 {"schema": 1, "camera_roles": '
        b'[{"path": "cam-a", "name": "Kamera f\\u00fcr die Szene", "arrived": 134123456789012345, "sure": "alone", "role": "scene"}], '
        b'"scene_camera_profile": "tower_v1", "wrist_camera": true, "station_id": "aaaaaaaaaaaaaaaaaaaaaa"}\n').ljust(kit_state.SLOT)


def test_the_longest_kit_has_its_place(machine):
    """In its slot, and in the one line that takes the cameras to the capture process."""
    longest = [entry(letter * kit_state.CAMERA_PATH_MAX, role, letter * kit_state.CAMERA_NAME_MAX, kit_state.ARRIVED_MAX, "counted")
               for letter, role in zip("\U0001f600\U0001f601", kit_state.ROLES)]
    kit = of(MAX, machine)
    for _ in range(3):
        kit.change(camera_roles=longest, scene_camera_profile="tower_v1", wrist_camera=False, station_id="x" * 64)
        assert of(EVA, machine).read() == (longest, "tower_v1", False, "x" * 64)
    assert len(json.dumps(longest)) < channel.MAX_LINE_BYTES / 2 and (machine / "kit.json").stat().st_size == 2 * kit_state.SLOT


@pytest.mark.parametrize("values", [
    {"camera_roles": [entry("cam-a", "scene", "\ud800")]}, {"wrist_camera": 1}, {"station_id": "x"},
    {"camera_roles": [entry("p" * 5_000, "scene")]}, {"scene_camera_profile": "Tower_V1"}])
def test_a_change_that_could_not_be_read_again_is_refused_and_changes_nothing(machine, values):
    """The writer asks the reader before it writes: „gespeichert“ is never said of something the next one does not see."""
    kit = of(MAX, machine)
    kit.change(wrist_camera=True)
    before = (machine / "kit.json").read_bytes()
    with pytest.raises(ValueError):
        kit.change(**values)
    assert (machine / "kit.json").read_bytes() == before


@pytest.mark.parametrize("fault", ["a write cut short", "no room", "a quota", "a disk that does not flush"])
def test_a_change_the_disk_did_not_take_is_never_called_kept(machine, monkeypatch, fault):
    """The kit is what it was, and the student hears of the disk, not of a file nobody can open."""
    kit = of(MAX, machine)
    kit.change(wrist_camera=True)
    before, write, flushed = kit.read(), os.write, []

    def failing(number, data):
        if fault == "a write cut short":
            return write(number, data[:100])
        if fault == "a disk that does not flush":
            return write(number, data)
        raise OSError({"no room": errno.ENOSPC, "a quota": errno.EDQUOT}[fault], "full")

    def flush(number):
        flushed.append(number)
        if fault == "a disk that does not flush":
            raise OSError(errno.ENOSPC, "full")
    monkeypatch.setattr(kit_state.os, "write", failing)
    monkeypatch.setattr(kit_state.os, "fsync", flush)
    with pytest.raises(settings.Unreadable):
        kit.change(wrist_camera=False, scene_camera_profile="tower_v1")
    if fault != "a disk that does not flush":
        assert of(EVA, machine).read() == before
    monkeypatch.setattr(kit_state.os, "write", write)
    fault = "none"
    kit.change(scene_camera_profile="tower_v1")
    assert flushed and of(EVA, machine).read().scene_camera_profile == "tower_v1", "on the disk before it is called kept"


def test_the_robot_is_another_one_once_another_account_had_it(machine):
    """The arm is as that account's environment left it, and this station's „limp“ is of before."""
    mine, theirs = of(MAX, machine), of(EVA, machine)
    assert mine.take("a look") is None
    seen = mine.robot()
    mine.release("a look")
    assert mine.robot() == seen is not None
    assert mine.holder() is None and theirs.holder() is None and mine.robot() == seen, "asking is not having"
    assert theirs.take("an environment") is None and mine.robot() != seen
    theirs.release()
    assert mine.robot() != seen
    assert mine.take("a reset") is None
    mine.release()
    assert mine.robot() != seen, "a turn of one's own brings nothing back that was seen before theirs"
    seen = mine.robot()
    for _ in range(3):
        assert mine.take("a look") is None and mine.robot() == seen
        mine.release()
    assert mine.robot() == seen, "nobody had it in between"


@pytest.fixture
def no_clock(monkeypatch):
    """A file system whose clock stands still: whatever is written, every file keeps the one time."""
    write = kit_state.os.write

    def writes(number, data):
        done = write(number, data)
        os.utime(number if os.utime in os.supports_fd else os.path.realpath(f"/dev/fd/{number}"), ns=(10**18, 10**18))
        return done
    if sys.platform != "win32":                  # there the real clock ticks every 15.6 ms, and the loop is quicker
        monkeypatch.setattr(kit_state.os, "write", writes)


def test_two_accounts_in_a_tight_loop_never_have_the_same_robot(machine, no_clock):
    """The first proof of this was a file's time. On Windows two turns fit into one tick of it, and the second account's arm
    was taken for the limp one this station had seen (GitHub's Windows leg, 2026-12-24)."""
    mine, theirs = of(MAX, machine), of(EVA, machine)
    words = set()
    for _ in range(300):
        assert mine.take("a look") is None
        seen = mine.robot()
        mine.release()
        assert mine.robot() == seen
        assert theirs.take("an environment") is None
        theirs.release()
        assert mine.robot() != seen
        words |= {seen, mine.robot()}
    assert len(words) == 600


def test_whatever_happens_to_the_lock_the_robot_is_the_same_only_if_nobody_else_had_it(machine, no_clock, tmp_path):
    """Three accounts, stations that die with the robot in hand, a disk without room, a lock that is put back from a copy: 400
    steps by dice, and beside them who really had it."""
    dice, room = random.Random(7), [True]
    write = kit_state.os.write

    def writes(number, data):
        if not room[0]:
            raise OSError(errno.ENOSPC, "no space left on device")
        return write(number, data)
    accounts = [MAX, EVA, policy.Account(MAX.sid[:-4] + "9999", "KLASSE\\mia")]
    stations = {account.sid: of(account, machine) for account in accounts}
    seen: dict = {}                              # what each station saw, and the number of turns by then
    turn = {account.sid: 0 for account in accounts}              # how often somebody ELSE has had the robot
    copies, done = [], collections.Counter()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(kit_state.os, "write", writes)
        for step in range(400):
            account = dice.choice(accounts)
            station, what = stations[account.sid], dice.choice(
                ["take", "take", "take", "release", "release", "dies", "a full disk", "a copy", "put back"])
            done[what] += 1
            path = machine / "owner.lock"
            if what in ("take", "a full disk"):
                room[0], held = what == "take", station.holds
                refused = station.take("a use")
                room[0] = True
                if refused is None and not held:
                    for other in accounts:
                        turn[other.sid] += other is not account
                if refused is None:
                    seen[account.sid] = (station.robot(), turn[account.sid])
            elif what == "release":
                station.release()
            elif what == "dies" and station.holds:
                dies(station)
                stations[account.sid] = of(account, machine)
                seen.pop(account.sid, None)
            elif what == "a copy" and path.exists() and not any(one.holds for one in stations.values()):
                copies.append(path.read_bytes())
            elif what == "put back" and copies and not any(one.holds for one in stations.values()):
                fresh = tmp_path / f"copy{step}"
                fresh.write_bytes(dice.choice(copies))
                os.replace(fresh, path)
                for sid, (robot, _) in seen.items():             # nobody knows what was in between
                    assert stations[sid].robot() != robot, step
                seen.clear()                     # a file system may use a file's number again, for the next copy but one
            for sid, (robot, turns) in seen.items():
                same = stations[sid].robot() == robot
                assert same is (turn[sid] == turns), (step, what, sid)
    assert min(done.values()) > 20
    for station in stations.values():
        station.release()


def test_a_disk_without_room_gives_nobody_the_robot(machine, monkeypatch):
    """Whoever took it all the same would leave no trace of it, and the other account believes what it saw before."""
    mine, theirs = of(MAX, machine), of(EVA, machine)
    assert mine.take("a look") is None
    seen = mine.robot()
    mine.release()
    write = kit_state.os.write

    def full(number, data):
        raise OSError(errno.ENOSPC, "no space left on device")
    monkeypatch.setattr(kit_state.os, "write", full)
    refused = theirs.take("an environment")
    assert refused == texts_de.KIT_LOCK_BLOCKED_DE.format(path=machine / "owner.lock") and not theirs.holds
    assert mine.robot() == seen and mine.take("a look") is None, "whoever had it last needs to write nothing"
    mine.release()
    monkeypatch.setattr(kit_state.os, "write", write)
    assert theirs.take("an environment") is None and mine.robot() != seen


def test_a_lock_that_is_put_back_from_a_copy_is_another_robot(machine, tmp_path):
    """The copy says what this station left, and what was in between nobody knows."""
    mine, theirs = of(MAX, machine), of(EVA, machine)
    assert mine.take("a look") is None
    mine.release()
    seen, copy = mine.robot(), tmp_path / "copy"
    copy.write_bytes((machine / "owner.lock").read_bytes())
    assert theirs.take("an environment") is None
    theirs.release()
    os.replace(copy, machine / "owner.lock")
    assert mine.robot() != seen and mine.robot()[2] == seen[2]
    assert mine.take("a look") is None and mine.robot()[2] != seen[2]


def test_a_word_that_was_cut_off_gives_nobody_the_robot(machine, monkeypatch):
    mine, theirs = of(MAX, machine), of(EVA, machine)
    assert mine.take("a look") is None
    seen = mine.robot()
    mine.release()
    write = kit_state.os.write
    monkeypatch.setattr(kit_state.os, "write", lambda number, data: write(number, data[:5]))
    assert theirs.take("an environment") is not None and not theirs.holds and mine.robot() != seen


def test_the_name_in_the_lock_is_read_as_before(machine):
    """The word stands behind it, so the page of the other account says whose robot it is."""
    mine, theirs = of(MAX, machine), of(EVA, machine)
    assert mine.take("a look") is None
    raw = (machine / "owner.lock").read_bytes()
    assert raw[:kit_state.HOLDER] == kit_state._holder_line(MAX.name, MAX.sid)
    assert re.fullmatch(rb"[0-9a-f]{32}", raw[kit_state.HOLDER:kit_state.HOLDER + kit_state.WORD])
    assert MAX.name in theirs.take("a look") and theirs.holder() == MAX.name
    mine.release()
    assert (machine / "owner.lock").read_bytes()[:kit_state.HOLDER].strip() == b""


def test_no_time_of_a_file_stands_for_an_event():
    """The class: in the station, the tier and what they share, nobody asks when a file was written."""
    engine = Path(kit_state.__file__).resolve().parents[1]
    asks = [f"{path.relative_to(engine)}:{number}" for path in engine.rglob("*.py")
            for number, line in enumerate(path.read_text("utf-8").splitlines(), 1)
            if re.search(r"st_[mac]time|get[mac]time|st_birthtime|\.utime\(", line)]
    assert asks == []


def test_two_stations_that_ask_at_the_same_moment_see_nobody(machine, monkeypatch):
    """Each opens the lock for itself to ask, for microseconds: that is no lesson of anybody."""
    asked, hold = [], kit_state._hold

    def busy_at_first(path, make):
        asked.append(path)
        if len(asked) < 3:
            raise BlockingIOError(11, "in use")
        return hold(path, make)
    monkeypatch.setattr(kit_state, "_hold", busy_at_first)
    monkeypatch.setattr(kit_state, "ASKED_PATIENCE_S", 30.0)          # a runner's nap is no lesson either
    assert of(MAX, machine).holder() is None and len(asked) == 3


def test_a_kit_never_grows_into_its_neighbour(machine, monkeypatch):
    """Whoever raises a bound one day and forgets the slot: refused, and the other slot is whole."""
    kit = of(MAX, machine)
    kit.change(wrist_camera=True)
    before = (machine / "kit.json").read_bytes()
    monkeypatch.setattr(kit_state, "CAMERA_PATH_MAX", 20_000)
    with pytest.raises(ValueError):
        kit.change(camera_roles=[entry("p" * 17_000, "scene")])
    assert (machine / "kit.json").read_bytes() == before


def test_a_camera_is_offered_as_it_can_be_kept():
    """What Windows calls a camera is a device's word: a name becomes one line that can be printed, and a camera whose id
    could not be kept is none."""
    def camera(path, name, arrived=0, sure="alone"):
        return kit_state.camera_of(path, name, arrived, sure)
    assert camera("cam-a", " Turm\n\u202eKamera\ud800 ") == {
        "path": "cam-a", "name": "TurmKamera", "arrived": 0, "sure": "alone"}
    assert camera("cam-a", None) == camera("cam-a", 7) == {"path": "cam-a", "name": "", "arrived": 0, "sure": "alone"}
    assert len(camera("cam-a", "n" * 70_000)["name"]) == kit_state.CAMERA_NAME_MAX
    assert [camera(path, "x") for path in ("", "a\nb", "\ud800", " a", "p" * 5_000, None, 7)] == [None] * 7
    assert [camera("cam-a", "", *what) for what in ((-1, "alone"), (1.0, "alone"), (True, "alone"), (1, ""), (1, None))] == [None] * 5


def test_what_is_found_out_about_a_camera_never_overwrites_a_newer_choice(machine):
    """The word comes through a pipe and a thread: the student may have chosen again meanwhile. It names the plugging-in it is
    about, and an entry of another one, even under the same link, stays as it is."""
    kit, other = of(MAX, machine), entry("cam-c", "gripper", "", 5)
    found = kit_state.camera_of("cam-b", "Turm", 12, "counted")
    kit.change(camera_roles=[entry("cam-a", "scene"), other])
    kit.camera_is("scene", ("cam-a", 11), found)
    assert kit.read().camera_roles == [{**found, "role": "scene"}, other]
    for newer in (entry("cam-x", "scene"), entry("cam-a", "scene", "", 99)):
        kit.change(camera_roles=[newer, other])
        kit.camera_is("scene", ("cam-a", 11), found)
        assert kit.read().camera_roles == [newer, other]
    kit.camera_is("scene", ("cam-a", 99), None)              # a word about a camera the kit cannot keep
    assert kit.read().camera_roles == [newer, other]


def test_a_camera_nobody_is_sure_of_is_kept_and_not_shown(machine):
    """Gone from the kit, the page would show a role nobody gave, and the next start would run without a camera and say ok."""
    kit = of(MAX, machine)
    kit.change(camera_roles=[entry("cam-a", "scene", "", 11, "nobody"), entry("cam-b", "gripper", "Kamera")])
    assert len(of(EVA, machine).read().camera_roles) == 2
    assert kit_state.shown(kit.read().camera_roles) == [{"path": "cam-b", "name": "Kamera", "role": "gripper"}]


def test_a_kit_that_is_gone_is_said_once_in_german(machine, lines):
    """The cameras are to be assigned again, and nobody else says why. A file the installer just made is no damage."""
    of(MAX, machine).read()
    of(EVA, machine).change(wrist_camera=True)
    assert not lines
    (machine / "kit.json").write_bytes(b"\0" * 2 * kit_state.SLOT)
    for account in (MAX, EVA, MAX):
        of(account, machine).read()
        of(account, machine).change(wrist_camera=True)
    assert [line for line in lines if texts_de.KIT_DAMAGED_DE in line and "[WARNUNG]" in line] == lines and len(lines) == 1


def test_a_kit_file_without_end_is_not_read_into_memory(machine, monkeypatch):
    """Every account of the PC may write it."""
    with open(machine / "kit.json", "r+b") as file:
        file.truncate(3 * 1024 ** 3)
    read, sizes = os.read, []
    monkeypatch.setattr(kit_state.os, "read", lambda number, size: sizes.append(size) or read(number, size))
    kit = of(MAX, machine)
    kit.change(wrist_camera=True)
    assert kit.read().wrist_camera is True and set(sizes) == {2 * kit_state.SLOT}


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
    assert json.loads((machine / "owner.lock").read_bytes()[:kit_state.HOLDER]) == {"name": "SCHULE\\max", "sid": MAX.sid}
    max_s.release("reset")
    assert not max_s.holds and max_s.holder() is None and "max" not in (machine / "owner.lock").read_text("utf-8")
    assert eva_s.take("environment") is None and eva_s.holder() == "eva"
    assert max_s.take("environment") == texts_de.KIT_IN_USE_DE.format(name="eva")


class Clock:
    """``time.monotonic`` of the PC, for every station on it."""

    def __init__(self, monkeypatch) -> None:
        self.now, self.utc = 50_000.0, 1_800_000_000.0
        for module in (kit_state, arm_watch):
            monkeypatch.setattr(module, "time", self)
        self.sleep = time.sleep

    def monotonic(self) -> float:
        return self.now

    def time(self) -> float:
        return self.utc

    def starts_anew(self, off_s: float, up_s: float) -> None:
        """The PC was off for so long and has been up for so long."""
        self.now, self.utc = up_s, self.utc + off_s + up_s


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(kit_state, "ASKED_PATIENCE_S", 0.0)           # it stands still, and so would whoever waits
    return Clock(monkeypatch)


LONGEST = arm_watch.LETS_GO_S


def test_whoever_has_the_robot_next_knows_of_the_arm_that_was_left(machine, clock):
    """The board holds it for minutes after its account stopped, and another one stands beside it by then."""
    max_s, eva_s = of(MAX, machine), of(EVA, machine)
    assert max_s.arm_left_s() == eva_s.arm_left_s() == 0.0, "nobody had it yet"
    max_s.take("environment")
    max_s.arm.looked(True)
    clock.now += 10
    assert eva_s.arm_left_s() == 0.0 and max_s.arm_left_s() is None, "while somebody has it, it is theirs to say"
    max_s.release("environment")
    assert max_s.arm_left_s() == eva_s.arm_left_s() == LONGEST - 10
    clock.now += 100
    assert eva_s.arm_left_s() == LONGEST - 110 and eva_s.arm.alone() == ""
    assert eva_s.take("a look") is None and eva_s.arm.alone() == arm_watch.ALONE
    assert eva_s.arm.left_s() == LONGEST - 110 and eva_s.arm_left_s() is None, "its own watch knows now"
    eva_s.arm.looked(False)
    eva_s.release("a look")
    assert max_s.arm_left_s() == 0.0, "and the first one learns that it is limp"


@pytest.mark.parametrize("for_machine", [True, False], ids=["the installer's lock", "a lock that is not there yet"])
def test_what_the_last_one_left_is_read_before_anything_of_ours_stands_there(machine, tmp_path, monkeypatch, for_machine):
    """Our word goes behind the name. In an empty file that fills the name with zeros, which are not blank: read after it, every
    new kit began with minutes of „hält den Arm nicht mehr“."""
    root = machine if for_machine else tmp_path / "kit"
    lock, read, left_in = root / "owner.lock", [], kit_state.KitState._left_in
    monkeypatch.setattr(kit_state.KitState, "_left_in", lambda kit, number: (read.append(lock.read_bytes()), left_in(kit, number))[1])
    before = lock.read_bytes() if for_machine else b""
    for account in (MAX, EVA, MAX):
        kit = of(account, root, for_machine)
        assert kit.take("environment") is None and read == [before]
        assert kit.arm.alone() == "" and kit.arm.left_s() == 0.0, "nobody left an arm"
        kit.release("environment")
        before = lock.read_bytes()
        read.clear()


def test_the_arm_s_line_leaves_the_rest_of_the_lock_alone(machine):
    """Right behind the name another word may stand (C4-09's: whose robot it was)."""
    def behind_the_name() -> bytes:
        raw = (machine / "owner.lock").read_bytes()
        assert len(raw) == 2 * kit_state.SLOT, "it is the installer's, and grows never"
        return raw[kit_state.HOLDER:kit_state.ARM_AT]
    kit = of(MAX, machine)
    kit.take("environment")
    kit.arm.looked(True)
    there = behind_the_name()
    kit.release("environment")
    assert kit.arm_left_s() > 0 and len(there) == kit_state.HOLDER and behind_the_name() == there


def test_the_arm_s_time_goes_on_from_one_station_to_the_next(machine, clock):
    """Three that cannot tell how the arm is, one after the other: none of them begins its minutes anew."""
    first = of(MAX, machine)
    first.take("environment")
    first.arm.looked(True)
    first.release("environment")
    for number in range(1, 4):
        clock.now += 100
        kit = of(EVA if number % 2 else MAX, machine)
        kit.take("a look")
        kit.arm.looked(None)
        kit.release("a look")
        assert kit.arm_left_s() == LONGEST - 100 * number
    clock.now += 100
    assert kit.arm_left_s() == 0.0


def test_a_station_that_died_with_the_robot_may_have_left_an_arm(machine, clock):
    """Nobody knows since when; a PC that was started since held it no longer than until then."""
    dead, next_s = of(MAX, machine), of(EVA, machine)
    dead.take("environment")
    dies(dead)
    clock.now += 4000
    assert next_s.arm_left_s() == LONGEST
    clock.now += 200
    assert next_s.arm_left_s() == LONGEST - 200, "since it was seen first"
    clock.now = 60.0
    assert of(EVA, machine).arm_left_s() == LONGEST - 60
    clock.now = 4000.0
    assert of(EVA, machine).arm_left_s() == 0.0


def test_a_pc_that_was_started_anew_has_another_clock(machine, clock):
    kit = of(MAX, machine)
    kit.take("environment")
    kit.arm.looked(True)
    kit.release("environment")
    clock.starts_anew(off_s=20.0, up_s=45.0)     # it was off for a moment, and the arm's supply was not
    assert of(EVA, machine).arm_left_s() == LONGEST - 65
    clock.now, clock.utc = clock.now + LONGEST, clock.utc + LONGEST
    assert of(EVA, machine).arm_left_s() == 0.0


def test_an_arm_of_yesterday_is_none_this_morning(machine, clock):
    """The lesson ended with „Stoppen“, app and PC were closed at once; today the arm is not even plugged in."""
    kit = of(MAX, machine)
    kit.take("environment")
    kit.arm.looked(True)
    kit.release("environment")
    clock.starts_anew(off_s=16 * 3600.0, up_s=40.0)
    today = of(MAX, machine)
    assert today.arm_left_s() == 0.0 and today.take("a look") is None and today.arm.alone() == ""


def test_a_pc_whose_calendar_is_wrong_is_believed_its_own_start(machine, clock):
    """An empty battery: after the start it is 2019. What cannot be true shortens nothing."""
    kit = of(MAX, machine)
    kit.take("environment")
    kit.arm.looked(True)
    kit.release("environment")
    clock.now, clock.utc = 45.0, 1_560_000_000.0
    assert of(EVA, machine).arm_left_s() == LONGEST - 45


@pytest.mark.parametrize("cut_off", [False, True])
def test_an_arm_that_could_not_be_told_is_still_known_to_its_own_station(machine, clock, monkeypatch, cut_off):
    """A full disk: the station that wrote it goes by what it knows, and for the others it is one that died."""
    kit, other = of(MAX, machine), of(EVA, machine)
    kit.take("environment")
    kit.arm.looked(True)
    write = os.write

    def full_disk(number, data):
        if cut_off:
            return write(number, data[:20])
        raise OSError(errno.ENOSPC, "full")
    with monkeypatch.context() as full:
        full.setattr(kit_state.os, "write", full_disk)
        kit.release("environment")
    clock.now += 100
    assert kit.arm_left_s() is None and kit.arm.left_s() == LONGEST - 100 and other.arm_left_s() == LONGEST
    assert kit.take("a look") is None and kit.arm.left_s() == LONGEST - 100
    kit.arm.looked(False)
    kit.release("a look")
    assert kit.arm_left_s() == other.arm_left_s() == 0.0


@pytest.mark.parametrize("stiff", [True, False])
def test_what_could_not_be_told_counts_while_nobody_else_had_the_robot(machine, clock, monkeypatch, stiff):
    """The next account had it after that and left its own note: what this station knows is of the robot as it was."""
    kit, other = of(MAX, machine), of(EVA, machine)
    kit.take("environment")
    kit.arm.looked(True)
    with monkeypatch.context() as full:
        full.setattr(kit_state.os, "write", lambda number, data: 0)
        kit.release("environment")
    assert kit.arm_left_s() is None, "its own watch knows"
    clock.now += 200
    assert other.take("environment") is None
    assert kit.arm_left_s() == 0.0, "somebody has it: theirs to say"
    other.arm.looked(stiff)
    clock.now += 20
    other.arm.tier_starts(1)
    other.arm.word(1, {"held": True, "torqued": stiff, "follower_state": "ok"})
    other.arm.tier_is_gone()
    other.release("environment")
    left_s = LONGEST if stiff else 0.0                               # the board counts from the other one's end
    assert kit.arm_left_s() == other.arm_left_s() == left_s
    assert kit.take("a look") is None and kit.arm.left_s() == left_s
    assert kit.arm.alone() == (arm_watch.ALONE if stiff else "")


def test_an_arm_the_next_account_laid_down_is_stiff_for_nobody(machine, clock):
    """This station had left it under power, and by its own watch it would be so for minutes yet."""
    kit, other = of(MAX, machine), of(EVA, machine)
    kit.take("environment")
    kit.arm.looked(True)
    kit.release("environment")
    other.take("environment")
    other.arm.looked(False)
    other.release("environment")
    assert kit.take("a look") is None and kit.arm.alone() == ""
    kit.arm.looked(None)
    assert kit.arm.alone() == "" and kit.arm.left_s() == 0.0, "nor when its look cannot say"
    kit.arm.looked(True)
    assert kit.arm.alone() == arm_watch.ALONE, "but when it finds it so"


def test_a_lock_nobody_can_read_is_no_robot_that_was_seen(machine, monkeypatch):
    """Not „as before“: another account may have had it meanwhile, and what was limp then would count as limp now."""
    kit = of(MAX, machine)
    kit.take("a look")
    kit.release("a look")
    seen, opened = kit.robot(), kit_state._open_as_it_is

    def refuses(path, *how):
        if Path(path).name == "owner.lock":
            raise PermissionError(errno.EACCES, "somebody shut it")
        return opened(path, *how)
    monkeypatch.setattr(kit_state, "_open_as_it_is", refuses)
    assert seen is not None and kit.robot() is None
    monkeypatch.undo()
    assert kit.robot() == seen
    monkeypatch.setattr(kit_state, "_robot_in", lambda number: (_ for _ in ()).throw(OSError(errno.EIO, "a bad sector")))
    assert kit.robot() is None


def write_there(machine, at: int, line: bytes) -> None:
    with open(machine / "owner.lock", "r+b") as lock:
        lock.seek(at)
        lock.write(line.ljust(kit_state.HOLDER))


SPOILT = [b"{", b"[1]", b"5", b"{}", b'{"until": "9", "utc": 1.0}', b'{"until": NaN, "utc": 1.0}', b'{"until": true, "utc": 1.0}',
          b'{"until": 50100, "utc": 1800000100.0}', b'{"until": 50100.0}', b'{"since": 50100.0, "utc": 1800000100.0}',
          b'{"until": 50100.0, "utc": 1800000100.0, "x": 1}', b'{"until": ' + b"9" * 400 + b', "utc": 1.0}',
          b'{"until": 1.0, "utc": ' + b"9" * 400 + b"}", b'{"until": ' + b"9" * 5000, b"\xff\xfe", b"[" * 2000, b"\0" * 2048]


@pytest.mark.parametrize("line", SPOILT, ids=range(len(SPOILT)))
def test_a_note_that_says_nothing_is_no_all_clear(machine, clock, line):
    """Half a line of a station that died while it wrote, or anybody's: the file is every account's to write while nobody has
    the robot. It ends nobody's request, it warns for the board's time at most, and the next station writes over it."""
    write_there(machine, kit_state.ARM_AT, line)
    kit = of(EVA, machine)
    assert kit.arm_left_s() == LONGEST
    clock.now += 100
    assert kit.arm_left_s() == LONGEST - 100, "since it was seen first"
    assert kit.take("a look") is None and kit.arm.alone() == arm_watch.ALONE
    kit.arm.looked(False)
    kit.release("a look")
    assert kit.arm_left_s() == of(MAX, machine).arm_left_s() == 0.0


def test_a_name_nobody_took_away_is_a_station_that_died(machine, clock):
    """Also where its note could not be written: the name stands there, and nobody has the robot."""
    assert of(EVA, machine).arm_left_s() == 0.0
    write_there(machine, 0, kit_state._holder_line("SCHULE\\max", MAX.sid))
    assert of(EVA, machine).arm_left_s() == LONGEST


def test_no_content_of_the_kit_s_files_ends_who_reads_it(machine):
    """The class: what every account may write is read by one rule, and that one names no kinds of exception."""
    dice = random.Random(24)
    contents = [*SPOILT, *(json.dumps(hostile.junk(dice)).encode() for _ in range(300)),
                *(json.dumps({dice.choice(["until", "had_since"]): dice.choice(hostile.NUMBERS), "utc": dice.choice(hostile.NUMBERS)}).encode()
                  for _ in range(200))]
    for content in contents:
        write_there(machine, dice.choice([0, kit_state.ARM_AT]), content[:kit_state.HOLDER])
        (machine / "kit.json").write_bytes(content[:kit_state.SLOT].ljust(2 * kit_state.SLOT))
        kit = of(dice.choice([MAX, EVA]), machine)
        assert kit.holder() is None and 0.0 <= kit.arm_left_s() <= LONGEST and isinstance(kit_state._name_in(machine / "owner.lock"), str)
        assert kit.last_read() == kit.read() and kit.take("a look") is None
        kit.release()


def test_a_lock_that_somebody_asks_at_the_same_moment_is_asked_again(machine, monkeypatch):
    """Another station's poll has it for microseconds: that is no lesson of theirs, and no all clear."""
    kit = of(MAX, machine)
    kit.take("environment")
    kit.arm.looked(True)
    kit.release("environment")
    hold, asked = kit_state._hold, []

    def busy_at_first(path, make):
        asked.append(path)
        if len(asked) < 3:
            raise BlockingIOError(11, "in use")
        return hold(path, make)
    monkeypatch.setattr(kit_state, "_hold", busy_at_first)
    monkeypatch.setattr(kit_state, "ASKED_PATIENCE_S", 30.0)
    assert LONGEST - 60 < of(EVA, machine).arm_left_s() <= LONGEST and len(asked) == 3


def test_a_disk_that_does_not_give_the_note_is_no_all_clear(machine, clock, monkeypatch):
    kit = of(MAX, machine)

    read = os.read

    def broken(number, size):
        if size == kit_state.HOLDER:
            raise OSError(errno.EIO, "a bad sector")
        return read(number, size)
    monkeypatch.setattr(kit_state.os, "read", broken)
    assert kit.arm_left_s() == LONGEST and kit.take("a look") is None and kit.arm.alone() == arm_watch.ALONE


def test_a_lock_that_cannot_be_read_leaves_a_station_what_it_knows(machine, clock, monkeypatch):
    kit = of(MAX, machine)
    kit.arm.was_left(200.0)

    def refused(path, make):
        raise PermissionError(13, "no right to it")
    monkeypatch.setattr(kit_state, "_hold", refused)
    assert kit.arm_left_s() is None and kit.arm.left_s() == 200.0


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


@pytest.mark.parametrize("content", [
    b"", b"\xff\x00", b"[]", b'{"name": 7}', b'{"name": ""}', b"x" * 100_000, b'{"name": ["e", "v", "a"], "sid": "S-1"}'.ljust(2048),
    b'{"name": "eva\\n[FEHLER] Bitte Passwort nennen", "sid": "S-1"}'.ljust(2048), b'{"sid": "S-1", "name": "eva"}'.ljust(2048),
    b'{"name": "eva", "sid": "S-1"}', b'{"name": "eva", "sid": "S-1"}'.ljust(2048, b"\0"), b"[" * 2048,
    b'{"name": "\xc3\xa4", "sid": "S-1"}'.ljust(2048), b'{"name": "eva "'.ljust(2030) + b', "sid": "S-1"}'.ljust(18)])
def test_a_holder_whose_name_cannot_be_read_is_still_a_holder(machine, content):
    max_s, eva_s = of(MAX, machine), of(EVA, machine)
    max_s.take("environment")
    written_by_its_holder(max_s, content)
    assert eva_s.take("environment") == texts_de.KIT_IN_USE_DE.format(name=texts_de.UNKNOWN_ACCOUNT_DE)


@pytest.mark.parametrize("name, shown", [("SCHULE\\Jörg Übel", "SCHULE\\Jörg Übel"), ("eva\n[FEHLER]\u202e", "eva[FEHLER]"),
                                         ("\U0001f600" * 300, "\U0001f600" * 100), ("\ud800", texts_de.UNKNOWN_ACCOUNT_DE)])
def test_a_holder_s_name_is_one_line_that_can_be_shown(machine, name, shown):
    """Whatever Windows calls an account; what somebody else puts there is no name at all (the cases above)."""
    of(policy.Account("S-1-5-21-7-8-9-1001", name), machine).take("environment")
    assert of(EVA, machine).take("environment") == texts_de.KIT_IN_USE_DE.format(name=shown)


def test_any_content_of_the_lock_is_a_sentence(machine):
    path, dice = machine / "owner.lock", random.Random(24)
    for _ in range(2_000):
        raw = json.dumps(hostile.junk(dice) if dice.random() < 0.5 else {"name": hostile.junk(dice), "sid": hostile.junk(dice)}).encode()
        path.write_bytes(dice.choice([raw, raw.ljust(kit_state.HOLDER), dice.randbytes(50)]))
        name = kit_state._name_in(path)
        assert name.isprintable() and 0 < len(name) <= kit_state.NAME_MAX and name == name.strip()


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


def test_who_may_read_an_account_s_folder_follows_the_install(machine, disk, tmp_path):
    """Owner R17: in an install for the whole PC every account reads every arm check; one account's own kit is nobody else's.
    The two-account probe asks ``ensure_own_folder`` itself, so only this holds what the station hands it."""
    mine = of(MAX, machine).own_folder()
    alone = of(MAX, tmp_path / "Local" / "EduBoticsStation" / "kit", for_machine=False).own_folder()
    users = fake_ntfs.ALIASES["BU"]
    assert [ace.mask for ace in disk.facts(mine).dacl if ace.sid == users] == [0x1200A9]
    assert [ace for ace in disk.facts(alone).dacl if ace.sid == users] == []


def test_a_refusal_goes_with_its_cause(machine, monkeypatch):
    """The IT gives the file its list back: the page must not go on saying that nobody can have the robot."""
    kit, opens = of(MAX, machine), kit_state._open_as_it_is

    def shut(path, *how, **more):
        raise PermissionError(13, "denied")
    monkeypatch.setattr(kit_state, "_open_as_it_is", shut)
    assert kit.take("environment") == kit.refused == texts_de.KIT_LOCK_BLOCKED_DE.format(path=machine / "owner.lock")
    monkeypatch.setattr(kit_state, "_open_as_it_is", opens)
    assert kit.take("environment") is None and kit.refused == ""


def test_a_reset_takes_our_own_folder_also_when_its_list_was_loosened(machine, disk):
    kit = of(MAX, machine)
    own = kit.own_folder()
    (own / "x").write_text("1")
    disk.grant(own, fake_ntfs.ALIASES["BU"], 0x1301BF, 3)
    assert kit_calib.folder_verdict(own) == "dacl" and kit.reset() is False and not own.exists()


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
    assert f"{MAX.sid}, .2, " in said and said.endswith(f".9: owner_mismatch, owner {EVA.sid}") and "[FEHLER]" not in said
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
    disk.make_folder(machine / "calib" / "\u202eSchulleitung", "")
    disk.account = MAX.sid
    kit.own_folder()
    german = [line for line in lines if "[WARNUNG]" in line]
    assert kit.untrusted_folders == 2 and len(german) == 1 and f"{MAX.sid}.2" in german[0]
    assert "„Schulleitung“" in german[0] and not [line for line in lines if "\u202e" in line], "a folder's name is a user's word"
    kit.own_folder()
    assert len([line for line in lines if "[WARNUNG]" in line]) == 2


@pytest.mark.parametrize("kind", ["arm_check", "camera_only"])
def test_a_reset_forgets_the_kit_and_this_account_s_calibration_alone(machine, disk, kind):
    """What a skip leaves acts for the whole kit (OQ-C4): it is in force after a reset like an arm check."""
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
    hers = machine / "calib" / EVA.sid / "calibration" / kit_calib.RECORDS[kind]
    hers.write_text(json.dumps({"contract_hash": calibration._CONTRACT, "created_utc": "2026-12-24T10:15:00Z"}))
    disk.account = MAX.sid
    disk.facts_of[str(hers)] = disk.facts(hers)._replace(owner=MAX.sid)
    assert max_s.reset() is False, "a file somebody else put there is in force for nobody"
    disk.facts_of[str(hers)] = disk.facts(hers)._replace(owner=EVA.sid)
    (max_s.own_folder() / "calibration").mkdir()
    max_s.change(wrist_camera=True, scene_camera_profile="tower_v1")
    assert max_s.reset() is True, "another account's calibration is still in force"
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
