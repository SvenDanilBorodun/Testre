/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The collision stop's detector; see collision.h. */
#include "collision.h"

#include <math.h>

#include "generated/bp_msgs.h"
#include "gravity.h"

/* Mutants exist only in the host mutant tests (-DBP_MUTANT=<n> with -DBP_HOST_BUILD); a firmware build that
 * defines BP_MUTANT does not compile. Here 160–173, 176–184, 190, 192 and 193 (test_native_collision.py::Mutants). */
#if defined(BP_MUTANT) && !defined(BP_HOST_BUILD)
#error "BP_MUTANT is for the host mutant tests only"
#endif
/* A production build carries the stop fitted from a B6 record (arm_spec.py's COLLISION_FIT_RECORD), never the design
 * values; the bench variant, on which B6 itself runs before any fit, and the host builds are exempt. */
#if defined(BP_VARIANT) && BP_VARIANT == BP_VARIANT_PROD && !defined(BP_HOST_BUILD) && !BP_COLLISION_FITTED
#error "a production build needs the collision stop fitted from a B6 record (arm_spec.py COLLISION_FIT_RECORD)"
#endif
#if defined(BP_MUTANT)
#define BP_MUTANT_IS(n) (BP_MUTANT == (n))
#else
#define BP_MUTANT_IS(n) 0
#endif

#define N BP_COLLISION_N

#if BP_MUTANT_IS(162)
#define DEBOUNCE (BP_COLLISION_DEBOUNCE_CYCLES - 1)
#elif BP_MUTANT_IS(163)
#define DEBOUNCE (BP_COLLISION_DEBOUNCE_CYCLES + 1)
#else
#define DEBOUNCE BP_COLLISION_DEBOUNCE_CYCLES
#endif

const bp_collision_model_t bp_collision_compiled = {
    BP_COLLISION_A_INIT, BP_COLLISION_B_INIT, BP_COLLISION_C_INIT, BP_COLLISION_D_INIT, BP_COLLISION_THETA_INIT,
    BP_COLLISION_OMEGA0_STEPS_INIT, BP_HANG_TICKS_PER_LOAD_INIT,
};

static const int32_t k_sign[BP_ARM_N_SERVOS] = BP_ARM_JOINT_SIGNS_INIT;

void bp_collision_reset(bp_collision_t *c)
{
    int j;
    for (j = 0; j < N; j++) {
        c->count[j] = 0;
#if BP_MUTANT_IS(183)
        c->age[j] = 0;
#else
        c->age[j] = BP_COLLISION_AGE_UNKNOWN;
#endif
        c->last_pos[j] = 0;
        c->last_vel[j] = 0;
        c->idle[j] = 0;
    }
}

/* A torqued joint not judged this cycle: its count is held, and more than BP_COLLISION_STALE_CYCLES such cycles in a
 * row restart it. */
static void not_judged(bp_collision_t *c, int j)
{
    if (c->idle[j] < BP_COLLISION_AGE_UNKNOWN) c->idle[j]++;
#if BP_MUTANT_IS(180)
    if (c->idle[j] >= BP_COLLISION_STALE_CYCLES) c->count[j] = 0;
#else
    if (c->idle[j] > BP_COLLISION_STALE_CYCLES) c->count[j] = 0;
#endif
}

static float predicted(const bp_collision_model_t *m, int j, float tau, int32_t vel)
{
    const float omega = (float)vel * BP_RAD_PER_TICK_F;
    float friction = 0.0f;
#if BP_MUTANT_IS(169)
    if (vel >= m->omega0_steps[j] || -vel >= m->omega0_steps[j]) friction = vel > 0 ? 1.0f : -1.0f;
#elif BP_MUTANT_IS(170)
    if (vel > m->omega0_steps[j] || -vel > m->omega0_steps[j]) friction = vel > 0 ? -1.0f : 1.0f;
#else
    if (vel > m->omega0_steps[j] || -vel > m->omega0_steps[j]) friction = vel > 0 ? 1.0f : -1.0f;
#endif
#if BP_MUTANT_IS(177)
    return m->a[j] * tau + m->b[j] * friction + m->c[j] * omega + m->d[j];
#else
    return m->a[j] * ((float)k_sign[j] * tau) + m->b[j] * friction + m->c[j] * omega + m->d[j];
#endif
}

