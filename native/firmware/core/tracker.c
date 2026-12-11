/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The tracker; see tracker.h. */
#include "tracker.h"

/* Mutants of appendix protocol §6.4 exist only in the host mutant tests (-DBP_MUTANT=<n> with
 * -DBP_HOST_BUILD); a firmware build that defines BP_MUTANT does not compile. The tracker's are
 * M-T1 … M-T5, numbered 101 … 105 here (M-T3 and M-T5 live in the generator). */
#if defined(BP_MUTANT) && !defined(BP_HOST_BUILD)
#error "BP_MUTANT is for the host mutant tests only"
#endif
#if defined(BP_MUTANT)
#define BP_MUTANT_IS(n) (BP_MUTANT == (n))
#else
#define BP_MUTANT_IS(n) 0
#endif

static int32_t clamp32(int32_t x, int32_t lo, int32_t hi)
{
    return x < lo ? lo : (x > hi ? hi : x);
}

int32_t bp_div_rha32(int32_t a, int32_t b)
{
    return a >= 0 ? (a + b / 2) / b : -((-a + b / 2) / b);
}

uint32_t bp_isqrt32(uint32_t n)
{
    uint32_t x = 0, bit = (uint32_t)1 << 30;
    while (bit > n) bit >>= 2;
    while (bit) {
        if (n >= x + bit) {
            n -= x + bit;
            x = (x >> 1) + bit;
        } else {
            x >>= 1;
        }
        bit >>= 2;
    }
    return x;
}

static int32_t brake_speed(const bp_law_t *L, int32_t d)
{
    return (int32_t)bp_isqrt32((uint32_t)(L->Ac2 + 2 * (int64_t)d * L->Aq)) - L->Ac;
}

/* The band-edge constraint: the reaction of a full acceleration reversal (Ae). */
static int32_t edge_speed(const bp_law_t *L, int32_t d)
{
#if BP_MUTANT_IS(102)
    return brake_speed(L, d); /* M-T2: Ac instead of Ae at the band edge */
#else
    return (int32_t)bp_isqrt32((uint32_t)(L->Ae2 + 2 * (int64_t)d * L->Aq)) - L->Ae;
#endif
}

void bp_law_init(bp_law_t *L, int32_t Vq, int32_t Aq, int32_t Jq, int32_t nv)
{
    L->Vq = Vq;
    L->Aq = Aq;
    L->Jq = Jq;
    L->Ac = (int32_t)(((int64_t)Aq * Aq) / (2 * (int64_t)Jq) + (int64_t)Aq * nv);
    L->Ac2 = (int64_t)L->Ac * L->Ac;
    L->Ae = (int32_t)(((int64_t)Aq * Aq) / (int64_t)Jq + (int64_t)Aq * nv);
    L->Ae2 = (int64_t)L->Ae * L->Ae;
}

void bp_tracker_config(bp_track_cfg_t cfg[BP_ARM_N_SERVOS], uint8_t scale_pct)
{
    static const int32_t vq[BP_ARM_N_SERVOS] = BP_TRACKER_VQ_INIT;
    static const int32_t aq[BP_ARM_N_SERVOS] = BP_TRACKER_AQ_INIT;
    static const int32_t jq[BP_ARM_N_SERVOS] = BP_TRACKER_JQ_INIT;
    static const int32_t lo[BP_ARM_N_SERVOS] = BP_SETPOINT_LO_INIT;
    static const int32_t hi[BP_ARM_N_SERVOS] = BP_SETPOINT_HI_INIT;
    int j;
    for (j = 0; j < BP_ARM_N_SERVOS; j++) {
        int32_t v = vq[j] * (int32_t)scale_pct / 100, a = aq[j] * (int32_t)scale_pct / 100;
        bp_law_init(&cfg[j].law, v < 1 ? 1 : v, a < 1 ? 1 : a, jq[j], BP_TRACKER_NV);
        bp_law_init(&cfg[j].stop, vq[j], BP_TRACKER_STOP_AQ, BP_TRACKER_STOP_JQ, BP_TRACKER_NV);
        cfg[j].lo = lo[j] * BP_TRACKER_Q;
        cfg[j].hi = hi[j] * BP_TRACKER_Q;
        cfg[j].nv = BP_TRACKER_NV;
        cfg[j].nlin = BP_TRACKER_NLIN;
    }
}

void bp_tracker_reset(bp_track_state_t *s, const bp_track_cfg_t *cfg, int32_t goal_ticks)
{
    int64_t p = (int64_t)goal_ticks * BP_TRACKER_Q;
    s->p = (int32_t)(p < cfg->lo ? cfg->lo : (p > cfg->hi ? cfg->hi : p));
    s->v = 0;
    s->a = 0;
}

int32_t bp_track_step(const bp_track_cfg_t *cfg, bp_track_state_t *s, int32_t pt_q, int32_t vt_q, int law)
{
    int32_t p = s->p + s->v;
    int32_t goal, v_des, a_des, a;
    const bp_law_t *L;
    if (p < cfg->lo || p > cfg->hi) { /* anti-windup: the band is a hard bound */
        p = clamp32(p, cfg->lo, cfg->hi);
        if ((p == cfg->hi && s->v > 0) || (p == cfg->lo && s->v < 0)) {
            s->v = 0;
            s->a = 0;
        }
    }
    s->p = p;
    goal = bp_div_rha32(p, BP_TRACKER_Q);
    if (law == BP_BRAKE) {
        L = &cfg->stop;
#if BP_MUTANT_IS(104)
        {
            /* M-T4: the BRAKE target frozen once (pt_q, the position at brake entry), tracked with
             * v_t = 0 at the stop limits, instead of the tracker's own position every cycle. */
            int32_t e = pt_q - p, d = e >= 0 ? e : -e;
            int32_t wb = brake_speed(L, d), wl = d / cfg->nlin, w = wb < wl ? wb : wl;
            v_des = clamp32(e >= 0 ? w : -w, -L->Vq, L->Vq);
        }
#else
        v_des = 0; /* the target is the tracker's own position, re-read every cycle */
#endif
    } else {
        int32_t e = pt_q - p;
        int32_t d = e >= 0 ? e : -e;
        int32_t wb = brake_speed(&cfg->law, d);
        int32_t wl = d / cfg->nlin;
        int32_t w = wb < wl ? wb : wl;
        int64_t vd = (int64_t)vt_q + (e >= 0 ? w : -w);
        L = &cfg->law;
        v_des = (int32_t)(vd < -L->Vq ? -L->Vq : (vd > L->Vq ? L->Vq : vd));
        v_des = clamp32(v_des, -edge_speed(L, p - cfg->lo), edge_speed(L, cfg->hi - p));
    }
    a_des = clamp32(bp_div_rha32(v_des - s->v, cfg->nv), -L->Aq, L->Aq);
#if BP_MUTANT_IS(101)
    a = a_des; /* M-T1: the jerk clamp dropped */
#else
    a = clamp32(a_des, s->a - L->Jq, s->a + L->Jq);
#endif
    s->v = clamp32(s->v + a, -L->Vq, L->Vq);
    s->a = a;
    return goal;
}
