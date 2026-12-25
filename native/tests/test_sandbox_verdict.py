# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The judge of the escape matrix, on the answers Windows really gave (run 51503845431), and the fence that no row of the
matrix goes round it (``tools/sandbox_verdict.py``)."""

from __future__ import annotations

import ast
from pathlib import Path
import re
import subprocess
import sys

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS / "tools"))
import sandbox_verdict  # noqa: E402
from sandbox_verdict import (  # noqa: E402
    Hole, Walk, as_far_as_they_came, is_ok, judged, lets_a_container_in, object_of, open_by_decision)

pytestmark = pytest.mark.depsfree
OK, DENIED, UNREACHABLE = ["ok", "created"], ["error", 5], ["error", 65]


@pytest.mark.parametrize("rows, refusals, wanted", [
    ({"T:": (OK, DENIED)}, [DENIED], "green"), ({"share": (OK, UNREACHABLE)}, [UNREACHABLE], "green"),
    ({"T:": (OK, OK)}, [DENIED], "red"), ({"a": (OK, DENIED), "T:": (OK, OK)}, [DENIED], "red"),
    ({"T:": (OK, OK), "a": (OK, ["error", 3])}, [DENIED], "red"),                    # a hole beside an attempt that met nothing
    ({"web": (OK, ["error", 1155])}, [DENIED], "skip"), ({"a": (OK, DENIED), "b": (OK, ["error", 2])}, [DENIED], "skip"),
    ({"hid": (DENIED, DENIED)}, [DENIED], "skip"), ({"hid": (DENIED, OK)}, [DENIED], "skip"), ({}, [DENIED], "skip")])
def test_a_row_is_green_for_one_reason_alone(rows, refusals, wanted):
    try:
        judged(rows, is_ok, refusals)
        got = "green"
    except Hole:
        got = "red"
    except pytest.skip.Exception as skipped:
        got = "skip"
        assert all(str(answer) in str(skipped) for outside, inside in rows.values() for answer in (outside, inside)
                   if answer not in (OK, DENIED)), "it says what it met"
    assert got == wanted


@pytest.mark.parametrize("rows, wanted", [
    ({"T: read": (OK, OK), "T: delete": (OK, OK)}, "green"), ({"T: read": (OK, OK), "T: delete": (OK, DENIED)}, "red"),
    ({"T: read": (OK, DENIED)}, "red"), ({"T: read": (OK, ["error", 2])}, "red"),
    ({"T: read": (OK, DENIED), "U: read": (DENIED, DENIED)}, "red"), ({"T: read": (DENIED, DENIED)}, "skip"),
    ({"T: read": (OK, OK), "U: read": (DENIED, OK)}, "skip"), ({}, "skip")])
def test_an_accepted_gap_is_green_only_while_it_is_wide_open(rows, wanted):
    """Green says that the program DOES get through. One answer that is anything else is red and names itself: the papers would
    say something that is no longer so."""
    try:
        open_by_decision(rows, is_ok)
        got = "green"
    except pytest.skip.Exception:
        got = "skip"
    except AssertionError as closed:
        got = "red"
        assert not isinstance(closed, Hole) and all(str(inside) in str(closed) for outside, inside in rows.values()
                                                    if outside == OK and inside != OK)
    assert got == wanted


@pytest.mark.parametrize("place, named", [
    ("D C:\\Users\\x|b", (1, "C:\\Users\\x|b")),
    ("K HKEY_LOCAL_MACHINE|SOFTWARE\\X", (4, "MACHINE\\SOFTWARE\\X")),
    ("K HKEY_CURRENT_USER|Software\\X|Y", (4, "CURRENT_USER\\Software\\X|Y"))])
def test_a_found_place_is_asked_for_its_list_by_its_own_name(place, named):
    """In run 51672058026 the first key ever found in the user's hive ended the search in a KeyError: its name was cut where the
    machine's ends."""
    assert object_of(place) == named


TREE = {"a": ["zu", "b", "weg"], "b": ["c", "ein\0name"], "c": ["d"], "d": []}


def _below(place: str) -> list:
    if "\0" in place:
        raise ValueError("embedded null character")
    if place in ("zu", "weg"):
        error = OSError(5 if place == "zu" else 2, "no")
        error.winerror = error.errno
        raise error
    return TREE[place]


