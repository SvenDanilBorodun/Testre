/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * Fuzz target of the provisioning passthrough (spec B, B10; core/passthrough.c): what a host may send to the servos, and
 * what a disturbed servo bus sends back. The bytes that leave are the judge: whatever reaches the bus is read again here,
 * by a rule written without looking at bp_pass_judge, and must be a PING, a READ or a WRITE of nothing but the registers
 * provisioning writes. The reply is whatever the input says, in pieces; ASan and UBSan watch the buffer it lands in.
 *
 * As a libFuzzer target, or alone: fuzz_passthrough <inputs> <seed> (test_native_passthrough.py).
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "busio.h"
#include "passthrough.h"

/* Return_Delay, Response_Status_Level, the angle limits, Max_Torque_Limit, Phase, Homing_Offset, Operating_Mode,
 * Torque_Enable (0 only) and Lock: tools/feetech_provision.py's, checked against arm_spec.py by the test. */
#ifndef ALLOWED
#error "the registers a WRITE may touch: -DALLOWED={...}"
#endif
static const uint8_t k_allowed[] = ALLOWED;

static const uint8_t *s_in; /* the servo bus's side of the input */
static size_t s_left;
static int64_t s_now;
static unsigned long s_sent, s_written, s_replies;

static void bad(const char *what)
{
    fprintf(stderr, "fuzz_passthrough: %s\n", what);
    abort();
}

static int may_write(unsigned reg, uint8_t value)
{
    size_t k;
    for (k = 0; k < sizeof k_allowed; k++)
        if (k_allowed[k] == reg) return reg != 40u || value == 0u;
    return 0;
}

static int64_t now(void *ctx)
{
    (void)ctx;
    return s_now;
}

static void bus_send(void *ctx, const uint8_t *p, size_t n)
{
    unsigned sum = 0;
    size_t k;
    (void)ctx;
    s_sent++;
    if (n < 6u || p[0] != 255u || p[1] != 255u || p[2] > 253u || p[3] + 4u != n) bad("not one whole packet to one servo");
    for (k = 2; k < n; k++) sum += p[k];
    if ((sum & 255u) != 255u) bad("a wrong checksum");
    if (p[4] == 1u) {
        if (n != 6u) bad("a PING with parameters");
    } else if (p[4] == 2u) {
        if (n != 8u) bad("a READ of another shape");
    } else if (p[4] == 3u) {
        if (n < 8u) bad("a WRITE of nothing");
        for (k = 6; k < n - 1u; k++)
            if (!may_write((unsigned)(p[5] + (k - 6u)), p[k])) bad("a WRITE beyond the registers provisioning writes");
        s_written++;
    } else {
        bad("another instruction");
    }
}

static size_t bus_recv(void *ctx, uint8_t *buf, size_t n, int64_t deadline_us, int64_t *first)
{
    size_t give = s_left > 0u ? 1u + s_in[0] % 7u : 0u;
    (void)ctx;
    (void)first;
    if (give > n) give = n;
    if (give > s_left) give = s_left;
    if (give > 0u) memcpy(buf, s_in, give);
    if (n > 0u) memset(buf + give, 0xA5, n - give); /* what was not received must not be believed, and must be ours to write */
    s_in += give;
    s_left -= give;
    s_now = give > 0u && s_now + 100 < deadline_us ? s_now + 100 : deadline_us;
    return give;
}

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    static const bp_hal_t hal = {.now_us = now, .bus_send = bus_send, .bus_recv = bus_recv};
    bp_passthrough_t m;
    bp_passthrough_reply_t *reply = malloc(sizeof *reply); /* of its own, so that ASan sees its end */
    unsigned long before = s_sent;
    uint16_t detail = 0, got;
    size_t n;
    if (reply == NULL || size < 3u) {
        free(reply);
        return 0;
    }
    memset(&m, 0, sizeof m);
    m.timeout_ms = data[0];
    m.expected_replies = data[1] & 1u;
    n = data[2];
    data += 3;
    size -= 3u;
    if (n > size) n = size;
    if (n > sizeof m.pkt) n = sizeof m.pkt;
    memcpy(m.pkt, data, n);
    if ((m.timeout_ms & 1u) != 0u && n >= 6u) { /* half of them whole again, or the checksum hides everything behind it */
        unsigned sum = 0;
        size_t k;
        m.pkt[0] = m.pkt[1] = 0xFF;
        m.pkt[3] = (uint8_t)(n - 4u);
        for (k = 2; k < n - 1u; k++) sum += m.pkt[k];
        m.pkt[n - 1u] = (uint8_t)~sum;
    }
    m.pkt_len = (uint8_t)n;
    s_in = data + n;
    s_left = size - n;
    s_now = 0;
    got = bp_pass_run(&hal, &m, reply, &detail);
    if (got != 0u && s_sent != before) bad("refused, and sent all the same");
    if (got == 0u && s_sent != before + 1u) bad("accepted, and not sent once");
    if (got == 0u && reply->n_replies != 0u) {
        const uint8_t *r = reply->bytes;
        size_t len = reply->total_len, k;
        unsigned sum = 0;
        if (len < 6u || len > BP_FBUS_OVERHEAD + BP_PASS_READ_MAX || r[0] != 255u || r[1] != 255u)
            bad("a reply that is no packet, or longer than its slot on the wire");
        for (k = 2; k < len; k++) sum += r[k];
        if ((sum & 255u) != 255u) bad("a reply with a wrong checksum");
        s_replies++;
    }
    free(reply);
    return 0;
}

#ifndef BP_LIBFUZZER
static uint32_t s_random;

static uint32_t next(void)
{
    s_random ^= s_random << 13;
    s_random ^= s_random >> 17;
    s_random ^= s_random << 5;
    return s_random;
}

/* Inputs near what matters: packets of the three instructions at registers near the allowed ones, replies cut, doubled
 * and with noise before them; and one in four that is noise alone. */
int main(int argc, char **argv)
{
    unsigned long count = argc > 1 ? strtoul(argv[1], NULL, 10) : 100000ul, k;
    uint8_t in[600];
    s_random = argc > 2 ? (uint32_t)strtoul(argv[2], NULL, 10) | 1u : 1u;
    for (k = 0; k < count; k++) {
        size_t n = 3u + next() % 400u, i, body, at;
        for (i = 0; i < n; i++) in[i] = (uint8_t)next();
        if (next() % 4u != 0u) {
            in[0] |= 1u;
            in[2] = (uint8_t)(6u + next() % 8u);
            in[3 + 2] = (uint8_t)(next() % 256u);
            in[3 + 4] = (uint8_t)(1u + next() % 4u);
            in[3 + 5] = (uint8_t)(k_allowed[next() % sizeof k_allowed] + (next() % 5u == 0u ? next() % 3u : 0u));
            if (next() % 2u != 0u) in[3 + 6] = 0;
            at = 3u + in[2] + next() % 5u;
            body = next() % 110u;
            if (at + body + 6u < sizeof in) { /* a whole reply behind a little noise */
                unsigned sum = 0;
                in[at] = in[at + 1u] = 0xFF;
                in[at + 3u] = (uint8_t)(body + 2u);
                for (i = at + 2u; i < at + body + 5u; i++) sum += in[i];
                in[at + body + 5u] = (uint8_t)~sum;
                n = at + body + 6u;
            }
        }
        LLVMFuzzerTestOneInput(in, n < sizeof in ? n : sizeof in);
    }
    printf("inputs %lu sent %lu writes %lu replies %lu\n", count, s_sent, s_written, s_replies);
    return 0;
}
#endif
