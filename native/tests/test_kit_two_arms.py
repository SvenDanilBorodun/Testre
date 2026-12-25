# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Two arms at one PC (spec C, C4-11; owner, D-20261224-notice-another-arm): a calibration is in force for the arm it was
measured with alone, the first one's is in force again when it is back, and what a student reads is true. The board's number comes
from the bridge (``test_arm_bridge_which_arm.py``, over spec B's board)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import random
import shutil
import sys
import time

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "native" / "engine"), str(REPO / "native" / "tests" / "tools"), str(REPO / "native" / "tests")]
import calibrations  # noqa: E402
from calibrations import A, B, C, SIZE, V1  # noqa: E402
from edubotics_proc import kit_calib  # noqa: E402
from edubotics_robot import kit_state  # noqa: E402
from edubotics_station import texts_de  # noqa: E402
from test_kit_admit import D, damage, half, lines, no_watch_goes_on, nobody_knows_the_arm, pc, rubbish, told, without  # noqa: E402,F401

pytestmark = pytest.mark.stack
ONE, TWO, THREE = "02000000000a", "02000000000b", "02000000000c"


@pytest.fixture
def store():
    from physical_ai_server.workflow.autocal import store as module

    return module


def test_another_arm_s_calibration_is_in_force_for_nobody_and_says_why(pc):
    pc.plug(ONE)
    pc.start(A)
    first = pc.measure(A)
    pc.plug(TWO)
    for sid in (A, B):
        for _ in range(2):
            word = pc.start(sid)
            assert (word["present"], word["code"], word["folder"], word["changed"]) == (False, "other_arm", None, True)
            assert pc.reads(sid) is None and told(pc, sid, word) == texts_de.CALIBRATION_DE["other_arm"]
    pc.plug(ONE)
    for sid in (B, A):
        word = pc.start(sid)
        assert (word["present"], word["folder"]) == (True, A) and pc.reads(sid) == first, "without a new check"


def test_each_arm_has_its_own_newest(pc):
    """Four measurements by two accounts, in turns; whoever starts has the last one of the arm that is there."""
    pc.start(A), pc.start(B)
    last = {}
    for sid, arm in ((A, ONE), (B, TWO), (B, ONE), (A, TWO), (A, ONE)):
        pc.plug(arm)
        pc.start(sid)
        last[arm] = pc.measure(sid) if sid == A else pc.skip(sid)
        for arm_now in (*last, *last):
            pc.plug(arm_now)
            for whoever in (A, B, C):
                word = pc.start(whoever)
                assert word["present"] and pc.reads(whoever) == last[arm_now], (sid, arm, arm_now, whoever)
                assert len(pc.lies_in(whoever)) == 1


def test_an_arm_check_with_the_second_arm_overwrites_nothing_of_the_first(pc, store):
    """The cable is moved in the middle of a lesson, and the student does what the page says; the first arm's own lay in the
    place. Then the same with a skip."""
    pc.plug(ONE)
    pc.start(A)
    first = pc.measure(A)
    for measure in (pc.measure, pc.skip):
        pc.plug(ONE)
        assert pc.start(A)["present"] and pc.reads(A) == first
        pc.plug(TWO)
        assert pc.reads(A) is None and pc.store(A).read_baseline(V1, SIZE).status == "other_arm"
        second = measure(A)
        assert pc.reads(A) == second
        pc.plug(ONE)
        assert pc.reads(A) is None, "until the next start"
        word = pc.start(A)
        assert (word["folder"], word["code"]) == (A, "own") and pc.reads(A) == first
        pc.plug(TWO)
        pc.start(A)
        assert pc.reads(A) == second


def test_a_skip_with_the_first_arm_s_skip_in_the_place(pc):
    pc.plug(ONE)
    pc.start(A)
    first = pc.skip(A)
    pc.plug(TWO)
    second = pc.measure(A)
    assert pc.reads(A) == second and set(pc.lies_in(A)) == {"arm_check"}
    pc.plug(ONE)
    pc.start(A)
    assert pc.reads(A) == first


