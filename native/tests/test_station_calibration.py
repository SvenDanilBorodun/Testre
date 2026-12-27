# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the station says of the calibration the robot works with (spec C, C4-11; Appendix 4 B4, owner R17):
``/status.kit.arm_check`` and the Protokoll. Which one it is is ``test_kit_admit.py``'s.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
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
from edubotics_station import calibration, texts_de  # noqa: E402
from fake_ntfs import A, B  # noqa: E402

pytestmark = pytest.mark.depsfree
AT = "2026-12-24T10:15:00Z"
TODAY = {"contract_hash": calibration._CONTRACT, "fixture_id": "tower_v1", "profile_id": "v1_studio"}


@pytest.fixture
def disk(monkeypatch):
    security = fake_ntfs.Security()
    monkeypatch.setattr(kit_calib, "SYSTEM", security)
    return security


@pytest.fixture
def kit(tmp_path, disk):
    disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(tmp_path / "Station" / "kit")
    return tmp_path / "Station" / "kit"


@pytest.fixture
def lines(monkeypatch) -> list:
    said: list = []
    monkeypatch.setattr(SINK, "emit", said.append)
    return said


def put(kit, disk, sid: str, record, seen=(), holds=None, code="", kind="arm_check") -> None:
    disk.account = sid
    folder = kit_calib.ensure_own_folder(kit, sid, True) / kit_calib.CALIBRATION
    folder.mkdir(exist_ok=True)
    if record is not None:
        (folder / kit_calib.RECORDS[kind]).write_text(json.dumps(record))
    (folder / kit_calib.SEEN).write_text(json.dumps({"v": 1, "seen": list(seen), "holds": holds, "code": code}))


def put_a_copy(kit, disk, sid: str, record, of: str, code: str, there=True) -> None:
    """What the last start of ``sid`` left: it had taken this one of ``of``, and its copy is there, or could not be brought in."""
    mark = kit_calib.fingerprint(record)
    put(kit, disk, sid, record if there else None, seen=[mark], code=code, holds={"fingerprint": mark, "folder": of})
    listed = kit / "calib" / sid / kit_calib.CALIBRATION / kit_calib.SEEN
    listed.write_text(json.dumps({**json.loads(listed.read_text("utf-8")), "copies": {mark: of}}))


def looked(kit, sid: str = A) -> dict:
    its = calibration.Calibration(kit, sid)
    assert its.said() is None, "nobody has looked yet"
    assert its.look() is its.said()["present"]
    return its.said()


def heard(kit, word: dict, sid: str = A) -> dict:
    its = calibration.Calibration(kit, sid)
    its.heard({"event": "arm_check", "present": True, "kind": "arm_check", "created_utc": AT, "folder": B, "code": "adopted",
               "changed": False, "unread": [], **word})
    end = time.monotonic() + 30
    while its.said() is None:
        assert time.monotonic() < end
        time.sleep(0.002)
    for thread in threading.enumerate():
        if thread.name == "station-calibration":
            thread.join(30)
    return its.said()


def test_whose_the_next_start_takes(kit, disk):
    first = {**TODAY, "created_utc": "2030-01-01T00:00:00Z"}
    put(kit, disk, A, first, code="own", holds={"fingerprint": kit_calib.fingerprint(first), "folder": A})
    assert looked(kit) == {"present": True, "kind": "arm_check", "created_utc": "2030-01-01T00:00:00Z", "account": "max",
                           "sid_tail": None, "own": True, "code": "own", "message": ""}
    put(kit, disk, B, {**TODAY, "created_utc": AT}, seen=[kit_calib.fingerprint(first)], kind="camera_only")
    assert looked(kit) == {"present": True, "kind": "camera_only", "created_utc": AT, "account": "eva", "sid_tail": None,
                           "own": False, "code": "next",
                           "message": "Beim nächsten Start gilt die Kalibrierung von „eva“ vom 24.12.2026 (Arm-Check übersprungen), "
                                      "wenn sie verwendbar ist."}
    assert looked(kit, B)["own"] is True


ONE, TWO = "02000000000a", "02000000000b"


