# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench PF-1: the V1's quasi-static pinch force at the claw, the elbow and the shoulder, at today's EEPROM limits
(E2E-13; SPEC P14b's gate; owner decision D-20261215-kits-ship-measure-later).

Today's driver on the plain adapter (``lib/bench_arm``), one ``--point`` a run: the probe, each servo's protection
registers (``rg_h1_hold_home.servo_protection``), the energise and the HOME glide exactly as the product's activation
does them (``rg_h1_hold_home._to_start``: the driver's floor check, with ``--tower-kit`` its tower check), then a
program leg to the point's start pose, the gap open. There the pressing servo's holding load is read (two readings
that agree) and the press levels follow (``press_levels``): ``--levels`` (3) values of its RAM ``Torque_Limit``
(register 48, 0.1 % of the motor's duty, the vendor's „Torque limit": the servo outputs no more), spread over the
room between twice the largest load the joint holds over the close and ``LEVEL_TOP_FRACTION`` of its overload
threshold, which lies under RG-H1's stop line, and under the load that draws ``CURRENT_FRACTION`` of its trip. The
operator fixes a digital force gauge in the gap (``Point.setup``), types the lever and the head's area; then for every
level, the top one first, ``--repeats`` (1) times (the first close's free travel measures the load the joint needs to
turn, and the other levels are spread again above twice it):

- the level written into the pressing servo's ``Torque_Limit`` and read back;
- the close: the gap closes slowly along the server's quintic (peak ``CLOSE_PEAK_RAD_S``) with the driver's own goal
  writes at its 50 Hz pace (``BenchArm.glide_to``, begun at the goals the servos hold), toward the point's limit
  beyond the gauge. Every period, before its goal write (``Press.tick``): the pressing servo's position, load,
  current, temperature, flags and Torque_Enable, one other servo's in turn, every servo's Torque_Enable. Contact is
  where the joint stops following its goal. The push stops — the rail is emptied, the servo holds its last goal,
  pressed on the gauge — at the first of: its load at the level (saturated: it pushes all its limit lets it), its
  current at ``CURRENT_FRACTION`` of the trip, the stall (its goal ``STALL_LEAD_RAD`` further ahead of it than when the
  close began: the wind-up bound), the limit, the time limit, or ``UNREAD_LIMIT`` readings of it missed in a row;
- the hold: ``HOLD_S`` with no goal written, read every period;
- the release, still at the level: a program leg back to the start pose, begun at the goals the servos hold (the
  level is at least twice what the joint holds over the close, which the release retraces, so it lifts the arm back),
  the pressing joint found resting at the start and free there (``unloaded``); only then its ``Torque_Limit`` back to
  its ``Max_Torque_Limit``, read back (``restore_torque_limit``), and the gauge's peak typed in newtons. A release
  that something stops, short of the start or within its tolerance, pushes on it with no more than the level just
  measured, which stays set and is named for the 12 V power cycle to reload.

The stop rules are RG-H1's (``rg_h1_hold_home.stop_rule_crossings``) and any status bit, on every reading of the
close and the hold: a current above 90 % of the trip, a load above 90 % of the servo's overload threshold, above
60 °C, a voltage below 10.8 V, a flag, Torque_Enable other than 1, no reading of a servo for a second, the driver's
bus-fault latch. On one the push stops where it is, the terminal beeps the warning in capitals with the point's
support, and nothing is written or switched off any more, the low ``Torque_Limit`` included, which the end names: the
operator's 12 V switch ends it, and the power cycle reloads the limit from the EEPROM (owner OQ-FV-1); after a reset,
or a release that did not reach the start, likewise. A Ctrl+C, an error or the end of input lets the press off first
(``Press.let_off``) and then restores the limit; a servo that cannot be let off or written so is left to the same power
cycle, said in capitals.

The session ends as RG-H1's does (``rg_h1_hold_home.ArmState``; owner Q3): by where the arm is, never by what ended
it. It keeps every torque-off to itself; after the last close the operator takes the gauge out of the way and the
driver's HOME glide brings the arm back; at HOME, read afresh, the record is written, then only an answer to the
question before the torque-off lets it go off; anywhere else, after a reset or a stop rule, the arm stays energised,
said in capitals with the point's own support. The record is written before any exception ends the session.

No bar: the record carries per close the level, the press the servo measured, gravity's torque at contact, the peak,
the lever, the area, the traces, the stall evidence and the thresholds, and a straight-line fit of the force against
the press over the levels, extrapolated to ``Max_Torque_Limit`` and to the trip current with its prediction error, and
flagged when the presses span less than ``FIT_SPREAD_MIN``; the owner sets the reference (ISO/TS 15066 Annex A's
quasi-static hand and finger limits are an adult's).

    python native/bench/pf1_pinch_force.py --bench --port COM7 --point claw --arm-serial V1-0001 --gauge "…"
"""

from __future__ import annotations

import argparse
import math
import os
import statistics
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import b2_power  # noqa: E402
import rg_h1_hold_home as rg  # noqa: E402
from lib import announce, bench_arm, bench_bus, gravity, keyboard, record  # noqa: E402

GATE = "PF-1"
# Levels a run presses at, and closes at each: at most CLOSES_MAX closes, for which every close running to its time
# limit gives raw tables of 2.42 MB with every field at its full range in the tool's own row format (0.41 MB with
# realistic data), 2.17 times under the record's 5 MiB cap.
LEVELS = 3
LEVELS_MIN = 2                      # a straight line needs two levels; three show its residuals
LEVELS_MAX = 5
REPEATS = 1
CLOSES_MAX = 10
# The highest level: this share of the servo's own overload threshold (Overload_Torque % of Max_Torque_Limit, read
# from it). The servo outputs no more than its Torque_Limit, so the press can reach RG-H1's stop line
# (rg.STOP_LOAD_FRACTION, 90 %) only through a reading above the limit; 80 % leaves an eighth of the level to it, and
# keeps the press a fifth under the threshold the servo's own overload protection trips on after its protection time.
LEVEL_TOP_FRACTION = 0.8
# The lowest level: twice the largest load the joint holds over the close (the owner's rule for every bound: a press
# level is never asked to carry more than half of it as the arm's own weight), and never under this share of its
# Max_Torque_Limit, so a joint without gravity (the claw) still turns against its gears.
HOLD_LOAD_FACTOR = 2.0
LEVEL_FLOOR_FRACTION = 0.1
# The vendor's stall torque at 12 V, the output at 1000 per mille: STS3250 50 kgf·cm on joints 2 and 3, STS3215
# 30 kgf·cm (the arm mixes the models: the driver's SERVO_IDS comment). The holding load is never estimated below what
# it gives.
STALL_TORQUE_NM = {2: 4.9, 3: 4.9, 4: 2.94}
# Gravity at the start too small to take the servo's per mille per N·m from (its load there is mostly friction).
CAD_FLOOR_NM = 0.05
# The second layer under the level: the push stops at this share of the servo's over-current trip, the load's own
# LEVEL_TOP_FRACTION (the stop rule is at 90 %), which keeps it under the trip's own protection whatever current a level
# draws. The levels themselves stay at or under the load that draws it, by the current per per mille the servo shows
# holding its load at the start (where that load is at least RATIO_FLOOR_FRACTION of its overload threshold): on the
# STS3250 the 2.0 A trip, not the Max_Torque_Limit, bounds what a joint sustains (at its stall current's 4.2 mA per
# mille, about 480 per mille). At 4.2 mA per mille the elbow's levels are 303/343/383 and the shoulder's 270/326/383
# (test_native_bench_pf1.py); at the 60 % before them neither point had room for one.
CURRENT_FRACTION = 0.8
RATIO_FLOOR_FRACTION = 0.05
# A contact that lasts beyond this is quasi-static, a clamping (ISO/TS 15066's split, as Kirschner et al. 2022 quote
# it); the press is held, with no goal written, six times as long: at least twice it (the owner's rule for every
# bound), short of any heating the trace would show.
QUASI_STATIC_S = 0.5
HOLD_S = 3.0
# The close's peak speed (the quintic's 15/8 × travel / duration): 0.6 mrad a 50 Hz period, under the 1.5 mrad of one
# tick, so every tick of the goal is judged before it is written; a few millimetres a second at the levers a gauge fits.
CLOSE_PEAK_RAD_S = 0.03
# The stall: the goal this much further ahead of the joint than when the close began — the joint stopped while its goal
# went on. It bounds the wind-up: if the gauge slips, the joint jumps at most this far, which moves the farthest corner
# of the links it carries at most SLIP_JUMP_MAX_M (``moving_reach_m``; test_native_bench_pf1.py holds every point to
# it).
STALL_LEAD_RAD = 0.05
SLIP_JUMP_MAX_M = 0.03
# The close's time limit: this many times the leg's duration and the second the write loop keeps a finished leg.
CLOSE_TIME_FACTOR = 2.0
# Missed readings of the pressing servo in a row that end the push: one dropped reply is a normal event (the driver's
# POST_ENERGISE_READ_ATTEMPTS), and the goal advances unjudged for at most that one period.
UNREAD_LIMIT = 2
# The stall evidence: how far the joint and its goal moved over the push's last half second.
STALL_EVIDENCE_S = 0.5
# Contact: the goal this much further ahead of the joint than when the close began (twice a resting joint's tick of
# jitter between two readings, bench_arm.START_AGREE_TICKS).
CONTACT_LEAD_RAD = bench_arm.START_AGREE_TICKS * 2.0 * math.pi / 4096
# Two readings of a servo at rest agree when their loads lie within this share of its overload threshold.
LOAD_AGREE_FRACTION = 0.05
# A joint at rest lies within its readings' jitter (bench_arm.START_AGREE_TICKS) and the error its position loop needs
# to hold the arm's weight, which it showed at the start pose (its steady reading against the goal the glide there
# left); the release's end and the let-off find it within this many times both (the owner's rule for every bound).
REST_TOLERANCE_FACTOR = 2
# The let-off's wait before the joint is judged at its hold-still goal: a position loop settles a few ticks in tens of
# milliseconds, while a joint something pushes off its goal moves 100 ticks in this time at the hold-still block's seed
# speed (200 steps/s), far past any bound below (no bench measurement yet: B9).
LET_OFF_S = 0.5
# The let-off and the release's end are judged by saturation (``unloaded``): the load on two steady readings at most
# this share of the level. A loop a fifth under its cap is not at it, so a higher cap leaves its output as it is (a
# free joint holding its weight reads at most half its level, HOLD_LOAD_FACTOR's, a quarter more with links that
# heavy). The let-off also by direction: set where it stands, a joint pressed on something that gives springs back
# away from it — a loop of stiffness P against a spring k, by P / (P + k) of the lead its goal pressed with, always
# less than that lead —, so backing away is accepted up to the lead at the press's last reading (and the jitter);
# moving further into the gauge than a resting joint does is not.
LET_OFF_LOAD_FRACTION = 0.8
# The servo's minimum starting torque (EEPROM, 0.1 %; the vendor's memory table), read and recorded.
REG_MIN_STARTING_TORQUE = 24
# A fit whose presses span less than this ratio multiplies the gauge's noise in its extrapolation to Max_Torque_Limit
# (a 7 % span amplified it about 16 times): it is flagged, never refused.
FIT_SPREAD_MIN = 1.3
# Every status bit is a stop rule: those RG-H1 names (rg.FLAGS) and any other.
_NAMED_FLAG_BITS = sum(rg.FLAGS)
PRESS_HEADER = ["close", "phase", "t_s", "sid", "ok", "goal_tick", "position_tick", "load_permille", "current_ma",
                "temperature_c", "status", "voltage_dv", "torque_enable"]
STOP_HEADER = ["close", "t_s", "sid", "rule", "value"]


@dataclass(frozen=True)
class Point:
    """One pinch point: ``joint`` (1–6, 6 the claw) closes the gap moving in ``direction`` (+1: toward a larger
    value); ``start`` (five arm joints and the claw, radians) holds the gap open, and the close never commands the
    joint past ``limit``. ``setup`` tells the operator where the gauge goes and how, ``support`` where a hand holds the
    arm when the 12 V goes off."""
    name: str
    joint: int
    direction: int
    start: tuple
    limit: float
    setup: str
    support: str


_FIXED = "in a vise or clamped to a stand on the table, never held by hand"
_HANDS = (" Bring the stand in from the side and keep your fingers out from between the gauge head and the arm; never "
          "reach under the energised arm where it would fall.")
# Each start and close is judged before anything is sent (``point_refusal``) and by the server's self-collision model
# in test_native_bench_pf1.py. Only the closing joint moves; the claw stays open as the activation leaves it.
# - claw: from HOME it closes toward its own close command (object_catalog._FIXED_CATALOG_V1's 0.05);
# - elbow: the upper arm upright, the forearm level, the claw tilted back (joint 4 1.0, which keeps it off the table);
#   the forearm swings down in front of the upper arm to 0.8, 44° below level, every link box 43.7 mm above the table;
# - shoulder: the upper arm upright, the forearm raised (2.6) and the claw tilted back (1.5, which keeps the tower
#   check clear); it leans forward toward the base to 1.8 (13° from upright), where the upper arm's box stays 20.9 mm
#   off the base's and gravity, 0.66 N·m by the CAD masses, leaves room for levels under the STS3250's trip.
# Gravity helps every close (test_native_bench_pf1.py holds them to it), so a press never has to lift the arm. Where
# the gauge goes: with its head 10 mm off the face that closes, the face reaches it with at least twice the stall's
# lead of the close left for the push, before any other link (the driver's box model; the claw by the arc) — the
# shoulder 80–120 mm above its axis (under about 51 mm the close never presses, from about 140 mm the forearm meets the
# gauge first), the elbow 20–200 mm along the forearm, the claw's blade 15 mm or more from its pivot.
POINTS = {point.name: point for point in (
    Point("claw", 6, -1, bench_arm.HOME_ARM_RAD + (bench_arm.CLAW_OPEN_RAD,), bench_arm.CLAW_CLOSED_RAD,
          "Claw: the arm stands at HOME with the claw open. Fix the gauge " + _FIXED + ", its flat head between the "
          "blades against the inner face of the blade the claw servo turns, about 10 mm from that blade's tip and at "
          "least 15 mm from its pivot, its axis at right angles to the blade. The other blade turns with it (they are "
          "geared) and must not touch the gauge." + _HANDS,
          "Put a hand under the forearm near the elbow, never between the claw and the gauge"),
    Point("elbow", 3, -1, (0.0, 1.5708, 1.5708, 1.0, 0.0, bench_arm.CLAW_OPEN_RAD), 0.8,
          "Elbow: the upper arm stands upright, the forearm points level forward. Fix the gauge " + _FIXED + ", "
          "under the forearm, its flat head pointing up about 10 mm below the forearm's underside, 20 to 200 mm from "
          "the elbow axis and as near the elbow as it fits, its axis vertical. The forearm swings down onto it."
          + _HANDS,
          "Hold the forearm from above near the wrist, never between the forearm and the gauge"),
    Point("shoulder", 2, 1, (0.0, 1.5708, 2.6, 1.5, 0.0, bench_arm.CLAW_OPEN_RAD), 1.8,
          "Shoulder: the upper arm stands upright, the forearm raised. Fix the gauge " + _FIXED + ", in front of the "
          "upper arm, its flat head pointing back at the upper arm's front face about 10 mm from it, 80 to 120 mm "
          "above the shoulder axis (lower, the close ends before it presses; higher, the forearm meets the gauge), its "
          "axis level. The upper arm leans forward onto it." + _HANDS,
          "Hold the upper arm from behind at the elbow, never between the arm and the gauge"),
)}
SETUP_END = " Then hands clear of the gap, and press Enter (nothing moves yet) "
LEVER_PROMPT = ("The lever: from the closing joint's axis to the centre of the gauge's head, in mm (Enter: not "
                "measured) ")
AREA_PROMPT = "The contact area: the gauge head's face that touches the arm, in mm² (Enter: not known) "
CLOSE_PROMPT = ("Close {k} of {n} at {level} per mille ({share:.0f} % of the servo's maximum): the gauge zeroed and in "
                "peak mode. THE ARM MOVES. It closes the gap slowly, presses on the gauge and lets go again. Hands clear of the gap, "
                "a hand at the 12 V switch. Type close and Enter ")
PEAK_PROMPT = "Close {k}: the gauge's peak in newtons (Enter: no reading) "
STOPPED_PEAK_PROMPT = ("After the stop rule: {support}, and switch the 12 V off first. Then the gauge's peak in "
                       "newtons (Enter: no reading) ")
HOME_PROMPT = "Done: take the gauge and its holder out of the arm's way."
# RG-H1's warning says "a hand under the forearm" and that it keeps recording; at the elbow that hand is in the gap.
STOP_WARNING = ("\a!!! STOP RULE CROSSED: {crossed}. SWITCH THE 12 V OFF NOW. {support}. The script writes, moves and "
                "switches off nothing any more. !!!")
ABOVE_LIMIT = ("SERVO {sid} READS A LOAD OF {load} PER MILLE, ABOVE ITS TORQUE LIMIT OF {limit}: the limit may not cap "
               "its output. The record counts every such reading; the stop rules still watch it.")
# The end's own words, with the point's support (RG-H1's say "a hand under the forearm", which at the elbow is the
# gauge's gap).
LEFT_AWAY = ("THE ARM STAYS ENERGISED AWAY FROM HOME: this script does not switch the torque off here, where the arm "
             "would drop. {support}, and switch the arm's 12 V supply off.")
LEFT_UNREAD = ("THE ARM STAYS ENERGISED: no reading of the arm tells this script it stands at HOME, so it does not "
               "switch the torque off. {support}, and switch the arm's 12 V supply off.")
STOPPED_LEFT = ("THE ARM STAYS ENERGISED AFTER A STOP RULE: the script moves nothing more and does not switch the "
                "torque off. {support}, and switch the arm's 12 V supply off.")
RESET_LEFT = ("A SERVO RESET ({reset}): the script sends nothing more to the arm. {support}, and switch its 12 V "
              "supply off; it is energised again only by a new run, through the driver's torque-on.")
LIMIT_LEFT = ("SERVO {sid}'S TORQUE LIMIT IS STILL {value} PER MILLE: {why}. The 12 V power cycle restores it (the "
              "servo reloads it from its EEPROM at power-up).")
LIMIT_UNKNOWN = ("SERVO {sid}'S TORQUE LIMIT MAY STILL BE {value} PER MILLE: {why}. Switching the 12 V off and on "
                 "restores it (the servo reloads it from its EEPROM at power-up).")
LEFT_PROMPT = ("The arm is still energised: {support}, switch its 12 V supply off, then lay it down forward on the "
               "table, clear of the tower and the gauge, and press Enter ")


def close_target(point):
    """The close's end: the start pose with the closing joint at its limit."""
    target = list(point.start)
    target[point.joint - 1] = point.limit
    return target


def close_duration(point):
    """The close's duration: the quintic whose peak speed is ``CLOSE_PEAK_RAD_S`` over the travel to the limit."""
    travel = abs(point.limit - point.start[point.joint - 1])
    return bench_arm.QUINTIC_PEAK_VELOCITY_FACTOR * travel / CLOSE_PEAK_RAD_S


def current_line(stop_ma):
    """The current (mA) that ends the push, for a servo whose stop current is ``stop_ma`` (``rg.stop_currents_ma``'s,
    ``rg.STOP_CURRENT_FRACTION`` of its trip)."""
    return CURRENT_FRACTION * stop_ma / rg.STOP_CURRENT_FRACTION


def press_levels(protection, holding_permille, n, current_top=None):
    """``n`` Torque_Limit levels (per mille, ascending, distinct), evenly over the room from ``HOLD_LOAD_FACTOR`` ×
    ``holding_permille`` (never under ``LEVEL_FLOOR_FRACTION`` of the servo's Max_Torque_Limit) to
    ``LEVEL_TOP_FRACTION`` of its overload threshold, and to ``current_top`` (the load that draws the current line)
    where known; ``[]`` when the room holds no ``n`` distinct levels."""
    bottom = math.ceil(max(LEVEL_FLOOR_FRACTION * protection["max_torque_limit"], HOLD_LOAD_FACTOR * holding_permille))
    top = LEVEL_TOP_FRACTION * rg.overload_permille(protection)
    top = math.floor(top if current_top is None else min(top, current_top))
    if top - bottom < n - 1:
        return []
    return [int(round(bottom + (top - bottom) * i / (n - 1))) for i in range(n)]


def _close_poses(point, samples=64):
    """The five arm joints at ``samples`` + 1 points along the close, the start to the limit."""
    start, end = list(point.start[:5]), close_target(point)[:5]
    return [[a + (b - a) * k / samples for a, b in zip(start, end)] for k in range(samples + 1)]


def cad_peak_nm(arm, point):
    """The largest gravity torque on the pressing joint over the close (N·m, its size; the CAD weight calculation's
    central masses, ``lib/gravity.py``); 0 for a joint the model gives none (the claw)."""
    if not 2 <= point.joint <= 4:
        return 0.0
    return max(abs(gravity.holding_torques(arm.geometry, pose)[point.joint - 2]) for pose in _close_poses(point))


def holding_permille(arm, point, load_at_start):
    """The largest load (per mille) the pressing joint holds over the close: ``cad_peak_nm`` at the larger of the
    servo's own per mille per N·m (``load_at_start`` over the model's torque at the start, where that torque is at
    least ``CAD_FLOOR_NM``) and the vendor's (1000 over its stall torque)."""
    peak = cad_peak_nm(arm, point)
    if peak == 0.0:
        return 0.0
    per_nm = 1000.0 / STALL_TORQUE_NM[point.joint]
    start_nm = abs(gravity.holding_torques(arm.geometry, point.start[:5])[point.joint - 2])
    if start_nm >= CAD_FLOOR_NM:
        per_nm = max(per_nm, abs(load_at_start) / start_nm)
    return per_nm * peak


def current_per_permille(reading, overload):
    """The current (mA) per per mille of load servo ``reading`` shows holding its load, or None where that load is
    under ``RATIO_FLOOR_FRACTION`` of its ``overload`` threshold (too little to take the ratio from)."""
    if abs(reading.load_raw) < RATIO_FLOOR_FRACTION * overload:
        return None
    return abs(reading.current_ma) / abs(reading.load_raw)


def moving_reach_m(arm, point):
    """How far the farthest corner of the links the pressing joint carries lies from its axis at the start pose
    (the driver's box model; the claw: its box from the wrist's frame)."""
    fg = arm.geometry
    frames = fg.link_frames(list(point.start[:5]))
    first = min(point.joint, 5)
    rot_j, origin = frames[first]
    axis = gravity.rotated(rot_j, fg.V1.axes[first - 1])
    reach = 0.0
    for link in range(first, 6):
        rot, pos = frames[link]
        lo, hi = fg.V1.boxes[link]
        for corner in ((x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])):
            world = gravity.rotated(rot, corner)
            w = [world[i] + pos[i] - origin[i] for i in range(3)]
            if point.joint == 6:
                reach = max(reach, math.sqrt(sum(c * c for c in w)))
                continue
            along = sum(w[i] * axis[i] for i in range(3))
            reach = max(reach, math.sqrt(max(0.0, sum(c * c for c in w) - along * along)))
    return reach


def steady_feedback(arm, sid, overload):
    """A reading of servo ``sid`` at rest: two consecutive readings whose positions agree within
    ``bench_arm.START_AGREE_TICKS`` and loads within ``LOAD_AGREE_FRACTION`` of its ``overload`` threshold, the later;
    up to ``GLIDE_READ_ATTEMPTS + 1`` reads, or None. A corrupted reply the one-byte checksum lets through is never the
    baseline alone."""
    previous = None
    for _attempt in range(bench_arm.GLIDE_READ_ATTEMPTS + 1):
        h = arm.feedback(sid)
        if not h.ok:
            continue
        if (previous is not None and abs(h.position_raw - previous.position_raw) <= bench_arm.START_AGREE_TICKS
                and abs(h.load_raw - previous.load_raw) <= LOAD_AGREE_FRACTION * overload):
            return h
        previous = h
    return None


def unloaded(arm, sid, overload, level):
    """Two steady readings of servo ``sid`` (``steady_feedback``), each with its load at most
    ``LET_OFF_LOAD_FRACTION`` of ``level``: its loop is not at its cap, so a higher cap leaves its output as it is. The
    later reading, or None."""
    rest = None
    for _reading in range(2):
        rest = steady_feedback(arm, sid, overload)
        if rest is None or abs(rest.load_raw) > LET_OFF_LOAD_FRACTION * level:
            return None
    return rest


def write_torque_limit(arm, sid, value):
    """``value`` (per mille) into servo ``sid``'s RAM ``Torque_Limit`` (register 48), then read back: the value read, or
    None when the servo does not answer."""
    fb = arm.fb
    try:
        with arm.node._bus_lock:
            arm.bus.write(sid, fb.REG_TORQUE_LIMIT, fb.le16(value))
            _error, data = arm.bus.read(sid, fb.REG_TORQUE_LIMIT, 2)
    except (fb.FeetechBusError, OSError):
        return None
    return fb.from_le16(data[0], data[1])


def restore_torque_limit(arm, sid, max_torque):
    """Servo ``sid``'s ``Torque_Limit`` back to its ``max_torque``, read back (``write_torque_limit``: the value read),
    or None — not written — when it does not read ``Torque_Enable`` 1 (a servo that reset reloaded it at power-up; a
    silent one cannot be written). Only after ``Press.let_off`` while a goal may lead into the gauge."""
    h = arm.feedback(sid)
    if not h.ok or h.torque_enable != 1:
        return None
    return write_torque_limit(arm, sid, max_torque)


def rest_tolerance(sag_ticks):
    """How far from its goal (ticks) a resting joint is found, for one whose loop held it ``sag_ticks`` off its goal at
    the start pose (``REST_TOLERANCE_FACTOR``)."""
    return REST_TOLERANCE_FACTOR * (bench_arm.START_AGREE_TICKS + sag_ticks)


def min_starting_torque(arm, sid):
    """Servo ``sid``'s minimum starting torque (register 24, per mille), or None when it does not answer."""
    fb = arm.fb
    try:
        with arm.node._bus_lock:
            _error, data = arm.bus.read(sid, REG_MIN_STARTING_TORQUE, 1)
    except (fb.FeetechBusError, OSError):
        return None
    return data[0]


def fit_line(points):
    """The least-squares line ``y = intercept + slope × x`` through ``points`` ``[(x, y)]``: ``(slope, intercept,
    residuals)``, or None for fewer than two distinct ``x``."""
    xs = [x for x, _y in points]
    if len(set(xs)) < 2:
        return None
    n = len(points)
    mx, my = sum(xs) / n, sum(y for _x, y in points) / n
    slope = sum((x - mx) * (y - my) for x, y in points) / sum((x - mx) ** 2 for x in xs)
    intercept = my - slope * mx
    return slope, intercept, [y - (intercept + slope * x) for x, y in points]


def point_refusal(arm, point):
    """Why ``point`` may not run, or None, judged before anything is sent: the way from HOME to its start
    (``rg_h1_hold_home.pose_refusal``: the driver's limits and goal edge margin, every link box 20 mm above the table,
    with ``--tower-kit`` the driver's tower check, the claw open), then the close: its limit in the closing direction,
    inside the driver's limits and clear of its goal edge margin, every link box ``POSE_FLOOR_MARGIN_M`` above the
    table over the whole close, and with ``--tower-kit`` the driver's tower check clear for it, the claw as it moves."""
    d, fg = arm.driver, arm.geometry
    n = d["N_ARM_JOINTS"]
    refusal = rg.pose_refusal(arm, point.start[:n])
    if refusal is not None:
        return f"the way from HOME to the start: {refusal}"
    i, start = point.joint - 1, list(point.start)
    if point.direction * (point.limit - start[i]) <= 0:
        return (f"joint {point.joint}'s limit {point.limit} rad does not lie in its closing direction from "
                f"{start[i]} rad")
    (lo, hi), sign = d["JOINT_LIMITS_RAD"][i], d["JOINT_SIGNS"][i]
    if not lo <= point.limit <= hi:
        return f"joint {point.joint}'s limit {point.limit} rad lies outside the driver's limits [{lo}, {hi}]"
    if d["rad_to_command_tick"](point.limit, sign) != d["rad_to_tick"](point.limit, sign):
        return (f"joint {point.joint}'s limit {point.limit} rad lies within the driver's goal edge margin "
                f"({d['GOAL_EDGE_MARGIN_TICKS']} ticks off the tick seam)")
    end = close_target(point)
    depth = fg.swept_lowest_z(start[:n], end[:n], fg.V1)
    if depth is None:
        return "the driver's box model cannot place the close"
    if depth < rg.POSE_FLOOR_MARGIN_M:
        where = f"{1000 * depth:.1f} mm above" if depth >= 0.0 else f"{-1000 * depth:.1f} mm into"
        return (f"over the close a link box comes {where} the table (at least {1000 * rg.POSE_FLOOR_MARGIN_M:.0f} mm "
                "above it wanted)")
    if arm.tower_kit:
        verdict, _margin, part = fg.tower_glide_decision(start, end, d["ARM_PROFILE"], d["TOWER_WINDOW_RAD"])
        if verdict != fg.TOWER_CLEAR:
            return (f"the driver's tower check answers {verdict} for the close"
                    + ("" if part is None else f" (first at the {part})"))
    return None


def held_goal_tick(arm, sid):
    """The goal servo ``sid`` holds (register 42, read back as written), or None when it does not answer."""
    fb = arm.fb
    try:
        with arm.node._bus_lock:
            _error, data = arm.bus.read(sid, fb.REG_GOAL_POSITION, 2)
    except (fb.FeetechBusError, OSError):
        return None
    return fb.decode_sign_magnitude(fb.from_le16(data[0], data[1]), 15)


class _PushEnds(Exception):
    """The push stops here (``reason``); the press goes on, the servo holding its last goal."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class _StopRule(Exception):
    """A stop rule crossed: nothing moves and nothing is switched off any more."""


class Press:
    """One close at ``level`` on ``point``: the level written (``run``), the close, the hold, and their readings; then
    the limit back (``release_limit``). ``tick`` runs every loop period of the close and the hold, after the driver's
    read and before its goal write, so whatever it decides holds that period's goal back. ``tolerance``: the ticks a
    resting joint is found within (``rest_tolerance``)."""

    def __init__(self, arm, state, live, point, protection, close, level, tolerance):
        d = arm.driver
        self.arm, self.state, self.live, self.point, self.close, self.level = arm, state, live, point, close, level
        self.tolerance = tolerance
        self.index = point.joint - 1
        self.sid, self.sign = d["SERVO_IDS"][self.index], d["JOINT_SIGNS"][self.index]
        self.others = [sid for sid in d["SERVO_IDS"] if sid != self.sid]
        self.protection = protection
        self.max_torque = protection[self.sid]["max_torque_limit"]
        self.stop_ma = rg.stop_currents_ma()
        self.overload = {sid: rg.overload_permille(protection[sid]) for sid in rg.HEALTH_SERVOS}
        self.current_line = current_line(self.stop_ma[self.sid])
        self.phase, self.t0, self.time_limit_s = "close", None, math.inf
        self.rows, self.stop_rows = [], []
        self.trace = []              # (t_s, position rad, goal rad) of each reading the push was judged by
        self.last_fresh = {sid: 0.0 for sid in rg.HEALTH_SERVOS}
        self.base = self.lead0 = self.last = self.contact = self.goal_held_tick = self.refused = None
        self.limit_set = self.restored = self.gauge_text = self.let_off_tick = None
        self.limit_written = self.pressing = False      # a level write was sent; its goal may lead into the gauge
        self.missed, self.last_line, self.above_limit = 0, -1, 0
        self.ended_by = self.released = None             # released: None not tried, False short of the start

    # ── the close and the hold ──────────────────────────────────────────────
    def run(self):
        """The level written, the close, the hold. Nothing is pressed after a reset found now (every servo's
        Torque_Enable is read first), without a steady reading of the pressing servo, or when its Torque_Limit does
        not read back the level; a close refused before it moved holds nothing. ``_StopRule`` and anything else that
        ends them empties the rail first: nothing resumes the leg."""
        arm = self.arm
        found = rg._resets(arm, "before the close")
        if found:
            self.state.reset, self.ended_by = found, "reset"
            return
        self.base = steady_feedback(arm, self.sid, self.overload[self.sid])
        if self.base is None:
            self.ended_by = "unsteady"
            return
        self.limit_written = True
        self.limit_set = write_torque_limit(arm, self.sid, self.level)
        if self.limit_set != self.level:
            self.ended_by = "limit_not_set"
            return
        duration = close_duration(self.point)
        self.time_limit_s = CLOSE_TIME_FACTOR * (duration + 1.0)
        self.t0 = arm.time.monotonic()
        self.pressing = True
        try:
            glide = arm.glide_to(close_target(self.point), duration, on_tick=self.tick, from_held=True)
        except _PushEnds as end:
            arm.halt()
            self.ended_by = end.reason
            if self.contact is None and end.reason in ("saturated", "current", "stall"):
                self.contact = self.last[:1] + self.last[1:3]     # pressed before its lead grew: contact is here
        except BaseException:
            arm.halt()
            raise
        else:
            if not glide.ok and not glide.stopped:
                self.ended_by, self.refused = "refused", glide.message
                return
            self.ended_by = "limit" if glide.ok else "stopped"
        self.goal_held_tick = held_goal_tick(arm, self.sid)
        self.phase = "hold"
        arm.hold(HOLD_S, on_tick=self.tick)

    def _goal_tick(self):
        """The tick this period writes to the pressing servo (the leg's point now, clamped as ``_write_targets``
        clamps it), or the goal it holds after the push."""
        node, d = self.arm.node, self.arm.driver
        if self.phase != "close":
            return self.goal_held_tick
        with node._traj_lock:
            if not node._traj_points:
                return None
            q = d["interpolate_trajectory"](node._traj_points, self.arm.time.monotonic() - node._traj_start)
        lo, hi = d["JOINT_LIMITS_RAD"][self.index]
        return d["rad_to_command_tick"](max(lo, min(hi, q[self.index])), self.sign)

    def tick(self, arm, k, _t_s):
        d = arm.driver
        t = arm.time.monotonic() - self.t0
        goal = self._goal_tick()
        mine = arm.feedback(self.sid)
        other = arm.feedback(self.others[k % len(self.others)])
        torques = arm.torque_readings()
        crossings = []
        for h in (mine, other):
            self.rows.append([self.close, self.phase, round(t, 3), h.sid, int(h.ok), goal if h.sid == self.sid
                              else None, h.position_raw, h.load_raw, h.current_ma, h.temperature_c, h.status,
                              h.voltage_dv, h.torque_enable])
            if not h.ok:
                continue
            self.last_fresh[h.sid] = t
            crossings += [(h.sid, rule, value, text) for rule, value, text
                          in rg.stop_rule_crossings(h, self.stop_ma[h.sid], self.overload[h.sid])]
            if h.status & ~_NAMED_FLAG_BITS:
                crossings.append((h.sid, "status", h.status, f"servo {h.sid} status flags {h.status:#04x}"))
        crossings += [(sid, "torque_off", value, f"servo {sid} reads Torque_Enable {value} (a reset: it holds nothing)")
                      for sid, value in sorted(torques.items()) if value != 1]
        for sid in rg.HEALTH_SERVOS:
            silent = t - self.last_fresh[sid]
            if silent >= d["READ_FAIL_STOP_S"]:
                crossings.append((sid, "no_reading", round(silent, 3),
                                  f"servo {sid} no reading for {silent:.1f} s (a bus read failure)"))
        if arm.node._bus_fault:
            crossings.append((0, "bus_fault", 1, "the driver's bus-fault latch is up (its reads failed for a second)"))
        if crossings:
            self._stop(t, crossings)
        if mine.ok and abs(mine.load_raw) > self.limit_set:
            self.above_limit += 1
            if self.above_limit == 1:
                self.live.put(ABOVE_LIMIT.format(sid=self.sid, load=abs(mine.load_raw), limit=self.limit_set))
        q = None if not mine.ok else d["tick_to_rad"](mine.position_raw, self.sign)
        lead = None if q is None or goal is None else self.point.direction * (d["tick_to_rad"](goal, self.sign) - q)
        second = int(round(t, 6) // rg.LIVE_LINE_PERIOD_S)
        if second > self.last_line and q is not None:
            self.last_line = second
            self.live.put(self._line(t, mine, q, lead))
        if self.phase == "close":
            self._judge_push(t, mine, q, lead, goal)

    def _stop(self, t, crossings):
        """A stop rule: recorded, warned in capitals with the bell, a reset latched; the push (in the close) ends
        there, and ``_StopRule`` ends the session's motion."""
        seen, unique = set(), []
        for crossing in crossings:
            if crossing[:2] not in seen:
                seen.add(crossing[:2])
                unique.append(crossing)
        for _sid, rule, _value, text in unique:
            if rule == "torque_off" and self.state.reset is None:
                self.state.reset = text
        self.stop_rows += [[self.close, round(t, 3), sid, rule, value] for sid, rule, value, _text in unique]
        self.live.put(STOP_WARNING.format(crossed="; ".join(text for *_rest, text in unique),
                                          support=self.point.support))
        if self.phase == "close":
            self.ended_by = "stop_rule"
        raise _StopRule(unique[0][3])

    def _judge_push(self, t, mine, q, lead, goal):
        """Whether the push ends this period (``_PushEnds``), before its goal is written; contact noted."""
        if not mine.ok:
            self.missed += 1
            if self.missed >= UNREAD_LIMIT:
                raise _PushEnds("unread")
            return
        self.missed = 0
        if goal is None:
            return                    # the leg is off the rail: nothing more is written
        if self.lead0 is None:        # the lead when the close began, from the steady reading's position
            q0 = self.arm.driver["tick_to_rad"](self.base.position_raw, self.sign)
            self.lead0 = self.point.direction * (self.arm.driver["tick_to_rad"](goal, self.sign) - q0)
        self.trace.append((t, q, self.arm.driver["tick_to_rad"](goal, self.sign)))
        self.last = (t, mine, q, lead, goal)
        if self.contact is None and lead - self.lead0 >= CONTACT_LEAD_RAD:
            self.contact = (t, mine, q)
        if abs(mine.load_raw) >= self.level:     # saturated: a load a hair under it leaves the push to the stall
            raise _PushEnds("saturated")
        if abs(mine.current_ma) >= self.current_line:
            raise _PushEnds("current")
        if lead - self.lead0 >= STALL_LEAD_RAD:
            raise _PushEnds("stall")
        if t >= self.time_limit_s:
            raise _PushEnds("time")

    def let_off(self):
        """The press let off where the pressing joint stands (a Ctrl+C, an error or the end of input in the close or
        the hold), so a higher ``Torque_Limit`` never presses harder: its goal set to a steady reading by the driver's
        hold-still block (``_seed_goal_from_present_locked``'s: Goal = Present at the seed speed) and read back; after
        ``LET_OFF_S`` of the read loop, the joint ``unloaded`` at the level, no further into the close than
        ``tolerance`` ticks and backed away from it no more than the lead at the press's last reading and the
        jitter. The goal tick, or None: nothing more is written (no steady
        reading, a servo not reading ``Torque_Enable`` 1, no answer, a goal that does not read back, a judgement that
        fails)."""
        arm, fb, d = self.arm, self.arm.fb, self.arm.driver
        overload = self.overload[self.sid]
        h = steady_feedback(arm, self.sid, overload)
        if h is None or h.torque_enable != 1:
            return None
        try:
            with arm.node._bus_lock:
                arm.bus.write(self.sid, fb.REG_ACCELERATION, bytes([d["WRITE_ACCELERATION"]]) + fb.le16(h.position_raw)
                              + fb.le16(0) + fb.le16(d["SEED_SPEED_STEPS"]))
        except (fb.FeetechBusError, OSError):
            return None
        if held_goal_tick(arm, self.sid) != h.position_raw:
            return None
        arm.hold(LET_OFF_S)
        lead = 0.0 if self.last is None else max(0.0, self.last[3]) / d["RAD_PER_TICK"]
        rest = unloaded(arm, self.sid, overload, self.level)
        if rest is None:
            return None
        ahead = self.point.direction * self.sign * (rest.position_raw - h.position_raw)
        if ahead > self.tolerance or -ahead > lead + bench_arm.START_AGREE_TICKS:
            return None
        return h.position_raw

    def release_limit(self):
        """The limit back to Max_Torque_Limit (``restore_torque_limit``), the press let off first while it may still
        be on (``let_off``): None, or why the limit may still be the level (nothing more is written then)."""
        if self.pressing:
            self.let_off_tick = self.let_off()
            if self.let_off_tick is None:
                return (f"the press was not let off (no steady reading of servo {self.sid} with its torque on, a goal "
                        "that did not read back, a load still near its level, or a joint that went further into the "
                        "close or backed away more than the press's lead)")
            self.pressing = False
        self.restored = restore_torque_limit(self.arm, self.sid, self.max_torque)
        if self.restored != self.max_torque:
            return f"servo {self.sid} read back {self.restored}, not {self.max_torque} (or its torque was not on)"
        return None

    def free_close_permille(self):
        """The load the joint needs to turn: the median size of its load over the close before contact (all of it
        without one), or None."""
        until = math.inf if self.contact is None else self.contact[0]
        free = [abs(r[7]) for r in self.rows if r[3] == self.sid and r[4] and r[1] == "close" and r[2] < until]
        return statistics.median(free) if free else None

    def _line(self, t, h, q, lead):
        ahead = "?" if lead is None else f"{1000 * lead:+.1f} mrad"
        return (f"{t:5.1f} s {self.phase} | joint {self.point.joint} {q:+.3f} rad, its goal {ahead} ahead | load "
                f"{h.load_raw / 10:+.0f} % (its limit {self.level / 10:.0f} %) | {abs(h.current_ma) / 1000:.2f} A | "
                f"{h.temperature_c} °C")

    # ── what the record keeps ───────────────────────────────────────────────
    def gravity_closing_nm(self, q):
        """Gravity's torque on the pressing joint with it at ``q`` (N·m, the CAD masses, ``holding_torques``), in the
        closing direction: positive helps the close. None for the claw."""
        if not 2 <= self.point.joint <= 4:
            return None
        pose = list(self.point.start[:5])
        pose[self.index] = q
        return round(self.point.direction * gravity.holding_torques(self.arm.geometry, pose)[self.point.joint - 2], 4)

    def press_permille(self):
        """The press the servo measured: the median size of its load over the hold, or None."""
        hold = [abs(r[7]) for r in self.rows if r[3] == self.sid and r[4] and r[1] == "hold"]
        return statistics.median(hold) if hold else None

    def summary(self, lever_mm, area_mm2):
        """The close in the record: its level, why the push ended, contact, the press, the stall evidence, the hold,
        gravity at contact, the limit set and restored, the gauge."""
        hold = [r for r in self.rows if r[3] == self.sid and r[4] and r[1] == "hold"]
        push = contact = None
        if self.last is not None:
            t, h, q, lead, goal = self.last
            push = {"t_s": round(t, 3), "position_tick": h.position_raw, "position_rad": round(q, 4),
                    "goal_tick": goal, "lead_rad": round(lead, 4), "load_permille": h.load_raw,
                    "current_ma": h.current_ma, "temperature_c": h.temperature_c}
        if self.contact is not None:
            t, h, q = self.contact
            contact = {"t_s": round(t, 3), "position_tick": h.position_raw, "position_rad": round(q, 4),
                       "load_permille": h.load_raw, "current_ma": h.current_ma}
        press = self.press_permille()
        gauge = b2_power._number(self.gauge_text or "")
        return {"close": self.close, "level_permille": self.level,
                "level_share_of_max": round(self.level / self.max_torque, 3), "ended_by": self.ended_by,
                "refused": self.refused,
                "baseline": None if self.base is None else {"position_tick": self.base.position_raw,
                                                            "load_permille": self.base.load_raw},
                "contact": contact, "push": push, "stall_evidence": self._stall_evidence(),
                "goal_held_tick": self.goal_held_tick,
                "hold": None if not hold else {
                    "samples": len(hold), "load_permille": {"min": min(r[7] for r in hold),
                                                            "median": statistics.median(r[7] for r in hold),
                                                            "max": max(r[7] for r in hold)},
                    "current_ma_max": max(abs(r[8]) for r in hold), "temperature_c_max": max(r[9] for r in hold),
                    "position_ticks": [min(r[6] for r in hold), max(r[6] for r in hold)]},
                "press_permille": press,
                "load_share_of_max_torque": None if press is None else round(press / self.max_torque, 3),
                "gravity_closing_nm_cad": None if self.contact is None else self.gravity_closing_nm(self.contact[2]),
                "torque_limit": {"set": self.level, "read_back": self.limit_set, "restored": self.restored},
                "load_above_limit_samples": self.above_limit, "let_off_tick": self.let_off_tick,
                "released": self.released, "gauge_text": self.gauge_text, "gauge_n": gauge,
                "torque_nm": None if gauge is None or lever_mm is None else round(gauge * lever_mm / 1000.0, 4),
                "pressure_n_per_cm2": None if gauge is None or not area_mm2 else round(gauge / (area_mm2 / 100.0), 2)}

    def _stall_evidence(self):
        """The lead at the push's end and its growth since the close began, and how far the joint and its goal moved
        in the closing direction over the push's last ``STALL_EVIDENCE_S``: a stall is a joint that stopped while its
        goal went on."""
        if not self.trace:
            return None
        t_end, q_end, g_end = self.trace[-1]
        t_from, q_from, g_from = next(e for e in reversed(self.trace) if t_end - e[0] >= STALL_EVIDENCE_S or
                                      e is self.trace[0])
        lead = self.last[3]
        return {"lead_rad": round(lead, 4), "lead_growth_rad": round(lead - self.lead0, 4),
                "over_s": round(t_end - t_from, 3),
                "advance_rad": round(self.point.direction * (q_end - q_from), 4),
                "goal_advance_rad": round(self.point.direction * (g_end - g_from), 4)}


def _fit(closes, max_torque, lever_mm, trip_ma, ma_per_permille):
    """The force typed against the press the servo measured, over every close with both (``fit_line``), extrapolated
    to ``max_torque`` with its prediction's standard error (from three points on) and to the load that draws the
    servo's ``trip_ma`` at ``ma_per_permille``; flagged when the presses span less than ``FIT_SPREAD_MIN``. None with a
    note when fewer than two levels have a reading — never a scale from one point."""
    points = [(c["press_permille"], c["gauge_n"]) for c in closes
              if c["press_permille"] is not None and c["gauge_n"] is not None]
    line = fit_line(points)
    if line is None:
        return None, "a fit needs at least two levels with a press and a reading"
    slope, intercept, residuals = line
    xs = [x for x, _y in points]
    n, mean = len(xs), sum(xs) / len(xs)
    at_max = intercept + slope * max_torque
    se = None
    if n > 2:
        spread_sq = sum((x - mean) ** 2 for x in xs)
        se = math.sqrt(sum(r * r for r in residuals) / (n - 2) * (1 + 1 / n + (max_torque - mean) ** 2 / spread_sq))
    spread = max(xs) / min(xs) if min(xs) > 0 else None
    spread_ok = spread is not None and spread >= FIT_SPREAD_MIN
    at_trip = None if not ma_per_permille else trip_ma / ma_per_permille
    return {"points": [[x, y] for x, y in points], "slope_n_per_permille": round(slope, 6),
            "intercept_n": round(intercept, 4), "residuals_n": [round(r, 4) for r in residuals],
            "at_max_torque_limit_n": round(at_max, 3), "max_torque_limit": max_torque,
            "at_max_torque_limit_se_n": None if se is None else round(se, 3),
            "at_max_torque_limit_nm": None if lever_mm is None else round(at_max * lever_mm / 1000.0, 4),
            "extrapolated_from_permille": [min(xs), max(xs)],
            "spread": None if spread is None else round(spread, 3), "spread_ok": spread_ok,
            "ma_per_permille": ma_per_permille, "trip_ma": round(trip_ma, 1),
            "at_trip_current_permille": None if at_trip is None else round(at_trip, 1),
            "at_trip_current_n": None if at_trip is None else round(intercept + slope * at_trip, 3),
            "note": None if spread_ok else (
                f"the presses span {'no' if spread is None else f'{spread:.2f} times'}, under {FIT_SPREAD_MIN:g} "
                "times: the extrapolation multiplies the gauge's noise")}, None


def hold_ma_per_permille(presses, sid, overload):
    """The current per per mille of load servo ``sid`` showed over every hold (the median, of the readings whose load
    is at least ``RATIO_FLOOR_FRACTION`` of its ``overload`` threshold), or None."""
    ratios = [abs(r[8]) / abs(r[7]) for press in presses for r in press.rows
              if r[3] == sid and r[4] and r[1] == "hold" and abs(r[7]) >= RATIO_FLOOR_FRACTION * overload]
    return round(statistics.median(ratios), 4) if ratios else None


def _stop_rules_record(arm):
    return {"current_ma": {str(sid): ma for sid, ma in rg.stop_currents_ma().items()},
            "fraction_of_trip": rg.STOP_CURRENT_FRACTION, "load_fraction_of_overload": rg.STOP_LOAD_FRACTION,
            "temperature_c": rg.BAR_TEMPERATURE_C, "voltage_dv_min": rg.STOP_VOLTAGE_DV, "flags": "any status bit",
            "torque_enable": "anything but 1", "no_reading_s": arm.driver["READ_FAIL_STOP_S"]}


def _parameters(arm, args, point):
    return {"point": point.name, "joint": point.joint, "direction": point.direction, "start_rad": list(point.start),
            "limit_rad": point.limit, "levels": args.levels, "repeats": args.repeats, "hold_s": HOLD_S,
            "level_top_fraction": LEVEL_TOP_FRACTION, "hold_load_factor": HOLD_LOAD_FACTOR,
            "level_floor_fraction": LEVEL_FLOOR_FRACTION, "current_fraction": CURRENT_FRACTION,
            "current_line_ma": {str(sid): current_line(ma) for sid, ma in rg.stop_currents_ma().items()},
            "rest_tolerance_factor": REST_TOLERANCE_FACTOR, "let_off_s": LET_OFF_S, "fit_spread_min": FIT_SPREAD_MIN,
            "close_peak_rad_s": CLOSE_PEAK_RAD_S, "close_duration_s": round(close_duration(point), 3),
            "close_time_factor": CLOSE_TIME_FACTOR, "stall_lead_rad": STALL_LEAD_RAD, "unread_limit": UNREAD_LIMIT,
            "contact_lead_rad": round(CONTACT_LEAD_RAD, 6), "stop_rules": _stop_rules_record(arm), "gauge": args.gauge,
            "tower_kit": arm.tower_kit, "port": args.port}


def _plan(arm, point, args):
    """What the operator reads before the question: the point, its close, the levels' rule, the stop rules."""
    rule = "=" * 100
    lines = [rule, f"PF-1 at the {point.name}: joint {point.joint} closes the gap, from {point.start[point.joint - 1]} "
             f"rad toward {point.limit} rad at most (start pose {point.start}).",
             f"{args.levels} levels of the servo's torque limit, each {args.repeats} time(s), the top one first: "
             f"from twice what the joint holds to {100 * LEVEL_TOP_FRACTION:.0f} % of its overload threshold and its "
             f"current line (read at the start pose). Each close takes up to {close_duration(point):.0f} s (peak "
             f"{CLOSE_PEAK_RAD_S} rad/s), presses until the servo gives all its limit lets it, holds {HOLD_S:g} s, "
             "lets the press off where the joint stands, restores the limit, backs off."]
    if 2 <= point.joint <= 4:
        lines.append(f"Gravity on joint {point.joint} by the CAD weight calculation, at most "
                     f"{cad_peak_nm(arm, point):.2f} N·m over the close; it helps the close.")
    lines += ["Stop rules (RG-H1's): a STOP RULE warning means switch the 12 V off; the script moves nothing after it.",
              f"When the 12 V goes off: {point.support[0].lower() + point.support[1:]}.",
              "Clamp the arm's base to the table first: the press pushes the arm.", rule]
    return "\n".join(lines)


def announcement(args):
    point = POINTS[args.point]
    home = bench_arm.HOME_ARM_RAD + (bench_arm.CLAW_OPEN_RAD,)
    there, close = rg._leg(home, point.start), [(list(point.start), 0.0), (close_target(point), close_duration(point))]
    return announce.Announcement(f"From HOME it goes to the {point.name}'s start pose. Then joint {point.joint} closes slowly on the gauge, {args.levels * args.repeats} "
                                 "times, each after a question of its own.", announce.claw(there, close), announce.ASKS, "pinch")


def run(arm, args, started_at, ask=keyboard.ask, script=__file__, out=None):
    """One PF-1 session on ``arm``; returns the verdict (``no_bar``). The point and the record's fixed fields are
    judged first, then one question, all before anything is sent to the arm; from the probe on, the record is written
    however the session ends. The session ends by where the arm is (``rg_h1_hold_home.ArmState``). ``out``: the stream of
    the session's lines (default stdout)."""
    point = POINTS[args.point]
    arm.support = point.support
    refusal = point_refusal(arm, point)
    if refusal is not None:
        raise SystemExit(f"--point {point.name}: {refusal}. Nothing was sent to the arm.")
    record.preflight(GATE, script, started_at=started_at, rig=record.rig(args),
                     parameters=_parameters(arm, args, point), notes=args.notes)
    print(_plan(arm, point, args), flush=True)
    keyboard.go(ask, announcement(args).question())
    probe = arm.probe()
    if not probe.ok:
        raise SystemExit(probe.message)
    protection = rg.servo_protection(arm)
    state = rg.ArmState(arm)
    state.measure()
    live = rg.LivePrinter(out)
    say, arm.node.say = arm.node.say, live.put        # the driver's lines too: none may stall a glide
    try:
        return _session(arm, args, started_at, script, ask, live, state, probe, protection, point)
    finally:
        live.close()
        arm.node.say = say


def _closing_prompt(arm, support):
    """The last question after the arm was left to the operator: while a servo holds, ``LEFT_PROMPT`` with the point's
    support; otherwise what the servos answer (``rg_h1_hold_home.left_line``), then the arm laid down."""
    line = rg.left_line(arm, None)
    return LEFT_PROMPT.format(support=support) if line is None else line + rg.LAY_DOWN


def _session(arm, args, started_at, script, ask, live, state, probe, protection, point):
    """``run`` from the first torque-on to the end."""
    d = arm.driver
    sid = d["SERVO_IDS"][point.joint - 1]
    max_torque = protection[sid]["max_torque_limit"]
    overload = rg.overload_permille(protection[sid])
    start_tick = d["rad_to_command_tick"](point.start[point.joint - 1], d["JOINT_SIGNS"][point.joint - 1])
    support = point.support

    def asked(prompt):
        live.flush()                 # the lines printed so far come before the question
        return ask(prompt)

    summary = {"point": point.name, "joint": point.joint, "servo": sid, "probe_notes": list(probe.notes),
               "tower_kit": arm.tower_kit, "energised_at_start": state.where == "away",
               "protection": {str(s): registers for s, registers in protection.items()},
               "overload_permille": {str(s): rg.overload_permille(p) for s, p in protection.items()},
               "levels_permille": [], "holding": None}
    presses, lever_text, area_text = [], None, None
    refused = refused_end = error = None
    interrupted = stopped = False
    try:
        refused = rg._to_start(state, "home", None, asked, live.put, announced=True)
        if refused is None and state.reset is None:
            glide = state.glide(home=False, target=point.start)
            if not glide.ok:
                refused = f"start: {glide.message}"
                live.put(glide.message)
        levels = []
        if refused is None and state.reset is None:
            base = steady_feedback(arm, sid, overload)
            if base is None:
                refused = f"no steady reading of servo {sid} at the start pose"
            else:
                holding = holding_permille(arm, point, base.load_raw)
                ratio = current_per_permille(base, overload)
                current_top = None if ratio is None else current_line(rg.stop_currents_ma()[sid]) / ratio
                levels = press_levels(protection[sid], holding, args.levels, current_top)
                sag = abs(base.position_raw - start_tick)
                tolerance = rest_tolerance(sag)
                summary["holding"] = {"load_at_start_permille": base.load_raw, "current_ma_at_start": base.current_ma,
                                      "ma_per_permille": None if ratio is None else round(ratio, 4),
                                      "cad_peak_nm": round(cad_peak_nm(arm, point), 4),
                                      "holding_permille": round(holding, 1),
                                      "current_top_permille": None if current_top is None else round(current_top, 1),
                                      "start_tick": start_tick, "start_sag_ticks": sag,
                                      "rest_tolerance_ticks": tolerance}
                summary["min_starting_torque_permille"] = min_starting_torque(arm, sid)
                summary["levels_permille"] = levels
                if not levels:
                    refused = (f"no level fits between twice what joint {point.joint} holds ({holding:.0f} per mille) "
                               f"and {100 * LEVEL_TOP_FRACTION:.0f} % of its overload threshold or its current line")
                    live.put(refused)
                    glide = state.glide(home=True)
                    summary["end_glide"] = {"ok": glide.ok, "message": glide.message}
                    if not glide.ok:
                        refused_end = glide
                else:
                    live.put(f"Servo {sid}: the levels {levels} per mille (of {max_torque}); it holds at most "
                             f"{holding:.0f} over the close.")
        if levels and refused is None:
            asked(point.setup + SETUP_END)
            lever_text = asked(LEVER_PROMPT).strip()
            area_text = asked(AREA_PROMPT).strip()
            # The top level first: its free travel measures the load the joint needs to turn, unsaturated, and the
            # other levels are spread again above twice it (a level under it would stall in free air).
            plan = [level for level in reversed(levels) for _repeat in range(args.repeats)]
            k = 0
            while k < len(plan):
                level, k = plan[k], k + 1
                keyboard.go(asked, CLOSE_PROMPT.format(k=k, n=len(plan), level=level, share=100 * level / max_torque))
                press = Press(arm, state, live, point, protection, k, level, tolerance)
                presses.append(press)
                try:
                    press.run()
                except _StopRule:
                    stopped = True
                    press.gauge_text = asked(STOPPED_PEAK_PROMPT.format(support=support)).strip()
                    break
                if press.ended_by in ("reset", "refused", "unsteady", "limit_not_set"):
                    refused = None if press.refused is None else f"close {k}: {press.refused}"
                    break
                # The release at the level: what stops it is pushed with no more than the press just measured.
                glide = state.glide(home=False, target=point.start, from_held=True)
                rest = unloaded(arm, sid, overload, press.level) if glide.ok else None
                if glide.ok and (rest is None or abs(rest.position_raw - start_tick) > tolerance):
                    # The pressing joint, the claw too, found at the start (ArmState's 0.30 rad is the arm joints'),
                    # and free there: a block inside the tolerance would get the whole cap once it goes back up.
                    glide = bench_arm.Glide(False, f"stopped before its end: joint {point.joint} "
                                            + ("does not read steady with its load under "
                                               f"{100 * LET_OFF_LOAD_FRACTION:.0f} % of the level" if rest is None
                                               else f"reads {rest.position_raw}, not within {tolerance} ticks of the "
                                               f"start's {start_tick}"), glide.start, glide.floor_depth_m, glide.tower,
                                            True)
                press.released = glide.ok
                if not glide.ok:
                    refused = f"release {k}: {glide.message}"
                    live.put(glide.message)
                    break
                press.pressing = False
                why = press.release_limit()
                if why is not None:
                    refused = f"release {k}: {why}"
                    live.put(refused)
                    break
                press.gauge_text = asked(PEAK_PROMPT.format(k=k)).strip()
                if k == 1:
                    free = press.free_close_permille()
                    summary["free_close_load_permille"] = free
                    if free is not None and free > holding:
                        levels = press_levels(protection[sid], free, args.levels, current_top)
                        summary["levels_permille"] = levels
                        plan = plan[:1] + [level for level in reversed(levels) for _repeat in range(args.repeats)][1:]
                        live.put(f"Servo {sid} needs {free:g} per mille to turn: " + (
                            f"the levels {levels} per mille" if levels else "no other level fits above twice that"))
            else:
                announce.by_hand(asked, HOME_PROMPT, "It glides back to HOME in 3 s.", "home")
                glide = state.glide(home=True)
                summary["end_glide"] = {"ok": glide.ok, "message": glide.message}
                if not glide.ok:
                    refused_end = glide
                    live.put(glide.message)
    except KeyboardInterrupt:
        interrupted = True
    except BaseException as exc:  # noqa: BLE001 - every way out ends by where the arm is, then is raised again
        error = exc

    # The end, by where the arm is (rg_h1_hold_home._session's): first the pressing servo's limit restored, then the
    # operator's 12 V switch is told, before the record; at HOME is a fresh reading's. A step that fails keeps its
    # exception, a Ctrl+C is held while the arm is read and the record written; each is raised once the record is
    # written.
    late = []

    def later(step, fallback=None):
        try:
            return step()
        except BaseException as exc:  # noqa: BLE001 - the record comes first, the exception after it
            late.append(exc)
            return fallback

    def take_late():
        nonlocal interrupted, error
        for exc in late:
            if isinstance(exc, KeyboardInterrupt):
                interrupted = True
            elif error is None:
                error = exc
        late.clear()

    def restore_last():
        """The last close's limit, if a level was written and the limit not restored yet: after a stop rule, a reset
        or a release that did not reach the start left low and named (nothing is written then); otherwise back as
        ``Press.release_limit`` does it, said in capitals when it cannot be."""
        press = presses[-1] if presses else None
        if press is None or not press.limit_written or press.restored == max_torque:
            return
        low = ("nothing is written after a stop rule" if stopped
               else "nothing is sent after a servo reset" if state.reset is not None
               else "the release did not end free at the start, so it pushes on what stopped it with no more than that"
               if press.released is False else None)
        if low is not None:
            live.put(LIMIT_LEFT.format(sid=sid, value=press.level, why=low))
            return
        why = press.release_limit()
        if why is not None:
            live.put(LIMIT_UNKNOWN.format(sid=sid, value=press.level, why=why))

    left = "the end did not finish"     # until the end decides: no question before a torque-off
    tables, parameters, summary_error, folder = {}, {}, None, None

    def write():
        return record.write_record(GATE, script, started_at=started_at, rig=record.rig(args), firmware=None,
                                   parameters=parameters, summary=summary, proposed_bar={}, verdict="no_bar",
                                   raw_tables=tables, notes=args.notes, records_dir=args.records_dir)

    with record.signals_held(late):
        try:
            later(restore_last)
            later(lambda: state.at_end(d["HOME_JOINTS_RAD"]))
            take_late()
            left = None
            if state.reset is not None:
                left = f"servo reset: {state.reset}"
                live.put(RESET_LEFT.format(reset=state.reset, support=support))
            elif stopped and state.where != "limp":
                left = "a stop rule crossed: the arm is left to the 12 V switch"
                live.put(later(lambda: rg.left_line(arm, STOPPED_LEFT.format(support=support)),
                               STOPPED_LEFT.format(support=support)))
            elif state.where == "unread":
                left = "no reading of the arm at the end"
                live.put(later(lambda: rg.left_line(arm, LEFT_UNREAD.format(support=support)),
                               LEFT_UNREAD.format(support=support)))
            elif state.where == "away":
                left = ("Ctrl+C away from HOME" if interrupted
                        else f"error away from HOME: {type(error).__name__}: {error}" if error is not None
                        else "the glide back to HOME was refused" if refused_end is not None
                        else f"refused away from HOME: {refused}" if refused is not None
                        else "energised away from HOME at the end")
                live.put(later(lambda: rg.left_line(arm, LEFT_AWAY.format(support=support)),
                               LEFT_AWAY.format(support=support)))
            take_late()
            summary.update(interrupted=interrupted, left_energised=left, reset=state.reset, refused=refused,
                           error=None if error is None else f"{type(error).__name__}: {error}")
            # A defect from here to the record loses neither the record nor its raw tables.
            try:
                tables.update(press=(PRESS_HEADER, [row for press in presses for row in press.rows]),
                              stop_rules=(STOP_HEADER, [row for press in presses for row in press.stop_rows]))
                parameters = _parameters(arm, args, point)
                lever_mm = b2_power._number(lever_text or "")
                area_mm2 = b2_power._number(area_text or "")
                closes = [press.summary(lever_mm, area_mm2) for press in presses]
                fit, note = _fit(closes, max_torque, lever_mm, rg.stop_currents_ma()[sid] / rg.STOP_CURRENT_FRACTION,
                                 hold_ma_per_permille(presses, sid, overload))
                stop_rows = tables["stop_rules"][1]
                summary.update(lever_text=lever_text, lever_mm=lever_mm, area_text=area_text, area_mm2=area_mm2,
                               closes=closes, gauge_n=[c["gauge_n"] for c in closes], fit=fit, fit_note=note,
                               stop_rules={"crossings": len(stop_rows), "first": stop_rows[0] if stop_rows else None})
            except BaseException as exc:  # noqa: BLE001 - the record and its raw tables come first, the defect after
                summary_error = exc
                summary["summary_error"] = f"{type(exc).__name__}: {exc}"
        except BaseException as exc:  # noqa: BLE001 - a step that failed outside ``later``: the record all the same
            late.append(exc)
            if left == "the end did not finish":
                live.put(later(lambda: rg.left_line(arm, LEFT_UNREAD.format(support=support)),
                               LEFT_UNREAD.format(support=support)))
        finally:
            folder = later(write)

    # At HOME the question comes after the record, and only its answer lets the torque go off on the way out.
    if left is None and state.where == "home" and state.reset is None and not stopped:
        later(lambda: bench_arm.ask_then_release(arm, asked))
    live.put(f"verdict by script: no_bar (the owner sets the reference)\nrecord: {folder or 'none written'}")
    take_late()
    if left is not None and error is None and not interrupted:
        asked(_closing_prompt(arm, support))
    if error is not None:
        raise error
    if interrupted:
        raise KeyboardInterrupt
    if summary_error is not None:
        raise summary_error
    return "no_bar"


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    bench_bus.add_port_arguments(ap)
    ap.add_argument("--point", choices=sorted(POINTS), required=True, help="the pinch point measured in this run")
    ap.add_argument("--levels", type=int, default=LEVELS,
                    help=f"torque-limit levels pressed at ({LEVELS_MIN} to {LEVELS_MAX})")
    ap.add_argument("--repeats", type=int, default=REPEATS, help="closes at each level")
    ap.add_argument("--gauge", default="unknown", help="the force gauge: model, range, resolution (recorded)")
    ap.add_argument("--tower-kit", action="store_true",
                    help="the camera tower kit is mounted: every move is also judged by the driver's tower check")
    record.add_rig_arguments(ap)
    args = ap.parse_args(argv)
    if not LEVELS_MIN <= args.levels <= LEVELS_MAX:
        ap.error(f"--levels takes {LEVELS_MIN} to {LEVELS_MAX}")
    if args.repeats < 1 or args.levels * args.repeats > CLOSES_MAX:
        ap.error(f"--repeats takes 1 or more, and --levels × --repeats at most {CLOSES_MAX} closes")
    return args


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    bench_bus.require_bench(args)
    started_at = record.utc_now()
    arm = bench_arm.protect(bench_arm.BenchArm(bench_bus.open_servos(args.port, bench_bus.ARM_IDS), tower_kit=args.tower_kit))
    try:
        with arm:
            verdict = run(arm, args, started_at)
    except (KeyboardInterrupt, EOFError):
        return 130
    return 0 if verdict == "no_bar" else 1


if __name__ == "__main__":
    sys.exit(main())
