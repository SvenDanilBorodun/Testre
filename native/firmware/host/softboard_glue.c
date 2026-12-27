/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The board core with the kernel attached, behind flat entry points (spec B, B08): what
 * libbpkernel exports to the soft board (native/devboard/edubotics_devboard/softboard.py, ctypes)
 * and what the trace replay runner (trace_replay.c) drives. Host only: it allocates, and its HAL
 * is the caller's function pointers. One thread plays both tasks in turn: the link task's loop runs
 * after every arrival and every bus tick, unless the caller holds it up (bp_sb_link_hold).
 */
#include <stdlib.h>
#include <string.h>

#include "board.h"
#include "guards.h"
#include "kernel.h"
#include "softboard_glue.h"

struct bp_sb {
    bp_board_t board;
    bp_kernel_t kernel;
    bp_hal_t hal;
    bp_kernel_io_t io;
    bp_sb_now_fn now;
    bp_sb_link_fn link_write;
    bp_sb_write_fn bus_send;
    bp_sb_recv_fn bus_recv;
    bp_sb_io0_fn io0;
    bp_sb_ticks_fn ticks;
    int attached;
    int link_held;
    bp_word_t progress; /* the HAL's bus progress counter (core/busio.c; FW-3) */
    int failed;         /* the image on trial failed its self-test */
    int updates;
    bp_sb_update_t up;
    bp_update_hal_t update;
};

static int64_t hal_now(void *ctx)
{
    bp_sb_t *sb = ctx;
    return sb->now();
}

static int hal_link_write(void *ctx, const uint8_t *data, size_t n)
{
    bp_sb_t *sb = ctx;
    return sb->link_write(data, n);
}

static void hal_bus_send(void *ctx, const uint8_t *data, size_t n)
{
    bp_sb_t *sb = ctx;
    sb->bus_send(data, n);
}

static size_t hal_bus_recv(void *ctx, uint8_t *buf, size_t n, int64_t deadline_us, int64_t *first_byte_us)
{
    bp_sb_t *sb = ctx;
    int64_t first = -1;
    size_t got = sb->bus_recv(buf, n, deadline_us, &first);
    if (got > 0 && first_byte_us != NULL) *first_byte_us = first;
    return got;
}

static uint64_t hal_rtc_ticks(void *ctx)
{
    bp_sb_t *sb = ctx;
    return sb->ticks();
}

static int io_io0(void *ctx)
{
    bp_sb_t *sb = ctx;
    return sb->io0 ? sb->io0() : 0;
}

/* ── the update HAL ── */
static int up_save(void *ctx, const bp_record_t *r) { return ((bp_sb_t *)ctx)->up.save((const uint8_t *)r, sizeof *r); }
static int up_keep(void *ctx) { return ((bp_sb_t *)ctx)->up.keep(); }
static int up_begin(void *ctx) { return ((bp_sb_t *)ctx)->up.begin(); }
static int up_write(void *ctx, const uint8_t *data, size_t n) { return ((bp_sb_t *)ctx)->up.write(data, n); }
static int up_digest(void *ctx, uint8_t sha256[32]) { return ((bp_sb_t *)ctx)->up.digest(sha256); }
static int up_finish(void *ctx) { return ((bp_sb_t *)ctx)->up.finish(); }
static void up_abort(void *ctx) { ((bp_sb_t *)ctx)->up.abort(); }
static void up_wipe(void *ctx) { ((bp_sb_t *)ctx)->up.wipe(); }
static int up_select(void *ctx) { return ((bp_sb_t *)ctx)->up.select(); }
static int up_confirm(void *ctx) { return ((bp_sb_t *)ctx)->up.confirm(); }
static void up_random(void *ctx, uint8_t *out, size_t n) { ((bp_sb_t *)ctx)->up.random(out, n); }
static int up_signed(void *ctx, const uint8_t *message, size_t n, const uint8_t signature[64])
{
    return ((bp_sb_t *)ctx)->up.authority_signed(message, n, signature);
}