def test_a_board_nobody_has_heard_yet_claims_nothing(pc):
    """The number comes later than the choice. The newest of all was taken, as before; then it is another arm's, or it is not."""
    pc.plug(ONE)
    pc.start(A)
    pc.measure(A)
    pc.plug(TWO)
    pc.start(B)
    second = pc.measure(B)
    pc.plug(None)
    account = kit_state.Account(pc.folder(A), V1)
    assert account.choose()["folder"] == B and pc.reads(A) == second
    pc.plug(TWO)
    assert account.word()["code"] == "adopted" and pc.reads(A) == second
    pc.plug(ONE)
    word = account.word()
    assert (word["code"], word["present"], word["folder"], word["changed"]) == ("arm_changed", False, None, True)
    assert pc.reads(A) is None and told(pc, A, word) == texts_de.CALIBRATION_DE["arm_changed"]
    assert pc.start(A)["code"] == "own", "and what it had measured with this one was not lost"


def test_a_cable_that_is_moved_is_said_at_once_and_a_way_back_too(pc, monkeypatch, store):
    monkeypatch.setattr(kit_state, "WATCH_S", 0.01)
    monkeypatch.setenv("EDUBOTICS_CALIB_DIR", str(pc.folder(A)))
    monkeypatch.setenv("EDUBOTICS_ROBOT_TYPE", V1)

    class Bridge:
        def tell_the_board_to(self, told):
            self.told = told

        def wait_for_the_board(self, seconds):
            self.told(ONE)
    pc.plug(ONE)
    pc.start(A)
    first, control, bridge = pc.measure(A), calibrations.Control(), Bridge()

    def heard(count: int) -> dict:
        end = time.monotonic() + 30
        while len(control.sent) < count:
            assert time.monotonic() < end, control.sent
            time.sleep(0.005)
        return control.sent[-1]
    kit_state.admit_arm_check(control, bridge)
    assert heard(1)["code"] == "own"
    bridge.told(TWO)
    assert (heard(2)["code"], pc.reads(A)) == ("arm_changed", None)
    bridge.told(ONE)
    assert (heard(3)["code"], pc.reads(A)) == ("own", first), "nothing had been moved"
    bridge.told(TWO)
    heard(4)
    second = pc.measure(A)
    assert (heard(5)["code"], pc.reads(A)) == ("own", second)


def test_an_arm_that_comes_back_after_the_other_was_measured_asks_for_a_new_start(pc):
    """What lies in the place is the second arm's now, and the first one's is kept for a start: no word of a full disk."""
    pc.plug(ONE)
    pc.start(A)
    first = pc.measure(A)
    account = kit_state.Account(pc.folder(A), V1)
    assert account.choose()["code"] == "own"

    def now() -> dict:
        account._lies = {"arm_check": account._store.read(V1).data, "camera_only": account._store.read_camera_only(V1).data}
        return account.word()
    pc.plug(TWO)
    pc.measure(A)
    assert now()["code"] == "own"
    pc.plug(ONE)
    assert (now()["code"], pc.reads(A)) == ("arm_changed", None)
    assert (pc.start(A)["code"], pc.reads(A)) == ("own", first)


def studio_says(pc, sid: str) -> str:
    """What the mat check of the node finds, so what Roboter Studio says why it asks for an arm check."""
    return pc.store(sid).read_baseline(V1, SIZE).status


def test_roboter_studio_says_why_it_asks_for_an_arm_check(pc, monkeypatch):
    """FAILS FIRST (C4-11b): after a start with an arm nobody had measured it said „noch nicht eingemessen“, and only the System
    page knew why."""
    pc.plug(ONE)
    assert (pc.start(A)["code"], studio_says(pc, A)) == ("none", "none")
    pc.measure(A)
    assert studio_says(pc, A) == "ok"
    pc.plug(TWO)
    assert (pc.start(B)["code"], studio_says(pc, B)) == ("other_arm", "new_arm")
    pc.plug(ONE)
    assert studio_says(pc, B) == "other_arm", "at once: a new start has it"
    assert (pc.start(B)["code"], studio_says(pc, B)) == ("adopted", "ok")
    with without(pc, monkeypatch, A):
        assert (pc.start(C)["code"], studio_says(pc, C)) == ("behind", "not_taken")
    with without(pc, monkeypatch, C):
        assert (pc.start(C)["code"], studio_says(pc, C)) == ("shut", "not_taken")
    pc.measure(C)
    account = kit_state.Account(pc.folder(C), V1)
    assert account.choose()["code"] == "own" and studio_says(pc, C) == "ok"
    pc.plug(THREE)
    account = kit_state.Account(pc.folder(B), V1)
    assert account.choose()["code"] == "other_arm"
    pc.plug(ONE)
    assert account.word()["code"] == "arm_changed" and studio_says(pc, B) == "other_arm", "and still when the station was told"


