# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""PATH_DECEL, the kernel's stop generator (appendix protocol §5.4, FX-C4; main spec §12 P38), in the
integer arithmetic of ``native/firmware/core/executor.c``.

v_j = (g_k − g_{k−1})·10⁶ / dt (truncated toward zero: the C quotient); T_stop = max(dt, ⌈max_j|v_j|·10⁶
/ A_STOP⌉) capped at T_STOP_CAP; the rate r (Q16) falls by ⌈65536·dt / T_stop⌉ per cycle to 0 while the
path time advances by (dt·(r_old + r_new)) >> 17. max|v| = 0 → HOLD at once (never a division).
"""

from __future__ import annotations

from .. import arm_spec_gen as spec

RATE_ONE = 65536
A_STOP = spec.A_STOP_TICKS_S2
T_STOP_CAP = spec.T_STOP_CAP_US


def speed(goal: int, prev: int, dt: int) -> int:
    """|v| in ticks/s from two goals dt µs apart (C: the quotient truncated, then its magnitude)."""
    return abs(goal - prev) * 1_000_000 // dt


def t_stop(vmax: int, dt: int) -> int:
    t = (vmax * 1_000_000 + A_STOP - 1) // A_STOP
    return min(T_STOP_CAP, max(dt, t))


def rate_step(dt: int, t_stop_us: int) -> int:
    """⌈65536·dt / T_stop⌉ kept in 1 … 65536."""
    step = (RATE_ONE * dt + t_stop_us - 1) // t_stop_us
    return min(RATE_ONE, max(1, step))
