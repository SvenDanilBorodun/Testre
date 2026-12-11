/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The servo-bus codec and the register-40 rule; see fbus.h. */
#include "fbus.h"

#include <string.h>

#include "generated/bp_arm_spec.h"

/* Mutants of appendix protocol §6.4 exist only in the host mutant tests (-DBP_MUTANT=<n> with
 * -DBP_HOST_BUILD); a firmware build that defines BP_MUTANT does not compile. */
#if defined(BP_MUTANT) && !defined(BP_HOST_BUILD)
#error "BP_MUTANT is for the host mutant tests only"
#endif
#if defined(BP_MUTANT)
#define BP_MUTANT_IS(n) (BP_MUTANT == (n))
#else
#define BP_MUTANT_IS(n) 0
#endif

uint8_t bp_fbus_checksum(const uint8_t *body, size_t n)
{
    uint32_t sum = 0u;
    size_t k;
    for (k = 0; k < n; k++) sum += body[k];
    return (uint8_t)(~sum & 0xFFu);
}

uint16_t bp_fbus_get_le16(const uint8_t *p)
{
    return (uint16_t)((uint16_t)p[0] | (uint16_t)((uint16_t)p[1] << 8));
}

void bp_fbus_put_le16(uint8_t *p, uint16_t value)
{
    p[0] = (uint8_t)(value & 0xFFu);
    p[1] = (uint8_t)(value >> 8);
}

int32_t bp_fbus_decode_sm(uint16_t raw, uint8_t sign_bit)
{
    uint32_t mask;
    if (sign_bit >= 16u) return (int32_t)raw;
    mask = (uint32_t)1u << sign_bit;
    if (((uint32_t)raw & mask) != 0u) return -(int32_t)((uint32_t)raw & (mask - 1u));
    return (int32_t)raw;
}

