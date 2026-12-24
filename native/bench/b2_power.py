# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B2b–d: the V1's supply under motion, a blocked joint, and the leader's hot-plug (spec B, B02;
appendix proofs §2).

Today's driver on the plain adapter (``lib/bench_arm``), one ``--profile`` per run:

- ``stress`` (B2b): 10 minutes of legs through every joint and the claw (HOME, the observation pose, two
  hovers left and right; each leg the server's ``build_segment`` quintic with its velocity floor, installed
  whole, judged first by the driver's floor check and, with ``--tower-kit``, its tower check), one servo's
  health block per 50 Hz tick (round robin). The first health row that shows a servo reset (Torque_Enable 0)
  or silent ends the stress at once: the arm stops where it is and no further leg starts. The 12 V input
  current, the supply's rating and the connector temperature come from the meter, the supply's label and the
  IR thermometer: the script asks for them at the end.
  Proposed bars: no servo reset, every servo's voltage ≥ 10.8 V, a supply rating ≥ 1.25 × the input current's
  p99.9 (and ≥ 8 A), a connector temperature rise ≤ 30 K.
- ``blocked`` (B2c): joint 2 or 3 (``--joint``) driven slowly against a padded fixture; the blocked servo's
  health every tick, the others round robin, for the move and 5 s more; then its goal is set to where it
  stopped (it no longer presses on the pad) and, after the operator's Enter, the torque goes off. With
  ``--b2b-p999-a`` the fuse proposal is the next standard value ≥ 1.5 × B2b's p99.9 and below the XT60's
  rating. Proposed bars: no other servo resets (the blocked servo's flags are recorded, F5),
  and the joint really was blocked (it ended at least 0.05 rad short of its target).
- ``leader-hotplug`` (B2d): the follower held at HOME while the leader's USB and 12 V are plugged and unplugged
  10 times; type ``plug`` or ``unplug`` and Enter at each event. Every servo's voltage and Torque_Enable every
  tick. Proposed bars: no follower servo reset, the follower's voltage dip ≤ 0.5 V.

    python native/bench/b2_power.py --bench --port COM7 --profile stress --arm-serial V1-0001
"""

from __future__ import annotations

import argparse
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import bench_arm, bench_bus, record  # noqa: E402

GATES = {"stress": "B2b", "blocked": "B2c", "leader-hotplug": "B2d"}
SIX = (1, 2, 3, 4, 5, 6)
STRESS_S = 600.0
STRESS_LEG_S = 1.0                  # requested; the velocity floor stretches the long legs
BAR_MIN_VOLTAGE_DV = 108
BAR_SUPPLY_FACTOR = 1.25
BAR_SUPPLY_MIN_A = 8.0
BAR_CONNECTOR_RISE_K = 30.0
BLOCK_MOVE_RAD = 0.4
BLOCK_MOVE_S = 8.0
BLOCK_OBSERVE_S = 5.0
BLOCK_MIN_ERROR_RAD = 0.05          # a joint the fixture really held ends at least this short of its target
BLOCK_EASE_S = 0.5                  # then its goal is set to where it stopped, so it stops pressing on the pad
FUSE_FACTOR = 1.5
FUSE_STANDARD_A = (5, 7.5, 10, 15, 20, 25, 30, 40)   # automotive blade fuses
XT60_RATING_A = 60.0
HOTPLUG_EVENTS = 20                 # plug and unplug, 10 times
HOTPLUG_MAX_S = 900.0
BASELINE_S = 2.0
BAR_DIP_DV = 5
# The stress cycle: the poses a program reaches (HOME, the observation pose, the hovers left and right; see
# lib/bench_arm.py), the claw opened and closed on the way. It starts and ends at HOME.
STRESS_CYCLE = tuple(arm + (claw,) for arm, claw in (
    (bench_arm.OBSERVATION_ARM_RAD, bench_arm.CLAW_CLOSED_RAD), (bench_arm.HOVER_LEFT_ARM_RAD, bench_arm.CLAW_OPEN_RAD),
    (bench_arm.HOVER_RIGHT_ARM_RAD, bench_arm.CLAW_CLOSED_RAD), (bench_arm.HOME_ARM_RAD, bench_arm.CLAW_OPEN_RAD)))


def _health_row(t_s, h):
    return [round(t_s, 3), h.sid, int(h.ok), h.voltage_dv, h.temperature_c, h.status, h.current_ma, h.torque_enable]


HEALTH_HEADER = ["t_s", "sid", "ok", "voltage_dv", "temperature_c", "status", "current_ma", "torque_enable"]


def _per_servo(rows):
    out = {}
    for sid in SIX:
        good = [r for r in rows if r[1] == sid and r[2]]
        out[str(sid)] = {"samples": len([r for r in rows if r[1] == sid]), "read_failures": sum(
            1 for r in rows if r[1] == sid and not r[2]),
            "min_voltage_dv": min((r[3] for r in good), default=None),
            "max_current_ma": max((r[6] for r in good), default=None),
            "max_temperature_c": max((r[4] for r in good), default=None),
            "status_bits": sorted({r[5] for r in good if r[5]}),
            "torque_off_samples": sum(1 for r in good if r[7] == 0)}
    return out


def _number(text):
    try:
        value = float(text.strip().replace(",", "."))
    except ValueError:
        return None
    return value if math.isfinite(value) and value >= 0 else None


class _Stopped(Exception):
    """A servo reset (Torque_Enable 0) or went silent (a failed health read): the stress ends there."""

    def __init__(self, row):
        super().__init__(row)
        self.row = row


def _judge_supply(p999, rating, rise):
    """The supply bars of B2b, each judged only from what the operator entered: (the rating needed, the failures, what nobody
    entered — no fault of the supply)."""
    failures, not_read = [], []
    needed = None if p999 is None else round(max(BAR_SUPPLY_MIN_A, BAR_SUPPLY_FACTOR * p999), 2)
    if p999 is None:
        not_read.append("no input-current p99.9 entered: the supply bar cannot be judged")
    elif rating is None:
        not_read.append("no supply rating entered: the supply bar cannot be judged")
    elif rating < needed:
        failures.append(f"supply rating {rating} A < {needed} A ({BAR_SUPPLY_FACTOR} × p99.9, at least "
                        f"{BAR_SUPPLY_MIN_A} A)")
    if rise is None:
        not_read.append("no connector temperature rise entered: its bar cannot be judged")
    elif rise > BAR_CONNECTOR_RISE_K:
        failures.append(f"connector rise {rise} K > {BAR_CONNECTOR_RISE_K} K")
    return needed, failures, not_read


def stress(arm, args, ask, say):
    """The B2b cycle. The first health row that shows a servo reset (Torque_Enable 0) or silent (a failed
    read) — or, before each leg, any servo's Torque_Enable not 1 — ends it at once: the leg in progress is
    stopped where the arm is (``halt``), no further leg starts, and where it stopped is recorded."""
    rows, legs = [], []
    t0 = arm.time.monotonic()

    def t_now():
        return arm.time.monotonic() - t0

    def on_tick(a, k, _t_s):
        row = _health_row(t_now(), a.health(SIX[k % len(SIX)]))
        rows.append(row)
        if not row[2] or row[7] == 0:
            raise _Stopped(row)

    def check_all():
        """Every servo's Torque_Enable before a leg starts (one SYNC_READ): a reset the round robin has not
        reached yet never gets a new leg."""
        with arm.node._bus_lock:
            torques = arm.bus.torques(SIX)
        for sid in SIX:
            if torques.get(sid) != 1:
                ok = sid in torques
                raise _Stopped([round(t_now(), 3), sid, int(ok), None, None, None, None, torques.get(sid)])

    refused = stopped = None
    while t_now() < args.duration_s and refused is None and stopped is None:
        for pose in STRESS_CYCLE:
            try:
                check_all()
                glide = arm.glide_to(pose, STRESS_LEG_S, on_tick=on_tick)
            except _Stopped as stop:
                arm.halt()
                at = arm.read_positions()
                stopped = {"t_s": stop.row[0], "sid": stop.row[1],
                           "reason": "health read failed" if not stop.row[2] else "torque_enable 0",
                           "leg": len(legs) + 1, "to": list(pose),
                           "positions_rad": None if at is None else [round(q, 4) for q in at]}
                say(f"Servo {stopped['sid']}: {stopped['reason']} at {stopped['t_s']} s — the stress stopped; the "
                    "arm holds where it is.")
                break
            legs.append({"t_s": round(t_now(), 3), "to": list(pose), "ok": glide.ok})
            if not glide.ok:
                refused = glide.message
                say(refused)
                break
            if t_now() >= args.duration_s:
                break
    summary = {"stress_s": round(t_now(), 1), "legs": len(legs), "refused": refused, "stopped": stopped,
               "servos": _per_servo(rows)}
    p999 = _number(ask("The meter's 12 V input current, p99.9 or peak (A), or Enter: "))
    rating = _number(ask("The supply's rated current (A, its label), or Enter: "))
    rise = _number(ask("The connector's temperature rise (K, IR thermometer), or Enter: "))
    needed, failures, summary["not_read"] = _judge_supply(p999, rating, rise)
    summary.update(input_current_p999_a=p999, supply_rating_a=rating, supply_rating_needed_a=needed,
                   connector_rise_k=rise)
    if refused is not None:
        failures.insert(0, f"a leg was refused: {refused}")
    if stopped is not None:
        failures.insert(0, f"stopped at {stopped['t_s']} s: servo {stopped['sid']} {stopped['reason']} (a reset?)")
    for sid, s in summary["servos"].items():
        if s["torque_off_samples"] or s["read_failures"]:
            failures.append(f"servo {sid}: {s['torque_off_samples']} Torque_Enable 0, {s['read_failures']} failed "
                            "reads (a reset?)")
        if s["min_voltage_dv"] is not None and s["min_voltage_dv"] < BAR_MIN_VOLTAGE_DV:
            failures.append(f"servo {sid}: {s['min_voltage_dv'] / 10:.1f} V < {BAR_MIN_VOLTAGE_DV / 10:.1f} V")
    bar = {"servo_resets": 0, "min_voltage_dv": BAR_MIN_VOLTAGE_DV, "supply_rating_factor": BAR_SUPPLY_FACTOR,
           "supply_rating_min_a": BAR_SUPPLY_MIN_A, "connector_rise_k_max": BAR_CONNECTOR_RISE_K}
    return summary, failures, bar, {"health": (HEALTH_HEADER, rows)}


def fuse_proposal(p999_a):
    want = FUSE_FACTOR * p999_a
    for rating in FUSE_STANDARD_A:
        if rating >= want and rating < XT60_RATING_A:
            return rating
    return None


def blocked(arm, args, ask, say):
    joint = args.joint
    index = joint - 1
    start = arm.read_positions()
    if start is None:
        return {"joint": joint, "refused": "no reading of the arm"}, ["no reading of the arm"], {}, {}
    target = list(start)
    target[index] += math.copysign(BLOCK_MOVE_RAD, args.direction)
    ask(f"Set the padded fixture so it stops joint {joint} within {BLOCK_MOVE_RAD} rad of its "
        f"{'positive' if args.direction > 0 else 'negative'} direction. Hand near the 12 V switch. Enter to move ")
    rows = []
    t0 = arm.time.monotonic()

    def on_tick(a, k, t_s):
        t = a.time.monotonic() - t0
        rows.append(_health_row(t, a.health(joint)))
        others = [sid for sid in SIX if sid != joint]
        rows.append(_health_row(t, a.health(others[k % len(others)])))

    glide = arm.glide_to(target, BLOCK_MOVE_S, on_tick=on_tick)
    if glide.ok:
        arm.hold(BLOCK_OBSERVE_S, on_tick=on_tick)
    final = arm.read_positions()
    eased = None
    if final is not None:
        # Hold where it stopped: the goal set to the measured pose, so the joint stops pressing on the pad
        # while the operator reads the question below.
        eased = arm.glide_to(list(final), BLOCK_EASE_S).ok
    ask(bench_arm.LIMP_AT_END)
    arm.torque_off()
    per = _per_servo(rows)
    mine = per[str(joint)]
    # How far short of its target the fixture held the joint (positive: short of it, in the driven direction).
    error = None if final is None else round(args.direction * (target[index] - final[index]), 4)
    summary = {"joint": joint, "direction": args.direction, "glide": glide.ok, "refused": None if glide.ok else
               glide.message, "target_rad": round(target[index], 4),
               "final_rad": None if final is None else round(final[index], 4), "final_error_rad": error,
               "eased_to_final": eased,
               "blocked_servo": mine, "others": {k: v for k, v in per.items() if k != str(joint)}}
    failures = [] if glide.ok else [f"the move was refused: {glide.message}"]
    if error is None:
        failures.append(f"no reading of joint {joint} at the end: whether it was blocked is unknown")
    elif error < BLOCK_MIN_ERROR_RAD:
        failures.append(f"joint {joint} was not blocked: it ended {error:.3f} rad short of its target (a fixture "
                        f"stops it at least {BLOCK_MIN_ERROR_RAD} rad short)")
    for sid, s in summary["others"].items():
        if s["torque_off_samples"] or s["read_failures"]:
            failures.append(f"servo {sid} reset or went silent while joint {joint} was blocked")
    if args.b2b_p999_a is not None:
        summary["fuse_proposal_a"] = fuse_proposal(args.b2b_p999_a)
    bar = {"other_servo_resets": 0, "fuse_factor": FUSE_FACTOR, "fuse_below_a": XT60_RATING_A,
           "blocked_short_rad_min": BLOCK_MIN_ERROR_RAD}
    return summary, failures, bar, {"health": (HEALTH_HEADER, rows)}


class _Done(Exception):
    """The operator logged every plug event: the hot-plug run is over."""


def hotplug(arm, args, lines, say):
    rows, events = [], []
    t0 = arm.time.monotonic()

    def on_tick(a, k, t_s):
        t = round(a.time.monotonic() - t0, 3)
        with a.node._bus_lock:
            volts = a.bus.voltages(SIX)
            torques = a.bus.torques(SIX)
        for sid in SIX:
            rows.append([t, sid, volts.get(sid), torques.get(sid)])
        events.extend(lines.drain())
        if len(events) >= HOTPLUG_EVENTS:
            raise _Done

    say(f"Plug and unplug the leader's USB and 12 V {HOTPLUG_EVENTS // 2} times; type plug or unplug and Enter "
        "at each event.")
    try:
        arm.hold(args.duration_s, on_tick=on_tick)
    except _Done:
        pass
    summary = {"events": events, "servos": {}}
    failures = []
    if len(events) < HOTPLUG_EVENTS:
        failures.append(f"{len(events)} of {HOTPLUG_EVENTS} events")
    for sid in SIX:
        mine = [r for r in rows if r[1] == sid]
        base = [r[2] for r in mine if r[0] <= BASELINE_S and r[2] is not None]
        seen = [r[2] for r in mine if r[2] is not None]
        baseline = statistics.median(base) if base else None
        dip = None if baseline is None or not seen else baseline - min(seen)
        missed = sum(1 for r in mine if r[2] is None)
        off = sum(1 for r in mine if r[3] == 0)
        summary["servos"][str(sid)] = {"baseline_dv": baseline, "min_dv": min(seen, default=None), "dip_dv": dip,
                                       "missed_reads": missed, "torque_off_samples": off}
        if off or missed:
            failures.append(f"servo {sid}: {off} Torque_Enable 0, {missed} missed reads (a reset?)")
        if dip is not None and dip > BAR_DIP_DV:
            failures.append(f"servo {sid}: voltage dip {dip / 10:.1f} V > {BAR_DIP_DV / 10:.1f} V")
    bar = {"follower_resets": 0, "dip_dv_max": BAR_DIP_DV}
    tables = {"voltages": (["t_s", "sid", "voltage_dv", "torque_enable"], rows), "events": (["t_s", "text"], events)}
    return summary, failures, bar, tables


def _parameters(arm, args):
    return {"profile": args.profile, "duration_s": args.duration_s, "joint": args.joint,
            "direction": args.direction, "tower_kit": arm.tower_kit, "port": args.port}


def run(arm, args, started_at, ask=input, lines=None, say=print, script=__file__):
    lines = lines or bench_arm.ScriptedLines()
    gate = GATES[args.profile]
    record.preflight(gate, script, started_at=started_at, rig=record.rig(args), parameters=_parameters(arm, args),
                     notes=args.notes)
    probe = arm.probe()
    if not probe.ok:
        raise SystemExit(probe.message)
    energised = arm.energise()
    if not energised.ok:
        raise SystemExit(energised.message)
    glide = arm.glide_home()
    if not glide.ok:
        raise SystemExit(glide.message)
    if args.profile == "stress":
        summary, failures, bar, tables = stress(arm, args, ask, say)
        if summary["stopped"] is None and arm.node._torque_on:
            arm.glide_home()          # the duration may end anywhere in the cycle; never after a stop
    elif args.profile == "blocked":
        summary, failures, bar, tables = blocked(arm, args, ask, say)
    else:
        summary, failures, bar, tables = hotplug(arm, args, lines, say)
    summary["failures"] = failures
    not_read = summary.get("not_read", [])
    verdict = "fail" if failures else "no_bar" if not_read else "pass"
    folder = bench_arm.write_then_release(arm, ask, lambda: record.write_record(
        gate, script, started_at=started_at, rig=record.rig(args), firmware=None,
        parameters=_parameters(arm, args), summary=summary, proposed_bar=bar, verdict=verdict, raw_tables=tables,
        notes=args.notes, records_dir=args.records_dir))
    print(f"verdict by script: {verdict}" + "".join(f"\n  - {f}" for f in failures + not_read) + f"\nrecord: {folder}",
          flush=True)
    return verdict


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    bench_bus.add_port_arguments(ap)
    ap.add_argument("--profile", choices=sorted(GATES), required=True)
    ap.add_argument("--joint", type=int, choices=(2, 3), default=3,
                    help="blocked: the joint driven against the fixture")
    ap.add_argument("--direction", type=int, choices=(-1, 1), default=1, help="blocked: the direction it is driven")
    ap.add_argument("--duration-s", type=float, default=None, help="stress: 600 s; leader-hotplug: at most 900 s")
    ap.add_argument("--b2b-p999-a", type=float, default=None, help="blocked: B2b's input-current p99.9 (A)")
    ap.add_argument("--tower-kit", action="store_true",
                    help="the camera tower kit is mounted: every move is also judged by the driver's tower check")
    record.add_rig_arguments(ap)
    args = ap.parse_args(argv)
    if args.duration_s is None:
        args.duration_s = HOTPLUG_MAX_S if args.profile == "leader-hotplug" else STRESS_S
    bench_bus.require_bench(args)
    started_at = record.utc_now()
    arm = bench_arm.protect(bench_arm.BenchArm(bench_bus.open_bus(args.port), tower_kit=args.tower_kit))
    lines = bench_arm.OperatorLines()   # the one reader of stdin: every question goes through it too
    try:
        with arm:
            verdict = run(arm, args, started_at, ask=lines.ask, lines=lines)
    except KeyboardInterrupt:
        return 130
    return 0 if verdict == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
