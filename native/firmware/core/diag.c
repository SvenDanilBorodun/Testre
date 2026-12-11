/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The bus-timing run and the state ring; see diag.h. */
#include "diag.h"

#include <string.h>

#include "busio.h"
#include "generated/bp_codes.h"
#include "probe.h"

static const uint8_t k_ids[BP_ARM_N_SERVOS] = BP_ARM_SERVO_IDS_INIT;

uint16_t bp_diag_check(const bp_diag_bus_timing_t *req)
{
    if (req->shape < BP_DIAG_SHAPE_SR56X6 || req->shape > BP_DIAG_SHAPE_SR15_SW) return BP_CODE_OUT_OF_WINDOW;
    if (req->cycles == 0u) return BP_CODE_OUT_OF_WINDOW;
    if (req->period_us < BP_DIAG_MIN_PERIOD_US || req->period_us > BP_DIAG_MAX_PERIOD_US ||
        req->period_us % BP_TICK_US != 0u)
        return BP_CODE_OUT_OF_WINDOW;
    return BP_RESULT_OK;
}

static void finish(const bp_diag_run_t *run, bp_diag_result_t *result)
{
    uint32_t rank50 = ((uint32_t)run->done * 50u + 99u) / 100u;
    uint32_t rank99 = ((uint32_t)run->done * 99u + 99u) / 100u;
    uint32_t seen = 0;
    size_t b, s;
    int got50 = 0, got99 = 0;
    memset(result, 0, sizeof *result);
    result->cmd_id = run->cmd_id;
    result->shape = run->shape;
    result->n = run->done;
    memcpy(result->hist, run->hist, sizeof result->hist);
    result->max_us = run->max_us;
    result->missed = run->missed;
    result->corrupt = run->corrupt;
    for (b = 0; b < BP_DIAG_FINE_BINS && run->done > 0u; b++) {
        uint32_t edge = b + 1u == BP_DIAG_FINE_BINS ? run->max_us : (uint32_t)(b + 1u) * BP_DIAG_FINE_BIN_US;
        seen += run->fine[b];
        if (!got50 && seen >= rank50) {
            result->p50_us = edge;
            got50 = 1;
        }
        if (!got99 && seen >= rank99) {
            result->p99_us = edge;
            got99 = 1;
        }
    }
    for (s = 0; s < BP_ARM_N_SERVOS; s++) {
        uint32_t total = 0, half, acc = 0;
        result->t_first_byte_median_us[s] = BP_DIAG_NO_SAMPLE;
        for (b = 0; b < BP_DIAG_TURN_BINS; b++) total += run->turn[s][b];
        if (total == 0u) continue;
        half = (total + 1u) / 2u;
        for (b = 0; b < BP_DIAG_TURN_BINS; b++) {
            acc += run->turn[s][b];
            if (acc >= half) {
                result->t_first_byte_median_us[s] = (uint16_t)(b * BP_DIAG_TURN_BIN_US);
                break;
            }
        }
    }
}

int bp_diag_begin(bp_diag_run_t *run, const bp_hal_t *hal, const bp_diag_bus_timing_t *req,
                  bp_diag_result_t *result)
{
    size_t k;
    memset(run, 0, sizeof *run);
    run->cmd_id = req->cmd_id;
    run->shape = req->shape;
    run->cycles = req->cycles;
    run->period_ticks = req->period_us / BP_TICK_US;
    if (req->shape == BP_DIAG_SHAPE_SR_SW || req->shape == BP_DIAG_SHAPE_SR15_SW) {
        for (k = 0; k < BP_ARM_N_SERVOS; k++) {
            bp_bus_reply_t reply;
            if (bp_bus_read(hal, k_ids[k], BP_REG_ACCELERATION, 1, BP_PROBE_TIMEOUT_US, &reply) == 0)
                run->accel[k] = reply.data[0];
            else
                run->missed++;
        }
        if (run->missed > 0u) {
            finish(run, result);
            return 1;
        }
    }
    return 0;
}

static void count_reply(bp_diag_run_t *run, const bp_bus_reply_t *reply)
{
    size_t s;
    if (reply->outcome == BP_BUS_REPLY_CORRUPT) {
        run->corrupt++;
        return;
    }
    if (reply->outcome != BP_BUS_REPLY_OK) {
        run->missed++;
        return;
    }
    for (s = 0; s < BP_ARM_N_SERVOS; s++) {
        if (k_ids[s] == reply->id && reply->first_byte_us >= reply->start_us) {
            int64_t bin = (reply->first_byte_us - reply->start_us) / (int64_t)BP_DIAG_TURN_BIN_US;
            if (bin >= (int64_t)BP_DIAG_TURN_BINS) bin = BP_DIAG_TURN_BINS - 1u;
            if (run->turn[s][bin] < 0xFFFFu) run->turn[s][bin]++;
        }
    }
}

