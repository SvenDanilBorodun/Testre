"""Co-simulation of one run: engine (Cloud-Inferenz schedule or teleop leader) -> arm-link relay -> USB ->
board (100 Hz, integer) -> bus -> servo model (1 kHz).  Time is integer milliseconds.

Pipelines are named `<source path>/<board>/<servo regs>`; see PIPES at the bottom and RESEARCH.md §3.
"""
import math
import os
import sys

import numpy as np
from scipy.interpolate import PchipInterpolator

sys.dont_write_bytecode = True        # never leave __pycache__ in the repository's source folders
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, 'physical_ai_tools/physical_ai_server/physical_ai_server/inference'))
import cloud_schedule as CS  # noqa: E402  (the shipped schedule, unchanged)
from servo import Servo, TICK  # noqa: E402
from tracker import Limits, TrackerI, TrackerRuckig, Q  # noqa: E402

ROW_MS = 1000.0 / 30.0
CYCLE_MS = 10
GOAL_LO, GOAL_HI = 128, 4095 - 128        # spec B per-cycle command clamp (m = 128)


class Pipe:
    def __init__(self, name, path, board, acc_reg, goal_speed, join='blend07', vff='frame', lim=None,
                 planner='vc'):
        self.name, self.path, self.board = name, path, board
        self.acc_reg, self.goal_speed, self.join, self.vff = acc_reg, goal_speed, join, vff
        self.lim = lim or Limits()
        self.planner = planner


# ----------------------------------------------------------------------------- chunk joining variants

class XfadeSchedule(CS.Schedule):
    """Like the shipped schedule, but an overlapping row ts is blended with a weight that ramps from w0 at the
    next executed step to 1.0 K steps later (a soft cross-fade, the RTC soft-mask idea without inpainting)."""
    K = 6
    W0 = 0.15

    def _adopt(self, seq, obs_e, actions, now):
        t = self.inflight
        if t is None or seq != t.seq or obs_e != t.obs_e or actions is None or seq == self.pre_hold_seq:
            return super()._adopt(seq, obs_e, actions, now)
        a = np.asarray(actions)
        if a.dtype != np.float32 or a.shape != (self.n_expected, self.dim):
            return 'malformed'
        if not np.all(np.isfinite(a)):
            return 'nonfinite'
        for i in range(a.shape[0]):
            ts = obs_e + i
            if ts < self.e:
                continue
            old = self.queue.get(ts)
            if old is None:
                self.queue[ts] = a[i].copy()
            else:
                w = min(1.0, self.W0 + (1.0 - self.W0) * (ts - self.e) / self.K)
                self.queue[ts] = ((1.0 - w) * old + w * a[i]).astype(np.float32)
        self.inflight = None
        self.last_adopt = now
        self.counters['adopted'] += 1
        return 'adopted'


def make_schedule(join, start):
    lim = CS.clamp_limits({'aggregate_new_weight': 1.0} if join == 'latest' else {})
    cls = XfadeSchedule if join == 'xfade' else CS.Schedule
    return cls(lim, 50, 5, start)


# ----------------------------------------------------------------------------- the run

class Scenario:
    def __init__(self, name, rtt_med=0.30, rtt_sig=0.30, spikes=(), stalls=(), relay_stalls=(),
                 start_offset=None, tick_jitter_ms=1.0, relay_jitter_ms=0.5, dur_s=None):
        self.name, self.rtt_med, self.rtt_sig = name, rtt_med, rtt_sig
        self.spikes = spikes            # [(obs number, extra s)]
        self.stalls = stalls            # engine stalls [(t0 s, dur s)]
        self.relay_stalls = relay_stalls
        self.start_offset = start_offset  # ticks added to the arm's start pose (far first action)
        self.tick_jitter_ms, self.relay_jitter_ms, self.dur_s = tick_jitter_ms, relay_jitter_ms, dur_s


