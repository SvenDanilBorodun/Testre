# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Which stored calibration a start takes (spec C, C4-11; Appendix 4 B6, owner R17, OQ-C4).

Two and three accounts of one PC over real records (``tools/calibrations.py``): the real ``arm_check.run`` and
``camera_only.run`` of a simulated kit, written by today's own store, read by it, and shown by today's own service. What
owners and lists on a real disk do is the two-account probe's (``test_kit_acl_two_accounts.py``).
"""

from __future__ import annotations

import ast
import collections
import contextlib
import copy
import datetime
import errno

import json
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import threading
import time

import pytest

ENGINE = Path(__file__).resolve().parents[1] / "engine"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import calibrations  # noqa: E402
from calibrations import A, B, C, SIZE, V1, Pc  # noqa: E402
import fake_ntfs  # noqa: E402
import product_path  # noqa: E402
from edubotics_station import calibration, texts_de  # noqa: E402
from edubotics_proc import kit_calib  # noqa: E402
from edubotics_robot import kit_state  # noqa: E402
from edubotics_runtime.logger import SINK  # noqa: E402

pytestmark = pytest.mark.stack
USERS = fake_ntfs.ALIASES["BU"]
D = A.rpartition("-")[0] + "-1004"
SPLIT = {"arm_check": "camera_only", "camera_only": "arm_check"}


@pytest.fixture
def pc(tmp_path, monkeypatch) -> Pc:
    disk = fake_ntfs.Security()
    monkeypatch.setattr(kit_calib, "SYSTEM", disk)
    monkeypatch.setattr(kit_state, "AGAIN_S", 0.0)
    return Pc(tmp_path, disk)


@pytest.fixture
def lines(monkeypatch) -> list:
    said: list = []
    monkeypatch.setattr(SINK, "emit", said.append)
    return said


@pytest.fixture
def ever():
    """What never comes, until the test is over: then those who waited for it go home."""
    event = threading.Event()
    yield event
    event.set()
    gone("kit-calib")


@pytest.fixture(autouse=True)
def nobody_knows_the_arm():
    yield
    from physical_ai_server.workflow.autocal import store

    store.connected(None)
    store.none_because("none")


@pytest.fixture(autouse=True)
def no_watch_goes_on():
    """In the product it goes on for as long as the robot tier."""
    yield
    from physical_ai_server.workflow.autocal import store

    if any(thread.name == "edubotics-calibration" for thread in threading.enumerate()):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(store, "version", sys.exit)
            gone("edubotics-calibration")


def gone(name: str) -> None:
    for thread in threading.enumerate():
        if thread.name == name:
            thread.join(30)


def held(path="x") -> OSError:
    """Another program has the file: ERROR_SHARING_VIOLATION, as Windows' own calls raise it."""
    error = PermissionError(errno.EACCES, "held", str(path))
    error.winerror = 32
    return error


def service(pc: Pc, sid: str):
    """Today's calibration service over this account's folder."""
    import test_autocal_service as real

    env = real._Env("v1", calib_dir=pc.folder(sid))
    env.home()
    env.target_attached = False
    return env.svc


# ── what one account measured, the others get ────────────────────────────────────────────────────────────────

def test_an_arm_check_reaches_the_next_account(pc):
    """Byte for byte, under its maker's name, and the maker's own file stays as it is."""
    pc.start(A)
    measured = pc.measure(A)
    before = pc.file(A, "arm_check.json").read_bytes()
    word = pc.start(B)
    assert pc.file(B, "arm_check.json").read_bytes() == before == pc.file(A, "arm_check.json").read_bytes()
    assert pc.reads(B) == measured
    assert word == {"present": True, "kind": "arm_check", "created_utc": measured["created_utc"], "folder": A,
                    "code": "adopted", "changed": True, "unread": [], "proven": True}
    assert os.listdir(pc.file(B, "x").parent.parent) == ["calibration"], "nothing of the way it came is left"
    assert pc.start(A)["code"] == "own" and pc.start(B) == {**word, "changed": False}


def test_a_newer_arm_check_is_everybody_s_and_the_older_one_is_kept(pc):
    pc.start(A)
    first = pc.measure(A)
    pc.start(B)
    second = pc.measure(B)
    assert pc.start(C)["folder"] == B and pc.reads(C) == second
    word = pc.start(A)
    assert (word["folder"], word["code"], word["changed"]) == (B, "replaced", True) and pc.reads(A) == second
    (kept,) = pc.aside(A)
    assert kept.startswith("arm_check.superseded-") and json.loads(pc.file(A, kept).read_text("utf-8")) == first
    assert pc.start(A)["code"] == "replaced", "why it is not its own is still to be read the next day"
    assert pc.aside(A) == [kept]


def test_a_copy_is_nobody_s_measurement(pc):
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    shutil.rmtree(pc.root / "calib" / A)
    word = pc.start(C)
    assert (word["present"], word["code"]) == (False, "none") and pc.lies_in(C) == {}, "B's copy is no candidate"
    word = pc.start(B)
    assert (word["present"], word["code"], word["changed"]) == (False, "gone", True) and pc.lies_in(B) == {}
    assert pc.aside(B) == [], "a copy is deleted, not kept"
    word = pc.start(B)
    assert (word["code"], word["changed"]) == ("gone", False), "it is said once, and still to be read"
    assert pc.start(C)["code"] == "none"


def test_the_student_s_own_click_on_a_copy_stays(pc):
    """„Kalibrier-Ziel ist abgenommen“ is asked of each account once, not at every start."""
    pc.start(A)
    measured = pc.measure(A)
    pc.start(B)
    assert measured["target_removed"] is False and pc.store(B).set_target_removed(V1, True)
    word = pc.start(B)
    assert pc.reads(B) == {**measured, "target_removed": True} and (word["folder"], word["changed"]) == (A, False)
    assert pc.start(A)["code"] == "own" and pc.reads(A) == measured


def test_the_fingerprint_is_the_measurement_s(pc):
    pc.start(A)
    pc.measure(A)
    marks = [kit_calib.fingerprint(pc.reads(A))]
    pc.store(A).set_target_removed(V1, True)
    marks.append(kit_calib.fingerprint(pc.reads(A)))
    pc.store(A).write({**pc.reads(A), "created_utc": pc.utc()})
    marks.append(kit_calib.fingerprint(pc.reads(A)))
    assert marks[0] == marks[1] != marks[2]


def test_a_start_that_changes_nothing_writes_nothing(pc, monkeypatch):
    """Every start of every lesson: nothing for a power switch to cut in two."""
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    pc.start(A)
    for name in ("replace", "unlink", "rename", "mkdir", "fsync"):
        monkeypatch.setattr(os, name, lambda *given, name=name, **more: pytest.fail(f"os.{name}{given}"))
    monkeypatch.setattr(Path, "write_bytes", lambda *given: pytest.fail("a file was written"))
    for sid in (A, B, A):
        kit_state.Account(pc.root / "calib" / sid, V1).choose()


def test_the_install_of_one_account_is_the_same_with_one_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(kit_calib, "SYSTEM", fake_ntfs.Security())
    root = tmp_path / "kit"
    (root / "calib").mkdir(parents=True)
    own = kit_calib.ensure_own_folder(root, A, False)
    account = kit_state.Account(own, V1)
    assert account.choose()["code"] == "none" and os.listdir(own / "calibration") == ["seen.json"]
    from physical_ai_server.workflow.autocal import store

    store.Store(str(own)).write(calibrations.an_arm_check())
    assert account.choose()["code"] == "own" and store.Store(str(own)).read(V1, SIZE).status == "ok"


# ── a skip acts for the whole kit (OQ-C4) ────────────────────────────────────────────────────────────────────

def test_a_skip_acts_kit_wide(pc):
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    pc.start(A)
    record = pc.skip(A)
    word = pc.start(B)
    assert pc.lies_in(B) == {"camera_only": record}
    assert pc.file(B, "camera_only.json").read_bytes() == pc.file(A, "camera_only.json").read_bytes()
    assert pc.store(B).read(V1, SIZE).status == "none" and pc.store(B).read_baseline(V1, SIZE).data == record
    assert (word["kind"], word["folder"], word["code"]) == ("camera_only", A, "adopted")
    shown = service(pc, B)
    assert shown.state()["skip"]["active"] is True and shown.status()[0] is False
    assert shown.run_mat_check().code != "needs_arm_check/none"


def test_a_skip_puts_the_others_older_arm_checks_aside(pc):
    pc.start(B)
    older = pc.measure(B)
    pc.start(A)
    record = pc.skip(A)
    assert pc.start(B)["code"] == "replaced" and pc.lies_in(B) == {"camera_only": record}
    (kept,) = pc.aside(B)
    assert kept.startswith("arm_check.superseded-") and json.loads(pc.file(B, kept).read_text("utf-8")) == older


def test_an_older_arm_check_never_undoes_a_skip(pc):
    pc.start(C)
    pc.measure(C)
    pc.start(A)
    record = pc.skip(A)
    for sid in (B, A, C, B, A):
        pc.start(sid)
        assert pc.lies_in(sid) == {"camera_only": record}


def test_a_newer_arm_check_ends_a_kit_wide_skip(pc):
    pc.start(A)
    record = pc.skip(A)
    pc.start(B)
    pc.start(C)
    measured = pc.measure(C)
    assert pc.start(A)["kind"] == "arm_check" and pc.lies_in(A) == {"arm_check": measured}
    (kept,) = pc.aside(A)
    assert kept.startswith("camera_only.superseded-") and json.loads(pc.file(A, kept).read_text("utf-8")) == record
    pc.start(B)
    assert pc.lies_in(B) == {"arm_check": measured} and pc.aside(B) == []


def test_a_camera_only_copy_is_never_a_candidate(pc):
    pc.start(A)
    pc.skip(A)
    pc.start(B)
    pc.file(A, "camera_only.json").unlink()
    assert pc.start(C)["present"] is False


def test_an_interrupted_skip_completes(pc):
    """The power goes between the store's two steps: the record is written and the arm check still lies there."""
    pc.start(A)
    pc.measure(A)
    pc.start(A)
    record = calibrations.a_skip_s_record(pc.utc())
    pc.store(A).write_camera_only(record)
    assert set(pc.lies_in(A)) == {"arm_check", "camera_only"} and pc.store(A).read(V1, SIZE).status == "ok"
    assert pc.start(A)["kind"] == "camera_only" and pc.lies_in(A) == {"camera_only": record}
    assert pc.store(A).read(V1, SIZE).status == "none" and len(pc.aside(A)) == 1


def test_an_interrupted_arm_check_completes(pc):
    pc.start(A)
    pc.skip(A)
    pc.start(A)
    measured = calibrations.an_arm_check(pc.utc())
    pc.store(A).write(measured)
    pc.start(A)
    assert pc.lies_in(A) == {"arm_check": measured} and pc.aside(A)[0].startswith("camera_only.superseded-")


def test_a_pending_lens_is_never_shared(pc):
    pc.start(A)
    pc.measure(A)
    pc.file(A, "intrinsics_handheld.json").write_text("{}")
    pc.file(A, "mat_check_last.json").write_text("{}")
    pc.start(B)
    assert sorted(os.listdir(pc.file(B, "x").parent)) == ["arm_check.json", "seen.json"]


# ── which one is the newest, whatever the clock says ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("jump", [datetime.timedelta(days=-900), datetime.timedelta(hours=-1), datetime.timedelta(days=4000)],
                         ids=["an empty clock battery", "an hour back", "far ahead"])
def test_the_clock_of_the_pc_orders_nothing(pc, jump):
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    pc.now += jump
    second = pc.measure(B)
    for sid in (A, C, B, A):
        assert pc.start(sid)["folder"] == B and pc.reads(sid) == second
    pc.now -= 3 * jump
    pc.start(C)
    third = pc.measure(C)
    for sid in (A, B, C):
        assert pc.start(sid)["folder"] == C and pc.reads(sid) == third


def test_a_tool_that_copies_changes_nothing(pc):
    """robocopy, a backup, an image: each file gets whatever time the tool writes. So does the store's own flag."""
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    second = pc.measure(B)
    os.utime(pc.file(A, "arm_check.json"), (4e9, 4e9))
    os.utime(pc.file(B, "arm_check.json"), (0, 0))
    for sid in (C, A, B):
        assert pc.start(sid)["folder"] == B and pc.reads(sid) == second


def test_what_was_put_back_from_a_backup_is_as_old_as_it_was(pc, tmp_path):
    pc.start(A)
    pc.measure(A)
    shutil.copytree(pc.root / "calib" / A, tmp_path / "backup")
    pc.start(B)
    second = pc.measure(B)
    pc.start(A)
    third = pc.measure(A)
    shutil.rmtree(pc.root / "calib" / A)
    shutil.copytree(tmp_path / "backup", pc.root / "calib" / A)
    pc.now -= datetime.timedelta(days=700)
    pc.start(C)
    assert pc.reads(C) == second != third, "the third is gone with its folder; the second had seen the first"


def test_a_file_put_back_alone_is_as_old_as_it_says(pc):
    """FAILS FIRST (checker's r4): last month's ``arm_check.json`` from a backup or from the app of before, in a fresh folder: no
    list says anything of it. It had won over everything, for all accounts, and was called „die neuere“."""
    old = calibrations.an_arm_check(pc.utc())
    pc.start(B)
    newest = pc.measure(B)
    pc.start(B)
    pc.folder(A)
    pc.file(A, "x").parent.mkdir()
    pc.file(A, "arm_check.json").write_text(text_of(old))
    for sid in (D, B, A, B):
        assert pc.start(sid)["folder"] == B and pc.reads(sid) == newest, sid


def test_two_starts_at_once_lose_no_measurement(pc, monkeypatch):
    """FAILS FIRST (checker's r6): the second had read the folder before the first changed it, and moved what the first had
    just placed over the name under which the first had set this account's own aside."""
    pc.start(A)
    own = pc.measure(A)
    pc.start(B)
    newest, survey, second = pc.measure(B), kit_calib.survey, []

    def late(*given, **more):
        found = survey(*given, **more)
        if not second:
            second.append(1)
            assert pc.start(A)["folder"] == B                # another process is through with it by now
        return found
    monkeypatch.setattr(kit_calib, "survey", late)
    assert pc.start(A)["folder"] == B and pc.reads(A) == newest
    assert [json.loads(pc.file(A, name).read_text("utf-8")) for name in pc.aside(A)] == [own]


def test_a_copy_tells_of_its_original(pc, tmp_path):
    """The original was gone before C ever started; C had seen it all the same, in B's folder."""
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    shutil.move(pc.root / "calib" / A, tmp_path / "away")
    pc.start(C)
    pc.now -= datetime.timedelta(days=700)
    second = pc.measure(C)
    shutil.move(tmp_path / "away", pc.root / "calib" / A)
    assert pc.start(D)["folder"] == C and pc.reads(D) == second


def test_what_an_account_measured_goes_into_its_list_before_what_others_did_since(pc):
    """The other way round its own record would claim to be the newer one, and the date had to decide."""
    pc.start(A)
    first = pc.measure(A)
    pc.start(B)
    second = pc.measure(B)
    pc.start(A)
    assert json.loads(pc.file(A, "seen.json").read_text("utf-8"))["seen"] == [kit_calib.fingerprint(one) for one in (first, second)]


def test_an_account_forgets_only_what_lies_nowhere_any_more(pc):
    """Years of records: the list does not grow for ever, and one that still lies there is never forgotten, however old."""
    pc.start(B)
    pc.measure(B)
    old, gone = kit_calib.fingerprint(pc.reads(B)), [f"{number:064x}" for number in range(300)]
    pc.start(A)
    pc.measure(A)
    path = pc.file(A, "seen.json")
    path.write_text(json.dumps({**json.loads(path.read_text("utf-8")), "seen": [old, *gone]}))
    pc.start(A)
    seen = json.loads(path.read_text("utf-8"))["seen"]
    assert seen == [old, *gone[-kit_state.GONE_MAX:], kit_calib.fingerprint(pc.reads(A))]
    assert path.stat().st_size < kit_calib.FILE_MAX / 8


def test_two_that_know_nothing_of_each_other_go_by_the_time_in_the_document(pc):
    """Only then, and never by a file's."""
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    for sid in (A, B):
        with contextlib.suppress(FileNotFoundError):
            pc.file(sid, "seen.json").unlink()
    older = calibrations.an_arm_check("2025-01-01T00:00:00Z")
    pc.store(B).write(older)
    os.utime(pc.file(B, "arm_check.json"), (4e9, 4e9))
    assert pc.start(C)["folder"] == A


def test_a_list_that_was_forged_reaches_no_measurement_that_comes(pc):
    """An account may call its own record newer than everything that is there. Whoever measures afterwards had seen it."""
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    pc.measure(B)
    pc.start(C)
    third = pc.measure(C)
    everything = [kit_calib.fingerprint(pc.reads(sid)) for sid in (A, C)]
    pc.file(B, "seen.json").write_text(json.dumps({"v": 1, "seen": everything, "holds": None, "code": ""}))
    assert pc.start(A)["folder"] == C and pc.reads(A) == third, "each calls itself the newer one: the document's time"
    pc.disk.account = B
    forged = {**calibrations.an_arm_check("2099-01-01T00:00:00Z")}
    pc.store(B).write(forged)
    assert pc.start(A)["folder"] == B, "as it can measure anew: it counts under its own name (owner R17)"
    pc.start(C)
    last = pc.measure(C)
    for sid in (A, B, C):
        assert pc.start(sid)["folder"] == C and pc.reads(sid) == last, "and for no longer than until somebody measures"


