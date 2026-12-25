# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench VR: the V1's hardware facts and the product-level gates, as records (spec B, B02; appendix proofs §2;
the gates and their expectations are ``docs/v1-hardware-bringup.md``'s).

On the pilot V1 on its plain adapter, the arm LIMP throughout (nothing here switches torque on or writes a goal):

- ``--gate VR1`` and ``--gate VR3`` (one procedure, two records): ids 1–6 answer and 7 and 8 stay silent, each
  servo's model against the design (STS3215 on 1/4/5/6, STS3250 on 2/3); then, joint by joint, the operator
  turns the limp joint by hand about 20° toward its URDF-positive direction (the claw: opening) — VR1 is which
  servo's reading changed (the order), VR3 whether its tick rose (the sign, +1 by design). No key is pressed: the program sees the
  movement, and asks once more for a joint that did not turn as it should before it counts.
- ``--gate VR4``: the provisioning tool's own ``--dry-run`` read-back on the jigged arm (``provision(...,
  dry_run=True)``, run through the bench's bus, whose EEPROM fence refuses any write), beside each servo's
  current EEPROM window and the designed one.
- ``--gate VR9``: the base geometry by caliper — joint 1's axis above the table (design 50.2 mm).
- ``--gate VR11``: joint 4 jogged to ±110° under today's product (Roboter Studio) — entered here.
- ``--gate VR16``: the claw's gear ratio: the limp claw opened by hand and held, its servo read, both blades'
  angles by protractor (design 18:19).
- ``--manual VR5`` (VR6, VR7, VR8, VR10, VR12, VR13, VR14, VR15): a gate run under today's WSL product, its
  outcome and values entered and recorded (no bench hardware access; ``--port`` is not opened).