def _in_stall(t_ms, stalls):
    for t0, d in stalls:
        if t0 * 1000 <= t_ms < (t0 + d) * 1000:
            return (t0 + d) * 1000
    return None


def run(pipe, src, sc, mode, seed, servo_kw=None, stop_at_ms=None, stop_kind=None):
    """mode 'infer' (src has .chunk(obs_e) -> (50,5) ticks and .action) or 'tele' (src has .leader(t_s)).
    Returns a dict of traces (ms resolution)."""
    rng = np.random.default_rng(seed)
    servo_kw = dict(servo_kw or {})
    n = 5
    a0 = np.asarray(src.action[0], float)
    th0 = a0 + (sc.start_offset if sc.start_offset is not None else 0.0)
    sv = Servo(n, th0, acc_reg=pipe.acc_reg, goal_speed=pipe.goal_speed, planner=pipe.planner, **servo_kw)
    goal = np.round(th0)
    tracker = None
    if pipe.board == 'track':
        tracker = TrackerI(n, [int(x) for x in np.round(th0)], pipe.lim)
    elif pipe.board == 'ruckig':
        tracker = TrackerRuckig(n, np.round(th0), pipe.lim)
    T_end = int((sc.dur_s or (len(src.action) / 30.0 + 2.0)) * 1000)

    # engine state
    sched = make_schedule(pipe.join, 0.0) if mode == 'infer' else None
    next_tick = 0.0
    if mode == 'te':
        next_tick = 200.0
    pending = []                        # (arrival_ms, seq, obs_e, rows)
    executed = []                       # (t_ms, e, row)
    obs_count = 0
    # relay state
    next_relay = rng.uniform(0, 10)
    lrbuf = []                          # LeRobot ActionInterpolator emissions [(t_ms, row)]
    tele_prev, tele_v = None, None
    prev_row = None
    # link
    inflight_sp = []                    # (arrive_ms, q_ticks(float), vff ticks/s or None)
    sp = (np.round(th0), None, -1e9)    # newest setpoint at the board: (q, vff, arrival_ms)
    board_phase = int(rng.integers(0, 10))
    pending_goal = None                 # (apply_ms, goal)
    stopped = False
    rec = {'t': [], 'th': [], 'w': [], 'goal': [], 'cmd': []}
    ends = None
    last_cmd = np.round(th0)
    adoptions = []

    def send(t_ms, q, vff):
        lat = 1.0 + rng.exponential(0.5)
        inflight_sp.append((t_ms + lat, np.asarray(q, float), vff))

    for t in range(T_end):
        # ------------------------------------------------ engine (local temporal ensembling, no latency)
        if mode == 'te' and t >= next_tick:
            e_te = len(executed)
            if e_te < src.n_rows:
                row = src.row(e_te)
                executed.append((t, e_te, row))
                if pipe.path == 'direct30':
                    nxt = src.row(e_te + 1) if e_te + 1 < src.n_rows else row
                    send(t, row, (nxt - row) / (ROW_MS / 1000.0))
                prev_row = row
            next_tick = next_tick + ROW_MS + rng.normal(0, sc.tick_jitter_ms)
        # ------------------------------------------------ engine (inference)
        if mode == 'infer' and t >= next_tick and ends is None:
            st = _in_stall(t, sc.stalls)
            if st is not None:
                next_tick = st
            else:
                now = t / 1000.0
                arrived = [p for p in pending if p[0] <= t]
                pending = [p for p in pending if p[0] > t]
                chunks = [(p[1], p[2], p[3]) for p in arrived]
                before = sched.counters['adopted']
                r = sched.step(now, chunks, True)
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
                        nxt = sched.queue.get(sched.e)
                        send(t, row, (nxt - row) / (ROW_MS / 1000.0) if nxt is not None else np.zeros(n))
                    elif pipe.path == 'lrinterp3':
                        base = prev_row if prev_row is not None else row
                        lrbuf = [(t + i * ROW_MS / 3.0, base + (row - base) * (i + 1) / 3.0) for i in range(3)]
                    prev_row = row
                next_tick = next_tick + ROW_MS + rng.normal(0, sc.tick_jitter_ms)
        # ------------------------------------------------ relay (arm-link, 100 Hz)
        if t >= next_relay:
            stl = _in_stall(t, sc.relay_stalls)
            if stl is not None:
                next_relay = stl
            else:
                if mode == 'tele':
                    q = np.round(src.leader(t / 1000.0) + rng.normal(0, 0.5, n))
                    vff = None
                    if pipe.vff == 'frame':
                        vff = src.leader_v(t / 1000.0)
                    elif pipe.vff == 'diff':        # what a real relay can do: EMA of reading differences
                        if tele_prev is not None:
                            raw = (q - tele_prev[0]) / max(1e-3, (t - tele_prev[1]) / 1000.0)
                            tele_v = raw if tele_v is None else 0.5 * tele_v + 0.5 * raw
                        vff = tele_v
                    tele_prev = (q, t)
                    send(t, q, vff)
                elif pipe.path in ('lin100', 'cubic100') and executed:
                    tk, k, rk = executed[-1]
                    nxt = sched.queue.get(sched.e)
                    s = min(max((t - tk) / ROW_MS, 0.0), 1.0)
                    if nxt is None:
                        send(t, rk, np.zeros(n))
                    elif pipe.path == 'lin100':
                        send(t, rk + (nxt - rk) * s, (nxt - rk) / (ROW_MS / 1000.0))
                    else:
                        p0 = executed[-2][2] if len(executed) > 1 else rk
                        p3 = sched.queue.get(sched.e + 1)
                        p3 = 2 * nxt - rk if p3 is None else p3
                        q = 0.5 * (2 * rk + (-p0 + nxt) * s + (2 * p0 - 5 * rk + 4 * nxt - p3) * s * s
                                   + (-p0 + 3 * rk - 3 * nxt + p3) * s ** 3)
                        dq = 0.5 * ((-p0 + nxt) + 2 * (2 * p0 - 5 * rk + 4 * nxt - p3) * s
                                    + 3 * (-p0 + 3 * rk - 3 * nxt + p3) * s * s) / (ROW_MS / 1000.0)
                        send(t, q, dq)
                next_relay = next_relay + 10.0 + rng.normal(0, sc.relay_jitter_ms)
        if pipe.path == 'lrinterp3' and lrbuf and lrbuf[0][0] <= t:
            _, q = lrbuf.pop(0)
            send(t, q, None)
        # ------------------------------------------------ USB arrivals
        if inflight_sp:
            keep = []
            for item in inflight_sp:
                if item[0] <= t:
                    if item[0] >= sp[2]:
                        sp = (item[1], item[2], item[0])
                else:
                    keep.append(item)
            inflight_sp = keep
        # ------------------------------------------------ board cycle (every 10 ms)
        if (t - board_phase) % CYCLE_MS == 0:
            if stop_at_ms is not None and t >= stop_at_ms and not stopped:
                stopped = True
            if pipe.board == 'direct':
                cmd = np.round(sp[0]) if not stopped or stop_kind == 'hold_commanded' else last_cmd
                if stopped and stop_kind == 'hold_measured':
                    cmd = np.round(sv.th)
                g = np.clip(cmd, GOAL_LO, GOAL_HI)
            else:
                if stopped and pipe.board == 'track':
                    pt = [int(x) for x in tracker.p]
                    vt = [0] * n
                    g = np.array(tracker.step_q(pt, vt), float)
                else:
                    age = t - sp[2]
                    period = ROW_MS if pipe.path == 'direct30' else 10.0
                    fresh = age <= 1.5 * period
                    if pipe.vff == 'none' or sp[1] is None or not fresh:
                        vq = [0] * n
                        tgt = sp[0]
                    else:
                        vq = [int(round(x * CYCLE_MS / 1000.0 * Q)) for x in sp[1]]
                        # board-side forward interpolation of a 30 Hz row (E2): row + slope * age, <= 1 row
                        tgt = sp[0] + (np.asarray(sp[1]) * min(age, period) / 1000.0
                                       if pipe.path == 'direct30' else 0.0)
                    if pipe.board == 'ruckig':
                        g = np.array(tracker.step(np.clip(tgt, GOAL_LO, GOAL_HI),
                                                  np.asarray(vq, float) / Q / (CYCLE_MS / 1000.0)), float)
                    else:
                        tq = [int(round(x * Q)) for x in np.clip(tgt, GOAL_LO, GOAL_HI)]
                        g = np.array(tracker.step_q(tq, vq), float)
                g = np.clip(g, GOAL_LO, GOAL_HI)
            last_cmd = g
            pending_goal = (t + 3, g)
        if pending_goal is not None and pending_goal[0] <= t:
            goal = pending_goal[1]
            pending_goal = None
        sv.step(goal, 1)
        rec['t'].append(t); rec['th'].append(sv.th.copy()); rec['w'].append(sv.w.copy())
        rec['goal'].append(goal.copy()); rec['cmd'].append(sp[0].copy())
    out = {k: np.asarray(v) for k, v in rec.items()}
    out['executed'] = executed
    out['adoptions'] = adoptions
    out['ends'] = ends
    out['counters'] = dict(sched.counters) if sched else None
    return out