def test_an_exchange_is_said_also_where_the_environment_began_with_nothing(pc):
    pc.plug(ONE)
    account = kit_state.Account(pc.folder(A), V1)
    assert account.choose()["code"] == "none"
    pc.measure(A)
    account._lies = {"arm_check": account._store.read(V1).data}
    assert account.word()["code"] == "own"
    pc.plug(TWO)
    account._lies = {"arm_check": account._store.read(V1).data}
    assert account.word()["code"] == "arm_changed"


def test_two_arms_in_turn_and_nothing_is_called_gone(pc):
    """FAILS FIRST (checker's a1): what was in force last was the other arm's, and it was compared with this one's."""
    pc.plug(ONE)
    pc.start(A)
    first = pc.measure(A)
    pc.plug(TWO)
    pc.start(A)
    pc.measure(A)
    pc.start(A)
    pc.measure(A)
    for _ in range(2):
        pc.plug(ONE)
        word = pc.start(A)
        assert (word["code"], word["proven"], pc.reads(A)) == ("own", True, first)
        pc.plug(TWO)
        assert pc.start(A)["code"] == "own"


def test_one_without_a_number_does_not_count_once_the_board_has_one(pc):
    """Nobody can say which arm it was. A board that says none compares nothing: that it could not be asked decides nothing."""
    pc.start(A)
    old = pc.measure(A)
    pc.plug(ONE)
    assert pc.start(A)["code"] == "other_arm" and pc.reads(A) is None
    new = pc.measure(A)
    pc.plug(None)
    assert pc.start(A)["present"] and pc.reads(A) == new and new != old


def test_the_image_of_a_pc_has_the_first_pc_s_calibration(pc, tmp_path):
    """One PC is set up and calibrated, and its disk is copied to twenty others: every record there is of the first one's arm."""
    pc.plug(ONE)
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    copy = shutil.copytree(pc.root, tmp_path / "image")
    shutil.rmtree(pc.root / "calib")
    pc.disk.account = kit_calib.ADMINISTRATORS
    kit_calib.apply_installer_acl(pc.root)
    shutil.copytree(copy / "calib", pc.root / "calib", dirs_exist_ok=True)
    for sid in (A, B, C):
        pc.disk.account = sid
        pc.plug(TWO)
        assert pc.start(sid)["code"] == "other_arm" and pc.reads(sid) is None


@pytest.mark.parametrize("how", [damage, half, rubbish])
def test_a_damaged_newest_of_one_arm_says_nothing_about_the_other(pc, how):
    """What it had been, and with which arm, the lists know."""
    pc.plug(TWO)
    pc.start(A)
    other = pc.measure(A)
    pc.plug(ONE)
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    pc.measure(B)
    pc.start(C)
    how(pc, B)
    word = pc.start(D)                                       # C had taken it, and has a copy
    assert (word["code"], word["folder"]) == ("unfit", B) and pc.reads(D) is None
    pc.plug(TWO)
    for sid in (C, A, D):
        assert pc.start(sid)["present"] and pc.reads(sid) == other


def test_a_door_that_is_shut_hides_only_its_own_arm_s(pc, monkeypatch):
    """B's folder has the newest of the second arm, which C had taken; A measured the first one."""
    pc.plug(ONE)
    pc.start(A)
    first = pc.measure(A)
    pc.plug(TWO)
    pc.start(B)
    second = pc.measure(B)
    pc.start(C)
    pc.plug(ONE)
    pc.start(C)
    with without(pc, monkeypatch, B):
        for sid in (A, C, D):
            assert pc.start(sid)["present"] and pc.reads(sid) == first
        pc.plug(TWO)
        for sid in (A, C, D):
            word = pc.start(sid)
            assert (word["code"], word["folder"]) == ("behind", B) and pc.reads(sid) is None
    assert pc.start(D)["present"] and pc.reads(D) == second


