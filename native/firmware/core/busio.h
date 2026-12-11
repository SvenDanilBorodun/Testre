/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * Transactions on the servo bus over the HAL (spec B, B03; appendix protocol §5.2). Every packet is
 * built by fbus, so the register-40 rule judges every write before anything is framed. Replies are
 * parsed with fbus's status parser (the driver's header hunt, length and checksum rules).
 * Portable C11, <stdint.h> fixed-width types only, no ESP-IDF include.
 */
#ifndef BP_BUSIO_H
#define BP_BUSIO_H

#include <stddef.h>
#include <stdint.h>

#include "bp_hal.h"
#include "fbus.h"

#define BP_BUS_US_PER_BYTE 10      /* 1 Mbaud, 8N1 */
#define BP_BUS_REPLY_MARGIN_US 500 /* a reply's deadline: its own bytes × 10 µs + 500 µs (§5.2) */
#define BP_BUS_MAX_READ 16         /* the longest READ / SYNC_READ the core issues (56..70 = 15 B) */
#define BP_BUS_MAX_IDS 16

/* The deadline of one reply of len parameter bytes, measured from the end of what preceded it. */
#define BP_BUS_REPLY_WINDOW_US(len) ((uint32_t)(6u + (len)) * BP_BUS_US_PER_BYTE + BP_BUS_REPLY_MARGIN_US)

#define BP_BUS_REPLY_OK 0
#define BP_BUS_REPLY_MISSING 1   /* no reply came */
#define BP_BUS_REPLY_CORRUPT 2   /* bytes came that are not a valid reply of the expected length */
#define BP_BUS_REPLY_NOT_ASKED 3 /* the request was never sent */

typedef struct {
    uint8_t id;
    uint8_t outcome; /* BP_BUS_REPLY_* */
    uint8_t error;   /* the status byte of an OK reply */
    uint8_t data[BP_BUS_MAX_READ];
    int64_t start_us;      /* when the wait began: the end of the request or of the previous reply */
    int64_t first_byte_us; /* when its first byte was received (-1: none) */
    int64_t end_us;        /* when the wait ended */
} bp_bus_reply_t;

/* One step of bus progress on the HAL's counter (bp_hal_t.progress; none when it is NULL): every
 * transaction counts here, through bp_bus_send, and so does every bus tick (board.c), so the link task's
 * monitor sees a long boot probe as progress (core/monitor.h; FW-3). */
void bp_bus_count(const bp_hal_t *hal);

/* Sends one packet (one transaction: counted); returns the board time the last bit left the line. */
int64_t bp_bus_send(const bp_hal_t *hal, const uint8_t *pkt, size_t n);

/* Waits until deadline_us for one status reply carrying exactly len parameter bytes, from any id
 * (out->id = the replying servo's). OK, MISSING (no byte by the deadline) or CORRUPT. */
uint8_t bp_bus_recv_status(const bp_hal_t *hal, uint8_t len, int64_t start_us, int64_t deadline_us,
                           bp_bus_reply_t *out);

/* PING: 1 when id answered within timeout_us of the request, else 0. */
int bp_bus_ping(const bp_hal_t *hal, uint8_t id, uint32_t timeout_us);

/* READ of len (1..BP_BUS_MAX_READ) bytes at addr, answered within timeout_us: 0 with out->data
 * filled, or -1. */
int bp_bus_read(const bp_hal_t *hal, uint8_t id, uint8_t addr, uint8_t len, uint32_t timeout_us,
                bp_bus_reply_t *out);

/* SYNC_READ of len bytes at addr from ids[0 .. n), the driver's way: up to n status replies in
 * turn, each waited for BP_BUS_REPLY_WINDOW_US(len) after the end of the one before (or of the
 * request); a wait that ends with nothing ends the transaction (the tail break), and so does a bad
 * packet (the driver's sync_read breaks on any FeetechBusError). The bytes received are then judged by
 * the one parser the fbus vectors hold equal to the driver, bp_fbus_parse_sync_read: a reply belongs to
 * the id it carries (a repeated id replaces the earlier one; an id not asked for is ignored), a reply of
 * another length is skipped. After it replies[k] holds ids[k]'s: OK, else MISSING — or CORRUPT for the
 * first id without a reply when an unusable reply came (the counters'). Returns the number of OK
 * replies (0 and every reply NOT_ASKED when the request cannot be built: n or len out of range). The
 * bus task's alone: it keeps its scratch buffers static. */
size_t bp_bus_sync_read(const bp_hal_t *hal, uint8_t addr, uint8_t len, const uint8_t *ids, size_t n,
                        bp_bus_reply_t *replies);

/* SYNC_WRITE (no reply) of count blocks of dlen bytes: 0, or fbus's negative error (nothing sent). */
int bp_bus_sync_write(const bp_hal_t *hal, uint8_t addr, uint8_t dlen, const uint8_t *ids, const uint8_t *blocks,
                      size_t count);

#endif /* BP_BUSIO_H */
