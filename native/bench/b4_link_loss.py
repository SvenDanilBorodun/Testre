# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B4: the arm stops and holds when its computer is gone (spec B, B09; appendix proofs §2 B4, §2.1 X6).

On the ``prod`` image, the one that ships. While the arm moves (a 3 s glide, then a replay) its host is killed,
unplugged, or suspended for 0.2, 0.5, 1 and 2 s; then a 30 Hz SETPOINT stream ends, heartbeats alone keep the arm
for 15 s, and the host goes silent. The board cannot report while nobody listens, so what happened is read from its
memory afterwards: the last 10 s, one snapshot a cycle (DIAG_STATE_RING).

Proposed bars: the stop starts 1.0 s after the last HEARTBEAT arrived, in the first cycle in which that second is
over: the hundredth after the cycle that took the heartbeat, or the next one; and not in every stop the next one; the
arm brakes and holds as appendix protocol §5.4 says (T_stop = v / 5000 ticks/s², to the cycle; v² / (2 · 5000) ticks);
it does not move again by itself (3 ticks); a host away for less than a second changes no goal; in the 15 s gap no
latch and 2 ticks at most, then ``setpoint_lost`` like the others. Then twelve more stops out of the glide, because a
board may be late only now and then: 21 in all let one that is late one time in five pass once in 100, one that is
late one time in ten about once in nine. And the arm itself, whatever the board reports: every joint follows its goal
and rests at it (``lib/hat_bars.py``). The times are the board's own: before the host falls silent a STATE has shown
it the cycle in which the board took its last heartbeat (``HatArm.silence``), so nothing that holds this computer up
moves the bar.

    python native/bench/b4_link_loss.py --bench --port COM5 --arm-serial V1-0001 --image-sha256 <app sha256>
