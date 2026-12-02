"""REVIEW-CRITIC B1, before and after: what the arm does when the stream stops while it moves.

(i)   a target moving at v (0.5 … 4 rad/s, joint 2 near HOME) freezes; servo in the loop, planners vc and none:
        before  rev-1 tracker, target frozen, v_t = 0 (the revision-1 spec)
        after   rev-2 tracker BRAKE (target = own position every cycle) at the stop limits, and at the normal limits
        E0 / direct: the goal freezes at the last value (servo planner / inner loop only), Acc 254 and Acc 50
      Reported per case: how far the ARM travels past the last commanded position, how far it then swings back,
      where it rests relative to that position, the time to rest, the peak deceleration.
(ii)  teleop: a 0.25 s relay stall at the fastest moment of each of 6 SO-100 episodes (the critic's case), and a
      1.2 s stall (the relay dies; TELEOP's stream watchdog latches at 1.0 s).
(iii) inference holds: the 'slow' round trips (holds), perfect policy and ACT chunks.
(iv)  inference link loss: nothing reaches the board from the fastest moment of each episode on.
For (ii)-(iv): excursion of the arm beyond the point where it finally rests, in the direction it was moving
(= the swing-back), and the travel from the stall moment to the rest point; worst joint per event.
Usage: python -I b1_probe.py <so100 parquet> <act npz> <out.json>
"""
import json
import os
import sys

import numpy as np

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import metrics as M  # noqa: E402
import pipelines as P1  # noqa: E402
import pipelines2 as P2  # noqa: E402
import run_compare as R  # noqa: E402
import world as W  # noqa: E402
from servo import Servo, TICK  # noqa: E402
from tracker import Limits, Q, TrackerI  # noqa: E402
from tracker2 import BRAKE, TRACK, Limits2, TrackerI2  # noqa: E402

SKW = R.SERVOS['nominal']
PLANNERS = ('vc', 'none')
HOME = np.array([0.0, 0.64, 0.64, 0.0, 0.0])


def isolated(v_rad, kind, acc, planner):
    n = 5
    th0 = 2048.0 + HOME / TICK
    th0[1] -= 1.0 * v_rad / TICK                       # one second of ramp ends near HOME
    sv = Servo(n, th0, acc_reg=acc, goal_speed=2840, planner=planner, **SKW)
    r1 = TrackerI(n, [int(x) for x in np.round(th0)], Limits(V=2840, A=20000, J=1.0e6))
    stop_lim = kind == 'after-stop'
    r2 = TrackerI2(n, [int(x) for x in np.round(th0)],
                   Limits2(n, V=2840, A=20000, J=1.0e6, A_s=25400 if stop_lim else 20000,
                           J_s=2.0e6 if stop_lim else 1.0e6, lo=0, hi=4095))
    vt = np.zeros(n); vt[1] = v_rad / TICK
    t_stop = 1000
    goal = np.round(th0)
    th, w = [], []
    last = None
    for t in range(2500):
        if t % 10 == 0:
            ramp = th0 + vt * min(t, t_stop) / 1000.0
            moving = t < t_stop
            if kind in ('E0/direct',):
                g = np.round(ramp)
            elif kind == 'before':
                if moving:
                    g = np.array(r1.step_q([int(round(x * Q)) for x in ramp], [int(round(x * 0.01 * Q)) for x in vt]), float)
                else:
                    g = np.array(r1.step_q([int(round(x * Q)) for x in ramp], [0] * n), float)
            else:
                laws = [TRACK] * n if moving else [BRAKE] * n
                g = np.array(r2.step_q([int(round(x * Q)) for x in ramp], [int(round(x * 0.01 * Q)) for x in vt],
                                       laws), float)
            goal = g
        sv.step(goal, 1)
        th.append(sv.th[1]); w.append(sv.w[1])
    th = np.array(th); w = np.array(w) * TICK
    last_cmd = th0[1] + vt[1] * t_stop / 1000.0
    after = th[t_stop:]
    peak = after.max()
    final = after[-1]
    mv = np.nonzero(np.abs(w[t_stop:]) > 0.02)[0]
    _, a, _, _ = M.motion_band(np.array(w)[:, None] / TICK)
    return {'v0': v_rad, 'kind': kind, 'acc': acc, 'planner': planner,
            'past_last_cmd_mrad': round((peak - last_cmd) * TICK * 1000, 1),
            'swing_back_mrad': round((peak - final) * TICK * 1000, 1),
            'rest_vs_last_cmd_mrad': round((final - last_cmd) * TICK * 1000, 1),
            't_rest_ms': int(mv.max()) + 1 if len(mv) else 0,
            'peak_decel': round(float(np.abs(a[t_stop:, 0]).max()), 1)}


