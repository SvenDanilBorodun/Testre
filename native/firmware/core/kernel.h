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
 * It attaches to the board (board.h's hooks) and, like it, has two sides that never wait for each
 * other (core/xcore.h). The link side takes the host's commands (each into the command ring with its
 * session, a duplicate cmd_id answered from the memory), checks a SETPOINT by R0–R4 at once and stamps
 * it, and passes the HEARTBEATs (the watchdogs' only food) on. The bus side runs the cycle every tick.
 * Between them: `commands`, a ring; `down`, the newest heartbeat, setpoint frame and refusals; and two
 * words the bus side publishes BEFORE the answer that rests on them, so a host that has read an ACK
 * finds its next frame judged by the state that ACK announced: `summary` (state, torque mask, latches)
 * and `accepts` (the mode SETPOINTs are taken in, and its episode: a frame of an earlier one never runs).
 * Every command with a cmd_id is ACKed in the cycle that applies or refuses it; a duplicate cmd_id
 * of the session is answered with the stored result and never re-applied; a command queued in a
 * session a HELLO has since ended is dropped (FX-C14). One that gives power or motion, or clears a latch, is
 * done only when it names the board's own `stops`: nothing older than a STOP undoes it (B11).
 *
 * Boot is read-only (the board's probe): the kernel takes the probe's verdict, adopts a torqued
 * arm — the held goal of a torqued joint = clamp(register 42, its window) (FX-C3a) — and latches
 * RESTART_HOLD (FX-C3b). Nothing is written before the host's ENERGISE (or a command that moves).
 *
 * The update and the provisioning passthrough (core/dfu.h, core/passthrough.h; B10) are the link side's, which owns the
 * flash; what they need of the arm goes down the command ring like every command: DFU_BEGIN (LIMP → UPDATE), the
 * link side's own order to leave UPDATE, PROV_UNLOCK (→ PASSTHROUGH, left only by a restart) and every PASSTHROUGH
 * packet. In UPDATE and PASSTHROUGH every servo is off; in PASSTHROUGH the 100 Hz loop stands still.
 */
#ifndef BP_KERNEL_H
#define BP_KERNEL_H

#include <stdint.h>

#include "board.h"
#include "collision.h"
#include "executor.h"
#include "generator.h"
#include "health.h"
#include "passthrough.h"
#include "watchdog.h"

#define BP_KCMD_QUEUE 16 /* commands under way at most: handed to the bus side, not yet answered */
/* The duplicate memory outlasts the commands under way (FW-1): one keeps its slot until its ACK, a busy
 * refusal takes none, so at most BP_KCMD_QUEUE slots are ever waiting and a new id always finds a free
 * or an answered slot (the oldest answered one is reused). */
#define BP_KCMD_MEMORY 32

typedef struct {
    void *ctx;
    /* 1 when the BOOT key's pin (IO0) reads low now; NULL: the key is never pressed. Bus task. */
    int (*io0_low)(void *ctx);
} bp_kernel_io_t;

typedef struct {
    bp_msg_t msg;
    uint32_t session;
    uint8_t leave; /* not a host's: UPDATE ends (BP_DFU_LEAVE_*), whatever the session */
} bp_kcmd_t;

/* What the link side knows and the bus side needs only the newest of. */
typedef struct {
    int64_t heartbeat_us;       /* the arrival of the newest HEARTBEAT */
    uint32_t heartbeat_session; /* its session (0: none yet) */
    uint32_t frame_episode;     /* the episode `frame` was accepted in (0: none yet) */
    bp_setpoint_t frame;        /* the newest accepted SETPOINT */
    int64_t frame_us;           /* its arrival */
    uint32_t refused;           /* SETPOINTs refused so far */
    uint16_t refused_code;      /* rule 5: latched or bad_mode */
    uint8_t refused_rule, refused_mask;
} bp_down_t;

typedef struct {
    uint32_t cmd_id;
    uint32_t stamp; /* when it was taken: the oldest answered slot is reused */
    uint16_t result, detail;
    uint8_t state; /* 0 free, 1 waiting for its answer, 2 answered */
} bp_kmem_t;

typedef struct bp_kernel {
    bp_board_t *board;
    const bp_hal_t *hal;
    bp_kernel_io_t io;
    bp_board_hooks_t hooks;

    /* ── shared: each word and ring has one writer ── */
    bp_spsc_t command_pos;       /* link → bus */
    bp_kcmd_t commands[BP_KCMD_QUEUE];
    bp_latest_t down_pos;        /* link → bus */
    bp_down_t down[BP_LATEST_SLOTS];
    bp_word_t summary;           /* bus → link: state, torque mask, self-test, latches (kernel.c SUMMARY_*) */
    bp_word_t accepts;           /* bus → link: episode << 8 | the mode SETPOINTs are taken in */

    /* ── the link task's own ── */
    uint8_t waiting;             /* commands handed down whose answer has not come up */
    uint32_t mem_stamp;
    bp_kmem_t mem[BP_KCMD_MEMORY];
    bp_down_t facts;             /* what `down` was last filled from */
    bp_gen_inbox_t offered;      /* the newest accepted frame of `offered_episode` */
    uint32_t offered_episode;
    bp_msg_t link_msg;           /* the link side's outgoing message (ACKs, boot events, a challenge) */
    bp_dfu_t dfu;
    bp_pass_t pass;

    /* ── the bus task's own ── */
    uint8_t initialised;
    uint8_t state;               /* BP_KERNEL_STATE_* */
    uint8_t before_update;       /* the state UPDATE goes back to */
    uint8_t torque_mask;         /* the belief: bit j = joint j energised */
    uint8_t torque_read_mask;    /* the joints whose Torque_Enable last read 1, or that did not say so after an „off" */
    uint8_t unsaid;              /* of them, the ones that did not say: nobody knows whether they hold */
    uint8_t look;                /* the arm was out of the board's hands: probed as at a start as soon as it is limp */
    uint8_t unseen;              /* limp, and nobody has looked where its joints stand: the next torque-on does */
    uint16_t latch;              /* BP_LATCH_BIT_* */
    uint32_t stops;              /* moved by every latch that is set, from the start's boot_id on (kernel.c latch) */
    uint8_t mode_accel;          /* the Acceleration of the mode last written (a HOLD keeps it) */
    int32_t held[BP_ARM_N_SERVOS];  /* the goal the servos hold (for a limp joint: its reading) */
    int32_t goal[BP_ARM_N_SERVOS];  /* this cycle's goal */
    uint8_t wrote;               /* this cycle wrote the goal block */
    uint8_t one_shot;            /* HOLD_MEASURED: write `held` once, exempt from the command clamp */
    bp_exec_t exec;
    bp_gen_t gen;
    bp_gen_inbox_t inbox;        /* the frame the generator runs on */
    uint32_t episode;            /* counts MODE entries into TELEOP and SETPOINT (24 bits, never 0) */
    bp_watch_t watch;            /* the watchdogs' clocks and the CONFIG'd timeouts */
    int64_t idle_reference;      /* the idle torque-off's reference whose moment the kept words name */
    uint32_t session;            /* the newest session seen */
    uint32_t refused_told;       /* down.refused at the last setpoint_refused event */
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
#if BP_VARIANT == BP_VARIANT_BENCH
    int32_t current[BP_ARM_N_SERVOS]; /* recorded, nothing judges by it */
#endif
    uint8_t status[BP_ARM_N_SERVOS];
    uint8_t missed;
    int32_t heard[BP_ARM_N_SERVOS]; /* the goal that stood when the servo last answered */
    uint8_t clear_bus_fault;     /* a full read under BUS_FAULT: cleared after this cycle's STATE */
    uint16_t cycle_missed, cycle_corrupt;
    bp_msg_t msg;                /* the bus task's outgoing message */
} bp_kernel_t;

/* Set the kernel up and attach it to an initialised board (before its first tick). */
void bp_kernel_attach(bp_kernel_t *k, bp_board_t *b, const bp_kernel_io_t *io);

/* What the kernel is doing (the host's tests, with neither task running). */
typedef struct {
    uint8_t initialised, state, mode, torque_mask, torque_read_mask, key_down;
    uint16_t latch;
    uint32_t stops;
    int32_t goal[BP_ARM_N_SERVOS];
    uint32_t cycle, bus_progress, flash_epoch, queued;
} bp_kernel_view_t;

void bp_kernel_view(bp_kernel_t *k, bp_kernel_view_t *v);

#endif /* BP_KERNEL_H */