"""

from __future__ import annotations

import argparse
import math
import os
import subprocess
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import announce, bench_arm, bench_bus, hat_arm, hat_bars, hat_link, keyboard  # noqa: E402
from lib.hat_arm import G, LATCH, STATE_NAME, TICK_US, BenchStop, NotDone, convert, spec  # noqa: E402

T_LINK_US = spec.T_LINK_US
STOP_CYCLES = (T_LINK_US // TICK_US, T_LINK_US // TICK_US + 1)      # after the one that took the last word (``moment``)
ALL_LATE_FROM = 5                    # so many stops, every one in the later of the two: the board is late by a cycle or more
BAR_HOLD_TICKS = 3                   # X6: no swing-back, no creep
BAR_GAP_TICKS = 2
GLIDE_S = 3.0
AWAY_AT_S = 0.6                      # the host goes this long after the motion began, so the stop falls into it
SUSPENSIONS_S = (0.2, 0.5, 1.0, 2.0)
GAP_S = 15.0
# After a stop the servos still settle, a slow one longer: the arm stands still once no joint moves by more than
# STILL_TICKS (its reading's own rounding) for STILL_S. That must begin within SETTLE_MOST_S, and from its end on the arm is
# judged.
STILL_TICKS = 2
STILL_S = 0.3
SETTLE_MOST_S = 1.5
STOP_JUDGED_S = 0.6 + SETTLE_MOST_S + STILL_S   # from a stop's begin until it can be judged: the longest braking, too
AFTER_S = 1.0 + STOP_JUDGED_S        # a host that goes is waited for: 1 s to the stop
GLIDE_TARGET = (1.2,) + hat_arm.HOME[1:]
MOTIONS = ("glide", "replay")
WAYS = ("kill", "unplug") + tuple(f"suspend-{s}" for s in SUSPENSIONS_S)
AGAIN = 12                           # nine silences are judged without them; 21 in all find a board that is late one time in five 99 times in 100
CASES = tuple(f"{motion}:{way}" for motion in MOTIONS for way in WAYS) + ("setpoint",) + tuple(f"glide:again-{k}" for k in range(1, AGAIN + 1))
AGAIN_S = 1.5


# ── judging (pure) ──────────────────────────────────────────────────────────
def max_step(a, b):
    return max(abs(y - x) for x, y in zip(a, b))


def settled_span(items):
    """The first of ``items`` from which on no joint moves by more than ``STILL_TICKS`` for ``STILL_S``, and the last of
    those; None."""
    n = round(STILL_S * 1e6 / TICK_US)
    for i in range(len(items) - n):
        if all(max(column) - min(column) <= STILL_TICKS for column in zip(*(f["pos"] for f in items[i:i + n + 1]))):
            return i, i + n
    return None


def judge_halt(items, at, style, speeds, bars):
    """A stop from ``items[at]``, its first snapshot, on. ``style``: "brake" (PATH_DECEL: on along the path, ever
    slower), "hold" (the last goal kept) or "measured" (each goal becomes the position). ``speeds``: the motion's peak
    ticks/s per joint, by the program's own path; ``bars``: what this arm may hang and trail by. ({numbers}, [failures])."""
    out, failures = {}, []
    if any(b["board_us"] - a["board_us"] > 1.5 * TICK_US for a, b in zip(items, items[1:])):
        return out, ["the board's memory has a hole: the run cannot be judged"]
    stop = items[at]
    dt = stop["board_us"] - items[at - 1]["board_us"]
    speed = max_step(items[at - 2]["goal"], items[at - 1]["goal"]) * 1e6 / dt   # ticks/s, the board's own rule
    out["speed_ticks_s"] = int(speed)
    numbers, found = hat_bars.follow_failures(items[:at], speeds, spec.ACCELERATION_MOVING, bars)
    out.update(numbers)
    failures += found
    held = next((i for i in range(at, len(items)) if STATE_NAME.get(items[i]["kernel_state"]) == "hold"), None)
    if held is None:
        return out, failures + ["the arm did not reach its hold"]
    took = items[held]["board_us"] - stop["board_us"]
    way = max_step(items[at - 1]["goal"], items[held]["goal"])
    out.update(hold_after_us=int(took), goal_travel_ticks=way)
    if style == "brake":
        t_stop = max(TICK_US, math.ceil(speed * 1e6 / spec.A_STOP_TICKS_S2))
        bound_ticks = speed * speed / (2 * spec.A_STOP_TICKS_S2) + speed * TICK_US / 1e6 + 1
        # the first snapshot of the stop is one cycle into it, and its last cycle may be cut by T_stop: half a cycle more
        # each way for the cycles' own unevenness
        soonest, latest = t_stop - 3 * TICK_US // 2, t_stop + TICK_US // 2
        out.update(hold_bound_us=[soonest, latest], goal_travel_bound_ticks=round(bound_ticks, 1))
        if took > latest:
            failures.append(f"the hold came {took / 1000:.0f} ms after the stop began, {t_stop / 1000:.0f} ms is right")
        if took < soonest:
            failures.append(f"the hold came after {took / 1000:.0f} ms: no braking, {t_stop / 1000:.0f} ms is right")
        if way > bound_ticks:
            failures.append(f"the goal went on for {way} ticks, bound {bound_ticks:.0f}")
    else:
        if took > TICK_US:
            failures.append(f"the hold came {took / 1000:.0f} ms after the stop began, not at once")
        if style == "hold" and way:
            failures.append(f"the goal moved {way} ticks in a stop that keeps it")
        if style == "measured" and max_step(items[held]["goal"], items[held]["pos"]) > 1:
            failures.append("the goal did not become the measured position")
    after = items[held:]
    if any(f["goal"] != after[0]["goal"] for f in after):
        failures.append("the goal changed after the hold")
    still = settled_span(after)
    if after[-1]["board_us"] - after[0]["board_us"] < (SETTLE_MOST_S + STILL_S) * 1e6:
        failures.append("the board's memory ends too soon after the hold")
    elif still is None or after[still[0]]["board_us"] - after[0]["board_us"] > SETTLE_MOST_S * 1e6:
        failures.append(f"the arm did not come to rest within {SETTLE_MOST_S} s of the hold")
    else:
        rest = after[still[1]:]
        moved = max(max_step(rest[0]["pos"], f["pos"]) for f in rest)
        out.update(settled_after_us=int(after[still[0]]["board_us"] - after[0]["board_us"]), moved_after_hold_ticks=moved,
                   rests_from_goal_ticks=max_step(rest[-1]["pos"], rest[-1]["goal"]))
        if moved > BAR_HOLD_TICKS:
            failures.append(f"the arm moved {moved} ticks after it held")
        failures += hat_bars.rest_failures(rest[-1]["goal"], rest[-1]["pos"], bars)
    if items[-1]["torque_mask"] != hat_arm.ALL_SERVOS:
        failures.append(hat_arm.Certain(f"torque mask {items[-1]['torque_mask']:#x} at the end: a servo let go"))
    return out, failures


