# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""X7, the analysis: do real program moves next to the camera tower stay where the tower guard judged them?
(spec B, B02; appendix proofs §2.1 X7; the smooth-motion research's §2.7, owner MD14)

Input: one or more ``x7_record.py`` recordings of the X7 program (``x7_legs.json``) run at the run bar's tempo 1
and then 2 on today's V1 with the tower kit. Per recording:

1. **The legs.** The rail messages (``/leader/joint_trajectory``, what the server commanded) are split into legs:
   a leg is a straight joint-space line, published as ~1 s chunks that each continue it (each arrives as the
   previous one ends). A new leg begins at a message that moves the arm and arrives after the rail went quiet
   (more than 0.25 s after the previous message's commanded end), or after a claw message, or whose points
   leave the current leg's line or run back along it. A message that moves only the claw starts no leg. Two
   program blocks on one straight line with no pause between them are one leg — one straight line, judged
   whole. The leg's line runs from the arm's commanded pose before it to its last point; its claw is its
   commanded claw.
2. **The commanded path, the driver's way.** Each message replaces the rail when it arrives and is interpolated
   linearly by ``time_from_start`` (the driver's ``interpolate_trajectory``); the leg is commanded from its first
   message's arrival to its last message's end, and its executed window runs until 1.2 s later (the research's
   settle) or the next leg's start, whichever is first.
3. **The executed path.** The encoders (``/joint_states``, the driver's 50 Hz) inside the window, interpolated
   linearly to 10 ms between their own samples; beside each leg the interpolation bound a·Δt²/8 from the
   encoders' own largest acceleration.
4. **The measures, exactly as ``sim/program_path2.py``.** The tower guard's own margin function
   (``TowerGuard.margins`` without pre-check or broad phase) with the nominal frames — the arm model with no arm
   check, which is the test suite's nominal frames — and the tower at the contract place, uncalibrated:
   ``d_min`` = the executed path's smallest margin minus the commanded line's (the line at the guard's dense
   spacing; < 0: closer to the tower), ``sweep`` = how far the executed swept arm boxes stand outside the
   commanded swept boxes (the line at 1 mm), and the fingertip's largest distance from the line's. Beside
   ``d_min``, ``d_min_1ms`` refines the executed path to 1 ms around its binding point: on a fast leg the 10 ms
   grid can step over it and read ``d_min`` too high (up to 0.7 mm on the research's own tempo-2 legs); the
   bar is judged on the closer of the two, and the record carries both.

Proposed bar (MD14): on every leg ``d_min`` (the closer of the two) ≥ −1.0 mm and ``sweep`` ≤ 13 mm; the
simulation predicts tempo 1
passes and tempo 2 fails under a ``vc`` planner. If it fails, the options are ask-first (a tempo cap near the
tower, MOVING at Acceleration 254 after X1/X8, a dynamics term in the guard's allowance — a Rule §2 change).

    python native/bench/x7/x7_analyze.py x7-tempo1 x7-tempo2 --arm-serial V1-0001 --calibration arm_check

Run it where numpy 1.26 is (the release's server image, or ``pip install numpy==1.26.4``); the guard, the
contract and the arm model are read from this checkout's server package — check out the release the robot
runs. The recordings become the record's raw files.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import sys
from dataclasses import dataclass, field

import numpy as np

_X7 = os.path.dirname(os.path.abspath(__file__))
_BENCH = os.path.dirname(_X7)
_NATIVE = os.path.dirname(_BENCH)
for _p in (_BENCH, os.path.join(_NATIVE, "protocol")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import reference_paths  # noqa: E402
from lib import bench_bus, driver_ast, record  # noqa: E402

_PARENT = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
if _PARENT not in sys.path:
    sys.path.insert(0, _PARENT)

from physical_ai_server.workflow import arm_model, fixture_guard as FG, scene_fixture as SF, v1_ik  # noqa: E402

GATE = "X7"
ARM = 5
SETTLE_S = 1.2                      # program_path2.execute runs each leg T + 1.2 s
GRID_S = 0.010
REFINE_S = 0.010                    # the refined d_min looks ±10 ms around the grid's three closest samples
LINE_TOL_RAD = 1e-6                 # a point within this of the leg's line lies on it
REST_TOL_RAD = 1e-6                 # a message whose arm part stays within this of the last command moves no arm
QUIET_S = 0.25                      # a message this long after the rail's commanded end starts a new leg
LABEL_TOL_RAD = 2e-3                # a pose matches a named one (Positions are stored to 4 decimals)
MIN_LEG_TRAVEL_RAD = 0.01           # a "leg" shorter than this (a hold at a measured pose) is listed, not judged
CHUNK = 2048
BAR_D_MIN_MM = -1.0
# MD14's sweep bar IS the V1's calibrated residual (beyond it the dynamics alone could use up as much clearance as the
# build error the guard allows for), so it follows the contract: 13.0 mm through 2.41.12, 14.5 mm since 2.41.14
# (test_native_bench_x7.TheBarFollowsTheContract holds it there).
BAR_SWEEP_MM = round(SF.TOWER_RESIDUAL_SERVER_M["v1"] * 1000.0, 6)
DEFAULT_LEGS = os.path.join(_X7, "x7_legs.json")
JOINT_NAMES = ("joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint")


@dataclass
class Message:
    arrival_s: float
    points: list                        # [(q6 ndarray, time_from_start_s)]


@dataclass
class Leg:
    start_s: float
    q0: np.ndarray                      # the commanded arm pose before the leg (5)
    messages: list = field(default_factory=list)

    @property
    def q1(self):
        return self.messages[-1].points[-1][0][:ARM]

    @property
    def cmd_end_s(self):
        last = self.messages[-1]
        return last.arrival_s + last.points[-1][1]

    @property
    def claw(self):
        values = [q[ARM] for m in self.messages for q, _t in m.points]
        return min(values), max(values)


@dataclass
class Recording:
    folder: str
    meta: dict
    messages: list
    t_enc: np.ndarray
    q_enc: np.ndarray                   # (N, 6)
    blobs: dict


def _rows(data):
    return [r for r in csv.reader(io.StringIO(gzip.decompress(data).decode("utf-8"))) if r]


def load_recording(folder):
    blobs = {}
    for name in ("rail.csv.gz", "joint_states.csv.gz"):
        with open(os.path.join(folder, name), "rb") as fh:
            blobs[name] = fh.read()
    with open(os.path.join(folder, "meta.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    rail = _rows(blobs["rail.csv.gz"])
    head = rail[0]
    if tuple(head[5:]) != JOINT_NAMES:
        raise ValueError(f"{folder}: the rail's joints are {head[5:]}, not the V1's")
    messages = {}
    for r in rail[1:]:
        key = int(r[2])
        msg = messages.setdefault(key, Message(int(r[0]) / 1e9, []))
        msg.points.append((np.array([float(v) for v in r[5:]]), int(r[4]) / 1e9))
    joints = _rows(blobs["joint_states.csv.gz"])
    if tuple(joints[0][2:]) != JOINT_NAMES:
        raise ValueError(f"{folder}: /joint_states carries {joints[0][2:]}, not the V1's joints")
    t = np.array([int(r[1]) / 1e9 for r in joints[1:]])
    q = np.array([[float(v) for v in r[2:]] for r in joints[1:]])
    order = np.argsort(t, kind="stable")
    return Recording(folder, meta, [messages[k] for k in sorted(messages, key=lambda k: messages[k].arrival_s)],
                     t[order], q[order], blobs)


def _continues(leg, points):
    """Do ``points`` (arm parts) continue ``leg``'s line forward from its last point? The line is the leg's own
    points' (its first to its last), so a start pose off the line (a hold at a measured pose) cannot split it."""
    anchor = leg.messages[0].points[0][0][:ARM]
    d = leg.q1 - anchor
    length = float(np.linalg.norm(d))
    if length <= LINE_TOL_RAD:
        return False
    u = d / length
    s_prev = length
    for p in points:
        v = p - anchor
        s = float(np.dot(v, u))
        if np.linalg.norm(v - s * u) > LINE_TOL_RAD or s < s_prev - LINE_TOL_RAD:
            return False
        s_prev = s
    return True


def split_legs(messages):
    """The legs of a rail stream (see the module docstring). A message starts a new leg when it moves the arm
    and does not continue the current leg: its points leave the leg's line or run back along it, it arrives
    after the rail went quiet (more than ``QUIET_S`` after the previous message's commanded end — chunks of
    one leg arrive as the previous one ends), or a claw message came between."""
    legs = []
    last = None                         # the last commanded arm pose
    quiet_from = None                   # when the previous message's commanded path ended
    claw_between = False
    for msg in messages:
        arm = [q[:ARM] for q, _t in msg.points]
        ref = arm[0] if last is None else last
        moves = any(np.max(np.abs(p - ref)) > REST_TOL_RAD for p in arm)
        if moves:
            after_quiet = quiet_from is not None and msg.arrival_s > quiet_from + QUIET_S
            if legs and not after_quiet and not claw_between and _continues(legs[-1], arm):
                legs[-1].messages.append(msg)
            else:
                legs.append(Leg(msg.arrival_s, np.array(ref, dtype=float), [msg]))
            claw_between = False
        elif legs and any(abs(q[ARM] - p[ARM]) > REST_TOL_RAD
                          for p in (legs[-1].messages[-1].points[-1][0],) for q, _t in msg.points):
            claw_between = True
        last = arm[-1]
        quiet_from = msg.arrival_s + msg.points[-1][1]
    return legs


def commanded(leg, times, interpolate):
    """The arm's commanded joints at ``times`` the driver's way: the newest message that had arrived, its points
    interpolated by ``time_from_start`` (``interpolate`` is the driver's ``interpolate_trajectory``)."""
    out = []
    arrivals = [m.arrival_s for m in leg.messages]
    for t in times:
        k = max(0, int(np.searchsorted(arrivals, t, side="right")) - 1)
        msg = leg.messages[k]
        out.append(interpolate([(list(q), tf) for q, tf in msg.points], t - msg.arrival_s)[:ARM])
    return np.array(out)


def executed(rec, start, end):
    """The encoders inside ``[start, end]``, interpolated to ``GRID_S`` between their own samples:
    ``(grid times, joints (N, 6), sample times, samples)``."""
    inside = (rec.t_enc >= start) & (rec.t_enc <= end)
    t, q = rec.t_enc[inside], rec.q_enc[inside]
    if len(t) < 2:
        return None
    grid = np.arange(t[0], t[-1] + 1e-9, GRID_S)
    return grid, np.stack([np.interp(grid, t, q[:, j]) for j in range(q.shape[1])], axis=1), t, q


def interpolation_bound(t, q):
    """``a·Δt²/8`` (rad) with ``a`` the encoders' largest acceleration and ``Δt`` their median spacing."""
    if len(t) < 3:
        return None, None
    dt = np.diff(t)
    acc = np.abs(np.diff(np.diff(q[:, :ARM], axis=0) / dt[:, None], axis=0)) / ((dt[1:] + dt[:-1]) / 2)[:, None]
    a = float(acc.max())
    step = float(np.median(dt))
    return a, a * step * step / 8.0


# ── the research's measures (sim/program_path2.py), on the product's own guard ──
_FRAMES = arm_model.CalibratedIK(v1_ik.V1IKSolver()).guard_frames
_SOLVER = v1_ik.V1IKSolver()


def guard(calibrated):
    check = {"tower_pose": (0.0, 0.0, 0.0), "droop_envelope_rad": SF.TOWER_DROOP_DESIGN_ENV_RAD["v1"]} \
        if calibrated else None
    g = FG.make_guard("v1_studio", _FRAMES, base_axis_x=0.0, arm_check=check, contract_hash=SF.contract_hash())
    if not isinstance(g, FG.TowerGuard):
        raise RuntimeError(f"the tower guard could not be built: {g!r}")
    return g


def margins(g, Q, g_lo, g_hi):
    return np.concatenate([g.margins(Q[s:s + CHUNK], g_lo, g_hi, precheck=False, broad=False).M.min(1)
                           for s in range(0, len(Q), CHUNK)])


def corners(g, Q, g_lo, g_hi):
    CA, _ = FG.world_boxes(g._frames(np.atleast_2d(Q)), g._boxes(g_lo, g_hi, 1))
    return CA.reshape(len(CA), -1, 3)


def sweep_dev(g, ex, line, g_lo, g_hi):
    ce, cl = corners(g, ex, g_lo, g_hi), corners(g, line, g_lo, g_hi)
    worst = 0.0
    for s in range(0, len(ce), 12):
        d = np.linalg.norm(ce[s:s + 12, None] - cl[None], axis=3).max(2)
        worst = max(worst, float(d.min(1).max()))
    return worst


def tip_deviation(ex, fine):
    tip_ex = np.array([_SOLVER.fk(q)[1] for q in ex[::2]])
    tip_ln = np.array([_SOLVER.fk(q)[1] for q in fine[::2]])
    return float(max(np.min(np.linalg.norm(tip_ln - p, axis=1)) for p in tip_ex))


def refined_min(g, grid, m_ex, at, g_lo, g_hi):
    """The executed path's smallest margin with the 10 ms grid refined to 1 ms around its three smallest samples
    (``at(times)`` → joints): the 10 ms grid of a fast leg can step over the binding point."""
    times = np.unique(np.concatenate([np.arange(grid[i] - REFINE_S, grid[i] + REFINE_S + 1e-9, 0.001)
                                      for i in np.argsort(m_ex)[:3]]))
    times = times[(times >= grid[0]) & (times <= grid[-1])]
    return min(float(m_ex.min()), float(margins(g, at(times), g_lo, g_hi).min()))


def leg_report(g_unc, g_cal, leg, grid, ex, at):
    """``d_min``, ``sweep`` and the fingertip deviation of one leg (mm), as ``program_path2.leg_report``, and
    ``d_min`` once more with the executed path refined to 1 ms near its binding point."""
    q0, q1 = leg.q0, leg.q1
    g_lo, g_hi = leg.claw
    line = FG.dense_samples("v1", q0, q1)
    fine = FG.dense_samples("v1", q0, q1, step_m=0.001)
    m_line = margins(g_unc, line, g_lo, g_hi)
    m_ex = margins(g_unc, ex, g_lo, g_hi)
    return {"cmd_margin_mm": float(m_line.min()) * 1000, "exec_margin_mm": float(m_ex.min()) * 1000,
            "d_min_mm": float(m_ex.min() - m_line.min()) * 1000,
            "d_min_1ms_mm": (refined_min(g_unc, grid, m_ex, at, g_lo, g_hi) - float(m_line.min())) * 1000,
            "sweep_mm": sweep_dev(g_unc, ex, fine, g_lo, g_hi) * 1000,
            "max_tip_dev_mm": tip_deviation(ex, fine) * 1000,
            "cal_cmd_margin_mm": float(margins(g_cal, line, g_lo, g_hi).min()) * 1000}


# ── labels ───────────────────────────────────────────────────────────────────
def named_poses(legs_program):
    """``{name: arm pose}``: HOME, the observation pose and every Position of the X7 program."""
    out = {"HOME": np.array(driver_ast.load_driver(driver_ast.load_bus())["HOME_JOINTS_RAD"], float),
           "OBS": np.array(SF.ARM_V1["observe_joints_rad"], float)}
    for entry in legs_program.get("edubotics-destinations", {}).get("entries", []):
        if entry.get("kind") == "pose":
            out[entry["name"]] = np.array(entry["joints"][:ARM], float)
    return out


def label(q, poses):
    for name, pose in poses.items():
        if float(np.max(np.abs(q - pose))) <= LABEL_TOL_RAD:
            return name
    return "?"


def judge_leg(row):
    """The proposed bar on one judged leg: ``None`` when it passes, else what failed. ``d_min`` is judged on
    the closer of the research's 10 ms measure and the 1 ms refined one (the 10 ms grid can step over the
    binding point and read it too far)."""
    closest = min(row["d_min_mm"], row["d_min_1ms_mm"])
    if closest < BAR_D_MIN_MM or row["sweep_mm"] > BAR_SWEEP_MM:
        return (f"d_min {row['d_min_mm']:.2f} mm (1 ms: {row['d_min_1ms_mm']:.2f} mm), "
                f"sweep {row['sweep_mm']:.2f} mm")
    return None


def analyse(recordings, poses):
    """Every leg of every recording, with its measures; the failures against the proposed bar."""
    g_unc, g_cal = guard(False), guard(True)
    interpolate = driver_ast.load_driver(driver_ast.load_bus())["interpolate_trajectory"]
    out, failures = [], []
    for rec in recordings:
        legs = split_legs(rec.messages)
        for i, leg in enumerate(legs):
            end = leg.cmd_end_s + SETTLE_S
            if i + 1 < len(legs):
                end = min(end, legs[i + 1].start_s)
            got = executed(rec, leg.start_s, end)
            name = f"{label(leg.q0, poses)}->{label(leg.q1, poses)}"
            row = {"recording": os.path.basename(os.path.normpath(rec.folder)), "tempo": rec.meta.get("tempo"),
                   "leg": i + 1, "name": name, "start_s": leg.start_s, "duration_s": leg.cmd_end_s - leg.start_s,
                   "messages": len(leg.messages), "claw": list(leg.claw),
                   "q0": [round(float(v), 6) for v in leg.q0], "q1": [round(float(v), 6) for v in leg.q1]}
            if float(np.max(np.abs(leg.q1 - leg.q0))) < MIN_LEG_TRAVEL_RAD:
                row.update(judged=False, reason="no arm travel")
                out.append(row)
                continue
            if got is None:
                row.update(judged=False, reason="no encoder samples")
                failures.append(f"{row['recording']} leg {i + 1} ({name}): no encoder samples")
                out.append(row)
                continue
            grid, q_grid, t_samples, q_samples = got
            ex = q_grid[:, :ARM]
            a, bound = interpolation_bound(t_samples, q_samples)
            follow = np.abs(ex - commanded(leg, grid, interpolate)).max(axis=0)

            def at(times, t=t_samples, q=q_samples):
                return np.stack([np.interp(times, t, q[:, j]) for j in range(ARM)], axis=1)

            row.update(leg_report(g_unc, g_cal, leg, grid, ex, at))
            row.update({"judged": True, "samples": int(len(t_samples)),
                        "max_gap_s": float(np.diff(t_samples).max()),
                        "encoder_acc_max_rad_s2": a, "interpolation_bound_mrad": None if bound is None else bound * 1e3,
                        "max_following_error_rad": [round(float(v), 5) for v in follow]})
            failed = judge_leg(row)
            if failed is not None:
                failures.append(f"{row['recording']} leg {i + 1} ({name}): {failed}")
            out.append(row)
    return out, failures


def _sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


LEG_COLUMNS = ("recording", "tempo", "leg", "name", "start_s", "duration_s", "messages", "d_min_mm", "sweep_mm",
               "d_min_1ms_mm", "max_tip_dev_mm", "cmd_margin_mm", "exec_margin_mm", "cal_cmd_margin_mm",
               "interpolation_bound_mrad", "samples", "max_gap_s")


@bench_bus.says_why
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("recordings", nargs="+", help="x7_record.py folders (tempo 1, then tempo 2)")
    ap.add_argument("--legs", default=DEFAULT_LEGS, help="the X7 program, for the legs' names")
    ap.add_argument("--calibration", choices=("arm_check", "camera_only"), required=True,
                    help="what the robot ran with: a valid arm check, or the camera-only record")
    record.add_rig_arguments(ap)
    args = ap.parse_args(argv)
    started_at = record.utc_now()
    with open(args.legs, encoding="utf-8") as fh:
        poses = named_poses(json.load(fh))
    recordings = [load_recording(folder) for folder in args.recordings]
    legs, failures = analyse(recordings, poses)
    blobs = {f"{os.path.basename(os.path.normpath(r.folder))}_{name}": data
             for r in recordings for name, data in r.blobs.items()}
    rows = [[row.get(c) for c in LEG_COLUMNS] for row in legs]
    summary = {"legs": legs, "failures": failures, "calibration": args.calibration,
               "meta": [r.meta for r in recordings],
               "worst_d_min_mm": min((r["d_min_mm"] for r in legs if r.get("judged")), default=None),
               "worst_d_min_1ms_mm": min((r["d_min_1ms_mm"] for r in legs if r.get("judged")), default=None),
               "worst_sweep_mm": max((r["sweep_mm"] for r in legs if r.get("judged")), default=None)}
    folder = record.write_record(
        GATE, __file__, started_at=started_at, rig=record.rig(args), firmware=None,
        parameters={"calibration": args.calibration, "settle_s": SETTLE_S, "grid_s": GRID_S,
                    "guard": "uncalibrated, contract place, nominal frames", "contract_hash": SF.contract_hash(),
                    "fixture_guard_sha256": _sha(reference_paths.abspath(reference_paths.FIXTURE_GUARD)),
                    "legs_program_sha256": _sha(args.legs)},
        summary=summary, proposed_bar={"d_min_mm_min": BAR_D_MIN_MM, "sweep_mm_max": BAR_SWEEP_MM,
                                       "d_min_judged_on": "min(d_min, d_min_1ms)"},
        verdict="fail" if failures else "pass", raw_tables={"legs": (list(LEG_COLUMNS), rows)}, raw_blobs=blobs,
        notes=args.notes, records_dir=args.records_dir)
    for row in legs:
        if row.get("judged"):
            print(f"{row['recording']} {row['leg']:>2} {row['name']:<28} d_min {row['d_min_mm']:6.2f} mm  "
                  f"sweep {row['sweep_mm']:5.2f} mm")
    print(f"verdict by script: {'fail' if failures else 'pass'}\nrecord: {folder}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
