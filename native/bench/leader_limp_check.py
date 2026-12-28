# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench LEADER-LIMP: is the leader structurally limp? (spec B, B11; appendix proofs §2)

On the leader, provisioned as a leader (``--role leader``), alone on its own plain adapter with its 6 V supply,
laid on the table, the supply switched off and on once since. Or on one loose sample made torque-free with
``limp-loose`` (``--ids 11``).

Nothing is written until every servo answers, its supply is the leader's, and Torque_Enable (40) and
Max_Torque_Limit (16) read 0. A RAM Torque_Limit (48) that is not 0 is switched on all the same, after a warning
not to force the joint: whether register 16 alone caps the output is what the bar asks. The goal is the present
position, so nothing moves by itself. Then, one servo at a time:

1. Torque off: the operator moves the joint by hand through its window; Present_Position and Present_Load are read
   at 50 Hz (the noise floor of the load).
2. The driver's seed (Goal = Present), Torque_Enable 1, and the same move again.
3. Torque_Enable 0, read back; the operator says whether the joint resisted.

A move in which Torque_Enable did not read what the step set, throughout, proves nothing and fails. A servo that stops
answering fails alone, and what was measured is recorded also when the run ends early (Ctrl+C included; the readings
of a servo that was not finished are in the raw samples).

The product's arm link never writes a leader: this bench is the one place that does, with the torque limit at 0.

Bar (a proposal): register 48 reads 0; Torque_Enable reads 0 in every reading of the first move and 1 in every reading
of the second; that one covers at least 80 % of the window; |Present_Load| with the torque on at most 20 per mille (2 %) above the floor with it off; no felt
resistance.

    python native/bench/leader_limp_check.py --bench --port COM7 --arm-serial V1L-0001
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import announce, bench_bus, driver_ast, hat_arm, keyboard, record  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402

GATE = "LEADER-LIMP"
MOVE_S = 15.0
RATE_HZ = 50
MIN_TRAVEL = 0.8
LOAD_ABOVE_FLOOR = 20          # per mille of the PWM duty: the bar's 2 %
POWER_CYCLE = ("Lay the leader on the table and switch its supply off and on once (register 48 then takes register "
               "16). Press Enter ")


def travel_ticks(positions):
    """The span a joint was moved through, in ticks, each reading taken the short way from the one before."""
    if not positions:
        return 0
    path = [positions[0]]
    for position in positions[1:]:
        path.append(path[-1] + (position - path[-1] + 2048) % 4096 - 2048)
    return max(path) - min(path)


def parse_ids(text):
    try:
        ids = tuple(int(part) for part in text.split(","))
    except ValueError:
        ids = ()
    if not ids or len(set(ids)) != len(ids) or not all(1 <= sid <= 252 for sid in ids):
        raise argparse.ArgumentTypeError("servo ids 1 … 252, comma-separated, each once")
    return ids


def check_before_any_write(bus, ids):
    """``{sid: facts}``; SystemExit, nothing written, when a servo does not answer, is not on a leader's supply or
    reads torque on or a torque limit."""
    fb = bus.fb
    missing = [sid for sid in ids if not bus.ping(sid)]
    if missing:
        raise SystemExit(f"LEADER-LIMP refused, nothing written: no answer from {missing}")
    facts, problems = {}, []
    lo_dv, hi_dv = spec.LEADER_VOLTAGE_RANGE_DV
    for sid in ids:
        try:
            row = {"model": bus.read_u16(sid, fb.REG_MODEL_NUMBER),
                   "voltage_dv": bus.read(sid, fb.REG_PRESENT_VOLTAGE, 1)[1][0],
                   "max_torque_limit": bus.read_u16(sid, fb.REG_MAX_TORQUE_LIMIT),
                   "torque_limit_ram": bus.read_u16(sid, fb.REG_TORQUE_LIMIT),
                   "window": [bus.read_u16(sid, fb.REG_MIN_POSITION_LIMIT),
                              bus.read_u16(sid, fb.REG_MAX_POSITION_LIMIT)]}
            torque = bus.read(sid, fb.REG_TORQUE_ENABLE, 1)[1][0]
        except (fb.FeetechBusError, OSError) as exc:
            raise SystemExit(f"LEADER-LIMP refused, nothing written: servo {sid} stopped answering ({exc})") from exc
        if not lo_dv <= row["voltage_dv"] <= hi_dv:
            problems.append(f"servo {sid}: supply {row['voltage_dv'] / 10:.1f} V, a leader needs "
                            f"{lo_dv / 10:.1f} to {hi_dv / 10:.1f} V")
        if row["max_torque_limit"] != 0:
            problems.append(f"servo {sid}: Max_Torque_Limit reads {row['max_torque_limit']}, not 0 — provision it first")
        if torque != 0:
            problems.append(f"servo {sid}: Torque_Enable reads {torque}, not 0")
        facts[sid] = row
    if problems:
        raise SystemExit("LEADER-LIMP refused, nothing written: " + "; ".join(problems))
    return facts