def moment(stop_us, word):
    """({numbers}, [failures]) of when a silence ended in a stop. ``word``: the board's time of the cycle that took the last word it heard; after a
    pulled cable a pair, the last one it is known to have taken and the latest there can have been.

    The board counts from the word's arrival, at the frame's end, and looks once a cycle, right after it has read the servos (that moment is the
    cycle's time). The word came after the cycle before had taken its commands and before this one had: in most cycles before this one's
    time, and the second is over in the hundredth cycle after it; in the little time between, and it is the next one. Whole cycles, because
    the reading does not always last as long. So a stop 20 ms too late or 10 too early is always seen; of one 15 ms too late every second,
    of one 12 ms too late every fifth (and all of them together: ``all_late``)."""
    first, last = word if isinstance(word, tuple) else (word, word)
    after = [round((stop_us - us) / TICK_US) for us in (first, last)]
    numbers = {"delay_us": int(stop_us - first), "cycles_after": after[0]}
    if after[0] < STOP_CYCLES[0] or after[1] > STOP_CYCLES[1]:
        said = f"the stop began {(stop_us - first) / 1e6:.4f} s after the last word the board heard"
        return numbers, [hat_arm.Certain(said) if after[1] > STOP_CYCLES[1] else said]      # too early it is also when this computer had been silent before that word
    return numbers, []


def all_late(stops):
    """A right board stops in the earlier of the two cycles nearly always, one that is 10 ms late or more never."""
    if len(stops) < ALL_LATE_FROM or min(stops) < STOP_CYCLES[1]:
        return []
    return [f"every one of {len(stops)} stops began in cycle {STOP_CYCLES[1]} after the last word or later: the board is late by a cycle or more"]


def judge_stop(items, word, speeds, bars, latch="link_lost", style="brake"):
    """``items``: the ring's snapshots from the motion's begin on; ``word``: what ``moment`` takes (None: no silence stopped the arm).
    ({numbers}, [failures])."""
    at = next((i for i, f in enumerate(items) if f["latch_mask"] & LATCH[latch]), None)
    if at is None or at < 2:
        return {"stopped": False}, [f"no {latch} in the board's memory: the arm did not stop"]
    out, failures = {"stopped": True}, []
    if word is not None:
        when, failures = moment(items[at]["board_us"], word)
        out.update(when)
    numbers, found = judge_halt(items, at, style, speeds, bars)
    return dict(out, **numbers), failures + found


