"""REVIEW-CRITIC M7: does the servo bend a Roboter-Studio leg TOWARD THE CAMERA TOWER, on today's product and on the
native executor?

The tower guard (workflow/fixture_guard.py) judges the COMMANDED leg: a straight joint-space line, its margin
(gap - allowance; the allowance holds the 26 mm uncalibrated / 13 mm calibrated residual, 1.5 mm sampling, axis and
build terms, and NO term for servo dynamics).  The arm executes a quintic in time along that line through a servo
whose lag differs per joint, so the executed path leaves the line.  Here the guard's own margin function is
evaluated on the EXECUTED path (every 5 ms) and on the commanded line (dense, exact), and

  d_min      = min margin over the executed path - min margin over the commanded line (< 0: closer to the tower
               at this leg's binding point)
  sweep_dev  = how far the executed swept arm boxes stand outside the commanded swept boxes (largest box-corner
               displacement from the nearest commanded pose, 1 mm sampling): the margin of ANY leg, at ANY tower
               part, can drop by at most this much (a pairing-free bound; d_point of the first draft paired by
               joint-space projection and read along-path lag at a binding point as deviation, so it was replaced)

Legs (V1, the guard's own harness: test_fixture_guard.py's nominal frames, tower at the contract place):
  HOME <-> OBS (claw open / holding / closed): the leg every looking block takes; uncalibrated margin 0.1 mm
  OBS -> hover and HOME -> hover: the 4 directly-passing hovers with the smallest margins (zone grid, 75 mm hover)
  zone swing: hover az -85 deg -> the tower-side cut corner, and back
Durations: DEFAULT_MOVE_DURATION_S 2.5 (HOME legs DEFAULT_HOME_DURATION_S 3.0) / tempo {0.5, 1, 2}, capped at
4.5 s, then build_segment's velocity floor (0.6 * 4.8 rad/s, quintic factor 15/8) - the shipped rules.
Executors:
  today    build_segment at 30 Hz -> the V1 driver's 50 Hz linear interpolation, Acc 50, Goal_Speed 2840
  B-50     the native board: 100 Hz interpolation of the 30 Hz points, Acc 50 (spec B/C as written)
  B-254    the same at Acc 254
Planner models vc and none; servo 'nominal' and 'heavy' (P2.servo_params).

Usage: python -I program_path2.py <out.json>
"""
import json
import math
import os
import sys

import numpy as np
np.seterr(all="ignore")

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, 'physical_ai_tools', 'physical_ai_server'))
import pipelines2 as P2  # noqa: E402
import run_compare as R  # noqa: E402
from servo import Servo, TICK  # noqa: E402
from physical_ai_server.workflow import fixture_guard as FG  # noqa: E402
from physical_ai_server.workflow import scene_fixture as SF  # noqa: E402
from physical_ai_server.workflow import v1_ik as ikv  # noqa: E402
from physical_ai_server.workflow.trajectory_builder import build_segment  # noqa: E402

HOME = np.array([0.0, 0.64, 0.64, 0.0, 0.0])
OBS = np.array(SF.ARM_V1['observe_joints_rad'], float)
GR = {'open': 0.90, 'holding': 0.20, 'closed': 0.05}
SOLVER = ikv.V1IKSolver()


def _rot_batch(axis, ang):
    ax = np.asarray(axis, float)
    ax = ax / np.linalg.norm(ax)
    k = np.array([[0.0, -ax[2], ax[1]], [ax[2], 0.0, -ax[0]], [-ax[1], ax[0], 0.0]])
    s = np.sin(ang)[:, None, None]
    c = np.cos(ang)[:, None, None]
    return np.eye(3)[None] + s * k[None] + (1.0 - c) * (k @ k)[None]


