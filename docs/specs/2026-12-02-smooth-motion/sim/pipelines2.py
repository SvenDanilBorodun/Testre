"""Revision 2 co-simulation: the target generator exactly as the revised spec states it (REVIEW-CRITIC M2), the
revision-2 tracker (B1 brake in place, per-joint limits, band constraint), E0 (board interpolation, no tracker),
and the critic's extra conditions (Windows-like timing, leader noise, heavier joints).

Board target generator (spec text, RESEARCH.md §1.2 revision 2):
  * every frame is stamped on arrival in microseconds by the board's link task (`arrival_us`); the generator runs
    at `cycle start + GEN_OFFSET_US` and computes `age = now_us - arrival_us`;
  * a SETPOINT row frame (span_us > 0): while age < span + grace: target q + v_ff * age, v_t = v_ff (TRACK);
    afterwards BRAKE (the stream is stale: brake in place);
  * a SETPOINT rest frame (span_us = 0): target q, v_t = 0 (TRACK); once the joint has passed q while moving, the
    joint latches BRAKE until the next frame (never returns);
  * a TELEOP frame: while age <= tele_hold_us: target q (tele_mode 'brake') or q + v_ff * age ('extrap'),
    v_t = v_ff (TRACK); afterwards BRAKE (revision 2 recommends 'extrap' with 30 ms, tele_probe2.py);
  * E0 ('interp', no tracker): goal = q + v_ff * min(age, span) for a row frame, q otherwise.
Time is integer milliseconds for the servo; frame stamps keep microsecond precision.
"""
import math
import os
import sys

import numpy as np

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pipelines as P1  # noqa: E402  (sources, schedules and the revision-1 run, unchanged)
from servo import Servo, TICK  # noqa: E402
from tracker import Q  # noqa: E402
from tracker2 import BRAKE, TRACK, Limits2, TrackerI2  # noqa: E402

CS = P1.CS
ROW_US = 1_000_000.0 / 30.0
CYCLE_MS = 10
GEN_OFFSET_US = 1500          # the generator runs after the cycle's sync read (spec B §5.2 step 4)
TELEOP_STALE_US = 15_000
GOAL_LO, GOAL_HI = P1.GOAL_LO, P1.GOAL_HI


class Pipe2:
    def __init__(self, name, path, board, acc_reg, goal_speed, lim=None, grace_us=10_000, vff_alpha=0.5,
                 vff_deadband=0.0, join='blend07', tele_mode='brake', tele_hold_us=TELEOP_STALE_US):
        self.name, self.path, self.board = name, path, board
        # TELEOP stale rule: 'brake' = target q, v_t = v_ff until tele_hold_us, then BRAKE (the critic's literal
        # B1 rule at 15 ms); 'extrap' = target q + v_ff * age, v_t = v_ff until tele_hold_us, then BRAKE
        self.tele_mode, self.tele_hold_us = tele_mode, tele_hold_us
        self.acc_reg, self.goal_speed, self.lim = acc_reg, goal_speed, lim
        self.grace_us, self.vff_alpha, self.vff_deadband, self.join = grace_us, vff_alpha, vff_deadband, join


class Cond:
    """The critic's extra conditions; defaults are revision 1's."""

    def __init__(self, name='base', tick_jitter_ms=1.0, relay_jitter_ms=0.5, relay_gap_p=0.0, leader_noise=0.5,
                 heavy=False, usb_ms=1.0, usb_exp_ms=0.5):
        self.name, self.tick_jitter_ms, self.relay_jitter_ms = name, tick_jitter_ms, relay_jitter_ms
        self.relay_gap_p, self.leader_noise, self.heavy = relay_gap_p, leader_noise, heavy
        self.usb_ms, self.usb_exp_ms = usb_ms, usb_exp_ms


CONDS = {
    'base': Cond('base'),
    'windows': Cond('windows', tick_jitter_ms=3.0, relay_jitter_ms=2.0, relay_gap_p=0.02, usb_exp_ms=1.5),
    'noise2': Cond('noise2', leader_noise=2.0),
    'heavy': Cond('heavy', heavy=True),
}


class ScheduleNR(CS.Schedule):
    """M8(d): the next row through a method, never through `queue` internals."""

    def next_row(self):
        """The row that will be executed at the next tick, or None (call after `step` popped row e - 1)."""
        r = self.queue.get(self.e)
        return None if r is None else np.asarray(r, float)


def make_schedule(join):
    lim = CS.clamp_limits({'aggregate_new_weight': 1.0} if join == 'latest' else {})
    return ScheduleNR(lim, 50, 5, 0.0)


def servo_params(skw, heavy):
    p = dict(skw)
    if heavy:                       # joints 2 and 3 (STS3250 carrying the arm): softer, slower (critic's variant)
        wn = np.full(5, p['wn']); wn[1:3] *= 0.7
        zeta = np.full(5, p['zeta']); zeta[1:3] /= 0.7
        am = np.full(5, p['am']); am[1:3] = 15.0 / TICK
        p.update(wn=wn, zeta=zeta, am=am)
    return p


