# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench PULL-IN: does the torque-on bring a joint resting outside its EEPROM window back inside it? (spec B,
B02; the dead-zone risk of the V1 driver's tower check)

A limp joint can rest a few ticks outside its window against a hard stop: the claw squeezed shut, joint 2 laid
back on its stop. The torque-on seeds Goal = Present; the servo pulls the joint in to its window, but stops
within its dead zone (registers 26/27, never written by provisioning; factory 1 tick) of the target — possibly
still a tick outside. On the camera tower the driver re-reads until the pull-in should be done and judges that
reading: a start up to ``TOWER_WINDOW_TOLERANCE_TICKS`` (4) outside its window is judged where it is, so the
factory dead zone passes; a reading farther outside is unjudgeable, and the activation glide is refused.

Today's driver on the plain adapter (``lib/bench_arm``, always with the tower check: the pull-in only runs
there), one case after another (``s`` skips one):

- ``claw_closed``: the claw closed by hand and resting squeezed shut;
- ``joint2_back_stop``: joint 2 laid back onto its rear stop by hand (if it can reach it).

Before the torque comes on there is a question of its own, with where the claw goes from the place the arm really lies in: his hand
was at the arm a moment ago. Ctrl+C leaves the arm holding, and the record of what was done.

Per case: every joint's reading before (ticks, and how far outside its window), the goal the torque-on left in
each servo, the reading the tower check judged after the driver's pull-in wait (the same per joint), and the
verdict (``clear`` — the glide then runs to HOME, as the product's activation would —, ``unjudgeable``,
``refused``, ``floor_refused``); once, every servo's dead zone (registers 26 and 27). No bar: the record is the
fact behind the owner's decision on the driver.

    python native/bench/pull_in_check.py --bench --port COM7 --arm-serial V1-0001
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import announce, bench_arm, bench_bus, driver_ast, hat_arm, keyboard, record  # noqa: E402

GATE = "PULL-IN"
DEAD_ZONE_ADDR = 26                 # CW_Dead_Zone; 27 is CCW_Dead_Zone
GOAL_ADDR = 42
CASES = (
    ("claw_closed", "Close the claw fully by hand and let it rest squeezed shut (nothing else touches the arm)."),
    ("joint2_back_stop", "Lay joint 2 back onto its rear stop by hand (the upper arm leaning back) and let it rest; "
                         "if it cannot reach it, type s."),
)
# Where the arm lies then, for the page: laid forward with the claw shut; the upper arm leaning back on its stop.
RESTS = {"claw_closed": (0.0, 0.7, 0.55, 0.0, 0.0, 0.0), "joint2_back_stop": (0.0, 3.1, 2.4, 0.0, 0.0, 0.4)}


def dead_zones(arm):
    out = {}
    with arm.node._bus_lock:
        for sid in arm.driver["SERVO_IDS"]:
            block = arm.bus.dump(sid, DEAD_ZONE_ADDR, 2)
            out[str(sid)] = None if block is None else {"cw": block[0], "ccw": block[1]}
    return out


def goals(arm):
    out = {}
    with arm.node._bus_lock:
        for sid in arm.driver["SERVO_IDS"]:
            block = arm.bus.dump(sid, GOAL_ADDR, 2)
            out[str(sid)] = None if block is None else block[0] | (block[1] << 8)
    return out


def per_joint(arm, reading, case, phase, rows):
    """``{sid: {tick, excess_ticks, side}}`` of ``reading``, its rows added to ``rows``."""
    d = arm.driver
    out = {}
    for sid, q, sign, (excess, side) in zip(d["SERVO_IDS"], reading, d["JOINT_SIGNS"], arm.window_excess(reading)):
        tick = d["rad_to_tick"](q, sign)
        out[str(sid)] = {"tick": tick, "excess_ticks": round(excess), "side": side}
        rows.append([case, phase, sid, tick, round(excess), side or ""])
    return out


def verdict_of(arm, glide):
    if glide.ok:
        return "clear"
    if glide.tower is not None:
        return glide.tower[0]
    if glide.message == arm.driver["BOOT_HOME_FLOOR_REFUSAL_DE"]:
        return "floor_refused"
    return "no_reading"


def goes_home(arm_rad, claw_rad):
    """The driver's HOME glide from there."""
    driver = driver_ast.load_driver(driver_ast.load_bus())
    return driver["build_boot_home"]([*arm_rad, claw_rad])