void bp_collision_step(bp_collision_t *c, const bp_collision_model_t *m, const int32_t pos[BP_ARM_N_SERVOS],
                       const int32_t vel[BP_ARM_N_SERVOS], const int32_t load[BP_ARM_N_SERVOS],
                       const uint8_t status[BP_ARM_N_SERVOS], uint8_t torqued, uint8_t missed,
                       bp_collision_out_t *out)
{
    float q[N], tau[N];
    int j, fed = 1;
    out->candidate = out->trip = out->overload = 0;
    for (j = 0; j < N; j++) {
        out->residual[j] = 0.0f;
        tau[j] = 0.0f;
        if (missed & (1u << j)) {
            if (c->age[j] < BP_COLLISION_AGE_UNKNOWN) c->age[j]++;
        } else {
            c->age[j] = 0;
            c->last_pos[j] = pos[j];
            c->last_vel[j] = vel[j];
        }
#if BP_MUTANT_IS(190)
        if (c->age[j] > BP_COLLISION_STALE_CYCLES) fed = 0;
#elif !BP_MUTANT_IS(167)
        if (c->age[j] > 0 && (c->age[j] > BP_COLLISION_STALE_CYCLES || c->last_vel[j] > BP_COLLISION_GATE_STEPS ||
                              -c->last_vel[j] > BP_COLLISION_GATE_STEPS))
            fed = 0;
#endif
    }
#if BP_MUTANT_IS(168)
    if (missed & (1u << N)) fed = 0;
#endif
    if (fed) {
        for (j = 0; j < N; j++) {
#if BP_MUTANT_IS(181)
            const int32_t at = pos[j];
#else
            const int32_t at = c->last_pos[j];
#endif
#if BP_MUTANT_IS(178)
            q[j] = (float)(at - BP_CENTER_TICK) * BP_RAD_PER_TICK_F;
#else
            q[j] = (float)(at - BP_CENTER_TICK) * BP_RAD_PER_TICK_F * (float)k_sign[j];
#endif
        }
        bp_gravity_tau(q, tau);
    }
    for (j = 0; j < N; j++) {
        const uint8_t bit = (uint8_t)(1u << j);
        float r;
        int candidate;
#if BP_MUTANT_IS(171)
        (void)torqued;
#else
        if (!(torqued & bit)) {
            c->count[j] = 0;
            c->idle[j] = 0;
            continue;
        }
#endif
        if (missed & bit) {
#if BP_MUTANT_IS(179)
            c->count[j] = 0;
#else
            not_judged(c, j);
#endif
            continue;
        }
#if BP_MUTANT_IS(164)
        (void)status;
#else
        if (status[j] & BP_STATUS_BIT_OVERLOAD) {
            out->trip = (uint8_t)(out->trip | bit);
            out->overload = (uint8_t)(out->overload | bit);
        }
#endif
#if BP_MUTANT_IS(182)
        if (!fed) {
            not_judged(c, j);
            continue;
        }
#elif BP_MUTANT_IS(184)
        if ((BP_GRAVITY_JOINT_MASK & bit) && !fed) {
            c->count[j] = 0;
            continue;
        }
#elif BP_MUTANT_IS(192)
        if ((BP_GRAVITY_JOINT_MASK & bit) && !fed) continue; /* held without a bound */
#else
        if ((BP_GRAVITY_JOINT_MASK & bit) && !fed) {
            not_judged(c, j);
            continue;
        }
#endif
        c->idle[j] = 0;
        r = (float)load[j] - predicted(m, j, tau[j], vel[j]);
        out->residual[j] = r;
#if BP_MUTANT_IS(160)
        candidate = fabsf(r) > m->theta[j];
#else
        candidate = fabsf(r) >= m->theta[j];
#endif
#if BP_MUTANT_IS(161)
        candidate = candidate && vel[j] < BP_COLLISION_GATE_STEPS && -vel[j] < BP_COLLISION_GATE_STEPS;
#else
        candidate = candidate && vel[j] <= BP_COLLISION_GATE_STEPS && -vel[j] <= BP_COLLISION_GATE_STEPS;
#endif
        if (candidate) {
            out->candidate = (uint8_t)(out->candidate | bit);
            if (c->count[j] < DEBOUNCE) c->count[j]++;
        } else {
            c->count[j] = 0;
        }
        if (c->count[j] >= DEBOUNCE) out->trip = (uint8_t)(out->trip | bit);
    }
#if BP_MUTANT_IS(165)
    if (status[N] & BP_STATUS_BIT_OVERLOAD) out->trip = (uint8_t)(out->trip | (1u << N));
#elif BP_MUTANT_IS(166)
    if (load[N] >= 1000 || load[N] <= -1000) out->trip = (uint8_t)(out->trip | (1u << N));
#endif
}