def test_a_walk_says_what_it_could_not_look_into():
    """What may not be listed may hide something, and so may a name nobody can open. What went meanwhile hides nothing."""
    walk = Walk(["a"], _below, 60.0)
    assert (walk.found, walk.waiting) == (["a", "zu", "b", "weg", "c", "ein\0name", "d"], 0)
    assert walk.shut == {"zu": 5, "ein\0name": "embedded null character"} and walk.gone == ["weg"]
    assert "7 in 0 s" in str(walk) and "2 not to be listed" in str(walk)
    cut = Walk(["a"], _below, 0.0)
    assert (cut.found, cut.waiting) == ([], 1)


def test_a_walk_in_random_order_leaves_out_another_part_each_time():
    """The same seed the same way, and with time enough everything."""
    wide = {"": [str(number) for number in range(200)]}
    ways = [Walk([""], lambda place: wide.get(place, []), 60.0, seed=seed).found for seed in (1, 1, 2, None)]
    assert ways[0] == ways[1] != ways[2] and ways[3] == ["", *wide[""]] and {frozenset(way) for way in ways} == {frozenset(ways[3])}


@pytest.mark.parametrize("at_least, found", [(0, 10), (10, 10), (30, 30), (1000, 50)])
def test_a_slow_walk_goes_on_until_it_has_seen_enough(monkeypatch, at_least, found):
    """One of 55 runs had come a quarter as far as the others in the same time, with nothing wrong. So it goes on, five times
    as long at the most: a floor alone would have been a red by chance."""
    clock = [0.0]
    monkeypatch.setattr(sandbox_verdict.time, "monotonic", lambda: clock[0])

    def below(place: int) -> list:
        clock[0] += 1.0
        return [place + 1]
    walk = Walk([0], below, 10.0, at_least=at_least)
    assert (len(walk.found), walk.waiting, walk.took) == (found, 1, float(found))


@pytest.mark.parametrize("waiting, floor, wanted", [(0, 5, "green"), (3, 4, "skip"), (3, 5, "red")])
def test_a_search_that_was_cut_off_is_no_proof_and_too_short_a_one_is_red(waiting, floor, wanted):
    walk = Walk(["c"], _below, 60.0)
    walk.found, walk.waiting, walk.at_least = ["x"] * 4, waiting, floor
    try:
        as_far_as_they_came(keys=walk, folders=Walk(["d"], _below, 60.0, at_least=9))
        got = "green"
    except pytest.skip.Exception as skipped:
        got = "skip"
        assert "keys: 4 in" in str(skipped)
    except AssertionError as short:
        got = "red"
        assert "keys: 4 in" in str(short)
    assert got == wanted


@pytest.mark.parametrize("list_, wanted", [
    ("D:(A;;KA;;;SY)(A;;KA;;;{sid})", True), ("D:(A;;KA;;;AC)", True), ("D:(A;;KR;;;S-1-15-2-1)", True), ("", False),
    ("D:P(A;;KA;;;SY)(A;;KA;;;S-1-5-21-7)", False), ("D:(D;;KA;;;{sid})", False)])
def test_a_list_that_lets_a_container_in(list_, wanted):
    sid = "S-1-15-2-7-7"
    assert lets_a_container_in(list_.format(sid=sid), sid) is wanted


# Tests that are judged by their own words, each with the proof that its attempt took place, or with what it is instead.
PROVES_ITSELF = {
    "test_the_program_is_somebody_else": "the account's own token beside it",
    "test_a_student_process_cannot_reach_loopback": "the same port answers the account before and after, and counts who came",
    "test_a_student_process_cannot_reach_the_internet": "the same address answers the account before and after",
    "test_a_student_process_can_import_nothing_of_the_product": "the same search finds the robot's library and ctypes",
    "test_a_student_process_gets_no_hold_of_another_process": "the account gets the rights, and any answer but 5 is named",
    "test_a_student_process_cannot_leave_its_job": "the same start without the flag goes through",
    "test_a_global_name_lands_in_the_containers_own_folder": "it says where each object landed",
    "test_a_student_process_sends_nobody_to_the_network_for_it": "the port is seen to count a visitor",
    "test_there_is_no_other_place_a_program_can_leave_something": "the search finds its own folder and a key opened to it",
    "test_no_key_of_the_user_is_open_to_a_program": "the same search, over his whole hive",
    "test_nothing_windows_keeps_for_the_container_is_open": "the same search, and the keys are there",
    "test_windows_keeps_nothing_else_for_a_container": "Windows makes one, and the known places have to be among what is new",
    "test_windows_opens_nothing_anew_for_a_second_broker": "the lists are read, and they are the closed ones before",
    "test_making_the_container_anew_empties_its_registry": "no wall: the note is seen from outside at every step",
    "test_what_counts_as_windows_own_gift": "a table",
    "test_what_a_student_process_can_tell_of_our_window": "a written residual: recorded, not judged",
    "test_measure_which_volumes_open": "recorded, not judged",
}
# Rows that are green over a hole, each with the owner's decision. C6-04 signs each as a residual.
ACCEPTED = {"test_a_student_process_does_reach_a_drive_without_access_lists": "D-20261224-usb-stick-open-to-programs"}