def test_a_marker_somebody_writes_takes_only_his_own_file_out(pc):
    pc.start(A)
    first = pc.measure(A)
    pc.start(B)
    second = pc.measure(B)
    pc.file(B, "seen.json").write_text(json.dumps({"v": 1, "seen": [], "holds": None, "copies": {kit_calib.fingerprint(second): A}}))
    assert pc.start(C)["folder"] == A and pc.reads(C) == first


def test_a_reset_leaves_what_the_others_measured(pc):
    """„Kit zurücksetzen“ deletes this account's own folder. What then holds had lost to it once, and that is said."""
    pc.start(B)
    older = pc.measure(B)
    pc.start(A)
    pc.measure(A)
    pc.start(C)
    shutil.rmtree(pc.root / "calib" / A)
    word = pc.start(C)
    assert pc.reads(C) == older and (word["folder"], word["code"], word["changed"]) == (B, "older", True)
    assert pc.start(C)["code"] == "older" and pc.start(A)["code"] == "adopted"


# ── fit to be used: the gates that let the measurement be written ────────────────────────────────────────────

@pytest.mark.parametrize("kind", ["v1", "omx"])
def test_every_real_arm_check_is_admitted(kind):
    """Quiet kits and ordinary ones, whatever noise, tilt and place a gate still let through."""
    records = [calibrations.an_arm_check(kind=kind, seed=seed, quiet=quiet) for quiet in (True, False) for seed in range(12)]
    passed = [record for record in records if record]
    assert len(passed) > 15 and passed[0]["mount"]["t"] != [0.0, 0.0, 0.0]
    assert [kit_state.why_not("arm_check", record, kind) for record in passed] == [""] * len(passed)
    noted = {**passed[0], "notes": ["droop_above_design", "zone_outside_window"]}
    assert kit_state.why_not("arm_check", noted, kind) == "", "as service._solve writes it"


@pytest.mark.parametrize("kind", ["v1", "omx"])
def test_a_drooping_arm_check_is_admitted(kind):
    """D42: the droop is a warning. Refused here, that arm would be measured anew at every start."""
    from physical_ai_server.workflow.autocal import arm_check

    record = calibrations.an_arm_check(kind=kind, sag=0.12)
    assert record["droop_warning"] and max(record["droop_envelope_rad"]) > arm_check.DROOP_ENVELOPE_MAX_RAD
    assert kit_state.why_not("arm_check", record, kind) == ""


@pytest.mark.parametrize("kind", ["v1", "omx"])
def test_every_real_camera_only_record_is_admitted(kind):
    records = [calibrations.a_skip_s_record(kind=kind, trial=trial, source=source, shift_mm=shift) for trial in range(12)
               for source in ("handheld", "camera_only", "arm_check") for shift in (0.0, 8.0, 13.0)]
    passed = [record for record in records if record]
    assert len(passed) > 60 and {record["lens_source"] for record in passed} == {"handheld", "camera_only", "arm_check"}
    assert [kit_state.why_not("camera_only", record, kind) for record in passed] == [""] * len(passed)


def test_a_lens_is_judged_by_the_gate_it_had_passed():
    """An arm check lets a lens through that the hand-held step refuses. A skip holds whichever there is, and the next skip that
    one: a lens „from a skip“ may have come from an arm check."""
    from physical_ai_server.workflow import scene_fixture
    from physical_ai_server.workflow.autocal import arm_check, camera_only

    (_, most), (_, more) = scene_fixture.LENS_BAND["f_px"], arm_check.arm_check_lens_band("v1")["f_px"]
    between, beyond = (most + more) / 2, more + 1
    assert set(camera_only.LENS_SOURCES) == {"handheld", "camera_only", "arm_check"}, "a new source says who judged its lens"
    for source in ("camera_only", "arm_check"):
        record = calibrations.a_skip_s_record(source=source, f_px=between)
        assert record["kb"]["f"] == between and kit_state.why_not("camera_only", record, "v1") == ""
        assert "lens_f=" in kit_state.why_not("camera_only", {**record, "kb": {**record["kb"], "f": beyond}}, "v1")
        assert "lens_field=" in kit_state.why_not("camera_only", {**record, "kb": {**record["kb"], "k2": -0.6}}, "v1")
    assert "lens_f=" in kit_state.why_not("camera_only", {**record, "lens_source": "handheld"}, "v1")


def changed(record: dict, path: str, value) -> dict:
    """``record`` with another value at ``path`` („kb.f“, „tilt.0“)."""
    record = copy.deepcopy(record)
    *way, last = [int(part) if part.isdigit() else part for part in path.split(".")]
    inside = record
    for part in way:
        inside = inside[part]
    inside[last] = value
    return record


BAD_ARM_CHECKS = {
    "a joint offset": ("joint_offsets_rad.1", 0.2), "an axis tilt": ("axis_tilts_rad.2", 0.1),
    "an offset no arm check solves for": ("joint_offsets_rad.0", 0.001), "a droop below zero": ("droop_envelope_rad.2", -0.001),
    "a mount 6 mm off": ("mount.t.0", None), "a mount turned": ("mount.rvec.2", 0.2), "the mat's place": ("mat_pose.0", 0.03),
    "the mat's turn": ("mat_pose.2", 0.1), "the print": ("print_scale", 1.03), "the slope": ("tilt.0", 0.03),
    "the focal length": ("kb.f", 1500.0), "the lens's shape": ("kb.k1", 0.1), "the valid field": ("kb.k2", -0.6),
    "the lens's place": ("lens_w.2", 0.9), "the tower's place": ("tower_pose.1", 0.05), "the tags' fit": ("tower_fit_rms_m", 0.002),
    "a tag's place": ("fixture_xy_mat.0.0", 0.4), "the camera's pose": ("camera_pose_mat.t.0", 0.4),
    "what it measured": ("quality.rms_px", 0.7), "what it held out": ("quality.holdout_rms_px", 1.1)}


@pytest.mark.parametrize("path, value", BAD_ARM_CHECKS.values(), ids=BAD_ARM_CHECKS)
def test_an_arm_check_beyond_a_gate_is_not_taken_and_nothing_older_either(pc, lines, path, value):
    """Somebody had measured again. Its file stays where it is: it is what tells every account so."""
    pc.start(A)
    good = pc.measure(A)
    pc.start(B)
    if value is None:
        value = good["mount"]["t"][0] + 0.006
    bad = changed(calibrations.an_arm_check(pc.utc()), path, value)
    pc.store(B).write(bad)
    for sid in (C, B, A, C, B):
        word = pc.start(sid)
        assert (word["present"], word["code"], word["folder"]) == (False, "unfit", B) and pc.reads(sid) is None, sid
    assert [line for line in lines if f"the arm_check of {B} is not used: outside the gates" in line], lines
    assert pc.lies_in(B) == {"arm_check": bad} and pc.aside(B) == [] and pc.lies_in(A) == {}
    assert [json.loads(pc.file(A, name).read_text("utf-8")) for name in pc.aside(A)] == [good], "nothing measured is lost"


# ── what gives no answer just now decides nothing ────────────────────────────────────────────────────────────

@contextlib.contextmanager
def shut_after_the_look(pc, monkeypatch, *paths):
    """Another program has these files from the moment the survey has read them, for as long as the start takes; ``.refused``
    counts what it kept from us."""
    survey, real, refused = kit_calib.survey, {name: getattr(os, name) for name in ("replace", "unlink")}, []
    shut = {str(path) for path in paths}

    def look(*given, **more):
        found = survey(*given, **more)
        for path in paths:
            os.chmod(path, 0)
        for name, do in real.items():
            def busy(path, *new, do=do, **more):
                if shut & {str(path), *map(str, new)}:
                    refused.append(str(path))
                    raise held(path)
                return do(path, *new, **more)
            patch.setattr(os, name, busy)
        return found
    with monkeypatch.context() as patch:
        patch.setattr(kit_state, "HELD_S", 0.1)
        patch.setattr(kit_calib, "survey", look)
        yield refused
    for path in paths:
        if os.path.lexists(path):
            os.chmod(path, 0o644)


@pytest.mark.parametrize("whose", ["our own newest", "our copy of the newest"])
def test_the_newest_is_not_put_away_because_it_is_held_after_the_look(pc, monkeypatch, whose):
    """FAILS FIRST (checker's M1): it was opened a second time to be judged, and what then could not be opened was called
    old. An older one of another account came into force and stayed."""
    pc.start(D)
    pc.measure(D)
    pc.start(A)
    newest = pc.measure(A)
    sid = A if whose == "our own newest" else B
    pc.start(sid)
    with shut_after_the_look(pc, monkeypatch, pc.file(sid, "arm_check.json")):
        word = pc.start(sid)
    assert (word["present"], word["folder"], word["changed"]) == (True, A, False) and pc.aside(sid) == []
    assert pc.reads(sid) == newest and pc.start(sid)["folder"] == A and pc.reads(sid) == newest


STAYS = {"our old copy, a newer arm check": (lambda pc: (pc.start(A), pc.measure(A), pc.start(B), pc.start(A)), "measure", A),
         "our old copy, a newer skip": (lambda pc: (pc.start(A), pc.measure(A), pc.start(B), pc.start(A)), "skip", A),
         "our own older one, a newer arm check": (lambda pc: (pc.start(B), pc.measure(B), pc.start(A)), "measure", B),
         "our own older one, a newer skip": (lambda pc: (pc.start(B), pc.measure(B), pc.start(A)), "skip", B)}


@pytest.mark.parametrize("before, how, whose", STAYS.values(), ids=STAYS)
def test_what_is_known_to_be_old_is_in_force_no_more_even_where_it_cannot_be_moved(pc, monkeypatch, before, how, whose):
    """FAILS FIRST (checker's R2): B worked on with the replaced arm check, and the tower guard kept the distance of a
    calibrated arm where the owner had signed the other one. A newer skip can lie beside it and counts; for a newer arm check
    there is no place, so there is none."""
    before(pc)
    old = json.loads(pc.file(B, "arm_check.json").read_text("utf-8"))
    newest = getattr(pc, how)(A)
    with shut_after_the_look(pc, monkeypatch, pc.file(B, "arm_check.json")) as refused:
        word = pc.start(B)
    assert refused and pc.lies_in(B)["arm_check"] == old, "it was in the way, and is still there"
    assert pc.store(B).read(V1, SIZE).status == "none", "the arm model and the guard know of no arm check"
    if how == "skip":
        assert (word["present"], word["kind"], word["folder"]) == (True, "camera_only", A) and pc.reads(B) == newest
        assert word["code"] == ("adopted" if whose == A else "replaced")
    else:
        assert (word["present"], word["code"], word["folder"], word["changed"]) == (False, "missing", A, True) and pc.reads(B) is None
    word = pc.start(B)
    assert (word["present"], word["folder"]) == (True, A) and pc.reads(B) == newest and len(pc.lies_in(B)) == 1


def test_an_old_one_is_out_of_the_way_although_the_new_one_cannot_take_its_place(pc, monkeypatch):
    """A scanner has the file that was just brought in. Our own older one is set aside all the same, a copy deleted: at the next
    start, which may see less, nothing old is left to be taken for what counts."""
    pc.start(B)
    old = pc.measure(B)
    pc.start(C)
    pc.start(A)
    newest, replace, refused = pc.measure(A), os.replace, []

    def busy(path, new):
        if kit_state.INCOMING in str(path):
            refused.append(path)
            raise held(path)
        return replace(path, new)
    with monkeypatch.context() as patch:
        patch.setattr(kit_state, "HELD_S", 0.1)
        patch.setattr(os, "replace", busy)
        for sid in (B, C):
            word = pc.start(sid)
            assert refused and (word["present"], word["code"], word["folder"]) == (False, "missing", A) and pc.reads(sid) is None
    assert [json.loads(pc.file(B, name).read_text("utf-8")) for name in pc.aside(B)] == [old] and pc.lies_in(B) == {}
    with without(pc, monkeypatch, B):
        assert pc.start(B)["code"] == "shut"
    for sid in (B, C):
        assert pc.start(sid)["folder"] == A and pc.reads(sid) == newest


def test_what_is_measured_after_a_start_that_could_not_see_is_newer_all_the_same(pc, monkeypatch):
    """FAILS FIRST (checker's m2): the clock is two years behind, and B's own folder could not be read, or no list written."""
    from physical_ai_server.workflow.autocal import store

    write = store._atomic_write_json

    def no_list(path, data):
        if path.endswith("seen.json"):
            raise held(path)
        return write(path, data)
    for number, how in enumerate(("unread", "no list", "nothing could be brought in", "the list is lost", "unread")):
        pc.start(A)
        pc.measure(A)
        pc.folder(B)
        with monkeypatch.context() as patch:
            if how == "unread":
                patch.setattr(kit_state, "HELD_S", 0.1)
                context = without(pc, patch, B)
            else:
                context = contextlib.nullcontext()
                if how == "no list":
                    patch.setattr(store, "_atomic_write_json", no_list)
                if how == "nothing could be brought in":
                    patch.setattr(store, "_atomic_write_json", no_list)
                    patch.setattr(kit_state.Account, "_stage", lambda *_: (_ for _ in ()).throw(OSError(errno.ENOSPC, "full")))
            with context:
                word = pc.start(B)
        assert word["code"] == {"unread": "missing" if number else "shut", "no list": "missing", "nothing could be brought in": "missing"}.get(how, word["code"]), how
        pc.now -= datetime.timedelta(days=700)
        newest = pc.measure(B)
        if how == "the list is lost":
            pc.file(B, "seen.json").write_text("{")
        for sid in (C, A, B, A, B):
            assert pc.start(sid)["folder"] == B and pc.reads(sid) == newest, (how, sid)
        assert not pc.file(B, kit_calib.NO_LIST).exists()


def test_a_start_goes_on_whatever_happens_to_the_choice(pc, monkeypatch, lines):
    """FAILS FIRST (checker's m6): a folder that could not be listed at one moment ended the tier, three times in a row."""
    pc.start(A)
    measured = pc.measure(A)
    monkeypatch.setenv("EDUBOTICS_CALIB_DIR", str(pc.folder(A)))
    monkeypatch.setenv("EDUBOTICS_ROBOT_TYPE", V1)
    listdir = os.listdir

    def denied(path):
        if sys._getframe(1).f_code.co_name == "_sweep":
            raise held(path)
        return listdir(path)
    with monkeypatch.context() as patch:
        patch.setattr(os, "listdir", denied)
        assert pc.start(A)["code"] == "own"
    monkeypatch.setattr(kit_state.Account, "_take", lambda *_: 1 / 0)
    control = calibrations.Control()
    kit_state.admit_arm_check(control)
    (word,) = [event for event in control.sent if event["event"] == "arm_check"]
    assert (word["present"], word["code"]) == (True, "kept") and pc.reads(A) == measured
    assert [line for line in lines if "ZeroDivisionError" in line]
    monkeypatch.setattr(kit_state.Account, "_ask", lambda *_: 1 / 0)
    kit_state.admit_arm_check(control)
    word = control.sent[-1]
    assert (word["event"], word["present"], word["code"]) == ("arm_check", False, "shut") and pc.reads(A) is None


# ── a step that said it had failed, and one that was cut off without a word ──────────────────────────────────

def test_what_the_student_was_told_has_failed_counts_for_nobody(pc, monkeypatch):
    """FAILS FIRST (checker's M3): a scanner has the new file, so the store can neither place nor delete it. „Der Arm-Check
    konnte nicht gespeichert werden“ came into force at the next start, and a skip that had failed took everybody's arm check."""
    pc.start(A)
    first = pc.measure(A)
    pc.start(B)
    replace, unlink = os.replace, os.unlink

    def refuse(do, what):
        def busy(path, *more, **how):
            if what(str(path)):
                raise held(path)
            return do(path, *more, **how)
        return busy
    for kind, what in (("measure", lambda path: ".arm_check.json." in path), ("skip", lambda path: ".camera_only.json." in path),
                       ("skip", lambda path: os.path.basename(path) in kit_calib.RECORDS.values())):
        with monkeypatch.context() as patch:                 # the new file, twice; then the old one, at the skip's second step
            patch.setattr(os, "replace", refuse(replace, what))
            patch.setattr(os, "unlink", refuse(unlink, what))
            with pytest.raises(PermissionError):
                if kind == "skip":
                    try:
                        getattr(pc, kind)(B)
                    except PermissionError:
                        pc.store(B).take_back_camera_only()  # as ``service.skip_arm_check``
                        raise
                pc.measure(B)
        assert any(name.endswith(".void") for name in os.listdir(pc.file(B, "x").parent)), "it could not be deleted"
        for sid in (C, A, B, C):
            assert pc.start(sid)["folder"] == A and pc.reads(sid) == first, (kind, sid)
        left = os.listdir(pc.file(B, "x").parent)
        assert not [name for name in left if name.endswith((".void", ".tmp"))], left
        assert [name for name in pc.aside(B) if ".superseded-" in name] == []


