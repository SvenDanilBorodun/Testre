/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The board core with the kernel, behind flat entry points (host only); see softboard_glue.c. */
#ifndef BP_SOFTBOARD_GLUE_H
#define BP_SOFTBOARD_GLUE_H

#include <stddef.h>
#include <stdint.h>

#include "bp_hal.h"
#include "monitor.h"

#define BP_SB_VIEW_WORDS 17

typedef int64_t (*bp_sb_now_fn)(void);
typedef void (*bp_sb_write_fn)(const uint8_t *data, size_t n);
typedef int (*bp_sb_link_fn)(const uint8_t *data, size_t n); /* 1 taken whole, 0 no room */
typedef size_t (*bp_sb_recv_fn)(uint8_t *buf, size_t n, int64_t deadline_us, int64_t *first_byte_us);
typedef int (*bp_sb_io0_fn)(void);
typedef uint64_t (*bp_sb_ticks_fn)(void);

/* The flash, the random numbers and the keys of one board, and what its start finds there (core/dfu.h). */
typedef struct {
    int (*save)(const uint8_t *record, size_t n);
    int (*keep)(void);
    int (*begin)(void);
    int (*write)(const uint8_t *data, size_t n);
    int (*digest)(uint8_t *sha256);
    int (*finish)(void);
    void (*abort)(void);
    void (*wipe)(void);
    int (*select)(void);
    int (*confirm)(void);
    void (*random)(uint8_t *out, size_t n);
    int (*authority_signed)(const uint8_t *message, size_t n, const uint8_t *signature);
    uint32_t slot_size, build_number;
    uint8_t trial, other_aborted; /* trial: BP_DFU_SETTLED, _ON_TRIAL, _UNREAD */
    uint8_t record[sizeof(bp_record_t)];
} bp_sb_update_t;

typedef struct bp_sb bp_sb_t;

bp_sb_t *bp_sb_new(void);
void bp_sb_free(bp_sb_t *sb);
/* A fresh board (a power-on or a reset): attach = 1 carries the kernel (prod and bench). The first
 * bus tick runs the read-only boot probe. idle_keep: two words of the caller's that outlive it; rtc_ticks,
 * rtc_tick_q19: the counter that does, and its tick (bp_hal.h). */
void bp_sb_init(bp_sb_t *sb, bp_sb_now_fn now, bp_sb_link_fn link_write, bp_sb_write_fn bus_send,
                bp_sb_recv_fn bus_recv, bp_sb_io0_fn io0, uint32_t boot_id, uint32_t boot_count, uint32_t reset_reason,
                int attach, uint32_t *idle_keep, bp_sb_ticks_fn rtc_ticks, uint32_t rtc_tick_q19);
/* Before bp_sb_init, for the starts from then on: a board that takes updates. NULL: one that does not. */
void bp_sb_set_update(bp_sb_t *sb, const bp_sb_update_t *update);
/* 1: the chip is to be restarted, by a host's command or because its image on trial failed its self-test. */
int bp_sb_restart(bp_sb_t *sb);
/* The last byte of its chip's number (1 without a call), right after bp_sb_init. */
void bp_sb_chip(bp_sb_t *sb, uint32_t last);
void bp_sb_link_rx(bp_sb_t *sb, const uint8_t *data, size_t n);
void bp_sb_bus_tick(bp_sb_t *sb);
/* The link task held up: it sends nothing until its next arrival (or release and tick). */
void bp_sb_link_hold(bp_sb_t *sb, int held);
/* [initialised, state, mode, torque_mask, torque_read_mask, latch, key_down, cycle, bus_progress,
 *  flash_epoch, queued, goal[6]] */
void bp_sb_view(bp_sb_t *sb, int32_t out[BP_SB_VIEW_WORDS]);
int bp_sb_flash_request(bp_sb_t *sb);
int bp_sb_flash_poll(bp_sb_t *sb);
void bp_sb_flash_begin(bp_sb_t *sb);
void bp_sb_flash_end(bp_sb_t *sb);
bp_monitor_t *bp_sb_monitor_new(void);
void bp_sb_monitor_free(bp_monitor_t *m);
int bp_sb_monitor(bp_sb_t *sb, bp_monitor_t *m);
int bp_sb_monitor_sample(bp_monitor_t *m, uint32_t bus_progress, uint32_t flash_epoch, int64_t before_us,
                         int64_t after_us, uint32_t kernel_state);
int bp_sb_exec_jump(const int32_t *ticks, const int64_t *t_us, int n, const int64_t *sample_us, int m,
                    int32_t *out);

#endif /* BP_SOFTBOARD_GLUE_H */