def nominal_frames(Q):
    """test_fixture_guard.py's harness: the V1 solver's chain of links 1..5 in W, raised by LIFT_M."""
    steps = [(np.asarray(f, float)[:3, 3], np.asarray(f, float)[:3, :3], ax) for f, ax in zip(ikv._FIXED, ikv._AXES)]
    world = np.asarray(ikv._RZ_PI, float)
    Q = np.atleast_2d(np.asarray(Q, float))
    n = len(Q)
    out = np.zeros((n, 5, 4, 4))
    out[:, :, 3, 3] = 1.0
    rot = np.broadcast_to(np.eye(3), (n, 3, 3)).copy()
    pos = np.zeros((n, 3))
    for i, (t, fixed, ax) in enumerate(steps):
        pos = pos + rot @ t
        rot = rot @ fixed @ _rot_batch(ax, Q[:, i])
        out[:, i, :3, :3] = world @ rot
        out[:, i, :3, 3] = pos @ world.T
    out[:, :, 2, 3] += SF.LIFT_M
    return out


def guard(calibrated):
    check = {'tower_pose': (0.0, 0.0, 0.0), 'droop_envelope_rad': SF.TOWER_DROOP_DESIGN_ENV_RAD['v1']} \
        if calibrated else None
    g = FG.make_guard('v1_studio', nominal_frames, base_axis_x=0.0, arm_check=check, contract_hash=SF.contract_hash())
    assert isinstance(g, FG.TowerGuard), g
    return g


def margins(g, Q, claw):
    out = []
    for s in range(0, len(Q), 2048):
        out.append(g.margins(Q[s:s + 2048], claw, claw, precheck=False, broad=False).M.min(1))
    return np.concatenate(out)


def hover(r, az_deg, z_tip=SF.MAT_THICKNESS_M + 0.075):
    q = SOLVER.solve((r * math.cos(math.radians(az_deg)), r * math.sin(math.radians(az_deg)), z_tip - SF.LIFT_M),
                     roll=0.0)
    return None if q is None else np.array(q, float)


def execute(q0, q1, dur, executor, planner, skw):
    """Joint trace (rad, every 1 ms) of one leg under the executor; the commanded 30 Hz points."""
    pts = build_segment(list(q0), list(q1), dur)
    ts = np.array([0.0] + [p[1] for p in pts])
    Q = np.vstack([q0] + [p[0] for p in pts])
    T = ts[-1]
    acc = 254 if executor == 'B-254' else 50
    period = 20 if executor == 'today' else 10
    th0 = 2048.0 + np.asarray(q0) / TICK
    sv = Servo(5, th0, acc_reg=acc, goal_speed=2840, planner=planner, **skw)
    goal = np.round(th0)
    tr = []
    for t in range(int((T + 1.2) * 1000)):
        if t % period == 0:
            tt = min(t / 1000.0, T)
            q = np.array([np.interp(tt, ts, Q[:, j]) for j in range(5)])
            goal = np.round(2048.0 + q / TICK)
        sv.step(goal, 1)
        tr.append(sv.th.copy())
    return (np.array(tr) - 2048.0) * TICK, T


def corners(g, Q, claw):
    """every arm-box corner in W, (N, nb * 8, 3), the guard's own boxes and frames"""
    CA, _ = FG.world_boxes(g._frames(np.atleast_2d(Q)), g._boxes(claw, claw, 1))
    return CA.reshape(len(CA), -1, 3)


def sweep_dev(g, ex, line, claw):
    """max over executed samples of (min over commanded samples of the largest arm-box-corner displacement): the
    distance by which the executed swept boxes can stand outside the commanded swept boxes.  Because a box is the
    convex hull of its corners, a gap changes by at most this much: margin(executed) >= min margin(commanded) -
    sweep_dev anywhere on the leg, whatever the tower part (the allowance's own small z dependence aside)."""
    ce, cl = corners(g, ex, claw), corners(g, line, claw)
    worst = 0.0
    for s in range(0, len(ce), 12):
        d = np.linalg.norm(ce[s:s + 12, None] - cl[None], axis=3).max(2)      # (12, n_line)
        worst = max(worst, float(d.min(1).max()))
    return worst


