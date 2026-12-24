# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench RG-H1 (= B2a): the V1 holding HOME for 15 minutes and on to 2 hours, and where the limp V1 falls
(spec B, B02; appendix proofs §2, owner decisions D49 and R5).

Today's driver on the plain adapter (``lib/bench_arm``): the probe, the energise, the HOME glide (the driver's
floor check; with ``--tower-kit`` also its tower check), then the hold. Every ``SAMPLE_PERIOD_S`` by the clock, one
fresh reading of all six servos (``Watch``): position, load, voltage, temperature, status flags, current and
Torque_Enable; a servo that does not answer is recorded as such, never with an older reading. The 12 V input current
comes from the meter: type a reading in amperes and Enter at any time (the script asks at the start, at 15 minutes
and at the end); every line is stored with its run time.

Then the limp-fall record (owner R5): from HOME, from the observation pose and from a far reach at the zone's
edge, the torque switched off with the operator's hand near (not on) the arm and a 60 fps video running. The
fall is read at 50 Hz, the final pose read back, and the driver's ``limp_fall_direction`` at the start pose is
recorded beside what happened and whether the arm touched the tower kit. Between two falls the arm is laid
forward by hand and glided back by the driver's own HOME glide.

Proposed bars (the owner approves or changes them, D49; kept on 2026-12-20, owner Q1), for each servo: ≤ 1.5 A
(about 75 % of the 2.0 A over-current trip provisioning writes to each), ≤ 60 °C, no overload, over-current or
voltage flag, no unexpected Torque_Enable 0 over the whole hold, at least 95 % of the samples fresh and no stop
rule crossed. The fall has no bar: it is a record the owner reads before signing off the idle torque-off.