void bp_sb_set_update(bp_sb_t *sb, const bp_sb_update_t *update)
{
    sb->updates = update != NULL;
    if (update) sb->up = *update;
}

int bp_sb_restart(bp_sb_t *sb)
{
    return sb->failed || bp_board_link_restart(&sb->board);
}

bp_sb_t *bp_sb_new(void)
{
    return calloc(1, sizeof(bp_sb_t));
}

void bp_sb_free(bp_sb_t *sb)
{
    free(sb);
}

void bp_sb_init(bp_sb_t *sb, bp_sb_now_fn now, bp_sb_link_fn link_write, bp_sb_write_fn bus_send,
                bp_sb_recv_fn bus_recv, bp_sb_io0_fn io0, uint32_t boot_id, uint32_t boot_count, uint32_t reset_reason,
                int attach, uint32_t *idle_keep, bp_sb_ticks_fn rtc_ticks, uint32_t rtc_tick_q19)
{
    static const bp_update_hal_t update = {
        .save = up_save, .keep = up_keep, .begin = up_begin, .write = up_write, .digest = up_digest, .finish = up_finish, .abort = up_abort,
        .wipe = up_wipe, .select = up_select, .confirm = up_confirm, .random = up_random, .authority_signed = up_signed};
    bp_boot_info_t info;
    bp_sb_update_t up = sb->up;
    int updates = sb->updates;
    memset(sb, 0, sizeof *sb);
    sb->up = up;
    sb->updates = updates;
    sb->now = now;
    sb->link_write = link_write;
    sb->bus_send = bus_send;
    sb->bus_recv = bus_recv;
    sb->io0 = io0;
    sb->hal.ctx = sb;
    sb->hal.now_us = hal_now;
    sb->hal.link_write = hal_link_write;
    sb->hal.bus_send = hal_bus_send;
    sb->hal.bus_recv = hal_bus_recv;
    sb->hal.progress = &sb->progress;
    sb->hal.idle_keep = (bp_word_t *)idle_keep;
    sb->hal.rtc_ticks = hal_rtc_ticks;
    sb->ticks = rtc_ticks;
    sb->io.ctx = sb;
    sb->io.io0_low = io_io0;
    memset(&info, 0, sizeof info);
    info.boot_id = boot_id;
    info.boot_count = boot_count;
    info.build_number = 1;
    info.chip_rev = 301;
    info.reset_reason = (uint8_t)reset_reason;
    info.rtc_tick_q19 = rtc_tick_q19;
    info.mac[0] = 0x02;
    info.mac[5] = 0x01;
    memcpy(info.fw_version, "b1-host", 7);
    info.git_sha[19] = 0x01;
    if (sb->updates) {
        sb->update = update;
        sb->update.slot_size = up.slot_size;
        sb->hal.update = &sb->update;
        info.build_number = up.build_number;
        memcpy(&info.record, up.record, sizeof info.record);
        sb->failed = !bp_dfu_start(&info, sb->hal.update, sb, up.trial, up.other_aborted);
    }
    bp_board_init(&sb->board, &sb->hal, &info);
    sb->attached = attach != 0;
    if (sb->attached) bp_kernel_attach(&sb->kernel, &sb->board, &sb->io);
}

/* Every chip is made with a number of its own: 02:00:00:00:00:01 here, and another one for another board. */
void bp_sb_chip(bp_sb_t *sb, uint32_t last)
{
    sb->board.info.mac[5] = (uint8_t)last;
}

/* The link task's loop, as hal_link.c runs it: what the bus task has made goes out first. */
void bp_sb_link_rx(bp_sb_t *sb, const uint8_t *data, size_t n)
{
    bp_board_link_pump(&sb->board);
    bp_board_link_rx(&sb->board, data, n);
    bp_board_link_pump(&sb->board);
}

void bp_sb_bus_tick(bp_sb_t *sb)
{
    bp_board_bus_tick(&sb->board);
    if (!sb->link_held) bp_board_link_pump(&sb->board);
}

void bp_sb_link_hold(bp_sb_t *sb, int held)
{
    sb->link_held = held;
}

