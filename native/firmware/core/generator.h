/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * SETPOINT's acceptance and the target generator (spec B, B08; appendix protocol §5.4; owner MD1/MD2).
 * Pure: no bus, no clock, no allocation. Portable C11, <stdint.h> fixed-width types only; every
 * product of µs and ticks is int64_t (a 32-bit `long` differs on the ESP32, main spec §12 P50).
 *
 * Acceptance (the link task, before a frame replaces the current one): outside mode TELEOP or
 * SETPOINT a frame is refused with rule 5; else on the first failing rule, W_j = the window ∩ the
 * command band (arm_spec SETPOINT_WINDOWS):
 *   R0  q_j ∈ W_j        R1  |v_ff_j| ≤ V_j        R2  span = 0 or 5 000 ≤ span ≤ 100 000 µs
 *   R3  SETPOINT: span = 0 ⇒ v_ff = 0; TELEOP: span = 0
 *   R4  q_j·10⁶ + v_ff_j·S ∈ [lo_j·10⁶, hi_j·10⁶], S = span + G (a SETPOINT row) or H_TELE (TELEOP)
 * An accepted frame becomes the newest, stamped with its arrival (never replacing a later one).
 *
 * The goal of a cycle (the bus task), age = max(0, now − arrival):
 *   no frame since the MODE entry    the held goal, exactly (entering moves nothing)
 *   a SETPOINT row (span > 0)        rha(q·10⁶ + v_ff·min(age, span), 10⁶) clamped into W_j
 *   a rest frame, a TELEOP frame     q
 * With BP_TRACKER (TELEOP and SETPOINT together) the target feeds the tracker instead: a row TRACKs
 * q + v_ff·age while age < span + G, then BRAKEs; TELEOP TRACKs q + v_ff·age while age ≤ H_TELE,
 * then BRAKEs; a rest frame TRACKs q until the joint passes it while moving, then BRAKEs (latched
 * until the next frame). Integer target: pt = rha(q·256·10⁶ + v_ff·256·age, 10⁶), vt = rha(v_ff·256,
 * 100), pt clamped into W_j·256.
 */
#ifndef BP_GENERATOR_H
#define BP_GENERATOR_H

#include <stdint.h>

#include "generated/bp_arm_spec.h"
#include "generated/bp_msgs.h"
#include "tracker.h"

#define BP_SP_ACCEPT 255u /* bp_setpoint_check: no rule failed */

/* The frame side: the link task checks a frame against its own one, the bus task keeps the frame it runs
 * on in another (kernel.c hands the newest across). */
typedef struct {
    uint8_t mode;      /* BP_MODE_TELEOP / BP_MODE_SETPOINT: frames accepted; BP_MODE_HOLD: none */
    uint8_t has_frame;
    bp_setpoint_t frame;
    int64_t arrival_us;
} bp_gen_inbox_t;

/* The bus task's side. */
typedef struct {
    uint8_t mode;
    int32_t held[BP_ARM_N_SERVOS];
    int64_t frame_arrival_us; /* the frame the last cycle used (a new one resets the rest latch) */
    uint8_t had_frame;
    bp_track_cfg_t cfg[BP_ARM_N_SERVOS];
    bp_track_state_t st[BP_ARM_N_SERVOS];
    uint8_t rest_latch[BP_ARM_N_SERVOS];
    uint8_t braking[BP_ARM_N_SERVOS];
    int32_t brake_target[BP_ARM_N_SERVOS]; /* the position at BRAKE entry (only mutant M-T4 reads it) */
    uint8_t law[BP_ARM_N_SERVOS];           /* the last cycle's law per joint (BP_TRACK / BP_BRAKE) */
} bp_gen_t;

/* R0–R4 (and rule 5 outside its mode) of one frame: BP_SP_ACCEPT, or the first failing rule
 * (BP_SETPOINT_RULE_*) with *joint_mask = the joints failing it (0 for a rule about no joint). */
uint8_t bp_setpoint_check(const bp_setpoint_t *f, uint8_t mode, uint8_t *joint_mask);

/* A frame from the link: checked against the inbox's mode, then the newest frame unless a later one
 * is held. Returns bp_setpoint_check's verdict. */
uint8_t bp_gen_offer(bp_gen_inbox_t *in, const bp_setpoint_t *f, int64_t arrival_us, uint8_t *joint_mask);

/* MODE entry into TELEOP or SETPOINT (the bus task, on its own two sides): the old frame and the
 * rest latch discarded, the held goal kept, the tracker started from it with the scaled limits. */
void bp_gen_enter(bp_gen_t *g, bp_gen_inbox_t *in, uint8_t mode, const int32_t held[BP_ARM_N_SERVOS],
                  uint8_t scale_pct);

/* MODE HOLD (or a latch): no frame is accepted any more. */
void bp_gen_leave(bp_gen_t *g, bp_gen_inbox_t *in);

/* The goal of one cycle at board time now_us, from a copy of the inbox. */
void bp_gen_cycle(bp_gen_t *g, const bp_gen_inbox_t *in, int64_t now_us, int32_t goal[BP_ARM_N_SERVOS]);

/* A SETPOINT row's goal at age (tracker off): rha(q·10⁶ + v_ff·min(max(age, 0), span), 10⁶). */
int64_t bp_gen_row_goal(int16_t q, int16_t v_ff, uint32_t span_us, int64_t age_us);

#endif /* BP_GENERATOR_H */
