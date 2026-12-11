/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The waypoint executor and the PATH_DECEL stop generator; see executor.h. */
#include "executor.h"

#include <string.h>

#include "generated/bp_codes.h"

/* Mutants of appendix protocol §6.4 exist only in the host mutant tests (-DBP_MUTANT=<n> with
 * -DBP_HOST_BUILD); a firmware build that defines BP_MUTANT does not compile. */
#if defined(BP_MUTANT) && !defined(BP_HOST_BUILD)
#error "BP_MUTANT is for the host mutant tests only"
#endif
#if defined(BP_MUTANT)
#define BP_MUTANT_IS(n) (BP_MUTANT == (n))
#else
#define BP_MUTANT_IS(n) 0
#endif

#define FLAG_FROM_CURRENT (1u << BP_TRAJ_FLAGS_BIT_FROM_CURRENT)
#define FLAG_APPEND (1u << BP_TRAJ_FLAGS_BIT_APPEND)
/* A start_at this far ahead of the board's clock cannot be meant (2^62 µs is beyond any uptime). */
#define START_AT_MAX ((int64_t)1 << 62)

int64_t bp_div_rha(int64_t a, int64_t b)
{
    return a >= 0 ? (a + b / 2) / b : -((-a + b / 2) / b);
}

static const bp_waypoint_t *at(const bp_exec_t *e, uint16_t i)
{
    return &e->pts[(uint16_t)((e->head + i) % BP_EXEC_CAP)];
}

static bp_waypoint_t *slot(bp_exec_t *e, uint16_t i)
{
    return &e->pts[(uint16_t)((e->head + i) % BP_EXEC_CAP)];
}

void bp_exec_init(bp_exec_t *e, const int32_t goal[BP_EXEC_N])
{
    memset(e, 0, sizeof *e);
    memcpy(e->goal, goal, sizeof e->goal);
    memcpy(e->prev, goal, sizeof e->prev);
}

void bp_exec_clear(bp_exec_t *e)
{
    e->head = 0;
    e->count = 0;
    e->stopping = 0;
}

/* The path's goal at tau, and the index of the segment's first point (the points before it are no
 * longer needed). The queue must not be empty. */
static void eval_at(const bp_exec_t *e, int64_t tau, int32_t goal[BP_EXEC_N], uint16_t *seg)
{
    uint16_t i, k;
    const bp_waypoint_t *first = at(e, 0);
    const bp_waypoint_t *last = at(e, (uint16_t)(e->count - 1u));
    if (tau <= first->t_us) {
        for (k = 0; k < BP_EXEC_N; k++) goal[k] = first->tick[k];
        *seg = 0;
        return;
    }
    if (tau >= last->t_us) {
        for (k = 0; k < BP_EXEC_N; k++) goal[k] = last->tick[k];
        *seg = (uint16_t)(e->count - 1u);
        return;
    }
    for (i = 0; i + 1u < e->count; i++) {
        const bp_waypoint_t *a = at(e, i), *b = at(e, (uint16_t)(i + 1u));
        if (a->t_us <= tau && tau < b->t_us) {
            int64_t span = b->t_us - a->t_us, into = tau - a->t_us;
            for (k = 0; k < BP_EXEC_N; k++)
                goal[k] = (int32_t)(a->tick[k] + bp_div_rha(((int64_t)b->tick[k] - a->tick[k]) * into, span));
            *seg = i;
            return;
        }
    }
    for (k = 0; k < BP_EXEC_N; k++) goal[k] = last->tick[k]; /* not reached: the times are increasing */
    *seg = (uint16_t)(e->count - 1u);
}

