/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The read-only boot probe (spec B, B03; appendix protocol §5.1): PING ids 1..16, then for each
 * follower servo that answered the fingerprint registers in the driver's order (B07a's slots),
 * Torque_Enable, and Goal_Position (42) of every servo that reads torqued. No write of any kind.
 * bp_probe_judge turns the snapshot into the board's verdict: the probe code, the torque mask and
 * the kernel state HELLO_ACK reports. Portable C11, <stdint.h> types only.
 */
#ifndef BP_PROBE_H
#define BP_PROBE_H

#include <stdint.h>

#include "bp_hal.h"
#include "guards.h"

#define BP_PROBE_PING_IDS 16          /* ids 1..16: the follower, the extras 7..10, the leader 11..16 */
#define BP_PROBE_TIMEOUT_US 12000u     /* each probe transaction (§5.1: 12 ms per ping) */
#define BP_PROBE_RETRY_US 1000000      /* re-probed every second while not ok (§5.1) */
#define BP_PROBE_FOLLOWER_MASK 0x003Fu /* seen_ids bits of ids 1..6 */
#define BP_PROBE_LEADER_MASK 0xFC00u   /* ids 11..16 */
#define BP_PROBE_EXTRA_MASK 0x03C0u    /* ids 7..10 */

typedef struct {
    uint32_t seen_ids;                                /* bit n-1: id n answered its PING */
    bp_probe_servo_t servos[BP_ARM_N_SERVOS];         /* the fingerprint snapshot (guards.h) */
    int32_t torque_enable[BP_ARM_N_SERVOS];           /* register 40 as read; -1 unread or failed */
    int32_t goal[BP_ARM_N_SERVOS];                    /* register 42 of a servo reading torqued; -1 otherwise */
    bp_fp_verdict_t arm;                              /* bp_fingerprint_check */
    bp_fp_verdict_t servo[BP_ARM_N_SERVOS];           /* each servo's own verdict (HELLO_ACK fp_*) */
    uint16_t probe_code;                              /* BP_PROBE_*: the board's verdict */
    uint8_t kernel_state;                             /* BP_KERNEL_STATE_* (generated, bp_schema.py) */
    uint8_t torque_mask;                              /* bit i: servo id i+1 reads Torque_Enable != 0 */
} bp_probe_result_t;

/* Runs the probe on the bus (bus task only) and judges it. */
void bp_probe_run(const bp_hal_t *hal, bp_probe_result_t *out);

/* Which servos of ids (bit n − 1: id n) read a Torque_Enable that is not 0 now; in *silent those that say nothing, asked twice, for a
 * servo fresh from the shop answers late. Unknown is not off: who asks whether an arm is limp has to look at both (bus task only). */
uint32_t bp_probe_torqued(const bp_hal_t *hal, uint32_t ids, uint32_t *silent);

/* The verdict from the snapshot (seen_ids, servos, torque_enable, goal), in this order:
 *   1. any of ids 11..16 answered           → leader_ids_present (the leader is on the follower bus)
 *   2. the fingerprint verdict is not ok    → its code (B07a: all_silent, missing, model, …)
 *   3. a torque or goal read failed         → read_failed, register 40 or 42, that servo
 *   4. any of ids 7..10 answered            → extra_ids_present
 *   5. otherwise                            → ok
 * Kernel state: BUS_SILENT when none of ids 1..6 answered, else PROVISION_FAULT when the code is
 * not ok, else LIMP / HOLD / MIXED_TORQUE by the torque mask (none / all / some). */
void bp_probe_judge(bp_probe_result_t *r);

#endif /* BP_PROBE_H */