def test_the_note_of_a_failed_step_stays_as_long_as_its_file(pc, monkeypatch):
    pc.start(A)
    record = calibrations.an_arm_check(pc.utc())
    path = pc.file(A, ".arm_check.json.abcd1234.tmp")
    path.write_text(text_of(record))
    note = pc.file(A, kit_calib.void_name(path.name, path.read_bytes()))
    note.write_text("")
    unlink = os.unlink

    def busy(name, *more, **how):
        if str(name) == str(path):
            raise held(name)
        return unlink(name, *more, **how)
    with monkeypatch.context() as patch:
        patch.setattr(kit_state, "HELD_S", 0.1)
        patch.setattr(os, "unlink", busy)
        assert pc.start(A)["present"] is False and note.exists() and path.exists()
        assert pc.start(C)["present"] is False
    assert pc.start(A)["present"] is False and not note.exists() and not path.exists()
    path.write_text(text_of(calibrations.an_arm_check(pc.utc())))
    pc.file(A, kit_calib.void_name(path.name, b"another content")).write_text("")
    assert pc.start(A)["present"] is True, "a note is about one content"


def test_both_halves_name_the_note_alike():
    from physical_ai_server.workflow.autocal import store

    written = text_of(calibrations.an_arm_check()).encode()
    windows = written.replace(b"\n", b"\r\n")
    assert written != windows and kit_calib.void_name("a", written) == kit_calib.void_name("a", windows)
    for name, raw in ((".arm_check.json.x_1.tmp", b"{}\r\n"), ("camera_only.json", b"\n"), ("arm_check.json", written),
                      ("arm_check.json", windows)):
        assert os.path.basename(store.void_name(f"/somewhere/{name}", raw)) == kit_calib.void_name(name, raw)
        assert kit_calib.VOID.fullmatch(kit_calib.void_name(name, raw))[1] == name


# ── every state has its sentence, and none of them is untrue ─────────────────────────────────────────────────

NEWEST = "Eine neuere für diesen Arm ist auf diesem PC nicht vorhanden."


def damage(pc, sid: str, how="joint_offsets_rad.1", value=0.2) -> None:
    path = pc.file(sid, "arm_check.json")
    path.write_text("{" if how is None else text_of(changed(json.loads(path.read_text("utf-8")), how, value)))


def both(pc, first, second) -> None:
    for sid in (first, second):
        pc.start(sid)
        pc.measure(sid)


def rubbish(pc, sid: str) -> None:
    pc.file(sid, "arm_check.json").write_text("{")


def newer_then(pc, first, second, then) -> None:
    both(pc, first, second)
    pc.start(second)                                         # its own list says now what lies there
    then(pc, second)


def half(pc, sid: str) -> None:
    path = pc.file(sid, "arm_check.json")
    path.write_text(path.read_text("utf-8")[:1000])


UNFIT = "Die neueste Kalibrierung ist die von „ben“ vom 24.12.2026, und sie ist nicht verwendbar."
# {what happened: (how to come there, whose start, the word for it, whether one holds, what is said, what is not)}
SAID = {
    "nobody ever measured": (lambda pc: None, B, "none", False, "", None),
    "its own": (lambda pc: both(pc, A, B), B, "own", True, "", None),
    "another account's": (lambda pc: both(pc, B, A), C, "adopted", True, "Es gilt die Kalibrierung von „anna“ vom", None),
    "its own had been one": (lambda pc: both(pc, B, A), B, "replaced", True, "Es gilt die neuere Kalibrierung von „anna“ vom", NEWEST),
    "another account's skip": (lambda pc: (both(pc, B, A), pc.skip(A)), C, "adopted", True,
                               "Es gilt die Kalibrierung von „anna“ vom 24.12.2026 (Arm-Check übersprungen).", None),
    "its own newest is outside a gate": (lambda pc: (both(pc, A, B), damage(pc, B)), B, "unfit", False, UNFIT, "Es gilt"),
    "its own newest is cut off": (lambda pc: newer_then(pc, A, B, half), B, "unfit", False, UNFIT, "Es gilt"),
    "its own newest is rubbish now": (lambda pc: newer_then(pc, A, B, rubbish), B, "unfit", False, UNFIT, "Es gilt"),
    "its own is cut off, and nobody had seen it": (lambda pc: (both(pc, A, B), half(pc, B)), C, "adopted", True,
                                                   "Nicht lesbar war zuletzt, was im Ordner von „ben“ liegt.", NEWEST),
    "another's newest is outside a gate": (lambda pc: (both(pc, A, B), damage(pc, B)), C, "unfit", False, UNFIT, "Es gilt"),
    "another's is rubbish, and a list knows it": (lambda pc: newer_then(pc, A, B, rubbish), C, "unfit", False, UNFIT, "Es gilt"),
    "another's is rubbish, and nobody knows it": (lambda pc: (both(pc, A, B), rubbish(pc, B)), C, "adopted", True,
                                                  "Nicht lesbar war zuletzt, was im Ordner von „ben“ liegt.", NEWEST),
    "only another's, and damaged": (lambda pc: (pc.start(B), pc.measure(B), damage(pc, B)), A, "unfit", False, UNFIT, "Es gilt"),
    "the newest is gone": (lambda pc: (both(pc, B, A), pc.start(C), shutil.rmtree(pc.root / "calib" / A)), C, "older", True,
                           "Es gilt wieder eine ältere: die von „ben“ vom", NEWEST),
    "all are gone": (lambda pc: (pc.start(A), pc.measure(A), pc.start(C), shutil.rmtree(pc.root / "calib" / A)), C, "gone", False,
                     "Die zuletzt gültige Kalibrierung ist nicht mehr vorhanden, und Programme starten nicht. Bitte neu kalibrieren.", "Es gilt"),
    "another version's": (lambda pc: (pc.start(A), of_an_older_contract(pc, A)), C,
                          "contract_changed", False, "passt nicht zu dieser Version von EduBotics. Bitte neu kalibrieren.", "Es gilt"),
}


def told(pc, sid: str, word) -> str:
    pc.disk.names = {A: "anna", B: "ben", C: "cora", D: "dora"}
    page = calibration.Calibration(pc.root, sid)
    page._newest = word
    return page._show(json.loads(json.dumps(word)))["message"]


@pytest.mark.parametrize("before, sid, code, present, says, never", SAID.values(), ids=SAID)
def test_what_the_page_says_is_so(pc, before, sid, code, present, says, never):
    before(pc)
    for again in range(2):                                   # and at the next start of the same account
        word = pc.start(sid)
        text = told(pc, sid, word)
        assert (word["code"], word["present"], pc.reads(sid) is not None) == (code, present, present), again
        assert says in text and (never is None or never not in text), text
        assert ("bitte neu kalibrieren" in text.lower()) is (code in ("older", "gone", "contract_changed")), text
        assert ("Ein neuer Arm-Check behebt das." in text) is (code == "unfit"), text
        assert code != "unfit" or word["unread"] == [], "whose it is stands in the sentence already"
    assert (NEWEST in text) is (code == "adopted" and not word["unread"])


def test_what_lies_there_is_not_called_gone(pc, monkeypatch):
    """C worked with B's while A's folder was shut; nothing but the dates is known of the two, for each had been measured by an
    account that could see nothing. Now A's is taken, and B's lies where it was."""
    pc.start(A), pc.start(B)
    for sid, days in ((A, 0), (B, -700)):
        with without(pc, monkeypatch, sid):
            pc.start(sid)
        pc.now += datetime.timedelta(days=days)
        pc.measure(sid)
        if sid == A:
            assert pc.start(C)["folder"] == A
    pc.file(C, "arm_check.json").unlink()
    with without(pc, monkeypatch, A):
        assert pc.start(C)["folder"] == B
    word = pc.start(C)
    assert (word["folder"], word["code"]) == (A, "adopted") and "nicht mehr vorhanden" not in told(pc, C, word)
    pc.file(C, "arm_check.json").unlink()
    with without(pc, monkeypatch, A), without(pc, monkeypatch, B):
        word = pc.start(C)
    assert (word["present"], word["code"]) == (False, "behind") and "Nicht lesbar war zuletzt" in told(pc, C, word)


def test_what_could_not_be_done_is_said_and_every_word_has_come_up(pc, monkeypatch):
    """The three words of a start that something kept from its work."""
    monkeypatch.setattr(kit_state, "HELD_S", 0.1)
    said, again = {code for _, _, code, *_ in SAID.values()}, "die Umgebung"

    def start(sid, code, present, says, **broken) -> None:
        with monkeypatch.context() as patch:
            for name, value in broken.items():
                patch.setattr(*{"stage": (kit_state.Account, "_stage"), "held": (pc.disk, "held")}[name], value)
            for _ in range(2):
                word = pc.start(sid)
                assert word["changed"], "it stands in the Protokoll at every start that it concerns"
        text = told(pc, sid, word)
        assert (word["code"], word["present"], pc.reads(sid) is not None) == (code, present, present)
        assert says in text and NEWEST not in text and again in text and "noch einmal starten" in text, text
        said.add(code)

    def refuses(*given, **more):
        raise held(given[-1])
    shut = pc.disk.held

    def ours(path):
        return refuses(path) if B in str(path) else shut(path)
    start(B, "shut", False, "Der Ordner mit der Kalibrierung dieses Kontos war beim Start nicht lesbar. Im Moment gilt keine, und Programme "
                            "starten nicht.", held=ours)
    both(pc, B, A)
    missing = "konnte nicht übernommen werden. Im Moment gilt keine, und Programme starten nicht. Bitte Platz auf der Festplatte"
    start(C, "missing", False, f"Die neueste Kalibrierung von „anna“ vom 24.12.2026 {missing}", stage=refuses)
    start(B, "missing", False, f"Die neueste Kalibrierung von „anna“ vom 24.12.2026 {missing}", stage=refuses)
    pc.start(B)
    start(B, "kept", True, "Der Ordner mit der Kalibrierung dieses Kontos war beim Start nicht lesbar. Es gilt, was vorher galt.", held=ours)
    pc.start(C)
    pc.file(C, "arm_check.json").unlink()                    # its list alone knows of it now
    start(C, "behind", False, "Die neueste Kalibrierung von „anna“ vom 24.12.2026 liegt in einem Ordner, der nicht gelesen werden konnte.",
          held=lambda path: refuses(path) if A in str(path) else shut(path))
    assert "Nicht lesbar" not in told(pc, C, pc.words[C]), "that one it speaks of already"
    said |= {"next", "other_arm", "arm_changed"}             # the station's own look; ``test_kit_two_arms.py``
    assert said == set(texts_de.CALIBRATION_DE)


# ── the newest cannot be used: nothing older either, until somebody measures ─────────────────────────────────

HOWS = {"outside a gate": damage, "cut off": half, "rubbish": rubbish}


@pytest.mark.parametrize("date", ["2026-12-24T09:00:00Z", "2099-01-01T00:00:00Z"], ids=["its date", "a date to come"])
@pytest.mark.parametrize("how", HOWS.values(), ids=HOWS)
@pytest.mark.parametrize("who", [A, C, "after a start that could write nothing"])
def test_a_new_arm_check_ends_it_for_everybody_with_the_damaged_file_where_it_is(pc, monkeypatch, how, date, who):
    from physical_ai_server.workflow.autocal import store

    pc.start(A)
    pc.measure(A)
    pc.start(B)
    pc.store(B).write({**calibrations.an_arm_check(pc.utc()), "created_utc": date})
    pc.start(B)
    how(pc, B)
    left = pc.file(B, "arm_check.json").read_bytes()
    for sid in (C, A):
        assert pc.start(sid)["code"] == "unfit" and pc.reads(sid) is None
    pc.now -= datetime.timedelta(days=300)
    could_write = who in (A, C)
    with monkeypatch.context() as patch:
        if who not in (A, C):
            who = C
            patch.setattr(store, "_atomic_write_json", lambda *_: (_ for _ in ()).throw(OSError(errno.ENOSPC, "full")))
            pc.start(C)
    newest = pc.measure(who)
    for sid in (D, A, C, D):
        word = pc.start(sid)
        assert word["folder"] == who and pc.reads(sid) == newest and pc.file(B, "arm_check.json").read_bytes() == left, sid
        assert (word["proven"], word["unread"]) == (True, []) or not could_write, "whoever measured had met it, and that is written down"
    assert pc.start(B)["folder"] == who and pc.reads(B) == newest and [name for name in pc.aside(B) if ".rejected-" in name]


def test_a_file_of_which_nothing_says_that_it_was_one_costs_no_lesson(pc, lines):
    """Rubbish, one cut off that no start had seen, another kit's, one without a date: named in the Protokoll, and that is all; at
    the second start as well."""
    pc.start(A)
    good = pc.measure(A)
    pc.start(B)
    path = pc.file(B, "arm_check.json")
    record = calibrations.an_arm_check("2099-01-01T00:00:00Z")
    for text in ("{", "", "[]", "\0" * 900, text_of(changed(record, "profile_id", "omx_full")), text_of(changed(record, "fixture_id", "tower_v2")),
                 text_of(changed(record, "created_utc", "gestern")), text_of({"created_utc": "2099-01-01T00:00:00Z"}),
                 '{"created_utc": "2099-01-01T00:00:00Z", "x', text_of(record)[:-1]):
        path.write_text(text)
        for sid in (C, C, D):
            assert pc.start(sid)["folder"] == A and pc.reads(sid) == good, text[:60]
    assert [line for line in lines if "no calibration anybody knows of" in line and B in line]
    path.write_text("{")
    assert pc.start(B)["folder"] == A and pc.reads(B) == good and [name for name in pc.aside(B) if ".rejected-" in name]


def test_what_a_ruined_file_had_been_is_handed_on(pc, monkeypatch):
    """C had taken A's and measured since. A's is rubbish; A starts and calls it by its new name, which C has never heard of."""
    pc.start(A)
    with without(pc, monkeypatch, A):
        pc.start(A)
    pc.measure(A)
    pc.start(C)
    newest = pc.measure(C)
    pc.file(A, "seen.json").write_text("{")
    rubbish(pc, A)
    pc.start(D), pc.start(A)
    for sid in (C, A, D):
        assert pc.start(sid)["folder"] == C and pc.reads(sid) == newest, sid


def test_a_ruined_copy_is_nobody_s_newer_measurement(pc):
    pc.start(A)
    measured = pc.measure(A)
    for how in (half, rubbish):
        pc.start(B)
        how(pc, B)
        for sid in (C, B, A):
            assert pc.start(sid)["folder"] == A and pc.reads(sid) == measured, how


def test_a_copy_with_one_digit_changed_is_what_it_says_it_is(pc):
    """A whole document is never taken for a damaged one: the price is an arm check somebody has to make."""
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    damage(pc, B)
    for sid in (C, B, A):
        word = pc.start(sid)
        assert (word["code"], word["folder"]) == ("unfit", B) and pc.reads(sid) is None
    measured = pc.measure(A)
    for sid in (C, B, A):
        assert pc.start(sid)["present"] and pc.reads(sid) == measured


@pytest.mark.parametrize("kind", ["measure", "skip"])
def test_two_that_were_measured_in_the_same_second_of_a_dead_clock_are_two(pc, kind):
    """FAILS FIRST (checker's B1). The PC's battery is empty, and every morning begins at the same moment: B's was taken for a
    damaged copy of A's, deleted, and A's old one was in force."""
    morning = pc.now
    pc.start(A)
    first = pc.measure(A)
    pc.start(B), pc.start(D)
    pc.now = morning
    newest = getattr(pc, kind)(B, **({"seed": 5} if kind == "measure" else {}))
    assert newest["created_utc"] == first["created_utc"] and newest != first
    for sid in (B, A, D, C):
        assert pc.start(sid)["folder"] == B and pc.reads(sid) == newest, sid
    assert newest in pc.lies_in(B).values()


@pytest.mark.parametrize("ruin", ["", "\0" * 3000, "{"])
def test_a_second_empty_file_is_no_old_one(pc, ruin):
    """FAILS FIRST (checker's n1): what a broken disk leaves is the same each time. The first had been seen long ago."""
    pc.start(A), pc.start(B)
    pc.measure(B)
    pc.start(A)
    for _ in range(2):
        pc.file(B, "arm_check.json").write_text(ruin)
        word = pc.start(D)                                   # A has a copy, D has none
        assert (word["present"], word["code"], word["folder"]) == (False, "unfit", B) and pc.reads(D) is None
        old = pc.measure(D)
        assert pc.start(B)["folder"] == D and pc.reads(B) == old
        pc.measure(B)
        assert pc.start(A)["folder"] == B
        pc.file(D, "arm_check.json").unlink(missing_ok=True)


def test_our_copy_of_the_newest_holds_when_its_original_is_ruined(pc):
    """It is the newest itself, byte for byte as it was seen; who has none gets none, and nothing older."""
    both(pc, A, B)
    newest = pc.reads(B)
    pc.start(C), pc.start(A)
    rubbish(pc, B)
    for sid in (C, A):
        assert pc.start(sid)["present"] and pc.reads(sid) == newest
    assert pc.start(D)["code"] == "unfit" == pc.start(B)["code"] and pc.reads(D) is None is pc.reads(B)


def test_what_our_list_calls_the_newest_is_not_forgotten_while_its_folder_is_shut(pc, monkeypatch):
    """The disk was full when it was made known, or it was damaged; now its folder cannot be read. An older one is there."""
    both(pc, B, A)
    with monkeypatch.context() as patch:
        patch.setattr(kit_state.Account, "_stage", lambda *_: (_ for _ in ()).throw(OSError(errno.ENOSPC, "full")))
        assert pc.start(C)["code"] == "missing"
    with without(pc, monkeypatch, A):
        for _ in range(2):
            word = pc.start(C)
            assert (word["present"], word["code"], word["folder"]) == (False, "behind", A) and pc.reads(C) is None
    damage(pc, A)
    assert pc.start(C)["code"] == "unfit"
    with without(pc, monkeypatch, A):
        for _ in range(2):
            assert pc.start(C)["code"] == "behind" and pc.reads(C) is None
        newest = pc.measure(C)
        assert pc.start(C)["code"] == "own" and pc.reads(C) == newest