# ----------------------------------------------------------------------------- sources

class PerfectPolicy:
    """Chunk rows = the demonstration's own leader readings from obs_e on (no model error)."""

    def __init__(self, action):
        self.action = np.asarray(action, float)

    def chunk(self, obs_e):
        idx = np.minimum(np.arange(obs_e, obs_e + 50), len(self.action) - 1)
        return self.action[idx]


class ActPolicy:
    """Chunk rows = the real ACT chunk predicted from the dataset observation at frame obs_e."""

    def __init__(self, stream):
        self.action = np.asarray(stream['action'], float)
        self.chunks = stream['chunks']

    def chunk(self, obs_e):
        k = min(obs_e, len(self.chunks) - 1)
        return np.asarray(self.chunks[k][:50], float)


class Leader:
    """The leader arm read at 100 Hz: a C1 (PCHIP) path through the 30 Hz leader readings of a demonstration."""

    def __init__(self, action):
        self.action = np.asarray(action, float)
        ts = np.arange(len(self.action)) / 30.0
        self.f = PchipInterpolator(ts, self.action, axis=0, extrapolate=False)
        self.df = self.f.derivative()
        self.t_end = ts[-1]

    def leader(self, t):
        return self.f(min(t, self.t_end))

    def leader_v(self, t):
        return self.df(min(t, self.t_end)) if t < self.t_end else np.zeros(self.action.shape[1])


class TEPolicy:
    """ACT's temporal ensembling (Zhao et al. 2023, Alg. 2; LeRobot ACTTemporalEnsembler): the policy is queried at
    EVERY step (local, zero latency: an upper bound no cloud run can reach) and the action for step e is
    sum_i w_i A_e[i] / sum_i w_i over every chunk that predicts e, w_i = exp(-m i), i = 0 the oldest."""

    def __init__(self, stream, m=0.01):
        self.action = np.asarray(stream['action'], float)
        self.chunks = np.asarray(stream['chunks'], float)
        self.m = m
        self.n_rows = len(self.chunks)
        self._cache = {}

    def row(self, e):
        if e in self._cache:
            return self._cache[e]
        ks = [k for k in range(max(0, e - self.chunks.shape[1] + 1), min(e, self.n_rows - 1) + 1)]
        preds = np.array([self.chunks[k][e - k] for k in ks])           # oldest first
        w = np.exp(-self.m * np.arange(len(ks)))
        r = (w[:, None] * preds).sum(0) / w.sum()
        self._cache[e] = r
        return r