def test_behind_a_shut_door_the_last_of_this_arm_is_asked_for(pc, monkeypatch):
    """B had measured both arms, the second one last; C's list knows of the two, and has the second one's in force."""
    pc.start(A)
    for arm in (ONE, TWO):
        pc.plug(arm)
        pc.start(B)
        pc.measure(B)
    pc.start(C)
    with without(pc, monkeypatch, B):
        for arm in (ONE, TWO):
            pc.plug(arm)
            word = pc.start(A)
            assert (word["code"], word["folder"]) == ("behind", B), arm
        pc.plug(THREE)
        assert pc.start(A)["code"] in ("other_arm", "none") and pc.reads(A) is None


def test_an_arm_that_is_heard_later_and_is_the_one_a_list_named(pc, monkeypatch):
    """Nobody knew the arm at the start; the newest lies behind a shut door, and it is this arm's."""
    pc.plug(TWO)
    pc.start(B)
    pc.measure(B)
    pc.start(C)
    pc.file(C, "arm_check.json").unlink()
    pc.plug(None)
    with without(pc, monkeypatch, B):
        account = kit_state.Account(pc.folder(A), V1)
        assert account.choose()["code"] == "behind"
        pc.plug(TWO)
        assert account.word()["code"] == "behind", "it is this arm's, and it cannot be read"
        pc.plug(ONE)
        assert account.word()["code"] == "arm_changed"


def test_our_own_folder_shut_and_another_arm_at_the_cable(pc, monkeypatch):
    """Nothing can be chosen, and what lies there is not this arm's. It is judged all the same: its arm may come back."""
    pc.plug(ONE)
    pc.start(A)
    first = pc.measure(A)
    pc.plug(TWO)
    with without(pc, monkeypatch, A):
        account = kit_state.Account(pc.folder(A), V1)
        word = account.choose()
        assert (word["present"], word["code"]) == (False, "shut") and pc.reads(A) is None
        pc.plug(ONE)
        assert pc.reads(A) == first


def test_what_lies_there_holds_although_somebody_measured_another_arm_since(pc, monkeypatch):
    """Our own folder cannot be read. B had seen what lies in it, and what B measured then is another arm's: not a newer one."""
    pc.plug(ONE)
    pc.start(A)
    first = pc.measure(A)
    pc.plug(TWO)
    pc.start(B)
    pc.measure(B)
    pc.plug(ONE)
    with without(pc, monkeypatch, A):
        word = pc.start(A)
        assert (word["present"], word["code"]) == (True, "kept") and pc.reads(A) == first


def test_where_nobody_ever_measured_no_arm_was_changed(pc):
    account = kit_state.Account(pc.folder(A), V1)
    assert account.choose()["code"] == "none"
    pc.plug(ONE)
    assert account.word()["code"] == "none"


def test_what_is_kept_for_an_arm_and_rots_meanwhile_is_still_its_newest(pc):
    pc.plug(ONE)
    pc.start(A)
    pc.measure(A)
    pc.start(B)
    pc.measure(B)
    pc.start(B)
    pc.plug(TWO)
    pc.measure(B)                                            # over the first arm's own, which gets a name of its own
    (kept,) = [name for name in os.listdir(pc.file(B, "x").parent) if ".arm-" in name]
    pc.file(B, kept).write_text(pc.file(B, kept).read_text("utf-8")[:1500])
    pc.plug(ONE)
    word = pc.start(A)
    assert (word["code"], word["folder"]) == ("unfit", B) and pc.reads(A) is None, "A's older one does not come back"
    pc.plug(TWO)
    pc.start(B)                                              # its list has the second arm's newest now, and the first one's still
    pc.plug(ONE)
    word = pc.start(A)
    assert (word["code"], word["folder"]) == ("unfit", B) and pc.reads(A) is None


