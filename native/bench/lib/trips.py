# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The list of every trip of the board's collision stop (spec B, B16).

**Whether the stop ever took a sound arm for a collision is answered from this list and from nothing else**: not from a run that was made again and passed, not from
the samples a record kept, not from an evaluation. The board says a trip once, and it is written down in that moment, as a record of its own (gate ``TRIP``): the
joints, their residuals, what the claw carried, the numbers the stop ran with. What had touched the arm is added when it is known; a trip of which nobody said it
(the window closed meanwhile) stands there without, and counts as one with nothing touching the arm. No later run, no new numbers and no other image make an entry
older or take it away; the page the owner signs names every one (``proposed_values.py``).
"""

from __future__ import annotations

import hashlib

from . import hat_link  # noqa: F401 - it puts the protocol on the path
from . import record, records

from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto.reference import collision  # noqa: E402

GATE = "TRIP"
NOTHING = "nothing"
IN_WHAT = {"soak": "the half hour", "lift": "the lift", "contact": "the press", "touch": "the claw coming down", "maps": "the load maps"}


def numbers_of(arm_spec):
    """The numbers the board's stop runs with, in eight letters: its model, the weights in it and the rules it judges by. Not the records they come from, nor the
    modes it is armed in: X11's half hour runs with programs in it already."""
    return hashlib.sha256(repr([(name, value) for name, value in sorted(vars(arm_spec).items()) if name.startswith(("COLLISION_", "GRAVITY_", "HANG_"))
                                and name not in ("COLLISION_FIT_RECORD", "COLLISION_SCOPE_COMPILED")]).encode()).hexdigest()[:8]


def facts(args, gate, *, rig, image, say, run=None):
    """What is the same for every trip a program meets."""
    return {"args": args, "gate": gate, "rig": rig, "image": image, "say": say, "run": run}


class Trip:
    """One trip: ``event`` (the board's own: ``data``, ``joint_mask``), saved the moment it is made. ``about``: ``facts``; None writes nothing (an arm that no
    program with records drives)."""

    def __init__(self, event, about, *, case=None, grams=0.0):
        self.event, self.keeper = event, None
        if about is None:
            return
        residuals, overload = collision.event_residuals(event["data"])
        self.summary = {"joints": [j + 1 for j in range(collision.N) if event["joint_mask"] >> j & 1], "residuals": list(residuals), "overload_mask": overload,
                        "theta": list(spec.COLLISION_THETA), "touched": None}
        args, self.say = about["args"], about["say"]
        self.fixed = dict(started_at=record.utc_now(), rig=about["rig"], firmware=None, proposed_bar={}, notes="", records_dir=args.records_dir, parameters={
            "in": about["gate"], "run": about["run"], "case": case, "grams": grams, "stop_numbers": numbers_of(spec), "fit_record": spec.COLLISION_FIT_RECORD,
            "true_of": records.THE_ARM, **about["image"]})
        self.keeper = record.Keeper(GATE, __file__, say=self.say, **self.fixed)
        self.keeper.save(self.summary, {})

    def was(self, touched):
        """``touched``: what had touched the arm, ``NOTHING``, or None when nobody was asked."""
        if self.keeper is None:
            return
        self.summary["touched"] = touched
        try:
            record.write_record(GATE, __file__, summary=self.summary, verdict="no_bar", **self.fixed)
        except (OSError, record.RecordRefused) as exc:
            self.say(f"THE LIST OF TRIPS TAKES NO MORE ({exc}). What it has of this one is saved: the next program puts it in")
            return
        self.keeper.done()


def of(docs, arm_serial=None):
    """Every trip on the list, the oldest first, those from before the arm was changed too. ``arm_serial`` None: of every arm."""
    return [d for d in docs if d["gate"] == GATE and arm_serial in (None, d["rig"]["arm_serial"])]


def false(trip):
    """Nothing had touched the arm, or nobody said that something had."""
    return trip["summary"]["touched"] in (None, NOTHING)


def named(trip, theta_now):
    """One trip as the owner reads it: when, in what, with what in the claw, and the threshold it went over beside today's."""
    about, found = trip["parameters"], trip["summary"]
    where = IN_WHAT.get(about["run"], about["in"]) + (f" {about['case']}" if about["case"] else "") + (f" with {about['grams']:g} g in the claw" if about["grams"] else "")
    joints = "; ".join(f"joint {j}, θ {found['theta'][j - 1]:g} then and {theta_now[j - 1]:g} now" for j in found["joints"])
    return f"{trip['started_at'][:16].replace('T', ' ')} UTC, arm {trip['rig']['arm_serial']}, {where}: {joints}" + \
        ("" if found["touched"] else " (nobody said whether something touched it)")