def excursions(out, t0, t1):
    """Worst joint: travel from t0 to the rest point and the swing-back beyond the rest point (toward the motion)."""
    th = out['th']
    pre, at, settle = th[max(t0 - 30, 0)], th[t0], th[min(t1, len(th)) - 1]
    s = np.sign(at - pre)
    win = th[t0:t1]
    swing = (s * (win - settle)).max(0) * TICK * 1000
    travel = np.abs(settle - at) * TICK * 1000
    j = int(np.argmax(swing))
    tip = M.tool_xyz(np.vstack([win[np.argmax(s[j] * win[:, j])], settle]))
    return {'swing_back_mrad': float(swing[j]), 'travel_mrad': float(travel.max()),
            'swing_tip_mm': float(np.linalg.norm(tip[0] - tip[1]) * 1000),
            'v0_rad_s': float(np.abs(out['w'][t0]).max() * TICK)}


def fastest_time(src):
    ts = np.arange(0.5, src.t_end - 1.5, 0.01)
    sp = np.array([np.abs(src.leader_v(t)).max() for t in ts]) * TICK
    return float(ts[int(np.argmax(sp))])


def main():
    so100, act, out_path = sys.argv[1:4]
    res = {'isolated': [], 'teleop_stall': {}, 'holds': {}, 'link_loss': {}}
    for planner in ('vc', 'none'):
        for v in (0.5, 1.0, 2.0, 3.0, 4.0):
            for kind, acc in (('before', 254), ('after-stop', 254), ('after-normal', 254), ('E0/direct', 254),
                              ('E0/direct', 50)):
                res['isolated'].append(isolated(v, kind, acc, planner))
    eps = W.so100_episodes(so100, eps=list(range(6)))
    lim2 = P2.limits_uniform()
    pj = P2.limits_per_joint()
    final = dict(tele_mode='extrap', tele_hold_us=30_000, vff_alpha=0.5)
    TEL = {
        'T-C (direct, Acc50)': ('p2', P2.Pipe2('T-C', 'relay', 'direct', 50, 2840)),
        'T-0 (direct, Acc254)': ('p2', P2.Pipe2('T-0', 'relay', 'direct', 254, 2840)),
        'T-E rev1 (tracker, frozen target)': ('p1', P1.Pipe('T-E1', 'relay', 'track', 254, 2840,
                                                              lim=Limits(V=2840, A=20000, J=1.0e6), vff='diff')),
        'T-E rev2 (tracker, brake in place)': ('p2', P2.Pipe2('T-E2', 'relay', 'track', 254, 2840, lim=lim2)),
        'T-E rev2 final (extrap 30 ms, per-joint)': ('p2', P2.Pipe2('T-E2f', 'relay', 'track', 254, 2840,
                                                                              lim=pj, **final)),
    }
    for planner, stall_s in ((pl, st) for pl in PLANNERS for st in (0.25, 1.2)):
        for name, (kind, pp) in TEL.items():
            rows = []
            for i, ep in enumerate(eps):
                src = P1.Leader(ep['action'])
                tf = fastest_time(src)
                t0, t1 = int(tf * 1000), int((tf + stall_s) * 1000)
                if kind == 'p1':
                    sc = P1.Scenario('stall', relay_stalls=((tf, stall_s),))
                    pp.planner = planner
                    out = P1.run(pp, src, sc, 'tele', 7 + i, servo_kw=SKW)
                else:
                    out = P2.run(pp, src, P1.Scenario('stall'), 'tele', 7 + i, SKW, planner=planner,
                                 relay_stalls=((tf, stall_s),))
                r = excursions(out, t0, t1)
                _, a, j, _ = M.motion_band(out['w'])
                r['after_acc_peak'] = float(np.abs(a[t1:t1 + 400]).max())
                r['after_jerk_peak'] = float(np.abs(j[t1:t1 + 400]).max())
                rows.append(r)
            res['teleop_stall'][f'{planner} {stall_s}s {name}'] = rows
        print('teleop stall', planner, stall_s, 'done', flush=True)
    acts, _ = W.act_streams(act)
    INF = {
        'C (direct, Acc50)': ('p2', P2.Pipe2('C', 'direct30', 'direct', 50, 2840)),
        'lin100 (Acc254)': ('p1', P1.Pipe('lin100', 'lin100', 'direct', 254, 2840)),
        'E0 (board interp, Acc254)': ('p2', P2.Pipe2('E0', 'direct30', 'interp', 254, 2840)),
        'E2 rev1 (tracker, frozen target)': ('p1', P1.Pipe('E2', 'direct30', 'track', 254, 2840,
                                                             lim=Limits(V=2840, A=20000, J=1.0e6))),
        'E2 rev2 (tracker, brake in place)': ('p2', P2.Pipe2('E2', 'direct30', 'track', 254, 2840, lim=lim2)),
        'E2 rev2 final (per-joint)': ('p2', P2.Pipe2('E2f', 'direct30', 'track', 254, 2840, lim=pj)),
    }
    sc = R.SCENARIOS['slow']
    for planner, (name, (kind, pp)) in ((pl, it) for pl in PLANNERS for it in INF.items()):
        rows = []
        for i, src in enumerate([P1.PerfectPolicy(e['action']) for e in eps] + [P1.ActPolicy(s) for s in acts]):
            pp.planner = planner
            out = (P1.run(pp, src, sc, 'infer', 1000 + i, servo_kw=SKW) if kind == 'p1'
                   else P2.run(pp, src, sc, 'infer', 1000 + i, SKW, planner=planner))
            ts = np.array([e[0] for e in out['executed']])
            for k in range(len(ts) - 1):
                if ts[k + 1] - ts[k] > 60:
                    rows.append(excursions(out, int(ts[k]), int(ts[k + 1])))
        res['holds'][f'{planner} {name}'] = rows
        # link loss at the fastest moment (perfect policy): nothing reaches the board afterwards
        ll = []
        for i, ep in enumerate(eps):
            src = P1.PerfectPolicy(ep['action'])
            lead = P1.Leader(ep['action'])
            tf = fastest_time(lead) + 0.4                 # + the first-chunk wait at normal timing
            t0 = int(tf * 1000)
            if kind == 'p1':   # revision-1 run: an engine stall longer than the window = nothing reaches the board
                scn = P1.Scenario('dead', rtt_med=0.30, rtt_sig=0.30, stalls=((tf, 3.0),))
                out = P1.run(pp, src, scn, 'infer', 2000 + i, servo_kw=SKW)
            else:
                out = P2.run(pp, src, R.SCENARIOS['normal'], 'infer', 2000 + i, SKW, planner=planner,
                             link_dead_at_ms=t0)
            ll.append(excursions(out, t0, t0 + 1500))
        res['link_loss'][f'{planner} {name}'] = ll
        print('inference', planner, name, 'done', flush=True)
    json.dump(res, open(out_path, 'w'), indent=1)


if __name__ == '__main__':
    main()