def test_the_arm_is_known_a_moment_after_the_calibrations(kit, disk):
    """„Arme verbinden“ reads the folders first and then asks the board who it is: what is said is of that arm from then on."""
    put(kit, disk, A, {**TODAY, "created_utc": "2030-01-01T00:00:00Z", "board": ONE}, holds=None)
    put(kit, disk, B, {**TODAY, "created_utc": "2031-01-01T00:00:00Z", "board": TWO})
    its = calibration.Calibration(kit, A)
    its.board_is(ONE)
    assert its.said() is None, "nobody has looked yet"
    assert its.look() and its.said()["account"] == "eva", "the newest of all, for nobody knows the arm yet"
    its.board_is(ONE)
    assert (its.said()["own"], its.said()["code"], its.said()["present"]) == (True, "own", True)
    its.board_is("02000000000c")
    said = its.said()
    assert (said["present"], said["code"], said["account"], said["message"]) == (
        False, "other_arm", None, texts_de.CALIBRATION_DE["other_arm"])
    its.board_is(None)
    assert its.said() == said, "a board that did not answer says nothing new"
    assert its.look() and its.said()["account"] == "eva", "another look, and perhaps another arm"


def test_what_the_last_start_with_this_arm_said_still_holds(kit, disk):
    """Our last start was with the second arm. Of the first one it is written down that an older one holds, or that a start had
    found it unfit; one that is there no more is gone."""
    older = {**TODAY, "created_utc": "2030-01-01T00:00:00Z", "board": ONE}
    mark = kit_calib.fingerprint(older)
    put(kit, disk, B, older)
    listed = kit / "calib" / A / kit_calib.CALIBRATION / kit_calib.SEEN
    for code, there, says in (("older", True, "older"), ("unfit", True, "unfit"), ("adopted", False, "gone")):
        put(kit, disk, A, older if there else None, seen=[mark, "0" * 64], holds={"fingerprint": "0" * 64, "folder": A}, code="own")
        listed.write_text(json.dumps({**json.loads(listed.read_text("utf-8")), "copies": {mark: B},
                                      "dates": {mark: ["2030-01-01T00:00:00Z", B, ONE], "0" * 64: ["2031-01-01T00:00:00Z", A, TWO]},
                                      "others": [{"board": ONE, "fingerprint": mark, "folder": B, "code": code, "over": []}]}))
        if not there:
            (kit / "calib" / B / kit_calib.CALIBRATION / "arm_check.json").unlink()
        its = calibration.Calibration(kit, A)
        its.look()
        its.board_is(ONE)
        assert its.said()["code"] == says, code


