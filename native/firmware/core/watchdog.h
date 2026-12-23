/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The kernel's watchdogs (spec B, B08; appendix protocol §5.5). Pure: the clock and the readings
 * are the caller's. Portable C11, <stdint.h> fixed-width types only.
 *
 * Read-fail latch (G11, the driver's _read_tick): a cycle with a servo missing after the retry
 * starts (or continues) a miss window; BUS_FAULT latches once it has lasted READ_FAIL_STOP (1.0 s)
 * by the board's clock; it is cleared only by a full read (after that cycle's STATE).
 *
 * Heartbeat (link) watchdog: `last_hb` = the board time of the last HEARTBEAT (boot time at boot;
 * only HEARTBEATs move it, never a HELLO). Expired at now − last_hb ≥ T_LINK. Motion starts only
 * with a HEARTBEAT of the current session younger than T_LINK (`link_stale` otherwise, FX-C5).
 * TELEOP stream watchdog: now − max(last accepted setpoint, mode entry) ≥ T_STREAM. Idle torque-off
 * (owner R5 as reworded by decision D1, FW-2): now − max(last_hb, the last successful ENERGISE) ≥
 * T_IDLE_TORQUE_OFF, with no once-per-silence flag: it fires whenever a servo is believed torqued past
 * that point, a servo energised behind the board's back after an earlier torque-off included. The
 * servos that still read torqued after it (`idle_failed`: §5.3's write and one repeat spent) are asked
 * again once per T_IDLE_RETRY (Q1), only they, for as long as that reference stands; a HEARTBEAT or a
 * successful ENERGISE moves the reference and ends the retries.
 *
 * The idle time goes on across a restart of the chip (D-20261223-idle-count-survives-restarts): a board that
 * restarts again and again must not hold an arm nobody talks to for ever. The bus task writes it with every
 * cycle into two words that a restart leaves alone (bp_hal_t.idle_keep): the milliseconds, and a check over
 * them. The time the restart itself takes is not counted. The arm must never fall EARLY, so what is read back
 * counts only when nothing speaks against it, and otherwise the time begins at zero, as at a power-on:
 *   - the reset is one those words outlive for certain (outlived); a power-on, which the RESET key and a
 *     port opened with DTR/RTS are too, and a brown-out are not, although the memory may well look untouched;
 *   - the check fits. A write cut between the two words, garbage and another firmware's words do not;
 *   - it lies in the range there is;
 *   - and it is never more than the time the board has had power, by a clock of its own: a start that broke off
 *     before its first cycle leaves the words of the life before, which end in a software reset like fresh ones.
 */
#ifndef BP_WATCHDOG_H
#define BP_WATCHDOG_H

#include <stdint.h>

#include "generated/bp_arm_spec.h"
#include "xcore.h"

#define BP_RF_NONE 0u
#define BP_RF_LATCH 1u /* latch BUS_FAULT in this cycle */
#define BP_RF_CLEAR 2u /* a full read under the latch: clear it after this cycle's STATE */

typedef struct {
    int64_t since_us; /* the first cycle of the current miss window (-1: none) */
} bp_read_fail_t;

void bp_read_fail_init(bp_read_fail_t *rf);

/* One cycle's verdict: missed_mask = the servos missing after the retry, latched = BUS_FAULT up. */
uint8_t bp_read_fail_update(bp_read_fail_t *rf, int64_t now_us, uint8_t missed_mask, uint8_t latched);

typedef struct {
    int64_t last_hb_us;
    uint8_t hb_this_session; /* a HEARTBEAT of the current session has arrived */
    int64_t stream_ref_us;   /* TELEOP: max(the last accepted setpoint, the mode entry) */
    int64_t t_link_us;
    int64_t t_stream_us;
    int64_t energised_us;    /* the last successful ENERGISE (boot time at boot) */
    uint8_t idle_failed;     /* the servos the idle torque-off could not drop yet (§5.3: tried twice) */
    int64_t idle_retry_us;   /* when they were last asked (the firing or the last retry) */
} bp_watch_t;

/* idle_us: how long the arm had had no host when the board started (bp_idle_kept; 0 = from now on). */
void bp_watch_init(bp_watch_t *w, int64_t boot_us, int64_t idle_us);

/* A HEARTBEAT of the current session at board time rx_us. */
void bp_watch_heartbeat(bp_watch_t *w, int64_t rx_us);

/* A new session (HELLO): the session's heartbeat is still to come; the clocks do not move. */
void bp_watch_session(bp_watch_t *w);

/* A successful ENERGISE at board time t_us: the idle torque-off counts from here unless a later
 * HEARTBEAT arrives (D1). */
void bp_watch_energised(bp_watch_t *w, int64_t t_us);

/* May motion start now (TRAJ, MODE TELEOP/SETPOINT)? */
int bp_watch_link_fresh(const bp_watch_t *w, int64_t now_us);

int bp_watch_link_expired(const bp_watch_t *w, int64_t now_us);
int bp_watch_stream_expired(const bp_watch_t *w, int64_t now_us);
/* The time since the later of the last HEARTBEAT and the last successful ENERGISE. */
int64_t bp_watch_idle_us(const bp_watch_t *w, int64_t now_us);
/* 300 s of it have passed. */
int bp_watch_idle_due(const bp_watch_t *w, int64_t now_us);

/* The idle torque-off was due and some servo refused it: are they to be asked again now (once per
 * T_IDLE_RETRY, Q1)? */
int bp_watch_idle_retry_due(const bp_watch_t *w, int64_t now_us);

/* Writes the idle time into the two words that outlive a restart (keep may be NULL); the bus task's alone. */
void bp_idle_keep(bp_word_t *keep, int64_t idle_us);

/* What they held when the board started, or 0 (see above). reset_reason, power_us: bp_boot_info_t's. */
int64_t bp_idle_kept(bp_word_t *keep, uint32_t reset_reason, int64_t power_us);

#endif /* BP_WATCHDOG_H */
