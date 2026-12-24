# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X3: does the arm do the same when a model repeats what a student did (spec B, B17; appendix proofs §2.1; owner MD8, MD11).

WAITS FOR THE LEADER ARM. Ten episodes of twenty seconds are teleoperated and recorded as the app records them (the leader's reading,
30 rows a second). Then each is played back the way Cloud-Inferenz would send it: through the product's own schedule
(``inference/cloud_schedule.py``), in chunks of 50 rows that arrive a quarter of a second after they were asked for, each row with its
successor's slope. The follower's way in both runs is compared joint by joint after its own lag is taken out.

Bars: at most 5 mrad rms apart, and lags at most 10 ms apart. The episodes also give the speeds, accelerations and jerks of this
arm's teleoperation, 99.9 in 100 of them: the tracker's limits and SETPOINT's speed limit are drawn from them (times 1.25).

    python native/bench/x3_replay_parity.py --bench --arm-serial V1-0001
"""

from __future__ import annotations

import argparse
import functools
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import announce, bench_bus, hat_link, keyboard, pair, record  # noqa: E402
from lib.hat_arm import N, spec  # noqa: E402

GATE = "X3"
EPISODES, EPISODE_S, FPS = 10, 20.0, 30
CHUNK_ROWS, ROUND_TRIP_S = 50, 0.25
BAR_RMS_MRAD, BAR_LAG_MS = 5.0, 10.0
MOST_LAG_S = 0.4
SMOOTH_S = 5.0                       # the envelope is read in pieces of this length


def schedule_module():
    import reference_paths  # noqa: PLC0415 - native/protocol, which lib puts on sys.path
    parent = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    from physical_ai_server.inference import cloud_schedule  # noqa: PLC0415 - numpy only
    return cloud_schedule


# ── what is compared (pure) ─────────────────────────────────────────────────
def rows_of(leaders, begin_ns, seconds, fps=FPS):
    """The actions a recording would hold: the newest whole reading at every frame."""
    whole = [s for s in leaders if s.ok_mask == (1 << N) - 1]
    out, k = [], 0
    for i in range(int(seconds * fps)):
        t = begin_ns + i * 1e9 / fps
        while k + 1 < len(whole) and whole[k + 1].arrival_mono_ns <= t:
            k += 1
        out.append(list(whole[k].action_rad))
    return out


def way_of(followers, begin_ns, seconds):
    """The follower's positions on a 100 Hz grid from ``begin_ns`` on: a list of N series."""
    import numpy as np  # noqa: PLC0415
    offset = pair.board_offset_ns(followers)
    t = np.array([(f.board_us * 1000 + offset - begin_ns) / 1e9 for f in followers])
    grid = np.arange(0.0, seconds, 0.01)
    return [np.interp(grid, t, np.array([f.q_rad[j] for f in followers])) for j in range(N)]


def lag_behind(rows, way, fps=FPS):
    """(lag in ms, rms in rad there) of a follower's series behind the rows it was given, by the least distance."""
    import numpy as np  # noqa: PLC0415
    grid = np.arange(len(way)) * 0.01
    best = (None, math.inf)
    for lag in np.arange(0.0, MOST_LAG_S, 0.001):
        inside = (grid >= 0.5) & (grid <= grid[-1] - MOST_LAG_S)
        asked = np.interp(grid[inside], np.arange(len(rows)) / fps, rows)
        there = np.interp(grid[inside] + lag, grid, way)
        rms = float(np.sqrt(np.mean((there - asked) ** 2)))
        if rms < best[1]:
            best = (float(lag) * 1000, rms)
    return best


def compare(rows, taught, played):
    """One episode, joint by joint: how far the two ways lie apart (mrad rms, each moved back by its own lag) and by how much their lags
    differ (ms). A joint that hardly moved has no lag."""
    import numpy as np  # noqa: PLC0415
    out = {"apart_mrad": [], "lag_teleop_ms": [], "lag_replay_ms": []}
    grid = np.arange(len(taught[0])) * 0.01
    inside = (grid >= 0.5) & (grid <= grid[-1] - MOST_LAG_S)
    for j in range(N):
        asked = np.array([r[j] for r in rows])
        moved = float(np.ptp(asked)) > 0.1
        lags = [lag_behind(asked, way[j])[0] if moved else None for way in (taught, played)]
        a, b = (np.interp(grid[inside] + (lag or 0.0) / 1000, grid, way[j]) for lag, way in zip(lags, (taught, played)))
        out["apart_mrad"].append(round(1000 * float(np.sqrt(np.mean((a - b) ** 2))), 2))
        out["lag_teleop_ms"].append(lags[0])
        out["lag_replay_ms"].append(lags[1])
    return out


