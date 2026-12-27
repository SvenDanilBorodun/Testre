/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The ported guards of the firmware core (spec B appendix protocol §6). B07a: the boot
 * fingerprint (G1, G2 and the extended EEPROM set of §6.2) and the status-bit decomposition
 * (G12). B07: the torque-on guards — boot band (G3), edge with its transition gate (G4), seed
 * (G5), wrong way (G6), command clamp (G7) — each equal to today's driver over every value a
 * decoded position can take (vector families band, edge, edge_gate, seed, wrong_way, clamp).
 * Pure functions: no bus, no clock, no state. Portable C11, <stdint.h> types only.
 */
#ifndef BP_GUARDS_H
#define BP_GUARDS_H

#include <stdint.h>

#include "generated/bp_arm_spec.h"

/* One follower servo's boot snapshot: one value per fingerprint slot (BP_FP_SLOT_*, in
 * arm_spec.py's FINGERPRINT_SLOTS order; the register and size of each slot are
 * BP_FP_SLOT_REG_INIT / BP_FP_SLOT_SIZE_INIT). v[BP_FP_SLOT_PING] is 1 when the servo answered
 * its PING, else 0. Every other slot holds the register's raw content (a 1-byte register 0..255,
 * a 2-byte one the little-endian word 0..65535; FIRMWARE is major | minor << 8), -1 when the
 * READ got no usable reply, or BP_FP_NOT_READ for a slot the probe does not read. */
typedef struct {
    int32_t v[BP_FP_SLOTS];
} bp_probe_servo_t;

/* Register 7 (Return_Delay) is read AND judged once B9 has read it on both models (arm_spec.py's
 * RETURN_DELAY_CHECKED, FX-C9); until then the probe does not even read it: the vendor table calls
 * the register reserved, and a failed read would fail the servo's boot (FW-4). A host test build may
 * switch it on to prove the rule before then; nothing can switch it off once the arm spec turns it
 * on. */
#if BP_FP_CHECK_RETURN_DELAY || (defined(BP_HOST_BUILD) && defined(BP_TEST_CHECK_RETURN_DELAY))
#define BP_FP_RETURN_DELAY_JUDGED 1
#else
#define BP_FP_RETURN_DELAY_JUDGED 0
#endif

/* The value of a slot the probe does not read (never a failed read, never judged). */
#define BP_FP_NOT_READ (-2)

/* The verdict on the whole arm: the FIRST finding, in this order (the driver's probe_bus order,
 * then §6.2's checks after it, so a verdict differs from the driver's only where the driver
 * accepts):
 *   1. no servo answers its ping                → all_silent (servo 0)
 *   2. a servo does not answer                  → missing (the first, in id order)
 *   3. a model unread or not an accepted STS    → model (register 3, read = the model or 0)
 *   4. per servo in id order: a failed read of mode, phase, the limits, present, firmware or
 *      resolution → read_failed (register = the first failed read in that order); mode ≠ 0 →
 *      mode; Phase bit 4 → phase (expected = the byte with bit 4 cleared); a limit more than
 *      BP_FP_WINDOW_TOLERANCE_TICKS from the designed window → window (min checked first);
 *      the decoded present outside window ± BP_BOOT_POSITION_TOLERANCE_TICKS → band; present
 *      within BP_EDGE_REFUSE_MARGIN_TICKS of the tick-0/4095 edge → edge_at_boot
 *      (read = the raw Present_Position word; the angular resolution is reported, never judged)
 *   5. per servo in id order: a failed read of Max_Torque_Limit, Protection_Current,
 *      Overload_Torque, [Return_Delay once B9 enables it], Response_Status_Level → read_failed;
 *      then each against the provisioned value, in that order → max_torque, protection_current,
 *      overload_torque, [return_delay], response_level (read and expected filled).
 * ok 1 with code BP_PROBE_OK when nothing is found. The band and the edge are judged by
 * bp_boot_band_ok and bp_edge_parked below — one implementation each for the boot probe and the
 * kernel. */
typedef struct {
    uint8_t ok;
    uint8_t servo;     /* the servo id of the finding (0: none, or the whole bus for all_silent) */
    uint16_t code;     /* BP_PROBE_* (generated/bp_codes.h) */
    uint8_t reg;       /* the register of the finding (0 when the finding names none) */
    uint16_t read;     /* the value read (0 when the finding has none) */
    uint16_t expected; /* the provisioned value (0 when the finding has none) */
} bp_fp_verdict_t;

void bp_fingerprint_check(const bp_probe_servo_t servos[BP_ARM_N_SERVOS], bp_fp_verdict_t *out);