def test_a_copy_that_stands_in_knows_no_more_than_its_start_did(pc, monkeypatch):
    """C took B's while A's folder could not be read. Now B's cannot: A's older one is there to be read, with a later date."""
    monkeypatch.setattr(kit_calib, "PATIENCE_S", 0.1)
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    pc.now -= datetime.timedelta(days=700)
    newest = pc.measure(B)
    pc.folder(C)
    for folder in (A, B, A):
        with without(pc, monkeypatch, folder):
            assert pc.start(C)["folder"] == B and pc.reads(C) == newest, folder


def test_a_copy_that_stands_in_yields_to_one_that_was_made_since(pc, monkeypatch):
    """B replaced what A holds a copy of, D saw only the new one and measured. For A, with B's folder shut, D's is the newest."""
    monkeypatch.setattr(kit_calib, "PATIENCE_S", 0.1)
    pc.start(B)
    pc.measure(B)
    assert pc.start(A)["folder"] == B
    pc.start(B)
    pc.now -= datetime.timedelta(days=700)
    pc.measure(B)
    pc.folder(D)
    with without(pc, monkeypatch, A):                        # or D had seen A's copy, and all were known
        pc.start(D)
    newest = pc.measure(D)
    with without(pc, monkeypatch, B):
        assert pc.start(A)["folder"] == D and pc.reads(A) == newest


@contextlib.contextmanager
def without(pc, monkeypatch, folder: str):
    """That folder cannot be read."""
    hold = pc.disk.held

    def refuse(path):
        if folder in str(path):
            raise PermissionError(errno.EACCES, "denied", str(path))
        return hold(path)
    with monkeypatch.context() as patch:
        patch.setattr(pc.disk, "held", refuse)
        yield


@pytest.mark.parametrize("path", ["camera_pose_mat.rvec.0", "camera_pose_mat.t.1", "mat_pose.2", "fixture_xy_mat.0.0", "kb.k1", "kb.f",
                                  "mount.rvec.0", "mount.t.0", "lens_w.0", "tower_pose.0", "joint_offsets_rad.1", "tilt.0"])
@pytest.mark.parametrize("value", [1e308, -1e308, 1.7e200])
def test_a_number_too_large_to_be_reckoned_with_ends_nothing(pc, path, value):
    pc.start(B)
    pc.store(B).write(changed(calibrations.an_arm_check(pc.utc()), path, value))
    assert pc.start(C)["code"] == "unfit" and pc.reads(C) is None


BAD_CAMERA_ONLY = {
    "the print": ("print_scale", 1.01), "a slope": ("tilt.1", 0.001), "the tags' fit": ("tower_fit_rms_m", 0.002),
    "the mat's place": ("mat_pose.0", 0.02), "the mat's turn": ("mat_pose.2", 0.06), "the focal length": ("kb.f", 1320.0),
    "k2, which only the hand-held step bounds": ("kb.k2", 0.06), "whose lens": ("lens_source", "guess"),
    "what it measured": ("quality.rms_px", 0.7), "the lens's place": ("lens_w.0", 0.0), "the tower's place": ("tower_pose.0", 0.1)}


@pytest.mark.parametrize("path, value", BAD_CAMERA_ONLY.values(), ids=BAD_CAMERA_ONLY)
def test_camera_only_admission(pc, path, value):
    pc.start(A)
    good = pc.measure(A)
    pc.start(B)
    pc.skip(B)
    pc.store(B).write_camera_only(changed(pc.reads(B), path, value))
    for sid in (C, B):
        word = pc.start(sid)
        assert (word["present"], word["code"], word["kind"], word["folder"]) == (False, "unfit", "camera_only", B)
        assert pc.reads(sid) is None
    newest = pc.measure(A)
    assert good != newest and pc.start(B)["folder"] == A and pc.reads(B) == newest
    assert [name for name in pc.aside(B) if name.startswith("camera_only.rejected-")]


def test_a_camera_that_moved_with_its_whole_record_is_still_outside_the_gates():
    """Every place in the record shifted together: only the gates see it, no rule about its parts."""
    from physical_ai_server.workflow.autocal import arm_check, chain, mat_check

    def moved(record: dict, by) -> dict:
        import numpy as np

        rotation = chain.rodrigues(np.asarray(record["camera_pose_mat"]["rvec"]))
        turned = mat_check.rot_z(record["mat_pose"][2]).T @ by
        record = changed(record, "camera_pose_mat.t", list(map(float, np.asarray(record["camera_pose_mat"]["t"]) - rotation @ turned)))
        return changed(record, "lens_w", [float(a + b) for a, b in zip(record["lens_w"], by)])
    axis = mat_check.contract_axis()
    across = mat_check.contract_camera(chain.BASE_AXIS_X["v1"])[0][0]
    for kind, record in (("arm_check", calibrations.an_arm_check()), ("camera_only", calibrations.a_skip_s_record())):
        assert kit_state.why_not(kind, moved(record, 0.001 * axis), "v1") == ""
        assert "lens_along=" in kit_state.why_not(kind, moved(record, 0.03 * axis), "v1"), "along the axis"
        assert "lens_across=" in kit_state.why_not(kind, moved(record, 0.013 * across), "v1"), "across it"
        turned = chain.rodrigues(across * 0.07) @ chain.rodrigues(record["camera_pose_mat"]["rvec"])
        assert "axis=" in kit_state.why_not(kind, changed(record, "camera_pose_mat.rvec", list(map(float, chain.rvec_of(turned)))), "v1")
    assert arm_check.LENS_AXIAL_MAX_M < 0.03


def moved_mat(record: dict, by) -> dict:
    """The same picture of a mat that lies ``by`` (dx, dy, turn) further off: camera, tags and tower stay where they are, and
    what the record says against the mat follows."""
    import numpy as np
    from physical_ai_server.workflow.autocal import chain, mat_check

    was = mat_check.w_from_m(chain.BASE_AXIS_X["v1"], record["mat_pose"])
    now = mat_check.w_from_m(chain.BASE_AXIS_X["v1"], pose := [a + b for a, b in zip(record["mat_pose"], by)])
    step = np.linalg.inv(was) @ now                          # of the new mat's frame in the old one's
    camera = np.eye(4)
    camera[:3, :3], camera[:3, 3] = chain.rodrigues(record["camera_pose_mat"]["rvec"]), record["camera_pose_mat"]["t"]
    camera, tags = camera @ step, np.asarray(record["fixture_xy_mat"])
    tags = (tags - step[:2, 3]) @ step[:2, :2]
    return {**record, "mat_pose": list(map(float, pose)), "fixture_xy_mat": tags.tolist(),
            "camera_pose_mat": {"rvec": list(map(float, chain.rvec_of(camera[:3, :3]))), "t": camera[:3, 3].tolist()}}


def test_a_mat_that_lies_too_far_off_is_outside_the_gates_with_everything_that_belongs_to_it():
    from physical_ai_server.workflow import scene_fixture
    from physical_ai_server.workflow.autocal import chain

    record = calibrations.a_skip_s_record()
    assert kit_state.why_not("camera_only", moved_mat(record, (0.004, -0.003, 0.01)), "v1") == ""
    assert "mat_shift=" in kit_state.why_not("camera_only", moved_mat(record, (0.02, 0.0, 0.0)), "v1")
    turned = kit_state.why_not("camera_only", moved_mat(record, (0.0, 0.0, 0.06)), "v1")
    assert "mat_turn=" in turned and "lens_w=" not in turned and "tower_pose=" not in turned
    assert "mat_dx=" in kit_state.why_not("arm_check", moved_mat(calibrations.an_arm_check(), (0.03, 0.0, 0.0)), "v1")
    for kind, record in (("camera_only", record), ("arm_check", calibrations.an_arm_check())):
        tags = [[x + (0.004 if number < 4 else 0.0), y] for number, (x, y) in enumerate(record["fixture_xy_mat"])]
        mat = mat_of(record)
        fit = scene_fixture.tower_pose_fit([(mat[0][0] * x + mat[0][1] * y + mat[0][3], mat[1][0] * x + mat[1][1] * y + mat[1][3])
                                            for x, y in tags], chain.BASE_AXIS_X["v1"])
        said = kit_state.why_not(kind, {**record, "fixture_xy_mat": tags, "tower_pose": list(fit[:3]), "tower_fit_rms_m": fit[3]}, "v1")
        assert "fixture_fit=" in said and "tower_pose=" not in said, "two tags that do not belong together"


def mat_of(record: dict) -> list:
    from physical_ai_server.workflow.autocal import chain, mat_check

    return mat_check.w_from_m(chain.BASE_AXIS_X["v1"], record["mat_pose"]).tolist()


def moved_tower(record: dict, by=(0.0, 0.0), turned: float = 0.0, arm: str = "v1") -> dict:
    """The same record of a tower that stands ``by`` (x, y in the robot's frame) further off and is ``turned`` where it stands,
    with its camera: every part of it still belongs to the others."""
    import numpy as np
    from physical_ai_server.workflow import scene_fixture
    from physical_ai_server.workflow.autocal import arm_check, chain, mat_check

    mat = mat_check.w_from_m(base := chain.BASE_AXIS_X[arm], record["mat_pose"])
    off = mat[:2, :2].T @ np.array(by)
    tags = np.asarray(record["fixture_xy_mat"])
    middle, spin = tags.mean(axis=0), chain.rodrigues(np.array([0.0, 0.0, turned]))
    tags = (tags - middle) @ spin[:2, :2].T + middle + off
    turn, at = chain.rodrigues(np.asarray(record["camera_pose_mat"]["rvec"])), np.asarray(record["camera_pose_mat"]["t"])
    record = {**record, "fixture_xy_mat": tags.tolist(), "camera_pose_mat": {
        "rvec": chain.rvec_of(turn @ spin.T).tolist(),
        "t": (at + turn @ (np.array([*middle, 0.0]) - spin.T @ np.array([*(middle + off), 0.0]))).tolist()}}
    *pose, rms = scene_fixture.tower_pose_fit(tags @ mat[:2, :2].T + mat[:2, 3], base)
    rotation, translation, _ = arm_check.camera_of_record(record, arm)
    return {**record, "lens_w": mat_check.camera_centre(rotation, translation).tolist(), "tower_pose": pose, "tower_fit_rms_m": rms}


# What the owner signed for the tower guard over a measured arm; the tower's tags may be off by no more than that, nor by 4 degrees.
SIGNED = {"v1": 0.0145, "omx": 0.0115}


@pytest.mark.parametrize("arm", SIGNED)
def test_a_tower_stands_where_the_plate_lets_it(arm):
    """FAILS FIRST (checker's m4 and n6): the gates knew the tower's place against its own camera alone. Forged 0.4 m away with it,
    the tower guard kept the arm off the wrong place. A real kit's is 3 mm and 3 degrees off at most."""
    import numpy as np
    from physical_ai_server.workflow import scene_fixture
    from physical_ai_server.workflow.autocal import chain, mat_check

    base, record = chain.BASE_AXIS_X[arm], calibrations.an_arm_check(kind=arm)
    mat = mat_check.w_from_m(base, record["mat_pose"])
    corners = np.asarray(record["fixture_xy_mat"]) @ mat[:2, :2].T + mat[:2, 3]
    stands = corners.mean(axis=0) - np.mean(scene_fixture.fixture_corners_w(base), axis=0)[:2]
    is_turned = scene_fixture.tower_pose_fit(corners, base)[0]
    assert kit_state.why_not("arm_check", moved_tower(record, (0.0, 0.0), arm=arm), arm) == ""
    for around in range(0, 360, 45):
        way = np.array([math.cos(math.radians(around)), math.sin(math.radians(around))])
        for part, refused in ((0.98, False), (1.02, True), (25, True)):
            why = kit_state.why_not("arm_check", moved_tower(record, way * SIGNED[arm] * part - stands, arm=arm), arm)
            assert ("tower_place=" in why) is refused and "tower_turn=" not in why, (around, part, why)
    for degrees, refused in ((3.9, False), (-3.9, False), (4.1, True), (-4.1, True), (170, True)):
        why = kit_state.why_not("arm_check", moved_tower(record, turned=math.radians(degrees) - is_turned, arm=arm), arm)
        assert ("tower_turn=" in why) is refused and "tower_place=" not in why, (degrees, why)


def leaves(value, path=()):
    """Every place in a record: a list and an object as well as what stands in them."""
    if path:
        yield ".".join(map(str, path)), value
    for key, inside in value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ():
        yield from leaves(inside, (*path, key))


EITHER = {"camera_profile_id": {str, type(None)}, "quality.sharpness": {float, type(None)}, "droop_warning": {dict, type(None)}}


@pytest.mark.parametrize("kind", ["arm_check", "camera_only"])
def test_another_kind_of_value_is_refused_wherever_it_stands(kind):
    """The store answers „ok“ to each of them, and one runs into the arm model, the guard or, once a second, the page."""
    record, refused = calibrations.an_arm_check(sag=0.12) if kind == "arm_check" else calibrations.a_skip_s_record(), 0
    for path, value in leaves(record):
        others = [None, True, "1", 7, 0.5, 10 ** 400, [], {}, [value], [[[value]]], {"x": value}]
        others = [other for other in others if type(other) not in EITHER.get(path, {type(value)})]
        if isinstance(value, float):
            others += [math.nan, math.inf, -math.inf]
        elif isinstance(value, list):
            others += [[1]] if path == "notes" else [[*value, *value[-1:]], value[:-1]]            # as many notes as it likes
        elif isinstance(value, dict):
            others += [{}, {"x": 1}]
        for other in others:
            assert kit_state.why_not(kind, changed(record, path, other), "v1"), (path, value, other)
            refused += 1
    assert refused > 700
    for key in record:
        assert kit_state.why_not(kind, {name: value for name, value in record.items() if name != key}, "v1"), key
    assert set(record) == set(kit_state.SHAPES[kind]), "what today's product writes, key for key"
    assert set(record["quality"]) == set(kit_state.SHAPES[kind]["quality"])


def test_a_key_of_a_later_version_is_left_alone_unless_it_could_end_a_reader():
    record = {**calibrations.an_arm_check(), "later": {"mac": "aa:bb", "seen": [1, 2, [3]]}}
    assert kit_state.why_not("arm_check", record, "v1") == ""
    assert "no product writes .quality.more" in kit_state.why_not("arm_check", changed(record, "quality.more", [[[[[[[[[1]]]]]]]]]), "v1")
    assert kit_state.why_not("arm_check", {**record, "kind": "camera_only"}, "v1") == "it is of the other kind"
    assert kit_state.why_not("camera_only", calibrations.an_arm_check(), "v1") == "it is of the other kind"


# ── what a file can hold ─────────────────────────────────────────────────────────────────────────────────────

def text_of(record: dict) -> str:
    return json.dumps(record, indent=1, sort_keys=True)


HOSTILE = {
    "a NaN": lambda text: text.replace('"print_scale": 1', '"print_scale": NaN, "was": 1', 1),
    "a number without end": lambda text: text.replace('"print_scale": 1', '"print_scale": 1e999, "was": 1', 1),
    "a text for a number": lambda text: text.replace('"tower_fit_rms_m": ', '"tower_fit_rms_m": "0.0001", "was": ', 1),
    "true for a number": lambda text: text.replace('"print_scale": 1', '"print_scale": true, "was": 1', 1),
    "a key twice, the second one bad": lambda text: text.rstrip()[:-1] + ', "print_scale": 1.5}',
    "nested without end": lambda text: text.rstrip()[:-1] + ', "x": ' + "[" * 100_000 + "]" * 100_000 + "}",
    "nested deeper than a reader has room": lambda text: text.rstrip()[:-1] + ', "x": ' + "[" * 900 + "]" * 900 + "}",
    "a mark in front": lambda text: "\ufeff" + text, "half a file": lambda text: text[:1000], "nothing": lambda text: "",
    "a list": lambda text: f"[{text}]", "longer than a record": lambda text: text + " " * (1 << 18),
    "a number of 5000 digits": lambda text: text.replace('"v": 1', '"v": ' + "1" * 5000, 1),
    "bytes that are no text": lambda text: text.replace("v1_studio", "v1\udcff", 1)}


@pytest.mark.parametrize("how", HOSTILE.values(), ids=HOSTILE)
def test_what_no_product_wrote_is_never_in_force(pc, how):
    pc.start(A)
    good = pc.measure(A)
    pc.start(B)
    raw = how(text_of(calibrations.an_arm_check(pc.utc()))).encode("utf-8", "surrogateescape")
    assert raw != text_of(calibrations.an_arm_check(pc.now.strftime("%Y-%m-%dT%H:%M:%SZ"))).encode(), "it was planted"
    pc.file(B, "arm_check.json").write_bytes(raw)
    known = kit_calib.record_of(B, "arm_check", raw).data is not None and len(raw) <= kit_calib.FILE_MAX           # a whole document
    for sid in (C, B, C):
        word = pc.start(sid)
        assert (word["code"], pc.reads(sid)) == (("unfit", None) if known else (word["code"], good)) and word["present"] is not known
    if known:
        assert pc.file(B, "arm_check.json").read_bytes() == raw and pc.aside(B) == []
        good = pc.measure(A)
        assert pc.start(B)["folder"] == A and pc.reads(B) == good
    (kept,) = pc.aside(B)
    assert kept.startswith("arm_check.rejected-") and pc.file(B, kept).read_bytes() == raw