def path_goal(waypoints, t_us):
    """The board's goal ``t_us`` into a path (appendix protocol §5.4): integer interpolation, the command clamp."""
    lo, hi = spec.GOAL_EDGE_MARGIN_TICKS, spec.TICKS_PER_REV - 1 - spec.GOAL_EDGE_MARGIN_TICKS
    if t_us <= waypoints[0][0]:
        goal = waypoints[0][1]
    elif t_us >= waypoints[-1][0]:
        goal = waypoints[-1][1]
    else:
        k = next(i for i, (t, _p) in enumerate(waypoints) if t > t_us)
        (ta, a), (tb, b) = waypoints[k - 1], waypoints[k]
        goal = [x + convert.div_round_half_away((y - x) * (t_us - ta), tb - ta) for x, y in zip(a, b)]
    return [max(lo, min(hi, g)) for g in goal]


def judge_undisturbed(items, waypoints, bars):
    """Every goal is the one the path had for that moment, to the tick, to its end; no latch."""
    begin = next((i for i, f in enumerate(items) if STATE_NAME.get(f["kernel_state"]) == "moving"), None)
    if begin is None:
        return {}, ["the board's memory does not hold the motion's begin"]
    base = items[begin]["board_us"]
    wrong = max(max_step(f["goal"], path_goal(waypoints, f["board_us"] - base)) for f in items[begin:])
    latched = 0
    for f in items[begin:]:
        latched |= f["latch_mask"]
    numbers, failures = hat_bars.follow_failures(items[begin:], hat_bars.peak_speeds(waypoints), spec.ACCELERATION_MOVING, bars)
    out = dict(numbers, stopped=bool(latched), goal_error_ticks=wrong)
    if latched:
        failures.append(f"a host away for less than a second latched {hat_arm.latches(latched)}")
    if wrong > 0:
        failures.append(f"a goal lay {wrong} ticks beside the path")
    if STATE_NAME.get(items[-1]["kernel_state"]) != "hold":
        failures.append("the motion did not end")
    return out, failures


def judge_gap(states, bars):
    """The STATEs of the 15 s without a setpoint: from the last row's end on nothing changes a goal, and once the arm stands
    still (``settled_span``, within ``SETTLE_MOST_S``) it does not move."""
    failures, should, latched = [], 0.95 * GAP_S * 1e6 / TICK_US, 0
    for f in states:
        latched |= f["latch_mask"]
    if len(states) < should:
        if states and states[-1]["board_us"] - states[0]["board_us"] >= should * TICK_US and states[-1]["cycle"] - states[0]["cycle"] >= should:
            raise hat_arm.Uneven(f"of the {round(GAP_S * 1e6 / TICK_US)} STATEs in the gap only {len(states)} arrived: the board sent the others, too")
        failures.append(f"only {len(states)} STATEs in the gap")
    still = settled_span(states)
    if still is None:
        return {"states": len(states)}, failures + ["the arm did not come to rest in the gap"]
    settled_us = states[still[0]]["board_us"] - states[0]["board_us"]
    if settled_us > SETTLE_MOST_S * 1e6:
        failures.append(f"the arm came to rest only {settled_us / 1e6:.1f} s after the last row")
    rest = states[still[1]:]
    moved = max(max_step(rest[0]["pos"], f["pos"]) for f in rest)
    out = {"moved_ticks": moved, "states": len(states), "settled_after_us": int(settled_us)}
    if latched or any(STATE_NAME.get(f["kernel_state"]) != "setpoint" for f in states):
        failures.append("the board left SETPOINT in a gap that heartbeats covered")
    if any(f["goal"] != states[0]["goal"] for f in states):
        failures.append("the goal changed in the gap")
    if moved > BAR_GAP_TICKS:
        failures.append(f"the arm moved {moved} ticks in the gap")
    return out, failures + hat_bars.rest_failures(states[-1]["goal"], states[-1]["pos"], bars)


# ── the runs ────────────────────────────────────────────────────────────────
def motion_points(motion, arm):
    return arm.leg(GLIDE_TARGET, GLIDE_S) if motion == "glide" else hat_arm.replay_points()


