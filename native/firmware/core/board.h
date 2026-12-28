/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The board: the bootstrap of the board protocol and the diagnostic build (spec B, B03, B09; appendix
 * protocol §2, §3.1, §3.7). Portable C11, <stdint.h> fixed-width types only, no allocation, no
 * ESP-IDF include; the platform comes in through bp_hal.h.
 *
 * Two tasks, and every function here belongs to one of them:
 *   the link task  bp_board_link_*  takes every byte from the host, answers PROBE, HELLO, HEARTBEAT and
 *                  DIAG_ECHO itself, and is the only writer of the host link.
 *   the bus task   bp_board_bus_tick once per 10 ms tick: the read-only boot probe first, then the
 *                  kernel's cycle (or, without a kernel, a re-probe of a faulty arm every second), a
 *                  DIAG_BUS_TIMING run, the state ring.
 * Neither waits for the other (core/xcore.h). Down: the kernel's commands and the board's requests in
 * rings, the session's number. Up: `out`, a ring of whole messages in the order the bus task made them
 * (STATE, HEALTH, EVENT, ACK, …), which the link task frames and sends (bp_board_link_pump), and the
 * boot probe's newest result. The bus task drops what finds no room and never waits: STATE and HEALTH
 * first (the next is 10 ms away), then events; an ACK always has room (BP_OUT_ANSWERS). A frame the board
 * could not send leaves a gap in the wire's seq (appendix §1: diagnostic).
 */
#ifndef BP_BOARD_H
#define BP_BOARD_H

#include <stddef.h>
#include <stdint.h>

#include "bp_frame.h"
#include "bp_hal.h"
#include "diag.h"
#include "monitor.h"
#include "probe.h"
#include "xcore.h"

#ifndef BP_VARIANT
#error "BP_VARIANT (1 prod, 2 bench, 3 diag) must be defined by the build"
#endif
#if BP_VARIANT != BP_VARIANT_PROD && BP_VARIANT != BP_VARIANT_BENCH && BP_VARIANT != BP_VARIANT_DIAG
#error "BP_VARIANT must be 1 (prod), 2 (bench) or 3 (diag)"
#endif

/* The protocol range this firmware speaks: 1 is the first version ever accepted (appendix §2). */
#define BP_PROTO_MIN 1
#define BP_PROTO_MAX BP_PROTOCOL_VERSION

#define BP_LOG_INFO 1
#define BP_LOG_WARNING 2

/* ── up: the bus task's messages ── */
#define BP_REQ_SLOTS 4u /* the board's own requests (DIAG_BUS_TIMING, DIAG_STATE_RING) under way at most */
/* The up ring's shares. Answers: one per command (kernel.h: 16) and request under way, so an ACK never
 * finds it full. Events: a cycle's own (six status_bits, three health_warn, a latch and its stop, …). The rest is STATE
 * and HEALTH's: 300 ms of them, longer than anything but a flash erase keeps the link task (which stalls
 * the bus task too). The state ring's snapshots leave STATE that room but for BP_OUT_RING_SPARE. */
#define BP_OUT_SLOTS 64u
#define BP_OUT_ANSWERS (16u + BP_REQ_SLOTS)
#define BP_OUT_EVENTS 12u
#define BP_OUT_RING_SPARE 8u
#define BP_OUT_PAYLOAD 120u /* the longest is DIAG_RESULT's 104 B; the bus task's LOG lines are cut to fit */
#define BP_RING_PER_TICK 25u /* a DIAG_STATE_RING's snapshots per tick: the arm link's 50 take two ticks */

/* What an entry of the up ring answers: every command and every request taken gets exactly one answer,
 * one dropped unanswered (FX-C14) too, so the link task knows how many are under way. */
#define BP_ANSWER_NONE 0u
#define BP_ANSWER_COMMAND 1u
#define BP_ANSWER_REQUEST 2u
#define BP_ANSWER_DROPPED 3u /* a command of an ended session, or the link side's own order: counted, never sent */