def test_a_key_twice_is_what_the_store_makes_of_it(pc):
    """One parser: the later value counts for the judge as it does for the node."""
    pc.start(A)
    record = calibrations.an_arm_check(pc.utc())
    text = text_of(record).rstrip()[:-1] + f', "print_scale": {record["print_scale"]!r}}}'
    pc.file(A, "arm_check.json").write_text(text.replace('"print_scale": 1', '"print_scale": 7', 1))
    assert pc.start(B)["folder"] == A and pc.reads(B)["print_scale"] == record["print_scale"]


def test_a_record_with_windows_line_ends_is_the_same_record(pc):
    """The store writes a text file: on Windows its lines end with two bytes."""
    pc.start(A)
    record = pc.measure(A)
    pc.file(A, "arm_check.json").write_bytes(text_of(record).replace("\n", "\r\n").encode())
    pc.start(B)
    assert pc.reads(B) == record and b"\r\n" in pc.file(B, "arm_check.json").read_bytes()


# ── whose file it is ─────────────────────────────────────────────────────────────────────────────────────────

def test_a_file_that_is_not_its_folder_s_owner_s_is_never_read(pc, monkeypatch):
    pc.start(A)
    pc.measure(A)
    path = pc.file(A, "arm_check.json")
    pc.disk.facts_of[str(path)] = pc.disk.facts(path)._replace(owner=B)
    read = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: pytest.fail("it was read") if self == path else read(self))
    assert pc.start(C)["present"] is False
    monkeypatch.setattr(Path, "read_bytes", read)
    assert pc.start(A)["present"] is False and pc.reads(A) is None and pc.lies_in(A) == {}, "nor by the node of this very account"


@pytest.mark.parametrize("change", [{"dacl": [kit_calib.Ace(0, 0, 0x1301BF, USERS)]}, {"reparse": True}, {"folder": True}],
                         ids=["others may write in it", "a link", "a folder"])
def test_a_file_others_can_change_is_not_read(pc, change):
    pc.start(A)
    pc.measure(A)
    path = pc.file(A, "arm_check.json")
    pc.disk.facts_of[str(path)] = pc.disk.facts(path)._replace(**change)
    assert pc.start(C)["present"] is False


@pytest.mark.parametrize("which", ["the account's folder", "the folder inside"])
@pytest.mark.parametrize("change", [{"reparse": True}, {"owner": B}, {"dacl": None}], ids=["a link", "another owner", "no list"])
def test_a_folder_that_is_not_trusted_is_not_looked_into(pc, which, change):
    pc.start(A)
    pc.measure(A)
    path = pc.root / "calib" / A if which == "the account's folder" else pc.file(A, "x").parent
    pc.disk.facts_of[str(path)] = pc.disk.facts(path)._replace(**change)
    pc.disk.read = lambda path, *how: pytest.fail(f"{path} was read") if A in str(path) else None
    assert pc.start(C)["present"] is False


def test_what_an_elevated_app_wrote_is_its_account_s(pc):
    """A teacher who started EduBotics as administrator: Windows gives the files to the group Administrators. The one who
    measured is the owner of the folder, which has its owner from its creation."""
    pc.start(A)
    measured = pc.measure(A)
    for name in ("arm_check.json", "seen.json"):
        with contextlib.suppress(FileNotFoundError):
            pc.disk.facts_of[str(pc.file(A, name))] = pc.disk.facts(pc.file(A, name))._replace(owner=kit_calib.ADMINISTRATORS)
    assert pc.start(B)["folder"] == A and pc.reads(B) == measured
    assert pc.start(A)["code"] == "own" and pc.reads(A) == measured


def test_a_folder_inside_that_was_opened_by_hand_is_closed_again(pc):
    """In Windows' own „Sicherheit“: what lies in it is judged anew, and what is measured into it counts again."""
    pc.start(A)
    measured = pc.measure(A)
    inside = pc.file(A, "x").parent
    pc.disk.grant(inside, USERS, 0x1301BF, 3)
    assert pc.start(C)["present"] is False
    assert pc.start(A)["code"] == "own" and pc.reads(A) == measured and pc.start(C)["folder"] == A
    pc.disk.change(inside, owner=B)                          # one that was moved in
    assert pc.start(A)["present"] is False and [name for name in os.listdir(inside.parent) if ".untrusted-" in name]
    again = pc.measure(A)
    assert pc.start(C)["folder"] == A and pc.reads(C) == again


def test_what_was_measured_here_stays_that_whoever_else_has_it(pc):
    """Another account has the very same file, by a backup or by hand. Its folder goes away; ours was measured here."""
    pc.start(B)
    record = pc.measure(B)
    pc.folder(A)
    pc.file(A, "x").parent.mkdir()
    pc.file(A, "arm_check.json").write_text(text_of(record))
    assert pc.start(B)["folder"] == A, "the first of two alike"
    shutil.rmtree(pc.root / "calib" / A)
    word = pc.start(B)
    assert (word["present"], word["folder"]) == (True, B) and pc.reads(B) == record and pc.start(C)["folder"] == B


def test_what_is_known_by_a_copy_alone_is_older_than_what_lies_there(pc, monkeypatch):
    """The first is A's and waits there, the second is C's, who had taken A's. B reads both while A's folder is shut, and then
    A's while C's is."""
    pc.start(A)
    pc.now += datetime.timedelta(days=700)
    pc.stopped_while_saving(A, "camera_only")
    pc.start(C)
    pc.now -= datetime.timedelta(days=700)
    newest = calibrations.an_arm_check(pc.utc())
    pc.store(C).write(newest)                                # and the copy beside it could not be deleted
    assert len(pc.lies_in(C)) == 2
    with without(pc, monkeypatch, A):
        assert pc.start(B)["folder"] == C
    with without(pc, monkeypatch, C):
        assert pc.start(B)["folder"] == C and pc.reads(B) == newest
    assert pc.start(B)["folder"] == C and pc.reads(B) == newest


def test_the_node_knows_what_the_start_put_there(pc, monkeypatch):
    """Its first read can find the file held: a scanner looks at what was just written."""
    from physical_ai_server.workflow.autocal import store

    pc.start(A)
    record = pc.measure(A)
    pc.start(B)
    monkeypatch.setattr(store._pc, "DATASET_GENERATIONS", True)              # as on Windows
    monkeypatch.setattr(store, "open", lambda path, *_, **__: (_ for _ in ()).throw(held(path)), raising=False)
    assert pc.reads(B) == record


@pytest.mark.parametrize("newer", [False, True], ids=["alone", "the newest cannot be brought in"])
def test_what_is_not_fit_is_not_used_wherever_it_lies(pc, monkeypatch, newer):
    """A joint offset no arm check lets through. The store would have read it."""
    pc.start(B)
    pc.measure(B)
    pc.start(B)
    damage(pc, B)
    if newer:
        pc.start(A)
        pc.measure(A)
        monkeypatch.setattr(kit_state.Account, "_stage", lambda *_: (_ for _ in ()).throw(OSError(errno.ENOSPC, "full")))
    word = pc.start(B)
    assert (word["present"], word["code"]) == (False, "missing" if newer else "unfit") and pc.reads(B) is None
    assert pc.file(B, "arm_check.json").exists() is not newer, "alone it stays, for everybody to see"
    pc.measure(B)
    assert pc.reads(B) is not None and pc.start(B)["code"] == "own", "the next one counts"


def test_a_folder_that_cannot_be_closed_again_costs_no_measurement(pc, monkeypatch):
    """Somebody opened the folder inside by hand, and it cannot be closed just now: nobody else reads what lies there, and
    nothing of it is called unfit. The next start closes it."""
    pc.start(A)
    pc.measure(A)
    pc.start(A)
    second = pc.measure(A)
    pc.disk.grant(pc.file(A, "x").parent, USERS, 0x1301BF, 3)
    with monkeypatch.context() as patch:
        patch.setattr(kit_calib, "PATIENCE_S", 0.1)
        patch.setattr(pc.disk, "set_security", lambda *_: (_ for _ in ()).throw(held()))
        word = pc.start(A)
        assert (word["present"], word["code"], word["folder"]) == (True, "kept", None) and pc.reads(A) == second
        assert pc.aside(A) == [] and pc.start(C)["present"] is False
    assert pc.start(A)["code"] == "own" and pc.reads(A) == second and pc.start(C)["folder"] == A


def test_a_file_others_may_change_is_not_for_the_node(pc):
    """Before a start had taken it nobody knows what it was, and it is set aside; afterwards it is known for the newest."""
    pc.start(A)
    pc.measure(A)
    pc.disk.grant(pc.file(A, "arm_check.json"), USERS, 0x1301BF)
    for _ in range(2):
        assert pc.start(A)["present"] is False and pc.reads(A) is None and pc.lies_in(A) == {} and len(pc.aside(A)) == 1
    del pc.disk.facts_of[str(pc.file(A, "arm_check.json"))]
    pc.measure(A)
    pc.start(A)
    pc.disk.grant(pc.file(A, "arm_check.json"), USERS, 0x1301BF)
    for sid in (A, B, A):
        word = pc.start(sid)
        assert (word["present"], word["code"], word["folder"]) == (False, "unfit", A) and pc.reads(sid) is None
    newest = pc.measure(B)
    assert pc.start(A)["folder"] == B and pc.reads(A) == newest


def test_a_second_folder_of_one_account_is_another_folder(pc):
    """``<sid>.2``, once somebody had taken the first name: later the IT takes that away, and the account gets it back."""
    pc.disk.account = B
    pc.disk.make_folder(pc.root / "calib" / A, "")
    pc.disk.account = A
    second = kit_calib.ensure_own_folder(pc.root, A, True)
    assert second.name == f"{A}.2"
    from physical_ai_server.workflow.autocal import store

    measured = calibrations.an_arm_check(pc.utc())
    kit_state.Account(second, V1).choose()
    store.Store(str(second)).write(measured)
    shutil.rmtree(pc.root / "calib" / A)
    del pc.disk.facts_of[str(pc.root / "calib" / A)]
    word = pc.start(A)
    assert (word["folder"], word["present"]) == (f"{A}.2", True) and pc.reads(A) == measured
    assert pc.start(A)["changed"] is False and pc.start(B)["folder"] == f"{A}.2", "the first folder's is a copy"


# ── after an update that moved the tower's contract ──────────────────────────────────────────────────────────

def of_an_older_contract(pc, sid: str) -> dict:
    record = {**calibrations.an_arm_check(pc.utc()), "contract_hash": "0" * 64}
    pc.store(sid).write(record)
    return record


def test_a_word_of_another_version_is_not_kept(pc):
    """The last start could not use this one, and today's can."""
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    path = pc.file(B, "seen.json")
    path.write_text(json.dumps({**json.loads(path.read_text("utf-8")), "code": "contract_changed"}))
    assert (word := pc.start(B))["present"] and word["code"] == "adopted"


def test_the_newest_of_another_version_leaves_nothing_older_in_force(pc):
    """An app that was put back to its last version: what the newer one had measured is of a contract it does not know."""
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    newest = of_an_older_contract(pc, B)
    for sid in (C, A, B, A):
        word = pc.start(sid)
        assert (word["present"], word["folder"], word["code"]) == (False, B, "contract_changed") and pc.reads(sid) is None
        assert pc.store(sid).read(V1, SIZE).status == "contract_changed", "and the node says why"
    assert pc.lies_in(A) == {"arm_check": newest}


def test_every_account_is_told_that_the_tower_has_changed(pc):
    """And not that this robot was never measured: also the one that never measured itself."""
    from physical_ai_server.workflow.autocal import texts_de

    pc.start(A)
    of_an_older_contract(pc, A)
    pc.start(B)
    newest = of_an_older_contract(pc, B)
    for sid in (C, A, B):
        word = pc.start(sid)
        assert word["present"] is False and pc.reads(sid) is None
        assert (word["code"], word["folder"], word["created_utc"]) == ("contract_changed", B, newest["created_utc"])
        shown = service(pc, sid).run_mat_check()
        assert (shown.code, shown.message_de) == ("needs_arm_check/contract_changed", texts_de.NEEDS_ARM_CHECK_CONTRACT_CHANGED_DE)
    measured = pc.measure(C)
    for sid in (A, B, C):
        assert pc.start(sid)["present"] is True and pc.reads(sid) == measured


@pytest.mark.parametrize("path, value, verdict", [
    ("v", 2, "unfit"), ("profile_id", "omx_full", "none"), ("fixture_id", "tower_v2", "none"), ("contract_hash", "0" * 64, "contract_changed"),
    ("image_size", [1280, 720], "contract_changed")])
def test_what_the_store_does_not_take_is_never_in_force(pc, path, value, verdict):
    """Its answer over the very file counts, whatever the gates would say."""
    pc.start(A)
    pc.store(A)
    pc.file(A, "x").parent.mkdir(exist_ok=True)
    pc.file(A, "arm_check.json").write_text(text_of(changed(calibrations.an_arm_check(pc.utc()), path, value)))
    word = pc.start(A)
    assert (word["present"], word["code"]) == (False, verdict) and pc.reads(A) is None


def test_three_hundred_stale_records_are_not_written_down_one_by_one(pc, monkeypatch):
    pc.start(A)
    of_an_older_contract(pc, A)
    pc.start(B)
    of_an_older_contract(pc, B)
    judged = []
    monkeypatch.setattr(Path, "write_bytes", lambda self, raw: judged.append(self))
    pc.start(C)
    assert judged == [] and pc.lies_in(C)


# ── a file somebody has, one nobody can read, one that never answers ─────────────────────────────────────────

def test_a_moment_in_which_the_newest_file_is_held_costs_a_moment(pc, monkeypatch):
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    second = pc.measure(B)
    read, asked = pc.disk.read, []

    def busy(path, *how):
        if B in str(path) and len(asked) < 4:
            asked.append(path)
            raise held(path)
        return read(path, *how)
    pc.disk.read = busy
    assert pc.start(C)["folder"] == B and pc.reads(C) == second and len(asked) == 4


def test_a_copy_stands_in_for_the_original_that_cannot_be_read(pc, monkeypatch, lines):
    """The scanner keeps it longer than a start waits: that is „not now“, not „not there“. No older one takes its place."""
    monkeypatch.setattr(kit_calib, "PATIENCE_S", 0.2)
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    pc.now -= datetime.timedelta(days=400)                   # by the clock the older one is the newer one
    second = pc.measure(B)
    pc.start(C)
    pc.store(C).set_target_removed(V1, True)
    read = pc.disk.read

    def busy(path, *how):
        if B in str(path):
            raise held(path)
        return read(path, *how)
    pc.disk.read = busy
    word = pc.start(C)
    assert (word["folder"], word["present"], word["changed"], word["unread"]) == (B, True, False, [B])
    assert pc.reads(C) == {**second, "target_removed": True}
    assert [line for line in lines if f"could not be read: {B} (PermissionError 32)" in line], "an IT is told why"
    word = pc.start(A)
    assert (word["folder"], word["code"], word["unread"]) == (B, "behind", [B]) and pc.reads(A) is None, "C's list knows of it"
    third = pc.measure(C)
    pc.disk.read = read
    assert pc.start(A)["folder"] == C and pc.reads(A) == third and pc.start(B)["folder"] == C


def test_while_only_a_list_knows_of_the_newest_nothing_of_ours_is_moved(pc, monkeypatch):
    """A measured, and the robot was stopped while the store saved another one. B, who had seen the first, measured; C has a
    list of it, and B's folder is shut."""
    pc.start(A)
    first, waits = pc.measure(A), kit_calib.fingerprint(pc.stopped_while_saving(A, "camera_only"))
    pc.start(B)
    pc.measure(B)
    pc.start(C)
    pc.file(C, "arm_check.json").unlink()
    before = sorted(os.listdir(pc.file(A, "x").parent))
    with without(pc, monkeypatch, B):
        assert pc.start(A)["code"] == "behind" and pc.reads(A) is None
    assert sorted(os.listdir(pc.file(A, "x").parent)) == before
    assert json.loads(pc.file(A, "arm_check.json").read_text("utf-8")) == first and waits in map(kit_calib.fingerprint, pc.waits_in(A))


def test_what_lies_there_does_not_hold_when_a_list_knows_better(pc, monkeypatch):
    """Our own folder cannot be read, nor can B's; C's list says that B's is newer than what lies in ours."""
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    pc.measure(B)
    pc.start(C)
    pc.file(C, "arm_check.json").unlink()
    with without(pc, monkeypatch, A):
        assert pc.start(A)["folder"] == B and pc.reads(A) is None, "B's own list says so"
        with without(pc, monkeypatch, B):
            word = pc.start(A)
            assert (word["present"], word["folder"]) == (False, B) and pc.reads(A) is None


def test_rubbish_is_named_also_while_the_newest_lies_behind_a_door(pc, monkeypatch):
    """A had taken D's; C's file was rubbish at that start already, and nobody ever knew what it had been."""
    pc.start(D)
    newest = pc.measure(D)
    pc.start(C)
    pc.measure(C)
    rubbish(pc, C)
    for shut in (contextlib.nullcontext(), without(pc, monkeypatch, D)):
        with shut:
            word = pc.start(A)
            assert word["folder"] == D and C in word["unread"] and pc.reads(A) == newest


