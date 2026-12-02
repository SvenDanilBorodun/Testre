"""The proposed firmware motion shaper ("tracker"): a per-joint, jerk-limited, velocity-feedforward tracker.

Every 10 ms board cycle it moves an internal state (p, v, a) towards the newest target (p_t, v_t):

    p      = p + v*h                 # Goal_Position written this cycle = round(p)  (integer: Q8 ticks)
    e      = p_t - p
    w      = min( braking speed that can still stop within |e| at accel A and jerk J (plus the law's own
                  reaction time T_V),  |e| / T_LIN )
    v_des  = clamp(v_t + sign(e) * w, -V, V)
    a_des  = clamp((v_des - v) / T_V, -A, A)
    a      = clamp(a_des, a - J*h, a + J*h)            # jerk limit
    v      = clamp(v + a*h, -V, V)

(position first, so that in steady state the written goal equals the target of THIS cycle: no lead, no lag).
Near the target the law is linear (critically damped for
T_LIN = 4*T_V), so smooth input inside the limits passes with zero ramp lag (velocity feed-forward); a step, a
chunk-join jump or a far first action is executed with |v| <= V, |a| <= A, |jerk| <= J and no overshoot beyond
one cycle's worth.  Two implementations: `TrackerF` (float, the reference) and `TrackerI` (integer arithmetic
only, the firmware port; Q8 fixed point, int64 intermediates, integer square root).

Units: ticks, seconds (float); ticks*256 per cycle^k (integer).
"""
import math

import numpy as np

H = 0.01                 # board cycle (s)
Q = 256                  # Q8 fixed point


class Limits:
    def __init__(self, V=2840.0, A=15000.0, J=600000.0, T_V=0.02, T_LIN=0.08):
        # defaults: V = the Goal_Speed cap (4.36 rad/s), A = 15000 ticks/s^2 (23.0 rad/s^2), J = 6e5 ticks/s^3
        # (920 rad/s^3), T_V = 2 cycles, T_LIN = 4*T_V (critically damped linear zone)
        self.V, self.A, self.J, self.T_V, self.T_LIN = V, A, J, T_V, T_LIN


def braking_speed(d, A, J, T_V):
    """Largest relative speed from which a jerk-limited stop fits in distance d (>= 0), counting the law's
    own reaction time T_V: d(w) = w^2/(2A) + w*(A/(2J) + T_V)  (A/(2J) term exact for w >= A^2/J)."""
    c = A / (2.0 * J) + T_V
    return A * (math.sqrt(c * c + 2.0 * d / A) - c)


class TrackerF:
    def __init__(self, n, p0, lim):
        self.p = np.asarray(p0, float).copy()
        self.v = np.zeros(n)
        self.a = np.zeros(n)
        self.lim = lim

    def reset(self, p0):
        self.p = np.asarray(p0, float).copy(); self.v[:] = 0; self.a[:] = 0

    def step(self, pt, vt):
        L = self.lim
        out = np.empty_like(self.p)
        for j in range(len(self.p)):
            self.p[j] += self.v[j] * H            # position at this cycle (moved with last cycle's velocity)
            out[j] = self.p[j]
            e = pt[j] - self.p[j]
            w = min(braking_speed(abs(e), L.A, L.J, L.T_V), abs(e) / L.T_LIN)
            v_des = min(max(vt[j] + math.copysign(w, e), -L.V), L.V)
            a_des = min(max((v_des - self.v[j]) / L.T_V, -L.A), L.A)
            a = min(max(a_des, self.a[j] - L.J * H), self.a[j] + L.J * H)
            self.v[j] = min(max(self.v[j] + a * H, -L.V), L.V)
            self.a[j] = a
        return out

    def stop_step(self):
        """Category-2 stop: target = 'where a jerk-limited brake ends' — implemented by tracking the current
        position with zero target velocity at the braking limits (the same law, target = p, v_t = 0)."""
        return self.step(self.p.copy(), np.zeros_like(self.p))


def isqrt(n):
    """Integer square root (floor) of a non-negative int, bit-by-bit (what the firmware does)."""
    if n <= 0:
        return 0
    x = 0
    bit = 1 << ((n.bit_length() - 1) & ~1)
    while bit:
        if n >= x + bit:
            n -= x + bit
            x = (x >> 1) + bit
        else:
            x >>= 1
        bit >>= 2
    return x