def _rows() -> dict[str, ast.FunctionDef]:
    tree = ast.parse((TESTS / "test_sandbox_escape_matrix.py").read_text(encoding="utf-8"))
    return {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")}


def _calls(function: ast.FunctionDef, *names: str) -> bool:
    return any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in names
               for node in ast.walk(function))


def test_no_row_of_the_matrix_goes_round_the_judge():
    """A new one says how it is known that its attempt took place, or it goes through ``judged`` or the stricter ``_refused``."""
    unjudged = {name for name, row in _rows().items() if not _calls(row, "judged", "_refused")}
    assert unjudged == set(PROVES_ITSELF) | set(ACCEPTED)


def test_a_row_that_is_green_over_a_hole_names_the_decision():
    """Nobody may take it for a wall: its name says that the program gets through, its text who accepted that."""
    accepted = {name: row for name, row in _rows().items() if _calls(row, "open_by_decision")}
    assert set(accepted) == set(ACCEPTED)
    assert [name for name, row in accepted.items() if ACCEPTED[name] not in (ast.get_docstring(row) or "")] == []


def test_an_open_gap_expects_the_hole_itself_and_says_when_it_is_closed():
    """One the owner has not answered for. ``strict``: the day the program is refused the row turns red. ``raises=Hole``: a
    broken probe is no gap „as expected". There is none today."""
    marks = [mark for row in _rows().values() for mark in row.decorator_list if "xfail" in ast.unparse(mark)]
    assert [ast.unparse(mark) for mark in marks if not isinstance(mark, ast.Call) or not
            {"strict=True", "raises=Hole"} <= {f"{k.arg}={ast.unparse(k.value)}" for k in mark.keywords}] == []


UNHEARD = r"""import threading
import pytest
pytestmark = pytest.mark.depsfree
meant = pytest.mark.filterwarnings(r"ignore:Exception in thread broker\n:pytest.PytestUnhandledThreadExceptionWarning")

def dies(name):
    thread = threading.Thread(target=lambda: 1 / 0, name=name)
    thread.start()
    thread.join()

def test_unheard():
    dies("broker")

@meant
def test_meant():
    dies("broker")

@meant
def test_meant_but_another_one_died():
    dies("broker")
    dies("broker 2")
"""


def test_an_error_in_a_thread_is_the_tests(tmp_path):
    """Of the broker or of the rig: it ends the thread, and the test beside it would be green over what never took place. One
    that a test means is said there, for the thread it is about."""
    (tmp_path / "conftest.py").write_text(
        "import importlib.util\n"
        f"spec = importlib.util.spec_from_file_location('ours', {str(TESTS / 'conftest.py')!r})\n"
        "ours = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(ours)\n"
        "pytest_configure, pytest_collection_modifyitems = ours.pytest_configure, ours.pytest_collection_modifyitems\n",
        encoding="utf-8")
    (tmp_path / "test_sandbox_planted.py").write_text(UNHEARD, encoding="utf-8")
    ran = subprocess.run([sys.executable, "-m", "pytest", "-rA", "-p", "no:cacheprovider", "--rootdir", str(tmp_path),
                          str(tmp_path)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert {name: how for how, name in re.findall(r"^(PASSED|FAILED) \S+::(\w+)", ran.stdout, re.MULTILINE)} == {
        "test_unheard": "FAILED", "test_meant": "PASSED", "test_meant_but_another_one_died": "FAILED"}, ran.stdout + ran.stderr