@pytest.mark.parametrize("seed", range(8))
def test_whatever_rots_or_is_deleted_no_older_one_of_an_arm_passes_for_the_newest(pc, seed):
    """Three accounts, three arms, any order; files that rot and folders that are deleted. The newest of the arm at the cable, or, where
    that is ruined, none for as long as one list knows of it, and else an older one that is not called the newest."""
    dice, made, gone, seen = random.Random(1000 + seed), {}, [], set()   # made: {arm: [{sid, record, ruin, knows}]}, the newest last
    at, sids = None, (A, B, C)

    def lies(one) -> str:
        """``whole``, ``ruined`` or ``""``: it was put aside by its own account, or taken away."""
        for path in [*pc.file(one["sid"], "x").parent.glob("*.json")]:
            if path.name in kit_calib.RECORDS.values() or kit_calib.KEPT.fullmatch(path.name):
                if _document(path) == one["record"] or one["ruin"] == (path.name, path.read_bytes()):
                    return "ruined" if one["ruin"] else "whole"
        return ""
    for _ in range(170):
        what = dice.choice(("start", "start", "start", "plug", "measure", "skip", "clock", "rot", "delete"))
        if what == "plug":
            pc.plug(dice.choice((ONE, TWO, THREE)))
        elif what == "clock":
            pc.now, at = pc.now.replace(year=dice.randrange(2005, 2045)), None
        elif what == "delete" and dice.random() < 0.5:
            sid, at = dice.choice(sids), None
            shutil.rmtree(pc.root / "calib" / sid, ignore_errors=True)
            for one in [*sum(made.values(), []), *gone]:
                one["knows"].discard(sid)
        elif what == "rot" and any(made.values()) and dice.random() < 0.6:
            one, at = dice.choice([of_it[-1] for of_it in made.values() if of_it]), None
            for path in [*pc.file(one["sid"], "x").parent.glob("*.json")]:
                if _document(path) == one["record"] and not one["ruin"]:
                    path.write_bytes(dice.choice((b"", b"{", path.read_bytes()[:500])))
                    one["ruin"] = (path.name, path.read_bytes())
        elif what == "start" or at is None:
            if (arm := store_board()) is None:
                continue
            at, newest = dice.choice(sids), (made.get(arm) or [None])[-1]
            word, reads = pc.start(at), pc.reads(at)
            if newest is None or not newest["ruin"]:
                # A list still calls one the newest that is gone, and there is a ruin where it lay: that may be it, and then a copy
                # of it holds, or none.
                may_be = [one["record"] for one in gone if one["record"]["board"] == arm and one["knows"] and any(
                    one["sid"] == other["sid"] and other["ruin"] for other in sum(made.values(), []))]
                assert reads == (newest and newest["record"]) or may_be and reads in (None, *may_be), (seed, word)
            elif reads != newest["record"]:                  # else we hold a copy of it
                # An older one only where no list calls the newest that, or where nobody can tell the two apart; and it is said.
                assert reads is None or word["unread"] and not (newest["knows"] and word["proven"]), (seed, word, newest["knows"])
                seen.add("none" if reads is None else "older")
            heard = [one for one in [*made.get(arm, []), *gone] if one["record"]["board"] == arm and (
                reads == one["record"] or (word["folder"], word["created_utc"]) == (one["sid"], one["record"]["created_utc"]))]
            for one in [*made.get(arm, []), *gone]:          # its list calls one of an arm the newest, or none
                if one["record"]["board"] == arm:
                    (one["knows"].add if one in heard else one["knows"].discard)(at)
        elif what in ("measure", "skip"):
            record = getattr(pc, what)(at)
            made.setdefault(record["board"], []).append({"sid": at, "record": record, "ruin": None, "knows": set()})
            assert pc.reads(at) == record
        gone += [one for one in sum(made.values(), []) if not lies(one)]
        made = {arm: [one for one in of_it if lies(one)] for arm, of_it in made.items()}
    assert seed > 1 or seen, "nothing of it ever happened"


def _document(path) -> object:
    try:
        return json.loads(path.read_text("utf-8"))
    except ValueError:
        return None


def store_board():
    from physical_ai_server.workflow.autocal import store

    return store.board()


