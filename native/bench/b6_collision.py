# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B6 and X11: the collision stop on the follower board (spec B, B16; appendix proofs §2 B6, X11). Four runs, each with records of its own:

    python native/bench/b6_collision.py maps --bench --port COM5 --arm-serial V1-0001
    python native/bench/b6_collision.py contact --bench --port COM5 --arm-serial V1-0001
    python native/bench/b6_collision.py touch --bench --port COM5 --arm-serial V1-0001
    python native/bench/b6_collision.py soak --bench --port COM5 --leader-port COM7 --arm-serial V1-0001

- **maps**: what every servo's load says in 200 poses (``b6_poses.json``), reached at three speeds, nothing touching the arm. Every STATE (position, speed,
  ``Present_Load``, status) and HEALTH (``Present_Current`` beside it) goes to the raw tables that ``b6_fit.py`` reads. They say nothing of the stop's
  model and need none: the maps are true of the arm whatever the model is.
- **contact**: how hard the arm presses until the stop trips. It holds HOME, streamed as SETPOINT, which CONFIG adds to the stop's scope; he presses a
  spring gauge against it, three times at each of three places, and types the peak.
- **touch**: the arm itself comes down onto the gauge, at 0.1, 0.3 and 1 rad/s, each only when the slower one stayed under the bar. The stop judges a joint
  that rests; while the goal runs on, the joints give way and fold on around what the claw stands on, and it looks away. What stops the force then is the
  servos' own torque limit, about 12 N at the claw at HOME by the vendor's numbers. This measures it.
- **soak**: free teleoperation with nothing touched. Every trip is a false one.

contact, touch and soak test the stop, so they need one that knows the arm (``COLLISION_FIT_RECORD``) and say so otherwise. And a stop that is not armed trips
never and passes everything: in all three the board's own word that it is armed (STATE's flag) is counted, and without it nothing is proven.
``--gate X11`` records contact, touch and soak as X11's: B6 again under the settings that ship; ``--program-scope`` adds PROGRAM to the soak. X11's 180 legs
are the app's own motions (programs, the jog, replays, the glides) and are driven by the app.

Bars (appendix proofs B6): at most 15 N at the claw's tip; a trip at most 150 ms after the debounce; no false trip in 30 minutes.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from lib import announce, bench_bus, hat_arm, hat_link, keyboard, moves, pair, record, records  # noqa: E402
from lib.hat_arm import G, HOME, BenchStop, NotDone, convert, spec  # noqa: E402

from edubotics_boardproto.reference import collision as model  # noqa: E402

GATE = "B6"
RUNS = ("maps", "contact", "touch", "soak")
STANDS_AT_HOME = ("contact", "touch")            # the arm holds HOME in SETPOINT, which CONFIG arms the stop for
FIT_FIRST = ("the board's collision stop does not know this arm yet, so it cannot be tested. First the load maps (b6_collision.py maps), then the build session works them "
             "out (b6_fit.py) and builds the images anew")

# ── the maps ────────────────────────────────────────────────────────────────
SPEEDS_RAD_S = (0.3, 0.8, 1.6)
MIN_GLIDE_S = 0.6
HOLD_S = 1.0
with open(os.path.join(HERE, "b6_poses.json"), encoding="utf-8") as _fh:
    BLOCKS = json.load(_fh)
CASES = tuple(f"{speed}:{block + 1}" for speed in SPEEDS_RAD_S for block in range(len(BLOCKS)))

# ── the contact ─────────────────────────────────────────────────────────────
POINTS = {"tip": "the claw's tip", "forearm": "the forearm, just before the wrist", "upper-arm": "the upper arm, at its middle"}
REPEATS = 3
CONTACT_CASES = tuple(f"{point}:{k + 1}" for point in POINTS for k in range(REPEATS))
QUIET_S = 1.0                    # armed and untouched, before he presses
PRESS_S = 60.0
AFTER_S = 1.2                    # the stop holds the reading three times in 0.7 s
# After a trip the arm holds at its reading and the hang the weight model gives beside it: it neither presses on nor sinks, but for what the model does not
# know. 100 g in the claw let it down by 2 cm, a servo that gives way half as much again as the maps said by 1.5 (simulated); this is what he is told.
SUNK = (0.0, HOME[1], HOME[2] - 0.075, HOME[3], 0.0, HOME[5])
SINKS_CM, SINKS_S = 3, 0.4