/* One servo's own verdict (HELLO_ACK's per-servo fp_code, fp_register, fp_read, fp_expected): the
 * first finding of the servo at joint index (0 .. BP_ARM_N_SERVOS-1), in the order the arm check
 * judges a servo — missing, model, the driver's checks of step 4, then step 5. out->servo is the
 * servo's id in every case; ok 1 with BP_PROBE_OK when the servo has no finding. Whenever the
 * arm's verdict names a servo, that servo's own verdict carries the same code, register, read
 * and expected value. */
void bp_fingerprint_servo(uint8_t index, const bp_probe_servo_t *servo, bp_fp_verdict_t *out);

/* The status byte of a reply, decomposed like the bus module's describe_error_bits: named[0 ..
 * return) = the set named bits (their masks) in BP_STATUS_BITS_INIT order, the rest of named[]
 * zeroed; *unnamed = every set bit no name covers (reported by value, never dropped). The
 * German text is the PC's (texts_de). */
uint8_t bp_describe_status_bits(uint8_t status, uint8_t named[BP_STATUS_BITS_N], uint8_t *unnamed);

/* ── the torque-on guards (B07). Every function is total over int32_t; the vectors cover every
 * value a decoded position can take (−32767 … 32767) and each threshold edge. ── */

/* G3, the boot plausibility band: 1 when the decoded present of joint (0 .. BP_ARM_N_SERVOS-1) lies
 * in [window_lo − tolerance, window_hi + tolerance] (both ends included), else 0 — also 0 for a
 * joint index past the arm. The driver's probe_bus check; like its code, a tolerance of 4096 or
 * more does NOT switch the check off: a reading beyond the widened window is still refused. The
 * boot probe passes BP_BOOT_POSITION_TOLERANCE_TICKS. */
int bp_boot_band_ok(uint8_t joint, int32_t present, int32_t tolerance);

/* G4, the edge rule: 1 when the decoded present lies within margin ticks of the tick-0/4095
 * register edge — min(present, 4095 − present) < margin, so a negative or over-range reading is
 * parked too (a reading that cannot be placed is refused). margin <= 0 disables it (0), as the
 * driver's rollback does. The driver's edge_parked_joints for one joint. */
int bp_edge_parked(int32_t present, int32_t margin);

/* G4 with its transition gate (appendix protocol §5.3(3)): the joints (bit k = joint k) whose
 * present parks them on the register edge (bp_edge_parked, BP_EDGE_REFUSE_MARGIN_TICKS), judged
 * only on a torque-on TRANSITION — not every joint believed on in torque_mask (bits 0 .. 5; the
 * bits above the arm name no joint) — or while bus_fault (nonzero = latched) is up; else 0. The
 * driver's `[] if _torque_on and not _bus_fault else edge_parked_joints(ticks)`, its one belief
 * for the arm being "every joint believed on". A nonzero result refuses the torque-on `edge`. */
uint8_t bp_edge_refusal(const int32_t present[BP_ARM_N_SERVOS], uint8_t torque_mask, uint8_t bus_fault);

/* G3 for a torque-on: the joints (bit k = joint k) whose present lies outside the boot band, BP_BOOT_POSITION_TOLERANCE_TICKS
 * beyond their window. */
uint8_t bp_band_refusal(const int32_t present[BP_ARM_N_SERVOS]);

/* G5, the torque-on seed of joint: *written = the decoded present clamped into the register range
 * 0 .. 4095 (Goal = Present; exempt from the command clamp — a guard must not create motion),
 * *effective = that tick clamped into the joint's EEPROM window (the goal the servo then holds,
 * the one the wrong-way check compares against). Returns 1, or 0 for a joint index past the arm
 * (nothing written). */
int bp_seed_effective_goal(uint8_t joint, int32_t present, int32_t *written, int32_t *effective);

/* G6, the post-energise wrong-way predicate: 1 when |goal − present| > threshold AND the wrapped
 * distance 4096 − |goal − present| is shorter (the servo's naive loop takes the long way round).
 * threshold <= 0 disables it (0). Depends on the error alone; a negative or over-range present
 * aborts. The kernel passes BP_TORQUE_ABORT_ERROR_TICKS. */
int bp_wrong_way(int32_t goal, int32_t present, int32_t threshold);

/* G7, the per-cycle command clamp: the tick clamped into the register range 0 .. 4095, then into
 * [margin, 4095 − margin] (the driver's rad_to_command_tick after rad_to_tick, in its order:
 * max(margin, min(4095 − margin, tick))). margin <= 0 disables the margin (the register clamp
 * stays). The kernel passes BP_GOAL_EDGE_MARGIN_TICKS. */
int32_t bp_cmd_clamp(int32_t tick, int32_t margin);

#endif /* BP_GUARDS_H */
