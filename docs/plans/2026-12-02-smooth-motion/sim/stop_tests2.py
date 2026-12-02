"""REVIEW-CRITIC M6: the stop trade-off per mechanism, both planner models (joint 2 from HOME, moving at v0, the
stop command at t = 1.0 s).  Distance = the ARM's travel from the stop command to its rest point; swing-back =
how far it comes back from its farthest point.

  frozen goal      HOLD_COMMANDED: the last goal is kept; the servo's planner (Acc register) brakes
  tracker brake    revision-2 BRAKE (target = own position every cycle) at the stop limits A_s 25400 ticks/s^2,
                   J_s 2e6 ticks/s^3 (= the servo ceiling at Acc 254), or at joint 2's normal per-joint limits
  PATH_DECEL       spec B §5.4 (programs): the goal decelerates along its path at A_STOP

Usage: python -I stop_tests2.py <out.json>
"""
import json
import os
import sys

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import metrics as M  # noqa: E402
import pipelines2 as P2  # noqa: E402
import run_compare as R  # noqa: E402
from servo import Servo, TICK  # noqa: E402
from tracker import Q  # noqa: E402
from tracker2 import BRAKE, TRACK, Limits2, TrackerI2  # noqa: E402

HOME = np.array([0.0, 0.64, 0.64, 0.0, 0.0])


def one(mech, acc, v0, planner, a_stop=5000.0):
    n = 5
    th0 = 2048.0 + HOME / TICK
    th0[1] -= 0.9 * v0 / TICK
    sv = Servo(n, th0, acc_reg=acc, goal_speed=2840, planner=planner, **R.SERVOS['nominal'])
    pj = P2.limits_per_joint()
    if mech == 'tracker brake (normal limits)':
        lim = Limits2(n, V=pj.V, A=pj.A, J=pj.J, A_s=pj.A, J_s=pj.J)
    else:
        lim = Limits2(n, V=pj.V, A=pj.A, J=pj.J, A_s=25400, J_s=2.0e6)
    trk = TrackerI2(n, [int(x) for x in np.round(th0)], lim)
    vt = np.zeros(n); vt[1] = v0 / TICK
    t_stop = 1000
    goal = np.round(th0)
    pd = None
    th, w = [], []
    for t in range(3500):
        if t % 10 == 0:
            ramp = th0 + vt * (t / 1000.0)
            if t < t_stop:
                if mech.startswith('tracker'):
                    g = np.array(trk.step_q([int(round(x * Q)) for x in ramp],
                                            [int(round(x * 0.01 * Q)) for x in vt], [TRACK] * n), float)
                else:
                    g = np.round(ramp)
            else:
                if mech == 'frozen goal':
                    g = goal
                elif mech.startswith('tracker'):
                    g = np.array(trk.step_q([0] * n, [0] * n, [BRAKE] * n), float)
                else:   # PATH_DECEL (spec B §5.4, Q16 rate)
                    if pd is None:
                        T = max(0.01, np.ceil(abs(vt[1]) / a_stop * 100) / 100)
                        pd = {'r': 65536, 'dec': int(np.ceil(65536 * 0.01 / T)), 'tau': t / 1000.0}
                    r_old = pd['r']
                    pd['r'] = max(0, pd['r'] - pd['dec'])
                    pd['tau'] += 0.01 * (r_old + pd['r']) / 131072.0
                    g = np.round(th0 + vt * pd['tau'])
            goal = g
        sv.step(goal, 1)
        th.append(sv.th.copy()); w.append(sv.w.copy())
    th = np.array(th); w = np.array(w)
    after = th[t_stop:, 1]
    wj = w[t_stop:, 1] * TICK
    mv = np.nonzero(np.abs(wj) > 0.02)[0]
    t_rest = int(mv.max()) + 1 if len(mv) else 0
    peak, final = after.max(), after[-1]
    _, a, jk, _ = M.motion_band(w[t_stop - 300:])
    tip = M.tool_xyz(th[[t_stop, t_stop + min(t_rest, len(after) - 1)]])
    return {'mech': mech, 'acc': acc, 'v0': v0, 'planner': planner,
            'dist_mrad': round(float((final - after[0]) * TICK * 1000), 1),
            'swing_back_mrad': round(float((peak - final) * TICK * 1000), 1),
            't_rest_ms': t_rest, 'peak_decel': round(float(np.abs(a[300:, 1]).max()), 1),
            'peak_jerk': round(float(np.abs(jk[300:, 1]).max())),
            'tip_mm': round(float(np.linalg.norm(tip[1] - tip[0]) * 1000), 1)}


def main():
    rows = []
    for planner in ('vc', 'none'):
        for v0 in (1.0, 2.0, 3.0, 4.0):
            for mech, acc, a_stop in (('frozen goal', 254, 0), ('frozen goal', 50, 0),
                                      ('tracker brake (stop limits)', 254, 0),
                                      ('tracker brake (normal limits)', 254, 0),
                                      ('PATH_DECEL A_STOP 5000', 254, 5000.0),
                                      ('PATH_DECEL A_STOP 25400', 254, 25400.0)):
                rows.append(one(mech, acc, v0, planner, a_stop or 5000.0))
                print(json.dumps(rows[-1]), flush=True)
    json.dump(rows, open(sys.argv[1], 'w'), indent=1)


if __name__ == '__main__':
    main()