@pytest.mark.parametrize("measures", [False, True], ids=["nobody had measured it", "it was measured"])
def test_a_start_with_another_arm_does_not_forget_which_was_the_newest_of_this_one(pc, measures):
    """FAILS FIRST (C4-11b): the last start of A was with another arm, and its list called nothing the newest of the first one any
    more. That one is ruined since, and C's older one came into force."""
    pc.plug(ONE)
    pc.start(C)
    pc.measure(C)
    pc.start(A)
    pc.measure(A)
    pc.start(A)
    pc.plug(TWO)
    assert pc.start(A)["code"] == "other_arm"
    if measures:                                             # the first arm's gets a name of its own, and rots there
        pc.measure(A)
        assert pc.start(A)["code"] == "own"
    (lies,) = [name for name in os.listdir(pc.file(A, "x").parent) if name.startswith("arm_check") and (".arm-" in name) is measures]
    pc.file(A, lies).write_text("{")
    pc.plug(ONE)
    for sid in (C, B, A):
        word = pc.start(sid)
        assert (word["code"], word["folder"]) == ("unfit", A) and pc.reads(sid) is None, sid
    newest = pc.measure(C)
    for sid in (B, A, C):
        word = pc.start(sid)
        assert (word["folder"], word["proven"], pc.reads(sid)) == (C, True, newest), "and a new arm check ends it for everybody"


def test_a_list_has_a_word_for_each_arm_and_for_no_more_than_it_has_room(pc):
    """A school with many arms at one PC: a list that got too long would be no list at all (``kit_calib.FILE_MAX``)."""
    def others() -> list:
        return [its["board"] for its in json.loads(pc.file(A, "seen.json").read_text("utf-8"))["others"]]
    arms = [f"0200000001{number:02x}" for number in range(kit_calib.OTHERS_MAX + 4)]
    for arm in arms:
        pc.plug(arm)
        pc.start(A)
        pc.measure(A)
        pc.start(A)
        assert arm not in others()
    assert others() == arms[3:-1], "those that were there last"
    pc.plug(arms[5])
    assert pc.start(A)["code"] == "own" and others() == [*arms[3:5], *arms[6:]], "one that is back has the last start's word"
    pc.plug(arms[-1])
    pc.start(A)
    assert others()[-1] == arms[5]


OLD, NEW, LATE, OF_TWO = (letter * 64 for letter in "abcd")


def a_list(**changes) -> kit_calib.List:
    """The first arm's newest was ``NEW``, which that start knew to be newer than ``OLD``; ``LATE`` came after. The last start was
    with the second arm. As the file has it."""
    its = {"board": ONE, "fingerprint": NEW, "folder": B, "code": "adopted", "over": [0]} | changes
    return kit_calib._list(json.dumps({
        "v": 1, "seen": [OLD, NEW, LATE, OF_TWO], "holds": {"fingerprint": OF_TWO, "folder": A}, "code": "own", "others": [its],
        "dates": {mark: ["2026-12-24T10:00:00Z", A, board] for mark, board in ((OLD, ONE), (NEW, ONE), (LATE, ONE), (OF_TWO, TWO))},
    }).encode())


def test_what_was_put_away_of_an_arm_cannot_be_what_lies_there_now():
    """``OLD`` had to make room for ``NEW``. What came later, or of another arm, or that nobody saw, may lie there."""
    assert [a_list().leaves_open(mark) for mark in (OLD, NEW, LATE, OF_TWO, "e" * 64)] == [False, True, True, True, True]


@pytest.mark.parametrize("wrong", [{"over": [4]}, {"over": [-1]}, {"over": [True]}, {"over": "0"}, {"over": [0.0]}, {"code": 7}, {"code": None},
                                   {"board": None}, {"fingerprint": "x"}, {"folder": "../x"}, {"more": 1}])
def test_a_word_for_an_arm_that_makes_no_sense_is_none(wrong):
    """Any program may write that file; what is read of it has to be of the kind the choice counts with."""
    assert a_list().of_arm(ONE)["fingerprint"] == NEW and a_list(**wrong).others == ()


