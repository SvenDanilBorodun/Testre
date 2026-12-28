# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a good V1's joints must show, whatever the board says of them (spec B, B09; pure functions).

A board is never judged against itself: not by a run of the same board, and not by its own word alone. The goals here
are the ones the program asked for, and how far a joint may be from its goal comes from a source that is not the
board. Each bar has room for a good arm (about twice what its source gives), and each number nobody has measured
stands in ``unmeasured.json`` until the bench has.

**The position map is a circle.** A servo reads 0 to 4095 and then 0 again, so past the end of its map a joint reads 1, 2,
3 …: ``near`` counts a reading from the goal the short way round, and every position is counted so before anything is
compared (``HatArm`` does it as the frames come in).

**How far an arm may hang** is one question with one answer, for every gate (``of_arm``): before X2 has measured this arm, what the tower guard
counts on at most; after it, this arm's own number. A joint that hangs lower than the first is a finding about the product, not about the
board: the guard keeps the arm off the camera tower by assuming less (``hangs``).
"""

from __future__ import annotations

import math
import re
from typing import NamedTuple

from . import driver_ast, gravity, hat_link, records  # noqa: F401 - hat_link puts the protocol on the path

from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import convert  # noqa: E402

N = len(spec.SERVO_IDS)
FULL = spec.TICKS_PER_REV

# A joint at rest. Three times the 4 ticks the V1 driver's tower check grants a servo for stopping within its dead zone
# (feetech_geometry.TOWER_WINDOW_TOLERANCE_TICKS): about 1 degree.
REST_TICKS = 12
# Gravity pulls joints 2 to 4 further: by so many times the tower guard's design sag (feetech_geometry.TOWER_DROOP_DESIGN_ENV_V1_RAD at
# TOWER_DROOP_TAU_AC_V1_NM, in proportion to the torque at the pose) and no further, or the guard is wrong for this arm: its own
# TOWER_DROOP_KAPPA_V1.
SAG_FACTOR = 2.6
# A joint in motion lags its goal by v² / 2A (the servo's own ramp) and by its position loop's v · lag: 0.066 s for the
# slowest V1 joint the smooth-motion research simulated (feetech_sim.INNER_LOOPS with HEAVY). Twice both.
LOOP_LAG_S = 0.066
LAG_FACTOR = 2.0


class Bars(NamedTuple):
    """What an arm may hang (in the guard's design sag) and trail by."""
    sag_factor: float
    lag_s: float


BEFORE_X2 = Bars(SAG_FACTOR, LOOP_LAG_S)
# An arm's own number has a quarter of room, and is never less than the design's own sag. A loop slower than OWN_LAG_MOST_S is ill: it sets
# no bar.
OWN_ROOM, OWN_LAG_MOST_S = 1.25, 0.15
BAR_RMS_TICKS = 8.0                  # what a joint's model may miss an unseen swing by before nothing is said of it (X2)


def fits_of(docs, arm_serial, trial=None):
    """{joint "1" to "6": (its newest fit by X2, the record's id)}: a run that was broken off after joint 3 holds three of them, the next day's
    the others."""
    out = {}
    for doc in records.of(docs, "X2", arm_serial, trial=trial):
        out.update({joint: (fit, doc["record_id"]) for joint, fit in (doc["summary"].get("loops") or {}).items()})
    return out


def explained(fit):
    return fit["validation_rms_ticks"] <= BAR_RMS_TICKS


def own(sag_shares, lags_s):
    """The bars of an arm whose joints hang ``sag_shares`` of the design's sag and trail by ``lags_s``, by X2."""
    sag, lag = max(sag_shares), max(lags_s)
    return Bars(min(SAG_FACTOR, max(1.0, OWN_ROOM * sag)), max(LOOP_LAG_S, lag) if lag <= OWN_LAG_MOST_S else LOOP_LAG_S)


def of_arm(docs, arm_serial):
    """What this arm may hang and trail by, for every gate: its own numbers once X2 has measured all six joints and explains the three that
    gravity pulls at."""
    fits = {joint: fit for joint, (fit, _id) in fits_of(docs, arm_serial).items()}
    if len(fits) < N or not all(explained(fits[joint]) for joint in "234"):
        return BEFORE_X2
    sound = [fit for fit in fits.values() if explained(fit)]
    return own([fit["sag_share"] for fit in sound], [fit["lag_ms"] / 1000 for fit in sound])


def near(tick, goal):
    """``tick`` counted from ``goal`` the short way round: 60 beside a goal of 3967 is 4156, not 3907 ticks below it."""
    return goal + (tick - goal + FULL // 2) % FULL - FULL // 2


def past_the_end(tick, joint):
    """How far a reading of joint ``joint`` (0 to 5) lies past the end of its map, in ticks (0: it does not): counted from
    the middle of the joint's window."""
    lo, hi = spec.WINDOWS[joint]
    at = near(tick, (lo + hi) // 2)
    return max(at - (FULL - 1), -at, 0)


def degrees(ticks):
    return ticks * 360.0 / FULL


def sag_ticks(goal, payload_g=0.0):
    """Per joint, the guard's design sag with the arm at ``goal`` (ticks) and ``payload_g`` in its claw."""
    return [abs(sag) for sag in sag_signed(goal, payload_g)]


def sag_signed(goal, payload_g=0.0):
    """The same with its sign: how far short of its goal gravity would hold each joint (goal less position, ticks). With the masses the
    guard's own compliance belongs to (``lib/gravity.py``)."""
    fg = driver_ast.load_geometry()
    pose = [convert.tick_to_rad(goal[j], spec.JOINT_SIGNS[j]) for j in range(5)]
    torque = gravity.holding_torques(fg, pose, payload_g, masses=fg.TOWER_DROOP_LINK_MASSES_V1)
    out = [0.0] * N
    for k in range(3):
        out[k + 1] = -torque[k] * fg.TOWER_DROOP_DESIGN_ENV_V1_RAD[k] / fg.TOWER_DROOP_TAU_AC_V1_NM[k] / \
            spec.RAD_PER_TICK * spec.JOINT_SIGNS[k + 1]
    return out


def rest_bar(goal, bars, payload_g=0.0):
    """Per joint, the ticks a resting joint may be from ``goal``."""
    return [REST_TICKS + bars.sag_factor * sag for sag in sag_ticks(goal, payload_g)]


HANGS = re.compile(r"joint (\d) hangs (\d+) ticks")
TOWER_COUNTS_ON_LESS = "the tower protection counts on less; tell the build session; no program beside the tower"


def rest_failures(goal, pos, bars, payload_g=0.0):
    """A sentence for every joint that rests too far from its goal. One that gravity pulls down hangs, and what that means is said. ``payload_g``: what the
    program had him put into the claw; it lets a soft arm hang half as far again."""
    out = []
    for j, (g, p, bar, sag) in enumerate(zip(goal, pos, rest_bar(goal, bars, payload_g), sag_signed(goal, payload_g))):
        off = g - near(p, g)
        if abs(off) <= bar:
            continue
        size = f"{abs(off)} ticks ({degrees(abs(off)):.1f} degrees)"
        if off * sag <= 0:
            out.append(f"joint {j + 1} rests {size} from its goal, {bar:.0f} is a good arm's most")
        elif bars.sag_factor < SAG_FACTOR:
            out.append(f"joint {j + 1} hangs {size} below its goal, {bar:.0f} is this arm's own most since X2 measured it: its servo has become weaker, or "
                       "something pulls at it")
        else:
            out.append(f"joint {j + 1} hangs {size} below its goal, at most {bar:.0f} are expected: {TOWER_COUNTS_ON_LESS}")
    return out


def hangs(failures):
    """{joint: the most ticks it hangs} of the failures of a run in which arms hang lower than the tower guard counts on; None when something
    else failed too. A joint that hangs also trails its goal by as much: that is the same finding."""
    found = {}
    for failure in failures:
        if TOWER_COUNTS_ON_LESS in failure:
            joint, ticks = HANGS.search(failure).groups()
            found[joint] = max(found.get(joint, 0), int(ticks))
    rest = [f for f in failures if TOWER_COUNTS_ON_LESS not in f and not any(f"joint {joint} lags its goal" in f for joint in found)]
    return None if rest else found


def hanging(found):
    """What to say of ``hangs``: it is no fault of the board, and no stop that did not stop."""
    return "Only one thing failed, and it is not the board: the arm hangs low, " + ", ".join(
        f"joint {joint} up to {ticks} ticks ({degrees(ticks):.1f} degrees) below its goal" for joint, ticks in sorted(found.items())) + \
        f". {TOWER_COUNTS_ON_LESS[0].upper()}{TOWER_COUNTS_ON_LESS[1:]}."


def peak_speeds(waypoints):
    """Per joint, the fastest leg of a path [(t_us, ticks)], ticks/s."""
    return [max((abs(b[j] - a[j]) * 1e6 / (tb - ta) for (ta, a), (tb, b) in zip(waypoints, waypoints[1:])), default=0.0)
            for j in range(N)]


def follow_bar(goals, speeds, acceleration, bars):
    """Per joint, the ticks a joint may lag its goal in a motion through ``goals`` at ``speeds`` (ticks/s)."""
    rest = [max(column) for column in zip(*(rest_bar(g, bars) for g in goals[::25] or goals))]
    ramp = max(1, acceleration) * 100.0      # register 41: 100 steps/s² a count
    return [r + LAG_FACTOR * (v * v / (2 * ramp) + v * bars.lag_s) for r, v in zip(rest, speeds)]


def lags(items):
    """Per joint, |goal − position| of every snapshot."""
    return [[abs(near(f["pos"][j], f["goal"][j]) - f["goal"][j]) for f in items] for j in range(N)]


class OfARow(str):
    """A failure that a row of a stream can bring about by coming a little late: it says where the goal was, or how far the arm was behind it."""


def follow_failures(items, speeds, acceleration, bars):
    """``({numbers}, [a sentence for every joint that does not follow])`` of a motion's snapshots: 99 in 100 of a joint's
    lags lie within its bar at the image's ``acceleration``."""
    if not items:
        return {}, ["no snapshot of the motion"]
    most = follow_bar([f["goal"] for f in items], speeds, acceleration, bars)
    p99 = [sorted(lag)[min(len(lag) - 1, math.ceil(0.99 * len(lag)) - 1)] for lag in lags(items)]
    return {"lag_p99_ticks": p99, "lag_bar_ticks": [round(b) for b in most]}, \
        [OfARow(f"joint {j + 1} lags its goal by {lag} ticks ({degrees(lag):.1f} degrees), {bar:.0f} is a good arm's most")
         for j, (lag, bar) in enumerate(zip(p99, most)) if lag > bar]


# A row takes effect with the board's cycle, and its arrival is known to the link's jitter: this much either way.
ROW_SLACK_US = 2_000
ROWS_BESIDE = 0.05       # of the snapshots: a row in twenty may have travelled longer than the jitter says


def row_goal(row, age_us):
    """The board's goal ``age_us`` after a SETPOINT row arrived (appendix protocol §5.4): on its slope to its span's end."""
    age = max(0, min(int(age_us), row["span_us"]))
    return [max(lo, min(hi, convert.div_round_half_away(q * 1_000_000 + v * age, 1_000_000)))
            for q, v, (lo, hi) in zip(row["tick"], row["v_ff"], spec.SETPOINT_WINDOWS)]


def rows_failures(items, arrivals, jitter_us):
    """``({numbers}, [failures])``: every goal of a stream is its row's for that moment. ``arrivals`` [(board µs, the
    SETPOINT's fields)] in their order."""
    slack = ROW_SLACK_US + jitter_us
    beside, worst, judged = 0, 0, 0
    for f in items:
        t = f["board_us"]
        known = [k for k, (at, _row) in enumerate(arrivals) if at <= t + slack]
        if not known:
            continue
        judged += 1
        sure = max((k for k in known if arrivals[k][0] <= t - slack), default=known[0])
        error = None
        for k in range(sure, known[-1] + 1):
            at, row = arrivals[k]
            ends = row_goal(row, t - at - slack), row_goal(row, t - at + slack)
            off = max(max(min(a, b) - g, g - max(a, b), 0) for g, a, b in zip(f["goal"], *ends))
            error = off if error is None else min(error, off)
        worst = max(worst, error)
        beside += error > 1
    out = {"rows": len(arrivals), "goals_beside_their_row": beside, "worst_beside_ticks": worst}
    if not judged:
        return out, ["no goal of the stream to judge"]
    if beside > ROWS_BESIDE * judged:
        return out, [OfARow(f"{beside} of {judged} goals lay beside their row, by up to {worst} ticks")]
    return out, []
