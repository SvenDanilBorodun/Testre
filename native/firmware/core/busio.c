/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* Transactions on the servo bus; see busio.h. */
#include "busio.h"

#include <string.h>

/* A reply never exceeds a status packet; a little room for bytes before its header. */
#define RX_CAP (BP_FBUS_MAX_STATUS_LEN + 4u + 16u)

void bp_bus_count(const bp_hal_t *hal)
{
    /* one writer, the bus task; nothing else hangs on the value: relaxed */
    if (hal->progress != NULL) atomic_fetch_add_explicit(hal->progress, 1u, memory_order_relaxed);
}

int64_t bp_bus_send(const bp_hal_t *hal, const uint8_t *pkt, size_t n)
{
    bp_bus_count(hal); /* every transaction of every caller passes here: the probe, diag, the kernel, health */
    hal->bus_send(hal->ctx, pkt, n);
    return hal->now_us(hal->ctx);
}

uint8_t bp_bus_recv_status(const bp_hal_t *hal, uint8_t len, int64_t start_us, int64_t deadline_us,
                           bp_bus_reply_t *out)
{
    uint8_t buf[RX_CAP];
    size_t got = 0;
    size_t want = 6u + (size_t)len;
    bp_fbus_status_t st;

    memset(out, 0, sizeof *out);
    out->outcome = BP_BUS_REPLY_MISSING;
    out->start_us = start_us;
    out->first_byte_us = -1;
    for (;;) {
        size_t need = want > got ? want - got : 1u;
        size_t consumed = 0, received;
        int64_t first = -1;
        int res;
        if (got + need > sizeof buf) {
            out->outcome = BP_BUS_REPLY_CORRUPT;
            break;
        }
        received = hal->bus_recv(hal->ctx, buf + got, need, deadline_us, &first);
        if (received > 0 && got == 0) out->first_byte_us = first;
        got += received;
        if (got == 0) break; /* nothing by the deadline: missing */
        res = bp_fbus_parse_status(buf, got, &consumed, &st);
        if (res == BP_FBUS_OK) {
            out->id = st.id;
            if (st.n_params == len) {
                out->outcome = BP_BUS_REPLY_OK;
                out->error = st.error;
                if (len > 0u) memcpy(out->data, st.params, len);
            } else {
                out->outcome = BP_BUS_REPLY_CORRUPT;
            }
            break;
        }
        if (res != BP_FBUS_NEED_MORE || received < need) {
            out->outcome = BP_BUS_REPLY_CORRUPT; /* a bad packet, or bytes but no whole reply in time */
            break;
        }
        /* NEED_MORE with every byte asked for: bytes before the header; read on until the deadline. */
    }
    out->end_us = hal->now_us(hal->ctx);
    return out->outcome;
}

/* One reply of the servo asked (a reply from another id is not its answer). */
static int recv_reply_of(const bp_hal_t *hal, uint8_t id, uint8_t len, int64_t sent, uint32_t timeout_us,
                         bp_bus_reply_t *out)
{
    uint8_t outcome = bp_bus_recv_status(hal, len, sent, sent + (int64_t)timeout_us, out);
    if (outcome == BP_BUS_REPLY_OK && out->id != id) out->outcome = BP_BUS_REPLY_CORRUPT;
    out->id = id;
    return out->outcome == BP_BUS_REPLY_OK ? 0 : -1;
}

int bp_bus_ping(const bp_hal_t *hal, uint8_t id, uint32_t timeout_us)
{
    uint8_t pkt[BP_FBUS_OVERHEAD];
    size_t n = 0;
    int64_t sent;
    bp_bus_reply_t reply;
    if (bp_fbus_build_ping(id, pkt, sizeof pkt, &n) != BP_FBUS_OK) return 0;
    sent = bp_bus_send(hal, pkt, n);
    return recv_reply_of(hal, id, 0, sent, timeout_us, &reply) == 0;
}

int bp_bus_read(const bp_hal_t *hal, uint8_t id, uint8_t addr, uint8_t len, uint32_t timeout_us,
                bp_bus_reply_t *out)
{
    uint8_t pkt[BP_FBUS_OVERHEAD + 2u];
    size_t n = 0;
    int64_t sent;
    memset(out, 0, sizeof *out);
    out->id = id;
    out->outcome = BP_BUS_REPLY_NOT_ASKED;
    out->first_byte_us = -1;
    if (len == 0u || len > BP_BUS_MAX_READ) return -1;
    if (bp_fbus_build_read(id, addr, len, pkt, sizeof pkt, &n) != BP_FBUS_OK) return -1;
    sent = bp_bus_send(hal, pkt, n);
    return recv_reply_of(hal, id, len, sent, timeout_us, out);
}

/* The bytes of one SYNC_READ's replies (bus task only, like every function here). Room for
 * BP_BUS_MAX_IDS replies of the longest read and some noise; a transaction that needs more ends there. */
#define TXN_CAP (BP_BUS_MAX_IDS * (6u + BP_BUS_MAX_READ) + 64u)

