# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Writes X7's synthetic recordings from the smooth-motion research's simulation (spec B, B02 acceptance 7; a
developer's tool, run by hand, never by a test).

The research (``docs/specs/2026-12-02-smooth-motion/sim/program_path2.py``) executed every program leg next to
the camera tower through a servo model of today's driver (``executor 'today'``, planner ``vc``, the nominal
servo) and measured ``d_min`` and ``sweep`` on the executed path. This tool chains the research's sixteen legs
into one program — with the connecting legs a real program takes between them (back to the observation pose,
back to HOME) and the claw changes between them — at tempo 1 and at tempo 2, and writes each as the recording
``x7_record.py`` would make of it:

- ``rail.csv.gz``: every leg's ``build_segment`` points as the server publishes them (30-point chunks, each
  re-based to its own start, arriving when the previous one ended), a hold at HOME first, a 0.5 s claw message
  between legs where the claw changes;
- ``joint_states.csv.gz``: the research's executed path (its 1 ms trace) sampled every 20 ms, the driver's
  50 Hz, with header stamps; at rest between legs;
- ``meta.json``, and beside the two recordings ``expected.json``: every leg's endpoints and, computed by the
  research's own functions on the research's own trace, its ``d_min``, ``sweep`` and commanded margins.

``test_native_bench_x7.py`` holds ``x7_analyze.py`` to ``expected.json`` (within 0.2 mm). The research ranks its
hovers by the guard's margin; the X7 program (``x7_legs.json``) fixed the eight it chose, so a regeneration keeps the
hovers the committed ``expected.json`` names (:func:`_pinned_hovers`, 2.41.14: the tower's re-derived residuals rank
others first) and re-derives every value with today's guard and contract. Regenerate only when the research, the
guard or the contract changes:

    python -I -W ignore native/bench/x7/make_x7_fixture.py        # numpy, scipy, pyarrow (the research's)
    python -I -W ignore native/bench/x7/make_x7_fixture.py --check
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import os
import sys

_X7 = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_X7, "..", "..", ".."))
RESEARCH = os.path.join(_REPO, "docs", "specs", "2026-12-02-smooth-motion", "sim")
FIXTURE = os.path.join(_X7, "fixtures", "research_today_vc")
EPOCH_NS = 1_765_000_000_000_000_000
GAP_S = 1.0
CLAW_MOVE_S = 0.5
SAMPLE_MS = 20
CHUNK_POINTS = 30
TEMPOS = (1.0, 2.0)
EXECUTOR, PLANNER, SERVO = "today", "vc", "nominal"
NAMES = ("joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint")
OPEN, HOLDING, CLOSED = 0.90, 0.20, 0.05


def _research():
    if not os.path.isdir(RESEARCH):
        raise SystemExit(f"the research's simulation is not here: {RESEARCH}")
    sys.path.insert(0, RESEARCH)
    import pipelines2 as P2  # noqa: PLC0415
    import program_path2 as PP  # noqa: PLC0415
    import run_compare as R  # noqa: PLC0415
    return PP, P2, R


