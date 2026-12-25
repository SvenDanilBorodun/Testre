/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The collision stop's detector (spec B, B16; appendix protocol §7.4; owner O10, N7, M5 = (a)). Pure: no bus, no
 * clock, no allocation; the kernel calls it once per armed cycle and acts on a trip.
 *
 * Per joint 1–5 (the claw is never judged), in the servo's own direction: τ = the joint sign × the gravity torque
 * (gravity.h), ω = vel × RAD_PER_TICK, pred = a·τ + b·sign(ω)·[|vel| > ω0 steps] + c·ω + d (load units, ±1000 =
 * full PWM), r = load − pred. A cycle is a candidate when |r| ≥ θ and |vel| ≤ BP_COLLISION_GATE_STEPS (the
 * low-speed gate, 0.05 rad/s); BP_COLLISION_DEBOUNCE_CYCLES consecutive candidates trip the joint, and the
 * overload status bit (0x20) of a joint that answered trips it at once. So it stops an arm that STANDS on something. A
 * contact does not bring the joints of an arm that is led to rest (the servos give way, and it folds on around it): until
 * the leader stops, only the servos' own torque limit bounds the force (docs/KNOWN-ISSUES.md, B16).
 * A limp joint is not judged and its count restarts. A missed reply (owner decision 2026-12-14): the gravity model reads each joint's last answered
 * position, at most BP_COLLISION_STALE_CYCLES old and only from a joint last read within the gate (coordinator
 * 2026-12-14); a torqued joint is not judged while its own reply is missed or, with a gravity torque
 * (BP_GRAVITY_JOINT_MASK), while a position fails that (a joint not seen since the reset fails it): its count is
 * held, and more than BP_COLLISION_STALE_CYCLES such cycles in a row restart it (coordinator 2026-12-14).
 * A pause never counts, so a trip's candidates still span the whole debounce. The Python reference is
 * edubotics_boardproto/reference/collision.py.
 */
#ifndef BP_COLLISION_H
#define BP_COLLISION_H

#include <stdint.h>

#include "generated/bp_arm_spec.h"

#define BP_COLLISION_N BP_COLLISION_JOINTS
#define BP_COLLISION_AGE_UNKNOWN 255u /* no answer since the last reset */

/* The per-joint residual model (load units, N·m, rad/s; ω0 as ⌊ω0 / RAD_PER_TICK⌋ steps/s). */
typedef struct {
    float a[BP_COLLISION_N], b[BP_COLLISION_N], c[BP_COLLISION_N], d[BP_COLLISION_N], theta[BP_COLLISION_N];
    int32_t omega0_steps[BP_COLLISION_N];
    float hang[BP_COLLISION_N]; /* goal - reading = hang * load of a servo at rest (ticks a load unit) */
} bp_collision_model_t;

/* The arm spec's model (bp_arm_spec.h), the one the kernel judges with. */
extern const bp_collision_model_t bp_collision_compiled;

typedef struct {
    uint8_t count[BP_COLLISION_N];    /* consecutive candidate cycles per joint (held at the debounce) */
    uint8_t age[BP_COLLISION_N];      /* cycles since the joint last answered (0: this one), saturating */
    int32_t last_pos[BP_COLLISION_N]; /* its reading then (ticks) */
    int32_t last_vel[BP_COLLISION_N]; /* and its speed then (steps/s) */
    uint8_t idle[BP_COLLISION_N];     /* torqued cycles in a row it was not judged in, saturating */
} bp_collision_t;

typedef struct {
    uint8_t candidate; /* joints whose reading was a candidate this cycle (bit j = joint j + 1) */
    uint8_t trip;      /* joints that trip this cycle */
    uint8_t overload;  /* of them, those the overload bit tripped */
    float residual[BP_COLLISION_N]; /* r of each judged joint (0 for one not judged) */
} bp_collision_out_t;

void bp_collision_reset(bp_collision_t *c);

/* One armed cycle over this cycle's reading of the six servos (ticks, steps/s, load ±1000, status byte), the
 * torqued joints (the kernel's belief) and the joints that did not answer (their entries are not read). */
void bp_collision_step(bp_collision_t *c, const bp_collision_model_t *m, const int32_t pos[BP_ARM_N_SERVOS],
                       const int32_t vel[BP_ARM_N_SERVOS], const int32_t load[BP_ARM_N_SERVOS],
                       const uint8_t status[BP_ARM_N_SERVOS], uint8_t torqued, uint8_t missed,
                       bp_collision_out_t *out);

/* 1 when the detector is armed in kernel_state with the scope bits (CONFIG key 1's bits, the compiled ones
 * included): TELEOP always once the model is fitted (BP_COLLISION_FITTED), SETPOINT with its bit, MOVING and STOPPING
 * (PROGRAM) with theirs. A model nobody has fitted judges only where CONFIG asks for it: it does not know the arm's
 * weight, and a sound arm at rest reads as a push. */
int bp_collision_in_scope(uint8_t kernel_state, uint8_t scope_bits, int fitted);

/* HOLD_MEASURED's six goals from this cycle's readings (the trip's hold, and STOP's; coordinator 2026-12-25). A servo
 * stands off its goal by what it carries, so the bare reading as the goal lets an arm sink by its hang, each time it is
 * taken; the goal it had, less nothing, presses on. Here a joint holds at its reading plus the hang the model expects
 * there at rest: neither. The bare reading while the model is not fitted, and in a cycle in which a joint of the arm did
 * not answer (the model needs the whole pose). A joint that did not answer keeps goal[j] (its reading may be a second
 * old, FW-6); a limp one's value is never written (kernel.c gives it its reading). The hang never takes a goal out of the window a command may name; a reading
 * outside it is held as it is (a guard must not create motion). An arm that carries something the model does not know
 * still sinks, by what that adds to its hang. */
void bp_collision_hold(const bp_collision_model_t *m, int fitted, const int32_t pos[BP_ARM_N_SERVOS],
                       const int32_t goal[BP_ARM_N_SERVOS], uint8_t torqued, uint8_t missed,
                       int32_t held[BP_ARM_N_SERVOS]);

/* A residual as EVENT collision carries it: rounded half away from zero, held in the signed 16-bit range. */
int32_t bp_collision_residual_word(float r);

#endif /* BP_COLLISION_H */
