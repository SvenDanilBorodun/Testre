/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The waypoint executor and the PATH_DECEL stop generator of the kernel (spec B, B08; appendix
 * protocol §5.4). Pure: no bus, no clock of its own, no allocation. Portable C11, <stdint.h>
 * fixed-width types only; every product of µs and ticks is int64_t.
 *
 * The path: a ring of BP_EXECUTOR_QUEUE_POINTS waypoints (absolute board time, one tick per joint).
 * Its goal at board time τ: before the first point the first point (so a JUMP applies its first
 * point at once — today's driver), between two points p_a + div_round_half_away((p_b − p_a)(τ − t_a),
 * t_b − t_a), after the last point the last point (and the path is done). TRAJ:
 *   JUMP (flags 0)        the queue replaced; base = start_at (0: the applying cycle's time).
 *   FROM_CURRENT (bit 0)  the points at or after start_at dropped, the virtual point (start_at, the
 *                         path's goal there) inserted, the new points after it; base = start_at.
 *   APPEND (bit 1)        start_at must be 0; each point at the queue's base + t_us, after the last
 *                         queued point; an empty or finished queue cannot be appended to.
 * The per-cycle command clamp is the caller's (bp_cmd_clamp, G7).
 *
 * PATH_DECEL (FX-C4): v_j = (g_k − g_{k−1})·10⁶ / dt from the goals of the last two cycles;
 * T_stop = max(dt, ⌈max_j|v_j|·10⁶ / A_STOP⌉), capped at T_STOP_CAP; max|v| = 0 (or fewer than two
 * goals known) → HOLD at once. Otherwise the rate r (Q16) falls by ⌈65536·dt/T_stop⌉ per cycle to
 * 0 while the path time advances by (dt·(r_old + r_new)) >> 17; at r = 0, or at the path's end,
 * the stop is done.
 */
#ifndef BP_EXECUTOR_H
#define BP_EXECUTOR_H

#include <stdint.h>

#include "generated/bp_arm_spec.h"
#include "generated/bp_msgs.h"

#define BP_EXEC_CAP BP_EXECUTOR_QUEUE_POINTS
#define BP_EXEC_N BP_ARM_N_SERVOS
#define BP_RATE_ONE 65536

typedef struct {
    int64_t t_us;
    int16_t tick[BP_EXEC_N];
} bp_waypoint_t;

typedef struct {
    bp_waypoint_t pts[BP_EXEC_CAP];
    uint16_t head;    /* the oldest point still needed */
    uint16_t count;   /* 0: no path */
    int64_t base_us;  /* the base of the JUMP or FROM_CURRENT that started the queue */
    int64_t tau_us;   /* the path time of the last goal (real time while moving) */
    /* the goals of the last two cycles and their times (the stop's speed) */
    int32_t goal[BP_EXEC_N];
    int64_t goal_us;
    int32_t prev[BP_EXEC_N];
    int64_t prev_us;
    uint8_t n_goals;  /* 0, 1 or 2 */
    /* PATH_DECEL */
    uint8_t stopping;
    int32_t rate;
    int64_t t_stop_us;
    int64_t last_now_us;
} bp_exec_t;

/* Cycle flags. */
#define BP_EXEC_ACTIVE 1u    /* a path gave this cycle's goal */
#define BP_EXEC_DONE 2u      /* the path ended this cycle: hold its last point (traj_done) */
#define BP_EXEC_STOP_DONE 4u /* the stop reached rest this cycle (stop_done) */

/* An empty executor holding goal (nothing known about earlier goals). */
void bp_exec_init(bp_exec_t *e, const int32_t goal[BP_EXEC_N]);

/* The queue dropped (the goal history kept). */
void bp_exec_clear(bp_exec_t *e);

/* A TRAJ applied in the cycle at board time now_us: BP_RESULT_OK, or the refusal (time_order,
 * queue_full, out_of_window for a flag combination that names no kind) with nothing changed.
 * held is the goal used for the FROM_CURRENT virtual point when there is no path. */
uint16_t bp_exec_apply(bp_exec_t *e, const bp_traj_t *t, int64_t now_us, const int32_t held[BP_EXEC_N]);

/* One cycle at board time now_us: the goal of this cycle (the path's, or the stop's) into goal[]
 * and BP_EXEC_* flags; the history is not updated (bp_exec_note does). With no path the goal is
 * the last noted goal and the flags are 0. */
uint8_t bp_exec_cycle(bp_exec_t *e, int64_t now_us, int32_t goal[BP_EXEC_N]);

/* The goal this cycle ended with (written or held), for the next stop's speed. */
void bp_exec_note(bp_exec_t *e, const int32_t goal[BP_EXEC_N], int64_t now_us);

/* PATH_DECEL from the history, in the cycle at board time now_us (before bp_exec_cycle). Returns
 * 1 when the arm is already still (max|v| = 0, or fewer than two goals known): hold at once. */
int bp_exec_start_stop(bp_exec_t *e, int64_t now_us);

/* Points still queued and the time from now to the last one (0 when none). */
uint16_t bp_exec_free(const bp_exec_t *e);
uint32_t bp_exec_horizon_us(const bp_exec_t *e, int64_t now_us);

/* a / b rounded half away from zero, b > 0 (the spec's div_round_half_away). */
int64_t bp_div_rha(int64_t a, int64_t b);

#endif /* BP_EXECUTOR_H */
