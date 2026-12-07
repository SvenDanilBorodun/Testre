/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * Host checks of the C codec (spec B, B01). Built by the tests with
 * cc -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined.
 *
 *   bp_host vectors <codec_v0.json>         every case of the shared vectors; prints "N cases, M mismatches"
 *   bp_host unit                            CRC check value, the IPC and serial bounds, the golden PROBE
 *   bp_host robust <codec_v0.json> <seed> <count>
 *                                           seeded random and mutated streams through the stream and message
 *                                           decoders; prints the result digest that robust_streams.py must match
 *
 * The vector file is read by a narrow scanner, not a JSON parser: render.py writes one case
 * per line with the keys this program reads before "fields", and render.py --check holds
 * the file to that rendering.
 */
#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "bp_frame.h"
#include "generated/bp_codes.h"
#include "generated/bp_flat.h"
#include "generated/bp_msgs.h"

#define FLAT_CAP 65536u
#define STREAM_CAP 16384u

static unsigned long g_mismatches;

static void mismatch(const char *kind, const char *name, const char *what)
{
    g_mismatches++;
    fprintf(stderr, "MISMATCH %s %s: %s\n", kind, name, what);
}

/* ── file and scanner helpers ────────────────────────────────────────────── */
static char *slurp(const char *path, size_t *n)
{
    FILE *f = fopen(path, "rb");
    char *buf = NULL;
    long size;
    if (f == NULL) return NULL;
    if (fseek(f, 0, SEEK_END) != 0 || (size = ftell(f)) < 0 || fseek(f, 0, SEEK_SET) != 0) {
        fclose(f);
        return NULL;
    }
    buf = malloc((size_t)size + 1u);
    if (buf != NULL && fread(buf, 1, (size_t)size, f) != (size_t)size) {
        free(buf);
        buf = NULL;
    }
    fclose(f);
    if (buf != NULL) {
        buf[size] = '\0';
        *n = (size_t)size;
    }
    return buf;
}

static const char *find(const char *from, const char *to, const char *needle)
{
    size_t k = strlen(needle);
    const char *p;
    for (p = from; p + k <= to; p++) {
        if (memcmp(p, needle, k) == 0) return p;
    }
    return NULL;
}

/* The string value of "key" inside [from, to): *s and *len, or 0 when absent. */
static int get_str(const char *from, const char *to, const char *key, const char **s, size_t *len)
{
    char pattern[64];
    const char *p, *q;
    snprintf(pattern, sizeof pattern, "\"%s\": \"", key);
    p = find(from, to, pattern);
    if (p == NULL) return 0;
    p += strlen(pattern);
    q = memchr(p, '"', (size_t)(to - p));
    if (q == NULL) return 0;
    *s = p;
    *len = (size_t)(q - p);
    return 1;
}

static int get_int(const char *from, const char *to, const char *key, long long *v)
{
    char pattern[64];
    const char *p;
    char *end;
    snprintf(pattern, sizeof pattern, "\"%s\": ", key);
    p = find(from, to, pattern);
    if (p == NULL) return 0;
    errno = 0;
    *v = strtoll(p + strlen(pattern), &end, 10);
    return errno == 0 && end != p + strlen(pattern);
}

