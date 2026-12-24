# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the station says of the calibration the robot works with (spec C, C4-11; Appendix 4 B4, owner R17):
``/status.kit.arm_check`` and the Protokoll. Which one it is is ``test_kit_admit.py``'s.
"""

from __future__ import annotations

import json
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
TODAY = {"contract_hash": calibration._CONTRACT}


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


def looked(kit, sid: str = A) -> dict:
    its = calibration.Calibration(kit, sid)
    assert its.said() is None, "nobody has looked yet"
    assert its.look() is its.said()["present"]
    return its.said()


def heard(kit, word: dict, sid: str = A) -> dict:
    its = calibration.Calibration(kit, sid)
    its.heard({"event": "arm_check", "present": True, "kind": "arm_check", "created_utc": AT, "folder": B, "code": "adopted",
               "changed": False, "unread": [], "refused": [], **word})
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
                           "own": False, "code": "adopted",
                           "message": texts_de.CALIBRATION_DE["adopted"].format(name="„eva“", day="24.12.2026")}
    assert looked(kit, B)["own"] is True


def test_why_it_holds_is_what_the_last_start_wrote_down(kit, disk):
    record = {**TODAY, "created_utc": AT}
    put(kit, disk, B, record)
    put(kit, disk, A, None, seen=[kit_calib.fingerprint(record)], code="replaced",
        holds={"fingerprint": kit_calib.fingerprint(record), "folder": B})
    assert looked(kit)["code"] == "replaced" and "beiseitegelegt" in looked(kit)["message"]


def test_none_that_never_was_and_one_that_is_gone_are_two_things(kit, disk):
    assert looked(kit) == {"present": False, "kind": None, "created_utc": None, "account": None, "sid_tail": None, "own": False,
                           "code": "none", "message": ""}
    put(kit, disk, A, None, code="adopted", holds={"fingerprint": "0" * 64, "folder": B})
    assert looked(kit)["code"] == "gone" and looked(kit)["message"] == texts_de.CALIBRATION_DE["gone"]
    put(kit, disk, A, None, code="rejected")
    assert looked(kit)["message"] == texts_de.CALIBRATION_DE["rejected"], "what the last start found is still so"


def test_a_calibration_of_another_contract_is_none_and_says_so(kit, disk):
    put(kit, disk, B, {"contract_hash": "0" * 64, "created_utc": AT})
    said = looked(kit)
    assert (said["present"], said["code"], said["account"]) == (False, "contract_changed", "eva")
    assert said["message"] == texts_de.CALIBRATION_DE["contract_changed"]


def test_folders_that_cannot_be_read_are_no_answer(kit, disk, lines):
    its = calibration.Calibration(kit / "nowhere", A)
    assert its.look() is False and its.said() is None and "cannot be read" in lines[0]


@pytest.mark.parametrize("code", texts_de.CALIBRATION_DE)
def test_each_reason_has_its_sentence(kit, disk, lines, code):
    gone = code in ("gone", "rejected")
    said = heard(kit, {"code": code, "changed": True, **({"present": False, "folder": None, "created_utc": None} if gone else {})})
    assert said["code"] == code and said["message"] and "{" not in said["message"] and "None" not in said["message"]
    assert [line for line in lines if f"[WARNUNG] {said['message']}" in line] == lines[-1:], "once, and in the Protokoll"
    if code in ("adopted", "replaced", "older"):
        assert "„eva“ vom 24.12.2026" in said["message"]


def test_a_start_that_changed_nothing_says_nothing(kit, disk, lines):
    assert heard(kit, {})["message"] and lines == []


def test_an_account_nobody_knows_any_more_is_named_by_its_number(kit, disk, lines):
    said = heard(kit, {"folder": "S-1-12-1-111-222-333-4444.2", "changed": True})
    assert (said["account"], said["sid_tail"], said["own"]) == (None, "4444", False)
    assert "von einem Konto, das dieser PC nicht kennt (…-4444) vom 24.12.2026" in said["message"] and len(lines) == 1


def test_what_could_not_be_read_and_what_was_refused_is_said(kit, disk, lines):
    many = [f"{A}.2", B, *(f"{A.rpartition('-')[0]}-{number}" for number in range(2000, 2100))]
    said = heard(kit, {"code": "own", "folder": A, "unread": many, "refused": [B]})
    assert said["message"] == texts_de.CALIBRATION_UNREAD_DE.format(names="„max“, „eva“, einem Konto, das dieser PC nicht kennt (…-2000) …")
    assert len(lines) == 2 and texts_de.CALIBRATION_REFUSED_DE.format(names="„eva“") in lines[1]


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