def test_what_only_the_dates_had_decided_is_not_proven_at_the_next_start_either(pc, monkeypatch):
    """A and B had each been blind to everybody. C took A's by its date; A's folder is shut now, and C's copy stands in for it."""
    pc.start(A), pc.start(B)
    for sid in (B, A):
        with without(pc, monkeypatch, sid):
            pc.start(sid)
        newest = pc.measure(sid)
    word = pc.start(C)
    assert (word["folder"], word["proven"], word["changed"]) == (A, False, True) and texts_de.CALIBRATION_UNSURE_DE in told(pc, C, word)
    with without(pc, monkeypatch, A):
        word = pc.start(C)
        assert (word["folder"], word["proven"], word["changed"]) == (A, False, True) and pc.reads(C) == newest


def test_a_ruined_newest_is_named_once(pc):
    """The sentence says whose it is; that the same folder may have a newer one is not said beside it."""
    newer_then(pc, A, B, half)
    word = pc.start(C)
    assert (word["code"], word["folder"], word["unread"]) == ("unfit", B, []) and "Nicht lesbar" not in told(pc, C, word)


def test_whoever_measures_while_the_newest_cannot_be_read_had_known_of_it(pc, monkeypatch):
    """B had not been able to look into A's folder when it measured, and of B's only C's list knows, its copy is gone. A starts while
    B's folder is shut and has none, measures by a clock that is a year late, and the folder opens. Only A's list can say that it
    had known of B's."""
    pc.start(A)
    pc.measure(A)
    with without(pc, monkeypatch, A):
        pc.start(B)
    pc.measure(B)
    pc.start(C)
    pc.file(C, "arm_check.json").unlink()
    with without(pc, monkeypatch, B):
        assert pc.start(A)["code"] == "behind"
    pc.now -= datetime.timedelta(days=400)
    newest = pc.measure(A)
    for sid in (D, B, A, C):
        word = pc.start(sid)
        assert (word["folder"], word["proven"], pc.reads(sid)) == (A, True, newest), sid


def test_what_was_ruined_after_the_newest_was_measured_stays_named(pc, monkeypatch):
    """C's was whole when D measured, and C has not started since. Whether D's folder can be read or our copy stands in for it: that
    D had met the ruin nobody says."""
    pc.start(C)
    pc.measure(C)
    pc.start(D)
    newest = pc.measure(D)
    rubbish(pc, C)
    for shut in (contextlib.nullcontext(), without(pc, monkeypatch, D)):
        with shut:
            word = pc.start(A)
            assert word["folder"] == D and C in word["unread"] and pc.reads(A) == newest


def test_a_copy_that_was_left_over_does_not_come_back(pc, monkeypatch):
    """C had B's, then A's was the newest, and the power went before B's was taken away. A is reset, B's folder is shut: that
    there is something in it the page may say, but nobody may use what C's list calls old."""
    pc.start(B)
    pc.measure(B)
    pc.start(C)
    old = pc.file(C, "arm_check.json").read_text("utf-8")
    pc.start(A)
    pc.measure(A)
    pc.start(C)
    pc.file(C, "arm_check.json").write_text(old)
    listed = json.loads(pc.file(C, "seen.json").read_text("utf-8"))
    listed["copies"][kit_calib.fingerprint(json.loads(old))] = B
    pc.file(C, "seen.json").write_text(json.dumps(listed))
    shutil.rmtree(pc.root / "calib" / A)
    with without(pc, monkeypatch, B):
        word = pc.start(C)
        assert (word["present"], word["folder"], word["code"]) == (False, B, "behind") and pc.reads(C) is None
    assert pc.start(C)["present"] and pc.reads(C) == json.loads(old), "B's own is the newest there is"


def test_what_a_list_had_seen_once_behind_a_shut_door_is_said(pc, monkeypatch):
    """D had seen A's, then B's, then C's, and C is reset. A never saw B's, and B's folder is shut: that D had taken B's once is no
    longer written down. A's holds, and the page says that it may not be the newest."""
    pc.start(A)
    first = pc.measure(A)
    pc.start(B)
    second = pc.measure(B)
    pc.start(D)
    pc.start(C)
    pc.measure(C)
    pc.start(D)
    shutil.rmtree(pc.root / "calib" / C)
    with without(pc, monkeypatch, B):
        word = pc.start(A)
        assert (word["present"], word["folder"], word["proven"], word["unread"]) == (True, A, False, [B]) and pc.reads(A) == first
        assert texts_de.CALIBRATION_UNSURE_DE in told(pc, A, word)
    assert pc.start(A)["folder"] == B and pc.reads(A) == second


def test_what_only_another_s_list_knows_of_is_ended_by_a_new_arm_check(pc, monkeypatch):
    """B's folder is shut for good, and nobody but C had ever seen what lies in it. C is not there any more."""
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    pc.measure(B)
    pc.start(C)
    pc.file(C, "arm_check.json").unlink()
    with without(pc, monkeypatch, B):
        word = pc.start(A)
        assert (word["present"], word["folder"], word["code"]) == (False, B, "behind") and pc.reads(A) is None
        assert pc.start(A)["code"] == "behind", "and it stays so"
        measured = pc.measure(A)
        for sid in (A, D, C, A):
            word = pc.start(sid)
            assert (word["folder"], word["present"]) == (A, True) and pc.reads(sid) == measured
    assert pc.start(B)["folder"] == A and pc.reads(B) == measured, "B's account learns of it as well"


def test_the_newest_is_worth_a_wait(pc, monkeypatch):
    """Somebody has B's folder for a moment longer than one look at it takes, and only a list says what lies in it."""
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    newest = pc.measure(B)
    pc.start(C)
    pc.file(C, "arm_check.json").unlink()
    monkeypatch.setattr(kit_state, "AGAIN_S", 30.0)
    monkeypatch.setattr(kit_calib, "PATIENCE_S", 0.05)
    hold, busy = pc.disk.held, [True] * 40

    def held_a_while(path):
        if B in str(path) and busy:
            busy.pop()
            raise held(path)
        return hold(path)
    pc.disk.held = held_a_while
    word = pc.start(A)
    assert not busy and (word["folder"], word["code"], word["unread"]) == (B, "replaced", []) and pc.reads(A) == newest


def test_what_was_measured_while_a_folder_could_not_be_read_is_newer_than_what_lay_in_it(pc, monkeypatch):
    """A had not seen B's record and says so; B's account would have seen A's. No clock is asked, and this one is years behind."""
    monkeypatch.setattr(kit_calib, "PATIENCE_S", 0.1)
    pc.start(B)
    pc.measure(B)
    read = pc.disk.read

    def busy(path, *how):
        if B in str(path):
            raise held(path)
        return read(path, *how)
    pc.disk.read = busy
    assert pc.start(A)["unread"] == [B]
    pc.now -= datetime.timedelta(days=700)
    later = pc.measure(A)
    pc.disk.read = read
    assert pc.start(D)["folder"] == A and pc.reads(D) == later, "before A has started again"
    for sid in (A, C, A, B):
        assert pc.start(sid)["folder"] == A and pc.reads(sid) == later, "and afterwards"


def test_an_open_that_never_comes_back_holds_no_start(pc, monkeypatch, ever):
    """An oplock of whoever likes: Windows' open waits for its holder. The thread is left behind."""
    monkeypatch.setattr(kit_calib, "ANSWER_S", 0.3)
    pc.start(A)
    first = pc.measure(A)
    pc.start(B)
    pc.measure(B)
    hold = pc.disk.held

    def hangs(path):
        if B in str(path):
            ever.wait(60)
        return hold(path)
    pc.disk.held = hangs
    began = time.monotonic()
    word = pc.start(C)
    assert time.monotonic() - began < 10 and (word["folder"], word["unread"]) == (A, [B]) and pc.reads(C) == first


def test_hundreds_that_never_come_back_hold_no_start_either(pc, monkeypatch, ever):
    monkeypatch.setattr(kit_calib, "ANSWER_S", 0.05)
    monkeypatch.setattr(kit_calib, "ALL_S", 0.5)
    pc.start(A)
    measured, hold = pc.measure(A), pc.disk.held
    for number in range(2000, 2100):
        pc.disk.make_folder(pc.root / "calib" / f"{A.rpartition('-')[0]}-{number}", "O:" + f"{A.rpartition('-')[0]}-{number}")
    pc.disk.held = lambda path: hold(path) if A in str(path) or C in str(path) else ever.wait(60) and hold(path)
    began = time.monotonic()
    word = pc.start(C)
    assert time.monotonic() - began < 10 and len(word["unread"]) == 100 and pc.reads(C) == measured
    assert sum(thread.name == "kit-calib" for thread in threading.enumerate()) < 30, "nor is a thread left behind for each"
    listed = json.loads(pc.file(C, "seen.json").read_text("utf-8"))
    late, asked, folder = listed["late"], [], kit_calib._folder
    assert 70 < len(late) < 100 and set(late) < set(listed["unread"])
    monkeypatch.setattr(kit_calib, "_folder", lambda path: asked.append(path.name) or folder(path))
    pc.start(C)
    assert asked[:2] == [C, A] and asked[2] in listed["unread"] and asked[2] not in late, "one that gave no answer"
    assert set(asked[3:]) <= set(late), "and then the next start goes on where this one stopped"


def test_what_stays_is_named_as_soon_as_it_can_be_read(pc, monkeypatch):
    """Nothing could be chosen, and the file itself is held for one moment more: that is no „keine“."""
    pc.start(A)
    pc.measure(A)
    refused, real = [], open

    def busy(path, *how, **more):
        if str(path).endswith("arm_check.json") and len(refused) < 3:
            refused.append(path)
            raise held(path)
        return real(path, *how, **more)
    from physical_ai_server.workflow.autocal import store

    monkeypatch.setattr(store, "open", busy, raising=False)
    with without(pc, monkeypatch, A):
        word = pc.start(A)
    assert len(refused) == 3 and (word["present"], word["kind"], word["code"]) == (True, "arm_check", "kept")


def test_our_own_file_that_cannot_be_read_stays_as_it_is(pc, monkeypatch, lines):
    """As long as nobody knows of a newer one. Once another account's list says that ours is old, it is not in force."""
    monkeypatch.setattr(kit_calib, "OWN_S", 0.1)
    pc.start(A)
    measured, read = pc.measure(A), pc.disk.read

    def busy(path, *how):
        if A in str(path):
            raise held(path)
        return read(path, *how)
    pc.disk.read = busy
    word = pc.start(A)
    assert (word["present"], word["folder"], word["code"]) == (True, None, "kept") and pc.reads(A) == measured
    assert [line for line in lines if "own calibration folder cannot be read" in line]
    pc.disk.read = read
    pc.start(B)
    pc.measure(B)
    pc.disk.read = busy
    word = pc.start(A)
    assert (word["present"], word["folder"], word["code"]) == (False, B, "missing") and pc.reads(A) is None
    assert pc.lies_in(A) == {"arm_check": measured}
    pc.disk.read = read
    assert pc.start(A)["folder"] == B


def test_our_own_folder_is_waited_for_longer_than_anybody_s(pc, monkeypatch):
    """Given up, it would leave a calibration in force that is known to be old."""
    monkeypatch.setattr(kit_calib, "PATIENCE_S", 0.1)
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    second = pc.measure(B)
    read, end = pc.disk.read, time.monotonic() + 0.6

    def busy(path, *how):
        if A in str(path) and time.monotonic() < end:
            raise held(path)
        return read(path, *how)
    pc.disk.read = busy
    assert pc.start(A)["folder"] == B and pc.reads(A) == second and time.monotonic() >= end


def test_no_calibration_folder_at_all_changes_nothing(pc, monkeypatch, lines):
    pc.start(A)
    measured = pc.measure(A)
    with monkeypatch.context() as patch:
        patch.setattr(kit_calib.os, "listdir", lambda path: (_ for _ in ()).throw(PermissionError(errno.EACCES, "denied")))
        word = kit_state.Account(pc.root / "calib" / A, V1).choose()
    assert (word["present"], word["folder"], word["code"]) == (True, None, "kept") and pc.reads(A) == measured
    assert json.loads(pc.file(A, "arm_check.json").read_text("utf-8")) == measured


# ── a disk that is full, a file that cannot be moved ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("how", ["measure", "skip"])
def test_a_full_disk_leaves_no_older_calibration_in_force(pc, monkeypatch, how):
    """FAILS FIRST (checker's R2). The newest cannot be written down: it is said, and the next start that can puts it right."""
    pc.start(A)
    first = pc.measure(A)
    pc.start(B)
    second = getattr(pc, how)(B)

    def full(*given, **more):
        raise OSError(errno.ENOSPC, "No space left on device")
    with monkeypatch.context() as patch:
        patch.setattr(kit_state.Account, "_stage", full)
        for _ in range(2):
            word = pc.start(A)
            assert (word["present"], word["code"], word["folder"]) == (False, "missing", B) and pc.reads(A) is None
            assert ("vom 24.12.2026 (Arm-Check übersprungen) konnte nicht" in told(pc, A, word)) is (how == "skip")
    assert [json.loads(pc.file(A, name).read_text("utf-8")) for name in pc.aside(A)] == [first]
    assert pc.start(A)["folder"] == B and pc.reads(A) == second


def test_a_copy_that_could_not_be_marked_is_none(pc, monkeypatch):
    """Without its mark it would count as this account's own measurement, for good."""
    from physical_ai_server.workflow.autocal import store

    pc.start(A)
    pc.measure(A)

    def full(*given, **more):
        raise OSError(errno.ENOSPC, "No space left on device")
    folder = pc.folder(B)
    with monkeypatch.context() as patch:
        patch.setattr(store, "_atomic_write_json", full)
        assert kit_state.Account(folder, V1).choose()["present"] is False
    assert pc.lies_in(B) == {} and pc.start(B)["folder"] == A


def test_what_cannot_be_moved_is_not_overwritten(pc, monkeypatch, lines):
    """It is the only copy of a measurement. It does not hold any more all the same."""
    from physical_ai_server.utils import platform_compat

    monkeypatch.setattr(kit_state, "HELD_S", 0.1)
    pc.start(A)
    first = pc.measure(A)
    pc.start(B)
    pc.measure(B)
    replace = platform_compat.replace_with_retry

    def stuck(old, new):
        if "superseded" in str(new):
            raise held(old)
        replace(old, new)
    with monkeypatch.context() as patch:
        patch.setattr(platform_compat, "replace_with_retry", stuck)
        word = pc.start(A)
    assert pc.lies_in(A) == {"arm_check": first} and pc.reads(A) is None and (word["folder"], word["code"]) == (B, "missing")
    assert [line for line in lines if "could not set the arm_check aside (PermissionError 32)" in line]
    assert pc.start(A)["folder"] == B


def test_what_never_came_to_its_place_is_put_there_by_the_next_start(pc):
    """The environment was stopped while another program kept the old arm check open. No clock is asked: this one is behind."""
    pc.start(A)
    first = pc.measure(A)
    pc.start(A)
    pc.now -= datetime.timedelta(days=700)
    second = pc.stopped_while_saving(A)
    assert pc.reads(A) == first and pc.waits_in(A) == [second]
    word = pc.start(A)
    assert (word["present"], word["code"], word["folder"], word["changed"]) == (True, "own", A, True)
    assert word["created_utc"] == second["created_utc"] and pc.lies_in(A) == {"arm_check": second} and pc.waits_in(A) == []
    assert [name.partition("-")[0] for name in pc.aside(A)] == ["arm_check.superseded"]
    assert pc.start(A)["changed"] is False


@pytest.mark.parametrize("kind", ["arm_check", "camera_only"])
def test_it_counts_for_everybody_before_its_own_account_comes_back(pc, kind):
    """B sees it as if it lay in its place, so what B measures then is newer, whatever the clock says."""
    pc.start(B)
    pc.measure(B)
    pc.start(A)
    kept = pc.stopped_while_saving(A, kind)
    word = pc.start(B)
    assert (word["folder"], word["kind"], word["code"]) == (A, kind, "replaced") and pc.reads(B) == kept
    pc.now -= datetime.timedelta(days=700)
    newest = pc.measure(B)
    word = pc.start(A)
    assert word["folder"] == B and pc.reads(A) == newest and pc.waits_in(A) == []
    (aside,) = [json.loads(pc.file(A, name).read_text("utf-8")) for name in pc.aside(A) if ".superseded-" in name]
    assert aside == kept, "nothing measured is lost"


def test_what_was_not_written_whole_or_lies_there_already_says_nothing(pc):
    pc.start(A)
    first = pc.measure(A)
    folder = pc.file(A, "x").parent
    (folder / ".arm_check.json.abcd1234.tmp").write_text(text_of(first)[:900])                      # the power went
    (folder / ".arm_check.json.abcd1235.tmp").write_text(text_of({**first, "target_removed": True}))
    (folder / ".camera_only.json.abcd1236.tmp").write_bytes(b"")
    for name in ("seen", "mat_check_last", "intrinsics_handheld"):
        (folder / f".{name}.json.abcd1237.tmp").write_text("{}")
    (folder / "arm_check.json.tmp").write_text("somebody's own")
    assert pc.start(B)["unread"] == [], "nor is it called a file that cannot be read"
    word = pc.start(A)
    assert word["code"] == "own" and word["unread"] == [] and pc.reads(A) == first and pc.aside(A) == []
    assert sorted(os.listdir(folder)) == ["arm_check.json", "arm_check.json.tmp", "seen.json"]


