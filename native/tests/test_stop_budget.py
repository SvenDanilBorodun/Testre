# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The four budgets of a stop, one inside the next (spec C, C4-08a; Appendix 4 B1.3; Appendix 1 R13).

The node waits for a recording's end; the tier is killed only after that; the station's whole stop holds a tier that uses
its time up and every child that hangs; and whoever waits for a station whose host is gone waits longer than that. C5-04
adds the glide to the rest pose to the tier's.
"""

from __future__ import annotations

import ast
from pathlib import Path
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "engine"))
from edubotics_station import __main__ as station, supervisor, system_api  # noqa: E402

pytestmark = pytest.mark.stack
NODE = REPO / "physical_ai_tools" / "physical_ai_server" / "physical_ai_server"


def test_the_four_budgets_lie_inside_each_other():
    assert (supervisor.SHUTDOWN_FINALIZE_WAIT_S < supervisor.ROBOT_TIER_STOP_BUDGET_S < supervisor.STATION_STOP_BUDGET_S
            < supervisor.STATION_PARENT_GONE_BUDGET_S)
    assert (supervisor.ROBOT_TIER_STOP_BUDGET_S, supervisor.STATION_STOP_BUDGET_S,
            supervisor.STATION_PARENT_GONE_BUDGET_S) == (40.0, 120.0, 130.0)


def test_the_node_s_budget_is_the_node_s_own():
    """Imported, never copied: the constant the node itself waits with."""
    source = (NODE / "data_processing" / "recording_shutdown.py").read_text("utf-8")
    (value,) = [ast.literal_eval(node.value) for node in ast.parse(source).body if isinstance(node, ast.Assign)
                and ast.unparse(node.targets[0]) == "SHUTDOWN_FINALIZE_WAIT_S"]
    assert supervisor.SHUTDOWN_FINALIZE_WAIT_S == value
    own = ast.parse(Path(supervisor.__file__).read_text("utf-8"))
    (assigned,) = [node.value for node in own.body if isinstance(node, ast.Assign)
                   and ast.unparse(node.targets[0]) == "SHUTDOWN_FINALIZE_WAIT_S"]
    assert not isinstance(assigned, ast.Constant)


def test_a_stop_in_which_everything_hangs_fits_into_the_station_s():
    """The tier, then its arm link, then the capture process, each killed at the end of its time and gone only at the end
    of the wait for that. ``test_supervisor.py`` walks every state the station can be left in."""
    longest = (supervisor.ROBOT_TIER_STOP_BUDGET_S + supervisor.ARM_LINK_END_S + supervisor.CAPTURE_END_S
               + 3 * supervisor.KILL_WAIT_S)
    assert longest <= supervisor.STATION_STOP_BUDGET_S
    assert system_api.STOP_ANSWER_S >= longest, "the page's click is answered by what happened"


def test_the_bounds_of_a_single_child():
    """An arm link was gone 0.1 s after its client on GitHub's Windows machine, a killed process at once; a slow PC, a scanner
    and a driver that holds a killed process get many times that."""
    assert (supervisor.ARM_LINK_END_S, supervisor.CAPTURE_END_S, supervisor.KILL_WAIT_S) == (5.0, 5.0, 10.0)


def test_a_logoff_has_its_own():
    """Windows gives an app that says why it holds a logoff five seconds and more (the host's C4-12 half); the station has
    to be gone in six."""
    assert supervisor.SESSION_END_BUDGET_S + station.LAST_LINES_S + 1.0 <= 6.0, "a second for the ends of the processes"


def test_a_question_of_the_page_outlasts_what_it_asks_for():
    assert system_api.START_ANSWER_S >= (supervisor.LOOK_S + supervisor.PREPARE_S + supervisor.READY_S)
    assert system_api.CAPTURE_ANSWER_S > supervisor.CAPTURE_ANSWER_S