# ── touch ───────────────────────────────────────────────────────────────────
# The arm itself comes down on the gauge: joint 3 turns down from HOME, the claw's tip from 21 cm to 4.6 above the table. The stop judges only a joint that rests,
# so while the goal runs on it looks away: this measures what that costs.
TOUCH_CASES = ("0.1", "0.3", "1.0")             # joint 3's speed, rad/s: each only when the one before stayed under the bar
TOUCH_DOWN_RAD = 0.42
TOUCH_RESTS_S = 1.5
GAUGE_CM = (28, 13, 15)                         # how far in front of the middle of the base its head stands, and how high
BAR_FORCE_N = 15.0
BAR_LATENCY_AFTER_DEBOUNCE_MS = 150
DEBOUNCE_MS = spec.COLLISION_DEBOUNCE_CYCLES * 1000 // spec.LOOP_HZ
SETPOINT_SCOPE = 1 << G.BITS["collision_scope"]["setpoint"]

# ── the soak ────────────────────────────────────────────────────────────────
MINUTES = 30.0
ARMED_SHARE = 0.95               # of the samples in teleoperation, the half second after each start left out
RESTS_A_MINUTE = 2.0             # the stop judges an arm that hardly moves: so often it must have come to rest
REST_CYCLES = 20                 # 0.2 s, longer than the debounce

ARMED = 1 << G.STATE_FLAGS_BIT_DETECTOR_ARMED
STATE_COLUMNS = (["t_us", "pose", "speed", "phase", "missed", "torque_mask", "latch", "flags"]
                 # the goal beside the reading: how far a servo gives way for what it carries, which a hold that neither pushes nor sinks would need
                 + [f"{k}{j}" for k in ("pos", "vel", "load", "status", "goal") for j in range(1, 7)])
HEALTH_COLUMNS = ["t_us"] + [f"{k}{j}" for k in ("current", "temp", "voltage") for j in range(1, 7)]
PHASES = {"glide": 0, "hold": 1, "contact": 2, "teleop": 3}
# The servo protections that unload or limit it (Unload_Condition's overheat, overcurrent and overload bits).
PROTECTION_BITS = sum(mask for mask, name in spec.STATUS_BITS if name in ("overheat", "overcurrent", "overload"))


# ── what the stop sees ──────────────────────────────────────────────────────
def torqued_through(masks):
    """Per cycle, the joints torqued both at its reading and after it: a STATE's reading is taken at the cycle's start, its ``torque_mask`` after the
    cycle's commands (an ENERGISE's own STATE reads the arm still limp), so a reading belongs to the previous STATE's mask, as the board judges it."""
    out, before = [], 0
    for mask in masks:
        out.append(mask & before)
        before = mask
    return out


def residuals(states, mdl=model.COMPILED):
    """Per STATE: (its fields, the residual of each joint 1–5 the detector judged or None, the step), with the reference of the board's detector."""
    det, out = model.Detector(mdl), []
    for f, torqued in zip(states, torqued_through([f["torque_mask"] for f in states])):
        step = det.step(f["pos"], f["vel"], f["load"], f["status"], torqued, f["missed_mask"])
        out.append((f, [step.residual[j] if step.judged >> j & 1 else None for j in range(model.N)], step))
    return out


def stats(values):
    """{"n", "sigma" (the sample standard deviation), "max_abs"} of residuals."""
    n = len(values)
    if n == 0:
        return {"n": 0, "sigma": 0.0, "max_abs": 0.0}
    mean = sum(values) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1)) if n > 1 else 0.0
    return {"n": n, "sigma": round(sd, 3), "max_abs": round(max(abs(v) for v in values), 3)}


def protection(states):
    """„joint 3: the servo reports …“ of the first of ``states`` in which a servo of joints 1 to 5 protects itself, or None."""
    for f in states:
        for j in range(model.N):
            if f["status"][j] & PROTECTION_BITS:
                names = [name for mask, name in spec.STATUS_BITS if f["status"][j] & PROTECTION_BITS & mask]
                return f"joint {j + 1}: its servo protects itself ({', '.join(names)}) and gives less than the arm needs"
    return None


def state_row(f, pose, speed, phase):
    return [f["board_us"], pose, speed, PHASES[phase], f["missed_mask"], f["torque_mask"], f["latch_mask"], f["flags"], *f["pos"], *f["vel"], *f["load"],
            *f["status"], *f["goal"]]


def health_row(h):
    return [h["board_us"], *[s["current_raw"] for s in h["servos"]], *[s["temp_c"] for s in h["servos"]], *[s["voltage_dv"] for s in h["servos"]]]


def tables(rows):
    """``rows``: [(the table's name, its row)]."""
    out = {}
    for name, row in rows:
        out.setdefault(name, (HEALTH_COLUMNS if name == "health" else STATE_COLUMNS, []))[1].append(row)
    return out