uint16_t bp_exec_apply(bp_exec_t *e, const bp_traj_t *t, int64_t now_us, const int32_t held[BP_EXEC_N])
{
    uint8_t kind = t->flags;
    int64_t start, base;
    uint16_t i, keep, k;
    int32_t virt[BP_EXEC_N];

    if ((kind & (uint8_t)~(FLAG_FROM_CURRENT | FLAG_APPEND)) != 0u || kind == (FLAG_FROM_CURRENT | FLAG_APPEND))
        return BP_CODE_OUT_OF_WINDOW; /* no such kind */
    if (t->n < 1u || t->n > BP_TRAJ_POINTS_MAX) return BP_CODE_OUT_OF_WINDOW;
    for (i = 1; i < t->n; i++)
        if (t->points[i].t_us <= t->points[i - 1u].t_us) return BP_CODE_TIME_ORDER;

    if (kind == FLAG_APPEND) {
        const bp_waypoint_t *last;
        if (t->start_at_us != 0u) return BP_CODE_TIME_ORDER;
        if (e->count == 0u) return BP_CODE_TIME_ORDER; /* an empty or finished queue */
        last = at(e, (uint16_t)(e->count - 1u));
        if (e->base_us + (int64_t)t->points[0].t_us <= last->t_us) return BP_CODE_TIME_ORDER;
        if ((uint32_t)e->count + t->n > BP_EXEC_CAP) return BP_CODE_QUEUE_FULL;
        for (i = 0; i < t->n; i++) {
            bp_waypoint_t *w = slot(e, (uint16_t)(e->count + i));
            w->t_us = e->base_us + (int64_t)t->points[i].t_us;
            for (k = 0; k < BP_EXEC_N; k++) w->tick[k] = t->points[i].tick[k];
        }
        e->count = (uint16_t)(e->count + t->n);
        return BP_RESULT_OK;
    }

    if (t->start_at_us != 0u && ((int64_t)t->start_at_us < now_us || (int64_t)t->start_at_us > START_AT_MAX))
        return BP_CODE_TIME_ORDER;
    start = t->start_at_us != 0u ? (int64_t)t->start_at_us : now_us;
    base = start;

    if (kind == 0u) {
        /* JUMP: the whole queue replaced, the clock restarted. */
        e->head = 0;
        e->count = 0;
        for (i = 0; i < t->n; i++) {
            bp_waypoint_t *w = slot(e, i);
            w->t_us = base + (int64_t)t->points[i].t_us;
            for (k = 0; k < BP_EXEC_N; k++) w->tick[k] = t->points[i].tick[k];
        }
        e->count = t->n;
        e->base_us = base;
        e->stopping = 0;
        e->tau_us = now_us;
        return BP_RESULT_OK;
    }

    /* FROM_CURRENT: splice at start. The virtual point carries the path's goal there (the goal held
     * when there is no path, the goal reached when a stop is cut short); its offset is 0, so the
     * first new point must come after it. */
    if (t->points[0].t_us == 0u) return BP_CODE_TIME_ORDER;
    if (e->count == 0u || e->stopping) {
        if (e->count == 0u) memcpy(virt, held, sizeof virt);
        else memcpy(virt, e->goal, sizeof virt);
        keep = 0;
    } else {
        uint16_t seg;
        eval_at(e, start, virt, &seg);
        /* keep the points before start (the path runs on to it) */
        for (keep = 0; keep < e->count && at(e, keep)->t_us < start; keep++) {
        }
    }
    if ((uint32_t)keep + 1u + t->n > BP_EXEC_CAP) return BP_CODE_QUEUE_FULL;
    if (keep == 0u) e->head = 0;
    e->count = keep;
    {
        bp_waypoint_t *w = slot(e, e->count);
        w->t_us = start;
        for (k = 0; k < BP_EXEC_N; k++) w->tick[k] = (int16_t)virt[k];
        e->count++;
    }
    for (i = 0; i < t->n; i++) {
        bp_waypoint_t *w = slot(e, e->count);
        w->t_us = base + (int64_t)t->points[i].t_us;
        for (k = 0; k < BP_EXEC_N; k++) w->tick[k] = t->points[i].tick[k];
        e->count++;
    }
    e->base_us = base;
    if (e->stopping) {
        e->stopping = 0;
        e->tau_us = now_us;
    }
    return BP_RESULT_OK;
}

/* Drop the points before the segment the path time is in. */
static void consume(bp_exec_t *e, uint16_t seg)
{
    if (seg == 0u) return;
    e->head = (uint16_t)((e->head + seg) % BP_EXEC_CAP);
    e->count = (uint16_t)(e->count - seg);
}

