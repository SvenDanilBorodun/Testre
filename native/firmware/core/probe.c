/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The read-only boot probe; see probe.h. */
#include "probe.h"

#include <string.h>

#include "busio.h"
#include "generated/bp_codes.h"
#include "generated/bp_msgs.h"

static const uint8_t k_slot_reg[BP_FP_SLOTS] = BP_FP_SLOT_REG_INIT;
static const uint8_t k_slot_size[BP_FP_SLOTS] = BP_FP_SLOT_SIZE_INIT;
static const uint8_t k_ids[BP_ARM_N_SERVOS] = BP_ARM_SERVO_IDS_INIT;

/* One register as the fingerprint stores it: the byte or the little-endian word, or -1. */
static int32_t read_register(const bp_hal_t *hal, uint8_t id, uint8_t reg, uint8_t size)
{
    bp_bus_reply_t reply;
    if (bp_bus_read(hal, id, reg, size, BP_PROBE_TIMEOUT_US, &reply) != 0) return -1;
    return size == 2u ? (int32_t)bp_fbus_get_le16(reply.data) : (int32_t)reply.data[0];
}

void bp_probe_run(const bp_hal_t *hal, bp_probe_result_t *out)
{
    uint8_t id;
    size_t k, slot;
    int failed;
    memset(out, 0, sizeof *out);
    for (id = 1; id <= BP_PROBE_PING_IDS; id++)
        if (bp_bus_ping(hal, id, BP_PROBE_TIMEOUT_US)) out->seen_ids |= (uint32_t)1u << (id - 1u);
    for (k = 0; k < BP_ARM_N_SERVOS; k++) {
        uint8_t sid = k_ids[k];
        int answered = (out->seen_ids >> (sid - 1u)) & 1u;
        out->servos[k].v[BP_FP_SLOT_PING] = answered ? 1 : 0;
        out->torque_enable[k] = -1;
        out->goal[k] = -1;
        /* Like the driver's probe_bus, a servo is read no further after its first failed read: the
         * verdict is that read either way, and a servo that answers PING but no READ then costs one
         * timeout, not thirteen (six of them would outlast the bus task's 1 s watchdog). A slot that
         * is not read (Return_Delay before B9, FW-4) is no failure and stops nothing. */
        failed = !answered;
        for (slot = 1; slot < BP_FP_SLOTS; slot++) {
            if (slot == BP_FP_SLOT_RETURN_DELAY && !BP_FP_RETURN_DELAY_JUDGED) {
                out->servos[k].v[slot] = BP_FP_NOT_READ;
                continue;
            }
            out->servos[k].v[slot] = failed ? -1 : read_register(hal, sid, k_slot_reg[slot], k_slot_size[slot]);
            if (out->servos[k].v[slot] < 0) failed = 1;
        }
        if (failed) continue; /* silent, or a read failed: the verdict is that */
        out->torque_enable[k] = read_register(hal, sid, BP_REG_TORQUE_ENABLE, BP_REG_TORQUE_ENABLE_SIZE);
        if (out->torque_enable[k] > 0)
            out->goal[k] = read_register(hal, sid, BP_REG_GOAL_POSITION, BP_REG_GOAL_POSITION_SIZE);
    }
    bp_probe_judge(out);
}

uint32_t bp_probe_torqued(const bp_hal_t *hal, uint32_t ids, uint32_t *silent)
{
    uint32_t on = 0;
    uint8_t id;
    *silent = 0;
    for (id = 1; id <= BP_PROBE_PING_IDS; id++) {
        uint32_t bit = (uint32_t)1u << (id - 1u);
        int32_t torque;
        if (!(ids & bit)) continue;
        torque = read_register(hal, id, BP_REG_TORQUE_ENABLE, BP_REG_TORQUE_ENABLE_SIZE);
        if (torque < 0) torque = read_register(hal, id, BP_REG_TORQUE_ENABLE, BP_REG_TORQUE_ENABLE_SIZE);
        if (torque < 0) *silent |= bit;
        else if (torque > 0) on |= bit;
    }
    return on;
}

void bp_probe_judge(bp_probe_result_t *r)
{
    size_t k;
    uint16_t seen = (uint16_t)(r->seen_ids & 0xFFFFu);
    r->torque_mask = 0;
    for (k = 0; k < BP_ARM_N_SERVOS; k++) {
        bp_fingerprint_servo((uint8_t)k, &r->servos[k], &r->servo[k]);
        if (r->torque_enable[k] > 0) r->torque_mask |= (uint8_t)(1u << k);
    }
    bp_fingerprint_check(r->servos, &r->arm);

    r->probe_code = BP_PROBE_OK;
    if (seen & BP_PROBE_LEADER_MASK) {
        r->probe_code = BP_PROBE_LEADER_IDS_PRESENT;
    } else if (!r->arm.ok) {
        r->probe_code = r->arm.code;
    } else {
        for (k = 0; k < BP_ARM_N_SERVOS; k++) {
            uint8_t reg;
            if (r->servos[k].v[BP_FP_SLOT_PING] != 1) continue;
            if (r->torque_enable[k] < 0) reg = BP_REG_TORQUE_ENABLE;
            else if (r->torque_enable[k] > 0 && r->goal[k] < 0) reg = BP_REG_GOAL_POSITION;
            else continue;
            r->probe_code = BP_PROBE_READ_FAILED;
            r->servo[k].ok = 0;
            r->servo[k].code = BP_PROBE_READ_FAILED;
            r->servo[k].reg = reg;
            r->servo[k].read = 0;
            r->servo[k].expected = 0;
            break;
        }
        if (r->probe_code == BP_PROBE_OK && (seen & BP_PROBE_EXTRA_MASK)) r->probe_code = BP_PROBE_EXTRA_IDS_PRESENT;
    }

    if ((seen & BP_PROBE_FOLLOWER_MASK) == 0u) r->kernel_state = BP_KERNEL_STATE_BUS_SILENT;
    else if (r->probe_code != BP_PROBE_OK) r->kernel_state = BP_KERNEL_STATE_PROVISION_FAULT;
    else if (r->torque_mask == 0u) r->kernel_state = BP_KERNEL_STATE_LIMP;
    else if (r->torque_mask == (uint8_t)((1u << BP_ARM_N_SERVOS) - 1u)) r->kernel_state = BP_KERNEL_STATE_HOLD;
    else r->kernel_state = BP_KERNEL_STATE_MIXED_TORQUE;
}
