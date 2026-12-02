"""Stop distance and time from a moving state, per stop mechanism (joint 2 of the V1, from HOME, moving at v0).

Mechanisms (spec B appendix protocol §5.4/§5.5 and the proposal):
  hold_cmd    SETPOINT/TELEOP -> MODE HOLD / link-loss latch: HOLD_COMMANDED, the last goal is kept; the servo's own
              planner (Acceleration register) brakes.
  hold_meas   HOLD_MEASURED (tracking stop, collision relax): goal := present position.
  path_decel  TRAJ PATH_DECEL with A_STOP = 5000 ticks/s^2 (programs, link loss in MOVING).
  track_stop  the proposed tracker's Category-2 stop: target := own position, v_t = 0, braking at A and J.
  track_stop_hard  the same with stop limits at the servo's own ceiling (A 25400 ticks/s^2, J 2e6 ticks/s^3).
Usage: python -I stop_tests.py <out.json>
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
from tracker import Limits, TrackerI, Q, div_rha  # noqa: E402

HOME = np.array([0.0, 0.64, 0.64, 0.0, 0.0])
A_STOP = 5000.0


def one(mech, acc, v0, skw, lim, planner='vc'):
    n = 5
    th0 = 2048.0 + HOME / TICK
    th0[1] -= 0.9 * v0 / TICK                     # start so that the stop happens near HOME
    sv = Servo(n, th0, acc_reg=acc, goal_speed=2840, planner=planner, **skw)
    trk = TrackerI(n, [int(x) for x in np.round(th0)], lim)
    vt = np.zeros(n); vt[1] = v0 / TICK
    t_stop = 1000
    goal = np.round(th0)
    rec_th, rec_w = [], []
    stopped_goal = None
    pd = None
    for t in range(0, 3000):
        if t % 10 == 0:
            tgt = th0 + vt * (t / 1000.0)
            if t < t_stop:
                if mech.startswith('track_stop'):
                    g = np.array(trk.step_q([int(round(x * Q)) for x in tgt],
                                            [int(round(x * 0.01 * Q)) for x in vt]), float)
                else:
                    g = np.round(tgt)
            else:
                if mech == 'hold_cmd':
                    g = goal
                elif mech == 'hold_meas':
                    if stopped_goal is None:
                        stopped_goal = np.round(sv.th)
                    g = stopped_goal
                elif mech == 'path_decel':
                    if pd is None:
                        v = v0 / TICK
                        T = max(0.01, np.ceil(abs(v) / A_STOP * 100) / 100)
                        pd = {'r': 65536, 'dec': int(np.ceil(65536 * 0.01 / T)), 'tau': t / 1000.0}
                    r_old = pd['r']
                    pd['r'] = max(0, pd['r'] - pd['dec'])
                    pd['tau'] += 0.01 * (r_old + pd['r']) / 131072.0
                    g = np.round(th0 + vt * pd['tau'])
                else:   # track_stop / track_stop_hard
                    if mech == 'track_stop_hard' and not getattr(trk, '_hard', False):
                        hard = TrackerI(n, [0] * n, Limits(V=lim.V, A=25400, J=2.0e6))   # the servo's own ceiling
                        trk.Aq, trk.Jq, trk.Ac, trk.Ac2 = hard.Aq, hard.Jq, hard.Ac, hard.Ac2
                        trk._hard = True
                    g = np.array(trk.step_q([x for x in trk.p], [0] * n), float)
            goal = g
        sv.step(goal, 1)
        rec_th.append(sv.th.copy()); rec_w.append(sv.w.copy())
    th = np.array(rec_th); w = np.array(rec_w)
    j = 1
    after = th[t_stop:, j]
    wj = w[t_stop:, j] * TICK
    moving = np.abs(wj) > 0.02
    t_rest = int(np.nonzero(moving)[0].max()) + 1 if moving.any() else 0
    dist = (after[t_rest] - after[0]) * TICK if t_rest < len(after) else np.nan
    peak = (after.max() - after[0]) * TICK
    final = (after[-1] - after[0]) * TICK
    _, a, jk, _ = M.motion_band(w[t_stop - 200:])
    # fingertip travel after the stop command (V1 FK at HOME)
    tip = M.tool_xyz(th[[t_stop, t_stop + min(t_rest, len(after) - 1)]])
    return {'mech': mech, 'acc': acc, 'v0': v0, 'stop_dist_rad': float(peak), 'final_rad': float(final),
            'overshoot_back_rad': float(peak - final), 't_rest_ms': t_rest,
            'peak_decel': float(np.abs(a[200:, j]).max()), 'peak_jerk': float(np.abs(jk[200:, j]).max()),
            'tip_travel_mm': float(np.linalg.norm(tip[1] - tip[0]) * 1000)}


def main():
    skw = R.SERVOS['nominal']
    lim = Limits(V=2840, A=20000, J=1.0e6)
    rows = []
    for v0 in (0.5, 1.0, 2.0, 3.0, 4.0):
        for mech, acc in (('hold_cmd', 50), ('hold_cmd', 254), ('hold_meas', 50), ('hold_meas', 254),
                          ('path_decel', 50), ('path_decel', 254), ('track_stop', 254), ('track_stop', 150),
                          ('track_stop_hard', 254)):
            r = one(mech, acc, v0, skw, lim)
            rows.append(r)
            print(json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}), flush=True)
    json.dump({'servo': 'nominal', 'limits': vars(lim), 'rows': rows}, open(sys.argv[1], 'w'), indent=1)


if __name__ == '__main__':
    main()