uint8_t bp_exec_cycle(bp_exec_t *e, int64_t now_us, int32_t goal[BP_EXEC_N])
{
    uint8_t flags = 0;
    uint16_t seg;
    int64_t tau;
    if (e->count == 0u) {
        memcpy(goal, e->goal, sizeof e->goal);
        e->stopping = 0;
        return 0;
    }
    if (e->stopping) {
        int64_t dt = now_us - e->last_now_us;
        int64_t step, r_new;
        if (dt < 0) dt = 0;
        step = (BP_RATE_ONE * dt + e->t_stop_us - 1) / e->t_stop_us; /* ⌈65536·dt/T_stop⌉ */
        if (step < 1) step = 1;
        if (step > BP_RATE_ONE) step = BP_RATE_ONE;
        r_new = e->rate - step;
        if (r_new < 0) r_new = 0;
        e->tau_us += (dt * (e->rate + r_new)) >> 17;
        e->rate = (int32_t)r_new;
        tau = e->tau_us;
    } else {
        tau = now_us;
        e->tau_us = tau;
    }
    e->last_now_us = now_us;
    eval_at(e, tau, goal, &seg);
    flags |= BP_EXEC_ACTIVE;
    if (tau >= at(e, (uint16_t)(e->count - 1u))->t_us) {
        /* the path's end: hold its last point */
        flags |= e->stopping ? BP_EXEC_STOP_DONE : BP_EXEC_DONE;
        e->head = 0;
        e->count = 0;
        e->stopping = 0;
        return flags;
    }
    if (e->stopping && e->rate == 0) {
        flags |= BP_EXEC_STOP_DONE;
        e->head = 0;
        e->count = 0;
        e->stopping = 0;
        return flags;
    }
    consume(e, seg);
    return flags;
}

void bp_exec_note(bp_exec_t *e, const int32_t goal[BP_EXEC_N], int64_t now_us)
{
    /* With nothing known before, the first goal is its own predecessor (a zero interval: the first
     * cycle has no speed, and PATH_DECEL holds at once there). */
    memcpy(e->prev, e->n_goals ? e->goal : goal, sizeof e->prev);
    e->prev_us = e->n_goals ? e->goal_us : now_us;
    memcpy(e->goal, goal, sizeof e->goal);
    e->goal_us = now_us;
    if (e->n_goals < 2u) e->n_goals++;
    e->last_now_us = now_us;
}

int bp_exec_start_stop(bp_exec_t *e, int64_t now_us)
{
    int64_t dt, vmax = 0, t_stop;
    uint8_t k;
    (void)now_us;
#if !BP_MUTANT_IS(17)
    if (e->n_goals < 2u) {
        e->stopping = 0;
        e->count = 0;
        return 1; /* the first cycle: nothing to decelerate from */
    }
#endif
    dt = e->goal_us - e->prev_us;
    for (k = 0; k < BP_EXEC_N; k++) {
        int64_t v = ((int64_t)e->goal[k] - e->prev[k]) * 1000000 / dt;
        if (v < 0) v = -v;
        if (v > vmax) vmax = v;
    }
#if !BP_MUTANT_IS(17)
    if (vmax == 0 || e->count == 0u) {
        e->stopping = 0;
        e->count = 0;
        return 1; /* a dwell or a hold: HOLD at once at the current goal */
    }
#endif
    t_stop = (vmax * 1000000 + BP_A_STOP_TICKS_S2 - 1) / BP_A_STOP_TICKS_S2;
    if (t_stop < dt) t_stop = dt;
    if (t_stop > BP_T_STOP_CAP_US) t_stop = BP_T_STOP_CAP_US;
    e->t_stop_us = t_stop;
    e->rate = BP_RATE_ONE;
    e->stopping = 1;
    e->tau_us = e->goal_us; /* the path time of the last written goal */
    return 0;
}

uint16_t bp_exec_free(const bp_exec_t *e)
{
    return (uint16_t)(BP_EXEC_CAP - e->count);
}

uint32_t bp_exec_horizon_us(const bp_exec_t *e, int64_t now_us)
{
    int64_t h;
    if (e->count == 0u) return 0u;
    h = at(e, (uint16_t)(e->count - 1u))->t_us - (e->stopping ? e->tau_us : now_us);
    if (h <= 0) return 0u;
    return h > (int64_t)UINT32_MAX ? UINT32_MAX : (uint32_t)h;
}
