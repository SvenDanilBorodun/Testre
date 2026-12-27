/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The servo health; see health.h. */
#include "health.h"

#include <string.h>

#include "busio.h"
#include "fbus.h"

static const uint8_t k_ids[BP_ARM_N_SERVOS] = BP_ARM_SERVO_IDS_INIT;

#define HEALTH_FIRST BP_REG_PRESENT_VOLTAGE /* 62 */
#define HEALTH_LEN 9u                       /* 62 … 70 */

void bp_health_init(bp_health_book_t *h)
{
    size_t k, w;
    memset(h, 0, sizeof *h);
    for (k = 0; k < BP_ARM_N_SERVOS; k++) {
        h->s[k].current_high_since = -1;
        h->s[k].status_event_us = -1;
        for (w = 0; w < BP_HEALTH_WARN_KINDS; w++) h->s[k].warn_last_us[w] = -1;
    }
}

static void count_reply(bp_health_book_t *h, const bp_bus_reply_t *r)
{
    if (r->outcome == BP_BUS_REPLY_MISSING && h->bus_missed < UINT16_MAX) h->bus_missed++;
    if (r->outcome == BP_BUS_REPLY_CORRUPT && h->bus_corrupt < UINT16_MAX) h->bus_corrupt++;
}

int32_t bp_health_round(bp_health_book_t *h, const bp_hal_t *hal, uint32_t cycle, uint8_t *index)
{
    bp_bus_reply_t r;
    uint8_t i = h->next;
    int32_t torque = -1;
    bp_servo_health_t *s = &h->s[i];
    int whole = 0;
    h->next = (uint8_t)((i + 1u) % BP_ARM_N_SERVOS);
    *index = i;
    if (bp_bus_read(hal, k_ids[i], HEALTH_FIRST, HEALTH_LEN, BP_BUS_REPLY_WINDOW_US(HEALTH_LEN), &r) == 0) {
        s->valid = 1;
        s->voltage_dv = r.data[0];                                   /* 62 */
        s->temp_c = r.data[1];                                       /* 63 */
        s->status = r.data[BP_REG_STATUS - HEALTH_FIRST];            /* 65 */
        s->current_raw = (uint16_t)bp_fbus_decode_sm(bp_fbus_get_le16(&r.data[BP_REG_PRESENT_CURRENT - HEALTH_FIRST]),
                                                     BP_SIGN_BIT_POSITION);
        whole = 1;
    } else {
        count_reply(h, &r);
    }
    if (bp_bus_read(hal, k_ids[i], BP_REG_TORQUE_ENABLE, 1, BP_BUS_REPLY_WINDOW_US(1), &r) == 0) {
        torque = r.data[0];
        s->torque_enable = r.data[0];
        if (whole) s->read_cycle = cycle; /* the age is both reads' */
    } else {
        count_reply(h, &r);
    }
    return torque;
}

static int due(int64_t last, int64_t now_us, int64_t every)
{
    return last < 0 || now_us - last >= every;
}

uint8_t bp_health_warnings(bp_health_book_t *h, uint8_t index, int64_t now_us, int32_t value[BP_HEALTH_WARN_KINDS])
{
    bp_servo_health_t *s = &h->s[index];
    uint8_t out = 0;
    if (!s->valid) return 0;
    if (s->current_raw >= BP_HEALTH_WARN_CURRENT_RAW) {
        if (s->current_high_since < 0) s->current_high_since = now_us;
    } else {
        s->current_high_since = -1;
    }
    if (s->temp_c >= BP_HEALTH_WARN_TEMP_C && due(s->warn_last_us[0], now_us, BP_HEALTH_WARN_EVENT_US)) {
        s->warn_last_us[0] = now_us;
        value[0] = s->temp_c;
        out |= 1u;
    }
    if (s->current_high_since >= 0 && now_us - s->current_high_since >= BP_HEALTH_WARN_CURRENT_US &&
        due(s->warn_last_us[1], now_us, BP_HEALTH_WARN_EVENT_US)) {
        s->warn_last_us[1] = now_us;
        value[1] = s->current_raw;
        out |= 2u;
    }
    if (s->voltage_dv < BP_HEALTH_WARN_VOLTAGE_DV && due(s->warn_last_us[2], now_us, BP_HEALTH_WARN_EVENT_US)) {
        s->warn_last_us[2] = now_us;
        value[2] = s->voltage_dv;
        out |= 4u;
    }
    return out;
}

int bp_health_status_event(bp_health_book_t *h, uint8_t index, uint8_t status, int64_t now_us)
{
    bp_servo_health_t *s = &h->s[index];
    if (status == 0u || !due(s->status_event_us, now_us, BP_STATUS_BITS_EVENT_US)) return 0;
    s->status_event_us = now_us;
    return 1;
}

void bp_health_count(bp_health_book_t *h, uint16_t missed, uint16_t corrupt, int64_t cycle_us, int overrun)
{
    uint32_t m = (uint32_t)h->bus_missed + missed, c = (uint32_t)h->bus_corrupt + corrupt;
    h->bus_missed = (uint16_t)(m > UINT16_MAX ? UINT16_MAX : m);
    h->bus_corrupt = (uint16_t)(c > UINT16_MAX ? UINT16_MAX : c);
    if (overrun && h->cycle_overruns < UINT16_MAX) h->cycle_overruns++;
    if (cycle_us > h->max_cycle_us) h->max_cycle_us = (uint16_t)(cycle_us > UINT16_MAX ? UINT16_MAX : cycle_us);
}

void bp_health_message(bp_health_book_t *h, uint32_t cycle, uint32_t rx_bad, int64_t board_us, bp_msg_t *out)
{
    size_t k;
    uint32_t bad = rx_bad - h->rx_bad_prev;
    memset(out, 0, sizeof *out);
    out->type = BP_TYPE_HEALTH;
    out->u.health.board_us = (uint64_t)board_us;
    for (k = 0; k < BP_ARM_N_SERVOS; k++) {
        const bp_servo_health_t *s = &h->s[k];
        bp_health_servos_t *o = &out->u.health.servos[k];
        uint32_t age = s->valid ? cycle - s->read_cycle : UINT16_MAX;
        o->voltage_dv = s->voltage_dv;
        o->temp_c = s->temp_c;
        o->current_raw = s->current_raw;
        o->status = s->status;
        o->torque_enable = s->torque_enable;
        o->age_cycles = (uint16_t)(age > UINT16_MAX ? UINT16_MAX : age);
    }
    out->u.health.rx_bad_frames = (uint16_t)(bad > UINT16_MAX ? UINT16_MAX : bad);
    out->u.health.bus_corrupt = h->bus_corrupt;
    out->u.health.bus_missed = h->bus_missed;
    out->u.health.cycle_overruns = h->cycle_overruns;
    out->u.health.max_cycle_us = h->max_cycle_us;
    h->rx_bad_prev = rx_bad;
    h->bus_corrupt = h->bus_missed = h->cycle_overruns = h->max_cycle_us = 0;
}
