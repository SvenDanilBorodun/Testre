/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* SETPOINT's acceptance and the target generator; see generator.h. */
#include "generator.h"

#include <string.h>

#include "executor.h"

/* Mutants of appendix protocol §6.4 exist only in the host mutant tests (-DBP_MUTANT=<n> with
 * -DBP_HOST_BUILD); a firmware build that defines BP_MUTANT does not compile. Here: M-T3 (103) and
 * M-T5 (105), the tracker's target selection. */
#if defined(BP_MUTANT) && !defined(BP_HOST_BUILD)
#error "BP_MUTANT is for the host mutant tests only"
#endif
#if defined(BP_MUTANT)
#define BP_MUTANT_IS(n) (BP_MUTANT == (n))
#else
#define BP_MUTANT_IS(n) 0
#endif

#define N BP_ARM_N_SERVOS
#define MILLION 1000000

static const int32_t k_lo[N] = BP_SETPOINT_LO_INIT;
static const int32_t k_hi[N] = BP_SETPOINT_HI_INIT;
static const int32_t k_v[N] = BP_SETPOINT_V_INIT;

/* How long the generator extrapolates a frame at most (R4's S). */
static int64_t reach_us(uint32_t span_us, uint8_t mode)
{
    if (mode == BP_MODE_TELEOP) return BP_H_TELE_US;
    return span_us ? (int64_t)span_us + BP_GENERATOR_GRACE_US : 0;
}

uint8_t bp_setpoint_check(const bp_setpoint_t *f, uint8_t mode, uint8_t *joint_mask)
{
    uint8_t mask = 0;
    int j;
    int64_t s;
    *joint_mask = 0;
    if (mode != BP_MODE_TELEOP && mode != BP_MODE_SETPOINT) return BP_SETPOINT_RULE_OUTSIDE_MODE;
    for (j = 0; j < N; j++)
        if (f->tick[j] < k_lo[j] || f->tick[j] > k_hi[j]) mask = (uint8_t)(mask | (1u << j));
    if (mask) {
        *joint_mask = mask;
        return BP_SETPOINT_RULE_R0;
    }
    for (j = 0; j < N; j++) {
        int32_t v = f->v_ff[j] < 0 ? -(int32_t)f->v_ff[j] : f->v_ff[j];
        if (v > k_v[j]) mask = (uint8_t)(mask | (1u << j));
    }
    if (mask) {
        *joint_mask = mask;
        return BP_SETPOINT_RULE_R1;
    }
    if (f->span_us != 0u && (f->span_us < BP_SPAN_MIN_US || f->span_us > BP_SPAN_MAX_US)) return BP_SETPOINT_RULE_R2;
    if (mode == BP_MODE_SETPOINT && f->span_us == 0u) {
        for (j = 0; j < N; j++)
            if (f->v_ff[j] != 0) mask = (uint8_t)(mask | (1u << j));
        if (mask) {
            *joint_mask = mask;
            return BP_SETPOINT_RULE_R3;
        }
    }
    if (mode == BP_MODE_TELEOP && f->span_us != 0u) return BP_SETPOINT_RULE_R3;
    s = reach_us(f->span_us, mode);
    for (j = 0; j < N; j++) {
        int64_t x = (int64_t)f->tick[j] * MILLION + (int64_t)f->v_ff[j] * s;
        if (x < (int64_t)k_lo[j] * MILLION || x > (int64_t)k_hi[j] * MILLION) mask = (uint8_t)(mask | (1u << j));
    }
    if (mask) {
        *joint_mask = mask;
        return BP_SETPOINT_RULE_R4;
    }
    return BP_SP_ACCEPT;
}

uint8_t bp_gen_offer(bp_gen_inbox_t *in, const bp_setpoint_t *f, int64_t arrival_us, uint8_t *joint_mask)
{
    uint8_t verdict = bp_setpoint_check(f, in->mode, joint_mask);
    if (verdict != BP_SP_ACCEPT) return verdict;
    if (!in->has_frame || arrival_us >= in->arrival_us) { /* a frame never replaces a later one */
        in->frame = *f;
        in->arrival_us = arrival_us;
        in->has_frame = 1;
    }
    return verdict;
}

void bp_gen_enter(bp_gen_t *g, bp_gen_inbox_t *in, uint8_t mode, const int32_t held[N], uint8_t scale_pct)
{
    int j;
    in->mode = mode;
    in->has_frame = 0;
    in->arrival_us = 0;
    g->mode = mode;
    g->had_frame = 0;
    g->frame_arrival_us = 0;
    memcpy(g->held, held, sizeof g->held);
    bp_tracker_config(g->cfg, scale_pct);
    for (j = 0; j < N; j++) {
        bp_tracker_reset(&g->st[j], &g->cfg[j], held[j]);
        g->rest_latch[j] = 0;
        g->braking[j] = 0;
        g->brake_target[j] = g->st[j].p;
        g->law[j] = BP_TRACK;
    }
}

