# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X12: how quiet the leader is, and how evenly this computer relays it (spec B, B17; appendix proofs §2.1; OD-E4).

WAITS FOR THE LEADER ARM. On the slowest laptop, this window minimised, once for each of the arm link's two clocks:

    python native/bench/x12_leader_noise.py --bench --relay-tick timer --arm-serial V1-0001
    python native/bench/x12_leader_noise.py --bench --relay-tick state --arm-serial V1-0001

Three parts: the leader lies on the table for a minute, a hand holds it still for half a minute, and ten minutes of slow
teleoperation that never quite stops. It writes down the leader's noise at rest and in the hand (ticks; one tick or less is owner
MD6's condition for the tracker), the speed a PREPARE reads from a still leader (the bar and the wait of the app's sync glide are set
from it), the relay's period, how many of the board's cycles got no new row or two, and how late the leader's answers come on this
computer (``answers``): every reading of the fourteen minutes is a question to all six servos.

**How the board's side is known.** While the leader moves, every reading is another set of six goals. The goal the board reports for a
cycle therefore says which row it used, and the step from one cycle to the next says whether none, one or two rows came. Cycles
in which the leader stood still say nothing and are not counted.

Bar, for the clock that ships: 99 in 100 periods within 2 ms of 10, and at most one cycle in a thousand with none or two. Both
pass: the timer stays. Neither: the one with fewer such cycles, and the owner is told (``decisions/O8.json``).
"""

from __future__ import annotations

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import bench_bus, hat_link, keyboard, pair, record  # noqa: E402
from lib.hat_arm import N  # noqa: E402

GATE = "X12"
REST_S, HAND_S, MOVE_S = 60.0, 30.0, 600.0
PREPARES = 10
PERIOD_US = 10_000
BAR_PERIOD_ERROR_US = 2_000
BAR_UNEVEN_SHARE = 0.001
SURE_CYCLES = 10_000                 # fewer than so many cycles that say something: no verdict
NEAR_ROWS = 4                        # how far from the row the clocks suggest the matching one is looked for


def share(values, q):
    """The value ``q`` of 1 of them do not exceed."""
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))]


def noise(leaders):
    """Per joint the readings' standard deviation about their slow drift (ticks) and the largest step between two readings."""
    out = {"sigma_ticks": [], "largest_step_ticks": []}
    for j in range(N):
        x = [s.leader_tick[j] for s in leaders]
        wide = 25                         # a quarter of a second: what is slower is the hand's drift
        flat = [v - sum(x[max(0, i - wide):i + wide + 1]) / len(x[max(0, i - wide):i + wide + 1]) for i, v in enumerate(x)]
        out["sigma_ticks"].append(round(math.sqrt(sum(v * v for v in flat) / len(flat)), 2))
        out["largest_step_ticks"].append(max((abs(b - a) for a, b in zip(x, x[1:])), default=0))
    return out


def slope_jitter(leaders):
    """The largest slope (ticks/s) the relay would send for a leader that rests, by how much of the old value it keeps: today's
    half, and three quarters."""
    from edubotics_armlink import teleop  # noqa: PLC0415 - lib.pair puts it on the path
    out = {}
    for weight in (teleop.VFF_EMA, 0.75):
        ema = teleop.SlopeEma(weight)
        found = [max(map(abs, ema.update(pair.goal_of(s), s.request_mono_ns))) for s in leaders]
        out[str(weight)] = round(max(found, default=0.0), 1)
    return out


def answers(leaders, prepares_s):
    """What the arm link's patience with a leader rests on (``leader_bus.ANSWER_LATE_S``, ``CHECK_PATIENCE_S``). It waits 20 ms for an
    answer anyway; what lies beyond is late, for one answer and for all that come within the 2 s the app waits for a whole check
    (``prepares_s``: how long the checks of this run took). An answer that got lost and one that came even later look the same."""
    from edubotics_armlink import client, leader_bus  # noqa: PLC0415 - lib.pair puts it on the path
    in_time, seen = leader_bus.REPLY_TIMEOUT_S * 1000, pair.whole(leaders)
    took = [(s.arrival_mono_ns - s.request_mono_ns) / 1e6 for s in seen]
    late = [(s.request_mono_ns / 1e9, ms - in_time) for s, ms in zip(seen, took) if ms > in_time]
    within, worst, first = 0.0, 0.0, 0
    for at, ms in late:
        within += ms
        while at - late[first][0] > client.REQUEST_TIMEOUT_S:
            within, first = within - late[first][1], first + 1
        worst = max(worst, within)
    return {"readings": len(leaders), "with_a_servo_missing": len(leaders) - len(seen), "longest_ms": round(max(took), 2) if took else None,
            "later_than_20_ms": len(late), "later_than_100_ms": sum(ms > 100.0 for ms in took), "late_within_2_s_ms": round(worst, 2),
            "prepare_longest_s": round(max(prepares_s), 3) if prepares_s else None}


