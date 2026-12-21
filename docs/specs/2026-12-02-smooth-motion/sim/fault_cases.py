"""Fault and timing cases through the full pipeline (perfect policy on one SO-100 episode, normal cloud timing):

  stream_stop   the engine stops at t0 (a NaN chunk ends the run, or the PC/arm link dies: the board receives
                nothing more; for SETPOINT the link watchdog only latches at +1.0 s and keeps the goal).
  far_jump      from step e_j on, the model's rows for joint 1 jump by +1.0 rad (and stay there).
  blocked       joint 2 meets an obstacle (a hand): its angle cannot pass theta_b; the goal keeps advancing.
                Reported: how far the goal runs ahead (the servo pushes with up to its torque limit) and when
                spec B's tracking stop (|goal - present| > 300 ticks with progress < 50 ticks/s for 50 cycles)
                would trip.
Usage: python -I fault_cases.py <so100 parquet> <out.json>
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import metrics as M  # noqa: E402
import pipelines as P  # noqa: E402
import run_compare as R  # noqa: E402
import world as W  # noqa: E402
from servo import Servo, TICK  # noqa: E402

PIPES = [
    P.Pipe('C: direct 30Hz, Acc50 (spec C/Q10)', 'direct30', 'direct', 50, 2840),
    P.Pipe('LR: direct 30Hz, Acc254', 'direct30', 'direct', 254, 0),
    P.Pipe('E2: rows + board interp + tracker, Acc254', 'direct30', 'track', 254, 2840, lim=R.LIM),
    P.Pipe('E2: rows + board interp + tracker, Acc150', 'direct30', 'track', 150, 2840, lim=R.LIM),
]


class StopAfter(P.PerfectPolicy):
    def __init__(self, action, obs_stop):
        super().__init__(action)
        self.obs_stop = obs_stop

    def chunk(self, obs_e):
        c = super().chunk(obs_e)
        if obs_e >= self.obs_stop:
            c = c.copy(); c[3, 0] = np.nan            # a non-finite chunk: the schedule ends the run
        return c


class FarJump(P.PerfectPolicy):
    def __init__(self, action, e_jump):
        super().__init__(action)
        self.e_jump = e_jump

    def chunk(self, obs_e):
        c = super().chunk(obs_e).copy()
        idx = np.arange(obs_e, obs_e + 50)
        c[idx >= self.e_jump, 0] += 1.0 / TICK
        return c


class BlockedServo(Servo):
    theta_b = None
    j = 1

    def step(self, goal_ticks, n_sub):
        for _ in range(n_sub):
            super().step(goal_ticks, 1)
            if self.theta_b is not None and self.th[self.j] > self.theta_b:
                self.th[self.j] = self.theta_b
                self.w[self.j] = min(self.w[self.j], 0.0)
        return self.th


def tracking_trip(goal, th, w, j, start_ms):
    """spec B appendix protocol §7.2 evaluated each 10 ms on the trace (joint j)."""
    cnt = 0
    for t in range(start_ms, len(goal), 10):
        e = goal[t, j] - th[t, j]
        prog = np.sign(e) * w[t, j]
        if abs(e) > 300 and prog < 50:
            cnt += 1
            if cnt >= 50:
                return t
        else:
            cnt = 0
    return None


def main():
    ep = W.so100_episodes(sys.argv[1], eps=[1])[0]
    skw = R.SERVOS['nominal']
    sc = R.SCENARIOS['normal']
    res = []
    for pp in PIPES:
        # stream stop
        out = P.run(pp, StopAfter(ep['action'], 120), sc, 'infer', 5, servo_kw=skw)
        t_end = out['ends'][0] if out['ends'] else None
        w = out['w'] * TICK
        after = slice(t_end, None)
        th = out['th']
        rest = np.nonzero(np.max(np.abs(w[after]), axis=1) > 0.02)[0]
        t_rest = int(rest.max()) + 1 if len(rest) else 0
        travel = float(np.max(np.linalg.norm((th[t_end:t_end + t_rest + 1] - th[t_end]) * TICK, axis=1))) \
            if t_rest else 0.0
        _, a, j, _ = M.motion_band(out['w'][t_end - 100:])
        tip = M.tool_xyz(th[[t_end, min(t_end + t_rest, len(th) - 1)]])
        res.append({'case': 'stream_stop', 'pipe': pp.name, 'end': out['ends'][1] if out['ends'] else None,
                    't_rest_ms': t_rest, 'travel_rad': travel, 'tip_travel_mm': float(np.linalg.norm(tip[1] - tip[0]) * 1000),
                    'v_at_stop': float(np.abs(w[t_end]).max()), 'peak_decel': float(np.abs(a[100:]).max()),
                    'peak_jerk': float(np.abs(j[100:]).max())})
        # far jump
        out = P.run(pp, FarJump(ep['action'], 150), sc, 'infer', 6, servo_kw=skw)
        ex = out['executed']
        tj = next(t for (t, e, r) in ex if e >= 150)
        wj = out['w'][:, 0] * TICK
        _, a, j, _ = M.motion_band(out['w'])
        win = slice(tj, tj + 1500)
        g = out['goal'][:, 0]
        arrive = np.nonzero(np.abs(out['th'][win, 0] - (out['goal'][tj + 1400, 0])) < 0.05 / TICK)[0]
        res.append({'case': 'far_jump +1 rad j1', 'pipe': pp.name, 'v_peak': float(np.abs(wj[win]).max()),
                    'a_peak': float(np.abs(a[win, 0]).max()), 'j_peak': float(np.abs(j[win, 0]).max()),
                    'goal_step_peak_rad_s': float(np.abs(np.diff(g[tj:tj + 1500:10])).max() * TICK / 0.01),
                    't_to_50mrad_ms': int(arrive[0]) if len(arrive) else None})
        # blocked joint 2: obstacle 0.15 rad ahead of where the arm is at step 100
        out0 = P.run(pp, P.PerfectPolicy(ep['action']), sc, 'infer', 7, servo_kw=skw)
        t100 = next(t for (t, e, r) in out0['executed'] if e >= 100)
        th_b = out0['th'][t100, 1] + 0.05 / TICK

        class B(BlockedServo):
            theta_b = th_b
        orig = P.Servo
        P.Servo = B
        try:
            out = P.run(pp, P.PerfectPolicy(ep['action']), sc, 'infer', 7, servo_kw=skw)
        finally:
            P.Servo = orig
        hit = np.nonzero(out['th'][:, 1] >= th_b - 0.5)[0]
        t_hit = int(hit[0]) if len(hit) else None
        if t_hit is not None:
            gap = (out['goal'][t_hit:, 1] - out['th'][t_hit:, 1]) * TICK
            trip = tracking_trip(out['goal'], out['th'], out['w'], 1, t_hit)
            res.append({'case': 'blocked j2', 'pipe': pp.name, 'impact_v': float(abs(out0['w'][t_hit, 1]) * TICK),
                        'goal_ahead_after_200ms_rad': float(gap[200]) if len(gap) > 200 else None,
                        'goal_ahead_max_rad': float(gap.max()),
                        'tracking_stop_trip_ms_after_contact': (trip - t_hit) if trip else None})
        print(json.dumps(res[-3:]), flush=True)
    json.dump({'episode': ep['name'], 'rows': res}, open(sys.argv[2], 'w'), indent=1)


if __name__ == '__main__':
    main()
