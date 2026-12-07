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

int64_t bp_bus_send(const bp_hal_t *hal, const uint8_t *pkt, size_t n)
{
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

size_t bp_bus_sync_read(const bp_hal_t *hal, uint8_t addr, uint8_t len, const uint8_t *ids, size_t n,
                        bp_bus_reply_t *replies)
{
    uint8_t pkt[BP_FBUS_OVERHEAD + 2u + BP_BUS_MAX_IDS];
    size_t size = 0, k, slot, ok = 0;
    int64_t t;
    for (k = 0; k < n && k < BP_BUS_MAX_IDS; k++) {
        memset(&replies[k], 0, sizeof replies[k]);
        replies[k].id = ids[k];
        replies[k].outcome = BP_BUS_REPLY_NOT_ASKED;
        replies[k].first_byte_us = -1;
    }
    if (n == 0u || n > BP_BUS_MAX_IDS || len == 0u || len > BP_BUS_MAX_READ) return 0;
    if (bp_fbus_build_sync_read(addr, len, ids, n, pkt, sizeof pkt, &size) != BP_FBUS_OK) return 0;
    t = bp_bus_send(hal, pkt, size);
    for (k = 0; k < n; k++) replies[k].outcome = BP_BUS_REPLY_MISSING;
    for (slot = 0; slot < n; slot++) {
        bp_bus_reply_t r;
        uint8_t outcome = bp_bus_recv_status(hal, len, t, t + (int64_t)BP_BUS_REPLY_WINDOW_US(len), &r);
        t = r.end_us;
        if (outcome == BP_BUS_REPLY_MISSING) break; /* the tail break */
        for (k = 0; k < n; k++) {
            if (outcome == BP_BUS_REPLY_OK ? ids[k] == r.id
                                           : replies[k].outcome == BP_BUS_REPLY_MISSING) {
                r.id = ids[k];
                replies[k] = r;
                break;
            }
        }
    }
    for (k = 0; k < n; k++)
        if (replies[k].outcome == BP_BUS_REPLY_OK) ok++;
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
