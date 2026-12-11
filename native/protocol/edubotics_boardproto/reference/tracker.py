# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The tracker (appendix protocol §5.4 „Tracker"; owner MD6/MD8): the Python reference of
``native/firmware/core/tracker.c``, a port of the research's ``sim/tracker2.py::TrackerI2`` (Q8 integers
per 10 ms cycle, ``div_rha``, ``isqrt``), with the arm spec's per-joint table and CONFIG key 4's
scaling (Vq and Aq to max(1, ⌊x·p/100⌋), never the stop limits or Jq).
"""

from __future__ import annotations

from .. import arm_spec_gen as spec

TRACK, BRAKE = 0, 1
Q = spec.TRACKER_Q


def isqrt(n: int) -> int:
    """floor(sqrt(n)), bit by bit (the firmware's ``bp_isqrt32`` for n < 2^31)."""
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


def div_rha(a: int, b: int) -> int:
    return (a + b // 2) // b if a >= 0 else -((-a + b // 2) // b)


def _clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


class Law:
    def __init__(self, vq, aq, jq, nv):
        self.Vq, self.Aq, self.Jq = vq, aq, jq
        self.Ac = (aq * aq) // (2 * jq) + aq * nv
        self.Ae = (aq * aq) // jq + aq * nv
        self.Ac2 = self.Ac * self.Ac
        self.Ae2 = self.Ae * self.Ae

    def brake_speed(self, d):
        return isqrt(self.Ac2 + 2 * d * self.Aq) - self.Ac

    def edge_speed(self, d):
        return isqrt(self.Ae2 + 2 * d * self.Aq) - self.Ae


class JointCfg:
    def __init__(self, law, stop, lo_q, hi_q, nv, nlin):
        self.law, self.stop, self.lo, self.hi, self.nv, self.nlin = law, stop, lo_q, hi_q, nv, nlin


def arm_config(scale_pct=100):
    """The arm spec's per-joint configuration (bp_tracker_config)."""
    out = []
    for j in range(len(spec.SERVO_IDS)):
        vq = max(1, spec.TRACKER_VQ[j] * scale_pct // 100)
        aq = max(1, spec.TRACKER_AQ[j] * scale_pct // 100)
        lo, hi = spec.SETPOINT_WINDOWS[j]
        out.append(JointCfg(Law(vq, aq, spec.TRACKER_JQ[j], spec.TRACKER_NV),
                            Law(spec.TRACKER_VQ[j], spec.TRACKER_STOP_AQ, spec.TRACKER_STOP_JQ, spec.TRACKER_NV),
                            lo * Q, hi * Q, spec.TRACKER_NV, spec.TRACKER_NLIN))
    return out


def custom_config(vq, aq, jq, stop_aq, stop_jq, lo, hi, nv, nlin):
    """One joint with explicit limits (the vector family's adversarial limit sets)."""
    return JointCfg(Law(vq, aq, jq, nv), Law(vq, stop_aq, stop_jq, nv), lo * Q, hi * Q, nv, nlin)


class State:
    def __init__(self, cfg: JointCfg, goal_ticks: int):
        self.p = _clamp(goal_ticks * Q, cfg.lo, cfg.hi)
        self.v = 0
        self.a = 0


def step(cfg: JointCfg, s: State, pt_q: int, vt_q: int, law: int) -> int:
    """One cycle of one joint: the Goal_Position written this cycle."""
    p = s.p + s.v
    if p < cfg.lo or p > cfg.hi:
        p = _clamp(p, cfg.lo, cfg.hi)
        if (p == cfg.hi and s.v > 0) or (p == cfg.lo and s.v < 0):
            s.v = 0
            s.a = 0
    s.p = p
    goal = div_rha(p, Q)
    if law == BRAKE:
        L = cfg.stop
        v_des = 0
    else:
        L = cfg.law
        e = pt_q - p
        d = e if e >= 0 else -e
        w = min(L.brake_speed(d), d // cfg.nlin)
        v_des = _clamp(vt_q + (w if e >= 0 else -w), -L.Vq, L.Vq)
        v_des = _clamp(v_des, -L.edge_speed(p - cfg.lo), L.edge_speed(cfg.hi - p))
    a_des = _clamp(div_rha(v_des - s.v, cfg.nv), -L.Aq, L.Aq)
    a = _clamp(a_des, s.a - L.Jq, s.a + L.Jq)
    s.v = _clamp(s.v + a, -L.Vq, L.Vq)
    s.a = a
    return goal


def isqrt32_ok(cfgs) -> tuple:
    """(ok, worst): every radicand these joints can form stays below 2^31 (``isqrt32_ok``)."""
    worst = 0
    for c in cfgs:
        d = c.hi - c.lo
        for L in (c.law, c.stop):
            worst = max(worst, L.Ac2 + 2 * d * L.Aq, L.Ae2 + 2 * d * L.Aq)
    return worst < (1 << 31), worst
