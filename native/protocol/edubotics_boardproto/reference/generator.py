# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""SETPOINT's acceptance R0–R4 and the target generator (appendix protocol §5.4; owner MD1/MD2): the
Python reference of ``native/firmware/core/generator.c``.

``validate`` is the research's ``sim/setpoint_validate.py::validate`` with N = 6 — the claw's window
(2048, 3072) and its V (the Goal_Speed cap 2840) included (revision 8) — plus rule 5 for a frame outside
mode TELEOP/SETPOINT. ``Generator`` keeps the newest frame (never replaced by an earlier one), its
arrival stamp, the held goal of the MODE entry, and computes each cycle's goal: tracker off — a row
``div_round_half_away(q·10⁶ + v_ff·min(max(age, 0), span), 10⁶)`` clamped into W_j, a rest frame and a
TELEOP frame ``q``; tracker on (``tracker=True``) — the target selection of ``sim/pipelines2.py::run``
with the revision-7 integer target, through ``tracker.py``.
"""

from __future__ import annotations

from .. import arm_spec_gen as spec
from . import tracker as T

N = 6
HOLD, TELEOP, SETPOINT = 0, 1, 2
OK = "ok"
RULE5 = "R5"
RULE_NUMBER = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "R4": 4, "R5": 5}
W = spec.SETPOINT_WINDOWS
V = spec.SETPOINT_V_TICKS_S
G = spec.GENERATOR_GRACE_US
H_TELE = spec.H_TELE_US
MILLION = 1_000_000


def div_rha(a: int, b: int) -> int:
    return (a + b // 2) // b if a >= 0 else -((-a + b // 2) // b)


def reach_us(span: int, mode: int) -> int:
    if mode == TELEOP:
        return H_TELE
    return span + G if span else 0


def validate(q, v, span, mode):
    """(verdict, joint_mask): ``"ok"`` or the first failing rule ``"R0"`` … ``"R5"``."""
    if mode not in (TELEOP, SETPOINT):
        return RULE5, 0
    mask = sum(1 << j for j in range(N) if not W[j][0] <= q[j] <= W[j][1])
    if mask:
        return "R0", mask
    mask = sum(1 << j for j in range(N) if abs(v[j]) > V[j])
    if mask:
        return "R1", mask
    if span != 0 and not spec.SPAN_MIN_US <= span <= spec.SPAN_MAX_US:
        return "R2", 0
    if mode == SETPOINT and span == 0:
        mask = sum(1 << j for j in range(N) if v[j] != 0)
        if mask:
            return "R3", mask
    if mode == TELEOP and span != 0:
        return "R3", 0
    s = reach_us(span, mode)
    mask = sum(1 << j for j in range(N)
               if not W[j][0] * MILLION <= q[j] * MILLION + v[j] * s <= W[j][1] * MILLION)
    if mask:
        return "R4", mask
    return OK, 0


def row_goal(q: int, v: int, span: int, age: int) -> int:
    age = min(max(age, 0), span)
    return div_rha(q * MILLION + v * age, MILLION)


def clamp_w(j: int, x: int) -> int:
    lo, hi = W[j]
    return lo if x < lo else hi if x > hi else x


class Generator:
    """One generator: the inbox (mode, newest frame) and the bus side (held goal, tracker)."""

    def __init__(self, tracker=False):
        self.tracker = tracker
        self.mode = HOLD
        self.frame = None            # (q, v, span, arrival)
        self.held = [0] * N
        self.frame_arrival = None
        self.cfg = T.arm_config()
        self.st = [T.State(c, 0) for c in self.cfg]
        self.rest_latch = [False] * N
        self.braking = [False] * N
        self.brake_target = [0] * N
        self.law = [T.TRACK] * N

    def offer(self, q, v, span, arrival):
        verdict, mask = validate(q, v, span, self.mode)
        if verdict == OK and (self.frame is None or arrival >= self.frame[3]):
            self.frame = (list(q), list(v), span, arrival)
        return verdict, mask

    def enter(self, mode, held, scale_pct=100):
        self.mode = mode
        self.frame = None
        self.frame_arrival = None
        self.held = list(held)
        self.cfg = T.arm_config(scale_pct)
        self.st = [T.State(c, h) for c, h in zip(self.cfg, held)]
        self.rest_latch = [False] * N
        self.braking = [False] * N
        self.brake_target = [s.p for s in self.st]
        self.law = [T.TRACK] * N

    def leave(self):
        self.mode = HOLD
        self.frame = None
        self.frame_arrival = None

    def cycle(self, now_us):
        if self.frame is None:
            return list(self.held)
        q, v, span, arrival = self.frame
        if self.frame_arrival != arrival:
            self.rest_latch = [False] * N
            self.frame_arrival = arrival
        age = max(0, now_us - arrival)
        if not self.tracker:
            if self.mode == SETPOINT and span:
                return [clamp_w(j, row_goal(q[j], v[j], span, age)) for j in range(N)]
            return [clamp_w(j, q[j]) for j in range(N)]
        return self._tracker_cycle(q, v, span, age)

    def _tracker_cycle(self, q, v, span, age):
        goals = []
        for j in range(N):
            law, vt, target_age = T.TRACK, 0, age
            s = self.st[j]
            if self.mode == SETPOINT and span == 0:
                e = q[j] * T.Q - s.p
                if self.rest_latch[j] or (s.v != 0 and (e > 0) != (s.v > 0) and abs(s.v) > T.Q // 4):
                    self.rest_latch[j] = True
                    law = T.BRAKE
                target_age = 0
            elif self.mode == SETPOINT:
                if not age < span + G:
                    law = T.BRAKE
                vt = T.div_rha(v[j] * T.Q, 100)
            else:
                if not age <= H_TELE:
                    law = T.BRAKE
                vt = T.div_rha(v[j] * T.Q, 100)
            lo, hi = W[j][0] * T.Q, W[j][1] * T.Q
            pt = div_rha(q[j] * T.Q * MILLION + v[j] * T.Q * target_age, MILLION)
            pt = lo if pt < lo else hi if pt > hi else pt
            if law == T.BRAKE:
                if not self.braking[j]:
                    self.brake_target[j] = s.p
                self.braking[j] = True
                vt = 0
                pt = self.brake_target[j]
            else:
                self.braking[j] = False
            self.law[j] = law
            goals.append(T.step(self.cfg[j], s, pt, vt, law))
        return goals
