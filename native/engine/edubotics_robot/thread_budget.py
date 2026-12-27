# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How long each callback of the robot tier may hold one of the node's eight workers, and which of them can at once (spec C,
C4-09; SPEC-B §8.5). ``test_heartbeat_budget.py`` holds it to the node and runs it.

The board stops the arm 1.0 s after the last heartbeat, and a heartbeat needs a free worker. None is kept for it: one that
flowed while every other worker is stuck would prove nothing. So this is the promise that a free one is there: no scenario
takes more than ``MAY_BLOCK``. A group that is new, or a callback that waits longer than it says here, changes this table
first.

A mutually exclusive group holds one worker, whatever waits in it. A reentrant one holds one for each call: those of
``SCENARIOS`` count them. A page has one question open that can take long, so two pages are two workers, whatever they ask."""

from __future__ import annotations

from typing import NamedTuple

WORKERS, MAY_BLOCK = 8, 6
EXCLUSIVE, REENTRANT = "MutuallyExclusiveCallbackGroup", "ReentrantCallbackGroup"


class Group(NamedTuple):
    kind: str
    worst_block_s: float
    why: str


# The torque service, asked by the node: 2.0 s for it to be there, 3.0 s for its answer.
_TORQUE_S = 5.0
# The bridge's own torque-on: 1.5 s for whatever goes before it (one that is on its way, readings, the word to the station),
# the request, 0.1 s to see what a lost answer did.
_POWER_S = 3.6

GROUPS = {
    # the node's own (the lane snapshot's names; ``own:`` is a group for one timer alone)
    "default": Group(EXCLUSIVE, 11.0, "the end of a hand recording: 6.0 s for a jog to let go of the arm, then the torque; a "
                                      "program's start waits for the torque and 1.0 s for the rail"),
    "_record_cb_group": Group(EXCLUSIVE, 30.0, "a recording's first tick asks Hugging Face twice for 15.0 s; a discard is 1.0 s"),
    "_preempt_cb_group": Group(REENTRANT, 11.0, "the end of the hand guiding: 6.0 s for a jog to let go, then the torque"),
    "_hf_cb_group": Group(REENTRANT, 8.0, "who the token belongs to, asked of Hugging Face"),
    "_hf_state_group": Group(EXCLUSIVE, 0.5, "the token's lock"),
    "_hf_worker_cb_group": Group(EXCLUSIVE, 0.1, "the Hugging Face helper is started or ended; nobody waits for it"),
    "_cloud_state_group": Group(EXCLUSIVE, 0.0, "a dictionary goes out"),
    "_heartbeat_cb_group": Group(EXCLUSIVE, 0.0, "an empty message goes out"),
    "_collision_cb_group": Group(EXCLUSIVE, 0.0, "the leader's collision stop, which the V1 does not have"),
    "_service_group": Group(EXCLUSIVE, 1.0, "Daten reads a dataset's files; what takes longer has a thread of its own"),
    "_timer_group": Group(EXCLUSIVE, 0.1, "the state of Daten"),
    "own:_manual_idle_watchdog_cb": Group(EXCLUSIVE, _TORQUE_S, "a limp arm nobody guides any more gets its torque"),
    "own:_reinit_retry_cb": Group(EXCLUSIVE, 1.0, "the robot's profile is loaded anew"),
    "own:_home_glide_state_tick": Group(EXCLUSIVE, 0.5, "the way home is judged at the camera tower: Python that computes"),
    "own:_publish_calibration_state": Group(EXCLUSIVE, 0.1, "a file is read"),
    "own:_idle_status_tick": Group(EXCLUSIVE, 0.1, "the disk's free space is asked"),
    "own:_signal_status_tick": Group(EXCLUSIVE, 0.0, "a dictionary goes out"),
    # the arm bridge's: a request to the arm link is answered or given up after 2.0 s (``link_iface.REQUEST_S``)
    "bridge:hb": Group(EXCLUSIVE, 0.0, "a heartbeat is handed over, never waited for"),
    "bridge:rail": Group(EXCLUSIVE, 4.5, "a request, and before it the turn of whoever has the rail: a torque-on reads the arm in it, "
                                         "0.5 s, and asks"),
    "bridge:svc": Group(REENTRANT, _POWER_S + 8.35,
                        "the way home: the torque, 0.5 s for a reading, 2.25 s in which the "
                        "servos pull a joint into its window, 0.5 s for the reading after it, 0.6 s of judging, the rail and its "
                        "request"),
    "bridge:tick": Group(EXCLUSIVE, _POWER_S + 6.5,
                         "the board's mode as the rail's, once the question what it found on its servos, then one try to put "
                         "the arm under power"),
}

# Who can block at once, by what the arm is doing: the node lets one of recording, program, hand and cloud run at a time.
SCENARIOS = {
    "the start, with the arm still refusing its power": {
        "bridge:tick": 1, "bridge:svc": 1, "own:_reinit_retry_cb": 1, "_hf_state_group": 1, "_hf_cb_group": 2},
    "a program starts": {"default": 1, "bridge:svc": 1, "_hf_cb_group": 2},
    "a recording": {"_record_cb_group": 1, "default": 1, "bridge:rail": 1, "_hf_cb_group": 2},
    "by hand": {"default": 1, "_preempt_cb_group": 2, "bridge:rail": 1, "bridge:svc": 1, "_hf_cb_group": 1},
    "by hand, and everybody went away": {"own:_manual_idle_watchdog_cb": 1, "bridge:svc": 1, "_hf_cb_group": 2},
    "a cloud run ends": {"default": 1, "bridge:rail": 1, "bridge:tick": 1, "_hf_cb_group": 2},
    "nobody moves the arm": {"own:_home_glide_state_tick": 1, "_service_group": 1, "_hf_state_group": 1, "bridge:svc": 1,
                             "_hf_cb_group": 1},
}
