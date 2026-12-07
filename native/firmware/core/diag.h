/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * Diagnostics of the firmware core (spec B, B03; appendix protocol §3.7): the bus-timing run behind
 * DIAG_BUS_TIMING (bench B1) and the state ring behind DIAG_STATE_RING (every variant, FX-D4).
 * Portable C11, <stdint.h> fixed-width types only, no allocation.
 *
 * DIAG_BUS_TIMING shapes, one per cycle on the board's 10 ms tick:
 *   1 SYNC_READ(56, 6) of ids 1..6            2 SYNC_READ(56, 15) of ids 1..6
 *   3 READ(62, 9) + READ(40, 1) of one servo, (cycle mod 6) + 1 in turn (the health read)
 *   4 shape 1 + SYNC_WRITE(41, 1 byte per servo)   5 shape 2 + SYNC_WRITE(41, 1 byte per servo)
 * The SYNC_WRITE of shapes 4 and 5 writes each servo the Acceleration (register 41) it reported
 * when the run began; when any of the six cannot be read the run ends at once with n = 0 and
 * nothing written. No shape writes anything else (B03 acceptance 2).
 *
 * DIAG_RESULT: n cycles measured, each from the start of the first request to the end of its
 * last reply or write. hist = 32 bins of BP_DIAG_HIST_BIN_US (the last one open-ended); p50/p99
 * = the upper edge of the 10 µs bin holding that rank (the exact max when it lies past 20 ms);
 * max exact; missed = replies that did not come (busio.h: a SYNC_READ ends at the first wait
 * that ends with nothing); corrupt = replies that came but did not parse as the expected one;
 * t_first_byte_median_us[i] = the median, in 5 µs steps, of the time from the end of what
 * preceded servo i+1's reply to the moment its first byte was received (the servo's turnaround
 * plus one byte time plus the UART's own latency; a logic analyser gives the edges exactly);
 * 0xFFFF for a servo that never answered.
 */
#ifndef BP_DIAG_H
#define BP_DIAG_H

#include <stdint.h>

#include "bp_hal.h"
#include "generated/bp_arm_spec.h"
#include "generated/bp_msgs.h"

#define BP_TICK_US 10000u /* the board's cycle (D-B5: 100 Hz) */

/* DIAG_BUS_TIMING limits: a period is a whole number of ticks. */
#define BP_DIAG_MIN_PERIOD_US 10000u
#define BP_DIAG_MAX_PERIOD_US 1000000u

/* The appendix asks for 32 bins of 50 µs, i.e. 0 .. 1.6 ms, but its own bus arithmetic puts every
 * shape at 1.0 .. 5.0 ms (main spec §12 P6): 50 µs bins would put nearly every cycle into the last
 * bin. 250 µs bins cover 0 .. 8 ms; p50/p99/max carry the exact figures B1's bars are written in. */
#define BP_DIAG_HIST_BINS 32u
#define BP_DIAG_HIST_BIN_US 250u
#define BP_DIAG_FINE_BIN_US 10u
#define BP_DIAG_FINE_BINS 2000u /* 0 .. 20 ms; a longer cycle counts in the last bin */
#define BP_DIAG_TURN_BIN_US 5u
#define BP_DIAG_TURN_BINS 256u
#define BP_DIAG_NO_SAMPLE 0xFFFFu

typedef struct {
    uint32_t cmd_id;
    uint8_t shape;
    uint16_t cycles;
    uint32_t period_ticks;
    uint32_t ticks;
    uint16_t done;
    uint8_t accel[BP_ARM_N_SERVOS];
    uint32_t missed;
    uint32_t corrupt;
    uint32_t max_us;
    uint16_t hist[BP_DIAG_HIST_BINS];
    uint16_t fine[BP_DIAG_FINE_BINS];
    uint16_t turn[BP_ARM_N_SERVOS][BP_DIAG_TURN_BINS];
} bp_diag_run_t;

/* BP_RESULT_OK, or the refusal (out_of_window) of a request's parameters. */
uint16_t bp_diag_check(const bp_diag_bus_timing_t *req);

/* Starts a run (bus task): for shapes 4 and 5 it reads register 41 of every servo first.
 * Returns 1 when the run already ended (a read failed: *result holds n = 0), else 0. */
int bp_diag_begin(bp_diag_run_t *run, const bp_hal_t *hal, const bp_diag_bus_timing_t *req,
                  bp_diag_result_t *result);

/* One board tick of a running run: measures a cycle when one is due. Returns 1 when the run has
 * finished (*result filled), else 0. */
int bp_diag_tick(bp_diag_run_t *run, const bp_hal_t *hal, bp_diag_result_t *result);

/* ── the state ring (appendix protocol §3.7) ─────────────────────────────── */
#define BP_RING_ITEMS 1000u /* 10 s of 100 Hz snapshots */

typedef struct {
    int64_t board_us;
    int16_t pos[BP_ARM_N_SERVOS];
    int16_t goal[BP_ARM_N_SERVOS];
    uint16_t latch_mask;
    uint8_t kernel_state;
    uint8_t mode;
    uint8_t torque_mask;
} bp_ring_snapshot_t;

typedef struct {
    bp_ring_snapshot_t items[BP_RING_ITEMS];
    uint32_t appended; /* snapshots ever appended; the newest has index (appended - 1) mod 65536 */
} bp_state_ring_t;

/* The bus task appends one snapshot per cycle (the kernel's, B08); nothing else writes the ring. */
void bp_ring_append(bp_state_ring_t *ring, const bp_ring_snapshot_t *snapshot);

/* DIAG_STATE_RING(from_index, count): how many snapshots answer it (<= count), and *first the
 * sequence number of the first. The wire index is the sequence number mod 65536. A from_index
 * older than the ring starts at the oldest snapshot held (a returning host asking from 0 gets the
 * oldest data there is); one up to BP_RING_ITEMS ahead of the newest gets nothing (a host polling
 * for what is new). */
uint16_t bp_ring_range(const bp_state_ring_t *ring, uint16_t from_index, uint16_t count, uint32_t *first);

/* The snapshot with sequence number seq, which bp_ring_range named. */
const bp_ring_snapshot_t *bp_ring_at(const bp_state_ring_t *ring, uint32_t seq);

#endif /* BP_DIAG_H */
