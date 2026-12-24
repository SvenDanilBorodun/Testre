# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The judge of the escape matrix, on the answers Windows really gave (run 51503845431), and the fence that no row of the
matrix goes round it (``tools/sandbox_verdict.py``)."""

from __future__ import annotations

import ast
from pathlib import Path
import sys

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS / "tools"))
from sandbox_verdict import Hole, is_ok, judged  # noqa: E402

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
    "test_nothing_below_the_containers_own_key_is_open": "the same search, and the key is there",
    "test_what_counts_as_windows_own_gift": "a table",
    "test_what_a_student_process_can_tell_of_our_window": "a written residual: recorded, not judged",
    "test_measure_which_volumes_open": "recorded, not judged",
}


def _judges(function: ast.FunctionDef) -> bool:
    return any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("judged", "_refused")
               for node in ast.walk(function))


def test_no_row_of_the_matrix_goes_round_the_judge():
    """A new one says how it is known that its attempt took place, or it goes through ``judged`` or the stricter ``_refused``."""
    tree = ast.parse((TESTS / "test_sandbox_escape_matrix.py").read_text(encoding="utf-8"))
    rows = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")}
    assert {name for name, node in rows.items() if not _judges(node)} == set(PROVES_ITSELF)


def test_an_open_gap_expects_the_hole_itself_and_says_when_it_is_closed():
    """``strict``: the day the program is refused the row turns red. ``raises=Hole``: a broken probe is no gap „as expected"."""
    tree = ast.parse((TESTS / "test_sandbox_escape_matrix.py").read_text(encoding="utf-8"))
    marks = [mark for node in tree.body if isinstance(node, ast.FunctionDef) for mark in node.decorator_list
             if "xfail" in ast.unparse(mark)]
    assert marks and all({"strict=True", "raises=Hole"} <= {f"{k.arg}={ast.unparse(k.value)}" for k in mark.keywords}
                         for mark in marks if isinstance(mark, ast.Call)) and all(isinstance(mark, ast.Call) for mark in marks)