def _move(bus, sid, phase, seconds, sleep, clock, rows):
    """The operator's move, read at ``RATE_HZ`` for ``seconds``: the readings that were answered."""
    readings = []
    end = clock() + seconds
    while clock() < end:
        reading = bus.feedback(sid)
        if reading.ok:
            readings.append(reading)
            rows.append([sid, phase, reading.position_raw, reading.load_raw, reading.torque_enable])
        sleep(1.0 / RATE_HZ)
    return readings


def _load(readings):
    return max((abs(r.load_raw) for r in readings), default=None)


def _torque(bus, sid):
    """What the servo says of its torque now; None when it says nothing."""
    return bus.torques([sid]).get(sid)


def _torque_off(bus, sid):
    try:
        return bus.torque_off_one(sid)
    except (bus.fb.FeetechBusError, OSError):
        return False


def announcement(_args):
    return announce.Announcement("The leader moves only by your hand. One servo after the other gets its torque switched on, with a torque limit of 0: it must "
                                 "stay as soft as before.", None, "Ctrl+C: the servo's torque goes off at once (a leader carries nothing); the record is "
                                 "kept.")


def one_servo(bus, driver, sid, facts, seconds, ask, sleep, clock, rows):
    """Steps 1–3 on one servo: its row of the record, ``failures`` empty when it passes. Ends torque-free."""
    if _torque(bus, sid) != 0:
        return dict(facts, failures=[f"Torque_Enable reads {_torque(bus, sid)}, not 0, and nobody has switched it on"])
    ask(f"Servo {sid}: its torque is off. Press Enter, then move its joint by hand through its whole window "
        f"for {seconds:g} s ")
    quiet = _move(bus, sid, "off", seconds, sleep, clock, rows)
    limit = facts["torque_limit_ram"]
    keyboard.go(ask, f"Servo {sid}: take its joint loosely near the middle of its window. ITS TORQUE COMES ON next" +
                (f", and register 48 reads {limit}, so it MAY HOLD THE JOINT: do not force it" if limit else "; with a torque limit of 0 it has no force") +
                ". It does not move by itself. Type on and Enter ")
    may_be_on = True
    bench_bus.POWER.asked()
    try:
        try:
            bus.seed_and_enable(sid, driver)
        except bench_bus.BenchRefused as exc:
            may_be_on = False                   # refused before anything was written
            return dict(facts, failures=[str(exc)])
        except (bus.fb.FeetechBusError, OSError) as exc:
            return dict(facts, failures=[f"no reply while the torque was switched on: {exc}"])
        held = (f"Register 48 reads {facts['torque_limit_ram']}, so it may hold: do not force the joint. "
                if facts["torque_limit_ram"] else "")
        if _torque(bus, sid) != 1:
            return dict(facts, failures=[f"Torque_Enable reads {_torque(bus, sid)}, not 1: it did not take the torque, so nothing is proven"])
        ask(f"Servo {sid}: its torque is ON. {held}Press Enter, then move its joint the same way ")
        on = _move(bus, sid, "on", seconds, sleep, clock, rows)
    finally:
        off = _torque_off(bus, sid) if may_be_on else True
        if off:
            bench_bus.POWER.off()
        else:
            bench_bus.POWER.holds(f"SWITCH OFF THE LEADER'S SUPPLY: servo {sid} may still have torque.", lambda text: print(text, flush=True))
    low, high = facts["window"]
    travel = travel_ticks([r.position_raw for r in on]) / max(1, high - low)
    row = dict(facts, travel_of_window=round(travel, 3), load_floor=_load(quiet), load_on=_load(on),
               torque_on_readings=sum(r.torque_enable != 0 for r in quiet),
               torque_off_readings=sum(r.torque_enable != 1 for r in on),
               resisted=keyboard.yes(ask, f"Servo {sid}: did the joint resist you with the torque on? (y/n) "))
    row["failures"] = judge(row, off)
    return row