def periods(leaders):
    """The relay's periods (µs) between two readings, missed reads left out."""
    return [(b.arrival_mono_ns - a.arrival_mono_ns) / 1000.0 for a, b in zip(leaders, leaders[1:]) if b.seq - a.seq == 1]


def rows_used(leaders, followers):
    """Which reading each of the board's cycles used: [(cycle, index or None)]. The clocks say about where; the goals decide, and a goal
    that several readings share decides nothing."""
    offset = pair.board_offset_ns(followers)
    goals = [pair.goal_of(s) for s in leaders]
    out, k = [], 0
    for f in followers:
        now = f.board_us * 1000 + offset
        while k + 1 < len(leaders) and leaders[k + 1].arrival_mono_ns <= now:
            k += 1
        near = [i for i in range(max(0, k - NEAR_ROWS), min(len(goals), k + NEAR_ROWS + 1)) if goals[i] == tuple(f.goal_tick)]
        out.append((f.cycle, near[0] if len(near) == 1 else None))
    return out


def uneven(used):
    """(cycles that say something, those with no new row, those with two or more)."""
    sure = none = many = 0
    for (ca, a), (cb, b) in zip(used, used[1:]):
        if a is None or b is None or cb - ca != 1:
            continue
        sure += 1
        none += b == a
        many += b - a >= 2
    return sure, none, many


def judge(leaders, followers):
    """The moving part: ({numbers}, [failures], why it cannot be said)."""
    found = periods(leaders)
    if len(found) < 100:
        return {}, [], "too few readings of the leader"
    errors = [abs(p - PERIOD_US) for p in found]
    sure, none, many = uneven(rows_used(leaders, followers))
    out = {"periods": len(found), "period_error_p99_us": round(share(errors, 0.99)), "p99_9_gap_us": round(share(found, 0.999)),
           "p99_9_late_us": round(max(0.0, share([p - PERIOD_US for p in found], 0.999))), "longest_gap_us": round(max(found)),
           "cycles_that_say": sure, "cycles_without_a_new_row": none, "cycles_with_two": many,
           "uneven_share": None if not sure else round((none + many) / sure, 5)}
    if sure < SURE_CYCLES:
        return out, [], f"only {sure} cycles in which the leader moved: move it all the time"
    failures = []
    if out["period_error_p99_us"] > BAR_PERIOD_ERROR_US:
        failures.append(f"one period in a hundred is {out['period_error_p99_us'] / 1000:.1f} ms off, 2 is the most")
    if out["uneven_share"] > BAR_UNEVEN_SHARE:
        failures.append(f"{100 * out['uneven_share']:.2f} % of the cycles got no new row or two, 0.1 is the most")
    return out, failures, None


def announcement(_args):
    return pair.announcement("It stands while you lay the leader down and then hold it still. After a question of its own it follows the leader for ten minutes, as slowly as you "
                             "move it.")


