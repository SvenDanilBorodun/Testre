/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The ported guards of the firmware core (spec B appendix protocol §6). B07a: the boot
 * fingerprint (G1, G2 and the extended EEPROM set of §6.2) and the status-bit decomposition
 * (G12). B07 adds the torque-on guards (edge, wrong way, command clamp, seed, boot band).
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
 * a 2-byte one the little-endian word 0..65535; FIRMWARE is major | minor << 8), or -1 when the
 * READ got no usable reply. */
typedef struct {
    int32_t v[BP_FP_SLOTS];
} bp_probe_servo_t;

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
 * ok 1 with code BP_PROBE_OK when nothing is found. The band and edge rules here are the boot
 * probe's own (the driver's probe_bus); B07's boot_band_ok and edge_parked are the same rules for
 * the kernel. */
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

#endif /* BP_GUARDS_H */