def this_arms_board(arm):
    """Stops on a board that was built from another arm spec: its model is not the one this checkout judges with."""
    arm.run(0.2)
    said = arm.named("ARM_SPEC")
    if not said or not spec.arm_spec_matches(said[-1]["arm_spec_hash"]):
        raise BenchStop("the board's image is not of this checkout (another arm spec): flash one that was built from it")


# ── maps ────────────────────────────────────────────────────────────────────
EVERY = {"maps": CASES, "contact": CONTACT_CASES, "touch": TOUCH_CASES}


def down(q3):
    return [HOME[0], HOME[1], HOME[2] - q3, *HOME[3:]]


def of_case(case):
    speed, block = case.split(":")
    return SPEEDS_RAD_S.index(float(speed)), int(block) - 1


def seconds_of(a, b, speed):
    return max(MIN_GLIDE_S, max(abs(y - x) for x, y in zip(a[:5], b[:5])) / speed)


def moves_of(case):
    """(what moves in a case, its paths): from HOME through the block's poses and back."""
    s, block = of_case(case)
    path, at, t = [(list(HOME), 0.0)], HOME, 0.0
    for q in (*BLOCKS[block], HOME):
        t += seconds_of(at, q, SPEEDS_RAD_S[s])
        path.append((list(q), t))
        at = q
    return f"{len(BLOCKS[block])} poses at {SPEEDS_RAD_S[s]} rad/s, a second in each", [path]


def minutes_of(cases):
    """How long they take: the glides, a second in every pose, and what each glide needs to begin and to settle."""
    return math.ceil(sum(moves_of(case)[1][0][-1][1] + (HOLD_S + 0.4) * (1 + len(BLOCKS[of_case(case)[1]])) for case in cases) / 60)


def tells(case):
    return hat_arm.case_line(moves_of, case)


def lost_in_a_row(states):
    """The most cycles in a row in which one servo's reply was missed."""
    most, run, last = 0, [0] * hat_arm.N, None
    for f in states:
        follows = last is not None and f["cycle"] == last + 1
        run = [(run[j] if follows else 0) + 1 if f["missed_mask"] >> j & 1 else 0 for j in range(hat_arm.N)]
        most, last = max(most, *run), f["cycle"]
    return most


def stands_or_stop(arm):
    """An arm with a servo that protects itself goes nowhere any more, not even HOME: it holds where it is, as well as it can, and he takes it."""
    why = protection([arm.state()])
    if why:
        raise BenchStop(f"{why}. It is not moved any more: a hand under the forearm, then the 12 V off")