typedef struct {
    uint32_t session; /* the session it belongs to: the link task sends only the open one's */
    uint8_t type;
    uint8_t answer;   /* BP_ANSWER_* */
    uint16_t len;
    uint8_t payload[BP_OUT_PAYLOAD];
} bp_out_t;

/* ── down: the board's own requests ── */
typedef struct {
    uint32_t session;
    uint8_t type; /* BP_TYPE_DIAG_BUS_TIMING or BP_TYPE_DIAG_STATE_RING */
    union {
        bp_diag_bus_timing_t timing;
        bp_diag_state_ring_t ring;
    } u;
} bp_req_t;

/* The kernel's attachment (B08). The builds that carry the kernel (prod and bench) attach it with
 * bp_kernel_attach (kernel.h); the diag build and B03's host harness carry none, and then every kernel
 * command is refused not_in_variant. The board never calls a kernel function by name, so a build
 * without kernel.c links. */
typedef struct {
    void *ctx;
    /* ── the link task ── */
    /* A decoded host command of the kernel's (ENERGISE … CONFIG, SETPOINT, the update's, the passthrough's,
     * REBOOT) that arrived at rx_us. 1 = the kernel answers it. */
    int (*command)(void *ctx, const bp_msg_t *m, int64_t rx_us);
    /* The one answer of a command of `session` has come up from the bus task (sent, or dropped). */
    void (*answered)(void *ctx, uint32_t session, const bp_ack_t *ack);
    /* A HEARTBEAT of the open session at rx_us. */
    void (*heartbeat)(void *ctx, int64_t rx_us);
    /* A HELLO was answered: the command ids of the session before are forgotten, its update ends. */
    void (*session)(void *ctx);
    /* Every pass of the link task: what ends by itself (an update nobody goes on with). */
    void (*poll)(void *ctx);
    /* The kernel state and torque mask HELLO_ACK reports. */
    void (*status)(void *ctx, uint8_t *kernel_state, uint8_t *torque_mask);
    /* Is a servo known to hold? One that has not said is in `status`' mask, and not here. */
    int (*holds)(void *ctx);
    /* Commands handed to the bus task whose answer has not come up. */
    uint8_t (*waiting)(void *ctx);
    /* Right after the first EVENT boot of a boot (the kernel's own boot events). */
    void (*boot_events)(void *ctx);
    /* ── the bus task ── */
    /* Every tick, the first one after the boot probe. */
    void (*cycle)(void *ctx);
    /* May a DIAG_BUS_TIMING run take the bus now (bench)? */
    int (*diag_allowed)(void *ctx);
} bp_board_hooks_t;

typedef struct {
    const bp_hal_t *hal;
    bp_boot_info_t info;
    const bp_board_hooks_t *hooks; /* NULL: no kernel attached */

    /* ── shared: each word and ring has one writer ── */
    bp_word_t session;   /* link → bus: counts HELLOs (0: none yet) */
    bp_word_t rx_bad;    /* link → bus: the host's frames dropped or refused so far (HEALTH) */
    bp_word_t out_lost;  /* bus → link: messages that found no room so far (the seq gap) */
    bp_spsc_t req_pos;   /* link → bus */
    bp_req_t req[BP_REQ_SLOTS];
    bp_spsc_t out_pos;   /* bus → link */
    bp_out_t out[BP_OUT_SLOTS];
    bp_latest_t probe_pos; /* bus → link: the newest probe */
    bp_probe_result_t probe_up[BP_LATEST_SLOTS];

    /* ── the link task's own ── */
    bp_stream_t rx;
    bp_msg_t rx_msg;
    bp_msg_t link_msg;
    uint32_t rx_rejects;  /* well-framed messages refused (bad length, unknown type) */
    uint32_t lost_seen;   /* out_lost already counted into tx_seq */
    uint32_t session_nonce;
    uint16_t tx_seq;
    uint8_t session_active;
    uint8_t session_update_only;
    uint8_t session_bench; /* host_kind 3 */
    uint8_t restart;       /* the chip is to be restarted: REBOOT, the passthrough's end */
    uint8_t boot_event_sent;
    uint8_t probe_seen;   /* the first probe's result has come up */
    uint8_t req_waiting;  /* requests handed down whose answer has not come up */
    bp_flash_t flash;
    uint8_t tx_payload[BP_MAX_PAYLOAD];
    uint8_t tx_frame[BP_MAX_ENCODED + 1];

    /* ── the bus task's own ── */
    uint8_t probed;
    bp_probe_result_t probe; /* the newest one, judged */
    uint32_t met_ids;        /* every servo that answered a probe since the start */
    int64_t probed_at_us;
    uint8_t diag_active;
    bp_diag_run_t diag;
    uint32_t diag_session;
    bp_msg_t bus_msg;
    bp_state_ring_t ring;
    struct {
        uint32_t session, cmd_id, next;
        uint16_t left, sent;
        uint8_t active;
    } ring_job;
} bp_board_t;