static int hexval(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

/* Hex text → a malloc'ed buffer (at least one byte, so an empty value is a valid pointer). */
static uint8_t *unhex(const char *s, size_t len, size_t *n)
{
    uint8_t *out;
    size_t i;
    if (len % 2u != 0u) return NULL;
    out = malloc(len / 2u + 1u);
    if (out == NULL) return NULL;
    for (i = 0; i < len / 2u; i++) {
        int hi = hexval(s[2u * i]), lo = hexval(s[2u * i + 1u]);
        if (hi < 0 || lo < 0) {
            free(out);
            return NULL;
        }
        out[i] = (uint8_t)(hi * 16 + lo);
    }
    *n = len / 2u;
    return out;
}

static uint8_t *get_hex(const char *from, const char *to, const char *key, size_t *n)
{
    const char *s;
    size_t len;
    if (!get_str(from, to, key, &s, &len)) return NULL;
    return unhex(s, len, n);
}

/* ── one case at a time ──────────────────────────────────────────────────── */
typedef struct {
    const char *start, *lim, *end;
    char kind[24], name[64];
} vcase_t;

static int next_case(const char **cursor, const char *file_end, vcase_t *c)
{
    static const char tag[] = "{\"kind\": \"";
    const char *p = find(*cursor, file_end, tag), *next, *fields, *s;
    size_t len;
    if (p == NULL) return 0;
    next = find(p + 1, file_end, "\n{\"kind\": \"");
    c->start = p;
    c->end = next ? next : file_end;
    fields = find(p, c->end, "\"fields\": ");
    c->lim = fields ? fields : c->end;
    c->kind[0] = c->name[0] = '\0';
    if (get_str(c->start, c->lim, "kind", &s, &len) && len < sizeof c->kind) {
        memcpy(c->kind, s, len);
        c->kind[len] = '\0';
    }
    if (get_str(c->start, c->lim, "name", &s, &len) && len < sizeof c->name) {
        memcpy(c->name, s, len);
        c->name[len] = '\0';
    } else {
        long long drop;
        if (get_int(c->start, c->lim, "drop", &drop)) snprintf(c->name, sizeof c->name, "drop_%lld", drop);
    }
    *cursor = c->end;
    return 1;
}

static int same(const uint8_t *a, size_t an, const uint8_t *b, size_t bn)
{
    return an == bn && (an == 0u || memcmp(a, b, an) == 0);
}

static void check_crc(const vcase_t *c)
{
    size_t n = 0;
    uint8_t *data = get_hex(c->start, c->lim, "data", &n);
    const char *s;
    size_t len;
    unsigned long want;
    if (data == NULL || !get_str(c->start, c->lim, "crc", &s, &len)) {
        mismatch(c->kind, c->name, "unreadable case");
        free(data);
        return;
    }
    want = strtoul(s, NULL, 16);
    if (bp_crc32(data, n) != (uint32_t)want) mismatch(c->kind, c->name, "crc32 differs");
    free(data);
}

static void check_cobs(const vcase_t *c, int reject)
{
    size_t n = 0, en = 0, got = 0;
    uint8_t *data = reject ? NULL : get_hex(c->start, c->lim, "data", &n);
    uint8_t *enc = get_hex(c->start, c->lim, "enc", &en);
    uint8_t buf[2048];
    if (enc == NULL || (!reject && data == NULL)) {
        mismatch(c->kind, c->name, "unreadable case");
    } else if (reject) {
        if (bp_cobs_decode(enc, en, buf, sizeof buf, &got) == 0) mismatch(c->kind, c->name, "accepted");
    } else {
        if (bp_cobs_encode(data, n, buf, sizeof buf, &got) != 0 || !same(buf, got, enc, en))
            mismatch(c->kind, c->name, "encoding differs");
        if (bp_cobs_decode(enc, en, buf, sizeof buf, &got) != 0 || !same(buf, got, data, n))
            mismatch(c->kind, c->name, "decoding differs");
    }
    free(data);
    free(enc);
}

static void check_frame_reject(const vcase_t *c)
{
    size_t en = 0, i;
    long long reason;
    uint8_t *enc = get_hex(c->start, c->lim, "enc", &en);
    uint8_t body[2048];
    bp_packet_t pkt;
    bp_stream_t *s = malloc(sizeof *s);
    int last = BP_STREAM_NONE;
    if (enc == NULL || s == NULL || !get_int(c->start, c->lim, "reason", &reason)) {
        mismatch(c->kind, c->name, "unreadable case");
    } else {
        if (bp_frame_decode(enc, en, body, sizeof body, &pkt) != (int)reason) mismatch(c->kind, c->name, "reason");
        bp_stream_init(s);
        for (i = 0; i < en; i++) last = bp_stream_push(s, enc[i], &pkt);
        last = bp_stream_push(s, 0u, &pkt);
        if (last != -(int)reason || s->bad_frames != 1u) mismatch(c->kind, c->name, "stream reason");
    }
    free(enc);
    free(s);
}

static void check_board_msg(const vcase_t *c, uint8_t type, long long seq)
{
    size_t pn = 0, fn = 0, got = 0, i, flen = 0;
    uint8_t *payload = get_hex(c->start, c->lim, "payload", &pn);
    uint8_t *frame = get_hex(c->start, c->lim, "frame", &fn);
    const char *flat;
    uint8_t out[2048];
    char *text = malloc(FLAT_CAP);
    bp_msg_t *m = malloc(sizeof *m), *m2 = malloc(sizeof *m2);
    bp_stream_t *s = malloc(sizeof *s);
    bp_packet_t pkt;
    int r, frames = 0;
    if (payload == NULL || frame == NULL || text == NULL || m == NULL || m2 == NULL || s == NULL ||
        !get_str(c->start, c->lim, "flat", &flat, &flen)) {
        mismatch(c->kind, c->name, "unreadable case");
        goto done;
    }
    if ((r = bp_msg_decode(type, payload, pn, m)) != BP_MSG_OK) {
        mismatch(c->kind, c->name, "decode refused");
        goto done;
    }
    r = bp_msg_flat(m, text, FLAT_CAP);
    if (r < 0 || (size_t)r != flen || memcmp(text, flat, flen) != 0) mismatch(c->kind, c->name, "flat differs");
    if (bp_msg_encode(m, out, sizeof out, &got) != BP_MSG_OK || !same(out, got, payload, pn))
        mismatch(c->kind, c->name, "re-encoding differs");
    if (bp_frame_encode(type, (uint16_t)seq, payload, pn, out, sizeof out, &got) != 0 || !same(out, got, frame, fn))
        mismatch(c->kind, c->name, "frame differs");
    bp_stream_init(s);
    for (i = 0; i < fn; i++) {
        r = bp_stream_push(s, frame[i], &pkt);
        if (r == BP_STREAM_FRAME) {
            frames++;
            if (pkt.type != type || pkt.seq != (uint16_t)seq || !same(pkt.payload, pkt.len, payload, pn))
                mismatch(c->kind, c->name, "stream decode differs");
            if (bp_msg_decode(pkt.type, pkt.payload, pkt.len, m2) != BP_MSG_OK)
                mismatch(c->kind, c->name, "stream message refused");
        } else if (r < 0) {
            mismatch(c->kind, c->name, "stream dropped the frame");
        }
    }
    if (frames != 1) mismatch(c->kind, c->name, "stream frame count");
done:
    free(payload);
    free(frame);
    free(text);
    free(m);
    free(m2);
    free(s);
}

static void check_ipc_msg(const vcase_t *c, uint8_t type, long long seq)
{
    size_t pn = 0, bn = 0, got = 0;
    uint8_t *payload = get_hex(c->start, c->lim, "payload", &pn);
    uint8_t *body = get_hex(c->start, c->lim, "body", &bn);
    uint8_t *out = malloc(bn + 1u);
    bp_packet_t pkt;
    if (payload == NULL || body == NULL || out == NULL) {
        mismatch(c->kind, c->name, "unreadable case");
    } else {
        if (bp_ipc_decode(body, bn, &pkt) != 0 || pkt.type != type || pkt.seq != (uint16_t)seq ||
            !same(pkt.payload, pkt.len, payload, pn))
            mismatch(c->kind, c->name, "ipc decode differs");
        if (bp_ipc_encode(type, (uint16_t)seq, payload, pn, out, bn, &got) != 0 || !same(out, got, body, bn))
            mismatch(c->kind, c->name, "ipc encoding differs");
    }
    free(payload);
    free(body);
    free(out);
}

static void check_msg_reject(const vcase_t *c)
{
    size_t pn = 0;
    long long type, reason;
    uint8_t *payload = get_hex(c->start, c->lim, "payload", &pn);
    bp_msg_t *m = malloc(sizeof *m);
    if (payload == NULL || m == NULL || !get_int(c->start, c->lim, "type", &type) ||
        !get_int(c->start, c->lim, "reason", &reason)) {
        mismatch(c->kind, c->name, "unreadable case");
    } else if (bp_msg_decode((uint8_t)type, payload, pn, m) != (int)reason) {
        mismatch(c->kind, c->name, "reason");
    }
    free(payload);
    free(m);
}

static void check_ipc_reject(const vcase_t *c)
{
    size_t bn = 0;
    long long reason;
    uint8_t *body = get_hex(c->start, c->lim, "body", &bn);
    bp_packet_t pkt;
    if (body == NULL || !get_int(c->start, c->lim, "reason", &reason)) {
        mismatch(c->kind, c->name, "unreadable case");
    } else if (bp_ipc_decode(body, bn, &pkt) != (int)reason) {
        mismatch(c->kind, c->name, "reason");
    }
    free(body);
}

static void check_dfu_resume(const vcase_t *c)
{
    size_t pn = 0, got = 0;
    long long drop;
    uint8_t *payload = get_hex(c->start, c->lim, "payload", &pn);
    uint8_t out[16];
    bp_msg_t m;
    if (payload == NULL || !get_int(c->start, c->lim, "drop", &drop)) {
        mismatch(c->kind, c->name, "unreadable case");
    } else if (bp_msg_decode(BP_TYPE_ACK, payload, pn, &m) != BP_MSG_OK) {
        mismatch(c->kind, c->name, "ACK refused");
    } else {
        uint32_t bytes_written = (uint32_t)drop * 512u;
        if (m.u.ack.result != BP_CODE_DFU_OFFSET) mismatch(c->kind, c->name, "not dfu_offset");
        if ((uint32_t)m.u.ack.detail * 512u != bytes_written) mismatch(c->kind, c->name, "detail * 512 != bytes_written");
        if (bp_msg_encode(&m, out, sizeof out, &got) != BP_MSG_OK || !same(out, got, payload, pn))
            mismatch(c->kind, c->name, "re-encoding differs");
    }
    free(payload);
}

static int run_vectors(const char *path)
{
    size_t n = 0;
    char *text = slurp(path, &n);
    const char *cursor;
    vcase_t c;
    unsigned long cases = 0, msgs = 0, ipcs = 0, drops = 0;
    if (text == NULL) {
        fprintf(stderr, "cannot read %s\n", path);
        return 2;
    }
    cursor = text;
    while (next_case(&cursor, text + n, &c)) {
        long long type = -1, seq = 0;
        cases++;
        if (strcmp(c.kind, "crc") == 0) {
            check_crc(&c);
        } else if (strcmp(c.kind, "cobs") == 0) {
            check_cobs(&c, 0);
        } else if (strcmp(c.kind, "cobs_reject") == 0) {
            check_cobs(&c, 1);
        } else if (strcmp(c.kind, "frame_reject") == 0) {
            check_frame_reject(&c);
        } else if (strcmp(c.kind, "msg") == 0) {
            if (!get_int(c.start, c.lim, "type", &type) || !get_int(c.start, c.lim, "seq", &seq)) {
                mismatch(c.kind, c.name, "unreadable case");
            } else if (type < 0x80) {
                msgs++;
                check_board_msg(&c, (uint8_t)type, seq);
            } else {
                ipcs++;
                check_ipc_msg(&c, (uint8_t)type, seq);
            }
        } else if (strcmp(c.kind, "msg_reject") == 0) {
            check_msg_reject(&c);
        } else if (strcmp(c.kind, "ipc_reject") == 0) {
            check_ipc_reject(&c);
        } else if (strcmp(c.kind, "dfu_resume") == 0) {
            drops++;
            check_dfu_resume(&c);
        } else {
            mismatch(c.kind, c.name, "unknown case kind");
        }
    }
    free(text);
    printf("%lu cases (%lu board messages, %lu IPC bodies, %lu dfu_resume), %lu mismatches\n", cases, msgs, ipcs, drops,
           g_mismatches);
    return g_mismatches == 0u && cases > 0u ? 0 : 1;
}

/* ── unit ────────────────────────────────────────────────────────────────── */
static unsigned long g_checks;

static void check(int ok, const char *what)
{
    g_checks++;
    if (!ok) mismatch("unit", what, "failed");
}

static int run_unit(void)
{
    static const uint8_t golden[] = {0x00, 0x03, 0x01, 0x01, 0x01, 0x02, 0x04, 0x09, 0x45,
                                     0x44, 0x42, 0x50, 0x7d, 0xa4, 0xdf, 0xf2, 0x00};
    const size_t big = BP_IPC_MAX_PAYLOAD;
    uint8_t *payload = malloc(big + 1u);
    uint8_t *body = malloc(big + 1u + BP_IPC_HEADER_SIZE + BP_CRC_SIZE);
    uint8_t wire[2048], enc[2048], raw[1100], scratch[2048];
    size_t got = 0, i, n = 0;
    uint32_t crc;
    bp_packet_t pkt;
    bp_msg_t m;
    bp_stream_t *s = malloc(sizeof *s);
    int r = BP_STREAM_NONE;
    if (payload == NULL || body == NULL || s == NULL) return 2;

    check(bp_crc32((const uint8_t *)"123456789", 9u) == 0xCBF43926u, "crc32 check value");
    check(bp_crc32_update(bp_crc32((const uint8_t *)"1234", 4u), (const uint8_t *)"56789", 5u) == 0xCBF43926u,
          "crc32 continues");

    /* IPC: 1 048 576 payload bytes round-trip, 1 048 577 are refused both ways (FX-A7). */
    for (i = 0; i < big + 1u; i++) payload[i] = (uint8_t)(i * 7u + 3u);
    check(bp_ipc_encode(0x83, 9, payload, big, body, big + 12u, &got) == 0 && got == big + 12u, "ipc 1 MiB encode");
    check(bp_ipc_decode(body, got, &pkt) == 0 && pkt.type == 0x83 && pkt.seq == 9 && pkt.len == big &&
              memcmp(pkt.payload, payload, big) == 0,
          "ipc 1 MiB decode");
    check(bp_ipc_encode(0x83, 9, payload, big + 1u, body, big + 13u, &got) == BP_FRAME_REJECT_TOO_LONG,
          "ipc 1 MiB + 1 refused by the encoder");
    body[0] = BP_IPC_FVER;
    body[1] = 0x83;
    body[2] = 9;
    body[3] = 0;
    body[4] = (uint8_t)((big + 1u) & 0xFFu);
    body[5] = (uint8_t)(((big + 1u) >> 8) & 0xFFu);
    body[6] = (uint8_t)(((big + 1u) >> 16) & 0xFFu);
    body[7] = (uint8_t)(((big + 1u) >> 24) & 0xFFu);
    memcpy(body + BP_IPC_HEADER_SIZE, payload, big + 1u);
    crc = bp_crc32(body, BP_IPC_HEADER_SIZE + big + 1u);
    for (i = 0; i < 4u; i++) body[BP_IPC_HEADER_SIZE + big + 1u + i] = (uint8_t)((crc >> (8u * i)) & 0xFFu);
    check(bp_ipc_decode(body, BP_IPC_HEADER_SIZE + big + 1u + BP_CRC_SIZE, &pkt) == BP_FRAME_REJECT_TOO_LONG,
          "ipc 1 MiB + 1 refused by the decoder");

    /* Serial: at most BP_MAX_PAYLOAD (1024) payload bytes, both ways. */
    check(bp_frame_encode(0x07, 1, payload, 1024u, wire, sizeof wire, &got) == 0, "serial 1024 encodes");
    check(bp_frame_encode(0x07, 1, payload, 1025u, wire, sizeof wire, &got) == BP_FRAME_REJECT_TOO_LONG,
          "serial 1025 refused by the encoder");
    raw[0] = BP_FVER;
    raw[1] = 0x07;
    raw[2] = 1;
    raw[3] = 0;
    raw[4] = (uint8_t)(1025u & 0xFFu);
    raw[5] = (uint8_t)(1025u >> 8);
    for (i = 0; i < 1025u; i++) raw[BP_HEADER_SIZE + i] = (uint8_t)(1u + i % 255u);
    crc = bp_crc32(raw, BP_HEADER_SIZE + 1025u);
    /* raw holds 1100 bytes: the CRC goes into a copy that is long enough. */
    memcpy(scratch, raw, BP_HEADER_SIZE + 1025u);
    for (i = 0; i < 4u; i++) scratch[BP_HEADER_SIZE + 1025u + i] = (uint8_t)((crc >> (8u * i)) & 0xFFu);
    check(bp_cobs_encode(scratch, BP_HEADER_SIZE + 1025u + BP_CRC_SIZE, enc, sizeof enc, &n) == 0 && n <= 1100u,
          "an over-long body fits the stream buffer");
    check(bp_frame_decode(enc, n, scratch, sizeof scratch, &pkt) == BP_FRAME_REJECT_TOO_LONG,
          "serial 1025 refused by the decoder");
    bp_stream_init(s);
    for (i = 0; i < n; i++) r = bp_stream_push(s, enc[i], &pkt);
    r = bp_stream_push(s, 0u, &pkt);
    check(r == -BP_FRAME_REJECT_TOO_LONG && s->bad_frames == 1u, "serial 1025 refused by the stream decoder");

    /* Overflow: 1100 bytes fit, the 1101st overflows; the next delimiter ends the discard. */
    bp_stream_init(s);
    r = BP_STREAM_NONE;
    for (i = 0; i < BP_MAX_ENCODED; i++) {
        if (bp_stream_push(s, 0x07u, &pkt) != BP_STREAM_NONE) r = -1;
    }
    check(r == BP_STREAM_NONE && s->overflows == 0u, "1100 encoded bytes fit");
    check(bp_stream_push(s, 0x07u, &pkt) == -BP_FRAME_REJECT_OVERFLOW && s->overflows == 1u, "overflow at 1101");
    check(bp_stream_push(s, 0x07u, &pkt) == BP_STREAM_NONE, "discarding");
    check(bp_stream_push(s, 0x00u, &pkt) == BP_STREAM_NONE, "the delimiter ends the discard");

    /* The golden PROBE frame (appendix protocol §1). */
    memset(&m, 0, sizeof m);
    m.type = BP_TYPE_PROBE;
    memcpy(m.u.probe.magic, "EDBP", 4u);
    check(bp_msg_encode(&m, raw, sizeof raw, &n) == BP_MSG_OK && n == 4u, "PROBE payload");
    wire[0] = 0u;
    check(bp_frame_encode(BP_TYPE_PROBE, 0, raw, n, wire + 1, sizeof wire - 1u, &got) == 0 &&
              same(wire, got + 1u, golden, sizeof golden),
          "golden PROBE wire bytes");
    for (i = 0; i < sizeof golden; i++) check(golden[i] != 0xFFu, "no 0xFF in the PROBE");

    /* The ACK deadline rule of PASSTHROUGH is its own timeout + 100 ms (FX-A3). */
    memset(&m, 0, sizeof m);
    m.type = BP_TYPE_PASSTHROUGH;
    m.u.passthrough.timeout_ms = 250;
    check(bp_ack_deadline_ms(&m) == 350u, "PASSTHROUGH deadline");
    m.type = BP_TYPE_DFU_BEGIN;
    check(bp_ack_deadline_ms(&m) == 5000u, "DFU_BEGIN deadline");

    free(payload);
    free(body);
    free(s);
    printf("unit: %lu checks, %lu failures\n", g_checks, g_mismatches);
    return g_mismatches == 0u ? 0 : 1;
}

/* ── robust: seeded streams (the twin of native/firmware/host/robust_streams.py) ── */
static uint64_t g_rng;

static uint64_t rnext(void)
{
    uint64_t z;
    g_rng += 0x9E3779B97F4A7C15ull;
    z = g_rng;
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}

typedef struct {
    uint8_t b[STREAM_CAP];
    size_t n;
} sbuf_t;

static void s_put(sbuf_t *s, uint8_t v)
{
    if (s->n < STREAM_CAP) s->b[s->n++] = v;
}

static void s_rand_bytes(uint8_t *out, size_t len)
{
    size_t i = 0, k;
    while (i < len) {
        uint64_t r = rnext();
        for (k = 0; k < 8u && i < len; k++) out[i++] = (uint8_t)((r >> (8u * k)) & 0xFFu);
    }
}

static void s_mutate(sbuf_t *s)
{
    size_t n = s->n, pos, a, len, k;
    uint64_t op;
    uint8_t chunk[16];
    if (n == 0u) {
        s_put(s, (uint8_t)(rnext() & 0xFFu));
        return;
    }
    op = rnext() % 6u;
    if (op == 0u) {
        uint8_t x;
        pos = (size_t)(rnext() % n);
        x = (uint8_t)(1u + rnext() % 255u);
        s->b[pos] ^= x;
    } else if (op == 1u) {
        pos = (size_t)(rnext() % n);
        s->b[pos] = 0u;
    } else if (op == 2u) {
        uint8_t v;
        pos = (size_t)(rnext() % (n + 1u));
        v = (uint8_t)(rnext() & 0xFFu);
        if (n < STREAM_CAP) {
            memmove(s->b + pos + 1u, s->b + pos, n - pos);
            s->b[pos] = v;
            s->n++;
        }
    } else if (op == 3u) {
        pos = (size_t)(rnext() % n);
        memmove(s->b + pos, s->b + pos + 1u, n - pos - 1u);
        s->n--;
    } else if (op == 4u) {
        pos = (size_t)(rnext() % (n + 1u));
        s->n = pos;
    } else {
        size_t room;
        a = (size_t)(rnext() % n);
        room = n - a < 16u ? n - a : 16u;
        len = 1u + (size_t)(rnext() % room);
        memcpy(chunk, s->b + a, len);
        pos = (size_t)(rnext() % (n + 1u));
        if (n + len <= STREAM_CAP) {
            memmove(s->b + pos + len, s->b + pos, n - pos);
            for (k = 0; k < len; k++) s->b[pos + k] = chunk[k];
            s->n += len;
        }
    }
}

typedef struct {
    uint8_t *data;
    size_t n;
} frame_ref_t;

static void make_stream(sbuf_t *s, const frame_ref_t *pool, size_t np)
{
    uint64_t mode = rnext() % 8u;
    uint8_t tmp[2048], enc[2048];
    size_t i, len, n = 0;
    s->n = 0;
    if (mode == 0u) {
        len = (size_t)(rnext() % 96u);
        s_rand_bytes(tmp, len);
        for (i = 0; i < len; i++) s_put(s, tmp[i] % 8u == 0u ? 0u : tmp[i]);
    } else if (mode == 1u) {
        uint64_t r = rnext();
        uint8_t v = (uint8_t)(1u + (r >> 8) % 255u);
        len = 1090u + (size_t)(r % 40u);
        for (i = 0; i < len; i++) s_put(s, v);
        if (rnext() % 2u != 0u) {
            const frame_ref_t *f = &pool[rnext() % np];
            for (i = 0; i < f->n; i++) s_put(s, f->data[i]);
        }
    } else if (mode <= 4u) {
        uint64_t k, j, m;
        if (rnext() % 2u != 0u) s_put(s, 0u);
        k = 1u + rnext() % 3u;
        for (j = 0; j < k; j++) {
            const frame_ref_t *f = &pool[rnext() % np];
            for (i = 0; i < f->n; i++) s_put(s, f->data[i]);
        }
        m = (mode - 2u) + rnext() % 2u;
        for (j = 0; j < m; j++) s_mutate(s);
    } else if (mode == 5u) {
        uint8_t type = bp_msg_types[rnext() % bp_msg_types_count];
        size_t base = bp_msg_min_size(type);
        uint64_t r = rnext() % 4u;
        uint16_t seq;
        if (r == 0u) {
            len = base;
        } else if (r == 1u) {
            len = base + (size_t)(rnext() % 40u);
        } else if (r == 2u) {
            len = (size_t)(rnext() % (base + 2u));
        } else {
            len = base + 16u * (size_t)(rnext() % 4u);
        }
        if (len > BP_MAX_PAYLOAD) len = BP_MAX_PAYLOAD;
        s_rand_bytes(tmp, len);
        seq = (uint16_t)(rnext() & 0xFFFFu);
        if (bp_frame_encode(type, seq, tmp, len, enc, sizeof enc, &n) == 0) {
            for (i = 0; i < n; i++) s_put(s, enc[i]);
        }
        if (rnext() % 4u == 0u) s_mutate(s);
    } else if (mode == 6u) {
        len = (size_t)(rnext() % 40u);
        s_rand_bytes(tmp, len);
        if (bp_cobs_encode(tmp, len, enc, sizeof enc, &n) == 0) {
            for (i = 0; i < n; i++) s_put(s, enc[i]);
        }
        s_put(s, 0u);
    } else {
        /* A CRC-valid body with a random header: framing version, type and length field. */
        uint32_t crc;
        uint16_t seq, field;
        uint8_t fver, type;
        len = rnext() % 16u == 0u ? 1025u + (size_t)(rnext() % 8u) : (size_t)(rnext() % 30u);
        fver = (uint8_t)(rnext() % 3u);
        type = (uint8_t)(rnext() & 0xFFu);
        seq = (uint16_t)(rnext() & 0xFFFFu);
        field = (uint16_t)(len + (rnext() % 8u == 0u ? 1u : 0u));
        tmp[0] = fver;
        tmp[1] = type;
        tmp[2] = (uint8_t)(seq & 0xFFu);
        tmp[3] = (uint8_t)(seq >> 8);
        tmp[4] = (uint8_t)(field & 0xFFu);
        tmp[5] = (uint8_t)(field >> 8);
        s_rand_bytes(tmp + 6, len);
        crc = bp_crc32(tmp, len + 6u);
        for (i = 0; i < 4u; i++) tmp[len + 6u + i] = (uint8_t)((crc >> (8u * i)) & 0xFFu);
        if (bp_cobs_encode(tmp, len + 10u, enc, sizeof enc, &n) == 0) {
            for (i = 0; i < n; i++) s_put(s, enc[i]);
        }
        s_put(s, 0u);
    }
}

typedef struct {
    unsigned long frames, msgs_ok, overflows, violations;
    unsigned long frame_rejects[8], msg_rejects[4];
} robust_stats_t;

static uint32_t digest_bytes(uint32_t d, const uint8_t *p, size_t n)
{
    return bp_crc32_update(d, p, n);
}

static int run_robust(const char *path, uint64_t seed, unsigned long count)
{
    size_t n = 0, np = 0, cap = 0;
    char *text = slurp(path, &n);
    const char *cursor;
    vcase_t c;
    frame_ref_t *pool = NULL;
    sbuf_t *s = malloc(sizeof *s);
    bp_stream_t *st = malloc(sizeof *st);
    bp_msg_t *m = malloc(sizeof *m);
    char *flat = malloc(FLAT_CAP);
    uint8_t rec[2048], out[2048];
    robust_stats_t stats;
    uint32_t digest = 0;
    unsigned long k;
    if (text == NULL || s == NULL || st == NULL || m == NULL || flat == NULL) return 2;
    memset(&stats, 0, sizeof stats);
    cursor = text;
    while (next_case(&cursor, text + n, &c)) {
        long long type;
        if (strcmp(c.kind, "msg") != 0 || !get_int(c.start, c.lim, "type", &type) || type >= 0x80) continue;
        if (np == cap) {
            cap = cap ? 2u * cap : 64u;
            pool = realloc(pool, cap * sizeof *pool);
            if (pool == NULL) return 2;
        }
        pool[np].data = get_hex(c.start, c.lim, "frame", &pool[np].n);
        if (pool[np].data == NULL) return 2;
        np++;
    }
    if (np == 0u) return 2;
    g_rng = seed;
    for (k = 0; k < count; k++) {
        size_t i;
        uint8_t head[13];
        make_stream(s, pool, np);
        bp_stream_init(st);
        for (i = 0; i < s->n; i++) {
            bp_packet_t pkt;
            int r = bp_stream_push(st, s->b[i], &pkt);
            if (r == BP_STREAM_FRAME) {
                size_t got = 0, rl = 0;
                int mr;
                stats.frames++;
                if (bp_frame_encode(pkt.type, pkt.seq, pkt.payload, pkt.len, out, sizeof out, &got) != 0 ||
                    got != st->last_n + 1u || memcmp(out, st->enc, st->last_n) != 0 || out[got - 1u] != 0u)
                    stats.violations++;
                rec[rl++] = 'F';
                rec[rl++] = pkt.type;
                rec[rl++] = (uint8_t)(pkt.seq & 0xFFu);
                rec[rl++] = (uint8_t)(pkt.seq >> 8);
                rec[rl++] = (uint8_t)(pkt.len & 0xFFu);
                rec[rl++] = (uint8_t)(pkt.len >> 8);
                memcpy(rec + rl, pkt.payload, pkt.len);
                rl += pkt.len;
                mr = bp_msg_decode(pkt.type, pkt.payload, pkt.len, m);
                rec[rl++] = (uint8_t)mr;
                digest = digest_bytes(digest, rec, rl);
                if (mr == BP_MSG_OK) {
                    int fl = bp_msg_flat(m, flat, FLAT_CAP);
                    size_t min = bp_msg_min_size(pkt.type);
                    stats.msgs_ok++;
                    if (fl < 0) {
                        stats.violations++;
                    } else {
                        digest = digest_bytes(digest, (const uint8_t *)flat, (size_t)fl);
                    }
                    if (bp_msg_encode(m, out, sizeof out, &got) != BP_MSG_OK || got > pkt.len ||
                        memcmp(out, pkt.payload, got) != 0 || got < min)
                        stats.violations++;
                    /* Only an extensible message may carry bytes the codec ignores. */
                    if (got != pkt.len && pkt.type != BP_TYPE_HELLO_ACK && pkt.type != BP_TYPE_STATE &&
                        pkt.type != BP_TYPE_HEALTH && pkt.type != BP_TYPE_EVENT)
                        stats.violations++;
                } else if (mr >= 1 && mr <= 3) {
                    stats.msg_rejects[mr]++;
                } else {
                    stats.violations++;
                }
            } else if (r < 0) {
                rec[0] = (uint8_t)(r == -BP_FRAME_REJECT_OVERFLOW ? 'O' : 'R');
                rec[1] = (uint8_t)(-r);
                digest = digest_bytes(digest, rec, r == -BP_FRAME_REJECT_OVERFLOW ? 1u : 2u);
                if (-r >= 1 && -r <= 7) stats.frame_rejects[-r]++;
                if (r == -BP_FRAME_REJECT_OVERFLOW) stats.overflows++;
            }
        }
        head[0] = 'E';
        for (i = 0; i < 4u; i++) {
            head[1u + i] = (uint8_t)((st->frames >> (8u * i)) & 0xFFu);
            head[5u + i] = (uint8_t)((st->bad_frames >> (8u * i)) & 0xFFu);
            head[9u + i] = (uint8_t)((st->overflows >> (8u * i)) & 0xFFu);
        }
        digest = digest_bytes(digest, head, 13u);
    }
    printf("streams=%lu digest=%08" PRIx32 " frames=%lu msgs_ok=%lu overflows=%lu violations=%lu", count, digest,
           stats.frames, stats.msgs_ok, stats.overflows, stats.violations);
    printf(" frame_rejects=%lu,%lu,%lu,%lu,%lu,%lu msg_rejects=%lu,%lu,%lu\n", stats.frame_rejects[1],
           stats.frame_rejects[2], stats.frame_rejects[3], stats.frame_rejects[4], stats.frame_rejects[5],
           stats.frame_rejects[6], stats.msg_rejects[1], stats.msg_rejects[2], stats.msg_rejects[3]);
    for (k = 0; k < np; k++) free(pool[k].data);
    free(pool);
    free(text);
    free(s);
    free(st);
    free(m);
    free(flat);
    return stats.violations == 0u ? 0 : 1;
}

int main(int argc, char **argv)
{
    if (argc == 3 && strcmp(argv[1], "vectors") == 0) return run_vectors(argv[2]);
    if (argc == 2 && strcmp(argv[1], "unit") == 0) return run_unit();
    if (argc == 5 && strcmp(argv[1], "robust") == 0)
        return run_robust(argv[2], (uint64_t)strtoull(argv[3], NULL, 0), strtoul(argv[4], NULL, 10));
    fprintf(stderr, "usage: bp_host vectors <json> | unit | robust <json> <seed> <count>\n");
    return 2;
}