def one_block(arm, case):
    s, block = of_case(case)
    speed, rows, most, missed, count, in_a_row, still = SPEEDS_RAD_S[s], [], [0] * model.N, 0, 0, 0, []

    def took(mark, pose, phase):
        """What came since ``mark`` goes to the rows; why it cannot go on, or None."""
        nonlocal missed, count, in_a_row
        states = arm.named("STATE", mark)
        rows.extend((f"states-{speed}", state_row(f, pose, s, phase)) for f in states)
        rows.extend(("health", health_row(h)) for h in arm.named("HEALTH", mark))
        count += len(states)
        missed += sum(f["missed_mask"] != 0 for f in states)
        in_a_row = max(in_a_row, lost_in_a_row(states))
        if phase == "hold":
            still.extend(max(abs(v) for v in f["vel"][:model.N]) for f in states[len(states) // 2:])
        for j in range(model.N):
            most[j] = max([most[j], *(abs(f["load"][j]) for f in states)])
        why = protection(states)
        return why and f"{why}, at pose {pose + 1}"
    arm.heard.clear()                    # half an hour of STATEs does not fit in a small laptop
    for i, q in enumerate((*BLOCKS[block], HOME)):
        held, mark = arm.held(), arm.mark()
        seconds = seconds_of(held, q, speed)
        arm.finish(arm.start([(held, 0.0), (list(q), seconds)]), seconds)
        why = took(mark, i, "glide")
        if why is None and i < len(BLOCKS[block]):
            mark = arm.mark()
            arm.run(HOLD_S)
            why = took(mark, i, "hold")
        if why is not None:
            break
    still.sort()
    return {"poses": len(BLOCKS[block]), "states": count, "cycles_with_a_missed_reply": missed, "missed_in_a_row": in_a_row, "most_load_permille": most,
            "speed_read_at_rest_steps": still[math.ceil(0.999 * len(still)) - 1] if still else None}, [] if why is None else [why], rows


# ── contact ─────────────────────────────────────────────────────────────────
def trip_latency_ms(states, trip_mask):
    """From the first cycle of the run of candidates that tripped (the reference's, per joint of ``trip_mask``) to the STATE of the trip, the debounce
    included. None when the servo's overload bit alone tripped it."""
    seen = residuals(states)
    trip = next((k for k, (f, _r, _s) in enumerate(seen) if f["latch_mask"] & hat_arm.LATCH["collision"]), None)
    best = None
    for j in range(model.N) if trip is not None else ():
        k = trip - 1
        while trip_mask >> j & 1 and k >= 0 and seen[k][2].candidate >> j & 1:
            k -= 1
        if trip_mask >> j & 1 and k + 1 < trip:
            took = (seen[trip][0]["board_us"] - seen[k + 1][0]["board_us"]) / 1000.0
            best = took if best is None else min(best, took)
    return best


def let_go(states, trip_mask):
    """What the arm still presses once it has stopped: {joint: [the residual as it tripped, 1 s later]} (load units), for the decision whether a tripped
    joint should give way as well."""
    seen = [r for _f, r, _s in residuals(states)]
    trip = next((k for k, f in enumerate(states) if f["latch_mask"] & hat_arm.LATCH["collision"]), None)
    out = {}
    for j in range(model.N) if trip else ():
        if trip_mask >> j & 1:
            before = next((r[j] for r in reversed(seen[:trip]) if r[j] is not None), None)
            after = [r[j] for r in seen[trip:] if r[j] is not None][-20:]
            out[str(j + 1)] = [None if before is None else round(before), round(sum(after) / len(after)) if after else None]
    return out


def sank_cm(states):
    """How far the claw went down in the second after a trip, by its joints' readings; None without a trip."""
    trip = next((k for k, f in enumerate(states) if f["latch_mask"] & hat_arm.LATCH["collision"]), None)
    if trip is None:
        return None
    first, last = (announce.fingertip([convert.tick_to_rad(tick, sign) for tick, sign in zip(f["pos"], spec.JOINT_SIGNS)])[2] for f in (states[trip], states[-1]))
    return round(100 * (first - last), 1)


def newtons(ask):
    while True:
        try:
            value = float(ask("The gauge's peak, in newtons (0 when it shows nothing): ").strip().replace(",", "."))
        except ValueError:
            continue
        if 0.0 <= value < 200.0:
            return value


UNTOUCHED = "it tripped, and the gauge shows nothing: it takes a sound arm for a collision"


def one_press(arm, ask, case):
    point, _k = case.split(":")
    moves.comes_to_rest(arm)
    keyboard.go(ask, f"The arm holds HOME and does not move. Come near with the spring gauge, set it to zero, and hold its tip against {POINTS[point]}, at right angles, "
                     f"without pressing. The other hand stays off the arm, and nothing of you is under it. Then wait for the words PRESS NOW: when it has had enough, THE ARM MOVES: "
                     f"it gives way and sinks by up to {SINKS_CM} cm. Type press and Enter ")
    held = convert.waypoint_ticks(arm.held())
    arm.heard.clear()
    arm.must("MODE", mode=G.MODE_SETPOINT, reserved=0)
    begin, waits = arm.clock.now(), spec.COLLISION_SETTLE_WINDOW_S + QUIET_S
    arm.rows = [(begin + i / 30, {"seq": i, "tick": list(held), "v_ff": [0] * hat_arm.N, "span_us": 0}) for i in range(int((waits + PRESS_S) * 30))]
    arm.run(waits, until=lambda: arm.trips)
    if not arm.trips:
        if not arm.state()["flags"] & ARMED:
            raise BenchStop("the board does not say that its collision stop is armed: nothing can be proven")
        arm.say("\aPRESS NOW, slowly, harder and harder, until the arm gives way. Then take the gauge away")
        arm.run(PRESS_S, until=lambda: arm.trips)
        if not arm.trips:
            arm.rows = []
            arm.must("MODE", mode=G.MODE_HOLD, reserved=0)
            if not keyboard.yes(ask, f"It did not trip within a minute. Did you press with more than {BAR_FORCE_N:.0f} newtons? (y/n) "):
                raise NotDone("it was not pressed")
            return {"tripped": False}, ["pressed, and it did not trip"], case_rows(arm, case)
        event = arm.trips.pop(0)
    else:
        return {"tripped": True, "touched": False}, [], case_rows(arm, case)     # the trip itself is the failure (``run_cases``)
    arm.rows = []
    arm.run(AFTER_S)
    states, (words, overload) = arm.named("STATE"), model.event_residuals(event["data"])
    latency, force = trip_latency_ms(states, event["joint_mask"]), newtons(ask)
    failures = [UNTOUCHED] if force == 0.0 else []
    if point == "tip" and force > BAR_FORCE_N:
        failures.append(f"{force:g} N at the claw's tip, {BAR_FORCE_N:g} is the most")
    if latency is not None and latency > DEBOUNCE_MS + BAR_LATENCY_AFTER_DEBOUNCE_MS:
        failures.append(f"it tripped {latency:.0f} ms after it could, {DEBOUNCE_MS + BAR_LATENCY_AFTER_DEBOUNCE_MS} is the most")
    return {"tripped": True, "touched": force > 0.0, "force_n": force, "latency_ms": latency, "joint_mask": event["joint_mask"], "overload_mask": overload,
            "residuals": list(words), "sank_cm": sank_cm(states), "pressed_before_and_after": let_go(states, event["joint_mask"])}, failures, case_rows(arm, case)


# ── touch ───────────────────────────────────────────────────────────────────
def touch_moves(case):
    """(what moves in a case, its path): joint 3 down at the case's speed."""
    return f"the claw comes down onto the gauge, joint 3 at {case} rad/s", [[(down(0.0), 0.0), (down(TOUCH_DOWN_RAD), TOUCH_DOWN_RAD / float(case))]]


def looked_away_ms(states, trip_mask, mdl=model.COMPILED):
    """How long some joint of ``trip_mask`` had been beyond its θ, moving or not, when the stop tripped: what a stop that judges moving joints would have
    had. None without a trip that a residual made."""
    seen, theta = residuals(states, mdl), mdl.theta
    trip = next((k for k, (f, _r, _s) in enumerate(seen) if f["latch_mask"] & hat_arm.LATCH["collision"]), None)
    most = None
    for j in range(model.N) if trip else ():
        k = trip - 1
        while trip_mask >> j & 1 and k >= 0 and seen[k][1][j] is not None and abs(seen[k][1][j]) >= theta[j]:
            k -= 1
        if trip_mask >> j & 1 and k + 1 < trip:
            most = max(most or 0.0, (seen[trip][0]["board_us"] - seen[k + 1][0]["board_us"]) / 1000.0)
    return most


def one_touch(arm, args, ask, case, done):
    k = TOUCH_CASES.index(case)
    slower = TOUCH_CASES[k - 1] if k else None
    if slower is not None and slower not in done | slower_ones(args):
        raise NotDone(f"first the slower one, {slower} rad/s, under {BAR_FORCE_N:g} N")
    moves.comes_to_rest(arm)
    away, low, high = GAUGE_CM
    announce.by_hand(ask, f"The arm holds HOME and does not move. The gauge upright in its vise, on the padded block, never held by hand: its head pointing up, {low} to {high} cm above "
                          f"the table, {away} cm in front of the middle of the arm's base, under the claw's tip. Bring it in from the side. Set its peak to zero.",
                     f"The claw comes down onto the gauge, by {down_cm():.0f} cm at the most, joint 3 at {case} rad/s. The stop sees it late: {LATE} Nobody's hand is at the gauge.", "down")
    held = arm.held()
    arm.heard.clear()
    arm.must("MODE", mode=G.MODE_SETPOINT, reserved=0)
    seconds = TOUCH_DOWN_RAD / float(case)
    begin, quiet = arm.clock.now(), spec.COLLISION_SETTLE_WINDOW_S + QUIET_S
    path = [[h + (d - h) * min(1.0, max(0.0, i / 30 - quiet) / seconds) for h, d in zip(held, down(TOUCH_DOWN_RAD))] for i in range(int((quiet + seconds + TOUCH_RESTS_S) * 30))]
    arm.rows = [(begin + i / 30, {"seq": i, "tick": convert.waypoint_ticks(q), "v_ff": [0] * hat_arm.N, "span_us": 0}) for i, q in enumerate(path)]
    arm.run(quiet, until=lambda: arm.trips)
    if not arm.trips and not arm.state()["flags"] & ARMED:
        raise BenchStop("the board does not say that its collision stop is armed: nothing can be proven")
    if arm.trips:
        return {"tripped": True, "touched": False}, [], touch_rows(arm, k)       # the trip itself is the failure (``run_cases``)
    arm.run(seconds + TOUCH_RESTS_S - 0.1, until=lambda: arm.trips)
    event = arm.trips.pop(0) if arm.trips else None
    arm.rows = []
    if event is None:
        arm.must("MODE", mode=G.MODE_HOLD, reserved=0)
        if not keyboard.yes(ask, "The stop did not trip. Did the claw come down on the gauge? (y/n) "):
            raise NotDone("it met nothing: is the gauge under the claw?")
    arm.run(AFTER_S)
    states, force = arm.named("STATE"), newtons(ask)
    numbers = {"tripped": event is not None, "touched": force > 0.0, "force_n": force, "sank_cm": sank_cm(states)}
    failures = ["it came down on the gauge, and the stop did not trip"] if event is None else [UNTOUCHED] if force == 0.0 else []
    if event is not None:
        words, overload = model.event_residuals(event["data"])
        numbers.update(joint_mask=event["joint_mask"], overload_mask=overload, residuals=list(words), looked_away_ms=looked_away_ms(states, event["joint_mask"]))
    if force > BAR_FORCE_N:
        failures.append(f"{force:g} N at the claw's tip, {BAR_FORCE_N:g} is the most: no brisker one")
    return numbers, failures, touch_rows(arm, k)


LATE = "while the arm is led it looks away, and only the servos' own limit holds the force down, about 12 N at the claw at HOME by the vendor's numbers."


def down_cm():
    return 100 * (announce.fingertip(down(0.0))[2] - announce.fingertip(down(TOUCH_DOWN_RAD))[2])


def slower_ones(args):
    """The speeds an earlier run of this arm found under the bar."""
    docs = records.of(records.load(args.records_dir), args.gate, args.arm_serial, run="touch")
    return {case for case, (numbers, _id) in records.cases(docs).items() if not numbers.get("failures")}


def touch_rows(arm, k):
    return [("states-touch", state_row(f, 0, k, "contact")) for f in arm.named("STATE")]


def case_rows(arm, case):
    point, k = case.split(":")
    return [("states-contact", state_row(f, list(POINTS).index(point), int(k) - 1, "contact")) for f in arm.named("STATE")]


# ── soak ────────────────────────────────────────────────────────────────────
def sample_row(s):
    """A follower sample (joint frame, radians, load fractions) as the board's STATE columns."""
    signs = spec.JOINT_SIGNS
    return [s.board_us, 0, 0, PHASES["teleop"], s.missed_mask, s.torque_mask, s.latch_mask, s.flags,
            *[convert.rad_to_tick(q, g) for q, g in zip(s.q_rad, signs)], *[round(v / spec.RAD_PER_TICK * g) for v, g in zip(s.dq_rad_s, signs)],
            *[round(v * 1000.0 * g) for v, g in zip(s.load_frac, signs)], *s.status_bits, *s.goal_tick]


def rests(rows):
    """How often the arm came to rest out of a motion, for longer than the debounce: joints 1 to 5 within the stop's speed gate."""
    first, n, still, moved = STATE_COLUMNS.index("vel1"), 0, 0, False
    for row in rows:
        if any(abs(v) > model.GATE_STEPS for v in row[first:first + model.N]):
            still, moved = 0, True
        else:
            still += 1
            if still == REST_CYCLES and moved:
                n, moved = n + 1, False
    return n


def judge_soak(rows, trips, soaked_s, minutes):
    """({numbers}, [failures], why it cannot be said). ``rows``: the samples in teleoperation, the settle windows left out."""
    flags = STATE_COLUMNS.index("flags")
    armed = sum(bool(row[flags] & ARMED) for row in rows) / len(rows) if rows else 0.0
    out = {"soaked_s": round(soaked_s, 1), "false_trips": len(trips), "trips": trips, "samples": len(rows), "armed_share": round(armed, 4), "came_to_rest": rests(rows)}
    failures = [f"{len(trips)} false trip(s): nothing touched the arm"] if trips else []
    if armed < ARMED_SHARE:
        failures.append(f"the board says that its collision stop was armed in {100 * armed:.0f} % of the time only: nothing is proven")
    if soaked_s < 60.0 * minutes - 1.0:
        return out, failures, f"{soaked_s / 60:.0f} of {minutes:.0f} minutes"
    if out["came_to_rest"] < RESTS_A_MINUTE * minutes:
        return out, failures, f"the arm came to rest {out['came_to_rest']} times only: move it, let it rest, move it on"
    return out, failures, None


def run_soak(link, args, started_at, ask=keyboard.ask, script=__file__):
    need_fitted()
    keyboard.go(ask, announcement(args).question())
    if args.program_scope:
        link.must("PROGRAM added to the collision stop's scope", link.client.config_tighten("collision_scope_add", "program"))
    link.energise()
    rows, trips, soaked, ended, stopped = [], [], 0.0, None, []
    go = pair.GO + "move the leader freely, every joint; let it rest for a moment again and again. Nothing touches the arm"

    def follow():
        keyboard.go(ask, pair.UNDER_POWER + pair.FOLLOW)
        link.teleop()
        link.wait(spec.COLLISION_SETTLE_WINDOW_S)
        link.forget()
        link.events.clear()
        link.say(go)
    try:
        follow()
        while soaked < 60.0 * args.minutes:
            begin = link.clock.now()
            link.wait(1.0, until=lambda: any(e.code == "collision" for e in link.events))
            soaked += link.clock.now() - begin
            rows += [sample_row(s) for s in link.followers[:-1]]
            link.forget()
            tripped = next((e for e in link.events if e.code == "collision"), None)
            if tripped is not None:
                words, overload = model.event_residuals(tripped.data)
                trips.append({"at_s": round(soaked, 1), "joint_mask": tripped.joint_mask, "overload_mask": overload, "residuals": list(words)})
                link.say(f"\aFALSE TRIP after {soaked / 60:.1f} minutes: {hat_arm.trip_said({'data': tripped.data, 'joint_mask': tripped.joint_mask})}")
                link.must("the latch", link.client.clear_latch({"collision"}))
                follow()
            elif link.still_on() is not None:
                raise BenchStop(link.still_on())
    except (KeyboardInterrupt, EOFError, BenchStop) as exc:
        ended = exc
        if isinstance(exc, BenchStop):
            stopped.append(str(exc))
    summary, failures, why = judge_soak(rows, trips, soaked, args.minutes)
    failures += stopped
    summary.update(minutes=args.minutes, kept_every=SOAK_EVERY, failures=failures, cannot_say=why, ended_by=None if ended is None else type(ended).__name__)
    verdict = "fail" if failures else "no_bar" if ended is not None or why else "pass"
    folder = record.write_record(
        args.gate, script, started_at=started_at, rig=record.rig(args, board="hat_a"), firmware=None, parameters=parameters(args), summary=summary,
        proposed_bar={"false_trips": 0, "minutes": MINUTES}, verdict=verdict, raw_tables={"soak_states": (STATE_COLUMNS, rows[::SOAK_EVERY])},
        notes=args.notes, records_dir=args.records_dir)
    link.say(f"{args.gate} soak: {soaked / 60:.1f} minutes, {len(trips)} false trips, came to rest {summary['came_to_rest']} times: {verdict}"
             + "".join(f"\n  - {f}" for f in failures) + (f"\n  cannot say: {why}" if why else "") + f"\nrecord: {folder}")
    if ended is not None:
        raise ended
    link.end(ask)
    return verdict


SOAK_EVERY = 2                       # every other sample is kept: the raw data of a record is five megabytes at most


# ── the programs ────────────────────────────────────────────────────────────
def need_fitted():
    if spec.COLLISION_FIT_RECORD is None:
        raise BenchStop(FIT_FIRST)


def parameters(args):
    """What a record says beside the numbers: which run, the model's record, and what armed the stop."""
    armed = {"maps": "not armed", "contact": "SETPOINT, by CONFIG", "touch": "SETPOINT, by CONFIG", "soak": "TELEOP, by its fit" + (", and PROGRAM, by CONFIG" if args.program_scope else "")}[args.run]
    return {"run": args.run, "fit_record": spec.COLLISION_FIT_RECORD, "collision_stop": armed, "camera_mounted": args.camera_mounted, "port": args.port,
            **({"cases": list(args.cases)} if args.run != "soak" else {"minutes": args.minutes, "program_scope": args.program_scope}),
            # what the numbers are reckoned from outlives the images that are built with them; X11's presses prove one image
            **({"true_of": records.THE_ARM} if args.run == "maps" or args.run in STANDS_AT_HOME and args.gate == "B6" else {})}


def announcement(args):
    if args.run == "maps":
        speeds = " and ".join(dict.fromkeys(case.split(":")[0] for case in args.cases))
        return hat_arm.announcement(f"It visits one pose after the other, {sum(len(BLOCKS[of_case(case)[1]]) for case in args.cases)} in all, at {speeds} rad/s, and rests a second in "
                                    f"each; for about {minutes_of(args.cases)} minutes. Nothing touches it.", "maps", moves_of, args.cases)
    if args.run == "touch":
        return hat_arm.announcement(f"It holds HOME. Then the claw comes down onto the gauge in its vise, by {down_cm():.0f} cm at the most, first slowly, then briskly, and goes back up to "
                                    "HOME, each time after a question of its own.", "touch", touch_moves, args.cases)._replace(
            under="Under the arm lies the flat cushion, and under the claw stands the gauge, upright in its vise on the padded block, and nothing else. When you pull the 12 V the "
                  "arm falls onto it. The camera tower is taken off.",
            stop=f"The board's collision stop is armed: it stops an arm that stands on something; {LATE}")
    if args.run == "contact":
        return announce.Announcement(f"It holds HOME. You press a spring gauge against it from above or from the side, and it gives way: with nothing in the claw it stays there "
                                     f"within {SINKS_CM} cm, an arm that carries something still sinks (2 cm with 100 g). Then it goes back to HOME, each time after a question of its own.",
                                     announce.claw([(list(HOME), 0.0), (list(SUNK), SINKS_S)]), announce.BOARD, "contact",
                                     stop="The board's collision stop is armed: it is what you test, on an arm that stands still.")
    return pair.announcement(f"It follows the leader for {args.minutes:.0f} minutes. Nothing may touch it: whenever its collision stop trips, that is a false alarm.")._replace(
        stop=f"The board's collision stop is armed: it is what you test. It stops an arm that stands on something; {LATE}")


def run(arm, args, started_at, ask=keyboard.ask, script=__file__):
    if args.run in STANDS_AT_HOME:
        need_fitted()
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    this_arms_board(arm)
    arm.compare_clocks()
    ask = arm.asks(ask)
    arm.stand(ask, announcement(args))
    if args.run in STANDS_AT_HOME:
        arm.must("CONFIG", key=G.ENUMS["config_key"]["collision_scope_add"], reserved=0, value=SETPOINT_SCOPE)

    under_the_bar = set()

    def one(case):
        if args.run == "touch":
            numbers, failures, rows = one_touch(arm, args, ask, case, under_the_bar)
            under_the_bar.update(() if failures or arm.trips else (case,))
            return numbers, failures, rows
        return one_block(arm, case) if args.run == "maps" else one_press(arm, ask, case)

    def between():
        if args.run in STANDS_AT_HOME:
            keyboard.go(ask, announce.again(f"It goes back up to HOME, by up to {SINKS_CM} cm.", "home"))
        else:
            stands_or_stop(arm)
        arm.clear_latches()
        arm.glide_home()

    # a record of the maps a speed: the raw data of one record is five megabytes at most, and half an hour at the slowest speed comes near
    parts = [[c for c in CASES if c.startswith(f"{speed}:")] for speed in SPEEDS_RAD_S] if args.run == "maps" else [EVERY[args.run]]
    words = []
    for every in parts:
        mine = [c for c in args.cases if c in every]
        if mine:
            word, _summary = hat_arm.cases_run(
                args.gate, script, arm, args, started_at, ask, cases=mine, every_case=every, tells={"maps": tells, "touch": lambda case: hat_arm.case_line(touch_moves, case)}.get(args.run), one=one, between=between,
                tables=tables, parameters=dict(parameters(args), cases=mine),
                bar={"maps": {"collision_events": 0}, "touch": {"claw_force_n_at_most": BAR_FORCE_N},
                     "contact": {"claw_force_n_at_most": BAR_FORCE_N, "latency_ms_at_most": DEBOUNCE_MS + BAR_LATENCY_AFTER_DEBOUNCE_MS}}[args.run])
            words.append(word)
            stands_or_stop(arm)
    arm.finish_session(ask)
    return "fail" if "fail" in words else "pass" if words == ["pass"] * len(parts) else "no_bar"


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run", choices=RUNS)
    hat_arm.add_arguments(ap, port_required=False)
    ap.add_argument("--leader-port", default="auto", help="soak: the leader's own adapter (default: found by itself)")
    ap.add_argument("--cases", type=lambda s: s.split(","), default=None, help="maps, contact, touch: only these (no verdict „pass“ then)")
    ap.add_argument("--minutes", type=float, default=MINUTES, help="soak")
    ap.add_argument("--program-scope", action="store_true", help="soak: PROGRAM added to the stop's scope (X11)")
    ap.add_argument("--gate", choices=("B6", "X11"), default=GATE)
    ap.add_argument("--camera-mounted", default="none", help="none, or wrist:<model> (O5)")
    args = ap.parse_args(argv)
    every = EVERY.get(args.run, ())
    args.cases = list(every) if args.cases is None else [case for case in every if case in args.cases] + [case for case in args.cases if case not in every]
    if args.port is None and args.run != "soak":
        ap.error("--port is required")
    args.port = args.port or "auto"
    if not set(args.cases) <= set(every):
        ap.error(f"cases are {', '.join(every)}" if every else "a soak has no cases")
    return args


@bench_bus.says_why
def soak(args):
    bench_bus.require_bench(args)
    started_at = hat_link.utc_now()
    record.preflight(args.gate, __file__, started_at=started_at, rig=record.rig(args, board="hat_a"), parameters=parameters(args), notes=args.notes,
                     records_dir=args.records_dir)
    try:
        verdict = pair.session(args, lambda link: run_soak(link, args, started_at))
    except (BenchStop, OSError) as exc:
        print(f"STOPPED: {exc}")
        return 2
    return 1 if verdict == "fail" else 0


def main(argv=None, opener=None):
    args = parse_args(argv)
    return soak(args) if args.run == "soak" else hat_arm.main(run, args, args.gate, __file__, parameters(args), opener)


if __name__ == "__main__":
    sys.exit(main())