- ``--manual C0``: the arm on a scale, unpowered (owner D-20261214-bench-c0-c1b-added): grams, and what else was weighed. Above
  1.1 kg the limp falls and the payload holds are not run (RG-H1's far reach would load the shoulder beyond its overload line).
- ``--manual S-CAM-9``: the brightness at which the tower camera loses a tag, from the capture process's log (``CAMERAS.md``, B19).
- ``--manual LEADER-SAMPLES``: the turning force of the loose leader samples (appendix proofs §2), entered as the
  values and recorded the same way.

Proposed bars: VR1 the design layout; VR3 every sign +1; VR9 within ±1.0 mm of 50.2 mm; VR11 no contact;
VR16 the ratio within ±0.03 of 18/19. VR4 and the manual gates have none (the record is the evidence).

    python native/bench/vr_checks.py --bench --port COM7 --gate VR1 --gate VR3 --arm-serial V1-0001
    python native/bench/vr_checks.py --manual VR6 --arm-serial V1-0001
"""

from __future__ import annotations

import argparse
import contextlib
import io
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hil_checklist  # noqa: E402
from lib import announce, bench_bus, driver_ast, hat_bars, keyboard, record  # noqa: E402

BENCH_GATES = ("VR1", "VR3", "VR4", "VR9", "VR11", "VR16")
LEADER_SAMPLES = "LEADER-SAMPLES"
WEIGHT = "C0"
DARK = "S-CAM-9"
MANUAL_GATES = (WEIGHT, DARK, "VR5", "VR6", "VR7", "VR8", "VR10", "VR12", "VR13", "VR14", "VR15", LEADER_SAMPLES)
ARM_IDS = (1, 2, 3, 4, 5, 6)
SILENT_IDS = (7, 8)
# What a joint does when its reading rises: the checklist's words, which its test takes from the arm's URDF.
RISES = tuple(("it turns " if "clockwise" in words else "") + words.replace("went", "goes").replace("opened", "opens") for words in
              (way if sign > 0 else other for sign, way, other in hil_checklist.WAYS))
TURNED_TICKS = 100                   # a hand turn of about 20 degrees is 230 ticks; from 9 degrees on it is one
ALSO_SHARE = 0.6                     # another joint that moves by more of it: nobody can say which one he turned
STILL_TICKS, STILL_S = 25, 0.7       # an arm that hangs still in a hand: 2 degrees, for so long
TOGETHER = 3                         # so often a turn of two joints is asked for again; after that it counts as what it is
# How a joint is turned alone. A forearm that is kept level turns the elbow exactly as far as the shoulder.
ALONE = {2: ". The forearm tilts along: the elbow keeps its angle", 3: ". The upper arm keeps still"}
REMIND_S = 15.0
BASE_HEIGHT_MM = 50.2
BAR_BASE_MM = 1.0
CLAW_RATIO = 18 / 19
BAR_CLAW_RATIO = 0.03
PROVISION_TIMEOUT_S = 0.2            # the provisioning tool's own reply timeout (its main())


def design_models(fb):
    """The V1's servo models by id, as the bring-up sheet expects them (VR1)."""
    big, small = fb.STS3250_MODEL_NUMBER, fb.STS3215_MODEL_NUMBER
    return {1: small, 2: big, 3: big, 4: small, 5: small, 6: small}


def _ticks(bus):
    fb = bus.fb
    replies = bus.sync_read(fb.REG_PRESENT_POSITION, 2, list(ARM_IDS))
    return {sid: fb.decode_sign_magnitude(fb.from_le16(*data), 15) for sid, (_e, data) in replies.items()}


def _still(bus, sleep, clock, say, need=None):
    """The six readings once none of them has moved by more than ``STILL_TICKS`` for ``STILL_S`` (the arm hangs in his hand), and, with
    ``need`` (the readings before a turn), one of them is ``TURNED_TICKS`` from there. It waits as long as he takes; now and then it
    says that it still does."""
    since, base, said = clock(), None, clock()
    while True:
        now = _ticks(bus)
        if len(now) == len(ARM_IDS):
            moved = base is None or any(abs(hat_bars.near(now[sid], base[sid]) - base[sid]) > STILL_TICKS for sid in ARM_IDS)
            if moved:
                base, since = now, clock()
            elif clock() - since >= STILL_S and (need is None or any(abs(d) >= TURNED_TICKS for d in _diffs(need, now).values())):
                return now
        if clock() - said >= REMIND_S:
            say("  … I am waiting: " + ("hold the arm still" if need is None else "turn the joint about 20 degrees, then hold it still"))
            said = clock()
        sleep(0.05)


def _diffs(before, after):
    """Past the end of its map a servo reads 0, 1, 2 …: a turn is the short way round."""
    return {sid: hat_bars.near(after[sid], before[sid]) - before[sid] for sid in ARM_IDS}


def _one_turn(bus, joint, sleep, clock, say):
    """(the servo that turned farthest, by how much, all six)."""
    say(f"Joint {joint}: hold the arm up by its forearm, the claw forward, and keep it still. No key: I see it.")
    before = _still(bus, sleep, clock, say)
    say(f"\a  NOW turn joint {joint} by hand about 20 degrees so that {RISES[joint - 1]}{ALONE.get(joint, '')}. Hold it there.")
    diffs = _diffs(before, _still(bus, sleep, clock, say, before))
    moved = max(diffs, key=lambda sid: abs(diffs[sid]))
    return moved, diffs[moved], diffs


def _joint_turn(bus, joint, sleep, clock, say):
    """The turn that counts: ``_one_turn``'s, and the servos that turned nearly as far with it. A hand slips, a servo in the wrong place does
    the same thing twice: so a turn in which another joint moved nearly as far is asked for again (``TOGETHER`` times: then it is told as it
    was), and one that does not fit counts only when it was seen twice."""
    wrong, together = set(), 0
    while True:
        moved, delta, diffs = _one_turn(bus, joint, sleep, clock, say)
        also = [sid for sid in ARM_IDS if sid != moved and abs(diffs[sid]) > ALSO_SHARE * abs(delta)]
        if also:
            together += 1
            both = " and ".join(str(sid) for sid in sorted([moved, *also]))
            if together == TOGETHER:
                say(f"  servos {both} turned together again: noted, and on to the next.")
                return moved, delta, diffs, also
            say(f"  servos {both} both turned ({', '.join(str(diffs[sid]) for sid in sorted([moved, *also]))} ticks). Once more, and only joint {joint}"
                f"{ALONE.get(joint, '')}.")
            continue
        seen = (moved, delta > 0)
        if seen == (joint, True) or seen in wrong:
            return moved, delta, diffs, []
        wrong.add(seen)
        say(f"  servo {moved} turned by {delta} ticks. That does not fit: the same joint once more, slowly.")


def answering(bus, ask):
    """The ids that answer. Fewer than six are asked about before anything is said of the arm: a loose servo that is still plugged in, or a
    cable that slipped off between two servos, is no arm that was built wrong."""
    while True:
        answered = [sid for sid in ARM_IDS + SILENT_IDS if bus.ping(sid)]
        if set(ARM_IDS) <= set(answered) or keyboard.choose(
                ask, f"Only servo {', '.join(map(str, answered)) or 'none'} of the six answers. Is a loose servo still on the HAT instead of the arm? Is every cable "
                "between two servos pushed in? again looks once more when you have put it right, so says that every cable is right: ", ("again", "so")) == "so":
            return answered


def order_and_signs(bus, driver, ask, say=print):
    """Which servo turns when he turns a joint, and which way. The movement is waited for, not a key: a key pressed too early says
    nothing about the arm."""
    fb, sleep, clock = bus.fb, bus.fb.time.sleep, bus.fb.time.monotonic
    answered = answering(bus, ask)
    models = {sid: bus.read_u16(sid, fb.REG_MODEL_NUMBER) for sid in ARM_IDS if sid in answered}
    moves = []
    for index, name in enumerate(driver["JOINT_NAMES"] if set(ARM_IDS) <= set(answered) else ()):
        joint = index + 1
        moved, delta, diffs, also = _joint_turn(bus, joint, sleep, clock, say)
        if joint in also:                # the joint he turned is one of them: which of the two is which, the other one's turn says
            moved, delta, also = joint, diffs[joint], sorted({moved, *also} - {joint})
        say(f"  joint {joint}: servo {moved} turned by {delta} ticks" + (": right" if moved == joint and delta > 0 else ": NOT AS THE DESIGN HAS IT")
            + (f", and servo {' and '.join(map(str, also))} with it" if also else ""))
        moves.append({"joint": joint, "name": name, "moved_id": moved, "delta_ticks": delta, "diffs": {str(k): v for k, v in diffs.items()},
                      "together_with": also})
    return answered, models, moves


def not_told_apart(moves):
    """{"joints a and b": why} for two joints of which neither ever turned alone: nobody can say which servo is which."""
    also = {m["joint"]: set(m["together_with"]) for m in moves}
    return {f"joints {a} and {b}": "they always turned together: hold the upper arm still for the one, keep the elbow's angle for the other"
            for a in also for b in also if a < b and b in also[a] and a in also[b]}


def judge_order(answered, models, moves, fb):
    failures = []
    if sorted(a for a in answered if a in ARM_IDS) != list(ARM_IDS):
        failures.append(f"ids answering: {answered}")
    if any(sid in answered for sid in SILENT_IDS):
        failures.append(f"an id beyond 6 answered: {[s for s in answered if s in SILENT_IDS]}")
    for sid, model in design_models(fb).items():
        if models.get(sid) != model:
            failures.append(f"servo {sid}: model {models.get(sid)}, the design has {model}")
    for move in moves:
        if move["moved_id"] != move["joint"]:
            failures.append(f"joint {move['joint']}: servo {move['moved_id']} moved")
    return failures


def judge_signs(moves):
    if len(moves) != len(ARM_IDS):
        return ["no joint was turned: not all six servos answer"]
    return [f"joint {m['joint']}: the tick fell ({m['delta_ticks']})" for m in moves if m["delta_ticks"] < 0]


def provision_dry_run(bus, serial):
    """The provisioning tool's ``provision(..., dry_run=True)`` on ``bus``: ``(record or None, its output, the
    error that stopped it or None)``."""
    tool = driver_ast.load_tool()
    spec = tool.apply_arm_spec("v1")
    signs = (1,) * len(tool.SERVO_IDS)
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            result = tool.provision(bus, serial, signs, spec, dry_run=True)
    except (SystemExit, ValueError, bus.fb.FeetechBusError) as exc:
        return None, out.getvalue(), str(exc)
    return result, out.getvalue(), None


def windows(bus, driver):
    fb = bus.fb
    out = {}
    for sid, limits, sign in zip(driver["SERVO_IDS"], driver["JOINT_LIMITS_RAD"], driver["JOINT_SIGNS"]):
        try:
            current = [bus.read_u16(sid, fb.REG_MIN_POSITION_LIMIT), bus.read_u16(sid, fb.REG_MAX_POSITION_LIMIT)]
        except fb.FeetechBusError:
            current = None
        out[str(sid)] = {"eeprom": current, "designed": list(fb.position_limit_window(*limits, sign))}
    return out


def _number(text):
    try:
        value = float(text.strip().replace(",", "."))
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def claw_ratio(bus, driver, ask):
    fb = bus.fb
    claw = driver["SERVO_IDS"][-1]
    ask("Open the claw by hand to about half (45°) and hold it there, press Enter ")
    tick = fb.decode_sign_magnitude(bus.read_u16(claw, fb.REG_PRESENT_POSITION), 15)
    rl = driver["tick_to_rad"](tick, driver["JOINT_SIGNS"][-1])
    rl_deg = _number(ask("The driven blade's (RL) angle from closed, by protractor (°): "))
    lf_deg = _number(ask("The other blade's (LF) angle from closed, by protractor (°): "))
    ratio = None if not rl_deg or lf_deg is None else lf_deg / rl_deg
    return {"claw_tick": tick, "rl_servo_deg": round(math.degrees(rl), 2), "rl_deg": rl_deg, "lf_deg": lf_deg,
            "ratio": ratio}


def bench_gates(bus, args, ask):
    """The bench gates asked for: ``{gate: (summary, failures, bar, tables)}`` (failures None: no bar)."""
    fb = bus.fb
    driver = driver_ast.load_driver(fb)
    out = {}
    if {"VR1", "VR3"} & set(args.gate):
        answered, models, moves = order_and_signs(bus, driver, ask)
        base = {"answered_ids": answered, "models": {str(k): v for k, v in models.items()}, "moves": moves, "not_run": not_told_apart(moves)}
        rows = [[m["joint"], m["name"], m["moved_id"], m["delta_ticks"]] for m in moves]
        table = {"moves": (["joint", "name", "moved_id", "delta_ticks"], rows)}
        if "VR1" in args.gate:
            out["VR1"] = (base, judge_order(answered, models, moves, fb),
                          {"ids": list(ARM_IDS), "silent": list(SILENT_IDS),
                           "models": {str(k): v for k, v in design_models(fb).items()}, "order": "id = joint"},
                          table)
        if "VR3" in args.gate:
            out["VR3"] = (base, judge_signs(moves), {"signs": [1] * len(ARM_IDS)}, table)
    if "VR4" in args.gate:
        result, printed, error = provision_dry_run(bus, args.arm_serial)
        summary = {"dry_run": result, "stopped_by": error, "windows": windows(bus, driver)}
        out["VR4"] = (summary, None, {}, {"dry_run_output": (["line"], [[line] for line in printed.splitlines()])})
    if "VR9" in args.gate:
        mm = _number(ask(f"Joint 1's axis above the table, by caliper (mm; design {BASE_HEIGHT_MM}): "))
        failures = [] if mm is not None and abs(mm - BASE_HEIGHT_MM) <= BAR_BASE_MM else [f"{mm} mm"]
        out["VR9"] = ({"joint1_axis_mm": mm, "design_mm": BASE_HEIGHT_MM}, failures,
                      {"design_mm": BASE_HEIGHT_MM, "tolerance_mm": BAR_BASE_MM}, {})
    if "VR11" in args.gate:
        plus = keyboard.yes(ask, "Joint 4 jogged to +110° in Roboter Studio: did link 4 touch link 3? (y/n) ")
        minus = keyboard.yes(ask, "Joint 4 jogged to −110°: did anything touch? (y/n) ")
        gap = _number(ask("The smallest gap seen at +110° (mm; CAD 4.2), or Enter: "))
        failures = [f"contact at {side}" for side, touched in (("+110°", plus), ("-110°", minus)) if touched]
        out["VR11"] = ({"contact_plus": plus, "contact_minus": minus, "gap_plus_mm": gap}, failures,
                       {"contact": False}, {})
    if "VR16" in args.gate:
        facts = claw_ratio(bus, driver, ask)
        ratio = facts["ratio"]
        failures = [] if ratio is not None and abs(ratio - CLAW_RATIO) <= BAR_CLAW_RATIO else [f"ratio {ratio}"]
        out["VR16"] = (facts, failures, {"ratio": round(CLAW_RATIO, 6), "tolerance": BAR_CLAW_RATIO}, {})
    return out


def weight(ask):
    """The arm's weight in grams as the scale shows it, asked until it is a number an arm can weigh. It corrects the drawing's masses; what the
    shoulder may do is asked of the shoulder (``shoulder_load.py``)."""
    while True:
        grams = _number(ask("The whole arm with its base on the scale, no cable pulling, in GRAMS (without the plate and the tower): "))
        if grams is not None and 300 <= grams <= 6000:
            break
        print("that is no weight of this arm in grams (300 to 6000): type it again")
    more = ask("What else you weighed (free text, e.g. base 410 g, one STS3215 55 g, bag 20.1 g), or Enter: ").strip()
    return {"arm_g": grams, "others": more}


def darkness(ask):
    """At which brightness the picture is too dark (``CAMERAS.md``, B19): the highest one at which a tag was lost, and at which it came too slowly."""
    def brightness(question, or_never=False):
        while True:
            said = ask(question)
            value = _number(said)
            if value is not None and 0 <= value <= 255 or or_never and not said.strip():
                return value
            print("that is no brightness from the log (0 to 255): type it again")
    return {"tag_lost_at": brightness("The brightness in the log at which the first tag at the mat's far edge was lost (0 to 255): "),
            "slow_at": brightness("The highest brightness at which the pictures came slower than 29 a second, or Enter if they never did: ", or_never=True)}


def manual_gate(gate, ask):
    if gate == WEIGHT:
        return weight(ask)
    if gate == DARK:
        return darkness(ask)
    if gate == LEADER_SAMPLES:
        about = f"{gate}: could the sample be turned and the force read (pass/fail): "
        values = "The force that turns it, per sample (free text, e.g. C001 0.9 N at 100 mm): "
    else:
        about = f"{gate} under today's product (docs/v1-hardware-bringup.md): the outcome (pass/fail): "
        values = "The measured values (free text, e.g. joint3_ticks=131; …): "
    return {"outcome": ask(about).strip().lower(), "values": ask(values).strip()}


def write(gate, args, started_at, summary, failures, bar, tables, script):
    verdict = "no_bar" if failures is None else ("fail" if failures else "pass")
    if failures:
        summary = dict(summary, failures=failures)
    rig = record.rig(args, arm_role="leader" if gate == LEADER_SAMPLES else "follower")
    folder = record.write_record(gate, script, started_at=started_at, rig=rig, firmware=None,
                                 parameters={"gate": gate, "port": getattr(args, "port", None)}, summary=summary,
                                 proposed_bar=bar, verdict=verdict, raw_tables=tables, notes=args.notes,
                                 records_dir=args.records_dir)
    print(f"{gate}: verdict by script {verdict}" + "".join(f"\n  - {f}" for f in failures or ()) +
          f"\nrecord: {folder}", flush=True)
    return verdict


def announcement(_args):
    return announce.Announcement("Nothing moves by itself: this program switches nothing on, your hands move the arm.", None, announce.LIMP)


def run(bus, args, started_at, ask=keyboard.ask, script=__file__):
    verdicts = {}
    if args.manual:
        verdicts[args.manual] = write(args.manual, args, started_at, manual_gate(args.manual, ask), None, {}, {},
                                      script)
        return verdicts
    for gate, (summary, failures, bar, tables) in bench_gates(bus, args, ask).items():
        verdicts[gate] = write(gate, args, started_at, summary, failures, bar, tables, script)
    return verdicts


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", help="the plain adapter's port (Windows: COMn); not for --manual")
    ap.add_argument("--bench", action="store_true", help="I am at the bench (required for the --gate checks)")
    ap.add_argument("--gate", action="append", choices=BENCH_GATES, default=[])
    ap.add_argument("--manual", choices=MANUAL_GATES)
    record.add_rig_arguments(ap)
    args = ap.parse_args(argv)
    if bool(args.gate) == bool(args.manual):
        ap.error("either --gate … (bench) or --manual VRn")
    if args.gate and not args.port:
        ap.error("--port is required for the bench gates")
    return args


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    started_at = record.utc_now()
    if args.manual:
        verdicts = run(None, args, started_at)
    else:
        bench_bus.require_bench(args)
        bus = bench_bus.open_servos(args.port, ARM_IDS, hands=True, timeout_s=PROVISION_TIMEOUT_S if "VR4" in args.gate
                                 else bench_bus.DRIVER_TIMEOUT_S)
        try:
            verdicts = run(bus, args, started_at)
        finally:
            bus.close()
    return 0 if all(v != "fail" for v in verdicts.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