Live, every hold (C1b's stop rules, conductor decision 2026-12-14; verifier findings P15-3 to P15-6): one line a
second with each servo's current, temperature, load and flags and the sag of joints 2–4, and a WARNING with the
terminal bell whenever a reading crosses a stop rule — a servo's current above 90 % of its own trip
(``stop_currents_ma``), its load above 90 % of its own overload threshold (``overload_permille``), above 60 °C, an
overload, over-current or voltage flag, its voltage below 10.8 V, its torque off (a reset), no reading for a second,
the driver's bus-fault latch, a joint of 2–4 moving further than ``SAG_GROWTH_BOUND_RAD`` from where it settled (the
settled sag itself is C1b's measurement, recorded, judged by nothing). The script never switches off or moves on a
crossing (the operator's 12 V switch is the stop); it keeps recording, and every crossing fails the record. Every
line the session prints, the driver's own included, goes through a thread of its own (``LivePrinter``), so a terminal
that takes no output never holds up a glide's goal writes or the hold's samples.

C1b (owner 2026-12-14): ``--pose`` sets the hold's pose — ``home`` (the default), ``stretched``
(``STRETCHED_ARM_RAD``: the upper arm upright, the claw level; it loads the shoulder where HOME loads the elbow) or
five joint values in radians — and ``--payload-g`` names the grams taped at the claw's fingertip. The pose is judged
before anything is sent to the arm (``pose_refusal``; a typed one also by the server's self-collision model,
``self_collision_refusal``); the hold glides to HOME as above, then to the pose along a program leg's path
(``BenchArm.glide_to``, judged again from the real reading), and holds it with the same reads and bars. The record's
parameters carry the pose and the payload. Every pose is asked about once after its estimate, before anything is
sent to the arm (owner Q4).

How a session ends depends on where the arm is, never on what ended it (``ArmState``; owner Q3; verifier finding
P15-1). Energised away from HOME — any pose but HOME, a glide under way included — every way out (the end, Ctrl+C,
an error, the end of the keyboard's input) leaves the arm energised: the session keeps every torque-off to itself
(``BenchArm.close``), says so in capitals, writes the record and raises again; switching the torque off
there would drop the arm. Energised at HOME: the record, then the question before the torque goes off
(``LIMP_AT_END``), which only an answer passes. A hold away from HOME ends with the driver's HOME glide, then as at
HOME. After a servo reset (Torque_Enable 0) nothing glides or energises: the arm is left to the operator's 12 V
switch and is energised again only by a new run, through the driver's torque-on.

    python native/bench/rg_h1_hold_home.py --bench --port COM7 --arm-serial V1-0001 --tower-kit
    python native/bench/rg_h1_hold_home.py --bench --port COM7 --part hold --hold-s 120 --pose stretched --payload-g 50
"""

from __future__ import annotations

import argparse
import collections
import math
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import announce, bench_arm, bench_bus, driver_ast, hat_bars, keyboard, record  # noqa: E402

GATE = "RG-H1"
HEALTH_SERVOS = (1, 2, 3, 4, 5, 6)  # every servo, the claw's included (verifier finding P15-12)
# The bars, the same for each servo (owner Q1, 2026-12-20: kept; docs/KNOWN-ISSUES.md names what they leave open).
BAR_CURRENT_MA = 1500.0
BAR_TEMPERATURE_C = 60              # until the first RG-H1 run measures the temperature's plateau
FLAGS = {0x20: "overload", 0x08: "overcurrent", 0x01: "voltage"}
HOLD_S = 7200.0
FIRST_PART_S = 900.0
# The hold is sampled by the clock, never by counting loop periods (verifier finding P15-5): one sample every
# SAMPLE_PERIOD_S, so a crossing is warned at most 0.5 s after it begins — a quarter of the servos' 2 s protection
# timers (Protection_Time and the over-current time; each servo's is recorded) — and a 2-hour hold's raw tables are
# 2.19 MB with every field at its full range in the tool's own row format (0.68 MB with realistic data; measured by the
# RV-P15 verifier, finding RVQ-12), 2.39 times under the record's 5 MiB cap, which 5 Hz would exceed. A live line
# every LIVE_LINE_PERIOD_S; a servo with fewer than FRESH_SHARE_MIN of its due samples fresh fails the hold.
SAMPLE_PERIOD_S = 0.5
LIVE_LINE_PERIOD_S = 1.0
FRESH_SHARE_MIN = 0.95
MOVE_DURATION_S = 2.5              # a program move's requested duration (motion.DEFAULT_MOVE_DURATION_S)
FALL_RECORD_S = 4.0
GLIDE_ATTEMPTS = 3
# The fall's start poses, the claw open (lib/bench_arm.py names their sources).
FALL_STARTS = (("home", None),
               ("observation", bench_arm.OBSERVATION_ARM_RAD + (bench_arm.CLAW_OPEN_RAD,)),
               ("far_reach", bench_arm.FAR_REACH_ARM_RAD + (bench_arm.CLAW_OPEN_RAD,)))
HOLD_HEADER = ["t_s", "sid", "ok", "voltage_dv", "temperature_c", "status", "current_ma", "load_permille",
               "torque_enable"]


def _joint_rows(arm, t_s, positions):
    d = arm.driver
    return [[t_s, sid, d["rad_to_tick"](q, sign), repr(q)]
            for sid, q, sign in zip(d["SERVO_IDS"], positions, d["JOINT_SIGNS"])]


class Falling:
    """The joints of a falling arm, each counted on from its last reading the short way round: past the end of its map a servo
    reads 0, 1, 2 …, and a joint that falls a degree too far has not turned a whole turn back."""

    def __init__(self, arm, positions):
        self.d = arm.driver
        self.at = [round(q * sign / self.d["RAD_PER_TICK"]) for q, sign in zip(positions, self.d["JOINT_SIGNS"])]

    def on(self, positions):
        """The six joints now, in radians."""
        d = self.d
        self.at = [hat_bars.near(round(q * sign / d["RAD_PER_TICK"]), at)
                   for q, sign, at in zip(positions, d["JOINT_SIGNS"], self.at)]
        return [at * d["RAD_PER_TICK"] * sign for at, sign in zip(self.at, d["JOINT_SIGNS"])]


def _stats(rows, until_s, due):
    """Per servo of ``HEALTH_SERVOS``, from the hold's rows up to ``until_s``: the samples due (of the hold's ``due``,
    those up to ``until_s``) and those read fresh, the largest current (its size: a reading carries the direction as
    its sign) and load, the highest temperature, the lowest voltage, the flags and Torque_Enable 0 seen."""
    if math.isfinite(until_s):
        due = min(due, int(until_s // SAMPLE_PERIOD_S) + 1)
    out = {}
    for sid in HEALTH_SERVOS:
        mine = [r for r in rows if r[1] == sid and r[0] <= until_s]
        good = [r for r in mine if r[2]]
        out[str(sid)] = {
            "due": due, "fresh": len(good), "read_failures": len(mine) - len(good),
            "max_current_ma": max((abs(r[6]) for r in good), default=None),
            "max_load_permille": max((abs(r[7]) for r in good), default=None),
            "max_temperature_c": max((r[4] for r in good), default=None),
            "min_voltage_dv": min((r[3] for r in good), default=None),
            "flags": sorted({name for r in good for bit, name in FLAGS.items() if r[5] & bit}),
            "torque_off_samples": sum(1 for r in good if r[8] == 0),
        }
    return out


def judge(whole, held_s, wanted_s, crossings):
    """The hold's failures: the time held, each servo's fresh samples and bars, then the stop rules crossed
    (``crossings``, the stop-rule rows), each servo and rule once with the time it was first crossed."""
    failures = []
    if held_s < wanted_s:
        failures.append(f"held {held_s:.0f} s of {wanted_s:.0f} s")
    for sid, s in whole.items():
        if s["fresh"] < FRESH_SHARE_MIN * s["due"]:
            failures.append(f"servo {sid}: {s['fresh']} of {s['due']} samples fresh "
                            f"(at least {100 * FRESH_SHARE_MIN:.0f} % needed)")
        if s["max_current_ma"] is not None and s["max_current_ma"] > BAR_CURRENT_MA:
            failures.append(f"servo {sid}: {s['max_current_ma']:.0f} mA > {BAR_CURRENT_MA:.0f} mA")
        if s["max_temperature_c"] is not None and s["max_temperature_c"] > BAR_TEMPERATURE_C:
            failures.append(f"servo {sid}: {s['max_temperature_c']} °C > {BAR_TEMPERATURE_C} °C")
        if s["flags"]:
            failures.append(f"servo {sid}: flags {s['flags']}")
        if s["torque_off_samples"]:
            failures.append(f"servo {sid}: Torque_Enable read 0 {s['torque_off_samples']} times while held")
    first = {}
    for t_s, sid, rule, _value in crossings:
        first.setdefault((sid, rule), t_s)
    if first:
        failures.append("stop rules crossed: " + ", ".join(
            f"{'the bus' if sid == 0 else f'servo {sid}'} {rule} (first at {t_s} s)"
            for (sid, rule), t_s in first.items()))
    return failures


# ── C1b's stop rules, live ─────────────────────────────────────────────────────
# A servo's current above this share of ITS over-current trip, and its load above this share of ITS overload
# threshold, are stop rules (beside BAR_TEMPERATURE_C, FLAGS, STOP_VOLTAGE_DV, its torque off, a servo that does not
# answer, the driver's bus-fault latch and SAG_GROWTH_BOUND_RAD): the operator switches the 12 V off. For servos 2
# and 3 the current line is the bench sheet's 1.8 A.
STOP_CURRENT_FRACTION = 0.9
STOP_LOAD_FRACTION = 0.9
STOP_VOLTAGE_DV = 108               # 10.8 V: B2's supply bar (b2_power.BAR_MIN_VOLTAGE_DV)
# The sag rule (owner Q-RV1, 2026-12-20, replacing Q2's absolute envelope): a joint of 2–4 moving more than this away
# from where it settled. The servos hold with a P loop alone, so a load shows as a steady error between goal and
# reading, the settled sag the hold's first reading records (C1b's measurement, judged by nothing); a sag that grows
# (heat, an overload protection limiting the output) is the hold giving way. 0.02 rad (13 ticks) until C1b's records
# show how far a settled sag drifts: far above a resting joint's tick or two of encoder noise and dead zone, far below
# a hold giving way (the first round's slip, 0.3 rad).
SAG_GROWTH_BOUND_RAD = 0.02
STOP_WARNING = ("\a!!! STOP RULE CROSSED: {}. SWITCH THE 12 V OFF NOW, a hand under the forearm. The script does "
                "not switch off or move by itself; it keeps recording. !!!")
RESET_LEFT = ("A SERVO RESET ({}): the script sends nothing more to the arm. Support it and switch its 12 V supply "
              "off; it is energised again only by a new run, through the driver's torque-on.")
# After a stop rule has crossed, the session moves nothing and switches nothing off: the operator's 12 V switch ends it,
# as after a reset (owner OQ-FV-1, 2026-12-21; verifier finding FVQ-2).
STOPPED_LEFT = ("THE ARM STAYS ENERGISED AFTER A STOP RULE: the script moves nothing more and does not switch the "
                "torque off. Put a hand under the forearm and switch the arm's 12 V supply off.")
# The session's lines wait for the terminal on a thread of their own: at most LIVE_BACKLOG of them (ten minutes of
# live lines; the oldest go first, and their count is printed); a question, and the end, wait at most LIVE_CLOSE_S
# for the lines before them.
LIVE_BACKLOG = 600
LIVE_CLOSE_S = 2.0
# Over-current protection time (10 ms per LSB, the vendor's memory table): the driver's bus module names no constant.
OVERCURRENT_TIME_REG = 38


def stop_currents_ma():
    """``{servo id: mA}`` for ``HEALTH_SERVOS``: the current above which C1b's stop rule fires,
    ``STOP_CURRENT_FRACTION`` of the over-current trip provisioning writes to every servo (the provisioning
    tool's ``PROTECTION_CURRENT``, register 28, read through ``driver_ast.load_tool``), in the unit the readings
    come in."""
    trip = bench_bus.Health(0, True, current_raw=driver_ast.load_tool().PROTECTION_CURRENT).current_ma
    return {sid: STOP_CURRENT_FRACTION * trip for sid in HEALTH_SERVOS}


def servo_protection(arm):
    """``{servo id: {register: value}}``: the registers each servo's own protection is set by (EEPROM, read once
    before the first torque-on and recorded; verifier finding P15-6). ``SystemExit`` naming a servo whose registers do
    not answer — nothing is energised yet."""
    fb = arm.fb
    registers = (("max_torque_limit", fb.REG_MAX_TORQUE_LIMIT, 2),
                 ("protection_current", fb.REG_PROTECTION_CURRENT, 2),
                 ("protective_torque", fb.REG_PROTECTIVE_TORQUE, 1), ("protection_time", fb.REG_PROTECTION_TIME, 1),
                 ("overload_torque", fb.REG_OVERLOAD_TORQUE, 1), ("overcurrent_time", OVERCURRENT_TIME_REG, 1))
    first = min(addr for _name, addr, _size in registers)
    count = max(addr + size for _name, addr, size in registers) - first
    out = {}
    for sid in HEALTH_SERVOS:
        with arm.node._bus_lock:
            values = arm.bus.dump(sid, first, count)
        mine = {}
        for name, addr, size in registers:
            raw = values[addr - first:addr - first + size]
            if None in raw:
                raise SystemExit(f"servo {sid}: register {addr} ({name}) did not answer. Nothing was energised.")
            mine[name] = raw[0] if size == 1 else fb.from_le16(raw[0], raw[1])
        out[sid] = mine
    return out


def overload_permille(protection):
    """A servo's overload threshold in the unit ``Present_Load`` reads (per mille of the PWM duty):
    ``Overload_Torque`` percent of ``Max_Torque_Limit`` — what the servo's overload protection trips on after
    ``Protection_Time`` (the vendor's memory table, as the bus simulator models it)."""
    return protection["overload_torque"] * protection["max_torque_limit"] / 100.0


def stop_rule_crossings(h, stop_ma, overload):
    """``[(rule, value, text)]``: the stop rules the reading ``h`` of one servo crosses, given its stop current
    ``stop_ma`` and its overload threshold ``overload`` (per mille; ``None``: not read, no load line); none for a servo
    that did not answer (``Watch`` times its silence)."""
    if not h.ok:
        return []
    out = []
    if abs(h.current_ma) > stop_ma:
        trip_a = stop_ma / STOP_CURRENT_FRACTION / 1000
        out.append(("current_ma", abs(h.current_ma),
                    f"servo {h.sid} current {abs(h.current_ma) / 1000:.2f} A above {stop_ma / 1000:.2f} A "
                    f"({100 * STOP_CURRENT_FRACTION:.0f} % of its {trip_a:.2f} A trip)"))
    if overload is not None and h.load_raw is not None and abs(h.load_raw) > STOP_LOAD_FRACTION * overload:
        line = STOP_LOAD_FRACTION * overload
        out.append(("load", abs(h.load_raw),
                    f"servo {h.sid} load {abs(h.load_raw) / 10:.0f} % above {line / 10:.0f} % "
                    f"({100 * STOP_LOAD_FRACTION:.0f} % of its {overload / 10:.0f} % overload threshold)"))
    if h.temperature_c > BAR_TEMPERATURE_C:
        out.append(("temperature_c", h.temperature_c,
                    f"servo {h.sid} {h.temperature_c} °C above {BAR_TEMPERATURE_C} °C"))
    flags = "+".join(name for bit, name in FLAGS.items() if h.status & bit)
    if flags:
        out.append(("flags", flags, f"servo {h.sid} flag {flags}"))
    if h.voltage_dv < STOP_VOLTAGE_DV:
        out.append(("voltage_dv", h.voltage_dv,
                    f"servo {h.sid} {h.voltage_dv / 10:.1f} V below {STOP_VOLTAGE_DV / 10:.1f} V"))
    if h.torque_enable != 1:
        out.append(("torque_off", h.torque_enable,
                    f"servo {h.sid} reads Torque_Enable {h.torque_enable} (a reset: it holds nothing)"))
    return out


def live_line(t_s, readings, sag):
    """One sample's line: the hold's time; per servo its current (A, its size), temperature, load (% of the PWM
    duty, its size) and flags (``torque_off`` for a reset); then each of joints 2–4 less its pose (rad, ``?``: no
    reading)."""
    parts = []
    for h in readings:
        if not h.ok:
            parts.append(f"s{h.sid} no reply")
            continue
        names = [name for bit, name in FLAGS.items() if h.status & bit] + (["torque_off"] if h.torque_enable != 1
                                                                            else [])
        parts.append(f"s{h.sid} {abs(h.current_ma) / 1000:.2f} A {h.temperature_c} °C {abs(h.load_raw) / 10:.0f} % "
                     + ("+".join(names) or "-"))
    parts.append("sag " + " ".join(f"j{j} " + ("?" if dev is None else f"{dev:+.3f}") for j, dev in sag) + " rad")
    return f"{t_s:5.0f} s | " + " | ".join(parts)


class LivePrinter:
    """The session's lines, written by a thread of their own: ``put`` never waits for the terminal (a Windows
    console in selection mode blocks every write until the selection ends), so a stalled terminal holds up this
    thread and never a glide's goal writes, the hold's 50 Hz loop or its samples. ``flush`` lets the lines put so far
    out first (a question follows them), for at most ``LIVE_CLOSE_S``."""

    def __init__(self, out=None):
        self._out = sys.stdout if out is None else out
        self._lines = collections.deque()
        self._dropped = 0
        self._writing = False
        self._closed = False
        self._changed = threading.Condition()
        self._thread = threading.Thread(target=self._write, name="rg-h1-live", daemon=True)
        self._thread.start()

    def put(self, text):
        with self._changed:
            if len(self._lines) >= LIVE_BACKLOG:
                self._lines.popleft()
                self._dropped += 1
            self._lines.append(text)
            self._changed.notify_all()

    def _write(self):
        while True:
            with self._changed:
                while not self._lines and not self._closed:
                    self._changed.wait()
                if not self._lines:
                    return
                text = self._lines.popleft()
                dropped, self._dropped = self._dropped, 0
                self._writing = True
            try:
                if dropped:
                    self._out.write(f"({dropped} live lines dropped while the terminal took no output)\n")
                self._out.write(text + "\n")
                self._out.flush()
            finally:
                with self._changed:
                    self._writing = False
                    self._changed.notify_all()

    def flush(self):
        with self._changed:
            self._changed.wait_for(lambda: not self._lines and not self._writing, LIVE_CLOSE_S)

    def close(self):
        """The lines still waiting are written, for at most ``LIVE_CLOSE_S``."""
        with self._changed:
            self._closed = True
            self._changed.notify_all()
        self._thread.join(LIVE_CLOSE_S)


class Watch:
    """The hold's samples and C1b's stop rules (verifier findings P15-3 to P15-6, P15-12). ``tick(t_s)``, called
    every loop period with the hold's time, takes a sample whenever ``t_s`` has reached the next multiple of
    ``SAMPLE_PERIOD_S`` — by the clock, so a slow bus thins the samples only by what it really delays — reading
    every servo afresh (``BenchArm.feedback``). A servo that does not answer gets a row saying so and no joint row:
    nothing stale is recorded as read. Each crossing of a stop rule is a ``stop_rows`` row and a WARNING with the
    bell, at the sample it begins and then once a second with the live line while it lasts; nothing else happens on
    one. The first servo found without torque is ``state.reset`` at once, so no way out of the hold can lose it."""

    def __init__(self, state, live, protection, commanded):
        self.state, self.arm, self.live, self.commanded = state, state.arm, live, list(commanded)
        self.t0 = None                   # the hold's start (``start``)
        self.stop_ma = stop_currents_ma()
        self.overload = {sid: overload_permille(protection[sid]) for sid in HEALTH_SERVOS}
        self.health_rows, self.joint_rows, self.stop_rows = [], [], []
        self.due = 0                     # the sample slots the hold's time has reached
        self.held_s = 0.0
        self.hold_due = self.hold_rows = 0   # ``due`` and the health rows at the hold's end (``hold``): the summary's;
        #                                      the samples read while ``Hold done`` waits come after them
        self.last_fresh = {sid: 0.0 for sid in HEALTH_SERVOS}
        self.crossed = set()             # (servo, rule) crossed at the last sample
        self.last_line = -1              # the second of the last live line
        self.settled = {}                # joint: its sag (reading less pose) at the hold's first reading of it, a
        #                                  second or more after the glide's last goal (the write loop keeps a
        #                                  finished leg on the rail a second)
        self.growth = {}                 # joint: the largest change of its sag since then (signed)

    def start(self):
        self.t0 = self.arm.time.monotonic()

    def tick(self, until_s=None, quiet=False):
        """A sample if the hold's time (since ``start``) reached the next slot, and the slot begins before
        ``until_s`` (the hold's length; a last loop period that ends past it samples nothing). ``quiet``: no routine
        line a second, only the stop rules' warnings (a question waits on the screen)."""
        t_s = self.arm.time.monotonic() - self.t0
        if until_s is not None and t_s >= until_s:
            return
        slot = int(round(t_s, 6) // SAMPLE_PERIOD_S)
        if slot >= self.due:
            self.due = slot + 1
            self._sample(t_s, quiet)

    def _sample(self, t_s, quiet):
        d = self.arm.driver
        t = round(t_s, 3)
        readings = [self.arm.feedback(sid) for sid in HEALTH_SERVOS]
        crossings, positions = [], {}
        for h in readings:
            self.health_rows.append([t, h.sid, int(h.ok), h.voltage_dv, h.temperature_c, h.status, h.current_ma,
                                     h.load_raw, h.torque_enable])
            crossings += [(h.sid, rule, value, text)
                          for rule, value, text in stop_rule_crossings(h, self.stop_ma[h.sid], self.overload[h.sid])]
            if h.ok:
                self.last_fresh[h.sid] = t_s
                q = d["tick_to_rad"](h.position_raw, d["JOINT_SIGNS"][d["SERVO_IDS"].index(h.sid)])
                positions[h.sid] = q
                self.joint_rows.append([t, h.sid, h.position_raw, repr(q)])
            elif t_s - self.last_fresh[h.sid] >= d["READ_FAIL_STOP_S"]:
                silent = t_s - self.last_fresh[h.sid]
                crossings.append((h.sid, "no_reading", round(silent, 3),
                                  f"servo {h.sid} no reading for {silent:.1f} s (a bus read failure)"))
        sag = []
        for joint in (2, 3, 4):
            sid = d["SERVO_IDS"][joint - 1]
            dev = None if sid not in positions else positions[sid] - self.commanded[joint - 1]
            sag.append((joint, dev))
            if dev is None:
                continue
            growth = dev - self.settled.setdefault(joint, dev)
            if abs(growth) > abs(self.growth.setdefault(joint, 0.0)):
                self.growth[joint] = growth
            if abs(growth) > SAG_GROWTH_BOUND_RAD:
                crossings.append((sid, "sag", round(growth, 4),
                                  f"joint {joint} {abs(growth):.2f} rad off where it settled (it may move "
                                  f"{SAG_GROWTH_BOUND_RAD} rad)"))
        if self.arm.node._bus_fault:
            crossings.append((0, "bus_fault", 1, "the driver's bus-fault latch is up (its reads failed for a second)"))
        for _sid, rule, _value, text in crossings:
            if rule == "torque_off" and self.state.reset is None:
                self.state.reset = text
        second = int(round(t_s, 6) // LIVE_LINE_PERIOD_S)
        line_due = second > self.last_line
        if line_due:
            self.last_line = second
            if not quiet:
                self.live.put(live_line(t_s, readings, sag))
        keys = {(sid, rule) for sid, rule, _value, _text in crossings}
        if crossings and (line_due or keys - self.crossed):
            self.stop_rows += [[t, sid, rule, value] for sid, rule, value, _text in crossings]
            self.live.put(STOP_WARNING.format("; ".join(text for *_rest, text in crossings)))
        self.crossed = keys


def hold(arm, args, lines, watch, meter_rows):
    """The hold: whether Ctrl+C ended it early (reported, never swallowed; any other exception goes on up). Its
    samples and stop rules are ``watch``'s (the slots that begin within ``--hold-s``: a last loop period that ends
    past it samples nothing), the time held ``watch.held_s``, however the hold ended."""
    told = {"first": False}

    def on_tick(_arm, _k, t_s):
        for t_line, text in lines.drain():
            meter_rows.append([t_line, text])
        watch.tick(until_s=args.hold_s)
        if not told["first"] and t_s >= FIRST_PART_S:
            told["first"] = True
            watch.live.put("15 minutes held: type the meter's 12 V input current (A) and Enter.")

    t0 = arm.time.monotonic()
    watch.start()
    interrupted = False
    try:
        arm.hold(args.hold_s, on_tick=on_tick)
    except KeyboardInterrupt:
        interrupted = True
    finally:
        watch.held_s = arm.time.monotonic() - t0
        watch.hold_due, watch.hold_rows = watch.due, len(watch.health_rows)
    for t_line, text in lines.drain():
        meter_rows.append([t_line, text])
    return interrupted


class ServoReset(Exception):
    """A servo read ``Torque_Enable`` other than 1 while a glide drove the arm (verifier finding P15-3)."""


def _resets(arm, when):
    """One SYNC_READ of the servos' Torque_Enable: the servos that answer anything but 1, said as a reset found
    ``when``, or None. A servo that does not answer is no reset found."""
    off = sorted((sid, value) for sid, value in arm.torque_readings().items() if value != 1)
    if not off:
        return None
    return ", ".join(f"servo {sid} reads Torque_Enable {value}" for sid, value in off) + f" {when} (a reset)"


def _reset_watch(arm, _k, _t_s):
    """A glide's ``on_tick``: every loop period one SYNC_READ of the servos' Torque_Enable. A servo that answers
    anything but 1 has reset, and a goal written to it now may energise it by itself (F3, bench B7 unmeasured):
    ``ServoReset`` ends the glide in the period that saw it."""
    found = _resets(arm, "during a glide")
    if found:
        raise ServoReset(found)


class ArmState:
    """Where the arm is, which decides how a session ends, whatever ends it (verifier finding P15-1; owner Q3):
    ``limp`` (its torque off), ``home`` (energised at HOME, a fresh reading said so), ``away`` (energised anywhere
    else: at a pose, on a glide or halted part-way, where it lay when energised), ``unread`` (energised, no reading of
    it) or ``unknown`` (a step that did not finish), which the end reads from the servos (``measure``). ``reset``
    names a servo reset seen (P15-3): nothing glides after it."""

    def __init__(self, arm):
        self.arm = arm
        self.where = "unknown"
        self.reset = None

    def measure(self):
        """``limp`` when all six servos read Torque_Enable 0, else ``away``: a servo that holds, or one that does not
        answer, is never taken for limp."""
        torques = self.arm.torque_readings()
        self.where = "limp" if all(torques.get(sid) == 0 for sid in self.arm.driver["SERVO_IDS"]) else "away"

    def energise(self):
        self.where = "unknown"
        energised = self.arm.energise()
        if energised.ok:
            self.where = "away"          # energised where it lay
        else:
            self.measure()
        return energised

    def arrived(self, goal):
        """Whether a fresh reading has every arm joint within the driver's own arrival tolerance of ``goal`` (its
        boot-home check's ``BOOT_HOME_VERIFY_TOL_RAD``, 0.30 rad); None when no reading answers."""
        reading = self.arm.read_positions()
        if reading is None:
            return None
        d = self.arm.driver
        n = d["N_ARM_JOINTS"]
        return all(abs(a - b) <= d["BOOT_HOME_VERIFY_TOL_RAD"] for a, b in zip(reading[:n], list(goal)[:n]))

    def at_end(self, home):
        """Where the arm is as the session ends, read afresh: an unfinished step's state from the servos, a reset since
        the hold's last sample latched (verifier finding FVQ-3: nothing read Torque_Enable between the last 2 Hz sample
        and the answer), and "at HOME" only from a fresh reading within the driver's arrival tolerance of ``home``
        (RVQ-4). A read that fails leaves the arm ``unread`` and raises (FVQ-1: the caller writes the record first)."""
        try:
            if self.where == "unknown":
                self.measure()
            if self.reset is None and self.where in ("home", "away"):
                self.reset = _resets(self.arm, "at the end")
            if self.reset is None and self.where == "home":
                arrived = self.arrived(home)
                self.where = "home" if arrived else "away" if arrived is False else "unread"
        except BaseException:
            if self.reset is None and self.where != "limp":
                self.where = "unread"
            raise

    def glide(self, home, target=None, from_held=False):
        """The driver's HOME glide (``home``) or a program leg to ``target`` (``from_held``: begun at the goals the
        servos hold, ``bench_arm.BenchArm.glide_to``'s), its start and every loop period of it
        watched for a reset (``_reset_watch``: a reset at the start is latched like one during it, verifier finding
        RVQ-1); not tried after one. The arm is ``away`` while it moves; a glide refused before moving left it where
        it was; one the driver stopped part-way, or after which a fresh reading does not put the arm at its goal,
        leaves it ``away`` and is no glide (verifier finding RVQ-4). A reset, or anything else that ends a glide,
        empties the rail: nothing resumes the leg."""
        if self.reset is not None:
            return bench_arm.Glide(False, f"not tried: {self.reset}", None, None, None)
        before, self.where = self.where, "away"
        try:
            _reset_watch(self.arm, -1, 0.0)
            glide = (self.arm.glide_home(on_tick=_reset_watch) if home
                     else self.arm.glide_to(target, MOVE_DURATION_S, on_tick=_reset_watch, from_held=True) if from_held
                     else self.arm.glide_to(target, MOVE_DURATION_S, on_tick=_reset_watch))
        except ServoReset as reset:
            self.arm.halt()
            self.reset = str(reset)
            return bench_arm.Glide(False, self.reset, None, None, None)
        except BaseException:
            self.arm.halt()
            raise
        if not glide.ok:
            self.where = "away" if glide.stopped else before
            return glide
        arrived = self.arrived(list(self.arm.driver["HOME_JOINTS_RAD"]) if home else target)
        if not arrived:
            return bench_arm.Glide(False, "stopped before its end: no reading of the arm after it" if arrived is None
                                   else "stopped before its end: the arm does not read at its goal",
                                   glide.start, glide.floor_depth_m, glide.tower, True)
        self.where = "home" if home else "away"
        return glide

    def torque_off(self):
        ok = self.arm.torque_off()
        self.where = "limp" if ok else "unknown"
        return ok


LIFT_PROMPT = "The arm is limp now: lift it a little (lay it forward, clear of the tower), then press Enter "
# The arm left energised (verifier finding P15-9): the 12 V goes off first, never a hand against a servo.
LEFT_PROMPT = ("The arm is still energised: a hand under the forearm, switch its 12 V supply off, then lay it down "
               "forward on the table, clear of the tower, and press Enter ")
# What the end says, and asks last, when no servo reads Torque_Enable 1 (verifier finding RVQ-3).
ALL_LIMP = "Every servo reads its torque off: the arm is limp."
LAY_DOWN = " Then lay the arm down forward on the table, clear of the tower, and press Enter "


def reposition_prompt(arm, glide, limp=True):
    """What the operator does after a refused HOME glide, the arm ``limp`` or left energised. A joint whose reading
    lies more than ``TOWER_WINDOW_TOLERANCE_TICKS`` (4) outside its EEPROM window (the torque-on's pull-in stops
    within the servo's dead zone of it) makes the driver's tower check refuse the glide as unjudgeable, and lifting
    the arm does not move that joint: name it and say which way."""
    outside = [] if glide is None or glide.start is None else [
        (i, round(ticks), side) for i, (ticks, side) in enumerate(arm.window_excess(glide.start)) if side]
    if not outside:
        return LIFT_PROMPT if limp else LEFT_PROMPT
    claw = arm.driver["N_ARM_JOINTS"]
    parts = []
    for i, ticks, side in outside:
        unit = "tick" if ticks == 1 else "ticks"
        if i == claw:
            action = "open the claw a little" if side == "below" else "close the claw a little"
            parts.append(f"the claw reads {ticks} {unit} {side} its window: {action} by hand (about 5°)")
        else:
            parts.append(f"joint {i + 1} reads {ticks} {unit} {side} its window: turn it a little by hand toward "
                         "the middle of its range")
    head = ("The arm is limp now; " if limp
            else "The arm is still energised: a hand under the forearm, switch its 12 V supply off; then ")
    return head + "; ".join(parts) + ". Then press Enter "


def left_line(arm, capitals):
    """How the end tells the operator the arm is his, read from the servos, never assumed (verifier finding RVQ-3):
    ``capitals`` while one reads anything but Torque_Enable 0 (1 holds; 2, 128 or a corrupted byte is no proof it
    does not: verifier finding FVQ-4); none does, some do not answer (the 12 V he switched off, a loose plug) —
    ``bench_arm.NOT_ANSWERING``; all six read 0 — ``ALL_LIMP``. A servo that does not answer also hides those after
    it (one SYNC_READ's chain): the sentence then tells him to switch the 12 V off, never that the arm is limp."""
    torques = arm.torque_readings()
    if any(value != 0 for value in torques.values()):
        return capitals
    silent = [sid for sid in arm.driver["SERVO_IDS"] if sid not in torques]
    return bench_arm.NOT_ANSWERING.format(silent) if silent else ALL_LIMP


def closing_prompt(arm, glide):
    """The last question after the arm was left to the operator: while a servo holds, ``reposition_prompt`` (the
    12 V off first, with the refused ``glide``'s window hints); otherwise ``left_line``'s sentence, then the arm laid
    down."""
    line = left_line(arm, None)
    return reposition_prompt(arm, glide, limp=False) if line is None else line + LAY_DOWN


def _to_start(state, name, pose, ask, say, announced=False):
    """The arm, energised, at ``pose`` (HOME when None): the driver's HOME glide from where it lies. A limp arm is energised only
    after a question of its own (``again``), unless the session's first one was ``announced`` and nothing was asked since. A refused
    glide of an arm this attempt energised where it lay limp, before anything moved, switches the torque off (it
    settles where it lay) and the operator moves it (``reposition_prompt``, asked once it is limp); any other refused
    or stopped glide is returned with the arm energised where it is, and the end decides by where that is (at HOME:
    the question first; verifier finding RVQ-1). None, or the reason it could not get there."""
    arm = state.arm
    for _attempt in range(GLIDE_ATTEMPTS):
        resting = False
        if not arm.node._torque_on:
            resting = state.where == "limp"
            if not announced:
                keyboard.go(ask, announce.again(announce.FIRST_GLIDE + ("" if pose is None else f" Then it goes to „{name}“."), "home"))
            announced = False
            energised = state.energise()
            if not energised.ok:
                say(energised.message)
                ask("Turn the named joint back by hand as the message says, then press Enter ")
                continue
        glide = state.glide(home=True)
        if state.reset is not None:
            return f"{name}: {state.reset}"
        if not glide.ok:
            say(glide.message)
            if not resting or glide.stopped:
                return f"{name}: {glide.message}"
            say("The torque goes off again: the arm did not move, it lies where it lay.")
            if not state.torque_off():
                return f"{name}: the torque-off after a refused HOME glide failed"
            ask(reposition_prompt(arm, glide))
            continue
        if pose is None:
            return None
        glide = state.glide(home=False, target=pose)
        return None if glide.ok else f"{name}: {glide.message}"
    return f"{name}: no HOME glide after {GLIDE_ATTEMPTS} attempts"


def falls(state, ask, say, fall_tables, announced=False):
    arm = state.arm
    out = {}
    for name, pose in FALL_STARTS:
        refused = _to_start(state, name, pose, ask, say, announced=announced)
        announced = False
        if refused is not None:
            out[name] = {"refused": refused}
            if state.reset is not None or state.where not in ("limp", "home"):
                break                # energised somewhere else: the end decides by where
            continue
        start = arm.read_positions()
        direction = arm.driver["tower_fall"](start) if start is not None else "unknown"
        keyboard.go(ask, f"THE ARM FALLS from „{name}“. The driver expects it to fall {direction}, onto the cushion. A hand near, NOT on, the "
                    "arm; nobody beside its fall direction; the 60 fps video running. (Ctrl+C: it holds on until you switch the 12 V off.) "
                    "Type fall and Enter to switch the torque off ")
        rows = []
        falling = None if start is None else Falling(arm, start)

        def fell(msg, rows=rows, falling=falling):
            t_s = round(arm.time.monotonic(), 3)
            if falling is None:
                rows.extend(_joint_rows(arm, t_s, msg.position))
                return
            now = falling.on(msg.position)
            rows.extend([t_s, sid, arm.driver["CENTER_TICK"] + tick, repr(q)]
                        for sid, tick, q in zip(arm.driver["SERVO_IDS"], falling.at, now))

        arm.node.on_joint_state = fell
        torque_off_ok = state.torque_off()
        try:
            arm.run(FALL_RECORD_S)
        finally:
            arm.node.on_joint_state = None
        final = arm.read_positions()
        if final is not None and falling is not None:
            final = falling.on(final)
        touched = keyboard.yes(ask, "Did the arm touch the tower kit, or anything else that is not the cushion? (y/n) ")
        fall_tables[f"fall_{name}"] = (["t_s", "sid", "tick", "rad"], rows)
        out[name] = {"start_rad": None if start is None else [round(q, 4) for q in start],
                     "expected_fall": direction, "torque_off_ok": torque_off_ok,
                     "final_rad": None if final is None else [round(q, 4) for q in final],
                     "touched_tower_kit": touched}
        if not torque_off_ok:
            break                    # the arm may still hold at the fall's pose: nothing more glides it
        ask("Lay the arm forward on the table, clear of the tower, then press Enter ")
    return out


# ── C1b: the hold's pose (--pose), the payload at the fingertip (--payload-g) ─
# The servos holding against gravity and their rated torque at 12 V in kgf·cm: Feetech's figures as Waveshare's ST3215
# page and the STS3250's retail listings give them (the arm mixes the two models: the driver's SERVO_IDS comment). A
# hold is judged against the rated torque, the servo's continuous duty: the stall torque (STS3250 50 kgf·cm at 4.2 A,
# STS3215 30 kgf·cm at 2.7 A) is a locked-rotor peak above the ≈ 2.0 A over-current trip provisioning writes
# (tools/feetech_provision.py, PROTECTION_CURRENT).
HOLD_SERVOS = ((2, "STS3250", 16.0), (3, "STS3250", 16.0), (4, "STS3215", 10.0))
KGF_CM_NM = 0.0980665
GRAVITY_M_S2 = 9.81                 # feetech_geometry.limp_gravity_torques' g
# The moving links by the V1 weight calculation of 2026-12-14 (the CAD with the owner's slicer profile; the URDF's
# masses count every servo at a steel density, about 2.2× too heavy): (guard frame, kg central, kg outer-high,
# centre of mass in the link's URDF frame at q = 0, m). Link 5 is as modelled, the claw closed (at its 0.90 opening
# the blades sit nearer the wrist), and the forearm's profile as modelled, 150 mm (the real one is shorter, CAD
# problem P2): either correction lowers the stretched pose's torques, by at most 0.004 N·m.
CAD_LINKS = (
    (1, 0.0970, 0.1096, (0.00119, 0.0, 0.02441)),
    (2, 0.2203, 0.2710, (0.10486, -0.00717, -0.00018)),
    (3, 0.1834, 0.2211, (0.0, 0.11458, -0.00517)),
    (4, 0.0792, 0.0961, (0.00948, 0.04356, 0.00018)),
    (5, 0.1254, 0.1606, (0.00434, 0.00181, 0.02866)),
)
CAD_MASSES = tuple((frame, kg, com) for frame, kg, _high, com in CAD_LINKS)
CAD_MASSES_HIGH = tuple((frame, high, com) for frame, _kg, high, com in CAD_LINKS)
# The payload hangs from the closed fingertip, the solver's TCP (0.1086 m out along frame 5). The claw keeps its 0.90
# opening, where the blade tips lie 23 mm nearer the wrist (v1_ik.V1IKSolver.tool_tip_rise_m): with the claw level,
# as at both presets, no point of a blade has a longer lever, so a bag taped to one is judged a little heavy.
FINGERTIP_IN_FRAME5_M = announce.FINGERTIP_IN_FRAME5_M
# The stretched pose: the upper arm upright (joint 2 at the URDF's right angle), the claw level as at HOME (joint 4 =
# joint 2 − joint 3), the elbow bent as far as 100 g allows (the smallest joint 3 in 0.01 rad steps) while each of
# joints 2–4 stays below 60 % of its rated torque (C1b's bound) in the worst case the repository states: every link
# at its outer-high mass, and the arm sagged by the V1's design droop (feetech_geometry's
# TOWER_DROOP_DESIGN_ENV_V1_RAD at TOWER_DROOP_TAU_AC_V1_NM, taken as each joint's compliance) to the pose where the
# sag and the load it carries agree. There 100 g gives 59.4 / 45.2 / 38.4 % (2.84 would give 60.1 % on joint 2);
# the outer-high masses alone 55.6 / 42.8 / 38.4 %, the central masses sagged 50.8 / 39.0 / 34.2 %. It loads the
# shoulder where HOME loads the elbow. Leaning further out costs the shoulder fast: with the arm stretched level
# straight ahead it holds 1.63 N·m unloaded, 104 % of its rated torque.
STRETCHED_ARM_RAD = (0.0, 1.5708, 2.85, -1.2792, 0.0)
# (payload g, then joints 2, 3 and 4: gravity's torque in N·m, positive toward a larger joint value — the servo holds
# the opposite — and its share of the servo's rated torque in %), by the central masses. HOME for comparison: joint
# 3 holds 51.6 % unloaded and 76.8 % with 100 g. test_native_bench_scripts.py::HoldPose recomputes every number.
STRETCHED_BUDGET = (
    (0, (0.483, 30.8), (-0.345, 22.0), (-0.158, 16.1)),
    (20, (0.537, 34.2), (-0.393, 25.1), (-0.193, 19.7)),
    (50, (0.618, 39.4), (-0.465, 29.6), (-0.246, 25.1)),
    (100, (0.754, 48.0), (-0.585, 37.3), (-0.335, 34.1)),
)
HOLD_POSES = {"home": bench_arm.HOME_ARM_RAD, "stretched": STRETCHED_ARM_RAD}
# Every link box at least this far above the table on the way to a hold's pose (the driver's own glide tolerates
# 20 mm INTO it, its box model being pessimistic; a bench pose keeps clear of it by as much).
POSE_FLOOR_MARGIN_M = 0.020
# A typed pose's move from HOME keeps every two non-adjacent links' boxes at least this far apart (the server's
# separating-axis bound, sound: below it the parts may touch; verifier finding P15-8 proposed 0, or HOME's own 22 mm for
# a strict bench). The presets are held to it by test_native_bench_scripts.py, so only a typed pose needs numpy.
POSE_SELF_CLEARANCE_M = 0.0


def _rotated(rot, vec):
    return tuple(rot[i][0] * vec[0] + rot[i][1] * vec[1] + rot[i][2] * vec[2] for i in range(3))


def holding_torques(geometry, arm_rad, payload_g=0.0, masses=CAD_MASSES):
    """Gravity's torque on joints 2, 3 and 4 (N·m) with the arm at ``arm_rad`` and ``payload_g`` grams at the
    fingertip: ``feetech_geometry.limp_gravity_torques`` on ``masses`` ((guard frame, kg, centre of mass in that
    frame), the driver's ``V1_LINK_MASSES`` shape) plus the payload. ``None`` for a pose the geometry cannot place."""
    frames = geometry.link_frames(arm_rad)
    if frames is None:
        return None
    loads = tuple(masses) + ((5, payload_g / 1000.0, FINGERTIP_IN_FRAME5_M),)
    out = []
    for j in (2, 3, 4):
        rot_j, origin = frames[j]
        u = _rotated(rot_j, geometry.V1.axes[j - 1])
        tau = 0.0
        for frame, kg, com in loads:
            if frame >= j:
                rot, pos = frames[frame]
                c = _rotated(rot, com)
                w0, w1 = c[0] + pos[0] - origin[0], c[1] + pos[1] - origin[1]
                tau -= GRAVITY_M_S2 * kg * (u[0] * w1 - u[1] * w0)
        out.append(tau)
    return tuple(out)


def torque_budget(geometry, arm_rad, payload_g, masses=CAD_MASSES):
    """``[(joint, servo model, its rated torque N·m, gravity's torque N·m, % of the rated)]`` for joints 2–4."""
    out = []
    for (joint, model, kgf_cm), tau in zip(HOLD_SERVOS, holding_torques(geometry, arm_rad, payload_g, masses)):
        rated = kgf_cm * KGF_CM_NM
        out.append((joint, model, rated, tau, 100.0 * abs(tau) / rated))
    return out


def resolve_pose(words):
    """``--pose``'s words → ``(name, five arm joints)``: a preset's name (``HOLD_POSES``), or ``explicit`` and five
    joint values in radians, spaces or commas between them. ``ValueError`` says what is wrong."""
    parts = " ".join(words).replace(",", " ").split()
    if len(parts) == 1 and parts[0] in HOLD_POSES:
        return parts[0], tuple(HOLD_POSES[parts[0]])
    try:
        values = tuple(float(p) for p in parts)
    except ValueError:
        values = ()
    if len(values) != len(bench_arm.HOME_ARM_RAD) or not all(math.isfinite(v) for v in values):
        raise ValueError(f"--pose takes {' or '.join(HOLD_POSES)} or {len(bench_arm.HOME_ARM_RAD)} finite joint values "
                         f"in radians, not {' '.join(words)!r}")
    return "explicit", values


def pose_refusal(arm, arm_rad):
    """Why the hold may not go to ``arm_rad`` (five arm joints, the claw at ``bench_arm.CLAW_OPEN_RAD``), or ``None``.
    Judged before anything is sent to the arm, on the move the hold drives: from HOME along a program leg's straight
    joint line (``BenchArm.glide_to``, which judges it again from the real reading). Every joint inside the driver's
    ``JOINT_LIMITS_RAD`` and commanded as given (``_write_targets`` clamps into those limits and
    ``rad_to_command_tick`` keeps a goal ``GOAL_EDGE_MARGIN_TICKS`` off the tick seam: the servo would hold another
    pose than the one judged and recorded); every link box, the fingertips' included, at least ``POSE_FLOOR_MARGIN_M``
    above the table over the whole move (the driver's box model); with ``--tower-kit`` the driver's tower check
    clear."""
    d, fg = arm.driver, arm.geometry
    q = [float(v) for v in arm_rad]
    if len(q) != d["N_ARM_JOINTS"] or not all(math.isfinite(v) for v in q):
        return f"the pose needs {d['N_ARM_JOINTS']} finite joint values"
    for i, (v, (lo, hi), sign) in enumerate(zip(q, d["JOINT_LIMITS_RAD"], d["JOINT_SIGNS"])):
        if not lo <= v <= hi:
            return f"joint {i + 1} at {v} rad lies outside the driver's limits [{lo}, {hi}]"
        if d["rad_to_command_tick"](v, sign) != d["rad_to_tick"](v, sign):
            return (f"joint {i + 1} at {v} rad lies within the driver's goal edge margin "
                    f"({d['GOAL_EDGE_MARGIN_TICKS']} ticks off the tick seam): the servo would hold another pose")
    home = list(d["HOME_JOINTS_RAD"])
    depth = fg.swept_lowest_z(home, q, fg.V1)
    if depth is None:
        return "the driver's box model cannot place the move from HOME"
    if depth < POSE_FLOOR_MARGIN_M:
        where = f"{1000 * depth:.1f} mm above" if depth >= 0.0 else f"{-1000 * depth:.1f} mm into"
        return (f"on the move from HOME a link box comes {where} the table (at least "
                f"{1000 * POSE_FLOOR_MARGIN_M:.0f} mm above it wanted)")
    if arm.tower_kit:
        claw = [bench_arm.CLAW_OPEN_RAD]
        verdict, _margin, part = fg.tower_glide_decision(home + claw, q + claw, d["ARM_PROFILE"],
                                                         d["TOWER_WINDOW_RAD"])
        if verdict != fg.TOWER_CLEAR:
            return (f"the driver's tower check answers {verdict} for the move from HOME"
                    + ("" if part is None else f" (first at the {part})"))
    return None


def self_collision_refusal(arm_rad):
    """Why a typed pose's move from HOME may bring two links of the arm into each other, or ``None``: the server's own
    box model (``workflow/arm_geometry.py``: the separating-axis gap of every two non-adjacent links, base_link's
    included) swept along the straight joint line ``glide_to`` drives, the claw at ``CLAW_OPEN_RAD`` (verifier finding
    P15-8). It needs numpy (the bench PC's ``numpy==1.26.4``); without it a typed pose is refused, naming the
    install."""
    import reference_paths  # noqa: PLC0415 - native/protocol, which lib puts on sys.path
    parent = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    try:
        from physical_ai_server.workflow import arm_geometry, v1_ik  # noqa: PLC0415 - numpy, for a typed pose only
    except ImportError as exc:
        return (f"a typed pose is judged by the server's self-collision model, which needs numpy ({exc}): "
                "python -m pip install numpy==1.26.4")
    claw = [bench_arm.CLAW_OPEN_RAD]
    clearance = arm_geometry.ArmGeometry(v1_ik.V1IKSolver()).swept_self_clearance(
        list(bench_arm.HOME_ARM_RAD) + claw, [float(v) for v in arm_rad] + claw)
    if clearance is None:
        return "the server's self-collision model cannot place the move from HOME"
    if clearance < POSE_SELF_CLEARANCE_M:
        apart = (f"{1000 * clearance:.1f} mm apart" if clearance >= 0.0
                 else f"{-1000 * clearance:.1f} mm into each other")
        return (f"on the move from HOME the boxes of two links of the arm come {apart} (at least "
                f"{1000 * POSE_SELF_CLEARANCE_M:.0f} mm apart wanted; the server's self-collision model)")
    return None


# The estimate WARNs above C1b's bound and never refuses (HOME holds its elbow at 77 % with 100 g): the stop rules
# watch the real currents.
ESTIMATE_WARN_PCT = 60.0
HOLD_DONE = "Hold done: the meter's 12 V input current (A), or Enter "
BACK_HOME = announce.again("It glides back to HOME in 3 s.", "home")
HOLD_DONE_RESET = "Hold done (a servo reset: nothing glides back): the meter's 12 V input current (A), or Enter "
HOLD_DONE_STOPPED = ("Hold done (a stop rule crossed: nothing moves and the torque stays on): the meter's 12 V input "
                     "current (A), or Enter ")
LEFT_AWAY_FROM_HOME = ("THE ARM STAYS ENERGISED AWAY FROM HOME: this script does not switch the torque off here, "
                       "where the arm would drop. Put a hand under the forearm and switch the arm's 12 V supply off.")
LEFT_UNREAD = ("THE ARM STAYS ENERGISED: no reading of the arm tells this script it stands at HOME, so it does not "
               "switch the torque off. Put a hand under the forearm and switch the arm's 12 V supply off.")


def announcement(args):
    """The one question before anything is sent to the arm, for every pose (owner Q4, 2026-12-20; verifier finding P15-11)."""
    name, pose = args.pose
    claw = (bench_arm.CLAW_OPEN_RAD,)
    home = bench_arm.HOME_ARM_RAD + claw
    legs, what = [[(list(home), 0.0)]], []
    if args.part in ("hold", "both"):
        held = f"{args.hold_s / 60:.0f} minutes"
        load = f" with {args.payload_g:g} g at its fingertip" if args.payload_g else ""
        if name == "home":
            what.append(f"It stands at HOME for {held}{load}.")
        else:
            legs += [_leg(home, pose + claw), _leg(pose + claw, home)]
            what.append(f"From HOME it goes to {f'the pose „{name}“' if name != 'explicit' else 'the pose you typed (check it and its estimate above)'} "
                        f"in {legs[-1][-1][1]:.1f} s, holds{load} for {held}, and comes back.")
    if args.part in ("fall", "both"):
        legs += [_leg(home, pose) for _name, pose in FALL_STARTS if pose is not None]
        what.append(f"{'Then it' if what else 'It'} is let fall {len(FALL_STARTS)} times: from HOME, from the observation pose and from far out. "
                    "Each fall and each way back up has a question of its own.")
    return announce.Announcement(" ".join(what), announce.claw(*legs), announce.SERVOS, "fall" if args.part == "fall" else "hold")


def _leg(begin, end):
    return [(list(begin), 0.0)] + bench_arm.quintic_leg(list(begin), list(end), MOVE_DURATION_S)


def _pose_block(arm, name, arm_rad, payload_g, falls=False):
    """What the operator reads before the hold: the pose, the payload and the holding torque the central CAD masses
    give, and a WARNING naming every joint above ``ESTIMATE_WARN_PCT`` of its rated torque; with ``falls`` (the bag
    stays on for them, ``--falls-with-payload``) the same for the falls' start poses (verifier finding RVQ-7)."""
    budget = torque_budget(arm.geometry, arm_rad, payload_g)
    over = [f"joint {joint} ({pct:.0f} %)" for joint, _model, _rated, _tau, pct in budget if pct > ESTIMATE_WARN_PCT]
    rule = "=" * 100
    lines = [rule, f"THE HOLD: pose {name} {tuple(arm_rad)}, claw {bench_arm.CLAW_OPEN_RAD}, {payload_g:g} g at the "
                   "fingertip",
             "Holding torque by the CAD weight calculation (central masses), against each servo's rated torque "
             "at 12 V:"]
    lines += [f"  joint {joint}: {abs(tau):.2f} N·m, {pct:.0f} % of the {model}'s rated {rated:.2f} N·m"
              for joint, model, rated, tau, pct in budget]
    for fall, pose in FALL_STARTS if falls else ():
        if pose is None:
            continue
        fall_budget = torque_budget(arm.geometry, pose[:len(bench_arm.HOME_ARM_RAD)], payload_g)
        lines.append(f"  the fall from {fall}: " + ", ".join(f"joint {joint} {pct:.0f} %"
                                                             for joint, _m, _r, _t, pct in fall_budget))
        over += [f"joint {joint} ({pct:.0f} %) at {fall}" for joint, _m, _r, _t, pct in fall_budget
                 if pct > ESTIMATE_WARN_PCT]
    if over:
        lines.append(f"WARNING: above {ESTIMATE_WARN_PCT:.0f} % of the rated torque: {', '.join(over)}. Not refused: "
                     "watch the live line, the stop rules apply.")
    return "\n".join(lines + [rule])


def _pose_record(pose):
    name, arm_rad = pose
    return {"name": name, "arm_rad": list(arm_rad), "claw_rad": bench_arm.CLAW_OPEN_RAD}


def _stop_rules_record(arm):
    return {"current_ma": {str(sid): ma for sid, ma in stop_currents_ma().items()},
            "fraction_of_trip": STOP_CURRENT_FRACTION, "load_fraction_of_overload": STOP_LOAD_FRACTION,
            "temperature_c": BAR_TEMPERATURE_C, "voltage_dv_min": STOP_VOLTAGE_DV, "flags": list(FLAGS.values()),
            "sag_growth_bound_rad": SAG_GROWTH_BOUND_RAD,
            "no_reading_s": arm.driver["READ_FAIL_STOP_S"]}


def _parameters(arm, args):
    return {"hold_s": args.hold_s, "first_part_s": FIRST_PART_S, "part": args.part, "tower_kit": arm.tower_kit,
            "pose": _pose_record(args.pose), "payload_g": args.payload_g, "stop_rules": _stop_rules_record(arm),
            "health_servos": list(HEALTH_SERVOS), "sample_period_s": SAMPLE_PERIOD_S,
            "fresh_share_min": FRESH_SHARE_MIN, "fall_record_s": FALL_RECORD_S, "port": args.port}


def run(arm, args, started_at, ask=keyboard.ask, lines=keyboard.SILENT, script=__file__, out=None):
    """One RG-H1 session on ``arm``; returns the verdict. The hold's pose (``pose_refusal``, a typed one also
    ``self_collision_refusal``) and the record's fixed fields are judged first, then one question
    (``announcement``), all before anything is sent to the arm; from the probe on, the record is written however
    the session ends. ``out``: the stream of the session's lines (default stdout).

    The session ends by where the arm is (``ArmState``), never by what ended it: away from HOME, or after a servo reset, the arm stays energised for
    the operator's 12 V switch, said in capitals before the record; at HOME the record, then ``LIMP_AT_END``, whose
    answer alone lets the way out switch the torque off; limp, the record. Ctrl+C or an exception is raised again
    after that."""
    name, arm_rad = args.pose
    if args.part in ("hold", "both"):
        refusal = pose_refusal(arm, arm_rad)
        if refusal is None and name == "explicit":
            refusal = self_collision_refusal(arm_rad)
        if refusal is not None:
            raise SystemExit(f"--pose {name}: {refusal}. Nothing was sent to the arm.")
    record.preflight(GATE, script, started_at=started_at, rig=record.rig(args), parameters=_parameters(arm, args),
                     notes=args.notes)
    if args.part in ("hold", "both"):
        print(_pose_block(arm, name, arm_rad, args.payload_g, falls=args.part == "both" and args.payload_g > 0),
              flush=True)
    keyboard.go(ask, announcement(args).question())
    probe = arm.probe()
    if not probe.ok:
        raise SystemExit(probe.message)
    protection = servo_protection(arm)
    state = ArmState(arm)
    state.measure()
    live = LivePrinter(out)
    say, arm.node.say = arm.node.say, live.put        # the driver's lines too: none may stall a glide (P15-7)
    try:
        return _session(arm, args, started_at, script, ask, lines, live, state, probe, protection)
    finally:
        live.close()
        arm.node.say = say


def _session(arm, args, started_at, script, ask, lines, live, state, probe, protection):
    """``run`` from the first torque-on to the end."""
    name, arm_rad = args.pose
    holds = args.part in ("hold", "both")
    ask_while = getattr(lines, "ask_while", None)

    def asked(prompt):
        live.flush()                 # the lines printed so far come before the question
        return ask(prompt)

    def watched(prompt):
        """``Hold done``: the hold's reads, stop rules and reset latch go on until it is answered (verifier finding
        RVQ-9), where the keyboard can be read without stopping the loop (``Keyboard.ask_while``)."""
        if ask_while is None:
            return asked(prompt)
        live.flush()
        return ask_while(prompt, lambda: arm.run(arm.period_s, on_tick=lambda _a, _k, _t: watch.tick(quiet=True)))

    d = arm.driver
    target = None if name == "home" else tuple(arm_rad) + (bench_arm.CLAW_OPEN_RAD,)
    commanded = list(d["HOME_JOINTS_RAD"]) + [d["GRIPPER_OPEN_RAD"]] if target is None else list(target)
    watch = Watch(state, live, protection, commanded) if holds else None
    summary = {"probe_notes": list(probe.notes), "tower_kit": arm.tower_kit,
               "energised_at_start": state.where == "away",
               "protection": {str(sid): registers for sid, registers in protection.items()},
               "overload_permille": {str(sid): overload_permille(p) for sid, p in protection.items()}}
    meter_rows, fall_tables = [], {}
    refused = refused_end = error = None
    interrupted = False
    try:
        if holds:
            refused = _to_start(state, name, target, asked, live.put, announced=True)
            if refused is None:
                where = "HOME" if name == "home" else f"the {name} pose"
                live.put(f"Holding {where}. Type the meter's 12 V input current (A) and Enter now, at 15 minutes and "
                         "at the end; Ctrl+C ends the hold early (the record is still written).")
                interrupted = hold(arm, args, lines, watch, meter_rows)
                if not interrupted:
                    away = state.where == "away"
                    reading = watched(HOLD_DONE_RESET if state.reset else HOLD_DONE_STOPPED if watch.stop_rows else HOLD_DONE).strip()
                    if reading:
                        meter_rows.append([round(watch.held_s, 3), reading])
                    if away and state.reset is None and not watch.stop_rows:
                        keyboard.go(watched, BACK_HOME)
                    if away and state.reset is None and watch.stop_rows:
                        # Nothing moves after a stop rule, one that crossed while the question waited included (owner
                        # OQ-FV-1, verifier finding FVQ-2): the 12 V switch ends the session (instruction 4).
                        summary["end_glide"] = {"ok": False, "message": "not tried: a stop rule crossed"}
                    elif away:
                        glide = state.glide(home=True)
                        summary["end_glide"] = {"ok": glide.ok, "message": glide.message}
                        if not glide.ok:
                            refused_end = glide
                            live.put(glide.message)
        if (args.part in ("fall", "both") and refused is None and refused_end is None and not interrupted
                and state.reset is None and not (watch is not None and watch.stop_rows)):
            summary["fall"] = falls(state, asked, live.put, fall_tables, announced=not holds)
    except KeyboardInterrupt:
        interrupted = True
    except BaseException as exc:  # noqa: BLE001 - every way out ends by where the arm is, then is raised again
        error = exc

    # The end, by where the arm is (P15-1): the operator's 12 V switch is told first, before the record. At HOME is
    # a fresh reading's, never the belief that a glide once got there (verifier finding RVQ-4). Nothing between the
    # session and its record loses the record (verifier finding FVQ-1): a step that fails keeps its exception (the
    # pattern of ``BenchArm.close``) and leaves the arm unread, a Ctrl+C is held while the arm is read and the record
    # written; each is raised once the record is written.
    late = []

    def later(step, fallback=None):
        try:
            return step()
        except BaseException as exc:  # noqa: BLE001 - the record comes first, the exception after it
            late.append(exc)
            return fallback

    def take_late():
        """What ended the end early counts as what ended the session."""
        nonlocal interrupted, error
        for exc in late:
            if isinstance(exc, KeyboardInterrupt):
                interrupted = True
            elif error is None:
                error = exc

    stopped = watch is not None and bool(watch.stop_rows)
    left = "the end did not finish"     # until the end decides: no question before a torque-off
    tables, parameters, summary_error, folder = {}, {}, None, None
    verdict = "fail" if holds else "no_bar"

    def write():
        return record.write_record(
            GATE, script, started_at=started_at, rig=record.rig(args), firmware=None,
            parameters=parameters, summary=summary,
            proposed_bar={"servos": list(HEALTH_SERVOS), "current_ma_max": BAR_CURRENT_MA,
                          "temperature_c_max": BAR_TEMPERATURE_C, "flags": [], "unexpected_torque_off": 0,
                          "fresh_share_min": FRESH_SHARE_MIN, "stop_rule_crossings": 0, "hold_s": args.hold_s},
            verdict=verdict, raw_tables=tables, notes=args.notes, records_dir=args.records_dir)

    with record.signals_held(late):
        try:
            later(lambda: state.at_end(d["HOME_JOINTS_RAD"]))
            take_late()
            left = None
            if state.reset is not None:
                left = f"servo reset: {state.reset}"
                live.put(RESET_LEFT.format(state.reset))
            elif stopped and state.where != "limp":
                left = "a stop rule crossed: the arm is left to the 12 V switch"
                live.put(later(lambda: left_line(arm, STOPPED_LEFT), STOPPED_LEFT))
            elif state.where == "unread":
                left = "no reading of the arm at the end"
                live.put(later(lambda: left_line(arm, LEFT_UNREAD), LEFT_UNREAD))
            elif state.where == "away":
                left = ("Ctrl+C away from HOME" if interrupted
                        else f"error away from HOME: {type(error).__name__}: {error}" if error is not None
                        else "the glide back to HOME was refused" if refused_end is not None
                        else f"refused away from HOME: {refused}" if refused is not None
                        else "energised away from HOME at the end")
                live.put(later(lambda: left_line(arm, LEFT_AWAY_FROM_HOME), LEFT_AWAY_FROM_HOME))
            take_late()
            summary.update(interrupted=interrupted, left_energised=left, reset=state.reset,
                           error=None if error is None else f"{type(error).__name__}: {error}")
            if refused is not None:
                summary["refused"] = refused
            # A defect from here to the record loses neither the record nor its raw tables (verifier finding RVQ-6).
            try:
                tables.update(meter=(["t_s", "text"], meter_rows), **fall_tables,
                              hold=(HOLD_HEADER, watch.health_rows if watch else []),
                              hold_joints=(["t_s", "sid", "tick", "rad"], watch.joint_rows if watch else []),
                              stop_rules=(["t_s", "sid", "rule", "value"], watch.stop_rows if watch else []))
                parameters = _parameters(arm, args)
                verdict = "no_bar"
                if holds:
                    summary["held_s"] = round(watch.held_s, 1)
                    rows = watch.health_rows[:watch.hold_rows]
                    summary["first_15_min"] = _stats(rows, FIRST_PART_S, watch.hold_due)
                    summary["whole"] = _stats(rows, float("inf"), watch.hold_due)
                    summary["sag_rad"] = {
                        "settled": {str(joint): round(dev, 4) for joint, dev in watch.settled.items()},
                        "growth": {str(joint): round(dev, 4) for joint, dev in watch.growth.items()}}
                    summary["stop_rules"] = {"crossings": len(watch.stop_rows),
                                             "first": watch.stop_rows[0] if watch.stop_rows else None}
                    failures = judge(summary["whole"], watch.held_s, args.hold_s, watch.stop_rows)
                    for why in (error is not None and f"ended by an error: {summary['error']}",
                                left is not None and f"left energised: {left}",
                                refused is not None and f"the start was refused: {refused}",
                                refused_end is not None
                                and f"the glide back to HOME was refused: {refused_end.message}"):
                        if why:
                            failures.insert(0, why)
                    summary["failures"] = failures
                    verdict = "fail" if failures else "pass"
            except BaseException as exc:  # noqa: BLE001 - the record and its raw tables come first, the defect after
                summary_error = exc
                summary["summary_error"] = f"{type(exc).__name__}: {exc}"
                verdict = "fail" if holds else "no_bar"
        except BaseException as exc:  # noqa: BLE001 - a step that failed outside ``later``: the record all the same
            late.append(exc)
            if left == "the end did not finish":
                live.put(later(lambda: left_line(arm, LEFT_UNREAD), LEFT_UNREAD))
        finally:
            folder = later(write)

    # At HOME the question comes after the record, and only its answer lets the torque go off on the way out; asked
    # only of an arm the end found at HOME with no reset and no stop rule.
    if left is None and state.where == "home" and state.reset is None and not stopped:
        later(lambda: bench_arm.ask_then_release(arm, asked))
    live.put(f"verdict by script: {verdict}\nrecord: {folder or 'none written'}")
    take_late()
    if left is not None and error is None and not interrupted:
        asked(closing_prompt(arm, refused_end))
    if error is not None:
        raise error
    if interrupted:
        raise KeyboardInterrupt
    if summary_error is not None:
        raise summary_error
    return verdict


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    bench_bus.add_port_arguments(ap)
    ap.add_argument("--tower-kit", action="store_true",
                    help="the camera tower kit is mounted: every glide is also judged by the driver's tower check")
    ap.add_argument("--part", choices=("hold", "fall", "both"), default="both")
    ap.add_argument("--hold-s", type=float, default=HOLD_S)
    ap.add_argument("--pose", nargs="+", default=["home"], metavar="POSE",
                    help=f"the hold's pose: {' or '.join(HOLD_POSES)} (default home), or five joint values in radians")
    ap.add_argument("--payload-g", type=float, default=0.0, help="grams taped at the claw's fingertip (recorded)")
    ap.add_argument("--falls-with-payload", action="store_true",
                    help="with --part both: keep the --payload-g bag on for the falls (refused otherwise)")
    record.add_rig_arguments(ap)
    args = ap.parse_args(argv)
    try:
        args.pose = resolve_pose(args.pose)
    except ValueError as exc:
        ap.error(str(exc))
    if not (math.isfinite(args.payload_g) and args.payload_g >= 0.0):
        ap.error("--payload-g takes the grams taped at the fingertip, 0 or more")
    if args.part == "fall" and (args.pose[0] != "home" or args.payload_g):
        ap.error("--pose and --payload-g set the hold; --part fall holds nothing")
    if args.part == "both" and args.payload_g and not args.falls_with_payload:
        ap.error("--payload-g with --part both (the default) runs the falls with the bag taped on: pass --part hold, "
                 "or --falls-with-payload to say so")
    return args


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    bench_bus.require_bench(args)
    started_at = record.utc_now()
    arm = bench_arm.protect(bench_arm.BenchArm(bench_bus.open_bus(args.port), tower_kit=args.tower_kit))
    keyboard.KEYBOARD.listen()          # the meter's readings are typed while the arm holds
    try:
        with arm:
            verdict = run(arm, args, started_at, lines=keyboard.KEYBOARD)
    except (KeyboardInterrupt, EOFError):
        return 130
    return 0 if verdict in ("pass", "no_bar") else 1


if __name__ == "__main__":
    sys.exit(main())
