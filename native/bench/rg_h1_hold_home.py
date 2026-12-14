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
fall is read at 50 Hz, the final pose read back, and the driver's ``limp_fall_direction`` at the start pose is
recorded beside what happened and whether the arm touched the tower kit. Between two falls the arm is laid
forward by hand and glided back by the driver's own HOME glide.

Proposed bars (the owner approves or changes them, D49): servo 3 ≤ 1.5 A (about 75 % of its trip); servos
2–4 ≤ 60 °C, no overload or over-current flag and no unexpected Torque_Enable 0 over the whole hold. The fall
has no bar: it is a record the owner reads before signing off the idle torque-off.

C1b (owner 2026-12-14): ``--pose`` sets the hold's pose — ``home`` (the default), ``stretched``
(``STRETCHED_ARM_RAD``: the upper arm upright, the claw level; it loads the shoulder where HOME loads the elbow) or
five joint values in radians — and ``--payload-g`` names the grams taped at the claw's fingertip. The pose is judged
before anything is sent to the arm (``pose_refusal``); the hold glides to HOME as above, then to the pose along a
program leg's path (``BenchArm.glide_to``, judged again from the real reading), and holds it with the same reads and
bars. The record's parameters carry the pose and the payload.

    python native/bench/rg_h1_hold_home.py --bench --port COM7 --arm-serial V1-0001 --tower-kit
    python native/bench/rg_h1_hold_home.py --bench --port COM7 --part hold --hold-s 120 --pose stretched --payload-g 50
"""

from __future__ import annotations

import argparse
import math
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


def falls(arm, ask, say, fall_tables):
    out = {}
    for name, pose in FALL_STARTS:
        refused = _to_start(arm, name, pose, ask, say)
        if refused is not None:
            out[name] = {"refused": refused}
            continue
        start = arm.read_positions()
        direction = arm.driver["tower_fall"](start) if start is not None else "unknown"
        ask(f"{name}: the driver expects the limp arm to fall {direction}. A hand near, NOT on, the arm; "
            "nobody beside its fall direction; the 60 fps video running. Press Enter to switch the torque off ")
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
                     "expected_fall": direction, "torque_off_ok": torque_off_ok,
                     "final_rad": None if final is None else [round(q, 4) for q in final],
                     "touched_tower_kit": {"y": True, "n": False}.get(touched)}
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
FINGERTIP_IN_FRAME5_M = (0.0, 0.0, 0.1086)
# The stretched pose: the upper arm upright (joint 2 at the URDF's right angle), the claw level as at HOME (joint 4 =
# joint 2 − joint 3), the elbow bent as far as 100 g allows at half the shoulder's rated torque by the central
# masses (the smallest joint 3 in 0.01 rad steps). It loads the shoulder where HOME loads the elbow, and C1b's bound
# (each of joints 2–4 below 60 % of its rated torque) holds with every link at its outer-high mass too: 100 g gives
# 57.5 / 44.7 / 38.4 % there. Leaning further out costs the shoulder fast: with the arm stretched level straight
# ahead it holds 1.63 N·m unloaded, 104 % of its rated torque.
STRETCHED_ARM_RAD = (0.0, 1.5708, 2.82, -1.2492, 0.0)
# (payload g, then joints 2, 3 and 4: gravity's torque in N·m, positive toward a larger joint value — the servo holds
# the opposite — and its share of the servo's rated torque in %), by the central masses. HOME for comparison: joint
# 3 holds 51.6 % unloaded and 76.8 % with 100 g. test_native_bench_scripts.py::HoldPose recomputes every number.
STRETCHED_BUDGET = (
    (0, (0.501, 31.9), (-0.364, 23.2), (-0.158, 16.1)),
    (20, (0.557, 35.5), (-0.413, 26.3), (-0.193, 19.7)),
    (50, (0.640, 40.8), (-0.487, 31.0), (-0.246, 25.1)),
    (100, (0.779, 49.6), (-0.610, 38.9), (-0.335, 34.1)),
)
HOLD_POSES = {"home": bench_arm.HOME_ARM_RAD, "stretched": STRETCHED_ARM_RAD}
# Every link box at least this far above the table on the way to a hold's pose (the driver's own glide tolerates
# 20 mm INTO it, its box model being pessimistic; a bench pose keeps clear of it by as much).
POSE_FLOOR_MARGIN_M = 0.020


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


def _pose_line(arm, name, arm_rad, payload_g):
    """The hold's first line: the pose, the payload and the holding torque the central CAD masses give."""
    joints = "; ".join(f"joint {joint} {abs(tau):.2f} N·m ({pct:.0f} % of the {model}'s rated {rated:.2f} N·m)"
                       for joint, model, rated, tau, pct in torque_budget(arm.geometry, arm_rad, payload_g))
    return (f"Pose {name} {tuple(arm_rad)}, claw {bench_arm.CLAW_OPEN_RAD}, {payload_g:g} g at the fingertip; "
            f"holding torque by the CAD weight calculation: {joints}.")


def _pose_record(pose):
    name, arm_rad = pose
    return {"name": name, "arm_rad": list(arm_rad), "claw_rad": bench_arm.CLAW_OPEN_RAD}


def _parameters(arm, args):
    return {"hold_s": args.hold_s, "first_part_s": FIRST_PART_S, "part": args.part, "tower_kit": arm.tower_kit,
            "pose": _pose_record(args.pose), "payload_g": args.payload_g,
            "health_servos": list(HEALTH_SERVOS), "sample_hz": 1, "fall_record_s": FALL_RECORD_S,
            "port": args.port}


def run(arm, args, started_at, ask=input, lines=None, say=print, script=__file__):
    """One RG-H1 session on ``arm``; returns the verdict (the record is written, also after Ctrl+C). The hold's
    pose (``pose_refusal``) and the record's fixed fields are judged first, before anything is sent to the arm."""
    lines = lines or bench_arm.ScriptedLines()
    name, arm_rad = args.pose
    refusal = pose_refusal(arm, arm_rad) if args.part in ("hold", "both") else None
    if refusal is not None:
        raise SystemExit(f"--pose {name}: {refusal}. Nothing was sent to the arm.")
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
            print(_pose_line(arm, name, arm_rad, args.payload_g), flush=True)
            target = None if name == "home" else tuple(arm_rad) + (bench_arm.CLAW_OPEN_RAD,)
            refused = _to_start(arm, name, target, ask, say)
            if refused is not None:
                raise SystemExit(refused)
            where = "HOME" if name == "home" else f"the {name} pose"
            print(f"Holding {where}. Type the meter's 12 V input current (A) and Enter now, at 15 minutes and at "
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
    return args


def main(argv=None):
    args = parse_args(argv)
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