/* Sets the board up and writes one 0x00 to the link (ends whatever the ROM printed at boot). Before
 * either task runs. */
void bp_board_init(bp_board_t *b, const bp_hal_t *hal, const bp_boot_info_t *info);

/* Attach (or with NULL detach) the kernel's hooks; before the first tick. */
void bp_board_set_hooks(bp_board_t *b, const bp_board_hooks_t *hooks);

/* ── the link task ── */
/* Bytes from the host. */
void bp_board_link_rx(bp_board_t *b, const uint8_t *data, size_t n);

/* Send what the bus task has made, in its order, until nothing waits or the link has no room. */
void bp_board_link_pump(bp_board_t *b);

/* 1 once the first boot probe's result is here (HELLO_ACK then always carries one). */
int bp_board_link_probed(bp_board_t *b);
/* The newest probe's verdict (BP_PROBE_OK or a probe sub-code; 0 before the first). */
uint16_t bp_board_link_probe_code(bp_board_t *b);

/* The flash rule (core/monitor.h): 1 = write now, bracketed by bp_board_flash_begin/end; 0 = deferred,
 * then bp_board_flash_poll says when it may run. Never in MOVING, STOPPING, TELEOP or SETPOINT, nor
 * while a command is under way that could lead there. */
int bp_board_flash_request(bp_board_t *b);
int bp_board_flash_poll(bp_board_t *b);
void bp_board_flash_begin(bp_board_t *b);
void bp_board_flash_end(bp_board_t *b);

/* One sample of the bus-cycle monitor, every BP_MONITOR_SAMPLE_US: 1 = restart the chip. */
int bp_board_link_monitor(bp_board_t *b, bp_monitor_t *m);

/* 1 = a host's command ends in a restart of the chip: now, once the ACK handed to the link has left. */
int bp_board_link_restart(const bp_board_t *b);

/* The kernel's link side: one message of its own when a session is open; a number of the open session
 * (0: none); an ACK right now, whatever the session (the command it answers arrived in one). */
void bp_board_link_send(bp_board_t *b, const bp_msg_t *m);
uint32_t bp_board_link_session(bp_board_t *b);
void bp_board_link_ack(bp_board_t *b, bp_msg_t *scratch, uint32_t cmd_id, uint16_t result, uint16_t detail);

/* ── the bus task ── */
/* Once per 10 ms tick. */
void bp_board_bus_tick(bp_board_t *b);

/* A message to the host, for the session open now. Dropped when its share of `out` is taken. */
void bp_board_send(bp_board_t *b, const bp_msg_t *m);

/* Every command the kernel takes gets exactly one of these: its ACK, or, for one of an ended session,
 * a drop (nothing is sent). At most BP_KCMD_QUEUE are under way, which is what keeps room for all. */
void bp_board_answer(bp_board_t *b, uint32_t session, uint32_t cmd_id, uint16_t result, uint16_t detail);
void bp_board_drop(bp_board_t *b, uint32_t session, uint32_t cmd_id);

/* The session of the newest HELLO, as the bus task sees it now. */
uint32_t bp_board_bus_session(bp_board_t *b);

/* Run the read-only probe again now and publish it (b->probe). */
void bp_board_probe(bp_board_t *b);

#endif /* BP_BOARD_H */