def _pinned_hovers():
    """The research hover legs the committed ``expected.json`` names (tempo 1, in order): the X7 program's."""
    path = os.path.join(FIXTURE, "expected.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        legs = json.load(fh)["legs"]
    return [leg["name"] for leg in legs if leg["research"] and "->hover" in leg["name"] and leg["tempo"] == 1.0]


def _hover_leg(PP, name):
    """``(q0, q1, claw, base duration)`` of a research hover leg named ``'<OBS|HOME>->hover r<r> az<+az>'``, built the
    way ``program_path2.legs`` builds it."""
    base_name, rest = name.split("->hover r")
    r, az = rest.split(" az")
    q = PP.hover(float(r), float(az))
    return (PP.OBS if base_name == "OBS" else PP.HOME), q, PP.GR["open"], 2.5


def program(PP):
    """``[(name, q0, q1, claw, base duration, research leg)]``: the research's legs chained by the legs a program
    takes between them; the hovers those the committed fixture names (:func:`_pinned_hovers`)."""
    research = {name: (q0, q1, claw, dur) for name, q0, q1, claw, dur in PP.legs()}
    pinned = _pinned_hovers()
    if pinned:
        research = {name: leg for name, leg in research.items() if "->hover" not in name}
        research.update({name: _hover_leg(PP, name) for name in pinned})
    hovers = [name for name in (pinned or research) if "->hover" in name]
    obs_hovers = [h for h in hovers if h.startswith("OBS")]
    home_hovers = [h for h in hovers if h.startswith("HOME")]
    swing_a = research["zone swing az-85 -> az+70 (cut corner)"]
    out = []

    def add(name):
        q0, q1, claw, dur = research[name]
        out.append((name, q0, q1, claw, dur, True))

    def connect(name, q0, q1, claw, dur):
        out.append((name, q0, q1, claw, dur, False))

    for c in ("open", "holding", "closed"):
        add(f"HOME->OBS claw {c}")
        add(f"OBS->HOME claw {c}")
    home, obs = research["HOME->OBS claw open"][0], research["HOME->OBS claw open"][1]
    connect("HOME->OBS", home, obs, OPEN, 2.5)
    for k, name in enumerate(obs_hovers):
        add(name)
        target = research[name][1]
        if k + 1 < len(obs_hovers):
            connect("hover->OBS", target, obs, OPEN, 2.5)
        else:
            connect("hover->HOME", target, home, OPEN, 3.0)
    for k, name in enumerate(home_hovers):
        add(name)
        if k + 1 < len(home_hovers):
            connect("hover->HOME", research[name][1], home, OPEN, 3.0)
    connect("hover->swing start", research[home_hovers[-1]][1], swing_a[0], HOLDING, 2.5)
    add("zone swing az-85 -> az+70 (cut corner)")
    add("zone swing az+70 -> az-85")
    return out


def _gz(header, rows):
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return gzip.compress(text.getvalue().encode("utf-8"), mtime=0)


def _r(v):
    return repr(round(float(v), 9))


def recording(PP, P2, R, tempo, legs):
    """The two raw files of one tempo and every leg's expected values."""
    from physical_ai_server.workflow.trajectory_builder import build_segment  # noqa: PLC0415

    skw = P2.servo_params(R.SERVOS[SERVO], False)
    g_unc, g_cal = PP.guard(False), PP.guard(True)
    rail, states, expected = [], [], []
    msg = 0
    claw_now = legs[0][3]
    last_cmd = [float(v) for v in legs[0][1]]                    # the arm's last commanded pose
    last_exec = list(last_cmd)                                    # and where its encoders rest
    t = 0.5
    rail.append([EPOCH_NS + int(t * 1e9), 0, msg, 0, 0] + [_r(v) for v in last_cmd + [claw_now]])  # a hold at HOME
    msg += 1

    def rest(t, until, claw):
        while t < until:
            states.append([EPOCH_NS + int(round(t * 1e9)) + 1_000_000, EPOCH_NS + int(round(t * 1e9))]
                          + [_r(v) for v in last_exec + [claw]])
            t += SAMPLE_MS / 1000
        return t

    t = rest(0.0, 1.0, claw_now)
    for name, q0, q1, claw, base, is_research in legs:
        if claw != claw_now:                                      # a claw block between legs
            for k, (q, tf) in enumerate(build_segment(last_cmd + [claw_now], last_cmd + [claw], CLAW_MOVE_S)):
                rail.append([EPOCH_NS + int(round(t * 1e9)), 0, msg, k, int(round(tf * 1e9))] + [_r(v) for v in q])
            msg += 1
            claw_now = claw
            t = rest(t, t + GAP_S, claw)
        dur = min(base / tempo, 4.5)
        points = build_segment(list(q0) + [claw], list(q1) + [claw], dur)
        start = t
        chunk_start = 0.0
        for c in range(0, len(points), CHUNK_POINTS):
            chunk = points[c:c + CHUNK_POINTS]
            arrival = start + chunk_start
            for k, (q, tf) in enumerate(chunk):
                rail.append([EPOCH_NS + int(round(arrival * 1e9)), 0, msg, k,
                             int(round((tf - chunk_start) * 1e9))] + [_r(v) for v in q])
            msg += 1
            chunk_start = chunk[-1][1]
        last_cmd = [float(v) for v in points[-1][0][:5]]
        ex, T = PP.execute(q0, q1, dur, EXECUTOR, PLANNER, skw)
        for i in range(0, len(ex), SAMPLE_MS):
            stamp = start + (i + 1) / 1000
            states.append([EPOCH_NS + int(round(stamp * 1e9)) + 1_000_000, EPOCH_NS + int(round(stamp * 1e9))]
                          + [_r(v) for v in list(ex[i]) + [claw]])
        line = PP.FG.dense_samples("v1", q0, q1)
        fine = PP.FG.dense_samples("v1", q0, q1, step_m=0.001)
        ex10 = ex[::10]
        m_line = PP.margins(g_unc, line, claw)
        m_ex = PP.margins(g_unc, ex10, claw)
        expected.append({"name": name, "research": is_research, "tempo": tempo, "q0": [float(v) for v in q0],
                         "q1": [float(v) for v in q1], "claw": claw, "duration_s": float(T),
                         "d_min_mm": float(m_ex.min() - m_line.min()) * 1000,
                         "sweep_mm": PP.sweep_dev(g_unc, ex10, fine, claw) * 1000,
                         "cmd_margin_mm": float(m_line.min()) * 1000,
                         "cal_cmd_margin_mm": float(PP.margins(g_cal, line, claw).min()) * 1000})
        last_exec = [float(v) for v in ex[-1]]
        t = start + len(ex) / 1000 + SAMPLE_MS / 1000
        t = rest(t, t + GAP_S, claw)
    files = {"rail.csv.gz": _gz(["t_arrival_ns", "stamp_ns", "msg", "point", "t_from_start_ns"] + list(NAMES), rail),
             "joint_states.csv.gz": _gz(["t_arrival_ns", "stamp_ns"] + list(NAMES), states)}
    meta = {"v": 1, "tool": "x7/make_x7_fixture", "tempo": tempo, "executor": EXECUTOR, "planner": PLANNER,
            "servo": SERVO, "messages": {"rail": msg, "joint_states": len(states)}}
    return files, meta, expected


def build():
    PP, P2, R = _research()
    legs = program(PP)
    out = {}
    expected = []
    for tempo in TEMPOS:
        files, meta, exp = recording(PP, P2, R, tempo, legs)
        out[f"tempo{tempo:g}"] = (files, meta)
        expected += exp
    return out, expected


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="compare with the committed fixture, write nothing")
    args = ap.parse_args(argv)
    out, expected = build()
    texts = {os.path.join(name, f): data for name, (files, _meta) in out.items() for f, data in files.items()}
    texts.update({os.path.join(name, "meta.json"): (json.dumps(meta, indent=2, sort_keys=True) + "\n").encode()
                  for name, (_files, meta) in out.items()})
    texts["expected.json"] = (json.dumps({"legs": expected}, indent=1) + "\n").encode()
    if args.check:
        stale = []
        for rel, data in texts.items():
            path = os.path.join(FIXTURE, rel)
            if not os.path.isfile(path) or open(path, "rb").read() != data:
                stale.append(rel)
        print("fixture current" if not stale else f"stale: {stale}")
        return 1 if stale else 0
    for rel, data in texts.items():
        path = os.path.join(FIXTURE, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)
    print(f"wrote {len(texts)} files to {FIXTURE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