void bp_collision_hold(const bp_collision_model_t *m, int fitted, const int32_t pos[BP_ARM_N_SERVOS],
                       const int32_t goal[BP_ARM_N_SERVOS], uint8_t torqued, uint8_t missed,
                       int32_t held[BP_ARM_N_SERVOS])
{
    static const int32_t win_lo[BP_ARM_N_SERVOS] = BP_ARM_WINDOW_LO_INIT;
    static const int32_t win_hi[BP_ARM_N_SERVOS] = BP_ARM_WINDOW_HI_INIT;
    const int32_t top = BP_TICKS_PER_REV - 1 - BP_GOAL_EDGE_MARGIN_TICKS;
    float q[N], tau[N];
    int j;
#if BP_MUTANT_IS(195)
    int knows = 0;
    (void)fitted;
#elif BP_MUTANT_IS(196)
    int knows = !(missed & ((1u << N) - 1u));
    (void)fitted;
#elif BP_MUTANT_IS(197)
    int knows = fitted;
#else
    int knows = fitted && !(missed & ((1u << N) - 1u));
#endif
    if (knows) {
        for (j = 0; j < N; j++) q[j] = (float)(pos[j] - BP_CENTER_TICK) * BP_RAD_PER_TICK_F * (float)k_sign[j];
        bp_gravity_tau(q, tau);
    }
    for (j = 0; j < BP_ARM_N_SERVOS; j++) {
        int32_t lo = win_lo[j] < BP_GOAL_EDGE_MARGIN_TICKS ? BP_GOAL_EDGE_MARGIN_TICKS : win_lo[j];
        int32_t hi = win_hi[j] > top ? top : win_hi[j], at = pos[j];
        if ((torqued & missed) & (1u << j)) {
            held[j] = goal[j];
            continue;
        }
        if (knows && j < N) at += bp_collision_residual_word(m->hang[j] * predicted(m, j, tau[j], 0));
#if !BP_MUTANT_IS(199)
        if (lo > pos[j]) lo = pos[j];
        if (hi < pos[j]) hi = pos[j];
#endif
#if BP_MUTANT_IS(198)
        (void)lo;
        (void)hi;
        held[j] = at;
#else
        held[j] = at < lo ? lo : at > hi ? hi : at;
#endif
    }
}

int bp_collision_in_scope(uint8_t kernel_state, uint8_t scope_bits, int fitted)
{
    switch (kernel_state) {
    case BP_KERNEL_STATE_TELEOP:
#if BP_MUTANT_IS(176)
        return fitted && ((scope_bits >> BP_COLLISION_SCOPE_BIT_PROGRAM) & 1u);
#elif BP_MUTANT_IS(193)
        return fitted || 1;
#else
        return fitted;
#endif
    case BP_KERNEL_STATE_SETPOINT:
#if BP_MUTANT_IS(172)
        return 1;
#else
        return (scope_bits >> BP_COLLISION_SCOPE_BIT_SETPOINT) & 1u;
#endif
    case BP_KERNEL_STATE_MOVING:
#if !BP_MUTANT_IS(173)
    case BP_KERNEL_STATE_STOPPING:
#endif
        return (scope_bits >> BP_COLLISION_SCOPE_BIT_PROGRAM) & 1u;
    default:
        return 0;
    }
}

int32_t bp_collision_residual_word(float r)
{
    if (r > 32767.0f) r = 32767.0f;
    if (r < -32768.0f) r = -32768.0f;
    return r >= 0.0f ? (int32_t)(r + 0.5f) : -(int32_t)(-r + 0.5f);
}