def judge(episodes):
    """Over all episodes, per joint the median: ({numbers}, [failures])."""
    def middle(values):
        values = sorted(v for v in values if v is not None)
        return values[len(values) // 2] if values else None
    apart = [middle([e["apart_mrad"][j] for e in episodes]) for j in range(N)]
    lags = [[middle([e[key][j] for e in episodes]) for j in range(N)] for key in ("lag_teleop_ms", "lag_replay_ms")]
    differ = [None if None in pair_ else round(pair_[1] - pair_[0], 1) for pair_ in zip(*lags)]
    failures = [f"joint {j + 1}: replay and teleoperation lie {v} mrad apart, {BAR_RMS_MRAD:.0f} is the most" for j, v in enumerate(apart)
                if v > BAR_RMS_MRAD]
    failures += [f"joint {j + 1}: the replay's lag is {d:+} ms beside teleoperation's, {BAR_LAG_MS:.0f} is the most" for j, d in enumerate(differ)
                 if d is not None and abs(d) > BAR_LAG_MS]
    return {"apart_mrad": apart, "lag_teleop_ms": lags[0], "lag_replay_ms": lags[1], "lag_difference_ms": differ}, failures


@functools.lru_cache(maxsize=1)
def _roughness(n):
    """(the eigenvalues, the eigenvectors) of the second difference's square over ``n`` readings."""
    import numpy as np  # noqa: PLC0415
    d = np.diff(np.eye(n), 2, axis=0)
    return np.linalg.eigh(d.T @ d)


def smooth(x):
    """The smoothest series near ``x``: least squares with the second difference held down, how strongly by generalised
    cross-validation (what a smoothing spline does, on the readings' own grid)."""
    import numpy as np  # noqa: PLC0415
    n = len(x)
    values, vectors = _roughness(n)
    turned = vectors.T @ x
    best = (math.inf, None)
    for power in np.arange(-2.0, 7.0, 0.25):
        keep = 1.0 / (1.0 + 10.0 ** power * np.maximum(values, 0.0))
        left = (1.0 - keep) * turned
        score = n * float(left @ left) / max(1e-9, n - float(keep.sum())) ** 2
        if score < best[0]:
            best = (score, keep)
    return vectors @ (best[1] * turned)


def envelope(leader_series):
    """99.9 in 100 of the speeds (ticks/s), accelerations and jerks of the teleoperated joints, the last two in the tracker's units
    (1/256 tick a cycle², a cycle³): ``leader_series`` [(N series at 100 Hz, rad)] one an episode."""
    import numpy as np  # noqa: PLC0415
    seen = [[[], [], []] for _ in range(N)]
    piece = int(SMOOTH_S * 100)
    for series in leader_series:
        for j in range(N):
            x = np.asarray(series[j]) / spec.RAD_PER_TICK
            for begin in range(0, len(x) - piece + 1, piece):
                way = smooth(x[begin:begin + piece])
                for order in (1, 2, 3):          # the ends of a piece are the smoother's, not the hand's
                    seen[j][order - 1].append(np.abs(np.diff(way, order))[10:-10])
    top = [[float(np.percentile(np.concatenate(one), 99.9)) if one else 0.0 for one in joint] for joint in seen]
    return {"speed_ticks_s": [round(t[0] * 100, 1) for t in top], "speed_q8": [round(t[0] * 256, 1) for t in top],
            "acceleration_q8": [round(t[1] * 256, 2) for t in top], "jerk_q8": [round(t[2] * 256, 2) for t in top]}


# ── the replay ──────────────────────────────────────────────────────────────
def cloud_rows(rows, now, cloud):
    """What Cloud-Inferenz would publish for a policy that knows ``rows``: ``tick(now)`` → (row, its successor or None) or None while
    the arm holds. ``now``: when it begins."""
    import numpy as np  # noqa: PLC0415
    plan = cloud.Schedule(cloud.Limits(**{**cloud.DEFAULTS, "actions_per_chunk": CHUNK_ROWS}), CHUNK_ROWS, N, now)
    known, waiting = np.asarray(rows, np.float32), []

    def tick(at):
        ready = [(t.seq, t.obs_e, chunk) for t, chunk, due in waiting if due <= at]
        waiting[:] = [w for w in waiting if w[2] > at]
        step = plan.step(at, ready, True)
        if step.ticket is not None:
            index = np.minimum(np.arange(step.ticket.obs_e, step.ticket.obs_e + CHUNK_ROWS), len(known) - 1)
            waiting.append((step.ticket, known[index], at + ROUND_TRIP_S))
        return None if step.action is None else (step.action, plan.next_row())
    return tick, plan


def play(link, rows, cloud):
    """The rows through the schedule to the arm; when the first of them went out (this computer's clock, ns)."""
    link.glide(rows[0])
    link.must("the mode", link.client.mode("setpoint"))
    link.forget()
    tick, plan = cloud_rows(rows, link.clock.now(), cloud)
    begin, due = None, link.clock.now()
    while plan.e < len(rows):
        got = tick(link.clock.now())
        if got is not None:
            here, after = got
            slope = None if after is None else [(float(b) - float(a)) * FPS for a, b in zip(here, after)]
            link.client.setpoint([float(q) for q in here], slope, 0 if slope is None else 1.0 / FPS)
            begin = begin if begin is not None else link.now_ns()
        due += 1.0 / FPS
        link.wait(max(0.0, due - link.clock.now()))
    link.wait(0.6)
    link.must("the mode", link.client.mode("hold"))
    return begin, plan.facts(link.clock.now())


def announcement(_args):
    return pair.announcement("It follows the leader ten times, each after a question of its own. At the end it repeats all of that alone, as fast as you moved.")


def run(link, args, started_at, ask=keyboard.ask, script=__file__):
    cloud = schedule_module()
    keyboard.go(ask, announcement(args).question())
    link.energise()
    taught, ended, failures = [], None, []
    episodes, facts = [], []
    try:
        for k in range(args.episodes):
            keyboard.go(ask, pair.UNDER_POWER + f"Episode {k + 1} of {args.episodes}. {pair.FOLLOW}")
            link.teleop()
            link.say(pair.GO + f"do something with the leader for {args.episode_s:.0f} seconds, as a student would")
            link.forget()
            begin = link.now_ns()
            link.wait(args.episode_s + 0.2)
            if link.still_on() is not None:
                raise pair.BenchStop(link.still_on())
            taught.append((rows_of(link.leaders, begin, args.episode_s), way_of(link.followers, begin, args.episode_s), leader_way(link.leaders)))
            link.client.teleop_off()
            link.wait(0.3)
        keyboard.go(ask, pair.UNDER_POWER + "Let go of the leader. " + announce.again(
            f"It repeats the {len(taught)} episodes by itself, as fast as you moved, for {len(taught) * args.episode_s / 60:.0f} minutes.", "repeat"))
        for k, (rows, way, _leader) in enumerate(taught):
            begin, said = play(link, rows, cloud)
            facts.append(said)
            episodes.append(compare(rows, way, way_of(link.followers, begin, args.episode_s)))
            link.say(f"  episode {k + 1}: {episodes[-1]['apart_mrad']} mrad apart")
    except (KeyboardInterrupt, EOFError, pair.BenchStop) as exc:
        ended = exc
        if isinstance(exc, pair.BenchStop):
            failures.append(str(exc))
    summary = {"episodes": episodes, "schedule": facts}
    if taught:
        summary["envelope"] = envelope([leader for _r, _w, leader in taught])
    if episodes:
        numbers, found = judge(episodes)
        summary.update(numbers)
        failures += found
    summary.update(failures=failures, ended_by=None if ended is None else type(ended).__name__)
    verdict = "fail" if failures else "pass" if len(episodes) == args.episodes else "no_bar"
    folder = record.write_record(
        GATE, script, started_at=started_at, rig=record.rig(args, board="hat_a"), firmware=None,
        parameters={"episodes": args.episodes, "episode_s": args.episode_s, "fps": FPS, "round_trip_s": ROUND_TRIP_S, "chunk_rows": CHUNK_ROWS,
                    "port": args.port}, summary=summary,
        proposed_bar={"apart_mrad": BAR_RMS_MRAD, "lag_difference_ms": BAR_LAG_MS}, verdict=verdict,
        raw_tables={"actions": (["episode", "row", *(f"rad_{i}" for i in range(1, 7))],
                                [[k, i, *(round(q, 5) for q in row)] for k, (rows, _w, _l) in enumerate(taught, 1) for i, row in enumerate(rows)])},
        notes=args.notes, records_dir=args.records_dir)
    link.say(f"{GATE}: {verdict}" + "".join(f"\n  - {f}" for f in failures) + f"\nrecord: {folder}")
    if ended is not None:
        raise ended
    link.end(ask)
    return verdict


def leader_way(leaders):
    """The leader's readings of an episode on an even 100 Hz grid: N series."""
    import numpy as np  # noqa: PLC0415
    whole = [s for s in leaders if s.ok_mask == (1 << N) - 1]
    t = np.array([(s.request_mono_ns + s.arrival_mono_ns) / 2e9 for s in whole])
    grid = np.arange(t[0], t[-1], 0.01)
    return [np.interp(grid, t, np.array([s.action_rad[j] for s in whole])) for j in range(N)]


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    pair.add_arguments(ap)
    ap.add_argument("--episodes", type=int, default=EPISODES)
    ap.add_argument("--episode-s", type=float, default=EPISODE_S)
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    bench_bus.require_bench(args)
    started_at = hat_link.utc_now()
    record.preflight(GATE, __file__, started_at=started_at, rig=record.rig(args, board="hat_a"), parameters={}, notes=args.notes,
                     records_dir=args.records_dir)
    try:
        verdict = pair.session(args, lambda link: run(link, args, started_at))
    except (pair.BenchStop, OSError, KeyboardInterrupt, EOFError) as exc:
        print(f"STOPPED: {exc or type(exc).__name__}")
        return 2
    return 1 if verdict == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
