"""REVIEW-CRITIC M4: validation of the new SETPOINT fields (v_ff, span_us), with fuzz vectors and properties.

The frame (revision 2): q i16[6] (ticks), v_ff i16[6] (ticks/s), span_us u32.  The board validates it on arrival,
before it replaces the current frame, in this order (the first failing rule names the refusal; a refused frame is
handled exactly like today's window refusal of q: dropped, counted, `setpoint_refused`, the previous frame stays):

  R0  q_j inside the joint's setpoint window W_j            (today's check, unchanged)
  R1  |v_ff_j| <= V_j                                         (the joint's tracker speed limit, <= Goal_Speed 2840)
  R2  span_us == 0  or  SPAN_MIN_US <= span_us <= SPAN_MAX_US          (5 000 .. 100 000 us; 30 fps = 33 333)
  R3  SETPOINT mode: span_us == 0  =>  every v_ff_j == 0      (a rest frame carries no velocity)
      TELEOP mode:   span_us == 0                             (the board's own hold H_TELE applies)
  R4  q_j + v_ff_j * S inside W_j, S = the longest the generator extrapolates the frame: span_us + GRACE_US
      (10 000; SETPOINT row) or H_TELE_US (30 000; TELEOP), exact in integers:
      q_j * 10^6 + v_ff_j * S  in  [lo_j * 10^6, hi_j * 10^6]

W_j = the joint's EEPROM window intersected with the per-cycle clamp band [128, 3967] (V1, sign +1).
The tracker's own band is W_j too (its anti-windup bound and its braking constraint), so a goal never leaves W_j.

Properties checked here:
  P1 (exact, every accepted frame): the target q + v_ff * min(age, S) lies in W_j for every age >= 0 (convexity).
  P2 (closed loop): 2 000 random sequences of 60 frames (half adversarial: the extreme legal v_ff toward an edge,
     frames arriving late or not at all) through the revision-2 generator + tracker: every written goal in W_j,
     every per-cycle goal step <= ceil(V_j * h) + 1.
  P3: the critic's case (v_ff at the i16 maximum, a fixed q) is refused; replayed WITHOUT validation it drives the
     revision-1-style unvalidated target far outside W_j (the goal is then held only by the band clamp).
Writes a small JSON with the counts and 48 representative vectors (frame, mode, verdict, rule) for B08's tests.
Usage: python -I setpoint_validate.py <out.json>
"""
import json
import os
import sys

import numpy as np

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pipelines2 as P2  # noqa: E402
from tracker import Q  # noqa: E402
from tracker2 import BRAKE, TRACK, Limits2, TrackerI2  # noqa: E402

N = 5
EEPROM = [(1024, 3072), (2048, 4095), (2048, 4095), (796, 3300), (1024, 3072)]
BAND = (128, 4095 - 128)
W = [(max(lo, BAND[0]), min(hi, BAND[1])) for lo, hi in EEPROM]
SPAN_MIN_US, SPAN_MAX_US, H_TELE_US, GRACE_US = 5_000, 100_000, 30_000, 10_000
I16 = 32767


def limits():
    pj = P2.limits_per_joint()
    return Limits2(N, V=pj.V, A=pj.A, J=pj.J, A_s=pj.A_s, J_s=pj.J_s, lo=[w[0] for w in W], hi=[w[1] for w in W])


LIM = limits()
V = [int(v) for v in LIM.V]


def validate(q, v, span, mode):
    for j in range(N):
        if not (W[j][0] <= q[j] <= W[j][1]):
            return 'R0'
    for j in range(N):
        if abs(v[j]) > V[j]:
            return 'R1'
    if span != 0 and not (SPAN_MIN_US <= span <= SPAN_MAX_US):
        return 'R2'
    if mode == 'setpoint' and span == 0 and any(v):
        return 'R3'
    if mode == 'teleop' and span != 0:
        return 'R3'
    S = reach_us(span, mode)
    for j in range(N):
        x = q[j] * 1_000_000 + v[j] * S
        if not (W[j][0] * 1_000_000 <= x <= W[j][1] * 1_000_000):
            return 'R4'
    return 'ok'


