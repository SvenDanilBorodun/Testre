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

void bp_watch_init(bp_watch_t *w, int64_t boot_us, int64_t idle_us)
{
    w->last_hb_us = boot_us - idle_us;
    w->hb_this_session = 0;
    w->stream_ref_us = boot_us;
    w->t_link_us = BP_T_LINK_US;
    w->t_stream_us = BP_T_STREAM_US;
    w->energised_us = boot_us - idle_us;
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

static int64_t reference(const bp_watch_t *w)
{
    return w->energised_us > w->last_hb_us ? w->energised_us : w->last_hb_us;
}

int64_t bp_watch_idle_us(const bp_watch_t *w, int64_t now_us)
{
    return now_us - reference(w);
}

int bp_watch_idle_due(const bp_watch_t *w, int64_t now_us)
{
    return bp_watch_idle_us(w, now_us) >= BP_T_IDLE_TORQUE_OFF_US;
}

int bp_watch_idle_retry_due(const bp_watch_t *w, int64_t now_us)
{
    return w->idle_failed != 0u && bp_watch_idle_due(w, now_us) && now_us - w->idle_retry_us >= BP_T_IDLE_RETRY_US;
}

/* ── the idle time across a restart ──────────────────────────────────────── */
#define IDLE_MS_MAX ((int64_t)(BP_T_IDLE_TORQUE_OFF_US / 1000)) /* past it there is nothing left to count */

/* One-to-one, every bit of ms spread over the word; not 0 for 0, nor all ones for all ones. */
static uint32_t idle_check(uint32_t ms)
{
    return (ms ^ 0x1D1E7A3Bu) * 2654435761u ^ 0xB0A7D09Eu;
}

/* The resets that leave the two words and the clock beside them alone (ESP32 technical reference manual 5.9, §7.1:
 * a CPU or core reset does not reset the RTC), by their number in HELLO_ACK (ESP-IDF's esp_reset_reason_t). */
static int outlived(uint32_t reset_reason)
{
    switch (reset_reason) {
    case 3u: /* software: the bus monitor, a REBOOT */
    case 4u: /* panic */
    case 5u: /* the interrupt watchdog */
    case 6u: /* the task watchdog */
    case 7u: /* another watchdog; if it reset the RTC as well, power_us says so */
        return 1;
    default:
        return 0;
    }
}

void bp_idle_keep(bp_word_t *keep, int64_t idle_us)
{
    int64_t ms = idle_us / 1000;
    if (keep == NULL) return;
    if (ms < 0) ms = 0;
    if (ms > IDLE_MS_MAX) ms = IDLE_MS_MAX;
    atomic_store_explicit(&keep[0], (uint32_t)ms, memory_order_relaxed);
    atomic_store_explicit(&keep[1], idle_check((uint32_t)ms), memory_order_relaxed);
}

int64_t bp_idle_kept(bp_word_t *keep, uint32_t reset_reason, int64_t power_us)
{
    uint32_t ms, check;
    int64_t us;
    if (keep == NULL || !outlived(reset_reason)) return 0;
    ms = atomic_load_explicit(&keep[0], memory_order_relaxed);
    check = atomic_load_explicit(&keep[1], memory_order_relaxed);
    if (check != idle_check(ms) || ms > IDLE_MS_MAX) return 0;
    if (power_us < 0) return 0;
    us = (int64_t)ms * 1000;
    return us > power_us ? power_us : us;
}