def test_an_arm_nobody_knows_yet_gets_no_second_word_for_the_same(pc):
    """The board had not said its number: the newest of all is taken, the first arm's, of which the list had an older word."""
    pc.plug(ONE)
    pc.start(A)
    first = pc.measure(A)
    pc.start(A)
    pc.plug(TWO)
    pc.start(A)
    pc.plug(ONE)
    pc.start(B)
    newest = pc.measure(B)
    pc.start(B)
    pc.plug(None)
    assert pc.start(A)["folder"] == B and pc.reads(A) == newest != first
    pc.plug(TWO)
    pc.start(A)
    others = json.loads(pc.file(A, "seen.json").read_text("utf-8"))["others"]
    assert [(its["board"], its["fingerprint"]) for its in others] == [(ONE, kit_calib.fingerprint(newest))]


def test_an_older_one_of_this_arm_is_called_that_also_after_another_arm(pc):
    """FAILS FIRST (KNOWN-ISSUES (10)): B's was this arm's newest and in force here. Then the other arm was there, and B's folder was
    deleted: C's holds again, and that is said for as long as it does."""
    pc.plug(ONE)
    pc.start(C)
    first = pc.measure(C)
    pc.start(B)
    pc.measure(B)
    assert pc.start(A)["code"] == "adopted"
    pc.plug(TWO)
    pc.start(A)
    pc.measure(A)
    pc.start(A)
    shutil.rmtree(pc.root / "calib" / B)
    pc.plug(ONE)
    for _ in range(2):
        word = pc.start(A)
        assert (word["code"], pc.reads(A)) == ("older", first)
    pc.plug(TWO)
    assert pc.start(A)["code"] == "own"
    pc.plug(ONE)
    assert pc.start(A)["code"] == "older"


def test_what_came_after_the_newest_of_an_arm_had_been_written_down_is_not_called_older(pc):
    """A's was the first arm's newest. C had seen nothing of it, measured later, and A met C's at a start with the second arm:
    that A's had won over it nobody has said. A's is ruined."""
    pc.plug(ONE)
    pc.start(C)
    pc.start(A)
    pc.measure(A)
    pc.start(A)
    later = pc.measure(C)
    pc.plug(TWO)
    pc.start(A)
    pc.file(A, "arm_check.json").write_text("{")
    pc.plug(ONE)
    word = pc.start(B)
    assert (word["folder"], word["proven"], pc.reads(B)) == (C, False, later), "it can be used, and nobody calls it the newest"


def test_both_halves_name_what_is_kept_alike(store):
    for kind, name in kit_calib.RECORDS.items():
        kept = os.path.basename(store.kept_name(f"/somewhere/{name}", b"{}"))
        assert kit_calib.KEPT.fullmatch(kept)[1] == kind and not kit_calib.UNPLACED.fullmatch(kept)


@pytest.mark.parametrize("number", ["", "02:00:00:00:00:0a", 7, ["02000000000a"], "02000000000A"])
def test_a_number_no_board_has_is_no_product_s(pc, number):
    pc.start(B)
    pc.store(B).write({**calibrations.an_arm_check(pc.utc()), "board": number})
    assert pc.start(C)["code"] == "unfit"


@pytest.mark.parametrize("seed", range(6))
def test_whatever_is_plugged_in_the_last_of_that_arm_holds(pc, seed):
    """Three accounts, two arms, any order; a cable that is moved between starts and in the middle of a session."""
    dice, last, at, chosen, seen = random.Random(seed), {}, None, None, 0
    for _ in range(150):
        what = dice.choice(("start", "start", "plug", "measure", "skip", "clock"))
        if what == "plug":
            pc.plug(dice.choice((ONE, TWO)))
        elif what == "clock":
            pc.now, at = pc.now.replace(year=dice.randrange(2005, 2045)), None       # two of one session go by its clock
        elif what == "start" or at is None:
            from physical_ai_server.workflow.autocal import store

            if store.board() is None:
                continue
            at, chosen = dice.choice((A, B, C)), store.board()
            word = pc.start(at)
            assert pc.reads(at) == last.get(chosen), (word, seed)
            assert word["code"] in (("none", "other_arm") if chosen not in last else ("own", "adopted", "replaced")), (
                word["code"], "nothing is ever deleted here, so none is an older one that holds again")
            seen += word["code"] == "other_arm"
        else:
            record = getattr(pc, what)(at)
            last[record["board"]] = record
            assert pc.reads(at) == record
    assert len(last) == 2 and len(json.loads(pc.file(at or A, "seen.json").read_text("utf-8"))["seen"]) > 5
