# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The waypoint executor of the kernel (appendix protocol §5.4), the Python reference of
``native/firmware/core/executor.c``: the same ring semantics, the same integer arithmetic.

JUMP replaces the queue (base = start_at, 0 → the applying cycle); FROM_CURRENT drops the points at or
after start_at and inserts the virtual point (start_at, the path's goal there); APPEND (start_at 0)
continues the queue at its base. Goal at τ: before the first point the first point, between two points
``p_a + div_round_half_away((p_b − p_a)(τ − t_a), t_b − t_a)``, after the last the last (done).
PATH_DECEL is ``stop.py``'s arithmetic, driven from here.
"""

from __future__ import annotations

from . import stop

N = 6
CAP = 512
FROM_CURRENT, APPEND = 1, 2
START_AT_MAX = 1 << 62
ACTIVE, DONE, STOP_DONE = 1, 2, 4
# the refusal codes the executor answers (bp_schema.py)
OK, OUT_OF_WINDOW, TIME_ORDER, QUEUE_FULL = 0, 4, 5, 6


def div_rha(a: int, b: int) -> int:
    """a / b rounded half away from zero, b > 0 (div_round_half_away)."""
    return (a + b // 2) // b if a >= 0 else -((-a + b // 2) // b)


class Executor:
    def __init__(self, goal):
        self.pts = []                 # [(t_us, ticks tuple)]: the queue, oldest needed first
        self.base_us = 0
        self.tau_us = 0
        self.goal = list(goal)
        self.goal_us = 0
        self.prev = list(goal)
        self.prev_us = 0
        self.n_goals = 0
        self.stopping = False
        self.rate = 0
        self.t_stop_us = 0
        self.last_now_us = 0

    def clear(self):
        self.pts = []
        self.stopping = False

    def _eval(self, tau):
        first_t, first_p = self.pts[0]
        last_t, last_p = self.pts[-1]
        if tau <= first_t:
            return list(first_p), 0
        if tau >= last_t:
            return list(last_p), len(self.pts) - 1
        for i in range(len(self.pts) - 1):
            ta, pa = self.pts[i]
            tb, pb = self.pts[i + 1]
            if ta <= tau < tb:
                return [pa[k] + div_rha((pb[k] - pa[k]) * (tau - ta), tb - ta) for k in range(N)], i
        return list(last_p), len(self.pts) - 1

    def apply(self, flags, start_at, points, now_us, held):
        """A TRAJ in the cycle at ``now_us``: ``points`` = [(t_us, ticks)]. Returns OK or the refusal."""
        if flags & ~(FROM_CURRENT | APPEND) or flags == FROM_CURRENT | APPEND:
            return OUT_OF_WINDOW
        if not 1 <= len(points) <= 60:
            return OUT_OF_WINDOW
        for i in range(1, len(points)):
            if points[i][0] <= points[i - 1][0]:
                return TIME_ORDER
        if flags == APPEND:
            if start_at != 0 or not self.pts:
                return TIME_ORDER
            if self.base_us + points[0][0] <= self.pts[-1][0]:
                return TIME_ORDER
            if len(self.pts) + len(points) > CAP:
                return QUEUE_FULL
            self.pts += [(self.base_us + t, tuple(p)) for t, p in points]
            return OK
        if start_at != 0 and (start_at < now_us or start_at > START_AT_MAX):
            return TIME_ORDER
        start = start_at if start_at != 0 else now_us
        if flags == 0:
            self.pts = [(start + t, tuple(p)) for t, p in points]
            self.base_us = start
            self.stopping = False
            self.tau_us = now_us
            return OK
        if points[0][0] == 0:
            return TIME_ORDER
        if not self.pts or self.stopping:
            virt = list(held) if not self.pts else list(self.goal)
            keep = 0
        else:
            virt, _seg = self._eval(start)
            keep = 0
            while keep < len(self.pts) and self.pts[keep][0] < start:
                keep += 1
        if keep + 1 + len(points) > CAP:
            return QUEUE_FULL
        self.pts = self.pts[:keep] + [(start, tuple(virt))] + [(start + t, tuple(p)) for t, p in points]
        self.base_us = start
        if self.stopping:
            self.stopping = False
            self.tau_us = now_us
        return OK

    def cycle(self, now_us):
        """One cycle: (goal, flags)."""
        if not self.pts:
            self.stopping = False
            return list(self.goal), 0
        if self.stopping:
            dt = max(0, now_us - self.last_now_us)
            step = stop.rate_step(dt, self.t_stop_us)
            r_new = max(0, self.rate - step)
            self.tau_us += (dt * (self.rate + r_new)) >> 17
            self.rate = r_new
            tau = self.tau_us
        else:
            tau = now_us
            self.tau_us = tau
        self.last_now_us = now_us
        goal, seg = self._eval(tau)
        flags = ACTIVE
        if tau >= self.pts[-1][0]:
            flags |= STOP_DONE if self.stopping else DONE
            self.pts = []
            self.stopping = False
            return goal, flags
        if self.stopping and self.rate == 0:
            flags |= STOP_DONE
            self.pts = []
            self.stopping = False
            return goal, flags
        if seg:
            self.pts = self.pts[seg:]
        return goal, flags

    def note(self, goal, now_us):
        self.prev = list(self.goal) if self.n_goals else list(goal)
        self.prev_us = self.goal_us if self.n_goals else now_us
        self.goal = list(goal)
        self.goal_us = now_us
        self.n_goals = min(2, self.n_goals + 1)
        self.last_now_us = now_us

    def start_stop(self, now_us):
        """PATH_DECEL from the history; True when the arm is already still (HOLD at once)."""
        if self.n_goals < 2:
            self.stopping = False
            self.pts = []
            return True
        dt = self.goal_us - self.prev_us
        vmax = max(stop.speed(self.goal[k], self.prev[k], dt) for k in range(N))
        if vmax == 0 or not self.pts:
            self.stopping = False
            self.pts = []
            return True
        self.t_stop_us = stop.t_stop(vmax, dt)
        self.rate = stop.RATE_ONE
        self.stopping = True
        self.tau_us = self.goal_us
        return False