def div_rha(a, b):
    """a / b rounded half away from zero, integers, b > 0 (the spec B executor's rounding)."""
    return (a + b // 2) // b if a >= 0 else -((-a + b // 2) // b)


class TrackerI:
    """Integer port.  State in Q8 ticks (p), Q8 ticks/cycle (v), Q8 ticks/cycle^2 (a).  All limits are integers:
    V_q = V*h*Q, A_q = A*h^2*Q, J_q = J*h^3*Q (rounded, >= 1); T_V and T_LIN in whole cycles (n_v, n_lin)."""

    OPS = {}

    def __init__(self, n, p0_ticks, lim):
        self.n = n
        self.p = [int(x) * Q for x in p0_ticks]
        self.v = [0] * n
        self.a = [0] * n
        self.Vq = max(1, round(lim.V * H * Q))
        self.Aq = max(1, round(lim.A * H * H * Q))
        self.Jq = max(1, round(lim.J * H ** 3 * Q))
        self.nv = max(1, round(lim.T_V / H))
        self.nlin = max(1, round(lim.T_LIN / H))
        # braking speed in cycle units: w = A*(sqrt(c^2 + 2d/A) - c), c = A/(2J) [cycles]
        #   w_q = sqrt(A_q^2 c^2 + 2 d_q A_q) - A_q c,  A_q c = A_q^2/(2 J_q)
        self.Ac = (self.Aq * self.Aq) // (2 * self.Jq) + self.Aq * self.nv   # A*c, Q8 ticks/cycle
        self.Ac2 = self.Ac * self.Ac

    def reset(self, p0_ticks):
        self.p = [int(x) * Q for x in p0_ticks]; self.v = [0] * self.n; self.a = [0] * self.n

    @staticmethod
    def _clamp(x, lo, hi):
        return lo if x < lo else hi if x > hi else x

    def step(self, pt_ticks, vt_q):
        """pt_ticks: target ticks (int, or Q8 if already scaled: pass Q8 ints via step_q); vt_q: Q8 ticks/cycle."""
        return self.step_q([int(x) * Q for x in pt_ticks], vt_q)

    def step_q(self, pt_q, vt_q):
        c = self._clamp
        pt_q = [int(x) for x in pt_q]            # Python ints: no silent int32 wrap in the reference
        vt_q = [int(x) for x in vt_q]
        goals = []
        for j in range(self.n):
            self.p[j] += self.v[j]                 # position at this cycle (last cycle's velocity)
            p = self.p[j]
            goals.append(div_rha(p, Q))            # Goal_Position written this cycle
            e = pt_q[j] - self.p[j]
            d = e if e >= 0 else -e
            # braking speed (Q8 ticks/cycle); d is Q8 ticks, A_q is Q8 ticks/cycle^2:
            #   w^2 + 2*Ac*w = 2*d*A  ->  w = sqrt(Ac^2 + 2 d A) - Ac   (all Q8: d*A carries Q16 -> fine)
            w_brake = isqrt(self.Ac2 + 2 * d * self.Aq) - self.Ac
            w_lin = d // self.nlin
            w = w_brake if w_brake < w_lin else w_lin
            v_des = c(vt_q[j] + (w if e >= 0 else -w), -self.Vq, self.Vq)
            dv = v_des - self.v[j]
            a_des = div_rha(dv, self.nv)
            a_des = c(a_des, -self.Aq, self.Aq)
            a = c(a_des, self.a[j] - self.Jq, self.a[j] + self.Jq)
            self.v[j] = c(self.v[j] + a, -self.Vq, self.Vq)
            self.a[j] = a
        return goals


class TrackerRuckig:
    """Reference: the time-optimal jerk-limited online generator (Ruckig, Berscheid & Kroeger RSS 2021), re-planned
    every cycle from its own state to the newest target (p_t, v_t, a = 0), each joint on its own (float; a host
    reference only, not a firmware candidate)."""

    def __init__(self, n, p0, lim):
        from ruckig import InputParameter, OutputParameter, Ruckig, Synchronization
        self.n = n
        self.otg = Ruckig(n, H)
        self.inp = InputParameter(n)
        self.outp = OutputParameter(n)
        self.inp.current_position = [float(x) for x in p0]
        self.inp.current_velocity = [0.0] * n
        self.inp.current_acceleration = [0.0] * n
        self.inp.max_velocity = [lim.V] * n
        self.inp.max_acceleration = [lim.A] * n
        self.inp.max_jerk = [lim.J] * n
        self.inp.synchronization = Synchronization.No

    def step(self, pt, vt):
        """Write the current state; plan towards the target extrapolated to the next cycle (so a ramp is
        followed with neither lead nor lag, the convention of TrackerI)."""
        from ruckig import RuckigError
        cur = list(self.inp.current_position)
        vmax = self.inp.max_velocity[0]
        vt = [float(min(max(x, -vmax), vmax)) for x in vt]
        self.inp.target_position = [float(p) + v * H for p, v in zip(pt, vt)]
        self.inp.target_velocity = vt
        self.inp.target_acceleration = [0.0] * self.n
        try:
            self.otg.update(self.inp, self.outp)
            self.outp.pass_to_input(self.inp)
        except RuckigError:
            # the community wheel's step 1 occasionally fails on a valid state; count it and coast one cycle on
            # the current acceleration (bounded by the limits), then re-plan next cycle
            self.errors = getattr(self, 'errors', 0) + 1
            pp, vv, aa = (list(self.inp.current_position), list(self.inp.current_velocity),
                          list(self.inp.current_acceleration))
            self.inp.current_position = [p + v * H for p, v in zip(pp, vv)]
            self.inp.current_velocity = [max(-vmax, min(vmax, v + a * H)) for v, a in zip(vv, aa)]
        return [int(round(x)) for x in cur]