def speeds_of(motion):
    """The peak ticks/s of a motion's joints: of the program's own path, never of what the board made of it."""
    if motion != "glide":
        return hat_bars.peak_speeds(ticks_of(hat_arm.replay_points()))
    home = list(hat_arm.HOME)
    return hat_bars.peak_speeds(ticks_of([(home, 0.0)] + bench_arm.quintic_leg(home, list(GLIDE_TARGET), GLIDE_S)))


def ticks_of(points):
    return [(t, convert.waypoint_ticks(q)) for t, q in convert.subdivide(points)]


LAST, REFUSED, WRONG = "last heartbeat taken at ", "not done: ", "stopped: "


def child(arm, args):
    """The host that gets killed: it starts the motion, says in which cycle the board took its last heartbeat, and never sends another. So it does not
    matter how long after that word it is killed."""
    arm.connect()
    arm.start(motion_points(args.child, arm))
    print("moving", flush=True)
    arm.run(AWAY_AT_S)
    try:
        taken = arm.last_heartbeat_taken()
        why = arm.held_up()               # of its own way there nobody else has heard
        print(f"{REFUSED}{why}" if why else f"{LAST}{taken}", flush=True)
    except hat_arm.Uneven as exc:
        print(f"{REFUSED}{exc}", flush=True)
    except BenchStop as exc:
        print(f"{WRONG}{exc}", flush=True)
    arm.stall(60.0)


def kill_a_child(arm, args, motion):
    """The motion driven by a process of its own, which is killed. The board's time of the cycle that took its last heartbeat."""
    arm.disconnect()
    proc = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--bench", "--port", args.port, "--child",
                             motion], stdout=subprocess.PIPE, text=True)
    watchdog = threading.Timer(30.0, proc.kill)
    watchdog.start()
    try:
        for line in proc.stdout:
            if line.startswith(REFUSED):
                raise hat_arm.Uneven(line[len(REFUSED):].strip())
            if line.startswith(WRONG):
                raise BenchStop(line[len(WRONG):].strip())
            if line.startswith(LAST):
                return int(line[len(LAST):])
    finally:
        proc.kill()
        proc.wait()
        watchdog.cancel()
        proc.stdout.close()
    raise BenchStop("the host that was to be killed never moved the arm")


def unplug(arm, ask):
    """The operator pulls the cable while the arm moves. For ``moment``: the last heartbeat a STATE has shown to have arrived, and when another one,
    written before the pull was noticed, can have arrived at the latest: the STATE after the last one heard never came."""
    since, commands = arm.mark(), arm.last_command
    try:
        arm.run(AWAY_AT_S * 10)
    except OSError:
        pass
    else:
        raise NotDone("the cable was not pulled")
    ask("Plug the cable back in at this computer, into the same USB socket as before, then press Enter ")
    arm.clock.sleep(max(0.0, arm.last_heartbeat + AFTER_S - arm.clock.now()))
    states = arm.named("STATE", since)
    k = max((k for k in range(1, len(states)) if states[k - 1]["last_cmd_id"] != states[k]["last_cmd_id"] > commands), default=None)
    if k is None:
        raise NotDone("the cable was pulled before the arm had moved")
    shown = states[k - 1]["board_us"] + TICK_US, states[k]["board_us"]
    return shown[0], shown[1] if states[k]["last_cmd_id"] == arm.last_mark else states[-1]["board_us"] + 2 * TICK_US


def away_s(way):
    """How long the computer is away in „suspend-0.5" or „again-3"."""
    return AGAIN_S if way.startswith("again") else float(way.split("-")[1])


