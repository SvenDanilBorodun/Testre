/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The kernel's watchdogs; see watchdog.h. */
#include "watchdog.h"

#include <stddef.h>

/* Mutants of appendix protocol §6.4 exist only in the host mutant tests (-DBP_MUTANT=<n> with
 * -DBP_HOST_BUILD); a firmware build that defines BP_MUTANT does not compile. Here: mutant 11. */
#if defined(BP_MUTANT) && !defined(BP_HOST_BUILD)
#error "BP_MUTANT is for the host mutant tests only"
#endif
#if defined(BP_MUTANT)
#define BP_MUTANT_IS(n) (BP_MUTANT == (n))
#else
#define BP_MUTANT_IS(n) 0
#endif

#if BP_MUTANT_IS(11)
#define READ_FAIL_US 990000 /* mutant 11: the read-fail latch at 0.99 s */
#else
#define READ_FAIL_US BP_READ_FAIL_STOP_US
#endif

void bp_read_fail_init(bp_read_fail_t *rf)
{
    rf->since_us = -1;
}

uint8_t bp_read_fail_update(bp_read_fail_t *rf, int64_t now_us, uint8_t missed_mask, uint8_t latched)
{
    if (missed_mask == 0u) {
        rf->since_us = -1;
        return latched ? BP_RF_CLEAR : BP_RF_NONE;
    }
    if (rf->since_us < 0) rf->since_us = now_us;
    if (!latched && now_us - rf->since_us >= READ_FAIL_US) return BP_RF_LATCH;
    return BP_RF_NONE;
}

void bp_watch_init(bp_watch_t *w, int64_t boot_us)
{
    w->last_hb_us = boot_us;
    w->hb_this_session = 0;
    w->stream_ref_us = boot_us;
    w->t_link_us = BP_T_LINK_US;
    w->t_stream_us = BP_T_STREAM_US;
    w->energised_us = boot_us;
    w->idle_failed = 0;
    w->idle_retry_us = boot_us;
}

void bp_watch_heartbeat(bp_watch_t *w, int64_t rx_us)
{
    if (rx_us > w->last_hb_us) w->last_hb_us = rx_us;
    w->hb_this_session = 1;
    w->idle_failed = 0; /* a new reference: no more retries; the next silence fires in full again */
}

void bp_watch_session(bp_watch_t *w)
{
    w->hb_this_session = 0;
}

void bp_watch_energised(bp_watch_t *w, int64_t t_us)
{
    if (t_us > w->energised_us) w->energised_us = t_us;
    w->idle_failed = 0;
}

int bp_watch_link_fresh(const bp_watch_t *w, int64_t now_us)
{
    return w->hb_this_session && now_us - w->last_hb_us < w->t_link_us;
}

int bp_watch_link_expired(const bp_watch_t *w, int64_t now_us)
{
    return now_us - w->last_hb_us >= w->t_link_us;
}

int bp_watch_stream_expired(const bp_watch_t *w, int64_t now_us)
{
    return now_us - w->stream_ref_us >= w->t_stream_us;
}

int64_t bp_watch_reference(const bp_watch_t *w)
{
    return w->energised_us > w->last_hb_us ? w->energised_us : w->last_hb_us;
}

int bp_watch_idle_due(const bp_watch_t *w, int64_t now_us)
{
    return now_us - bp_watch_reference(w) >= BP_T_IDLE_TORQUE_OFF_US;
}

int bp_watch_idle_retry_due(const bp_watch_t *w, int64_t now_us)
{
    return w->idle_failed != 0u && bp_watch_idle_due(w, now_us) && now_us - w->idle_retry_us >= BP_T_IDLE_RETRY_US;
}

/* ── the idle time across a restart ──────────────────────────────────────── */
#define UNIT 1024u /* ticks in one of the kept word's: 7 ms at 150 kHz */
/* A tick of 4 to 16 µs: the oscillator is made for 150 kHz (6.7 µs). Anything else was not measured. */
#define TICK_Q19_MIN (4u << 19)
#define TICK_Q19_MAX (16u << 19)

/* One-to-one, every bit of the word spread over the check; not 0 for 0, nor all ones for all ones. Its constants
 * stand for what the word means: another meaning, another pair. */
static uint32_t idle_check(uint32_t word)
{
    return (word ^ 0x5EC0A3D1u) * 2654435761u ^ 0x3C97B24Fu;
}

void bp_idle_keep(bp_word_t *keep, uint64_t rtc_ticks)
{
    uint64_t moment = (rtc_ticks + UNIT - 1u) / UNIT;
    atomic_store_explicit(&keep[0], (uint32_t)moment, memory_order_relaxed);
    atomic_store_explicit(&keep[1], idle_check((uint32_t)moment) ^ (moment > UINT32_MAX), memory_order_relaxed);
}

int64_t bp_idle_since(bp_word_t *keep, uint64_t rtc_ticks, uint32_t rtc_tick_q19)
{
    uint64_t now = rtc_ticks / UNIT, us;
    uint32_t moment, check;
    if (rtc_tick_q19 < TICK_Q19_MIN || rtc_tick_q19 > TICK_Q19_MAX) return -1;
    moment = atomic_load_explicit(&keep[0], memory_order_relaxed);
    check = atomic_load_explicit(&keep[1], memory_order_relaxed);
    if (check != idle_check(moment) || now < moment) return -1;
    us = ((now - moment) * rtc_tick_q19 >> 9) * BP_IDLE_RTC_PCT / 100u; /* 2^19 less the unit's 2^10 */
    return us > BP_T_IDLE_TORQUE_OFF_US ? BP_T_IDLE_TORQUE_OFF_US : (int64_t)us;
}