def judge(row, torque_off):
    failures = []
    if row["torque_on_readings"]:
        failures.append(f"Torque_Enable read other than 0 in {row['torque_on_readings']} readings of the move with "
                        "the torque off: the load floor is not one, so nothing is proven")
    if row["torque_off_readings"]:
        failures.append(f"Torque_Enable read other than 1 in {row['torque_off_readings']} readings of the move with "
                        "the torque on: the servo was not switched on throughout, so nothing is proven")
    if row["torque_limit_ram"] != 0:
        failures.append(f"register 48 (Torque_Limit) reads {row['torque_limit_ram']}, not 0: switch the supply off "
                        "and on; if it stays, register 16 alone would have to cap the output")
    if row["travel_of_window"] < MIN_TRAVEL:
        failures.append(f"moved through {row['travel_of_window']:.0%} of its window, at least {MIN_TRAVEL:.0%} needed")
    if row["load_floor"] is None or row["load_on"] is None:
        failures.append("no reading during a move")
    elif row["load_on"] > row["load_floor"] + LOAD_ABOVE_FLOOR:
        failures.append(f"load {row['load_on']} per mille with the torque on, the floor is {row['load_floor']}")
    if row["resisted"]:
        failures.append("the operator felt the joint resist")
    if not torque_off:
        failures.append("Torque_Enable 0 was not confirmed")
    return failures


def run(bus, args, started_at, ask=keyboard.ask, sleep=None, clock=None, script=__file__):
    sleep, clock = sleep or time.sleep, clock or time.perf_counter
    parameters = {"ids": list(args.ids), "seconds": args.seconds, "rate_hz": RATE_HZ, "port": args.port}
    rig = record.rig(args, arm_role="leader")
    record.preflight(GATE, script, started_at=started_at, rig=rig, parameters=parameters, notes=args.notes)
    ask(POWER_CYCLE)
    facts = check_before_any_write(bus, args.ids)
    driver = driver_ast.load_driver(bus.fb)
    rows, servos, complete, ended = [], {}, False, None
    try:
        for sid in args.ids:
            servos[str(sid)] = one_servo(bus, driver, sid, facts[sid], args.seconds, ask, sleep, clock, rows)
            print(f"servo {sid}: {'; '.join(servos[str(sid)]['failures']) or 'limp'}", flush=True)
        complete = True
    except (KeyboardInterrupt, EOFError) as exc:
        ended = hat_arm.ended_by(exc)
        raise
    except BaseException as exc:
        ended = f"it broke off: {exc}"
        raise
    finally:
        if servos or rows:                  # what was measured is kept, however the run ends
            failed = any(row["failures"] for row in servos.values())
            verdict = "fail" if failed else "pass" if complete else "no_bar" if ended in ("Ctrl+C", "a closed console") else "fail"
            folder = record.write_record(
                GATE, script, started_at=started_at, rig=rig, firmware=None, parameters=parameters,
                summary={"servos": servos, "complete": complete, "ended_by": ended},
                proposed_bar={"torque_limit_ram": 0, "torque_on_readings": 0, "torque_off_readings": 0,
                              "min_travel_of_window": MIN_TRAVEL, "max_load_above_floor_permille": LOAD_ABOVE_FLOOR,
                              "resisted": False},
                verdict=verdict,
                raw_tables={"samples": (["sid", "phase", "position", "load_permille", "torque_enable"], rows)},
                notes=args.notes, records_dir=args.records_dir)
            print(f"LEADER-LIMP: verdict by script {verdict}\nrecord: {folder}", flush=True)
    return {"servos": servos, "verdict": verdict}


def _interrupt(_signum, _frame):
    raise KeyboardInterrupt


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    bench_bus.add_port_arguments(ap)
    ap.add_argument("--ids", type=parse_ids, default=spec.LEADER_SERVO_IDS,
                    help="default: the leader's 11-16; a loose sample: its id")
    ap.add_argument("--seconds", type=float, default=MOVE_S, help=f"the length of each move (default {MOVE_S:g})")
    record.add_rig_arguments(ap)
    return ap.parse_args(argv)


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    bench_bus.require_bench(args)
    started_at = record.utc_now()
    bus = bench_bus.open_servos(args.port, args.ids, loose=True, cable="the leader on its OWN adapter, its OWN 6 V on (never 12 V)", switch="")
    for name in ("SIGTERM", "SIGBREAK"):          # end like Ctrl+C, so the torque goes off
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), _interrupt)
    try:
        run(bus, args, started_at)
    finally:
        bus.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