def test_what_never_came_to_its_place_is_held_to_every_bound(pc):
    pc.start(B)
    good = pc.measure(B)
    pc.start(A)
    folder = pc.file(A, "x").parent
    forged = changed(calibrations.an_arm_check(pc.utc()), "print_scale", 1.03)
    (folder / ".arm_check.json.abcd1234.tmp").write_text(text_of(forged))
    for sid in (C, A):
        assert pc.start(sid)["code"] == "unfit" and pc.reads(sid) is None and pc.waits_in(A) == [forged]
    newest = pc.measure(B)
    assert good != newest and pc.start(A)["folder"] == B and pc.reads(A) == newest
    assert pc.waits_in(A) == [] and [name for name in pc.aside(A) if ".rejected-" in name]


def test_it_is_put_in_its_place_although_the_list_cannot_be_written(pc, monkeypatch):
    """It is this account's own: without a list it is what it was, a measurement."""
    from physical_ai_server.workflow.autocal import store

    pc.start(A)
    pc.measure(A)
    pc.start(A)
    second = pc.stopped_while_saving(A)
    with monkeypatch.context() as patch:
        def full(*_):
            raise OSError(errno.ENOSPC, "no space left")
        patch.setattr(store, "_atomic_write_json", full)
        assert pc.start(A)["created_utc"] == second["created_utc"] and pc.reads(A) == second
    assert pc.start(A)["changed"] is True and pc.start(A)["changed"] is False and pc.reads(A) == second


def test_it_waits_on_while_the_old_one_cannot_be_moved(pc, monkeypatch):
    """The other program still has it: neither holds, this is said, and a later start finishes it."""
    pc.start(A)
    first = pc.measure(A)
    second = pc.stopped_while_saving(A)
    replace, old = os.replace, pc.file(A, "arm_check.json")

    def busy(path, new):
        if Path(path) == old or Path(new) == old:
            raise held(path)
        return replace(path, new)
    with monkeypatch.context() as patch:
        patch.setattr(kit_state, "HELD_S", 0.2)
        patch.setattr(os, "replace", busy)
        word = pc.start(A)
    assert (word["code"], word["folder"], word["created_utc"]) == ("missing", A, second["created_utc"]) and pc.reads(A) is None
    assert pc.lies_in(A) == {"arm_check": first} and pc.waits_in(A) == [second]
    assert pc.start(A)["created_utc"] == second["created_utc"] and pc.reads(A) == second and pc.waits_in(A) == []


def test_the_real_process_is_killed_while_it_waits(pc, tmp_path):
    """The names and the bytes are the real store's: another process waits in it and is ended there."""
    pc.start(A)
    pc.measure(A)
    second = calibrations.an_arm_check(pc.utc())
    child = subprocess.Popen([sys.executable, "-c", """if True:
        import json, os, sys
        sys.path.insert(0, sys.argv[1])
        from physical_ai_server.utils import platform_compat
        from physical_ai_server.workflow.autocal import store
        def held(path, new):
            print("waits", flush=True)
            error = PermissionError(13, "held", new)
            error.winerror = 5
            raise error
        os.replace = held
        with platform_compat.patience(60):
            store.Store(sys.argv[2]).write(json.loads(sys.argv[3]))""", str(calibrations.SERVER), str(pc.folder(A)), json.dumps(second)],
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "waits"
    finally:
        child.kill()
        child.wait(30)
    assert pc.waits_in(A) == [second]
    assert pc.start(A)["code"] == "own" and pc.reads(A) == second and pc.waits_in(A) == []


def test_a_scanner_that_has_one_of_our_own_files_costs_a_moment(pc, monkeypatch):
    """Each of the four steps, held three times."""
    from physical_ai_server.utils import platform_compat

    pc.start(C)
    pc.skip(C)
    pc.start(A)                                              # a copy, which goes
    pc.start(B)
    second = pc.measure(B)
    counts, real = collections.Counter(), {name: getattr(os, name) for name in ("replace", "unlink")}

    def busy(name):
        def do(path, *given, **more):
            counts[name] += 1
            if counts[name] % 4:
                raise held(path)
            return real[name](path, *given, **more)
        return do
    folder = pc.folder(A)
    with monkeypatch.context() as patch:
        patch.setattr(platform_compat, "_RETRY_POLL_S", 0.01)
        for name in real:
            patch.setattr(os, name, busy(name))
        assert kit_state.Account(folder, V1).choose()["folder"] == B
    assert pc.lies_in(A) == {"arm_check": second} and counts["replace"] >= 8 and counts["unlink"] >= 4


def test_what_is_set_aside_is_named_by_its_content(pc):
    """The same bytes twice are one file, two in one second are two, and nothing that lies there is ever in the way."""
    pc.start(A)
    for _ in range(3):
        for _ in range(3):
            pc.file(A, "arm_check.json").parent.mkdir(exist_ok=True)
            pc.file(A, "arm_check.json").write_text("{}")
            pc.start(A)
        assert len(pc.aside(A)) == 1
    pc.file(A, "arm_check.json").write_text("{} ")
    pc.start(A)
    assert len(pc.aside(A)) == 2
    for _ in range(2):
        pc.file(A, "camera_only.json").write_text("x" * (kit_calib.FILE_MAX + 1))
        pc.start(A)
    assert len(pc.aside(A)) == 4, "one that is too long to be read is kept as well, each of them"


# ── the power switch ─────────────────────────────────────────────────────────────────────────────────────────

class PowerCut(BaseException):
    pass


def test_the_new_one_is_on_the_disk_before_anything_points_to_it(pc, monkeypatch):
    """A rename can reach the disk before what stands in the file does: after a power cut the calibration would be empty."""
    pc.start(B)
    pc.measure(B)
    folder, done = pc.folder(A), []
    fsync, replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda number: done.append(("on the disk", os.fstat(number).st_ino)) or fsync(number))
    monkeypatch.setattr(os, "replace", lambda old, new: done.append((Path(new).name, os.stat(old).st_ino)) or replace(old, new))
    kit_state.Account(folder, V1).choose()
    names = [name for name, _ in done if name != "on the disk"]
    (placed,) = [number for name, number in done if name == "arm_check.json"]
    assert names == ["seen.json", "arm_check.json"], "and it is known for a copy before it lies there"
    assert done.index(("on the disk", placed)) < [name for name, _ in done].index("seen.json")


def cut(monkeypatch, at: int, lost: int = -1):
    """Every step that changes the disk, counted. The one with the number ``at`` and all after it do not happen: the process
    is gone. ``lost``: that one step never reached the disk although later ones did."""
    count = collections.Counter()

    def step(real):
        def do(*given, **more):
            if threading.current_thread() is not threading.main_thread():
                return real(*given, **more)
            number = count["steps"]
            count["steps"] += 1
            if number >= at:
                raise PowerCut
            return None if number == lost else real(*given, **more)
        return do
    for name in ("replace", "unlink", "mkdir"):
        monkeypatch.setattr(os, name, step(getattr(os, name)))
    return count


SCENES = {
    "nothing of its own": lambda pc: None,
    "an older arm check of its own": lambda pc: (pc.start(A), pc.measure(A)),
    "an older skip of its own": lambda pc: (pc.start(A), pc.skip(A)),
    "a copy of an older arm check": lambda pc: (pc.start(C), pc.measure(C), pc.start(A)),
    "a copy of an older skip": lambda pc: (pc.start(C), pc.skip(C), pc.start(A)),
    "one that never came to its place": lambda pc: (pc.start(A), pc.measure(A), pc.stopped_while_saving(A)),
    "something damaged": lambda pc: (pc.start(A), pc.file(A, "arm_check.json").write_text("{")),
}


@pytest.mark.parametrize("newest", ["measure", "skip"])
@pytest.mark.parametrize("before", SCENES.values(), ids=SCENES)
def test_the_power_goes_between_any_two_steps(pc, tmp_path, monkeypatch, before, newest):
    """The next start comes to the same record from every point in between; also when one step was lost and later ones not."""
    before(pc)
    pc.start(B)
    every_cut(pc, tmp_path, monkeypatch, getattr(pc, newest)(B))


@pytest.mark.parametrize("kind", ["arm_check", "camera_only"])
@pytest.mark.parametrize("before", list(SCENES)[:5])
def test_the_power_goes_while_the_start_finishes_what_the_store_began(pc, tmp_path, monkeypatch, before, kind):
    SCENES[before](pc)
    if before == "nothing of its own":
        pc.start(A)
    every_cut(pc, tmp_path, monkeypatch, pc.stopped_while_saving(A, kind))


def every_cut(pc, tmp_path, monkeypatch, record: dict) -> None:
    folder, saved = pc.folder(A), tmp_path / "saved"
    shutil.copytree(folder, saved)
    with monkeypatch.context() as patch:
        steps = cut(patch, 1000)
        kit_state.Account(folder, V1).choose()
    assert steps["steps"] >= 3
    between = set()
    for at, lost in [(at, -1) for at in range(steps["steps"] + 1)] + [(1000, lost) for lost in range(steps["steps"])]:
        shutil.rmtree(folder)
        shutil.copytree(saved, folder)
        with monkeypatch.context() as patch, contextlib.suppress(PowerCut, OSError):
            cut(patch, at, lost)
            kit_state.Account(folder, V1).choose()
        between.add(tuple(sorted((str(path.relative_to(folder)), path.stat().st_size) for path in folder.rglob("*"))))
        word = pc.start(A)
        assert pc.reads(A) == record and len(pc.lies_in(A)) == 1 and word["present"], (at, lost)
        assert pc.waits_in(A) == [] or lost >= 0
        assert pc.start(C)["present"] and pc.reads(C) == record, "nor does anybody else find another one"
        shutil.rmtree(pc.root / "calib" / C, ignore_errors=True)
    assert len(between) >= 3, "the cuts took place"


# ── a year of a school, at random ────────────────────────────────────────────────────────────────────────────

def whose_unread(word: dict, sid: str) -> bool:
    return sid in word["unread"]


class School:
    """Accounts that start, measure, skip, crash and reset in any order under a clock that jumps, and an oracle that knows
    which measurement really came last. It keeps its own books: what it knows of a record is who made it, and when."""

    def __init__(self, pc: Pc, seed: int, monkeypatch) -> None:
        self.pc, self.dice, self.patch = pc, random.Random(seed), monkeypatch
        self.made: dict = {}                                 # fingerprint: (its number, whose, the record)
        self.shut, self.blind = None, {}                     # {number: whose folder its session could not read}
        self.at_the_robot = None
        self.measured = False                                # in this session
        self.rotten: dict = {}                               # {a ruined file: (what it holds, whose record it had been)}
        self.done = collections.Counter()

    def note(self, sid: str, record: dict) -> None:
        self.blind[len(self.made)] = self.shut
        self.made[kit_calib.fingerprint(record)] = (len(self.made), sid, record)
        self.measured = True

    def on_the_disk(self) -> list:
        """What its own maker's folder still has, by number."""
        found = []
        for sid in (A, B, C, D):
            for made in [*self.lies_in(sid).values(), *(self.made[kit_calib.fingerprint(one)] for one in self.pc.waits_in(sid))]:
                found += [made] if made[1] == sid else []
        return sorted(found, key=lambda made: made[0])

    def lies_in(self, sid: str) -> dict:
        """Which measurement each file had been, damaged by now or not."""
        files = {kind: self.pc.file(sid, name) for kind, name in kit_calib.RECORDS.items()}
        return {kind: self.known(path)[0] for kind, path in files.items() if path.exists()}

    def known(self, path: Path) -> tuple:
        """``(the measurement this file had been, whether it is ruined)``."""
        raw, (ruin, made) = path.read_bytes(), self.rotten.get(path, (None, None))
        return (made, True) if raw == ruin else (self.made[kit_calib.fingerprint(json.loads(raw))], False)

    def rot(self) -> None:
        """A file is ruined where it lies: cut off, empty, or zeros. Which, and that the second one is like the first, says nothing."""
        there = [(sid, kind, made) for sid in (A, B, C, D) for kind, made in self.lies_in(sid).items()]
        if there and self.dice.random() < 0.5:
            sid, kind, made = self.dice.choice(there)
            path = self.pc.file(sid, kit_calib.RECORDS[kind])
            path.write_bytes(self.dice.choice((path.read_bytes()[:self.dice.randrange(1, 1500)], b"", bytes(3000))))
            self.rotten[path] = path.read_bytes(), made
            self.done["rot"] += made[1] == sid

    def start(self) -> None:
        """One time in five a folder of somebody else cannot be read: of what lies in it only this account's copy counts then,
        whether its original is still there or not."""
        sid = self.dice.choice((A, B, C, D))
        there = [other for other in (A, B, C, D) if other != sid and (self.pc.root / "calib" / other).exists()]
        shut = self.dice.choice(there) if there and self.dice.random() < 0.2 else None
        if self.dice.random() < 0.15:
            return self.start_blind(sid)
        hold = self.pc.disk.held

        def refuse(path):
            if shut is not None and shut in str(path):
                self.done["unread"] += 1
                raise PermissionError(errno.EACCES, "denied", str(path))
            return hold(path)
        with self.patch.context() as patch:
            patch.setattr(self.pc.disk, "held", refuse)
            self.start_of(sid, shut)

    def start_blind(self, sid: str) -> None:
        """Its own folder cannot be read, or no list can be written: what holds stays, and what is measured then is newer."""
        from physical_ai_server.workflow.autocal import store

        self.pc.folder(sid)
        lies, write = self.whole_in(sid), store._atomic_write_json
        before = lies.get("camera_only", lies.get("arm_check", (None,) * 3))[2]                    # of two the careful one

        def refuse(path, data):
            if path.endswith("seen.json"):
                raise held(path)
            write(path, data)
        with self.patch.context() as patch:
            patch.setattr(kit_state, "HELD_S", 0.0)
            own = self.dice.random() < 0.5
            if not own:
                patch.setattr(store, "_atomic_write_json", refuse)
            with without(self.pc, patch, sid) if own else contextlib.nullcontext():
                word = self.pc.start(sid)
        read, newest = self.pc.reads(sid), self.on_the_disk()[-1:]
        if own and read is not None:
            assert word["code"] == "kept" and {**read, "target_removed": 0} == {**before, "target_removed": 0}
        elif read is None:                                   # nothing is there, or something newer is known and could not be marked
            assert word["code"] in ("missing", "shut", "none", "gone", "unfit"), word
            assert before is None or word["code"] in ("missing", "unfit") or not own and sid not in [made[1] for made in lies.values()]
        else:
            self.is_said(word, self.made[kit_calib.fingerprint(read)], newest)
        listed = kit_calib.survey(self.pc.root / "calib").lists[sid].seen
        for mark, (number, whose, _) in self.made.items():   # nobody can say any more which of the two sessions these are from
            if whose == sid and mark not in listed:
                self.blind[number] = kit_calib.EVERYBODY
        self.at_the_robot, self.measured, self.shut = sid, False, kit_calib.EVERYBODY
        self.done["blind"] += 1

    def fail(self) -> None:
        self.pc.fails_while_saving(self.at_the_robot)

    def start_of(self, sid: str, shut) -> None:
        lists, there = kit_calib.survey(self.pc.root / "calib").lists, self.on_the_disk()
        had, folder = lists.get(sid, kit_calib.List()), self.pc.folder(sid)
        ruined = {made[0] for made in there if self.is_ruined(made)}
        copies = [made for made in self.whole_in(sid).values()               # not one the last start had already found gone
                  if made[1] != sid and had.holds and self.made.get(had.holds["fingerprint"]) == made]
        whole = sorted([made for made in there if made[1] != shut and made[0] not in ruined]
                       + [made for made in copies if made[1] in {shut, *map(self.maker_of, ruined)}], key=lambda made: made[0])
        if self.dice.random() < 0.3:
            with self.patch.context() as patch, contextlib.suppress(PowerCut):
                steps = cut(patch, self.dice.randrange(9))
                kit_state.Account(folder, V1).choose()
            self.done["cut"] += steps["steps"] > 0
            self.at_the_robot, after = None, self.on_the_disk()              # whoever had it before is not there any more
            for made in whole[-1:]:                          # but for a copy whose original is gone and cannot be asked for
                assert made not in there or made in after or self.lists_know_better(lists, shut, ruined, made) or any(
                    self.only_dates(made, other) for other in after), "the newest stays where it is"
            return
        word = self.pc.start(sid)
        self.at_the_robot, self.measured, self.shut = sid, False, shut
        self.done["start"] += 1
        read = self.pc.reads(sid)
        if read is None:
            assert word["present"] is False and (not whole or self.lists_know_better(lists, shut, ruined, whole[-1])), word
            self.done["none, and there was one"] += bool(whole)
            return
        taken = self.made[kit_calib.fingerprint(read)]
        self.is_said(word, taken, there[-1:])
        if taken != whole[-1]:
            assert self.only_dates(whole[-1], taken) or self.lists_know_better(lists, shut, ruined, whole[-1]), (whole[-1][0], word)
            self.done["only the dates"] += 1
            return
        assert {**read, "target_removed": 0} == {**taken[2], "target_removed": 0} and word["folder"] == taken[1] and len(self.lies_in(sid)) == 1
        kept = []
        for name in self.pc.aside(sid):
            with contextlib.suppress(ValueError):
                kept.append(json.loads(self.pc.file(sid, name).read_text("utf-8")))
        for number, whose, record in there:
            if whose == sid and number not in ruined and number != taken[0]:
                assert {**record, "target_removed": 0} in [{**one, "target_removed": 0} for one in kept], "nothing measured is lost"

    def is_said(self, word: dict, taken, newest: list) -> None:
        """Where an older one is in force, the start says that it is not sure, or whose file or folder it could not read."""
        if newest and taken[0] < newest[0][0]:
            assert not word["proven"] or newest[0][1] in word["unread"], (newest[0][0], taken[0], word)
            self.done["older, and said"] += 1

    def lists_know_better(self, lists: dict, shut, ruined: set, newest) -> bool:
        """Whether a list has something from the folder that is shut, or something that is ruined, which is newer than this; or of
        which nobody can tell, for one of the two was measured by an account that could not see the other's."""
        known = [self.made[mark] for mark in {mark for own in lists.values() for mark in own.seen} if mark in self.made]
        hidden = [made for made in known if made[1] == shut or made[1] in {self.maker_of(number) for number in ruined}]
        return any(made[0] > newest[0] or self.blind[newest[0]] in (made[1], kit_calib.EVERYBODY)
                   or self.blind[made[0]] in (newest[1], kit_calib.EVERYBODY) for made in hidden)

    def maker_of(self, number: int) -> str:
        return next(made[1] for made in self.made.values() if made[0] == number)

    def is_ruined(self, made) -> bool:
        """The file of its own maker."""
        return any(one == made and self.known(self.pc.file(made[1], kit_calib.RECORDS[kind]))[1]
                   for kind, one in self.lies_in(made[1]).items())

    def whole_in(self, sid: str) -> dict:
        return {kind: made for kind, made in self.lies_in(sid).items() if not self.known(self.pc.file(sid, kit_calib.RECORDS[kind]))[1]}

    def only_dates(self, one, other) -> bool:
        """Nothing else is known of the two: each was measured after a start that could not read the other's folder, or both by
        one account, and the start between them could write nothing down."""
        return self.blind[one[0]] in (other[1], kit_calib.EVERYBODY) and (
            one[1] == other[1] or self.blind[other[0]] in (one[1], kit_calib.EVERYBODY))

    def measure(self) -> None:
        sid, record = self.at_the_robot, self.its_own(calibrations.an_arm_check(self.pc.utc()))
        self.pc.store(sid).write(record)
        self.note(sid, record)
        if self.dice.random() < 0.7:
            self.pc.store(sid).discard_camera_only()
        else:
            self.at_the_robot = None                         # the power went before the store's second step
            self.done["cut in the store"] += 1

    def skip(self) -> None:
        sid, record = self.at_the_robot, self.its_own(calibrations.a_skip_s_record(self.pc.utc()))
        self.pc.store(sid).write_camera_only(record)
        self.note(sid, record)
        if self.dice.random() < 0.7:
            self.pc.store(sid).retire_arm_check()
        else:
            self.at_the_robot = None
            self.done["cut in the store"] += 1

    def stop(self) -> None:
        """The robot is stopped while the store waits for another program: the record is there and not in its place."""
        kind = self.dice.choice(("arm_check", "camera_only"))
        self.note(self.at_the_robot, self.pc.stopped_while_saving(self.at_the_robot, kind, self.its_own))
        self.at_the_robot = None

    def flag(self) -> None:
        self.pc.store(self.at_the_robot).set_target_removed(V1, self.dice.random() < 0.5)

    def its_own(self, record: dict) -> dict:
        """No two measurements have the same numbers, also in the same second."""
        return changed(record, "quality.sharpness", 50.0 + len(self.made) / 1000)

    def clock(self) -> None:
        """It jumps; or its battery is empty, and this morning begins at the same moment as all the others."""
        days = 0 if self.dice.random() < 0.5 else self.dice.randrange(-9000, 9000)
        self.pc.now = datetime.datetime(2020, 1, 1) + datetime.timedelta(days=days)

    def tool(self) -> None:
        for path in self.pc.root.rglob("*.json"):
            if self.dice.random() < 0.5:
                when = self.dice.randrange(4_000_000_000)
                os.utime(path, (when, when))

    def reset(self) -> None:
        shutil.rmtree(self.pc.root / "calib" / self.at_the_robot)
        self.at_the_robot = None

    def one_day(self) -> None:
        what = self.dice.choices(("start", "measure", "skip", "stop", "fail", "flag", "clock", "tool", "reset", "rot"),
                                 (8, 3, 3, 1, 1, 1, 2, 1, 0.3, 1))[0]
        if what in ("measure", "skip", "stop", "fail", "flag", "reset") and self.at_the_robot is None:
            what = "start"
        if what == "clock" and self.measured:                # two of one session, one of them cut off, go by the clock
            what = "start"
        self.done[what] += what != "start"
        getattr(self, what)()