def reach_us(span, mode):
    """How long the target generator extrapolates a frame before it brakes (pipelines2.run, revision 2)."""
    if mode == 'teleop':
        return H_TELE_US
    return span + GRACE_US if span else 0


def rand_frame(rng, mode):
    q = [int(rng.choice([rng.integers(-200, 4300), rng.integers(W[j][0], W[j][1] + 1),
                         rng.choice([W[j][0], W[j][1], W[j][0] - 1, W[j][1] + 1])])) for j in range(N)]
    v = [int(rng.choice([rng.integers(-I16, I16 + 1), rng.integers(-3000, 3001), 0,
                         rng.choice([V[j], -V[j], V[j] + 1, -V[j] - 1, I16, -I16 - 1])])) for j in range(N)]
    span = int(rng.choice([0, 0, 1, SPAN_MIN_US - 1, SPAN_MIN_US, 33_333, 50_000, SPAN_MAX_US, SPAN_MAX_US + 1,
                           2 ** 32 - 1, int(rng.integers(0, 200_000))]))
    if mode == 'teleop' and rng.random() < 0.7:
        span = 0
    return q, v, span


def p1_holds(q, v, span, mode):
    S = reach_us(span, mode)
    for j in range(N):
        for age in (0, S // 3, S // 2, S, S + 1, 10 * S + 7):
            x = q[j] + v[j] * min(age, S) / 1e6
            if not (W[j][0] - 1e-9 <= x <= W[j][1] + 1e-9):
                return False
    return True


def legal_adversarial(rng, mode):
    """An accepted frame at the edge: q near an edge, v_ff the largest R1/R4 allow toward it."""
    q, v = [], []
    S = 33_333 + GRACE_US if mode == 'setpoint' else H_TELE_US
    for j in range(N):
        lo, hi = W[j]
        if rng.random() < 0.5:
            qj = int(rng.integers(hi - 200, hi + 1))
            vj = min(V[j], (hi - qj) * 1_000_000 // S)
        else:
            qj = int(rng.integers(lo, lo + 201))
            vj = -min(V[j], (qj - lo) * 1_000_000 // S)
        q.append(qj); v.append(int(vj))
    return q, v, (33_333 if mode == 'setpoint' else 0)


def closed_loop(rng, n_seq=2000, n_frames=60):
    bad_goal, max_step, worst_out = 0, 0, 0
    step_cap = [int(np.ceil(V[j] * 0.01)) + 1 for j in range(N)]
    over_cap = 0
    max_d2 = 0
    for s in range(n_seq):
        mode = 'setpoint' if s % 2 == 0 else 'teleop'
        p0 = [int(rng.integers(W[j][0], W[j][1] + 1)) for j in range(N)]
        trk = TrackerI2(N, p0, LIM)
        fr = None
        t_us, arr = 0, 0
        prev = prev2 = None
        for f in range(n_frames):
            if rng.random() < 0.5:
                q, v, span = legal_adversarial(rng, mode)
            else:
                q, v, span = rand_frame(rng, mode)
            if validate(q, v, span, mode) == 'ok':
                fr, arr = (q, v, span), t_us + int(rng.integers(0, 2000))
            gap = int(rng.choice([10_000, 33_333, 33_333, 80_000, 300_000]))
            for _ in range(max(1, gap // 10_000)):
                t_us += 10_000
                if fr is None:
                    laws, tq, vq = [BRAKE] * N, [0] * N, [0] * N
                else:
                    q, v, span = fr
                    age = t_us - arr
                    S = reach_us(span, mode)
                    if mode == 'setpoint' and span == 0:          # a rest frame: go to q and stop
                        laws, vq = [TRACK] * N, [0] * N
                        tq = [q[j] * Q for j in range(N)]
                    elif age <= S:                                # the generator of pipelines2.run
                        tq = [int(round((q[j] + v[j] * age / 1e6) * Q)) for j in range(N)]
                        vq = [int(round(v[j] * 0.01 * Q)) for j in range(N)]
                        laws = [TRACK] * N
                    else:
                        laws, tq, vq = [BRAKE] * N, [0] * N, [0] * N
                g = trk.step_q(tq, vq, laws)
                for j in range(N):
                    if not (W[j][0] <= g[j] <= W[j][1]):
                        bad_goal += 1
                        worst_out = max(worst_out, W[j][0] - g[j], g[j] - W[j][1])
                if prev is not None:
                    for j in range(N):
                        d = abs(g[j] - prev[j])
                        max_step = max(max_step, d)
                        if d > step_cap[j]:
                            over_cap += 1
                if prev2 is not None:
                    max_d2 = max(max_d2, max(abs(g[j] - 2 * prev[j] + prev2[j]) for j in range(N)))
                prev2, prev = prev, g
    return {'max_goal_second_difference_ticks': max_d2,
            'max_goal_acc_rad_s2': round(max_d2 * 2 * np.pi / 4096 / 1e-4, 1),
            'sequences': n_seq, 'frames_each': n_frames, 'goals_outside_window': bad_goal,
            'worst_outside_ticks': worst_out, 'max_goal_step_ticks': max_step, 'steps_over_cap': over_cap,
            'step_caps': step_cap}


def critic_case():
    q = [2048, 3000, 3000, 2048, 2048]
    v = [I16, 0, 0, 0, 0]
    verdicts = {m: validate(q, v, 33_333 if m == 'setpoint' else 0, m) for m in ('setpoint', 'teleop')}
    # replay without validation: the unvalidated target (q + v_ff * age, v_t = v_ff for a whole span, the
    # revision-1 generator) through a tracker bounded only by the global band
    trk = TrackerI2(N, q, Limits2(N, V=2840, A=20000, J=1.0e6, A_s=25400, J_s=2.0e6))
    gmax = 0
    for k in range(100):
        age = min(k * 10_000, 33_333)
        tq = [int(round((q[j] + v[j] * age / 1e6) * Q)) for j in range(N)]
        vq = [int(round(v[j] * 0.01 * Q)) for j in range(N)]
        gmax = max(gmax, trk.step_q(tq, vq, [TRACK] * N)[0])
    return {'frame': {'q': q, 'v_ff': v, 'span_us': 33_333}, 'verdicts': verdicts,
            'unvalidated_goal_max_tick_j1': gmax, 'window_j1': W[0]}


def main():
    rng = np.random.default_rng(42)
    counts = {'setpoint': {}, 'teleop': {}}
    p1_fail = 0
    vectors = {}
    for i in range(200_000):
        mode = 'setpoint' if i % 2 == 0 else 'teleop'
        q, v, span = rand_frame(rng, mode) if i % 5 else legal_adversarial(rng, mode)
        r = validate(q, v, span, mode)
        counts[mode][r] = counts[mode].get(r, 0) + 1
        if r == 'ok' and not p1_holds(q, v, span, mode):
            p1_fail += 1
        key = (mode, r)
        if len(vectors.setdefault(key, [])) < 4:
            vectors[key].append({'mode': mode, 'q': q, 'v_ff': v, 'span_us': span, 'verdict': r})
    res = {'windows': W, 'V_ticks_s': V, 'span_us': [SPAN_MIN_US, SPAN_MAX_US], 'h_tele_us': H_TELE_US,
           'grace_us': GRACE_US,
           'fuzz_frames': 200_000, 'verdict_counts': counts, 'p1_accepted_target_left_window': p1_fail,
           'p2_closed_loop': closed_loop(rng), 'p3_critic_case': critic_case(),
           'isqrt32': TrackerI2(N, [w[0] for w in W], LIM).isqrt32_ok()[0],
           'vectors': [x for k in sorted(vectors) for x in vectors[k]]}
    json.dump(res, open(sys.argv[1], 'w'), indent=None)
    print(json.dumps({k: res[k] for k in ('verdict_counts', 'p1_accepted_target_left_window', 'p2_closed_loop',
                                          'p3_critic_case', 'isqrt32')}, indent=1))


if __name__ == '__main__':
    main()
