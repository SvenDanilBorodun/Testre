/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The kernel (spec B, B08; appendix protocol §5): the state machine of §5.1 with every cell of its
 * command acceptance table, the 100 Hz cycle of §5.2, the torque choke point of §5.3, the executor
 * and the target generator of §5.4, the watchdogs, latches and brown-out of §5.5, the collision stop of
 * §7.4 (B16). Portable C11,
 * <stdint.h> fixed-width types only, no allocation, no ESP-IDF include; the platform comes in
 * through bp_hal.h and bp_kernel_io_t.
 *
 * It attaches to the board (board.h's hooks): the link task hands it its commands (queued, with
 * their arrival time and session) and SETPOINTs (checked by R0–R4 at once and stamped), the
 * HEARTBEATs (the watchdogs' only food) and the sessions; the bus task runs its cycle every tick.
 * Every command with a cmd_id is ACKed in the cycle that applies or refuses it; a duplicate cmd_id
 * of the session is answered with the stored result and never re-applied; a command queued in a
 * session a HELLO has since ended is dropped (FX-C14).
 *
 * Boot is read-only (the board's probe): the kernel takes the probe's verdict, adopts a torqued
 * arm — the held goal of a torqued joint = clamp(register 42, its window) (FX-C3a) — and latches
 * RESTART_HOLD (FX-C3b). Nothing is written before the host's ENERGISE (or a command that moves).
 */
#ifndef BP_KERNEL_H
#define BP_KERNEL_H

#include <stdint.h>

#include "board.h"
#include "collision.h"
#include "executor.h"
#include "generator.h"
#include "health.h"
#include "monitor.h"
#include "watchdog.h"

#define BP_KCMD_QUEUE 16
/* The duplicate memory outlasts a full queue (FW-1): a still-queued command keeps its slot until its
 * ACK, a busy refusal takes none, so at most BP_KCMD_QUEUE slots are ever queued and a new id always
 * finds a free or an answered slot (the oldest answered one is reused). */
#define BP_KCMD_MEMORY 32

typedef struct {
    void *ctx;
    /* 1 when the BOOT key's pin (IO0) reads low now; NULL: the key is never pressed. Bus task. */
    int (*io0_low)(void *ctx);
} bp_kernel_io_t;

typedef struct {
    bp_msg_t msg;
    int64_t rx_us;
    uint32_t session;
} bp_kcmd_t;

typedef struct {
    uint32_t cmd_id;
    uint32_t stamp; /* when it was taken (bp_kernel_t.mem_stamp): the oldest answered slot is reused */
    uint16_t result, detail;
    uint8_t state; /* 0 free, 1 queued (no ACK yet), 2 answered */
} bp_kmem_t;

typedef struct bp_kernel {
    bp_board_t *board;
    const bp_hal_t *hal;
    bp_kernel_io_t io;
    bp_board_hooks_t hooks;

    /* ── shared with the link task: under the board's lock ── */
    bp_kcmd_t queue[BP_KCMD_QUEUE];
    uint8_t q_head, q_count;
    bp_kmem_t mem[BP_KCMD_MEMORY];
    uint32_t mem_stamp;
    uint32_t session;            /* counts HELLOs */
    bp_watch_t watch;            /* the HEARTBEAT clocks and the CONFIG'd timeouts */
    bp_gen_inbox_t inbox;        /* the newest accepted SETPOINT frame */
    uint32_t sp_refused;         /* SETPOINTs refused since the last setpoint_refused event */
    uint8_t sp_rule, sp_mask;
    uint16_t sp_code;            /* rule 5: latched or bad_mode */
    int64_t last_setpoint_us;    /* the arrival of the last accepted frame */
    uint8_t pub_ready, pub_state, pub_mask, pub_latch_restart; /* what HELLO_ACK and the diag gate read */
    uint16_t pub_latch;
    bp_flash_t flash;
    bp_msg_t link_msg;           /* the link side's outgoing message (re-ACKs, boot events) */

    /* ── the bus task's own ── */
    uint8_t initialised;
    uint8_t state;               /* BP_KERNEL_STATE_* */
    uint8_t torque_mask;         /* the belief: bit j = joint j energised */
    uint8_t torque_read_mask;    /* the joints whose Torque_Enable last read 1 */
    uint16_t latch;              /* BP_LATCH_BIT_* */
    uint8_t mode_accel;          /* the Acceleration of the mode last written (a HOLD keeps it) */
    int32_t held[BP_ARM_N_SERVOS];  /* the goal the servos hold (for a limp joint: its reading) */
    int32_t goal[BP_ARM_N_SERVOS];  /* this cycle's goal */
    uint8_t wrote;               /* this cycle wrote the goal block */
    uint8_t one_shot;            /* HOLD_MEASURED: write `held` once, exempt from the command clamp */
    bp_exec_t exec;
    bp_gen_t gen;
    bp_read_fail_t rf;
    bp_health_book_t health;
    uint8_t key_low, key_high, key_down;
    uint32_t cycle;
    int64_t probed_at_us;
    int64_t board_us;            /* this cycle's read completion */
    int64_t sp_event_us;         /* the last setpoint_refused event (-1: never) */
    uint32_t last_cmd_id;
    uint8_t scale_pct;           /* CONFIG key 4, applied at the next MODE entry */
    uint8_t collision_scope;     /* CONFIG key 1: the modes added to the collision stop's scope */
    bp_collision_t det;          /* the collision stop (B16) */
    uint8_t armed;               /* it judged this cycle's reading (STATE flags bit 2) */
    uint8_t relax_left;          /* relax re-captures still due after a trip */
    int64_t relax_at_us;         /* the next one's time */
    int64_t settle_until_us;     /* disarmed until then: ENERGISE, a mode entry, CLEAR_LATCH */
    uint8_t tail;                /* a path's end still judged: SETPOINT or PROGRAM (in scope) left, not yet at rest */
    int64_t tail_until_us;       /* the tail's hard end */
    int64_t rest_since_us;       /* every torqued arm joint within the gate since then (−1: not at rest) */
    int32_t pos[BP_ARM_N_SERVOS], vel[BP_ARM_N_SERVOS], load[BP_ARM_N_SERVOS];
    uint8_t status[BP_ARM_N_SERVOS];
    uint8_t missed;
    uint8_t clear_bus_fault;     /* a full read under BUS_FAULT: cleared after this cycle's STATE */
    uint16_t cycle_missed, cycle_corrupt;
    bp_msg_t msg;                /* the bus task's outgoing message */
} bp_kernel_t;

/* Set the kernel up and attach it to an initialised board (before its first tick). */
void bp_kernel_attach(bp_kernel_t *k, bp_board_t *b, const bp_kernel_io_t *io);

/* What the kernel is doing (tests and the host's diagnostics; takes the lock). */
typedef struct {
    uint8_t initialised, state, mode, torque_mask, torque_read_mask, key_down;
    uint16_t latch;
    int32_t goal[BP_ARM_N_SERVOS];
    uint32_t cycle, bus_progress, flash_epoch, queued;
} bp_kernel_view_t;

void bp_kernel_view(bp_kernel_t *k, bp_kernel_view_t *v);

/* The flash rule (link task): 1 = write now, bracketed by bp_kernel_flash_begin/end; 0 = deferred,
 * then bp_kernel_flash_poll says when it may run. Never in MOVING, STOPPING, TELEOP or SETPOINT. */
int bp_kernel_flash_request(bp_kernel_t *k);
int bp_kernel_flash_poll(bp_kernel_t *k);
void bp_kernel_flash_begin(bp_kernel_t *k);
void bp_kernel_flash_end(bp_kernel_t *k);

#endif /* BP_KERNEL_H */