def one_case(arm, args, case, ask):
    """(summary, failures, rows) of one interrupted motion."""
    motion, way = case.split(":")
    boot_id = arm.hello["boot_id"]
    if way == "kill":
        word = kill_a_child(arm, args, motion)
        arm.clock.sleep(AFTER_S)
        points = None
    else:
        points = motion_points(motion, arm)
        if way == "unplug":
            arm.typed(ask, f"{case}: as soon as the arm moves, pull its USB cable out AT THIS COMPUTER, not at the arm. " +
                        announce.again(tells(case)[0].upper() + tells(case)[1:] + ".", "pull"))
        arm.start(points)
        if way == "unplug":
            word = unplug(arm, ask)
        else:
            arm.run(AWAY_AT_S)
            away, word = away_s(way), None
            if away >= 1.0:
                word = arm.silence(away + 2 * TICK_US / 1e6)      # the stop may fall into the cycle after the second
            else:
                arm.stall(away)
            arm.run(max(AFTER_S - away, 0.1) if away >= 1.0 else points[-1][1] - AWAY_AT_S)
    if way == "unplug":
        arm.plugged_in_again(lambda: None, lambda: ask("The cable once more, into the same USB socket of this computer as before, then press Enter "))
    elif way == "kill":
        arm.connect()
    failures = []
    if arm.hello["boot_id"] != boot_id:
        failures.append(arm.sure("the board restarted"))
    items = arm.ring()
    items = hat_arm.newest_motion(items)
    if not items:
        raise (NotDone if way == "unplug" else BenchStop)("the board's memory (10 s) no longer holds the motion's begin")
    if way == "unplug" and not any(f["latch_mask"] for f in items) and \
            items[-1]["board_us"] > word[1] + T_LINK_US > items[0]["board_us"] + points[-1][1] * 1e6:
        raise NotDone("the cable was pulled too late: the motion had ended a second after it")
    if way.startswith("suspend") and away_s(way) < 1.0:
        summary, found = judge_undisturbed(items, ticks_of(points), arm.bars)
    else:
        summary, found = judge_stop(items, word, speeds_of(motion), arm.bars)
        if way == "unplug":                       # his hand was at the cable: also the motion that must be refused waits for a word
            arm.typed(ask, hat_arm.AFTER_THE_CABLE)
        if summary["stopped"]:
            answer = arm.do("TRAJ", **convert.traj_frames([(0, items[-1]["goal"])])[0])
            if answer != "latched":
                failures.append(f"a new motion was answered {answer} before the latch was cleared")
    return summary, failures + found, hat_arm.state_rows(case, items, arm)


def judge_rows(arm, states, first):
    """A stream's goals against the rows this program sent from ``arm.sent[first]`` on (not under the tracker, whose
    goal is on its way to the row)."""
    if arm.hello["features"] >> G.FEATURES_BIT_TRACKER & 1:
        return {}, []
    going = [f for f in states if STATE_NAME.get(f["kernel_state"]) in ("setpoint", "teleop")]
    return hat_bars.rows_failures(going, [(arm.board_time(at), row) for at, row in arm.sent[first:]], arm.jitter_us)


def setpoint_case(arm):
    """2 s of setpoints, 15 s of heartbeats alone, then a silent host."""
    arm.must("MODE", mode=G.MODE_SETPOINT, reserved=0)
    arm.rows = hat_arm.stream_rows(2.0, arm.clock.now())
    mark, first = arm.mark(), len(arm.sent)
    arm.run(2.0 + 5 * TICK_US / 1e6)       # the last row is a rest frame: its goal is written with the next cycle
    gap = arm.mark()
    arm.run(GAP_S)
    summary, failures = judge_gap(arm.named("STATE", gap), arm.bars)
    numbers, found = judge_rows(arm, arm.named("STATE", mark), first)
    summary.update(numbers)
    failures += found
    if any(name == "setpoint_refused" for name, _f in arm.events(mark)):
        failures.append("the board refused a row")
    word = arm.silence(AFTER_S)
    items = arm.ring()
    stop, found = judge_stop(items, word, [0.0] * hat_arm.N, arm.bars, "setpoint_lost", "hold")
    return {"gap": summary, "loss": stop}, failures + found, hat_arm.state_rows("setpoint", items, arm)


