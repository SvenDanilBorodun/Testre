# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench PF-1: the V1's quasi-static pinch force at the claw, the elbow and the shoulder, at today's EEPROM limits
(E2E-13; SPEC P14b's gate; owner decision D-20261215-kits-ship-measure-later).

Today's driver on the plain adapter (``lib/bench_arm``), one ``--point`` a run: the probe, each servo's protection
registers (``rg_h1_hold_home.servo_protection``), the energise and the HOME glide exactly as the product's activation
does them (``rg_h1_hold_home._to_start``: the driver's floor check, with ``--tower-kit`` its tower check), then a
program leg to the point's start pose, the gap open. The operator fixes a digital force gauge in the gap
(``Point.setup`` says where and how) and measures the lever; then, ``--repeats`` times (3):

- the close: the gap closes slowly along the server's quintic (peak ``CLOSE_PEAK_RAD_S``) with the driver's own goal
  writes at its 50 Hz pace (``BenchArm.glide_to``, the way B2c drives a joint into its fixture), toward the point's
  limit, which lies beyond the gauge. Every period, before its goal write (``Press.tick``): the pressing servo's
  position, load, current, temperature, flags and Torque_Enable, one other servo's in turn, and every servo's
  Torque_Enable. The push stops — the rail is emptied, so the servo holds its last goal, pressed on the gauge — at the
  first of: its load changed since the close began by ``PRESS_FRACTION`` of its own overload threshold, its current at
  ``PRESS_FRACTION`` of the over-current trip, the stall (its goal leading it by ``STALL_LEAD_RAD`` more than when
  the close began), the limit, the time limit, or ``UNREAD_LIMIT`` readings of it missed in a row;
- the hold: ``HOLD_S`` with no goal written, read every period;
- the release: a program leg back to the start pose, the gap open; then the gauge's peak, typed in newtons.

The stop rules are RG-H1's (``rg_h1_hold_home.stop_rule_crossings``), on every reading of the close and the hold: a
current above 90 % of the trip, a load above 90 % of the servo's own overload threshold, above 60 °C, a voltage below
10.8 V, any status flag, Torque_Enable other than 1 (a reset), no reading of a servo for a second, the driver's
bus-fault latch. On one the push stops where it is, the terminal beeps the warning in capitals, and nothing moves or
is switched off any more: the operator's 12 V switch ends it (owner OQ-FV-1).

The session ends as RG-H1's does (``rg_h1_hold_home.ArmState``; owner Q3): by where the arm is, never by what ended
it. It keeps every torque-off to itself; after the last repeat the operator takes the gauge out of the way and the
driver's HOME glide brings the arm back; at HOME, read afresh, the record is written, then only an answer to the
question before the torque-off lets it go off; anywhere else, after a reset or a stop rule, the arm stays energised,
said in capitals. The record is written before any exception ends the session, a Ctrl+C held meanwhile.

No bar: the record carries the forces typed, the lever, the servo traces, the stall evidence and the thresholds; the
owner sets the reference (ISO/TS 15066 Annex A's quasi-static hand and finger limits are an adult's).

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
from lib import bench_arm, bench_bus, record  # noqa: E402

GATE = "PF-1"
REPEATS = 3
# At most this many: with every close running to its time limit, a run's raw tables are 2.42 MB with every field at
# its full range in the tool's own row format (0.41 MB with realistic data), 2.17 times under the record's 5 MiB cap.
REPEATS_MAX = 10
# A contact that lasts beyond this is quasi-static, a clamping (ISO/TS 15066's split, as Kirschner et al. 2022 quote
# it); the press is held, with no goal written, six times as long: at least twice it (the owner's rule for every
# bound), short of any heating the trace would show.
QUASI_STATIC_S = 0.5
HOLD_S = 3.0
# The push ends once the pressing servo's load has changed by this share of ITS overload threshold since the close
# began (the change, so the line means the same torque on the gauge whether gravity helps the close or resists it), or
# its current reaches this share of the over-current trip; the stop rules sit at rg.STOP_LOAD_FRACTION and
# rg.STOP_CURRENT_FRACTION (90 %). Every goal tick moves the press in one step (the goal register is a whole tick), so
# the push can end up to one tick past its line: the 30 % between the lines is twice that step for a servo whose
# output rises up to 96 per mille a tick (the arm's 640 threshold) or 18 (the claw's 120) — the simulated gauge's
# stiffness; nothing has measured the real one yet. A stiffer servo crosses the stop line and the run stops there. The
# stop line judges the whole output, and gravity helps every point's close (or is absent, at the claw), so the press
# first unloads what the servo held: test_native_bench_pf1.py holds the points to that.
PRESS_FRACTION = 0.6
# The close's peak speed (the quintic's 15/8 × travel / duration): 0.6 mrad a 50 Hz period, under the 1.5 mrad of one
# tick, so the push is judged at every tick of the goal; a few millimetres a second at the levers a gauge fits.
CLOSE_PEAK_RAD_S = 0.03
# The stall: the goal leading the joint by this much more than when the close began — the joint stopped while its
# goal went on. It bounds the wind-up: no goal ever leads the joint further (a gauge that slips lets it jump that far).
STALL_LEAD_RAD = 0.05
# The close's time limit: this many times the leg's duration and the second the write loop keeps a finished leg.
CLOSE_TIME_FACTOR = 2.0
# Missed readings of the pressing servo in a row that end the push: one dropped reply is a normal event (the driver's
# POST_ENERGISE_READ_ATTEMPTS), and the goal advances unjudged for at most that one period.
UNREAD_LIMIT = 2
# The stall evidence: how far the joint and its goal moved over the push's last half second.
STALL_EVIDENCE_S = 0.5
# Every status bit is a stop rule: those RG-H1 names (rg.FLAGS) and any other.
_NAMED_FLAG_BITS = sum(rg.FLAGS)
PRESS_HEADER = ["repeat", "phase", "t_s", "sid", "ok", "goal_tick", "position_tick", "load_permille", "current_ma",
                "temperature_c", "status", "voltage_dv", "torque_enable"]
STOP_HEADER = ["repeat", "t_s", "sid", "rule", "value"]


@dataclass(frozen=True)
class Point:
    """One pinch point: ``joint`` (1–6, 6 the claw) closes the gap moving in ``direction`` (+1: toward a larger
    value); ``start`` (five arm joints and the claw, radians) holds the gap open, and the close never commands the
    joint past ``limit``. ``setup`` tells the operator where the gauge goes and how."""
    name: str
    joint: int
    direction: int
    start: tuple
    limit: float
    setup: str


_FIXED = "in a vise or clamped to a stand on the table, never held by hand"
# Each start and close is judged before anything is sent (``point_refusal``) and by the server's self-collision model
# in test_native_bench_pf1.py. Only the closing joint moves; the claw stays open as the activation leaves it.
# - claw: from HOME it closes toward its own close command (object_catalog._FIXED_CATALOG_V1's 0.05);
# - elbow: the upper arm upright, the forearm level, the claw tilted back (joint 4 1.0, which keeps it off the table);
#   the forearm swings down in front of the upper arm to 0.8, 44° below level, every link box 43.7 mm above the table;
# - shoulder: the upper arm upright, the forearm raised (2.6) and the claw tilted back (1.5, which keeps the tower
#   check clear); it leans forward toward the base to 2.0, where the upper arm's box stays 13.6 mm off the base's.
POINTS = {point.name: point for point in (
    Point("claw", 6, -1, bench_arm.HOME_ARM_RAD + (bench_arm.CLAW_OPEN_RAD,), bench_arm.CLAW_CLOSED_RAD,
          "Claw: the arm stands at HOME with the claw open. Fix the gauge " + _FIXED + ", its flat head between the "
          "blades against the inner face of the blade the claw servo turns, about 10 mm from that blade's tip, its "
          "axis at right angles to the blade. The other blade must close past the gauge without touching it."),
    Point("elbow", 3, -1, (0.0, 1.5708, 1.5708, 1.0, 0.0, bench_arm.CLAW_OPEN_RAD), 0.8,
          "Elbow: the upper arm stands upright, the forearm points level forward. Fix the gauge " + _FIXED + ", "
          "under the forearm, its flat head pointing up about 10 mm below the forearm's underside, as near the elbow "
          "as it fits, its axis vertical. The forearm swings down onto it."),
    Point("shoulder", 2, 1, (0.0, 1.5708, 2.6, 1.5, 0.0, bench_arm.CLAW_OPEN_RAD), 2.0,
          "Shoulder: the upper arm stands upright, the forearm raised. Fix the gauge " + _FIXED + ", in front of the "
          "upper arm, its flat head pointing back at the upper arm's front face about 10 mm from it, above the "
          "shoulder axis, its axis level. The upper arm leans forward onto it."),
)}
CONFIRM = "Press Enter to go on (the arm energises, glides to HOME, then to the {name} start pose), or Ctrl+C to stop "
SETUP_END = " Then hands clear of the gap, and press Enter "
LEVER_PROMPT = ("The lever: from the closing joint's axis to the centre of the gauge's head, in mm (Enter: not "
                "measured) ")
CLOSE_PROMPT = ("Repeat {k} of {n}: the gauge zeroed and in peak mode, hands clear of the gap, a hand at the 12 V "
                "switch. Press Enter to close ")
PEAK_PROMPT = "Repeat {k}: the gauge's peak in newtons (Enter: no reading) "
STOPPED_PEAK_PROMPT = ("After the stop rule: a hand under the forearm, switch the 12 V off first. Then the gauge's "
                       "peak in newtons (Enter: no reading) ")
HOME_PROMPT = ("Done: take the gauge and its holder out of the arm's way, hands clear, then press Enter: the arm "
               "glides back to HOME ")


def close_target(point):
    """The close's end: the start pose with the closing joint at its limit."""
    target = list(point.start)
    target[point.joint - 1] = point.limit
    return target


def close_duration(point):
    """The close's duration: the quintic whose peak speed is ``CLOSE_PEAK_RAD_S`` over the travel to the limit."""
    travel = abs(point.limit - point.start[point.joint - 1])
    return bench_arm.QUINTIC_PEAK_VELOCITY_FACTOR * travel / CLOSE_PEAK_RAD_S


def press_lines(overload_permille, stop_ma):
    """``(load change per mille, current mA)`` that end the push, for a servo with the overload threshold
    ``overload_permille`` and the stop current ``stop_ma`` (``rg.stop_currents_ma``'s, 90 % of its trip)."""
    return PRESS_FRACTION * overload_permille, PRESS_FRACTION * stop_ma / rg.STOP_CURRENT_FRACTION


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
    """One repeat on ``point``: the close (``run``), the hold, and their readings. ``tick`` runs every loop period of
    both, after the driver's read and before its goal write, so whatever it decides holds that period's goal back."""

    def __init__(self, arm, state, live, point, protection, repeat):
        d = arm.driver
        self.arm, self.state, self.live, self.point, self.repeat = arm, state, live, point, repeat
        self.index = point.joint - 1
        self.sid, self.sign = d["SERVO_IDS"][self.index], d["JOINT_SIGNS"][self.index]
        self.others = [sid for sid in d["SERVO_IDS"] if sid != self.sid]
        self.protection = protection
        self.stop_ma = rg.stop_currents_ma()
        self.overload = {sid: rg.overload_permille(protection[sid]) for sid in rg.HEALTH_SERVOS}
        self.load_line, self.current_line = press_lines(self.overload[self.sid], self.stop_ma[self.sid])
        self.phase, self.t0, self.time_limit_s = "close", None, math.inf
        self.rows, self.stop_rows = [], []
        self.trace = []              # (t_s, position rad, goal rad) of each reading the push was judged by
        self.last_fresh = {sid: 0.0 for sid in rg.HEALTH_SERVOS}
        self.lead0 = self.load0 = self.last = self.goal_held_tick = self.refused = self.gauge_text = None
        self.missed, self.last_line = 0, -1
        self.ended_by, self.released = None, False

    # ── the close and the hold ──────────────────────────────────────────────
    def run(self):
        """The close, then the hold. No close after a reset found now (every servo's Torque_Enable is read first); a
        close refused before it moved (the bench's own glide checks) holds nothing. ``_StopRule`` and anything else
        that ends them empties the rail first: nothing resumes the leg."""
        arm = self.arm
        found = rg._resets(arm, "before the close")
        if found:
            self.state.reset, self.ended_by = found, "reset"
            return
        duration = close_duration(self.point)
        self.time_limit_s = CLOSE_TIME_FACTOR * (duration + 1.0)
        self.t0 = arm.time.monotonic()
        try:
            glide = arm.glide_to(close_target(self.point), duration, on_tick=self.tick)
        except _PushEnds as end:
            arm.halt()
            self.ended_by = end.reason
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
            self.rows.append([self.repeat, self.phase, round(t, 3), h.sid, int(h.ok), goal if h.sid == self.sid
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
        self.stop_rows += [[self.repeat, round(t, 3), sid, rule, value] for sid, rule, value, _text in unique]
        self.live.put(rg.STOP_WARNING.format("; ".join(text for *_rest, text in unique)))
        if self.phase == "close":
            self.ended_by = "stop_rule"
        raise _StopRule(unique[0][3])

    def _judge_push(self, t, mine, q, lead, goal):
        """Whether the push ends this period (``_PushEnds``), before its goal is written."""
        if not mine.ok:
            self.missed += 1
            if self.missed >= UNREAD_LIMIT:
                raise _PushEnds("unread")
            return
        self.missed = 0
        if goal is None:
            return                    # the leg is off the rail: nothing more is written
        if self.lead0 is None:
            self.lead0, self.load0 = lead, mine.load_raw
        self.trace.append((t, q, self.arm.driver["tick_to_rad"](goal, self.sign)))
        self.last = (t, mine, q, lead, goal)
        if abs(mine.load_raw - self.load0) >= self.load_line:
            raise _PushEnds("load")
        if abs(mine.current_ma) >= self.current_line:
            raise _PushEnds("current")
        if lead - self.lead0 >= STALL_LEAD_RAD:
            raise _PushEnds("stall")
        if t >= self.time_limit_s:
            raise _PushEnds("time")

    def _line(self, t, h, q, lead):
        ahead = "?" if lead is None else f"{1000 * lead:+.1f} mrad"
        change = "" if self.load0 is None else f", {(h.load_raw - self.load0) / 10:+.0f} % since the close began"
        return (f"{t:5.1f} s {self.phase} | joint {self.point.joint} {q:+.3f} rad, its goal {ahead} ahead | load "
                f"{h.load_raw / 10:+.0f} %{change} (the push ends at {self.load_line / 10:.0f} %) | "
                f"{abs(h.current_ma) / 1000:.2f} A | {h.temperature_c} °C")

    # ── what the record keeps ───────────────────────────────────────────────
    def summary(self, lever_mm):
        """The repeat in the record: why the push ended, the press then, the stall evidence, the hold, the gauge."""
        mine = [r for r in self.rows if r[3] == self.sid and r[4]]
        hold = [r for r in mine if r[1] == "hold"]
        push = None
        if self.last is not None:
            t, h, q, lead, goal = self.last
            push = {"t_s": round(t, 3), "position_tick": h.position_raw, "position_rad": round(q, 4),
                    "goal_tick": goal, "lead_rad": round(lead, 4), "load_permille": h.load_raw,
                    "load_change_permille": h.load_raw - self.load0, "current_ma": h.current_ma,
                    "temperature_c": h.temperature_c,
                    "load_share_of_max_torque": round(abs(h.load_raw) / self.protection[self.sid]["max_torque_limit"],
                                                      3)}
        gauge = b2_power._number(self.gauge_text or "")
        return {"repeat": self.repeat, "ended_by": self.ended_by, "refused": self.refused, "push": push,
                "stall_evidence": self._stall_evidence(), "goal_held_tick": self.goal_held_tick,
                "hold": None if not hold else {
                    "samples": len(hold), "load_permille": {"min": min(r[7] for r in hold),
                                                            "median": statistics.median(r[7] for r in hold),
                                                            "max": max(r[7] for r in hold)},
                    "current_ma_max": max(abs(r[8]) for r in hold), "temperature_c_max": max(r[9] for r in hold),
                    "position_ticks": [min(r[6] for r in hold), max(r[6] for r in hold)]},
                "gravity_nm_cad": self._gravity(), "released": self.released, "gauge_text": self.gauge_text,
                "gauge_n": gauge,
                "torque_nm": None if gauge is None or lever_mm is None else round(gauge * lever_mm / 1000.0, 4)}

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

    def _gravity(self):
        """Gravity's torque on the pressing joint where the push ended (N·m, toward a larger value; the CAD weight
        calculation's central masses, ``rg_h1_hold_home.holding_torques``); None for the claw."""
        if self.last is None or not 2 <= self.point.joint <= 4:
            return None
        pose = list(self.point.start[:self.arm.driver["N_ARM_JOINTS"]])
        pose[self.index] = self.last[2]
        return round(rg.holding_torques(self.arm.geometry, pose)[self.point.joint - 2], 4)


def _stop_rules_record(arm):
    return {"current_ma": {str(sid): ma for sid, ma in rg.stop_currents_ma().items()},
            "fraction_of_trip": rg.STOP_CURRENT_FRACTION, "load_fraction_of_overload": rg.STOP_LOAD_FRACTION,
            "temperature_c": rg.BAR_TEMPERATURE_C, "voltage_dv_min": rg.STOP_VOLTAGE_DV, "flags": "any status bit",
            "torque_enable": "anything but 1", "no_reading_s": arm.driver["READ_FAIL_STOP_S"]}


def _parameters(arm, args, point, lines=None):
    return {"point": point.name, "joint": point.joint, "direction": point.direction, "start_rad": list(point.start),
            "limit_rad": point.limit, "repeats": args.repeats, "hold_s": HOLD_S, "press_fraction": PRESS_FRACTION,
            "press_lines": None if lines is None else {"load_change_permille": lines[0], "current_ma": lines[1]},
            "close_peak_rad_s": CLOSE_PEAK_RAD_S, "close_duration_s": round(close_duration(point), 3),
            "close_time_factor": CLOSE_TIME_FACTOR, "stall_lead_rad": STALL_LEAD_RAD, "unread_limit": UNREAD_LIMIT,
            "stop_rules": _stop_rules_record(arm), "gauge": args.gauge, "tower_kit": arm.tower_kit, "port": args.port}


def _plan(arm, point, args):
    """What the operator reads before the question: the point, its close, why the push ends, the stop rules."""
    rule = "=" * 100
    lines = [rule, f"PF-1 at the {point.name}: joint {point.joint} closes the gap, from {point.start[point.joint - 1]} "
             f"rad toward {point.limit} rad at most (start pose {point.start}).",
             f"Each close takes up to {close_duration(point):.0f} s (peak {CLOSE_PEAK_RAD_S} rad/s); the push stops at "
             f"a load change of {100 * PRESS_FRACTION:.0f} % of the servo's overload threshold, a current of "
             f"{100 * PRESS_FRACTION:.0f} % of its trip, a goal {STALL_LEAD_RAD} rad further ahead of the joint than "
             f"at the start, or the limit; then {HOLD_S:g} s held, then released. {args.repeats} repeats."]
    if 2 <= point.joint <= 4:
        at = []
        for value in (point.start[point.joint - 1], point.limit):
            pose = list(point.start[:arm.driver["N_ARM_JOINTS"]])
            pose[point.joint - 1] = value
            at.append(rg.holding_torques(arm.geometry, pose)[point.joint - 2])
        lines.append(f"Gravity on joint {point.joint} by the CAD weight calculation: {at[0]:+.2f} N·m at the start, "
                     f"{at[1]:+.2f} N·m at the limit (positive: toward a larger value).")
    lines += ["Stop rules (RG-H1's): a STOP RULE warning means switch the 12 V off; the script moves nothing after it.",
              "Clamp the arm's base to the table first: the press pushes the arm.", rule]
    return "\n".join(lines)


def run(arm, args, started_at, ask=input, script=__file__, out=None):
    """One PF-1 session on ``arm``; returns the verdict (``no_bar``). The point and the record's fixed fields are
    judged first, then one question, all before anything is sent to the arm; from the probe on, the record is written
    however the session ends. The session keeps every torque-off to itself (``leave_energised``, first) and ends by
    where the arm is (``rg_h1_hold_home.ArmState``). ``out``: the stream of the session's lines (default stdout)."""
    arm.leave_energised()
    point = POINTS[args.point]
    refusal = point_refusal(arm, point)
    if refusal is not None:
        raise SystemExit(f"--point {point.name}: {refusal}. Nothing was sent to the arm.")
    record.preflight(GATE, script, started_at=started_at, rig=record.rig(args),
                     parameters=_parameters(arm, args, point), notes=args.notes)
    print(_plan(arm, point, args), flush=True)
    ask(CONFIRM.format(name=point.name))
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


def _session(arm, args, started_at, script, ask, live, state, probe, protection, point):
    """``run`` from the first torque-on to the end."""
    d = arm.driver
    sid = d["SERVO_IDS"][point.joint - 1]
    lines = press_lines(rg.overload_permille(protection[sid]), rg.stop_currents_ma()[sid])

    def asked(prompt):
        live.flush()                 # the lines printed so far come before the question
        return ask(prompt)

    summary = {"point": point.name, "joint": point.joint, "servo": sid, "probe_notes": list(probe.notes),
               "tower_kit": arm.tower_kit, "energised_at_start": state.where == "away",
               "protection": {str(s): registers for s, registers in protection.items()},
               "overload_permille": {str(s): rg.overload_permille(p) for s, p in protection.items()}}
    presses, lever_text = [], None
    refused = refused_end = error = None
    interrupted = stopped = False
    try:
        refused = rg._to_start(state, "home", None, asked, live.put)
        if refused is None and state.reset is None:
            glide = state.glide(home=False, target=point.start)
            if not glide.ok:
                refused = f"start: {glide.message}"
                live.put(glide.message)
        if refused is None and state.reset is None:
            live.put(f"Servo {sid}: the push stops at a load change of {lines[0] / 10:.0f} % or "
                     f"{lines[1] / 1000:.2f} A.")
            asked(point.setup + SETUP_END)
            lever_text = asked(LEVER_PROMPT).strip()
            for k in range(1, args.repeats + 1):
                asked(CLOSE_PROMPT.format(k=k, n=args.repeats))
                press = Press(arm, state, live, point, protection, k)
                presses.append(press)
                try:
                    press.run()
                except _StopRule:
                    stopped = True
                    press.gauge_text = asked(STOPPED_PEAK_PROMPT).strip()
                    break
                if press.ended_by in ("reset", "refused"):
                    refused = None if press.refused is None else f"close {k}: {press.refused}"
                    break
                glide = state.glide(home=False, target=point.start)
                press.released = glide.ok
                if not glide.ok:
                    refused = f"release {k}: {glide.message}"
                    live.put(glide.message)
                    break
                press.gauge_text = asked(PEAK_PROMPT.format(k=k)).strip()
            else:
                asked(HOME_PROMPT)
                glide = state.glide(home=True)
                summary["end_glide"] = {"ok": glide.ok, "message": glide.message}
                if not glide.ok:
                    refused_end = glide
                    live.put(glide.message)
    except KeyboardInterrupt:
        interrupted = True
    except BaseException as exc:  # noqa: BLE001 - every way out ends by where the arm is, then is raised again
        error = exc

    # The end, by where the arm is (rg_h1_hold_home._session's): the operator's 12 V switch is told first, before the
    # record; at HOME is a fresh reading's. A step that fails keeps its exception, a Ctrl+C is held while the arm is
    # read and the record written; each is raised once the record is written.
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

    left = "the end did not finish"     # until the end decides: no question before a torque-off
    tables, parameters, summary_error, folder = {}, {}, None, None

    def write():
        return record.write_record(GATE, script, started_at=started_at, rig=record.rig(args), firmware=None,
                                   parameters=parameters, summary=summary, proposed_bar={}, verdict="no_bar",
                                   raw_tables=tables, notes=args.notes, records_dir=args.records_dir)

    with rg._signals_held(late):
        try:
            later(lambda: state.at_end(d["HOME_JOINTS_RAD"]))
            take_late()
            left = None
            if state.reset is not None:
                left = f"servo reset: {state.reset}"
                live.put(rg.RESET_LEFT.format(state.reset))
            elif stopped and state.where != "limp":
                left = "a stop rule crossed: the arm is left to the 12 V switch"
                live.put(later(lambda: rg.left_line(arm, rg.STOPPED_LEFT), rg.STOPPED_LEFT))
            elif state.where == "unread":
                left = "no reading of the arm at the end"
                live.put(later(lambda: rg.left_line(arm, rg.LEFT_UNREAD), rg.LEFT_UNREAD))
            elif state.where == "away":
                left = ("Ctrl+C away from HOME" if interrupted
                        else f"error away from HOME: {type(error).__name__}: {error}" if error is not None
                        else "the glide back to HOME was refused" if refused_end is not None
                        else f"refused away from HOME: {refused}" if refused is not None
                        else "energised away from HOME at the end")
                live.put(later(lambda: rg.left_line(arm, rg.LEFT_AWAY_FROM_HOME), rg.LEFT_AWAY_FROM_HOME))
            take_late()
            summary.update(interrupted=interrupted, left_energised=left, reset=state.reset, refused=refused,
                           error=None if error is None else f"{type(error).__name__}: {error}")
            # A defect from here to the record loses neither the record nor its raw tables.
            try:
                tables.update(press=(PRESS_HEADER, [row for press in presses for row in press.rows]),
                              stop_rules=(STOP_HEADER, [row for press in presses for row in press.stop_rows]))
                parameters = _parameters(arm, args, point, lines)
                lever_mm = b2_power._number(lever_text or "")
                repeats = [press.summary(lever_mm) for press in presses]
                stop_rows = tables["stop_rules"][1]
                summary.update(lever_text=lever_text, lever_mm=lever_mm, repeats=repeats,
                               gauge_n=[r["gauge_n"] for r in repeats], torque_nm=[r["torque_nm"] for r in repeats],
                               stop_rules={"crossings": len(stop_rows), "first": stop_rows[0] if stop_rows else None})
            except BaseException as exc:  # noqa: BLE001 - the record and its raw tables come first, the defect after
                summary_error = exc
                summary["summary_error"] = f"{type(exc).__name__}: {exc}"
        except BaseException as exc:  # noqa: BLE001 - a step that failed outside ``later``: the record all the same
            late.append(exc)
            if left == "the end did not finish":
                live.put(later(lambda: rg.left_line(arm, rg.LEFT_UNREAD), rg.LEFT_UNREAD))
        finally:
            folder = later(write)

    # At HOME the question comes after the record, and only its answer lets the torque go off on the way out.
    if left is None and state.where == "home" and state.reset is None and not stopped:
        later(lambda: bench_arm.ask_then_release(arm, asked))
    live.put(f"verdict by script: no_bar (the owner sets the reference)\nrecord: {folder or 'none written'}")
    take_late()
    if left is not None and error is None and not interrupted:
        asked(rg.closing_prompt(arm, refused_end))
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
    ap.add_argument("--repeats", type=int, default=REPEATS, help=f"closes on the gauge (1 to {REPEATS_MAX})")
    ap.add_argument("--gauge", default="unknown", help="the force gauge: model, range, resolution (recorded)")
    ap.add_argument("--tower-kit", action="store_true",
                    help="the camera tower kit is mounted: every move is also judged by the driver's tower check")
    record.add_rig_arguments(ap)
    args = ap.parse_args(argv)
    if not 1 <= args.repeats <= REPEATS_MAX:
        ap.error(f"--repeats takes 1 to {REPEATS_MAX}")
    return args


def main(argv=None):
    args = parse_args(argv)
    bench_bus.require_bench(args)
    started_at = record.utc_now()
    arm = bench_arm.protect(bench_arm.BenchArm(bench_bus.open_bus(args.port), tower_kit=args.tower_kit,
                                               keep_torque=True))
    lines = bench_arm.OperatorLines()   # the one reader of stdin: every question goes through it
    try:
        with arm:
            verdict = run(arm, args, started_at, ask=lines.ask)
    except KeyboardInterrupt:
        return 130
    return 0 if verdict == "no_bar" else 1


if __name__ == "__main__":
    sys.exit(main())