/* ── register 40 ─────────────────────────────────────────────────────────── */
int bp_torque_enable_byte_in_span(uint8_t addr, const uint8_t *data, size_t n, uint8_t *byte)
{
    /* A SPAN test, not an address test: the goal block starts one register past 40 (41), so an
     * off-by-one in a payload would reach 40 while still looking like an ordinary goal write. */
    int32_t index = (int32_t)BP_REG_TORQUE_ENABLE - (int32_t)addr;
#if BP_MUTANT_IS(7)
    if (index >= 0 && (size_t)index <= n) { /* mutant 7: index <= len */
#else
    if (index >= 0 && (size_t)index < n) {
#endif
        *byte = data[index];
        return 1;
    }
    return 0;
}

static int safe_torque_enable_value(uint8_t value)
{
    static const uint8_t allowed[BP_SAFE_TORQUE_ENABLE_N] = BP_SAFE_TORQUE_ENABLE_INIT;
    size_t k;
    for (k = 0; k < BP_SAFE_TORQUE_ENABLE_N; k++)
        if (value == allowed[k]) return 1;
#if BP_MUTANT_IS(8) && defined(BP_VARIANT)
#if BP_VARIANT == 2
    if (value == 2u) return 1; /* mutant 8: the dropped damping value back in the bench variant */
#endif
#endif
    return 0;
}

int bp_check_safe_torque_enable(uint8_t addr, const uint8_t *data, size_t n)
{
    uint8_t byte = 0u;
    if (bp_torque_enable_byte_in_span(addr, data, n, &byte) && !safe_torque_enable_value(byte))
        return BP_FBUS_ERR_TORQUE_ENABLE;
    return BP_FBUS_OK;
}

/* ── instruction packets ─────────────────────────────────────────────────── */
static int packet_fits(size_t n_params, size_t cap)
{
    if (n_params > BP_FBUS_MAX_PARAMS) return BP_FBUS_ERR_ARG;
    if (cap < n_params + BP_FBUS_OVERHEAD) return BP_FBUS_ERR_SPACE;
    return BP_FBUS_OK;
}

static void packet_head(uint8_t *out, uint8_t id, size_t n_params, uint8_t instr)
{
    out[0] = 0xFFu;
    out[1] = 0xFFu;
    out[2] = id;
    out[3] = (uint8_t)(n_params + 2u);
    out[4] = instr;
}

static void packet_seal(uint8_t *out, size_t n_params, size_t *out_len)
{
    size_t end = 5u + n_params;
    out[end] = bp_fbus_checksum(out + 2, 3u + n_params);
    *out_len = end + 1u;
}

int bp_fbus_build_ping(uint8_t id, uint8_t *out, size_t cap, size_t *out_len)
{
    int r = packet_fits(0u, cap);
    if (r != BP_FBUS_OK) return r;
    packet_head(out, id, 0u, BP_FBUS_INSTR_PING);
    packet_seal(out, 0u, out_len);
    return BP_FBUS_OK;
}

int bp_fbus_build_read(uint8_t id, uint8_t addr, uint8_t len, uint8_t *out, size_t cap, size_t *out_len)
{
    int r = packet_fits(2u, cap);
    if (r != BP_FBUS_OK) return r;
    packet_head(out, id, 2u, BP_FBUS_INSTR_READ);
    out[5] = addr;
    out[6] = len;
    packet_seal(out, 2u, out_len);
    return BP_FBUS_OK;
}

int bp_fbus_build_write(uint8_t id, uint8_t addr, const uint8_t *data, size_t n, uint8_t *out, size_t cap,
                        size_t *out_len)
{
    int r = bp_check_safe_torque_enable(addr, data, n); /* first: nothing is framed for a refused write */
    if (r != BP_FBUS_OK) return r;
    r = packet_fits(n + 1u, cap);
    if (r != BP_FBUS_OK) return r;
    packet_head(out, id, n + 1u, BP_FBUS_INSTR_WRITE);
    out[5] = addr;
    if (n > 0u) memcpy(out + 6, data, n);
    packet_seal(out, n + 1u, out_len);
    return BP_FBUS_OK;
}

int bp_fbus_build_sync_write(uint8_t addr, uint8_t dlen, const uint8_t *ids, const uint8_t *blocks, size_t count,
                             uint8_t *out, size_t cap, size_t *out_len)
{
    size_t k, n_params, at;
    int r;
    if (count == 0u) { /* the driver sends nothing for an empty map */
        *out_len = 0u;
        return BP_FBUS_OK;
    }
    /* Every block before anything is framed: a broadcast SYNC_WRITE takes no reply, so one bad
     * byte would be both undetectable and applied to every servo at once. */
    for (k = 0; k < count; k++) {
        r = bp_check_safe_torque_enable(addr, blocks + k * dlen, dlen);
        if (r != BP_FBUS_OK) return r;
    }
    for (k = 1; k < count; k++)
        if (ids[k] <= ids[k - 1u]) return BP_FBUS_ERR_ARG;
    if (count > BP_FBUS_MAX_PARAMS) return BP_FBUS_ERR_ARG;
    n_params = 2u + count * (1u + (size_t)dlen);
    r = packet_fits(n_params, cap);
    if (r != BP_FBUS_OK) return r;
    packet_head(out, BP_FBUS_BROADCAST_ID, n_params, BP_FBUS_INSTR_SYNC_WRITE);
    out[5] = addr;
    out[6] = dlen;
    at = 7u;
    for (k = 0; k < count; k++) {
        out[at++] = ids[k];
        if (dlen > 0u) memcpy(out + at, blocks + k * dlen, dlen);
        at += dlen;
    }
    packet_seal(out, n_params, out_len);
    return BP_FBUS_OK;
}

int bp_fbus_build_sync_read(uint8_t addr, uint8_t len, const uint8_t *ids, size_t count, uint8_t *out, size_t cap,
                            size_t *out_len)
{
    int r;
    if (count > BP_FBUS_MAX_PARAMS) return BP_FBUS_ERR_ARG;
    r = packet_fits(2u + count, cap);
    if (r != BP_FBUS_OK) return r;
    packet_head(out, BP_FBUS_BROADCAST_ID, 2u + count, BP_FBUS_INSTR_SYNC_READ);
    out[5] = addr;
    out[6] = len;
    if (count > 0u) memcpy(out + 7, ids, count);
    packet_seal(out, 2u + count, out_len);
    return BP_FBUS_OK;
}

/* ── status replies ──────────────────────────────────────────────────────── */
int bp_fbus_parse_status(const uint8_t *buf, size_t n, size_t *consumed, bp_fbus_status_t *out)
{
    size_t i = 0u, np, k;
    uint8_t prev = 0u, id, len, error;
    int have_prev = 0, found = 0;
    uint32_t sum;
    /* Hunt the first FF FF over a two-byte window; the next byte is the id, even an FF. */
    while (i < n) {
        uint8_t b = buf[i++];
        if (have_prev && prev == 0xFFu && b == 0xFFu) {
            found = 1;
            break;
        }
        prev = b;
        have_prev = 1;
    }
    if (!found || n - i < 3u) {
        *consumed = n;
        return BP_FBUS_NEED_MORE;
    }
    id = buf[i];
    len = buf[i + 1u];
    error = buf[i + 2u];
    i += 3u;
    if (len < 2u || len > BP_FBUS_MAX_STATUS_LEN) {
        *consumed = i;
        return BP_FBUS_BAD_LENGTH;
    }
    if (n - i < (size_t)len - 1u) {
        *consumed = n;
        return BP_FBUS_NEED_MORE;
    }
    np = (size_t)len - 2u;
    sum = (uint32_t)id + len + error;
    for (k = 0; k < np; k++) sum += buf[i + k];
    *consumed = i + np + 1u;
    if (buf[i + np] != (uint8_t)(~sum & 0xFFu)) return BP_FBUS_BAD_CHECKSUM;
    out->id = id;
    out->error = error;
    out->n_params = (uint8_t)np;
    if (np > 0u) memcpy(out->params, buf + i, np);
    return BP_FBUS_OK;
}

size_t bp_fbus_parse_sync_read(const uint8_t *buf, size_t n, uint8_t len, size_t n_ids, bp_fbus_status_t *results,
                               size_t *consumed)
{
    bp_fbus_status_t st;
    size_t pos = 0u, count = 0u, k, j;
    for (k = 0; k < n_ids; k++) {
        size_t used = 0u;
        int r = bp_fbus_parse_status(buf + pos, n - pos, &used, &st);
        pos += used;
        if (r != BP_FBUS_OK) break; /* a missing reply ends the transaction (the driver's tail break) */
        if (st.n_params != len) continue;
        for (j = 0; j < count; j++)
            if (results[j].id == st.id) break;
        results[j] = st; /* a repeated id replaces its earlier reply in place */
        if (j == count) count++;
    }
    *consumed = pos;
    return count;
}
