# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B7: does a goal write switch a limp servo's torque on by itself (F3)? (spec B, B02; appendix proofs §2)

On ONE LOOSE servo alone on the plain adapter — never the assembled arm (the script refuses unless exactly one
servo answers a ping of every id, and it is an accepted STS model). Run it once with a loose STS3215 and once
with a loose STS3250; nothing may be attached to the horn.

1. Torque off, read back.
2. The driver's seed write while limp — its 7-byte block at 41 with Goal = Present (LeRobot #3585's case is a
   goal write to a limp servo) — then Torque_Enable read at once and after 1 s.
3. Torque off again; the servo's EEPROM window narrowed to ±100 ticks around its position (registers 9/11, the
   one EEPROM write of the bench; ``Lock`` is not touched, so it is not meant to persist), read back; a goal
   400 ticks outside it; Torque_Enable at once and after 1 s, and the position after 1 s (did it move?).
4. Torque off and the window restored to what it was, read back — also when anything above fails.

The result is a fact, no bar: it sets the bus simulator's ``goal_write_auto_torque`` (``off``,
``out_of_window`` or ``always``) and nothing else; the firmware never writes a goal to a limp servo anyway.

    python native/bench/b7_goal_write_autotorque.py --bench --port COM7 --arm-serial loose-STS3250
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import announce, bench_bus, driver_ast, keyboard, record  # noqa: E402

GATE = "B7"
SCAN_IDS = range(0, 253)          # every id but broadcast (0xFE) and 0xFD/0xFF
NARROW_TICKS = 100
OUTSIDE_TICKS = 400
SETTLE_S = 1.0


class Refused(SystemExit):
    pass


def find_loose_servo(bus):
    """The one servo on the bus: ``(id, model)``; refuses anything else (the assembled arm, an empty bus)."""
    fb = bus.fb
    found = [sid for sid in SCAN_IDS if bus.ping(sid)]
    if len(found) != 1:
        raise Refused(f"B7 runs on ONE loose servo alone on the adapter; {len(found)} answered ({found[:8]})")
    sid = found[0]
    model = bus.read_u16(sid, fb.REG_MODEL_NUMBER)
    if model not in fb.STS_ACCEPTED_MODELS:
        raise Refused(f"servo {sid}: model {model} is not an accepted STS model {sorted(fb.STS_ACCEPTED_MODELS)}")
    return sid, model


def _torque(bus, sid):
    return bus.read(sid, bus.fb.REG_TORQUE_ENABLE, 1)[1][0]


def _present(bus, sid):
    fb = bus.fb
    return fb.decode_sign_magnitude(bus.read_u16(sid, fb.REG_PRESENT_POSITION), 15)


def _window(bus, sid):
    fb = bus.fb
    return bus.read_u16(sid, fb.REG_MIN_POSITION_LIMIT), bus.read_u16(sid, fb.REG_MAX_POSITION_LIMIT)


def _write_window(bus, sid, lo, hi):
    fb = bus.fb
    bus.write(sid, fb.REG_MIN_POSITION_LIMIT, fb.le16(lo))
    bus.write(sid, fb.REG_MAX_POSITION_LIMIT, fb.le16(hi))


def _goal_block(bus, driver, tick):
    """The driver's seed block at 41: Acceleration, Goal, Goal_Time 0, the seed speed."""
    fb = bus.fb
    return (bytes([driver["WRITE_ACCELERATION"]]) + fb.le16(tick) + fb.le16(0)
            + fb.le16(driver["SEED_SPEED_STEPS"]))


