"""Programs (TRAJ, MOVING): does the servo's own planner bend a commanded multi-joint path?

A Roboter-Studio leg is a quintic in joint space with the shipped velocity floor (trajectory_builder: peak
<= 0.6 * 4.8 rad/s), sampled at 30 Hz and interpolated by the board at 100 Hz (spec B §5.4).  The tower and floor
guards judge the COMMANDED joint-space line.  Here: the fingertip's largest distance from the commanded path
(geometric deviation, not time lag) for Acceleration 50 vs 254 and the planner variants.
Usage: python -I program_path.py <out.json>
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import metrics as M  # noqa: E402
import run_compare as R  # noqa: E402
from servo import Servo, TICK  # noqa: E402

HOME = np.array([0.0, 0.64, 0.64, 0.0, 0.0])


def quintic_leg(q0, q1, fps=30):
    d = np.abs(q1 - q0).max()
    T = max(d * (15 / 8) / (0.6 * 4.8), 0.3)
    n = int(np.ceil(T * fps))
    s = np.linspace(0, 1, n + 1)
    b = 10 * s ** 3 - 15 * s ** 4 + 6 * s ** 5
    return np.arange(n + 1) / fps, q0 + np.outer(b, q1 - q0), T


def run(q0, q1, acc, planner, skw):
    ts, pts, T = quintic_leg(q0, q1)
    th0 = 2048 + q0 / TICK
    sv = Servo(5, th0, acc_reg=acc, goal_speed=2840, planner=planner, **skw)
    goal = np.round(th0)
    th = []
    for t in range(int((T + 1.0) * 1000)):
        if t % 10 == 0:
            tt = t / 1000.0
            q = np.array([np.interp(tt, ts, pts[:, j]) for j in range(5)])
            goal = np.round(2048 + q / TICK)
        sv.step(goal, 1)
        th.append(sv.th.copy())
    th = np.array(th)
    cmd = 2048 + pts / TICK
    dense = np.array([np.interp(np.linspace(0, ts[-1], 2000), ts, cmd[:, j]) for j in range(5)]).T
    p_cmd = M.tool_xyz(dense)
    p_ex = M.tool_xyz(th[::5])
    dev = np.array([np.min(np.linalg.norm(p_cmd - p, axis=1)) for p in p_ex]) * 1000
    lag_end = float(np.abs(th[int(T * 1000)] - cmd[-1]).max() * TICK)
    return {'T_s': T, 'max_path_dev_mm': float(dev.max()), 'p95_path_dev_mm': float(np.percentile(dev, 95)),
            'joint_err_at_T_rad': lag_end}


def main():
    skw = R.SERVOS['nominal']
    legs = {'j2+j3 opposite (lift and reach)': (HOME, HOME + np.array([0.0, 0.9, -0.6, 0.3, 0.0])),
            'j1 swing + j2': (HOME, HOME + np.array([1.2, 0.5, 0.0, 0.0, 0.0])),
            'all five': (HOME, HOME + np.array([-0.8, 0.7, 0.4, -0.5, 0.6]))}
    out = []
    for name, (a, b) in legs.items():
        for planner in ('vc', 'none'):
            for acc in (50, 254):
                r = run(a, b, acc, planner, skw)
                r.update({'leg': name, 'planner': planner, 'acc': acc})
                out.append(r)
                print(json.dumps({k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items()}))
    json.dump(out, open(sys.argv[1], 'w'), indent=1)


if __name__ == '__main__':
    main()