def leg_report(g, q0, q1, claw, dur, executor, planner, skw):
    ex, T = execute(q0, q1, dur, executor, planner, skw)
    ex10 = ex[::10]
    line = FG.dense_samples('v1', q0, q1)                       # the guard's own dense spacing (<= 3 mm)
    fine = FG.dense_samples('v1', q0, q1, step_m=0.001)        # 1 mm corner travel between samples
    m_line = margins(g, line, claw)
    m_ex = margins(g, ex10, claw)
    tip_ex = np.array([SOLVER.fk(q)[1] for q in ex10[::2]])
    tip_ln = np.array([SOLVER.fk(q)[1] for q in fine[::2]])
    dev = np.array([np.min(np.linalg.norm(tip_ln - p, axis=1)) for p in tip_ex]) * 1000
    return {'T_s': round(float(T), 3), 'min_margin_cmd_mm': round(float(m_line.min()) * 1000, 2),
            'min_margin_exec_mm': round(float(m_ex.min()) * 1000, 2),
            'd_min_mm': round(float(m_ex.min() - m_line.min()) * 1000, 2),
            'sweep_dev_mm': round(sweep_dev(g, ex10, fine, claw) * 1000, 2),
            'max_tip_dev_mm': round(float(dev.max()), 2)}


def legs():
    out = []
    for c in ('open', 'holding', 'closed'):
        out.append((f'HOME->OBS claw {c}', HOME, OBS, GR[c], 2.5))
        out.append((f'OBS->HOME claw {c}', OBS, HOME, GR[c], 3.0))
    g = guard(False)
    grid = []
    for r in np.linspace(SF.ARM_V1['zone_inner_m'], 0.34, 6):
        for az in np.linspace(-90.0, 90.0, 13):
            q = hover(float(r), float(az))
            if q is not None:
                grid.append(((round(float(r), 3), float(az)), q))
    for base_name, base, dur in (('OBS', OBS, 2.5), ('HOME', HOME, 2.5)):
        ranked = []
        for key, q in grid:
            m = margins(g, FG.dense_samples('v1', base, q), GR['open']).min()
            if m >= 0.0:
                ranked.append((m, key, q))
        ranked.sort(key=lambda x: x[0])
        for m, key, q in ranked[:4]:
            out.append((f'{base_name}->hover r{key[0]} az{key[1]:+.0f}', base, q, GR['open'], dur))
    a, b = hover(0.30, -85.0), hover(0.25, 70.0)
    out.append(('zone swing az-85 -> az+70 (cut corner)', a, b, GR['holding'], 2.5))
    out.append(('zone swing az+70 -> az-85', b, a, GR['holding'], 2.5))
    return out


def main():
    rows = []
    g_unc, g_cal = guard(False), guard(True)
    for name, q0, q1, claw, base_dur in legs():
        for tempo in (0.5, 1.0, 2.0):
            dur = min(base_dur / tempo, 4.5)
            for executor in ('today', 'B-50', 'B-254'):
                for planner in ('vc', 'none'):
                    for servo in ('nominal', 'heavy'):
                        if servo == 'heavy' and (planner == 'none' or tempo != 2.0):
                            continue
                        skw = P2.servo_params(R.SERVOS['nominal'], servo == 'heavy')
                        r = leg_report(g_unc, q0, q1, claw, dur, executor, planner, skw)
                        r['cal_min_margin_cmd_mm'] = round(float(margins(g_cal, FG.dense_samples('v1', q0, q1),
                                                                         claw).min()) * 1000, 2)
                        r.update({'leg': name, 'tempo': tempo, 'executor': executor, 'planner': planner,
                                  'servo': servo})
                        rows.append(r)
                        print(json.dumps(r), flush=True)
    json.dump(rows, open(sys.argv[1], 'w'), indent=None)


if __name__ == '__main__':
    main()