def probe_goal_write(bus, driver, sleep):
    """Steps 1–4 on the proven loose servo; the measured facts (a dict). Always ends limp with its window
    restored (or says it could not)."""
    fb = bus.fb
    sid, model = find_loose_servo(bus)
    bus.eeprom_ids = frozenset({sid})        # step 3's window, on this proven loose servo only
    facts = {"sid": sid, "model": model, "firmware": fb.format_firmware(*bus.read(sid, fb.REG_FIRMWARE_MAJOR, 2)[1])}
    original = _window(bus, sid)
    facts["window"] = list(original)
    bench_bus.POWER.asked()                  # whether a goal alone switches it on is the question
    try:
        bus.write(sid, fb.REG_TORQUE_ENABLE, b"\x00")
        facts["torque_after_off"] = _torque(bus, sid)
        present = _present(bus, sid)
        facts["present"] = present
        bus.write(sid, fb.REG_ACCELERATION, _goal_block(bus, driver, max(0, min(4095, present))))
        facts["in_window"] = {"torque_at_once": _torque(bus, sid)}
        sleep(SETTLE_S)
        facts["in_window"]["torque_after_1s"] = _torque(bus, sid)
        bus.write(sid, fb.REG_TORQUE_ENABLE, b"\x00")
        lo, hi = max(0, present - NARROW_TICKS), min(4095, present + NARROW_TICKS)
        _write_window(bus, sid, lo, hi)
        facts["narrowed"] = list(_window(bus, sid))
        goal = present + OUTSIDE_TICKS if present + OUTSIDE_TICKS <= 4095 else present - OUTSIDE_TICKS
        bus.write(sid, fb.REG_ACCELERATION, _goal_block(bus, driver, goal))
        facts["out_of_window"] = {"goal": goal, "torque_at_once": _torque(bus, sid)}
        sleep(SETTLE_S)
        facts["out_of_window"]["torque_after_1s"] = _torque(bus, sid)
        facts["out_of_window"]["present_after_1s"] = _present(bus, sid)
    finally:
        try:
            facts["torque_off_at_end"] = bus.torque_off_one(sid)
        except fb.FeetechBusError:
            facts["torque_off_at_end"] = False
        if facts["torque_off_at_end"]:
            bench_bus.POWER.off()
        else:
            bench_bus.POWER.holds(f"SERVO {sid} MAY STILL BE ON: it did not confirm Torque_Enable 0. The 12 V off before you touch its horn.",
                                  lambda text: print(text, flush=True))
        try:
            _write_window(bus, sid, *original)
            facts["restored"] = list(_window(bus, sid)) == list(original)
        except fb.FeetechBusError:
            facts["restored"] = False
        if not facts["restored"]:
            print(f"WARNING: servo {sid}'s window could not be restored to {facts['window']}: set it again before the servo is fitted (the provisioning "
                  "tool writes it anyway).", flush=True)
        bus.eeprom_ids = frozenset()
    return facts


def auto_torque_mode(facts):
    """The simulator's ``goal_write_auto_torque`` the facts show."""
    if facts["in_window"]["torque_after_1s"] == 1:
        return "always"
    if facts["out_of_window"]["torque_after_1s"] == 1:
        return "out_of_window"
    return "off"


def announcement(_args):
    return announce.Announcement(f"ONE loose servo alone on the bus, nothing on its horn, lying free. It may switch itself on and turn by up to "
                                 f"{(NARROW_TICKS + OUTSIDE_TICKS) * 360 / 4096:.0f} degrees: that is the question. Fingers off the horn.", None,
                                 "Ctrl+C: the servo goes limp and its limits are put back.", "servo")


def run(bus, args, started_at, ask=keyboard.ask, sleep=None, script=__file__):
    sleep = sleep or __import__("time").sleep
    keyboard.go(ask, announcement(args).question())
    driver = driver_ast.load_driver(bus.fb)
    facts = probe_goal_write(bus, driver, sleep)
    facts["goal_write_auto_torque"] = auto_torque_mode(facts)
    folder = record.write_record(
        GATE, script, started_at=started_at, rig=record.rig(args), firmware=None,
        parameters={"narrow_ticks": NARROW_TICKS, "outside_ticks": OUTSIDE_TICKS, "settle_s": SETTLE_S,
                    "port": args.port},
        summary=facts, proposed_bar={}, verdict="no_bar", notes=args.notes, records_dir=args.records_dir)
    print(f"F3 on servo {facts['sid']} (model {facts['model']}): goal_write_auto_torque = "
          f"{facts['goal_write_auto_torque']}\nrecord: {folder}", flush=True)
    return facts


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
    bus = bench_bus.open_servos(args.port, SCAN_IDS)
    try:
        run(bus, args, started_at)
    finally:
        bus.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