def run(link, args, started_at, ask=keyboard.ask, script=__file__):
    keyboard.go(ask, announcement(args).question())
    link.energise()
    summary, tables, ended, why = {"relay_tick": args.relay_tick}, {}, None, "not measured"
    failures, read, prepares_s = [], [], []
    try:
        for part, seconds, words in (("rest", args.rest_s, "Lay the leader on the table and let go of it"),
                                     ("hand", args.hand_s, "Hold the leader still in your hand, a little above the table")):
            ask(pair.UNDER_POWER + f"{words}. Press Enter; keep it so for {seconds:.0f} seconds ")
            speeds = []
            for _ in range(PREPARES):
                asked = link.clock.now()
                prepared = link.client.teleop_prepare()
                prepares_s.append(link.clock.now() - asked)
                link.must("the leader", prepared.result)
                speeds.append(max(prepared.leader_speed_rad_s))
            link.forget()
            link.wait(seconds)
            read += link.leaders
            quiet = pair.whole(link.leaders)
            summary[part] = dict(noise(quiet), readings=len(quiet), slope_jitter_ticks_s=slope_jitter(quiet), prepare_speed_rad_s=[round(v, 4) for v in speeds])
            tables[part] = (["t_mono_ns", *(f"tick_id1{i}" for i in range(1, 7))], [[s.arrival_mono_ns, *s.leader_tick] for s in quiet])
        keyboard.go(ask, pair.UNDER_POWER + pair.FOLLOW)
        link.teleop()
        link.say(pair.GO + f"move the leader slowly for {args.move_s / 60:.0f} minutes and never quite stop")
        link.forget()
        begin = link.clock.now()
        while link.clock.now() - begin < args.move_s and link.still_on() is None:
            link.wait(min(30.0, args.move_s - (link.clock.now() - begin)))
            link.say(f"  {(link.clock.now() - begin) / 60:.1f} min")
        if link.still_on() is not None:
            failures.append(link.still_on())
        read += link.leaders
        summary["relay"], found, why = judge(link.leaders, link.followers)
        failures += found
        tables["relay"] = (["t_mono_ns", "seq"], [[s.arrival_mono_ns, s.seq] for s in link.leaders])
        summary["quiet_enough_for_the_tracker"] = max(summary["rest"]["sigma_ticks"] + summary["hand"]["sigma_ticks"]) <= 1.0
        still = max(summary["rest"]["prepare_speed_rad_s"] + summary["hand"]["prepare_speed_rad_s"])
        summary["leader_still_rad_s_proposed"] = round(max(0.02, 2 * still), 3)
    except (KeyboardInterrupt, EOFError, pair.BenchStop) as exc:
        ended = exc
        if isinstance(exc, pair.BenchStop):
            failures.append(str(exc))
    summary["answers"] = answers(read, prepares_s)            # also of a run that ended early: a computer too slow for the leader ends it
    tables["answers"] = (["asked_mono_ns", "took_us", "ok_mask"], [[s.request_mono_ns, (s.arrival_mono_ns - s.request_mono_ns) // 1000, s.ok_mask] for s in read])
    summary.update(failures=failures, cannot_say=why, ended_by=None if ended is None else type(ended).__name__)
    verdict = "fail" if failures else "no_bar" if ended is not None or why else "pass"
    folder = record.write_record(
        GATE, script, started_at=started_at, rig=record.rig(args, board="hat_a"), firmware=None,
        parameters={"relay_tick": args.relay_tick, "rest_s": args.rest_s, "hand_s": args.hand_s, "move_s": args.move_s, "port": args.port},
        summary=summary, proposed_bar={"period_error_p99_us": BAR_PERIOD_ERROR_US, "uneven_share": BAR_UNEVEN_SHARE}, verdict=verdict,
        raw_tables=tables, notes=args.notes, records_dir=args.records_dir)
    link.say(f"{GATE} ({args.relay_tick}): {summary.get('relay')}\nthe leader's answers: {summary['answers']}\n{verdict}" +
             "".join(f"\n  - {f}" for f in failures) +
             (f"\n  cannot say: {why}" if why else "") + f"\nrecord: {folder}")
    if ended is not None:
        raise ended
    link.end(ask)
    return verdict


def which_clock(timer, state):
    """(the relay clock that ships, why) from the two runs' relay numbers and verdicts: ``(numbers, passed)`` each."""
    if timer[1]:
        return "timer", "the timer passes" + (", as the board's clock does" if state[1] else "")
    if state[1]:
        return "state", "only the board's clock passes"
    better = "timer" if timer[0]["uneven_share"] <= state[0]["uneven_share"] else "state"
    return better, "NEITHER passes: this one has fewer uneven cycles; tell the owner"


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    pair.add_arguments(ap)
    ap.add_argument("--relay-tick", choices=("timer", "state"), required=True)
    ap.add_argument("--rest-s", type=float, default=REST_S)
    ap.add_argument("--hand-s", type=float, default=HAND_S)
    ap.add_argument("--move-s", type=float, default=MOVE_S)
    return ap.parse_args(argv)


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    bench_bus.require_bench(args)
    started_at = hat_link.utc_now()
    record.preflight(GATE, __file__, started_at=started_at, rig=record.rig(args, board="hat_a"), parameters={}, notes=args.notes,
                     records_dir=args.records_dir)
    try:
        verdict = pair.session(args, lambda link: run(link, args, started_at), relay_tick=args.relay_tick)
    except (pair.BenchStop, OSError) as exc:
        print(f"STOPPED: {exc}")
        return 2
    return 1 if verdict == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