static void sync_read_cycle(bp_diag_run_t *run, const bp_hal_t *hal, uint8_t len)
{
    bp_bus_reply_t replies[BP_ARM_N_SERVOS];
    size_t k;
    (void)bp_bus_sync_read(hal, BP_REG_PRESENT_POSITION, len, k_ids, BP_ARM_N_SERVOS, replies);
    for (k = 0; k < BP_ARM_N_SERVOS; k++) count_reply(run, &replies[k]);
}

static void measure_cycle(bp_diag_run_t *run, const bp_hal_t *hal)
{
    int64_t t0 = hal->now_us(hal->ctx);
    int64_t span;
    uint32_t us;
    switch (run->shape) {
    case BP_DIAG_SHAPE_SR56X6:
        sync_read_cycle(run, hal, 6);
        break;
    case BP_DIAG_SHAPE_SR56X15:
        sync_read_cycle(run, hal, 15);
        break;
    case BP_DIAG_SHAPE_HEALTH_ONE: {
        bp_bus_reply_t reply;
        uint8_t id = k_ids[run->done % BP_ARM_N_SERVOS];
        (void)bp_bus_read(hal, id, BP_REG_PRESENT_VOLTAGE, 9, BP_BUS_REPLY_WINDOW_US(9), &reply);
        count_reply(run, &reply);
        (void)bp_bus_read(hal, id, BP_REG_TORQUE_ENABLE, 1, BP_BUS_REPLY_WINDOW_US(1), &reply);
        count_reply(run, &reply);
        break;
    }
    case BP_DIAG_SHAPE_SR_SW:
    case BP_DIAG_SHAPE_SR15_SW:
        sync_read_cycle(run, hal, run->shape == BP_DIAG_SHAPE_SR_SW ? 6 : 15);
        /* Register 41 alone, the value each servo reported: the register-40 rule still judges it. */
        (void)bp_bus_sync_write(hal, BP_REG_ACCELERATION, 1, k_ids, run->accel, BP_ARM_N_SERVOS);
        break;
    default:
        return;
    }
    span = hal->now_us(hal->ctx) - t0;
    us = span < 0 ? 0u : (span > 0x7FFFFFFF ? 0x7FFFFFFFu : (uint32_t)span);
    if (us > run->max_us) run->max_us = us;
    run->hist[us / BP_DIAG_HIST_BIN_US < BP_DIAG_HIST_BINS ? us / BP_DIAG_HIST_BIN_US : BP_DIAG_HIST_BINS - 1u]++;
    run->fine[us / BP_DIAG_FINE_BIN_US < BP_DIAG_FINE_BINS ? us / BP_DIAG_FINE_BIN_US : BP_DIAG_FINE_BINS - 1u]++;
    run->done++;
}

int bp_diag_tick(bp_diag_run_t *run, const bp_hal_t *hal, bp_diag_result_t *result)
{
    if (run->done < run->cycles && run->ticks % run->period_ticks == 0u) measure_cycle(run, hal);
    run->ticks++;
    if (run->done < run->cycles) return 0;
    finish(run, result);
    return 1;
}

/* ── the state ring ──────────────────────────────────────────────────────── */
void bp_ring_append(bp_state_ring_t *ring, const bp_ring_snapshot_t *snapshot)
{
    ring->items[ring->appended % BP_RING_ITEMS] = *snapshot;
    ring->appended++;
}

uint16_t bp_ring_range(const bp_state_ring_t *ring, uint16_t from_index, uint16_t count, uint32_t *first)
{
    uint32_t held, newest, back, start, avail;
    *first = 0;
    if (ring->appended == 0u || count == 0u) return 0;
    held = ring->appended < BP_RING_ITEMS ? ring->appended : BP_RING_ITEMS;
    newest = ring->appended - 1u;
    back = (uint16_t)((uint16_t)newest - from_index); /* how far from_index lies behind the newest, mod 65536 */
    if (back < held) start = newest - back;
    else if (back > 0xFFFFu - BP_RING_ITEMS) return 0; /* ahead of the newest: nothing yet */
    else start = ring->appended - held;                /* older than the ring: the oldest held */
    avail = ring->appended - start;
    *first = start;
    return (uint16_t)(avail < count ? avail : count);
}

const bp_ring_snapshot_t *bp_ring_at(const bp_state_ring_t *ring, uint32_t seq)
{
    return &ring->items[seq % BP_RING_ITEMS];
}
