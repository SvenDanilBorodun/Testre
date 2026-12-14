# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench RG-H1 (= B2a): the V1 holding HOME for 15 minutes and on to 2 hours, and where the limp V1 falls
(spec B, B02; appendix proofs §2, owner decisions D49 and R5).

Today's driver on the plain adapter (``lib/bench_arm``): the probe, the energise, the HOME glide (the driver's
floor check; with ``--tower-kit`` also its tower check), then the hold. Every second: servos 2–4's
Present_Current, Present_Temperature, status flags and Torque_Enable, and the six joint readings. The 12 V
input current comes from the meter: type a reading in amperes and Enter at any time (the script asks at the
start, at 15 minutes and at the end); every line is stored with its run time.

Then the limp-fall record (owner R5): from HOME, from the observation pose and from a far reach at the zone's
edge, the torque switched off with the operator's hand near (not on) the arm and a 60 fps video running. The
fall is read at 50 Hz, the final pose read back, and the driver's joint-2 gravity torque and
``limp_fall_direction`` at the start pose are recorded beside what happened and whether the arm touched the
tower kit. A start within ``RECORD_BAND_NM`` of the limp-fall threshold, or below it, carries no expected
direction (owner decision 2026-12-14, „Record, don't judge": those falls set the real threshold). Between two
falls the arm is laid forward by hand and glided back by the driver's own HOME glide.

Proposed bars (the owner approves or changes them, D49): servo 3 ≤ 1.5 A (about 75 % of its trip); servos
2–4 ≤ 60 °C, no overload or over-current flag and no unexpected Torque_Enable 0 over the whole hold. The fall
has no bar: it is a record the owner reads before signing off the idle torque-off.

    python native/bench/rg_h1_hold_home.py --bench --port COM7 --arm-serial V1-0001 --tower-kit
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import bench_arm, bench_bus, record  # noqa: E402

GATE = "RG-H1"
HEALTH_SERVOS = (2, 3, 4)
BAR_SERVO = 3
BAR_CURRENT_MA = 1500.0
BAR_TEMPERATURE_C = 60
FLAGS = {0x20: "overload", 0x08: "overcurrent"}
HOLD_S = 7200.0
FIRST_PART_S = 900.0
SAMPLE_EVERY_TICKS = 50            # 1 Hz at the driver's 50 Hz
MOVE_DURATION_S = 2.5              # a program move's requested duration (motion.DEFAULT_MOVE_DURATION_S)
FALL_RECORD_S = 4.0
# A fall start is judged against the driver's direction only when its joint-2 gravity torque is at least
# LIMP_FALL_THRESHOLD_NM + RECORD_BAND_NM from zero; nearer, the fall is recorded with no expectation.
RECORD_BAND_NM = 0.05
GLIDE_ATTEMPTS = 3
# The fall's start poses, the claw open (lib/bench_arm.py names their sources).
FALL_STARTS = (("home", None),
               ("observation", bench_arm.OBSERVATION_ARM_RAD + (bench_arm.CLAW_OPEN_RAD,)),
               ("far_reach", bench_arm.FAR_REACH_ARM_RAD + (bench_arm.CLAW_OPEN_RAD,)))


def _joint_rows(arm, t_s, positions):
    d = arm.driver
    return [[t_s, sid, d["rad_to_tick"](q, sign), repr(q)]
            for sid, q, sign in zip(d["SERVO_IDS"], positions, d["JOINT_SIGNS"])]


def _stats(rows, until_s):
    """Per servo of ``HEALTH_SERVOS``: the largest current and temperature, the flags and Torque_Enable 0
    seen in the health rows up to ``until_s``."""
    out = {}
    for sid in HEALTH_SERVOS:
        mine = [r for r in rows if r[1] == sid and r[0] <= until_s]
        good = [r for r in mine if r[2]]
        out[str(sid)] = {
            "samples": len(mine), "read_failures": len(mine) - len(good),
            "max_current_ma": max((r[6] for r in good), default=None),
            "max_temperature_c": max((r[4] for r in good), default=None),
            "min_voltage_dv": min((r[3] for r in good), default=None),
            "flags": sorted({name for r in good for bit, name in FLAGS.items() if r[5] & bit}),
            "torque_off_samples": sum(1 for r in good if r[7] == 0),
        }
    return out


def judge(whole, hold_s, wanted_s):
    failures = []
    if hold_s < wanted_s:
        failures.append(f"held {hold_s:.0f} s of {wanted_s:.0f} s")
    for sid, s in whole.items():
        if s["samples"] == 0:
            failures.append(f"servo {sid}: no health read")
        elif s["read_failures"]:
            failures.append(f"servo {sid}: {s['read_failures']} of {s['samples']} health reads failed")
        if s["max_temperature_c"] is not None and s["max_temperature_c"] > BAR_TEMPERATURE_C:
            failures.append(f"servo {sid}: {s['max_temperature_c']} °C > {BAR_TEMPERATURE_C} °C")
        if s["flags"]:
            failures.append(f"servo {sid}: flags {s['flags']}")
        if s["torque_off_samples"]:
            failures.append(f"servo {sid}: Torque_Enable read 0 {s['torque_off_samples']} times while held")
    current = whole[str(BAR_SERVO)]["max_current_ma"]
    if current is not None and current > BAR_CURRENT_MA:
        failures.append(f"servo {BAR_SERVO}: {current:.0f} mA > {BAR_CURRENT_MA:.0f} mA")
    return failures


def hold(arm, args, lines, health_rows, joint_rows, meter_rows):
    """The hold: ``(seconds held, interrupted)``; Ctrl+C ends it early and is reported, never swallowed."""
    told = {"first": False}

    def on_tick(a, k, t_s):
        for t_line, text in lines.drain():
            meter_rows.append([t_line, text])
        if k % SAMPLE_EVERY_TICKS:
            return
        t = round(t_s, 3)
        for sid in HEALTH_SERVOS:
            h = a.health(sid)
            health_rows.append([t, sid, int(h.ok), h.voltage_dv, h.temperature_c, h.status, h.current_ma,
                                h.torque_enable])
        if a.node._last_positions is not None:
            joint_rows.extend(_joint_rows(a, t, a.node._last_positions))
        if not told["first"] and t_s >= FIRST_PART_S:
            told["first"] = True
            print("15 minutes held: type the meter's 12 V input current (A) and Enter.", flush=True)

    t0 = arm.time.monotonic()
    interrupted = False
    try:
        arm.hold(args.hold_s, on_tick=on_tick)
    except KeyboardInterrupt:
        interrupted = True
    for t_line, text in lines.drain():
        meter_rows.append([t_line, text])
    return arm.time.monotonic() - t0, interrupted


LIFT_PROMPT = "The arm is limp now: lift it a little (lay it forward, clear of the tower), then press Enter "


def reposition_prompt(arm, glide):
    """What the operator does after a refused HOME glide. A joint whose reading lies more than
    ``TOWER_WINDOW_TOLERANCE_TICKS`` (4) outside its EEPROM window (the torque-on's pull-in stops within the
    servo's dead zone of it) makes the driver's tower check refuse the glide as unjudgeable, and lifting the arm
    does not move that joint: name it and say which way."""
    outside = [] if glide.start is None else [
        (i, round(ticks), side) for i, (ticks, side) in enumerate(arm.window_excess(glide.start)) if side]
    if not outside:
        return LIFT_PROMPT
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
    return "The arm is limp now; " + "; ".join(parts) + ". Then press Enter "


def _to_start(arm, name, pose, ask, say):
    """The arm, energised, at ``pose`` (HOME when None): the driver's HOME glide from where it lies, the
    operator moving it (``reposition_prompt``) when it is refused. None, or the reason it could not get there."""
    for _attempt in range(GLIDE_ATTEMPTS):
        if not arm.node._torque_on:
            energised = arm.energise()
            if not energised.ok:
                say(energised.message)
                ask("Turn the named joint back by hand as the message says, then press Enter to try again ")
                continue
        glide = arm.glide_home()
        if not glide.ok:
            say(glide.message)
            arm.torque_off()
            ask(reposition_prompt(arm, glide))
            continue
        if pose is None:
            return None
        glide = arm.glide_to(pose, MOVE_DURATION_S)
        return None if glide.ok else f"{name}: {glide.message}"
    return f"{name}: no HOME glide after {GLIDE_ATTEMPTS} attempts"


def fall_expectation(arm, start):
    """At the reading ``start``: joint 2's gravity torque (N·m), the direction the driver publishes, whether the
    fall is judged, and the expected direction (``None``: recorded only, see ``RECORD_BAND_NM``)."""
    tau2, published = None, "unknown"
    if start is not None:
        torques = arm.geometry.limp_gravity_torques(list(start)[:arm.driver["N_ARM_JOINTS"]])
        tau2 = None if torques is None else torques[0]
        published = arm.driver["tower_fall"](start)
    judged = tau2 is not None and abs(tau2) >= arm.geometry.LIMP_FALL_THRESHOLD_NM + RECORD_BAND_NM
    return {"tau2_nm": None if tau2 is None else round(tau2, 4), "published_fall": published, "judged": judged,
            "expected_fall": published if judged else None}


def falls(arm, ask, say, fall_tables):
    out = {}
    for name, pose in FALL_STARTS:
        refused = _to_start(arm, name, pose, ask, say)
        if refused is not None:
            out[name] = {"refused": refused}
            continue
        start = arm.read_positions()
        expectation = fall_expectation(arm, start)
        torque = "no reading" if expectation["tau2_nm"] is None else f"{expectation['tau2_nm']:+.3f} N·m"
        if expectation["judged"]:
            ask(f"{name}: joint 2's gravity torque {torque}; the driver expects the limp arm to fall "
                f"{expectation['expected_fall']}. A hand near, NOT on, the arm; nobody beside its fall direction; "
                "the 60 fps video running. Press Enter to switch the torque off ")
        else:
            ask(f"{name}: joint 2's gravity torque {torque}, within {RECORD_BAND_NM} N·m of the threshold or below "
                "it: no expected direction, the fall is recorded. A hand near, NOT on, the arm; nobody beside it on "
                "either side; the 60 fps video running. Press Enter to switch the torque off ")
        rows = []
        arm.node.on_joint_state = lambda msg, rows=rows: rows.extend(
            _joint_rows(arm, round(arm.time.monotonic(), 3), msg.position))
        torque_off_ok = arm.torque_off()
        try:
            arm.run(FALL_RECORD_S)
        finally:
            arm.node.on_joint_state = None
        final = arm.read_positions()
        touched = ask("Did the arm touch the tower kit? (y/n) ").strip().lower()[:1]
        fall_tables[f"fall_{name}"] = (["t_s", "sid", "tick", "rad"], rows)
        out[name] = {"start_rad": None if start is None else [round(q, 4) for q in start],
                     **expectation, "torque_off_ok": torque_off_ok,
                     "final_rad": None if final is None else [round(q, 4) for q in final],
                     "touched_tower_kit": {"y": True, "n": False}.get(touched)}
        ask("Lay the arm forward on the table, clear of the tower, then press Enter ")
    return out


def _parameters(arm, args):
    return {"hold_s": args.hold_s, "first_part_s": FIRST_PART_S, "part": args.part, "tower_kit": arm.tower_kit,
            "health_servos": list(HEALTH_SERVOS), "sample_hz": 1, "fall_record_s": FALL_RECORD_S,
            "fall_record_band_nm": RECORD_BAND_NM, "port": args.port}


def run(arm, args, started_at, ask=input, lines=None, say=print, script=__file__):
    """One RG-H1 session on ``arm``; returns the verdict (the record is written, also after Ctrl+C). The
    record's fixed fields are validated first, before anything is sent to the arm."""
    lines = lines or bench_arm.ScriptedLines()
    record.preflight(GATE, script, started_at=started_at, rig=record.rig(args), parameters=_parameters(arm, args),
                     notes=args.notes)
    probe = arm.probe()
    if not probe.ok:
        raise SystemExit(probe.message)
    health_rows, joint_rows, meter_rows, fall_tables = [], [], [], {}
    summary = {"probe_notes": list(probe.notes), "tower_kit": arm.tower_kit}
    interrupted = False
    try:
        if args.part in ("hold", "both"):
            refused = _to_start(arm, "home", None, ask, say)
            if refused is not None:
                raise SystemExit(refused)
            print("Holding HOME. Type the meter's 12 V input current (A) and Enter now, at 15 minutes and at "
                  "the end; Ctrl+C ends the hold early (the record is still written).", flush=True)
            held, interrupted = hold(arm, args, lines, health_rows, joint_rows, meter_rows)
            summary["held_s"] = round(held, 1)
            if not interrupted:
                reading = ask("Hold done: the meter's 12 V input current (A), or Enter ").strip()
                if reading:
                    meter_rows.append([round(held, 3), reading])
        if args.part in ("fall", "both") and not interrupted:
            summary["fall"] = falls(arm, ask, say, fall_tables)
    except KeyboardInterrupt:
        interrupted = True
    if interrupted:
        arm.torque_off()
    summary["interrupted"] = interrupted
    if args.part in ("hold", "both"):
        held = summary.get("held_s", 0.0)
        summary["first_15_min"] = _stats(health_rows, FIRST_PART_S)
        summary["whole"] = _stats(health_rows, float("inf"))
        summary["failures"] = judge(summary["whole"], held, args.hold_s)
        verdict = "fail" if summary["failures"] else "pass"
    else:
        verdict = "no_bar"
    tables = {"hold": (["t_s", "sid", "ok", "voltage_dv", "temperature_c", "status", "current_ma",
                        "torque_enable"], health_rows),
              "hold_joints": (["t_s", "sid", "tick", "rad"], joint_rows),
              "meter": (["t_s", "text"], meter_rows), **fall_tables}
    folder = bench_arm.write_then_release(arm, ask, lambda: record.write_record(
        GATE, script, started_at=started_at, rig=record.rig(args), firmware=None, parameters=_parameters(arm, args),
        summary=summary,
        proposed_bar={"servo": BAR_SERVO, "current_ma_max": BAR_CURRENT_MA, "temperature_c_max": BAR_TEMPERATURE_C,
                      "flags": [], "unexpected_torque_off": 0, "hold_s": args.hold_s},
        verdict=verdict, raw_tables=tables, notes=args.notes, records_dir=args.records_dir))
    print(f"verdict by script: {verdict}\nrecord: {folder}", flush=True)
    if interrupted:
        raise KeyboardInterrupt
    return verdict


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    bench_bus.add_port_arguments(ap)
    ap.add_argument("--tower-kit", action="store_true",
                    help="the camera tower kit is mounted: every glide is also judged by the driver's tower check")
    ap.add_argument("--part", choices=("hold", "fall", "both"), default="both")
    ap.add_argument("--hold-s", type=float, default=HOLD_S)
    record.add_rig_arguments(ap)
    args = ap.parse_args(argv)
    bench_bus.require_bench(args)
    started_at = record.utc_now()
    arm = bench_arm.protect(bench_arm.BenchArm(bench_bus.open_bus(args.port), tower_kit=args.tower_kit))
    lines = bench_arm.OperatorLines()   # the one reader of stdin: every question goes through it too
    try:
        with arm:
            verdict = run(arm, args, started_at, ask=lines.ask, lines=lines)
    except KeyboardInterrupt:
        return 130
    return 0 if verdict in ("pass", "no_bar") else 1


if __name__ == "__main__":
    sys.exit(main())
