/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The tracker (spec B, B08; appendix protocol §5.4 „Tracker"; owner MD6/MD8): a per-joint,
 * jerk-limited, velocity-feed-forward tracker in Q8 integers, the C port of the research's
 * sim/tracker2.py::TrackerI2 (sim/c/bp_track2.c), bit for bit. Pure, no allocation; portable C11,
 * <stdint.h> fixed-width types only.
 *
 * The kernel uses it only in a BP_TRACKER build (TELEOP and SETPOINT together), which no shipped
 * build is until X1's rule and the owner switch it on (MD6). Per cycle and joint (p, v, a in Q8
 * ticks per cycle^k):
 *   p = clamp(p + v, lo, hi)   (anti-windup: v = a = 0 when clamped against v)   goal = rha(p / 256)
 *   TRACK: e = p_t − p; w = min(isqrt(Ac² + 2|e|·A) − Ac, |e| / n_lin);
 *          v_des = clamp(v_t + sign(e)·w, −V, V), then clamp(v_des, −edge(p − lo), edge(hi − p))
 *   BRAKE: v_des = 0 at the stop limits (the target is the tracker's own position every cycle)
 *   a_des = clamp(rha((v_des − v) / n_v), −A, A); a = clamp(a_des, a − J, a + J); v = clamp(v + a, −V, V)
 *   Ac = A²/(2J) + A·n_v; edge(d) = isqrt(Ae² + 2d·A) − Ae with Ae = A²/J + A·n_v.
 * The radicands stay below 2³¹ for the limits the arm spec carries: render.py asserts isqrt32_ok.
 */
#ifndef BP_TRACKER_H
#define BP_TRACKER_H

#include <stdint.h>

#include "generated/bp_arm_spec.h"

#define BP_TRACK 0
#define BP_BRAKE 1

typedef struct {
    int32_t Vq, Aq, Jq, Ac, Ae;
    int64_t Ac2, Ae2;
} bp_law_t;

typedef struct {
    bp_law_t law, stop;
    int32_t lo, hi; /* the band W_j in Q8 */
    int32_t nv, nlin;
} bp_track_cfg_t;

typedef struct {
    int32_t p, v, a;
} bp_track_state_t;

/* floor(sqrt(n)) for n < 2^31 (16 iterations of 32-bit work). */
uint32_t bp_isqrt32(uint32_t n);

/* rounded half away from zero, b > 0 (int32). */
int32_t bp_div_rha32(int32_t a, int32_t b);

void bp_law_init(bp_law_t *L, int32_t Vq, int32_t Aq, int32_t Jq, int32_t nv);

/* The arm spec's per-joint table, Vq and Aq scaled to max(1, ⌊x·scale_pct/100⌋) (CONFIG key 4;
 * the stop limits and Jq never), the bands W_j. */
void bp_tracker_config(bp_track_cfg_t cfg[BP_ARM_N_SERVOS], uint8_t scale_pct);

/* p = clamp(goal·256, lo, hi), v = a = 0 (MODE entry: entering moves nothing). */
void bp_tracker_reset(bp_track_state_t *s, const bp_track_cfg_t *cfg, int32_t goal_ticks);

/* One cycle of one joint: the Goal_Position to write. pt_q, vt_q: the Q8 target and its velocity
 * per cycle (TRACK); law BP_TRACK or BP_BRAKE. */
int32_t bp_track_step(const bp_track_cfg_t *cfg, bp_track_state_t *s, int32_t pt_q, int32_t vt_q, int law);

#endif /* BP_TRACKER_H */