def test_what_lies_behind_a_shut_door_is_asked_for_by_arm(kit, disk, monkeypatch):
    """Our last start took the second arm's of B, and had seen one of the first arm there as well. B's folder is shut now."""
    put(kit, disk, B, {**TODAY, "created_utc": AT, "board": TWO})
    x, y = "a" * 64, "b" * 64
    put(kit, disk, A, None, seen=[x, y], holds={"fingerprint": y, "folder": B}, code="adopted")
    listed = kit / "calib" / A / kit_calib.CALIBRATION / kit_calib.SEEN
    listed.write_text(json.dumps({**json.loads(listed.read_text("utf-8")), "dates": {x: ["2030-01-01T00:00:00Z", B, ONE], y: [AT, B, TWO]}}))
    hold = disk.held
    monkeypatch.setattr(disk, "held", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied")) if B in str(path) else hold(path))
    its = calibration.Calibration(kit, A)
    its.look()
    for arm, day in ((ONE, "2030-01-01T00:00:00Z"), (TWO, AT)):
        its.board_is(arm)
        assert (its.said()["code"], its.said()["account"], its.said()["created_utc"]) == ("behind", "eva", day)


def test_why_it_holds_is_what_the_last_start_wrote_down(kit, disk):
    record = {**TODAY, "created_utc": AT}
    put(kit, disk, B, record)
    put_a_copy(kit, disk, A, record, B, "replaced")
    assert looked(kit)["code"] == "replaced" and "gilt nicht mehr" in looked(kit)["message"]
    (kit / "calib" / A / "calibration" / "arm_check.json").unlink()
    assert (looked(kit)["present"], looked(kit)["code"]) == (True, "next"), "it could not be brought in: it does not hold yet"


def test_what_the_gates_refused_is_not_promised_again(kit, disk):
    """The station cannot ask the gates; the last start did, and wrote it down."""
    record = {**TODAY, "created_utc": AT}
    put(kit, disk, B, record)
    put_a_copy(kit, disk, A, record, B, "unfit", there=False)
    said = looked(kit)
    assert (said["present"], said["code"], said["account"]) == (False, "unfit", "eva")
    assert said["message"].startswith("Die neueste Kalibrierung ist die von „eva“ vom 24.12.2026, und sie ist nicht verwendbar.")
    put(kit, disk, B, None)
    path = kit / "calib" / B / "calibration" / "arm_check.json"
    path.write_text("{")
    assert looked(kit)["code"] == "unfit" and "„eva“, und sie ist nicht verwendbar" in looked(kit)["message"]


def test_a_file_nobody_can_read_is_named_before_a_tier_ran_as_well(kit, disk):
    put(kit, disk, A, {**TODAY, "created_utc": AT})
    put(kit, disk, B, None)
    (kit / "calib" / B / "calibration" / "arm_check.json").write_text("{")
    said = looked(kit)
    assert (said["code"], said["message"]) == ("own", texts_de.CALIBRATION_UNREAD_DE.format(names="„eva“"))


def test_none_that_never_was_and_one_that_is_gone_are_two_things(kit, disk):
    assert looked(kit) == {"present": False, "kind": None, "created_utc": None, "account": None, "sid_tail": None, "own": False,
                           "code": "none", "message": ""}
    put(kit, disk, A, None, code="adopted", holds={"fingerprint": "0" * 64, "folder": B})
    assert looked(kit)["code"] == "gone" and looked(kit)["message"] == texts_de.CALIBRATION_DE["gone"]
    put(kit, disk, A, None, code="gone")
    assert looked(kit)["message"] == texts_de.CALIBRATION_DE["gone"], "what the last start found is still so"


def test_gone_is_said_only_of_what_was_looked_for(kit, disk, monkeypatch):
    """Whose we held cannot be read just now: nobody knows whether it lies there, and nothing older is called the newest."""
    put(kit, disk, B, None)
    put(kit, disk, A, None, code="adopted", holds={"fingerprint": "0" * 64, "folder": B})
    assert looked(kit)["code"] == "gone"
    hold = disk.held
    with monkeypatch.context() as patch:
        patch.setattr(disk, "held", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied")) if B in str(path) else hold(path))
        for code in ("adopted", "missing", "unfit"):
            put(kit, disk, A, None, code=code, holds={"fingerprint": "0" * 64, "folder": B})
            assert (looked(kit)["present"], looked(kit)["code"]) == (False, "behind")
            assert "„eva“ liegt in einem Ordner, der nicht gelesen werden konnte" in looked(kit)["message"]
            assert "Vielleicht ist dort eine neuere" not in looked(kit)["message"], "of that folder it speaks already"


def test_what_the_last_start_could_not_use_can_be_fit_after_an_update(kit, disk):
    record = {**TODAY, "created_utc": AT}
    put(kit, disk, B, record)
    put_a_copy(kit, disk, A, record, B, "contract_changed")
    assert (looked(kit)["present"], looked(kit)["code"]) == (True, "next")


def test_a_calibration_of_another_contract_is_none_and_says_so(kit, disk):
    put(kit, disk, B, {**TODAY, "contract_hash": "0" * 64, "created_utc": AT})
    said = looked(kit)
    assert (said["present"], said["code"], said["account"]) == (False, "contract_changed", "eva")
    assert said["message"] == texts_de.CALIBRATION_DE["contract_changed"]


def test_folders_that_cannot_be_read_are_no_answer(kit, disk, lines):
    its = calibration.Calibration(kit / "nowhere", A)
    assert its.look() is False and its.said() is None and "cannot be read" in lines[0]


@pytest.mark.parametrize("code", texts_de.CALIBRATION_DE)
def test_each_reason_has_its_sentence(kit, disk, lines, code):
    """Which state has which word is ``test_kit_admit.py``'s table."""
    said = heard(kit, {"code": code, "changed": True, "present": code not in ("gone", "none", "unfit", "missing", "shut"),
                       **({"folder": None, "created_utc": None} if code in ("gone", "none", "kept", "shut") else {})})
    assert said["code"] == code and "{" not in said["message"] and "None" not in said["message"] and "  " not in said["message"]
    if code in ("none", "own"):
        assert said["message"] == "" and lines == [], "there is nothing to say"
        return
    assert [line for line in lines if f"[WARNUNG] {said['message']}" in line] == lines[-1:], "once, and in the Protokoll"
    template = texts_de.CALIBRATION_DE[code]
    assert ("„eva“ vom 24.12.2026" in said["message"]) is ("{name}{day}" in template)
    assert (texts_de.CALIBRATION_NEWEST_DE in said["message"]) is (code == "adopted")


def test_a_start_that_changed_nothing_says_nothing(kit, disk, lines):
    assert heard(kit, {})["message"] and lines == []


def test_an_account_nobody_knows_any_more_is_named_by_its_number(kit, disk, lines):
    said = heard(kit, {"folder": "S-1-12-1-111-222-333-4444.2", "changed": True})
    assert (said["account"], said["sid_tail"], said["own"]) == (None, "4444", False)
    assert "von einem hier nicht bekannten Konto (…-4444) vom 24.12.2026" in said["message"] and len(lines) == 1


def test_what_could_not_be_read_is_said_and_nothing_against_it(kit, disk, lines):
    many = [f"{A}.2", B, *(f"{A.rpartition('-')[0]}-{number}" for number in range(2000, 2100))]
    said = heard(kit, {"code": "own", "folder": A, "unread": many})
    assert said["message"] == texts_de.CALIBRATION_UNREAD_DE.format(names="„max“, „eva“, einem hier nicht bekannten Konto (…-2000) …")
    assert len(lines) == 1 and said["message"] in lines[0], "in the Protokoll as well, although nothing changed"
    said = heard(kit, {"code": "adopted", "unread": [B]})
    assert texts_de.CALIBRATION_NEWEST_DE not in said["message"] and said["message"].endswith("Vielleicht ist dort eine neuere.")


def test_an_account_s_second_folder_is_its_own(kit, disk):
    """The first name was somebody else's (``kit_calib.ensure_own_folder``); the page says „own“ all the same."""
    put(kit, disk, A, {**TODAY, "created_utc": AT})
    (kit / "calib" / A).rename(kit / "calib" / f"{A}.2")
    assert (looked(kit)["own"], looked(kit)["code"], looked(kit)["message"]) == (True, "own", "")
    assert heard(kit, {"folder": f"{A}.2", "code": "own"})["own"] is True and looked(kit, B)["account"] == "max"


def test_our_copy_answers_for_a_folder_that_cannot_be_read(kit, disk, monkeypatch):
    """Else the page said that the calibration is gone, while the next start takes it from our copy."""
    record = {**TODAY, "created_utc": AT}
    put(kit, disk, B, record)
    mark = {"fingerprint": kit_calib.fingerprint(record), "folder": B}
    put(kit, disk, A, record, seen=[mark["fingerprint"]], code="adopted", holds=mark)
    listed = kit / "calib" / A / kit_calib.CALIBRATION / kit_calib.SEEN
    listed.write_text(json.dumps({**json.loads(listed.read_text("utf-8")), "copies": {mark["fingerprint"]: B}}))
    hold = disk.held
    monkeypatch.setattr(disk, "held", lambda path: disk.held_by_another(path) if B in str(path) else hold(path), raising=False)
    monkeypatch.setattr(disk, "held_by_another", lambda path: (_ for _ in ()).throw(PermissionError(13, "denied", str(path))),
                        raising=False)
    said = looked(kit)
    assert (said["present"], said["account"], said["code"]) == (True, "eva", "adopted")
    assert said["message"] == ("Es gilt die Kalibrierung von „eva“ vom 24.12.2026. "
                               + texts_de.CALIBRATION_UNREAD_DE.format(names="„eva“"))


def test_a_look_leaves_the_minute_to_the_arm(kit, disk, monkeypatch):
    """FAILS FIRST (checker's m1): „Arme verbinden“ waits for it, and one account with nine folders that never answer had cost
    40 of its 60 seconds. Ours is read first."""
    assert calibration.LOOK_S == 5.0
    from edubotics_station import supervisor

    assert 4 * calibration.LOOK_S < min(supervisor.LOOK_S, supervisor.PREPARE_S) - supervisor.PROXY_S
    monkeypatch.setattr(calibration, "LOOK_S", 0.5)
    put(kit, disk, B, {**TODAY, "created_utc": AT})
    for number in range(2, 9):
        put(kit, disk, A, {**TODAY, "created_utc": AT, "whose": number})
        (kit / "calib" / A).rename(kit / "calib" / f"{A}.{number}")
    put(kit, disk, A, {**TODAY, "created_utc": AT})
    folder, ever, tried = kit_calib._folder, threading.Event(), []

    def hangs(path):
        if path.name.startswith(A):
            tried.append(path.name)
            ever.wait(30)
        return folder(path)
    monkeypatch.setattr(kit_calib, "_folder", hangs)
    began = time.monotonic()
    look = calibration.Calibration(kit, B)
    assert look.look() is True and time.monotonic() - began < 5 and tried
    ever.set()
    assert look.said()["own"] and look.said()["message"].count("„max“") == 1, "one account, whatever its folders are called"


def test_the_day_is_this_pc_s(kit, disk, monkeypatch):
    if not hasattr(time, "tzset"):
        pytest.skip("Windows takes its zone from the system alone")
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    try:
        assert calibration._day("2026-12-24T23:30:00Z") == " vom 25.12.2026"
        assert [calibration._day(given) for given in (None, "", "gestern", "2026-12-24")] == [""] * 4
    finally:
        monkeypatch.undo()
        time.tzset()


ANSWERS = Path(__file__).resolve().parents[2] / ("physical_ai_tools/physical_ai_manager/src/pages/__tests__/"
                                                 "stationCalibrations.fixtures.json")


def answers(kit) -> dict:
    """``/status.kit.arm_check`` for every code, and for what is said beside it; the page's tests are given exactly these."""
    its, there = calibration.Calibration(kit, A), {"present": True, "kind": "arm_check", "created_utc": "2026-12-24T10:15:00Z",
                                                   "folder": B, "unread": [], "proven": True}
    none = {**there, "present": False}
    nobody = {**none, "kind": None, "created_utc": None, "folder": None}
    words = {"own": {**there, "folder": A}, "kept": {**there, "folder": None}, **dict.fromkeys(("adopted", "replaced", "older", "next"), there),
             **dict.fromkeys(("missing", "unfit", "contract_changed"), none), "behind": {**none, "unread": [B]}}
    said = {code: {"code": code, **words.get(code, nobody)} for code in texts_de.CALIBRATION_DE}
    said |= {"own, and nobody knows whether it is the newest": {**said["own"], "proven": False},
             "own, and a folder could not be read": {**said["own"], "unread": [B]},
             "own, a skip": {**said["own"], "kind": "camera_only"}, "adopted, a skip": {**said["adopted"], "kind": "camera_only"},
             "adopted, and nobody knows whether it is the newest": {**said["adopted"], "proven": False},
             "adopted, and a folder could not be read": {**said["adopted"], "unread": [B]}}
    return {name: its._as_shown(word) for name, word in said.items()}


def test_the_page_s_tests_are_given_what_the_station_says_today(kit, disk):
    """A sentence or a code that changes is written anew with ``EDUBOTICS_WRITE_FIXTURES=1``, and the page's tests say what they
    make of it."""
    given = answers(kit)
    if os.environ.get("EDUBOTICS_WRITE_FIXTURES") == "1":
        ANSWERS.write_text(json.dumps(given, ensure_ascii=False, indent=1) + "\n", "utf-8")
    assert json.loads(ANSWERS.read_text("utf-8")) == given


def test_a_name_nobody_answers_for_holds_nothing(kit, disk, monkeypatch):
    """A laptop of a domain at home. What came later is not covered by the answer that comes too late."""
    ever, slow = threading.Event(), threading.Event()

    def name_of(sid):
        if sid == B:
            slow.set()
            ever.wait(30)
        return "x"
    monkeypatch.setattr(disk, "name_of", name_of)
    its, began = calibration.Calibration(kit, A), time.monotonic()
    its.heard({"present": True, "kind": "arm_check", "created_utc": AT, "folder": B, "code": "adopted"})
    assert time.monotonic() - began < 1 and slow.wait(30)
    its.heard({"present": True, "kind": "arm_check", "created_utc": AT, "folder": A, "code": "own"})
    end = time.monotonic() + 30
    while its.said() is None:
        assert time.monotonic() < end
        time.sleep(0.002)
    ever.set()
    for thread in threading.enumerate():
        if thread.name == "station-calibration":
            thread.join(30)
    assert its.said()["own"] is True


def test_a_look_waits_for_no_name(kit, disk, monkeypatch):
    monkeypatch.setattr(calibration, "NAME_S", 0.1)
    put(kit, disk, B, {**TODAY, "created_utc": AT})
    ever = threading.Event()
    monkeypatch.setattr(disk, "name_of", lambda sid: ever.wait(30) and "x")
    began = time.monotonic()
    said = looked(kit)
    ever.set()
    assert time.monotonic() - began < 10 and (said["present"], said["account"], said["sid_tail"]) == (True, None, "1002")


def test_the_station_needs_no_numpy_for_it():
    """The System page comes up on a PC whose robot stack does not load."""
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from edubotics_station import kit_state; "
            "sys.exit('numpy' in sys.modules or 'physical_ai_server' in sys.modules)")
    assert subprocess.run([sys.executable, "-c", code, str(ENGINE)], timeout=60).returncode == 0