void bp_gen_leave(bp_gen_t *g, bp_gen_inbox_t *in)
{
    in->mode = BP_MODE_HOLD;
    in->has_frame = 0;
    g->mode = BP_MODE_HOLD;
    g->had_frame = 0;
}

int64_t bp_gen_row_goal(int16_t q, int16_t v_ff, uint32_t span_us, int64_t age_us)
{
    int64_t age = age_us < 0 ? 0 : age_us;
    if (age > (int64_t)span_us) age = (int64_t)span_us;
    return bp_div_rha((int64_t)q * MILLION + (int64_t)v_ff * age, MILLION);
}

#if defined(BP_TRACKER) && BP_TRACKER
static void tracker_cycle(bp_gen_t *g, const bp_gen_inbox_t *in, int64_t age, int32_t goal[N])
{
    const bp_setpoint_t *f = &in->frame;
    int j;
    for (j = 0; j < N; j++) {
        int law = BP_TRACK;
        int64_t pt, lo = (int64_t)k_lo[j] * BP_TRACKER_Q, hi = (int64_t)k_hi[j] * BP_TRACKER_Q;
        int32_t vt = 0;
        int64_t target_age = age;
        if (g->mode == BP_MODE_SETPOINT && f->span_us == 0u) {
            /* a rest frame: go to q and stop; never return after passing it */
            int32_t e = (int32_t)(f->tick[j] * BP_TRACKER_Q - g->st[j].p);
            int32_t v = g->st[j].v;
            if (g->rest_latch[j] || (v != 0 && (e > 0) != (v > 0) && (v < 0 ? -v : v) > BP_TRACKER_Q / 4)) {
                g->rest_latch[j] = 1;
                law = BP_BRAKE;
            }
            target_age = 0;
        } else if (g->mode == BP_MODE_SETPOINT) {
#if BP_MUTANT_IS(103)
            if (!(age < (int64_t)f->span_us)) law = BP_BRAKE; /* M-T3: BRAKE at span without the grace */
#else
            if (!(age < (int64_t)f->span_us + BP_GENERATOR_GRACE_US)) law = BP_BRAKE;
#endif
            vt = bp_div_rha32((int32_t)f->v_ff[j] * BP_TRACKER_Q, 100);
        } else {
#if BP_MUTANT_IS(105)
            if (!(age <= 15000)) law = BP_BRAKE; /* M-T5: TELEOP brakes at 15 ms instead of H_TELE */
#else
            if (!(age <= BP_H_TELE_US)) law = BP_BRAKE;
#endif
            vt = bp_div_rha32((int32_t)f->v_ff[j] * BP_TRACKER_Q, 100);
        }
        pt = bp_div_rha((int64_t)f->tick[j] * BP_TRACKER_Q * MILLION + (int64_t)f->v_ff[j] * BP_TRACKER_Q * target_age,
                        MILLION);
        if (pt < lo) pt = lo;
        if (pt > hi) pt = hi;
        if (law == BP_BRAKE) {
            if (!g->braking[j]) g->brake_target[j] = g->st[j].p;
            g->braking[j] = 1;
            vt = 0;
            pt = g->brake_target[j];
        } else {
            g->braking[j] = 0;
        }
        g->law[j] = (uint8_t)law;
        goal[j] = bp_track_step(&g->cfg[j], &g->st[j], (int32_t)pt, vt, law);
    }
}
#else
static int32_t clamp_w(int j, int64_t x)
{
    return (int32_t)(x < k_lo[j] ? k_lo[j] : (x > k_hi[j] ? k_hi[j] : x));
}
#endif

void bp_gen_cycle(bp_gen_t *g, const bp_gen_inbox_t *in, int64_t now_us, int32_t goal[N])
{
    int j;
    int64_t age;
    if (!in->has_frame) {
        memcpy(goal, g->held, sizeof g->held); /* until the first frame: exactly the held goal */
        return;
    }
    if (!g->had_frame || in->arrival_us != g->frame_arrival_us) { /* a new frame */
        for (j = 0; j < N; j++) g->rest_latch[j] = 0;
        g->frame_arrival_us = in->arrival_us;
        g->had_frame = 1;
    }
    age = now_us - in->arrival_us;
    if (age < 0) age = 0;
#if defined(BP_TRACKER) && BP_TRACKER
    tracker_cycle(g, in, age, goal);
#else
    for (j = 0; j < N; j++) {
        if (g->mode == BP_MODE_SETPOINT && in->frame.span_us != 0u)
            goal[j] = clamp_w(j, bp_gen_row_goal(in->frame.tick[j], in->frame.v_ff[j], in->frame.span_us, age));
        else
            goal[j] = clamp_w(j, in->frame.tick[j]);
    }
#endif
}