void bp_sb_view(bp_sb_t *sb, int32_t out[BP_SB_VIEW_WORDS])
{
    bp_kernel_view_t v;
    int k;
    memset(out, 0, sizeof(int32_t) * BP_SB_VIEW_WORDS);
    if (!sb->attached) return;
    bp_kernel_view(&sb->kernel, &v);
    out[0] = v.initialised;
    out[1] = v.state;
    out[2] = v.mode;
    out[3] = v.torque_mask;
    out[4] = v.torque_read_mask;
    out[5] = v.latch;
    out[6] = v.key_down;
    out[7] = (int32_t)v.cycle;
    out[8] = (int32_t)v.bus_progress;
    out[9] = (int32_t)v.flash_epoch;
    out[10] = (int32_t)v.queued;
    for (k = 0; k < BP_ARM_N_SERVOS; k++) out[11 + k] = v.goal[k];
    out[17] = (int32_t)v.stops;
}

int bp_sb_flash_request(bp_sb_t *sb)
{
    return bp_board_flash_request(&sb->board);
}

int bp_sb_flash_poll(bp_sb_t *sb)
{
    return bp_board_flash_poll(&sb->board);
}

void bp_sb_flash_begin(bp_sb_t *sb)
{
    bp_board_flash_begin(&sb->board);
}

void bp_sb_flash_end(bp_sb_t *sb)
{
    bp_board_flash_end(&sb->board);
}

/* The monitor: the pure rule, flat, and the link task's own sample of this board. */
bp_monitor_t *bp_sb_monitor_new(void)
{
    bp_monitor_t *m = calloc(1, sizeof *m);
    if (m) bp_monitor_init(m);
    return m;
}

void bp_sb_monitor_free(bp_monitor_t *m)
{
    free(m);
}

int bp_sb_monitor(bp_sb_t *sb, bp_monitor_t *m)
{
    return bp_board_link_monitor(&sb->board, m);
}

int bp_sb_monitor_sample(bp_monitor_t *m, uint32_t bus_progress, uint32_t flash_epoch, int64_t before_us,
                         int64_t after_us, uint32_t kernel_state)
{
    return bp_monitor_should_restart(m, bus_progress, flash_epoch, before_us, after_us, (uint8_t)kernel_state);
}


/* The executor's MOVING path alone (B08 acceptance 7): a JUMP of n points (ticks n×6, t_us n) applied
 * at board time 0, then one cycle at each of the m sample times — bp_exec_cycle, then the command clamp
 * write_goals applies — into out (m×6). Returns the JUMP's result code. */
int bp_sb_exec_jump(const int32_t *ticks, const int64_t *t_us, int n, const int64_t *sample_us, int m,
                    int32_t *out)
{
    static bp_exec_t e;
    static bp_traj_t t;
    int32_t held[BP_ARM_N_SERVOS], goal[BP_ARM_N_SERVOS];
    int i, k;
    uint16_t result;
    if (n < 1 || n > BP_TRAJ_POINTS_MAX) return -1;
    memset(&t, 0, sizeof t);
    t.n = (uint16_t)n;
    for (i = 0; i < n; i++) {
        t.points[i].t_us = (uint32_t)t_us[i];
        for (k = 0; k < BP_ARM_N_SERVOS; k++) t.points[i].tick[k] = (int16_t)ticks[i * BP_ARM_N_SERVOS + k];
    }
    for (k = 0; k < BP_ARM_N_SERVOS; k++) held[k] = ticks[k];
    bp_exec_init(&e, held);
    result = bp_exec_apply(&e, &t, 0, held);
    if (result != 0u) return result;
    for (i = 0; i < m; i++) {
        (void)bp_exec_cycle(&e, sample_us[i], goal);
        bp_exec_note(&e, goal, sample_us[i]);
        for (k = 0; k < BP_ARM_N_SERVOS; k++)
            out[i * BP_ARM_N_SERVOS + k] = bp_cmd_clamp(goal[k], BP_GOAL_EDGE_MARGIN_TICKS);
    }
    return 0;
}
