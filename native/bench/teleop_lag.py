# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Teleop position lag: how far the follower runs behind the leader (spec B, B02 OMX-LAG; B17 V1-LAG).

For each joint both arms report, the leader's and the follower's positions are resampled to 1 kHz on their
common time span (the header stamps by default: the moment each was measured), their means removed, and the
normalised cross-correlation evaluated for every lag from 0 to 500 ms; the peak, refined by a parabola through
its neighbours, is the lag. A joint that moved less than 0.5 rad peak to peak is reported and left out. Per
joint: the lag over the whole run (the median over the runs) and, over 10 s windows every 5 s, the median and
the p95 of the window lags; over all joints: the median of the per-joint lags (B17's bar compares the V1's
with the OMX's) and the p95 of every window lag. No bar for OMX-LAG: it is the baseline.

    python native/bench/teleop_lag.py run1 run2 run3 --arm-serial OMX-01 --pc-model "…"

The run folders are ``omx/record_teleop_pair.py``'s (``leader.csv.gz``, ``follower.csv.gz``, ``meta.json``);
they become the record's raw files. numpy is needed (``pip install numpy``), as in the server image.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import bench_bus, record  # noqa: E402

RATE_HZ = 1000
MAX_LAG_S = 0.5
MIN_PEAK_TO_PEAK_RAD = 0.5
WINDOW_S = 10.0
STEP_S = 5.0
CLOCK_COLUMNS = {"stamp": "stamp_ns", "arrival": "t_arrival_ns"}


def _resampled(t_l, x_l, t_f, x_f, start, end, rate_hz):
    grid = np.arange(start, end, 1.0 / rate_hz)
    return np.interp(grid, t_l, x_l), np.interp(grid, t_f, x_f)


def lag_ms(t_l, x_l, t_f, x_f, start=None, end=None, rate_hz=RATE_HZ, max_lag_s=MAX_LAG_S):
    """The follower's lag behind the leader in ms (0 … ``max_lag_s``), or None (no overlap, no motion, a peak
    on the search range's edge)."""
    start = max(t_l[0], t_f[0]) if start is None else start
    end = min(t_l[-1], t_f[-1]) if end is None else end
    max_lag = int(round(max_lag_s * rate_hz))
    if end - start <= 2 * max_lag_s:
        return None
    a, b = _resampled(t_l, x_l, t_f, x_f, start, end, rate_hz)
    a, b = a - a.mean(), b - b.mean()
    n = len(a)
    r = np.empty(max_lag + 1)
    for lag in range(max_lag + 1):
        x, y = a[:n - lag], b[lag:]
        den = np.sqrt(np.dot(x, x) * np.dot(y, y))
        r[lag] = np.dot(x, y) / den if den > 0 else 0.0
    k = int(np.argmax(r))
    if k == 0 or k == max_lag:
        return None
    left, mid, right = r[k - 1], r[k], r[k + 1]
    curve = left - 2 * mid + right
    offset = 0.5 * (left - right) / curve if curve != 0 else 0.0
    return (k + offset) * 1000.0 / rate_hz


def window_lags(t_l, x_l, t_f, x_f, window_s=WINDOW_S, step_s=STEP_S):
    start, end = max(t_l[0], t_f[0]), min(t_l[-1], t_f[-1])
    out = []
    t = start
    while t + window_s <= end:
        lag = lag_ms(t_l, x_l, t_f, x_f, t, t + window_s)
        if lag is not None:
            out.append(lag)
        t += step_s
    return out


def analyse(runs):
    """``runs``: ``[(leader {name: (t_s, x)}, follower {name: (t_s, x)})]`` → the summary."""
    per_joint = {}
    every_window = []
    for leader, follower in runs:
        for name in [n for n in follower if n in leader]:
            t_l, x_l = leader[name]
            t_f, x_f = follower[name]
            entry = per_joint.setdefault(name, {"runs": [], "windows": [], "peak_to_peak_rad": []})
            p2p = float(np.ptp(x_l)) if len(x_l) else 0.0
            entry["peak_to_peak_rad"].append(round(p2p, 3))
            if p2p < MIN_PEAK_TO_PEAK_RAD:
                entry["runs"].append(None)
                continue
            entry["runs"].append(lag_ms(t_l, x_l, t_f, x_f))
            windows = window_lags(t_l, x_l, t_f, x_f)
            entry["windows"] += windows
            every_window += windows
    joints = {}
    for name, entry in per_joint.items():
        lags = [v for v in entry["runs"] if v is not None]
        windows = entry["windows"]
        joints[name] = {"lag_ms": None if not lags else round(float(np.median(lags)), 2),
                        "run_lags_ms": [None if v is None else round(v, 2) for v in entry["runs"]],
                        "window_median_ms": None if not windows else round(float(np.median(windows)), 2),
                        "window_p95_ms": None if not windows else round(float(np.percentile(windows, 95)), 2),
                        "peak_to_peak_rad": entry["peak_to_peak_rad"],
                        "judged": bool(lags)}
    judged = [j["lag_ms"] for j in joints.values() if j["lag_ms"] is not None]
    return {"joints": joints,
            "median_over_joints_ms": None if not judged else round(float(np.median(judged)), 2),
            "p95_over_windows_ms": None if not every_window else round(float(np.percentile(every_window, 95)), 2),
            "windows": len(every_window)}


def load_table(data, clock):
    """A recorder's CSV (bytes of a .csv.gz) → ``{name: (t_s, x)}`` on ``clock``'s column."""
    rows = list(csv.reader(io.StringIO(gzip.decompress(data).decode("utf-8"))))
    if not rows:
        return {}
    head = rows[0]
    column = head.index(CLOCK_COLUMNS[clock])
    names = head[2:]
    body = [r for r in rows[1:] if r]
    t = np.array([int(r[column]) for r in body], dtype=np.float64) / 1e9
    order = np.argsort(t, kind="stable")
    return {name: (t[order], np.array([float(r[2 + i]) for r in body])[order]) for i, name in enumerate(names)}


@bench_bus.says_why
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+", help="the recorder's run folders")
    ap.add_argument("--gate", choices=("OMX-LAG", "V1-LAG"), default="OMX-LAG")
    ap.add_argument("--clock", choices=sorted(CLOCK_COLUMNS), default="stamp")
    record.add_rig_arguments(ap)
    args = ap.parse_args(argv)
    started_at = record.utc_now()
    runs, blobs, metas = [], {}, []
    for k, folder in enumerate(args.runs, 1):
        tables = {}
        for name in ("leader", "follower"):
            with open(os.path.join(folder, f"{name}.csv.gz"), "rb") as fh:
                data = fh.read()
            blobs[f"run{k}_{name}.csv.gz"] = data
            tables[name] = load_table(data, args.clock)
        with open(os.path.join(folder, "meta.json"), encoding="utf-8") as fh:
            metas.append(json.load(fh))
        runs.append((tables["leader"], tables["follower"]))
    summary = analyse(runs)
    summary["meta"] = metas
    folder = record.write_record(
        args.gate, __file__, started_at=started_at, rig=record.rig(args), firmware=None,
        parameters={"clock": args.clock, "rate_hz": RATE_HZ, "max_lag_s": MAX_LAG_S, "window_s": WINDOW_S,
                    "step_s": STEP_S, "min_peak_to_peak_rad": MIN_PEAK_TO_PEAK_RAD, "runs": len(runs)},
        summary=summary, proposed_bar={}, verdict="no_bar", raw_blobs=blobs, notes=args.notes,
        records_dir=args.records_dir)
    for name, j in summary["joints"].items():
        print(f"{name}: {j['lag_ms']} ms (windows median {j['window_median_ms']}, p95 {j['window_p95_ms']})")
    print(f"median over joints {summary['median_over_joints_ms']} ms\nrecord: {folder}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