def announcement(_args, poses=tuple(RESTS.values())):
    """``poses``: where the arm lies, (five joints, the claw); without a reading, as each case asks for it."""
    paths = [goes_home(pose[:5], pose[5]) for pose in poses]
    return announce.Announcement("Its torque comes on; the claw opens by itself and the arm glides to HOME in 3 s. That is the first motion of this arm, "
                                 "once for each place you lay it in.", announce.claw(*paths), announce.SERVOS, "home", first="")


def one_case(arm, name, prompt, ask, rows, args):
    if ask(prompt + " Press Enter when it rests ").strip().lower() == "s":
        return {"skipped": True}
    before = arm.read_positions()
    if before is None:
        return {"skipped": False, "before": None}
    out = {"skipped": False, "before": per_joint(arm, before, name, "before", rows)}
    keyboard.go(ask, announcement(args, (tuple(before),)).question())
    energised = arm.energise()
    out["energised"] = {"ok": energised.ok, "kind": energised.kind, "message": energised.message}
    if not energised.ok:
        print(f"{name}: {energised.message}", flush=True)
        return out
    out["goal_after_energise_ticks"] = goals(arm)
    glide = arm.glide_home()
    out["after_pull_in"] = None if glide.start is None else per_joint(arm, glide.start, name, "after_pull_in", rows)
    out.update(verdict=verdict_of(arm, glide), glide_ok=glide.ok, message=glide.message)
    print(f"{name}: {out['verdict']}" + (f" — {glide.message}" if glide.message else ""), flush=True)
    keyboard.go(ask, bench_arm.LIMP_AT_END)
    if not arm.torque_off():
        raise SystemExit(bench_arm.TORQUE_OFF_FAILED)        # his hands would lay it next
    return out


def run(arm, args, started_at, ask=keyboard.ask, script=__file__):
    """Ctrl+C, a closed input or a defect in a case leaves the arm holding (``BenchArm.close``) and the record of what was done."""
    parameters = {"cases": [name for name, _prompt in CASES], "tower_check": True, "port": args.port}
    record.preflight(GATE, script, started_at=started_at, rig=record.rig(args), parameters=parameters,
                     notes=args.notes)
    probe = arm.probe()
    if not probe.ok:
        raise SystemExit(probe.message)
    summary = {"probe_notes": list(probe.notes), "dead_zones": dead_zones(arm), "cases": {}, "not_run": {}}
    rows, ended = [], None
    for k, (name, prompt) in enumerate(CASES):
        try:
            summary["cases"][name] = one_case(arm, name, prompt, ask, rows, args)
        except BaseException as exc:  # noqa: BLE001 - the record of what is done comes first
            arm.halt()
            ended = exc
            summary["ended_by"] = hat_arm.ended_by(exc)
            summary["not_run"] = {left: "the program was ended before it was through" for left, _p in CASES[k:]}
            break
    summary["outside_after_pull_in"] = [
        {"case": name, "sid": int(sid), "excess_ticks": joint["excess_ticks"]}
        for name, case in summary["cases"].items() for sid, joint in (case.get("after_pull_in") or {}).items()
        if joint["excess_ticks"] > 0]
    folder = record.write_record(
        GATE, script, started_at=started_at, rig=record.rig(args), firmware=None, parameters=parameters,
        summary=summary, proposed_bar={}, verdict="no_bar",
        raw_tables={"readings": (["case", "phase", "sid", "tick", "excess_ticks", "side"], rows)},
        notes=args.notes, records_dir=args.records_dir)
    print(f"outside their window after the pull-in: {summary['outside_after_pull_in'] or 'none'}\nrecord: {folder}",
          flush=True)
    if ended is not None:
        raise ended
    return summary


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    bench_bus.add_port_arguments(ap)
    record.add_rig_arguments(ap)
    return ap.parse_args(argv)


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    bench_bus.require_bench(args)
    started_at = record.utc_now()
    arm = bench_arm.protect(bench_arm.BenchArm(bench_bus.open_servos(args.port, bench_bus.ARM_IDS, hands=True), tower_kit=True))
    with arm:
        run(arm, args, started_at)
    return 0


if __name__ == "__main__":
    sys.exit(main())