size_t bp_bus_sync_read(const bp_hal_t *hal, uint8_t addr, uint8_t len, const uint8_t *ids, size_t n,
                        bp_bus_reply_t *replies)
{
    static uint8_t rx[TXN_CAP];
    static bp_fbus_status_t parsed[BP_BUS_MAX_IDS];
    static bp_bus_reply_t timing[BP_BUS_MAX_IDS]; /* the timing of each whole reply, in arrival order */
    uint8_t pkt[BP_FBUS_OVERHEAD + 2u + BP_BUS_MAX_IDS];
    size_t size = 0, k, j, total = 0, pos = 0, seen = 0, count, consumed = 0, ok = 0;
    size_t chunk_at = 0;
    int64_t wait_from, chunk_first = -1, reply_first = -1;
    int other = 0; /* a reply of another length, a bad packet or a cut-off reply was received */
    for (k = 0; k < n && k < BP_BUS_MAX_IDS; k++) {
        memset(&replies[k], 0, sizeof replies[k]);
        replies[k].id = ids[k];
        replies[k].outcome = BP_BUS_REPLY_NOT_ASKED;
        replies[k].first_byte_us = -1;
    }
    if (n == 0u || n > BP_BUS_MAX_IDS || len == 0u || len > BP_BUS_MAX_READ) return 0;
    if (bp_fbus_build_sync_read(addr, len, ids, n, pkt, sizeof pkt, &size) != BP_FBUS_OK) return 0;
    wait_from = bp_bus_send(hal, pkt, size);
    for (k = 0; k < n; k++) replies[k].outcome = BP_BUS_REPLY_MISSING;

    /* Read the replies in turn, each waited for BP_BUS_REPLY_WINDOW_US(len) from the end of the one
     * before (or of the request), until n whole replies, a bad packet (the driver's break on any
     * FeetechBusError) or a window with nothing (the tail break). Bytes are only collected here: an
     * over-read belongs to the next reply, never lost. */
    while (seen < n) {
        bp_fbus_status_t st;
        size_t used = 0, need, got;
        int64_t first = -1;
        int res = bp_fbus_parse_status(rx + pos, total - pos, &used, &st);
        if (res == BP_FBUS_OK) {
            bp_bus_reply_t *t = &timing[seen];
            memset(t, 0, sizeof *t);
            t->id = st.id;
            t->outcome = st.n_params == len ? BP_BUS_REPLY_OK : BP_BUS_REPLY_CORRUPT;
            t->start_us = wait_from;
            t->first_byte_us = reply_first;
            t->end_us = hal->now_us(hal->ctx);
            if (st.n_params != len) other = 1;
            pos += used;
            seen++;
            wait_from = t->end_us;
            /* bytes already here belong to the next reply: their first one arrived with its chunk */
            reply_first = pos < total ? chunk_first + (int64_t)(pos - chunk_at) * BP_BUS_US_PER_BYTE : -1;
            continue;
        }
        if (res != BP_FBUS_NEED_MORE) {
            other = 1;
            break;
        }
        need = 6u + (size_t)len > total - pos ? 6u + (size_t)len - (total - pos) : 1u;
        if (total + need > TXN_CAP) {
            other = 1;
            break;
        }
        got = hal->bus_recv(hal->ctx, rx + total, need, wait_from + (int64_t)BP_BUS_REPLY_WINDOW_US(len), &first);
        if (got == 0u) {
            if (total > pos) other = 1; /* a reply cut off at its window */
            break;
        }
        chunk_at = total;
        chunk_first = first;
        if (reply_first < 0) reply_first = first;
        total += got;
    }

    /* The verdict is the driver's parser over exactly those bytes (fbus.c, held equal to the driver's
     * sync_read by the fbus vectors): a reply belongs to the id it carries, a repeated id replaces the
     * earlier one, a reply of another length is skipped, an id not asked for is not the board's. */
    count = bp_fbus_parse_sync_read(rx, total, len, n, parsed, &consumed);
    for (k = 0; k < n; k++) {
        for (j = 0; j < count; j++) {
            if (parsed[j].id != ids[k]) continue;
            replies[k].outcome = BP_BUS_REPLY_OK;
            replies[k].error = parsed[j].error;
            memcpy(replies[k].data, parsed[j].params, len);
            break;
        }
        for (j = seen; j > 0u; j--) { /* the timing of its last whole reply */
            if (timing[j - 1u].id == ids[k] && timing[j - 1u].outcome == BP_BUS_REPLY_OK) {
                replies[k].start_us = timing[j - 1u].start_us;
                replies[k].first_byte_us = timing[j - 1u].first_byte_us;
                replies[k].end_us = timing[j - 1u].end_us;
                break;
            }
        }
        if (replies[k].outcome == BP_BUS_REPLY_OK) ok++;
    }
    /* For the counters: something unusable came, counted once against the first id still without a reply. */
    for (k = 0; other && k < n; k++) {
        if (replies[k].outcome == BP_BUS_REPLY_MISSING) {
            replies[k].outcome = BP_BUS_REPLY_CORRUPT;
            break;
        }
    }
    return ok;
}

int bp_bus_sync_write(const bp_hal_t *hal, uint8_t addr, uint8_t dlen, const uint8_t *ids, const uint8_t *blocks,
                      size_t count)
{
    uint8_t pkt[BP_FBUS_MAX_PACKET];
    size_t n = 0;
    int res = bp_fbus_build_sync_write(addr, dlen, ids, blocks, count, pkt, sizeof pkt, &n);
    if (res != BP_FBUS_OK) return res;
    if (n > 0u) (void)bp_bus_send(hal, pkt, n);
    return 0;
}