def run(pipe, src, sc, mode, seed, skw, planner='vc', cond=None, stop_at_ms=None, stop_kind=None,
        relay_stalls=None, link_dead_at_ms=None):
    """mode 'infer' or 'tele'.  stop_kind: 'hold_commanded' (frozen goal) | 'brake' (tracker BRAKE) applied at
    stop_at_ms; link_dead_at_ms: from then on nothing reaches the board (engine/relay dead)."""
    cond = cond or CONDS['base']
    rng = np.random.default_rng(seed)
    n = 5
    a0 = np.asarray(src.action[0], float)
    th0 = a0 + (sc.start_offset if sc.start_offset is not None else 0.0)
    sv = Servo(n, th0, acc_reg=pipe.acc_reg, goal_speed=pipe.goal_speed, planner=planner,
               **servo_params(skw, cond.heavy))
    goal = np.round(th0)
    trk = TrackerI2(n, [int(x) for x in np.round(th0)], pipe.lim) if pipe.board == 'track' else None
    T_end = int((sc.dur_s or (len(src.action) / 30.0 + 2.0)) * 1000)
    sched = make_schedule(pipe.join) if mode == 'infer' else None
    pending, executed, adoptions = [], [], []
    obs_count, next_tick = 0, 0.0
    next_relay = rng.uniform(0, 10)
    tele_prev, tele_v = None, None
    inflight = []
    # newest frame at the board: q, v_ff (ticks/s), span_us, kind ('row' | 'rest' | 'tele'), arrival_us
    fr = {'q': np.round(th0), 'v': np.zeros(n), 'span': 0.0, 'kind': 'rest', 'arr': -1e12}
    latch = [False] * n
    board_phase = int(rng.integers(0, 10))
    pending_goal = None
    stopped = False
    ends = None
    rec_t, rec_th, rec_w, rec_goal, rec_law = [], [], [], [], []
    last_g = goal.copy()
    relay_stalls = relay_stalls or ()

    def send(t_ms, q, vff, span_us, kind):
        if link_dead_at_ms is not None and t_ms >= link_dead_at_ms:
            return
        lat = cond.usb_ms + rng.exponential(cond.usb_exp_ms)
        inflight.append((t_ms + lat, np.asarray(q, float), np.asarray(vff, float), span_us, kind))

    for t in range(T_end):
        dead = link_dead_at_ms is not None and t >= link_dead_at_ms
        # ---------------------------------------------------------------- engine (inference, 30 Hz)
        if mode == 'infer' and t >= next_tick and ends is None and not dead:
            st = P1._in_stall(t, sc.stalls)
            if st is not None:
                next_tick = st
            else:
                arrived = [p for p in pending if p[0] <= t]
                pending = [p for p in pending if p[0] > t]
                before = sched.counters['adopted']
                r = sched.step(t / 1000.0, [(p[1], p[2], p[3]) for p in arrived], True)
                if sched.counters['adopted'] > before:
                    adoptions.append(t)
                if r.end is not None:
                    ends = (t, r.end)
                if r.ticket is not None:
                    rows = src.chunk(r.ticket.obs_e).astype(np.float32)
                    rtt = sc.rtt_med * math.exp(rng.normal(0, sc.rtt_sig))
                    for k, extra in sc.spikes:
                        if obs_count == k:
                            rtt += extra
                    obs_count += 1
                    pending.append((t + rtt * 1000.0, r.ticket.seq, r.ticket.obs_e, rows))
                if r.action is not None:
                    row = np.asarray(r.action, float)
                    executed.append((t, sched.e - 1, row))
                    if pipe.path == 'direct30':
                        nxt = sched.next_row()
                        if nxt is None:
                            send(t, row, np.zeros(n), 0.0, 'rest')
                        else:
                            send(t, row, (nxt - row) / (ROW_US / 1e6), ROW_US, 'row')
                next_tick = next_tick + ROW_US / 1000.0 + rng.normal(0, cond.tick_jitter_ms)
        # ---------------------------------------------------------------- relay (arm link, 100 Hz)
        if t >= next_relay and not dead:
            stl = P1._in_stall(t, tuple(sc.relay_stalls) + tuple(relay_stalls))
            if stl is not None:
                next_relay = stl
            else:
                if mode == 'tele':
                    q = np.round(src.leader(t / 1000.0) + rng.normal(0, cond.leader_noise, n))
                    if tele_prev is not None:
                        raw = (q - tele_prev[0]) / max(1e-3, (t - tele_prev[1]) / 1000.0)
                        if pipe.vff_deadband > 0:
                            raw = np.where(np.abs(q - tele_prev[0]) <= pipe.vff_deadband, 0.0, raw)
                        tele_v = raw if tele_v is None else (1 - pipe.vff_alpha) * tele_v + pipe.vff_alpha * raw
                    tele_prev = (q, t)
                    send(t, q, tele_v if tele_v is not None else np.zeros(n), 0.0, 'tele')
                elif pipe.path == 'lin100' and executed:
                    tk, _, rk = executed[-1]
                    nxt = sched.next_row()
                    s = min(max((t - tk) / (ROW_US / 1000.0), 0.0), 1.0)
                    if nxt is None:
                        send(t, rk, np.zeros(n), 0.0, 'tele')
                    else:
                        send(t, rk + (nxt - rk) * s, (nxt - rk) / (ROW_US / 1e6), 0.0, 'tele')
                gap = 10.0 * (rng.geometric(1 - cond.relay_gap_p) - 1) if cond.relay_gap_p > 0 else 0.0
                next_relay = next_relay + 10.0 + rng.normal(0, cond.relay_jitter_ms) + gap
        # ---------------------------------------------------------------- USB arrivals (link task stamps µs)
        if inflight:
            keep = []
            for item in inflight:
                if item[0] <= t:
                    if item[0] * 1000.0 >= fr['arr']:
                        fr = {'q': item[1], 'v': item[2], 'span': item[3], 'kind': item[4], 'arr': item[0] * 1000.0}
                        latch = [False] * n
                else:
                    keep.append(item)
            inflight = keep
        # ---------------------------------------------------------------- board cycle
        law = None
        if (t - board_phase) % CYCLE_MS == 0:
            now_us = t * 1000.0 + GEN_OFFSET_US
            age = now_us - fr['arr']
            if stop_at_ms is not None and t >= stop_at_ms:
                stopped = True
            if pipe.board == 'direct':
                g = np.round(fr['q']) if not (stopped and stop_kind == 'hold_measured') else np.round(sv.th)
                if stopped and stop_kind == 'hold_commanded':
                    g = last_g
            elif pipe.board == 'interp':
                if stopped and stop_kind == 'hold_commanded':
                    g = last_g
                elif fr['kind'] == 'row':
                    g = np.round(fr['q'] + fr['v'] * min(max(age, 0.0), fr['span']) / 1e6)
                else:
                    g = np.round(fr['q'])
            else:
                laws = [TRACK] * n
                tgt = np.asarray(fr['q'], float)
                vt = np.zeros(n)
                if stopped:
                    if stop_kind == 'hold_commanded':
                        laws = None
                    else:
                        laws = [BRAKE] * n
                elif fr['kind'] == 'row':
                    if age < fr['span'] + pipe.grace_us:
                        tgt = fr['q'] + fr['v'] * max(age, 0.0) / 1e6
                        vt = fr['v']
                    else:
                        laws = [BRAKE] * n
                elif fr['kind'] == 'tele':
                    if age <= pipe.tele_hold_us:
                        vt = fr['v']
                        if pipe.tele_mode == 'extrap':
                            tgt = fr['q'] + fr['v'] * max(age, 0.0) / 1e6
                    else:
                        laws = [BRAKE] * n
                else:   # rest frame: go to q and stop; never return after passing it
                    for j in range(n):
                        e = tgt[j] * Q - trk.p[j]
                        if latch[j] or (trk.v[j] != 0 and (e > 0) != (trk.v[j] > 0) and abs(trk.v[j]) > Q // 4):
                            latch[j] = True
                            laws[j] = BRAKE
                if laws is None:
                    g = last_g
                else:
                    tq = [int(round(x * Q)) for x in np.clip(tgt, GOAL_LO, GOAL_HI)]
                    vq = [int(round(x * CYCLE_MS / 1000.0 * Q)) for x in np.clip(vt, -32767, 32767)]
                    g = np.array(trk.step_q(tq, vq, laws), float)
                    law = max(laws)
            g = np.clip(g, GOAL_LO, GOAL_HI)
            last_g = g
            pending_goal = (t + 3, g)
        if pending_goal is not None and pending_goal[0] <= t:
            goal = pending_goal[1]
            pending_goal = None
        sv.step(goal, 1)
        rec_t.append(t); rec_th.append(sv.th.copy()); rec_w.append(sv.w.copy()); rec_goal.append(goal.copy())
        rec_law.append(-1 if law is None else law)
    return {'t': np.asarray(rec_t), 'th': np.asarray(rec_th), 'w': np.asarray(rec_w), 'goal': np.asarray(rec_goal),
            'law': np.asarray(rec_law), 'executed': executed, 'adoptions': adoptions, 'ends': ends,
            'counters': dict(sched.counters) if sched else None}


# ----------------------------------------------------------------------------- the per-joint envelope (M5)
# Per joint (j1 … j5): max over the three SO-100 datasets of the teleop p99.9, x 1.25, rounded up (out/
# envelope_per_joint.json, `envelope_per_joint.py`); V capped at the Goal_Speed cap.  Ticks/s^k.
def limits_per_joint(n=5, **over):
    import json
    env = json.load(open(os.path.join(HERE, 'out', 'envelope_per_joint.json')))
    lim = dict(V=env['V_ticks'][:n], A=env['A_ticks'][:n], J=env['J_ticks'][:n],
               A_s=[25400.0] * n, J_s=[2.0e6] * n)
    lim.update(over)
    return Limits2(n, **lim)


def limits_uniform(n=5):
    return Limits2(n, V=2840, A=20000, J=1.0e6, A_s=25400, J_s=2.0e6)
