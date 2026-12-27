/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The bus-cycle monitor rule and the flash rule; see monitor.h. */
#include "monitor.h"

#include "generated/bp_msgs.h"

void bp_monitor_init(bp_monitor_t *m)
{
    m->started = 0;
    m->progress = 0;
    m->epoch = 0;
    m->since_us = 0;
}

int bp_monitor_should_restart(bp_monitor_t *m, uint32_t bus_progress, uint32_t flash_epoch, int64_t before_us,
                              int64_t after_us, uint8_t kernel_state)
{
    if (!m->started || kernel_state == BP_KERNEL_STATE_PASSTHROUGH || kernel_state == BP_KERNEL_STATE_UPDATE ||
        bus_progress != m->progress || flash_epoch != m->epoch || (flash_epoch & 1u)) {
        /* progress, a relaxed state, or a flash operation during (or since the start of) the span:
         * a new quiet span begins here */
        m->started = 1;
        m->progress = bus_progress;
        m->epoch = flash_epoch;
        m->since_us = after_us;
        return 0;
    }
    return before_us - m->since_us >= BP_MONITOR_HANG_US;
}

int bp_flash_allowed(uint8_t kernel_state, uint8_t torque_mask)
{
    switch (kernel_state) {
    case BP_KERNEL_STATE_UPDATE:
    case BP_KERNEL_STATE_PASSTHROUGH: /* every servo is off there too */
    case BP_KERNEL_STATE_LIMP:
    case BP_KERNEL_STATE_HOLD:
        return 1;
    case BP_KERNEL_STATE_BUS_SILENT:
    case BP_KERNEL_STATE_PROVISION_FAULT:
        return torque_mask == 0u;
    default: /* BOOT_PROBING, MIXED_TORQUE, MOVING, STOPPING, TELEOP, SETPOINT */
        return 0;
    }
}

int bp_flash_request(bp_flash_t *f, uint8_t kernel_state, uint8_t torque_mask)
{
    if (bp_flash_allowed(kernel_state, torque_mask)) {
        f->pending = 0;
        return 1;
    }
    f->pending = 1;
    return 0;
}

int bp_flash_poll(bp_flash_t *f, uint8_t kernel_state, uint8_t torque_mask)
{
    if (!f->pending || !bp_flash_allowed(kernel_state, torque_mask)) return 0;
    f->pending = 0;
    return 1;
}

void bp_flash_begin(bp_flash_t *f)
{
    f->epoch++;
}

void bp_flash_end(bp_flash_t *f)
{
    f->epoch++;
}
