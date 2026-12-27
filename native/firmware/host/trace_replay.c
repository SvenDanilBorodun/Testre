/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * Replays a soft-board trace (*.bptrace, written by native/devboard/edubotics_devboard/softboard.py) in
 * the sanitised build of the same core (spec B, B08 acceptance 9). Built by
 * hostbuild.build_replay with -fsanitize=address,undefined.
 *
 *   trace_replay <file.bptrace>
 *
 * The trace holds every top-level call the soft board made into libbpkernel — I (a reset: boot_id,
 * boot_count, reset_reason, attach, the two words kept across it, the tick of the counter that runs through it), R (link bytes), K (a bus tick), H (the link task held up or
 * released), M (a sample of the bus monitor; E after it: its verdict) — and every HAL call the core made
 * during it, with its inputs and outputs: N (the time it was given), O (the IO0 level), P (that counter), V (a bus read:
 * the bytes asked for, the deadline, the bytes and the first byte's time it got), S (bytes it sent on the
 * bus), W (bytes it wrote on the link), F (bytes the link had no room for). The replay makes the same
 * top-level calls, answers every input from the trace, and requires every output (the order and kind of every HAL call, each S and W byte
 * for byte, each V's request) to be the recorded one. Prints "replay records=<n> calls=<n> ok" (exit 0)
 * or the first difference (exit 1).
 */
#define _POSIX_C_SOURCE 200809L /* getline, strdup */

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "softboard_glue.h"

typedef struct {
    char kind;
    char *rest; /* the record's text after the kind and one space */
} record_t;

static record_t *g_rec;
static size_t g_n, g_at;
static unsigned long g_calls;

_Noreturn static void fail(const char *what)
{
    fprintf(stderr, "replay: record %zu: %s\n", g_at + 1u, what);
    exit(1);
}

static record_t *expect(char kind)
{
    char msg[64];
    if (g_at >= g_n) fail("the trace ended, the core made another HAL call");
    if (g_rec[g_at].kind != kind) {
        snprintf(msg, sizeof msg, "the core made a %c call, the trace has %c", kind, g_rec[g_at].kind);
        fail(msg);
    }
    return &g_rec[g_at++];
}

static size_t unhex(const char *s, uint8_t *out, size_t cap)
{
    size_t n = 0;
    if (s[0] == '-' && (s[1] == '\0' || s[1] == ' ')) return 0; /* "-": no bytes */
    while (s[0] && s[1] && s[0] != ' ') {
        unsigned v;
        if (n >= cap || sscanf(s, "%2x", &v) != 1) fail("bad hex");
        out[n++] = (uint8_t)v;
        s += 2;
    }
    return n;
}

static void compare_bytes(char kind, const uint8_t *data, size_t n)
{
    static uint8_t want[8192];
    record_t *r = expect(kind);
    size_t m = unhex(r->rest, want, sizeof want);
    if (m != n || memcmp(want, data, n) != 0) fail(kind == 'S' ? "the bus bytes differ" : "the link bytes differ");
}

static int64_t hal_now(void)
{
    g_calls++;
    return strtoll(expect('N')->rest, NULL, 10);
}

static int hal_link_write(const uint8_t *data, size_t n)
{
    char kind = g_at < g_n && g_rec[g_at].kind == 'F' ? 'F' : 'W';
    g_calls++;
    compare_bytes(kind, data, n);
    return kind == 'W';
}

static void hal_bus_send(const uint8_t *data, size_t n)
{
    g_calls++;
    compare_bytes('S', data, n);
}

static size_t hal_bus_recv(uint8_t *buf, size_t n, int64_t deadline_us, int64_t *first_byte_us)
{
    record_t *r;
    char *p, *end;
    long long want_n, want_deadline, first;
    size_t got;
    g_calls++;
    r = expect('V');
    want_n = strtoll(r->rest, &end, 10);
    want_deadline = strtoll(end, &end, 10);
    p = end + 1;
    if ((size_t)want_n != n || want_deadline != deadline_us) fail("a bus read asked for other bytes or another deadline");
    got = unhex(p, buf, n);
    while (*p && *p != ' ') p++;
    first = strtoll(p, NULL, 10);
    if (got && first_byte_us) *first_byte_us = first;
    return got;
}

static int hal_io0(void)
{
    g_calls++;
    return (int)strtol(expect('O')->rest, NULL, 10);
}

static uint64_t hal_rtc_ticks(void)
{
    g_calls++;
    return strtoull(expect('P')->rest, NULL, 10);
}

/* An update function of the HAL: it must come where the trace has it, with the recorded input; its result and output. */
static int hal_up(const char *name, const uint8_t *in, size_t n, uint8_t *out, size_t out_n)
{
    static uint8_t want[8192];
    record_t *r;
    size_t len = strlen(name);
    char *p, *end;
    int ok;
    g_calls++;
    r = expect('U');
    if (strncmp(r->rest, name, len) != 0 || r->rest[len] != ' ') fail("another update function was called");
    p = r->rest + len + 1;
    if (unhex(p, want, sizeof want) != n || memcmp(want, in, n) != 0) fail("an update function got other bytes");
    while (*p && *p != ' ') p++;
    ok = (int)strtol(p, &end, 10);
    if (unhex(end + 1, want, sizeof want) != out_n) fail("an update function's output has another length");
    memcpy(out, want, out_n);
    return ok;
}

static uint8_t g_none[1];
static int up_save(const uint8_t *record, size_t n) { return hal_up("save", record, n, g_none, 0); }
static int up_keep(void) { return hal_up("keep", g_none, 0, g_none, 0); }
static int up_begin(void) { return hal_up("begin", g_none, 0, g_none, 0); }
static int up_write(const uint8_t *data, size_t n) { return hal_up("write", data, n, g_none, 0); }
static int up_digest(uint8_t *sha256) { return hal_up("digest", g_none, 0, sha256, 32); }
static int up_finish(void) { return hal_up("finish", g_none, 0, g_none, 0); }
static void up_abort(void) { (void)hal_up("abort", g_none, 0, g_none, 0); }
static void up_wipe(void) { (void)hal_up("wipe", g_none, 0, g_none, 0); }
static int up_select(void) { return hal_up("select", g_none, 0, g_none, 0); }
static int up_confirm(void) { return hal_up("confirm", g_none, 0, g_none, 0); }
static void up_random(uint8_t *out, size_t n) { (void)hal_up("random", g_none, 0, out, n); }
static int up_signed(const uint8_t *message, size_t n, const uint8_t *signature)
{
    uint8_t both[256];
    memcpy(both, message, n);
    memcpy(both + n, signature, 64);
    return hal_up("signed", both, n + 64u, g_none, 0);
}

static void load(const char *path)
{
    FILE *f = fopen(path, "rb");
    char *line = NULL;
    size_t cap = 0, cap_rec = 0;
    long len;
    if (f == NULL) {
        fprintf(stderr, "cannot read %s\n", path);
        exit(2);
    }
    while ((len = (long)getline(&line, &cap, f)) > 0) {
        if (line[len - 1] == '\n') line[--len] = '\0';
        if (len == 0) continue;
        if (g_n == cap_rec) {
            cap_rec = cap_rec ? cap_rec * 2u : 4096u;
            g_rec = realloc(g_rec, cap_rec * sizeof *g_rec);
            if (g_rec == NULL) exit(2);
        }
        g_rec[g_n].kind = line[0];
        g_rec[g_n].rest = strdup(len > 2 ? line + 2 : "");
        g_n++;
    }
    free(line);
    fclose(f);
}

int main(int argc, char **argv)
{
    bp_sb_t *sb;
    bp_monitor_t *monitor = NULL;
    size_t k;
    static uint8_t bytes[1 << 16];
    if (argc != 2) {
        fprintf(stderr, "usage: %s <file.bptrace>\n", argv[0]);
        return 2;
    }
    load(argv[1]);
    sb = bp_sb_new();
    if (sb == NULL) return 2;
    while (g_at < g_n) {
        record_t *r = &g_rec[g_at++];
        switch (r->kind) {
        case 'I': {
            static uint32_t keep[2];
            unsigned long long bid, count, reason, attach;
            uint32_t tick, slot, build;
            unsigned updates, trial, aborted;
            int at = 0;
            bp_sb_update_t up = {.save = up_save, .keep = up_keep, .begin = up_begin, .write = up_write, .digest = up_digest,
                                 .finish = up_finish, .abort = up_abort, .wipe = up_wipe, .select = up_select, .confirm = up_confirm,
                                 .random = up_random, .authority_signed = up_signed};
            if (sscanf(r->rest, "%llu %llu %llu %llu %" SCNu32 " %" SCNu32 " %" SCNu32 " %u %" SCNu32 " %" SCNu32
                       " %u %u %n", &bid, &count, &reason, &attach, &keep[0], &keep[1], &tick, &updates, &slot, &build,
                       &trial, &aborted, &at) != 12)
                fail("bad I record");
            up.slot_size = slot;
            up.build_number = build;
            up.trial = (uint8_t)trial;
            up.other_aborted = (uint8_t)aborted;
            if (updates && unhex(r->rest + at, up.record, sizeof up.record) != sizeof up.record) fail("bad record");
            bp_sb_set_update(sb, updates ? &up : NULL);
            bp_sb_init(sb, hal_now, hal_link_write, hal_bus_send, hal_bus_recv, hal_io0, (uint32_t)bid, (uint32_t)count,
                       (uint32_t)reason, (int)attach, keep, hal_rtc_ticks, tick);
            bp_sb_monitor_free(monitor);
            monitor = bp_sb_monitor_new();
            if (monitor == NULL) return 2;
            break;
        }
        case 'R': {
            size_t n = unhex(r->rest, bytes, sizeof bytes);
            bp_sb_link_rx(sb, bytes, n);
            break;
        }
        case 'K':
            bp_sb_bus_tick(sb);
            break;
        case 'M': {
            int verdict = bp_sb_monitor(sb, monitor);
            if (verdict != (int)strtol(expect('E')->rest, NULL, 10)) fail("the monitor's verdict differs");
            break;
        }
        case 'H':
            bp_sb_link_hold(sb, (int)strtol(r->rest, NULL, 10));
            break;
        default:
            g_at--;
            fail("a HAL record where a top-level call belongs");
        }
    }
    bp_sb_free(sb);
    bp_sb_monitor_free(monitor);
    for (k = 0; k < g_n; k++) free(g_rec[k].rest);
    free(g_rec);
    printf("replay records=%zu calls=%lu ok\n", g_n, g_calls);
    return 0;
}