@pytest.mark.parametrize("seed", range(12))
def test_whatever_happens_the_last_measurement_holds(pc, monkeypatch, seed):
    school, days = School(pc, seed, monkeypatch), 0
    everything = ("start", "cut", "measure", "skip", "clock", "cut in the store", "unread", "stop", "fail", "blind")
    while days < 300 or min(school.done[what] for what in everything) < 5:
        school.one_day()
        days += 1
        assert days < 1500, school.done
    assert len(school.made) > 40


@pytest.mark.parametrize("seed", range(6))
def test_a_forger_can_only_bring_his_own(pc, monkeypatch, seed):
    """D writes what it likes into its own folder, whenever it likes: any list, any date, a copy of anybody's record. What
    holds is the last honest measurement or one that lies in D's folder under D's name, never an older one of somebody else;
    and D's no longer than until somebody measures."""
    school, dice = School(pc, seed, monkeypatch), random.Random(seed + 100)
    monkeypatch.setattr(school, "on_the_disk", lambda: [])
    taken = collections.Counter()

    def honest() -> list:
        return sorted(school.made[mark] for sid in (A, B, C) for record in pc.lies_in(sid).values()
                      if (mark := kit_calib.fingerprint(record)) in school.made and school.made[mark][1] == sid)

    def forge() -> None:
        pc.folder(D)
        everybody = [record for sid in (A, B, C) for record in pc.lies_in(sid).values()] or [calibrations.an_arm_check()]
        record = {**dice.choice(everybody), **dice.choice(({}, {"created_utc": "2099-01-01T00:00:00Z"}))}
        kind = "camera_only" if "kind" in record else "arm_check"
        pc.file(D, "x").parent.mkdir(exist_ok=True)
        pc.file(D, kit_calib.RECORDS[kind]).write_text(json.dumps(record))
        pc.file(D, kit_calib.RECORDS[SPLIT[kind]]).unlink(missing_ok=True)
        marks = [kit_calib.fingerprint(one) for one in everybody]
        pc.file(D, "seen.json").write_text(json.dumps({"v": 1, "seen": dice.sample(marks, dice.randrange(len(marks) + 1)),
                                                       "holds": None, "code": "x"}))
    for _ in range(150):
        sid = dice.choice((A, B, C))
        if dice.random() < 0.4:
            forge()
        before = honest()
        word = pc.start(sid)
        taken[word["folder"] == D] += word["present"]
        if word["folder"] != D and before:
            assert kit_calib.fingerprint(pc.reads(sid)) == kit_calib.fingerprint(before[-1][2]), "an older honest one"
        if dice.random() < 0.4:
            school.at_the_robot = sid
            with monkeypatch.context() as patch:
                patch.setattr(school.dice, "random", lambda: 0.0)
                dice.choice((school.measure, school.skip))()
            other = dice.choice((A, B, C))
            assert pc.start(other)["folder"] == sid, "whoever measures has seen the forgery"
        school.clock()
    assert min(taken.values()) >= 8, taken


# ── where it stands in a start ───────────────────────────────────────────────────────────────────────────────

def test_a_developer_s_folder_is_left_alone(tmp_path, monkeypatch, lines):
    monkeypatch.setenv("EDUBOTICS_CALIB_DIR", str(tmp_path / "somewhere"))
    monkeypatch.setenv("EDUBOTICS_ROBOT_TYPE", V1)
    control = calibrations.Control()
    kit_state.admit_arm_check(control)
    assert control.sent == [] and "nothing is chosen" in lines[0] and not (tmp_path / "somewhere").exists()


def test_what_gave_no_answer_all_the_start_long_counts_as_soon_as_it_does(pc, monkeypatch):
    """Our folder is shut and the file itself held for longer than the start waits. Nothing is in force and the page says why;
    then the file can be read, is judged, and holds."""
    monkeypatch.setattr(kit_state, "WATCH_S", 0.02)
    monkeypatch.setattr(kit_state, "HELD_S", 0.1)
    from physical_ai_server.workflow.autocal import store

    pc.start(A)
    measured, shut, real = pc.measure(A), [True], open
    monkeypatch.setenv("EDUBOTICS_CALIB_DIR", str(pc.folder(A)))
    monkeypatch.setenv("EDUBOTICS_ROBOT_TYPE", V1)

    def busy(path, *how, **more):
        if shut and str(path).endswith("arm_check.json"):
            raise held(path)
        return real(path, *how, **more)
    monkeypatch.setattr(store, "open", busy, raising=False)
    control = calibrations.Control()
    with without(pc, monkeypatch, A):
        kit_state.admit_arm_check(control)
    assert [(word["code"], word["present"]) for word in control.sent] == [("shut", False)] and pc.reads(A) is None
    shut.clear()
    end = time.monotonic() + 30
    while len(control.sent) < 2:
        assert time.monotonic() < end
        time.sleep(0.01)
    assert (control.sent[1]["code"], control.sent[1]["present"]) == ("kept", True) and pc.reads(A) == measured


def test_what_a_step_had_failed_to_save_does_not_hold_because_our_folder_is_shut(pc, monkeypatch):
    """The skip wrote its record and could not set the arm check aside; neither could the record be deleted. It has its note."""
    pc.start(A)
    measured = pc.measure(A)
    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", lambda path, *_, **__: (_ for _ in ()).throw(held(path)))
        pc.store(A).write_camera_only(calibrations.a_skip_s_record(pc.utc()))
        pc.store(A).take_back_camera_only()
    assert len(pc.lies_in(A)) == 2
    with without(pc, monkeypatch, A):
        word = pc.start(A)
    assert (word["code"], word["kind"]) == ("kept", "arm_check") and pc.reads(A) == measured


def test_of_two_that_lie_there_unasked_the_careful_one_holds(pc, monkeypatch):
    """The power went between the two steps of a skip, or of an arm check, and our list cannot be read: which is newer?"""
    pc.start(A)
    pc.measure(A)
    skipped = calibrations.a_skip_s_record(pc.utc())
    pc.store(A).write_camera_only(skipped)
    with without(pc, monkeypatch, A):
        assert pc.start(A)["kind"] == "camera_only"
    assert pc.reads(A) == skipped and pc.store(A).read(V1, SIZE).status == "none"


def test_the_station_hears_of_the_choice_and_of_what_is_measured_afterwards(pc, monkeypatch):
    """The page shows whose calibration holds also right after this account made its own, and a flag that changes is no news."""
    monkeypatch.setattr(kit_state, "WATCH_S", 0.01)
    pc.start(B)
    pc.measure(B)
    monkeypatch.setenv("EDUBOTICS_CALIB_DIR", str(pc.folder(A)))
    monkeypatch.setenv("EDUBOTICS_ROBOT_TYPE", V1)
    control = calibrations.Control()

    def heard(count: int) -> dict:
        end = time.monotonic() + 30
        while len(control.sent) < count:
            assert time.monotonic() < end, control.sent
            time.sleep(0.005)
        return control.sent[-1]
    kit_state.admit_arm_check(control)
    assert [(word["event"], word["folder"], word["code"], word["changed"]) for word in control.sent] == [
        ("arm_check", B, "adopted", True)]
    pc.store(A).set_target_removed(V1, True)
    time.sleep(0.2)
    assert len(control.sent) == 1
    measured = pc.measure(A)
    word = heard(2)
    assert (word["folder"], word["code"], word["created_utc"], word["changed"]) == (A, "own", measured["created_utc"], False)
    pc.store(A).set_target_removed(V1, True)
    pc.skip(A)
    assert heard(3)["kind"] == "camera_only"
    time.sleep(0.1)
    assert len(control.sent) == 3


def test_nothing_is_read_while_the_store_still_writes(pc, monkeypatch):
    """A skip and an arm check are two steps: between them the page would be told of one that is about to go."""
    from physical_ai_server.workflow.autocal import store

    monkeypatch.setattr(kit_state, "WATCH_S", 0.05)
    pc.start(A)
    account, read, count = kit_state.Account(pc.folder(A), V1), threading.Event(), [0]
    account.choose()
    monkeypatch.setattr(store, "version", lambda: count[0])
    monkeypatch.setattr(account, "_in_force", lambda: (read.set(), "none"))      # nothing is in force
    threading.Thread(target=account.watch, args=(calibrations.Control(),), daemon=True, name="edubotics-calibration").start()
    end = time.monotonic() + 1.0
    while time.monotonic() < end:
        count[0] += 1
        time.sleep(0.005)
    assert not read.is_set()
    assert read.wait(30), "and once it is quiet"


def test_the_real_tier_takes_it_on_the_real_disk_before_the_node_is_there(tmp_path):
    """The whole robot tier as the station starts it, over two folders of this very account with owners and lists as this disk
    has them: what lies in the second one was measured before the first one was there."""
    from edubotics_proc import channel, spawn
    from edubotics_station import ports
    from physical_ai_server.workflow.autocal import store

    me = ports.user_sid()
    (tmp_path / "kit" / "calib").mkdir(parents=True)
    own = kit_calib.ensure_own_folder(tmp_path / "kit", me, False)
    other = own.with_name(f"{me}.2")
    kit_calib.SYSTEM.make_folder(other, f"O:{me}" + kit_calib.PRIVATE_SDDL.format(sid=me))
    measured = calibrations.an_arm_check()
    store.Store(str(other)).write(measured)
    env = dict(os.environ, EDUBOTICS_ROBOT_TYPE=V1, EDUBOTICS_CALIB_DIR=str(own), EDUBOTICS_DATA_ROOT=str(tmp_path / "datasets"),
               EDUBOTICS_WRIST_CAMERA="0", HF_HOME=str(tmp_path / "hf"), HF_HUB_DISABLE_TELEMETRY="1",
               HF_HUB_DISABLE_IMPLICIT_TOKEN="1", HOME=str(tmp_path), USERPROFILE=str(tmp_path))
    parent, theirs = channel.pair()
    child = spawn.spawn_child(spawn.python_argv("-c", product_path.CODE + "from edubotics_robot import __main__ as tier; "
                                                "sys.exit(tier.main(sys.argv[1:]))", "--control", str(theirs.number)),
                              inherit_handles=[theirs.number], env=env, stdin_lines=["aB3_" + "x" * 39 + "-Z9"])
    theirs.close()
    output: list = []
    readers = [threading.Thread(target=lambda stream=stream: output.extend(stream), daemon=True)
               for stream in (child.stdout, child.stderr)]
    for reader in readers:
        reader.start()
    try:
        said, end = [], time.monotonic() + 300
        with contextlib.suppress(EOFError):                  # a tier that ended: the assertion shows its last lines
            while time.monotonic() < end and (not said or said[-1]["event"] != "ready"):
                if (event := parent.receive(0.2)) is not None:
                    said += [event] if event["event"] != "port" else []
        assert [event["event"] for event in said] == ["arm_check", "ready"], b"".join(output[-40:]).decode("utf-8", "replace")
        assert (said[0]["folder"], said[0]["code"], said[0]["present"]) == (other.name, "adopted", True)
        parent.send("shutdown")
        assert child.wait(300) == 0
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(300)
        for reader in readers:
            reader.join(300)
        for stream in (child.stdout, child.stderr):
            stream.close()
        parent.close()
    assert store.Store(str(own)).read(V1, SIZE).data == measured and sorted(os.listdir(own)) == ["calibration"]


# ── no bound is written down twice ───────────────────────────────────────────────────────────────────────────

NUMBERS = {
    "edubotics_robot/kit_state.py": {
        3.0: "HELD_S", 10.0: "AGAIN_S, BOARD_S", 1.0: "WATCH_S; a print of its own size", 1e-9: "ROUNDING", 0.0: "a gate's lower end", 200: "GONE_MAX",
        300: "of a log line", 16: "of a name", **dict.fromkeys((0, 1, 2, 3, 4, 5, 6, 8), "a size or a place")},
    "edubotics_proc/kit_calib.py": {1.0: "PATIENCE_S", 0.05: "POLL_S", 10.0: "OWN_S", 5.0: "ANSWER_S", 40.0: "ALL_S"}}


@pytest.mark.parametrize("name", NUMBERS)
def test_no_gate_of_the_calibration_is_written_down_here(name):
    """Every bound is the one the measurement was judged by, by its name; ``kit_calib``'s whole numbers are Windows'."""
    kinds = (int, float) if "kit_state" in name else (float,)
    found = {node.value for node in ast.walk(ast.parse((ENGINE / name).read_text("utf-8")))
             if isinstance(node, ast.Constant) and type(node.value) in kinds}
    assert found == set(NUMBERS[name]) & found and found, found - set(NUMBERS[name])