def moves_of(case):
    """(what moves in a case, its paths)."""
    motion, _colon, way = case.partition(":")
    end = {"kill": "the program that drives it is killed", "unplug": "you pull the cable"}.get(way) or (f"this computer stalls for {away_s(way)} s" if way else "")
    end += ", and it must go on to its end" if way.startswith("suspend") and away_s(way) < 1.0 else ", and it must stop by itself"
    if motion == "glide":
        return f"it turns on its base in {GLIDE_S:.0f} s; {end}", [hat_arm.leg_path(hat_arm.HOME, GLIDE_TARGET, GLIDE_S)]
    return (f"every joint swings; {end}" if way else "every joint swings for 2 s, then it holds for 15; at the end this computer falls silent, and nothing moves"), \
        [hat_arm.replay_points()]


def tells(case):
    return hat_arm.case_line(moves_of, case)


def announcement(args):
    return hat_arm.announcement("Again and again it turns on its base or swings every joint, and this computer goes away meanwhile: for a second or more, and the "
                                "arm must stop by itself; for less, and it must go on. Twice you pull the cable.", "b4", moves_of, args.cases)


def run(arm, args, started_at, ask=keyboard.ask, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    if ack["variant"] != G.VARIANT_PROD:
        raise BenchStop("B4 signs off the prod image: flash build/prod first")
    arm.compare_clocks()
    ask = arm.asks(ask)
    arm.stand(ask, announcement(args))

    def one(case):
        if case != "setpoint":
            return one_case(arm, args, case, ask)
        arm.need_steady_link()            # its rows' goals are judged too
        return setpoint_case(arm)

    def between():
        arm.clear_latches()
        arm.glide_home()
        arm.compare_clocks()

    def finish(summary, _rows):
        summary["jitter_us"] = arm.measured_jitter_us
        arm.need_clock(summary, [c for c in args.cases if when(summary, c) is not None])
        summary["failures"] += all_late([n for c in args.cases if (n := when(summary, c)) is not None and not c.endswith("unplug")])

    verdict, _summary = hat_arm.cases_run(
        "B4", script, arm, args, started_at, ask, parameters=parameters(args), cases=args.cases, every_case=CASES, tells=tells, one=one,
        between=between, finish=finish,
        bar={"stop_starts_us": T_LINK_US, "in_cycles_after_the_word": STOP_CYCLES, "all_late_from_stops": ALL_LATE_FROM,
             "a_stop_ticks_s2": spec.A_STOP_TICKS_S2, "after_hold_ticks": BAR_HOLD_TICKS, "gap_ticks": BAR_GAP_TICKS,
             "undisturbed_goal_error_ticks": 0})
    arm.finish_session(ask)
    return verdict


def when(summary, case):
    """How many cycles after the last word the stop of a case began; None: none was judged."""
    numbers = summary["cases"].get(case, {})
    return numbers.get("loss", numbers).get("cycles_after")


def parameters(args):
    return {"cases": list(args.cases), "heartbeat_s": hat_arm.HEARTBEAT_S, "away_at_s": AWAY_AT_S, "glide_s": GLIDE_S}


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    hat_arm.add_arguments(ap)
    ap.add_argument("--cases", type=lambda s: s.split(","), default=list(CASES),
                    help=f"only these (no verdict „pass“ then): {', '.join(CASES)}")
    ap.add_argument("--child", choices=MOTIONS, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if not set(args.cases) <= set(CASES):
        ap.error(f"cases are {', '.join(CASES)}")
    return args


@bench_bus.says_why
def main(argv=None, opener=None):
    args = parse_args(argv)
    bench_bus.require_bench(args)
    if args.child:
        with hat_arm.HatArm(opener or (lambda: hat_link.open_port(args.port))) as arm:
            return child(arm, args)
    return hat_arm.main(run, args, "B4", __file__, parameters(args), opener)


if __name__ == "__main__":
    sys.exit(main())
