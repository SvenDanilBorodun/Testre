/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The servo health of the kernel (spec B, B08; appendix protocol §3.3, §5.2 step 2; main spec §8.4).
 * One servo per cycle in turn: READ(62, 9) (voltage, temperature, status, current) and READ(40, 1)
 * (Torque_Enable: the brown-out check of §5.5 reads it). HEALTH every 10th cycle carries the last
 * reading of each servo and the counters since the previous HEALTH. health_warn (the PROPOSED
 * thresholds of arm_spec.py, the owner approves them at RG-H1/B2) and the status-bit events are
 * rate-limited per servo. Portable C11, <stdint.h> fixed-width types only, no allocation.
 */
#ifndef BP_HEALTH_H
#define BP_HEALTH_H

#include <stdint.h>

#include "bp_hal.h"
#include "generated/bp_arm_spec.h"
#include "generated/bp_msgs.h"

#define BP_HEALTH_EVERY 10u /* cycles between HEALTH messages */
#define BP_HEALTH_WARN_KINDS 3

typedef struct {
    uint8_t valid;
    uint8_t voltage_dv, temp_c, status, torque_enable;
    uint16_t current_raw;
    uint32_t read_cycle;
    int64_t current_high_since;               /* -1: below the threshold */
    int64_t warn_last_us[BP_HEALTH_WARN_KINDS]; /* the last health_warn per kind (-1: never) */
    int64_t status_event_us;                  /* the last status_bits event (-1: never) */
} bp_servo_health_t;

typedef struct {
    bp_servo_health_t s[BP_ARM_N_SERVOS];
    uint8_t next;            /* the servo the next round reads */
    uint16_t bus_corrupt, bus_missed, cycle_overruns, max_cycle_us; /* since the previous HEALTH */
    uint32_t rx_bad_prev;
} bp_health_book_t;

void bp_health_init(bp_health_book_t *h);

/* One round on the bus (bus task): the servo it read into *index, its Torque_Enable (-1: no reply
 * to READ(40)); the misses and corrupt replies are counted. *transactions += the bus transactions. */
int32_t bp_health_round(bp_health_book_t *h, const bp_hal_t *hal, uint32_t cycle, uint8_t *index,
                        uint32_t *transactions);

/* The health_warn kinds due for a servo after its round (bit k-1 = BP_HEALTH_WARN_KIND_k; value[k-1]
 * the reading), each at most once per HEALTH_WARN_EVENT_US. */
uint8_t bp_health_warnings(bp_health_book_t *h, uint8_t index, int64_t now_us, int32_t value[BP_HEALTH_WARN_KINDS]);

/* 1 when a reply's status byte is to be reported as EVENT status_bits now (at most once per 5 s). */
int bp_health_status_event(bp_health_book_t *h, uint8_t index, uint8_t status, int64_t now_us);

/* Count a cycle's bus outcome and its duration. */
void bp_health_count(bp_health_book_t *h, uint16_t missed, uint16_t corrupt, int64_t cycle_us, int overrun);

/* The HEALTH message (and the counters restarted). rx_bad = the link's dropped frames so far. */
void bp_health_message(bp_health_book_t *h, uint32_t cycle, uint32_t rx_bad, int64_t board_us, bp_msg_t *out);

#endif /* BP_HEALTH_H */
