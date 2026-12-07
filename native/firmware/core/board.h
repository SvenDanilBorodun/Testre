/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The board: the bootstrap of the board protocol and the diagnostic build (spec B, B03; appendix
 * protocol §2, §3.1, §3.7). Portable C11, <stdint.h> fixed-width types only, no allocation, no
 * ESP-IDF include; the platform comes in through bp_hal.h.
 *
 * Two entry points, one per task: the link task hands every byte from the host to
 * bp_board_link_rx; the bus task calls bp_board_bus_tick once per 10 ms tick. The first tick runs
 * the read-only boot probe; later ticks run a DIAG_BUS_TIMING request or re-probe a faulty arm
 * every second. The link answers PROBE, HELLO (sessions, the update-only session, EVENT boot),
 * HEARTBEAT, the diagnostics and ERROR; every other command is refused: this build has no kernel
 * (B08) and no update path (B10), and diag never will (bootstrap and diagnostics only).
 */
#ifndef BP_BOARD_H
#define BP_BOARD_H

#include <stddef.h>
#include <stdint.h>

#include "bp_frame.h"
#include "bp_hal.h"
#include "diag.h"
#include "probe.h"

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

typedef struct {
    const bp_hal_t *hal;
    bp_boot_info_t info;

    /* the link task's own */
    bp_stream_t rx;
    bp_msg_t rx_msg;
    bp_msg_t link_msg;

    /* shared by both tasks: only under hal->lock */
    uint8_t session_active;
    uint8_t session_update_only;
    uint32_t session_nonce;
    uint8_t boot_event_sent;
    uint8_t probed;
    bp_probe_result_t probe;
    uint8_t diag_pending;
    uint8_t diag_active;
    bp_diag_bus_timing_t diag_request;
    bp_state_ring_t ring;
    uint16_t tx_seq;
    uint8_t tx_payload[BP_MAX_PAYLOAD];
    uint8_t tx_frame[BP_MAX_ENCODED + 1];

    /* the bus task's own */
    bp_probe_result_t probe_work;
    int64_t probed_at_us;
    bp_diag_run_t diag;
    bp_msg_t bus_msg;
} bp_board_t;

/* Sets the board up and writes one 0x00 to the link (ends whatever the ROM printed at boot). */
void bp_board_init(bp_board_t *b, const bp_hal_t *hal, const bp_boot_info_t *info);

/* The link task: bytes from the host. */
void bp_board_link_rx(bp_board_t *b, const uint8_t *data, size_t n);

/* The bus task: once per 10 ms tick. */
void bp_board_bus_tick(bp_board_t *b);

/* 1 once the first boot probe has completed. */
int bp_board_probed(bp_board_t *b);

#endif /* BP_BOARD_H */
