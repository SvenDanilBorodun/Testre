/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * Guard-vector runner of the firmware core (spec B, B07a and B07). Built by the
 * tests (hostbuild.build_guards) with
 * cc -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined -DBP_HOST_BUILD
 * (also -funsigned-char, -DBP_VARIANT=<n> and, for the mutant tests, -DBP_MUTANT=<n>).
 *
 *   guard_vectors reg40_span  <vectors/guards/reg40_span.json>
 *   guard_vectors probe       <vectors/guards/probe.json>
 *   guard_vectors status_bits <vectors/guards/status_bits.json>
 *   guard_vectors fbus        <vectors/guards/fbus.json>
 *   guard_vectors edge|wrong_way|clamp|seed|band <vectors/guards/<family>.json>   (run-encoded, B07)
 *   guard_vectors edge_gate   <vectors/guards/edge_gate.json>
 *   guard_vectors sm_decode                  every raw u16 at sign bits 10, 11 and 15 (no file)
 *   guard_vectors unit                       API rules no driver vector expresses
 *   guard_vectors info                       char signedness, sizeof(long), variant, mutant
 *
 * Each family prints "family=<name> cases=<n> mismatches=<m> hash=<fnv1a>" (exit 1 on a mismatch);
 * the hash is FNV-1a (one round per 32-bit output word) over THIS build's outputs in file order,
 * which the file's "hash" (the driver's outputs) must equal — the number a QEMU run compares
 * (hat_a/build.sh --qemu-vectors runs run_family on the ESP32 under the pinned image's QEMU).
 * The vector files hold one case per line as a JSON array of integers; a small scanner reads
 * them (gen_guard_vectors.py, held to its rendering by render.py --check, writes that shape). The
 * full-domain families (B07) hold RUNS instead — per parameter set, contiguous stretches of the
 * swept value on which each expected output is v0 + slope·(x − start) — and the runner computes
 * and compares every single case of every run, refusing a run set that skips or repeats a value.
 */
#include <inttypes.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "fbus.h"
#include "guards.h"
#include "generated/bp_arm_spec.h"
#include "generated/bp_codes.h"

#define ROW_CAP 4096
#define MAX_REPORTS 20

static uint32_t g_hash;
static unsigned long g_cases;
static unsigned long g_mismatches;

static void mix(uint32_t word)
{
    g_hash ^= word;
    g_hash *= 16777619u;
}

static void family_begin(void)
{
    g_hash = 2166136261u;
    g_cases = 0;
    g_mismatches = 0;
}

static int family_end(const char *family)
{
    printf("family=%s cases=%lu mismatches=%lu hash=%08" PRIx32 "\n", family, g_cases, g_mismatches, g_hash);
    return g_mismatches == 0 ? 0 : 1;
}

static void report(const char *family, unsigned long index, const char *what)
{
    g_mismatches++;
    if (g_mismatches <= MAX_REPORTS) fprintf(stderr, "MISMATCH %s case %lu: %s\n", family, index, what);
}

/* ── the vector file ─────────────────────────────────────────────────────── */
static char *slurp(const char *path)
{
    FILE *f = fopen(path, "rb");
    char *buf = NULL;
    long size;
    if (f == NULL) return NULL;
    if (fseek(f, 0, SEEK_END) == 0 && (size = ftell(f)) >= 0 && fseek(f, 0, SEEK_SET) == 0) {
        buf = malloc((size_t)size + 1u);
        if (buf != NULL && fread(buf, 1, (size_t)size, f) != (size_t)size) {
            free(buf);
            buf = NULL;
        }
        if (buf != NULL) buf[size] = '\0';
    }
    fclose(f);
    return buf;
}

/* The integer value of "key": n, or 0 with *found 0. */
static long get_int(const char *text, const char *key, int *found)
{
    char pattern[64];
    const char *p;
    snprintf(pattern, sizeof pattern, "\"%s\": ", key);
    p = strstr(text, pattern);
    *found = p != NULL;
    return p == NULL ? 0 : strtol(p + strlen(pattern), NULL, 10);
}

typedef int (*row_fn)(const int64_t *row, size_t n, unsigned long index, void *ctx);

/* Calls fn for every inner array of the array "key": [[ints], [ints], …]. Returns the number of
 * rows, or -1 when the key is missing or a row does not scan. */
static long read_rows(const char *text, const char *key, row_fn fn, void *ctx)
{
    static int64_t row[ROW_CAP];
    char pattern[64];
    const char *p;
    long rows = 0;
    snprintf(pattern, sizeof pattern, "\"%s\": [", key);
    p = strstr(text, pattern);
    if (p == NULL) return -1;
    p += strlen(pattern);
    for (;;) {
        size_t n = 0;
        while (*p == ' ' || *p == '\n' || *p == '\r' || *p == ',') p++;
        if (*p == ']') return rows;
        if (*p != '[') return -1;
        p++;
        while (*p != ']') {
            char *end;
            long long v;
            while (*p == ',' || *p == ' ') p++;
            if (*p == ']') break;
            v = strtoll(p, &end, 10);
            if (end == p || n >= ROW_CAP) return -1;
            row[n++] = (int64_t)v;
            p = end;
        }
        p++;
        if (fn(row, n, (unsigned long)rows, ctx) != 0) return -1;
        rows++;
    }
}

/* ── reg40_span ──────────────────────────────────────────────────────────── */
typedef struct {
    int filler;
    int buffer;
} reg40_ctx_t;

static int reg40_row(const int64_t *r, size_t n, unsigned long index, void *vctx)
{
    const reg40_ctx_t *ctx = vctx;
    uint8_t buf[64];
    int addr, len, byte, want, got, i;
    char what[96];
    if (n != 4 || ctx->buffer > (int)sizeof buf) return 1;
    addr = (int)r[0];
    len = (int)r[1];
    byte = (int)r[2];
    want = (int)r[3];
    memset(buf, ctx->filler, sizeof buf);
    i = BP_REG_TORQUE_ENABLE - addr;
    if (i >= 0 && i < ctx->buffer) buf[i] = (uint8_t)byte;
    got = bp_check_safe_torque_enable((uint8_t)addr, buf, (size_t)len) == BP_FBUS_OK ? 1 : 0;
    mix((uint32_t)got);
    g_cases++;
    if (got != want) {
        snprintf(what, sizeof what, "addr %d len %d byte %d: allowed %d, driver %d", addr, len, byte, got, want);
        report("reg40_span", index, what);
    }
    return 0;
}

static int run_reg40(const char *text)
{
    reg40_ctx_t ctx;
    int found_f, found_b;
    ctx.filler = (int)get_int(text, "filler", &found_f);
    ctx.buffer = (int)get_int(text, "buffer", &found_b);
    family_begin();
    if (!found_f || !found_b || read_rows(text, "cases", reg40_row, &ctx) < 0) {
        fprintf(stderr, "reg40_span: unreadable vector file\n");
        return 2;
    }
    return family_end("reg40_span");
}

/* ── probe ───────────────────────────────────────────────────────────────── */
typedef struct {
    bp_probe_servo_t base[BP_ARM_N_SERVOS];
    size_t n_base;
    uint32_t servo_hash;        /* FNV-1a over every case's six per-servo verdicts */
    unsigned long servo_breaks; /* cases whose arm finding is not its servo's own verdict */
} probe_ctx_t;

static int probe_base_row(const int64_t *r, size_t n, unsigned long index, void *vctx)
{
    probe_ctx_t *ctx = vctx;
    size_t k;
    if (n != BP_FP_SLOTS || index >= BP_ARM_N_SERVOS) return 1;
    for (k = 0; k < n; k++) ctx->base[index].v[k] = (int32_t)r[k];
    ctx->n_base = (size_t)index + 1u;
    return 0;
}

static void servo_mix(probe_ctx_t *ctx, uint32_t word)
{
    ctx->servo_hash ^= word;
    ctx->servo_hash *= 16777619u;
}

static int probe_row(const int64_t *r, size_t n, unsigned long index, void *vctx)
{
    probe_ctx_t *ctx = vctx;
    bp_probe_servo_t arm[BP_ARM_N_SERVOS];
    bp_fp_verdict_t v, per[BP_ARM_N_SERVOS];
    size_t k, devs;
    int consistent = 1;
    char what[160];
    if (n < 7) return 1;
    devs = (size_t)r[6];
    if (n != 7u + 3u * devs) return 1;
    memcpy(arm, ctx->base, sizeof arm);
    for (k = 0; k < devs; k++) {
        int64_t servo = r[7 + 3 * k], slot = r[8 + 3 * k];
        if (servo < 0 || servo >= BP_ARM_N_SERVOS || slot < 0 || slot >= BP_FP_SLOTS) return 1;
        arm[servo].v[slot] = (int32_t)r[9 + 3 * k];
    }
    bp_fingerprint_check(arm, &v);
    /* Every servo's own verdict, and the arm's finding equal to its servo's own (guards.h). */
    for (k = 0; k < BP_ARM_N_SERVOS; k++) {
        bp_fingerprint_servo((uint8_t)k, &arm[k], &per[k]);
        servo_mix(ctx, per[k].ok);
        servo_mix(ctx, per[k].servo);
        servo_mix(ctx, per[k].code);
        servo_mix(ctx, per[k].reg);
        servo_mix(ctx, per[k].read);
        servo_mix(ctx, per[k].expected);
        if (v.ok && !per[k].ok) consistent = 0;
        if (!v.ok && v.code != BP_PROBE_ALL_SILENT && per[k].servo == v.servo &&
            (per[k].ok != v.ok || per[k].code != v.code || per[k].reg != v.reg || per[k].read != v.read ||
             per[k].expected != v.expected))
            consistent = 0;
    }
    if (!consistent) {
        ctx->servo_breaks++;
        if (ctx->servo_breaks <= MAX_REPORTS) fprintf(stderr, "MISMATCH probe case %lu: the arm's finding is not its "
                                                              "servo's own verdict\n", index);
    }
    mix(v.ok);
    mix(v.servo);
    mix(v.code);
    mix(v.reg);
    mix(v.read);
    mix(v.expected);
    g_cases++;
    if (v.ok != r[0] || v.servo != r[1] || v.code != r[2] || v.reg != r[3] || v.read != r[4] || v.expected != r[5]) {
        snprintf(what, sizeof what,
                 "got (%u, %u, %u, reg %u, read %u, expected %u), want (%" PRId64 ", %" PRId64 ", %" PRId64
                 ", reg %" PRId64 ", read %" PRId64 ", expected %" PRId64 ")",
                 v.ok, v.servo, v.code, v.reg, v.read, v.expected, r[0], r[1], r[2], r[3], r[4], r[5]);
        report("probe", index, what);
    }
    return 0;
}

static int run_probe(const char *text)
{
    static probe_ctx_t ctx;
    int rc;
    unsigned long cases;
    memset(&ctx, 0, sizeof ctx);
    ctx.servo_hash = 2166136261u;
    family_begin();
    if (read_rows(text, "base", probe_base_row, &ctx) != BP_ARM_N_SERVOS ||
        read_rows(text, "cases", probe_row, &ctx) < 0) {
        fprintf(stderr, "probe: unreadable vector file\n");
        return 2;
    }
    cases = g_cases;
    rc = family_end("probe");
    /* The per-servo verdicts: their hash must equal the file's "servo_hash" (the reference's). */
    printf("family=probe_servo cases=%lu mismatches=%lu hash=%08" PRIx32 "\n", cases * BP_ARM_N_SERVOS,
           ctx.servo_breaks, ctx.servo_hash);
    return rc != 0 || ctx.servo_breaks != 0 ? 1 : 0;
}

/* ── status_bits ─────────────────────────────────────────────────────────── */
static int status_row(const int64_t *r, size_t n, unsigned long index, void *vctx)
{
    uint8_t named[BP_STATUS_BITS_N];
    uint8_t unnamed = 0, count;
    size_t k;
    int bad = 0;
    (void)vctx;
    if (n != 3u + BP_STATUS_BITS_N || r[0] < 0 || r[0] > 255) return 1;
    memset(named, 0, sizeof named);
    count = bp_describe_status_bits((uint8_t)r[0], named, &unnamed);
    mix(count);
    for (k = 0; k < BP_STATUS_BITS_N; k++) mix(named[k]);
    mix(unnamed);
    g_cases++;
    if (count != r[1] || unnamed != r[n - 1]) bad = 1;
    for (k = 0; k < BP_STATUS_BITS_N; k++)
        if (named[k] != r[2 + k]) bad = 1;
    if (bad) {
        char what[64];
        snprintf(what, sizeof what, "status 0x%02x", (unsigned)r[0]);
        report("status_bits", index, what);
    }
    return 0;
}

static int run_status(const char *text)
{
    family_begin();
    if (read_rows(text, "cases", status_row, NULL) < 0) {
        fprintf(stderr, "status_bits: unreadable vector file\n");
        return 2;
    }
    return family_end("status_bits");
}

/* ── fbus (the servo-bus codec) ──────────────────────────────────────────── */
enum { OP_PING = 1, OP_READ = 2, OP_WRITE = 3, OP_SYNC_WRITE = 4, OP_SYNC_READ = 5, OP_PARSE = 10, OP_SYNC_PARSE = 11 };

static int build_code(int r)
{
    if (r == BP_FBUS_OK) return 0;
    if (r == BP_FBUS_ERR_TORQUE_ENABLE) return 1;
    return 2;
}

/* Compares the outputs out[0 .. m) with the row's tail r[at ..), hashing the outputs. */
static void expect_tail(const int64_t *r, size_t n, size_t at, const int32_t *out, size_t m, unsigned long index,
                        const char *what)
{
    size_t k;
    int bad = n - at != m;
    for (k = 0; k < m; k++) {
        mix((uint32_t)out[k]);
        if (!bad && r[at + k] != out[k]) bad = 1;
    }
    g_cases++;
    if (bad) report("fbus", index, what);
}

static int fbus_row(const int64_t *r, size_t n, unsigned long index, void *vctx)
{
    static uint8_t bytes[ROW_CAP], ids[256], blocks[ROW_CAP], packet[BP_FBUS_MAX_PACKET];
    static int32_t out[ROW_CAP];
    static bp_fbus_status_t results[256];
    size_t k, m = 0, at, len = 0, count, dlen, consumed = 0;
    int res;
    (void)vctx;
    if (n < 2) return 1;
    /* Every row's inputs must lie inside the row before they are read. */
    switch ((int)r[0]) {
    case OP_WRITE: case OP_SYNC_READ: case OP_SYNC_PARSE:
        if (n < 4 || r[3] < 0 || (size_t)r[3] > n - 4) return 1;
        break;
    case OP_SYNC_WRITE:
        if (n < 4 || r[2] < 0 || r[3] < 0 || (size_t)(r[3] * (1 + r[2])) > n - 4) return 1;
        break;
    case OP_PARSE:
        if (r[1] < 0 || (size_t)r[1] > n - 2) return 1;
        break;
    default:
        break;
    }
    switch ((int)r[0]) {
    case OP_PING:
        res = bp_fbus_build_ping((uint8_t)r[1], packet, sizeof packet, &len);
        at = 2;
        break;
    case OP_READ:
        res = bp_fbus_build_read((uint8_t)r[1], (uint8_t)r[2], (uint8_t)r[3], packet, sizeof packet, &len);
        at = 4;
        break;
    case OP_WRITE:
        count = (size_t)r[3];
        for (k = 0; k < count; k++) bytes[k] = (uint8_t)r[4 + k];
        res = bp_fbus_build_write((uint8_t)r[1], (uint8_t)r[2], bytes, count, packet, sizeof packet, &len);
        at = 4 + count;
        break;
    case OP_SYNC_WRITE:
        dlen = (size_t)r[2];
        count = (size_t)r[3];
        for (k = 0; k < count; k++) {
            size_t j;
            ids[k] = (uint8_t)r[4 + k * (1 + dlen)];
            for (j = 0; j < dlen; j++) blocks[k * dlen + j] = (uint8_t)r[5 + k * (1 + dlen) + j];
        }
        res = bp_fbus_build_sync_write((uint8_t)r[1], (uint8_t)dlen, ids, blocks, count, packet, sizeof packet, &len);
        at = 4 + count * (1 + dlen);
        break;
    case OP_SYNC_READ:
        count = (size_t)r[3];
        for (k = 0; k < count; k++) ids[k] = (uint8_t)r[4 + k];
        res = bp_fbus_build_sync_read((uint8_t)r[1], (uint8_t)r[2], ids, count, packet, sizeof packet, &len);
        at = 4 + count;
        break;
    case OP_PARSE: {
        bp_fbus_status_t st;
        count = (size_t)r[1];
        for (k = 0; k < count; k++) bytes[k] = (uint8_t)r[2 + k];
        memset(&st, 0, sizeof st);
        res = bp_fbus_parse_status(bytes, count, &consumed, &st);
        out[m++] = res;
        out[m++] = (int32_t)consumed;
        if (res == BP_FBUS_OK) {
            out[m++] = st.id;
            out[m++] = st.error;
            out[m++] = st.n_params;
            for (k = 0; k < st.n_params; k++) out[m++] = st.params[k];
        } else {
            out[m++] = 0;
            out[m++] = 0;
            out[m++] = 0;
        }
        expect_tail(r, n, 2 + count, out, m, index, "parse");
        return 0;
    }
    case OP_SYNC_PARSE: {
        size_t got, n_ids = (size_t)r[2];
        count = (size_t)r[3];
        for (k = 0; k < count; k++) bytes[k] = (uint8_t)r[4 + k];
        if (n_ids > 256) return 1;
        got = bp_fbus_parse_sync_read(bytes, count, (uint8_t)r[1], n_ids, results, &consumed);
        out[m++] = (int32_t)consumed;
        out[m++] = (int32_t)got;
        for (k = 0; k < got; k++) {
            size_t j;
            out[m++] = results[k].id;
            out[m++] = results[k].error;
            out[m++] = results[k].n_params;
            for (j = 0; j < results[k].n_params; j++) out[m++] = results[k].params[j];
        }
        expect_tail(r, n, 4 + count, out, m, index, "sync_parse");
        return 0;
    }
    default:
        return 1;
    }
    out[m++] = build_code(res);
    out[m++] = res == BP_FBUS_OK ? (int32_t)len : 0;
    if (res == BP_FBUS_OK)
        for (k = 0; k < len; k++) out[m++] = packet[k];
    expect_tail(r, n, at, out, m, index, "build");
    return 0;
}

static int run_fbus(const char *text)
{
    family_begin();
    if (read_rows(text, "cases", fbus_row, NULL) < 0) {
        fprintf(stderr, "fbus: unreadable vector file\n");
        return 2;
    }
    return family_end("fbus");
}

/* ── the run-encoded families (B07): edge, wrong_way, clamp, seed, band ─── */
#define SWEEP_MAX_PARAMS 2
#define SWEEP_MAX_OUTPUTS 2

/* The guard under test for one case: params (n_params of them) and the swept value x → out. 0 on
 * a parameter the guard has no case for. */
typedef int (*sweep_eval_fn)(const int64_t *params, int64_t x, int32_t *out);

typedef struct {
    const char *family;
    sweep_eval_fn eval;
    int n_params, n_out;
    int64_t lo, hi;
    int64_t cur[SWEEP_MAX_PARAMS]; /* the parameter set of the run before */
    int64_t next;                  /* the value the next run of that set must start at */
    int started;                   /* a run was read */
} sweep_ctx_t;

static int sweep_row(const int64_t *r, size_t n, unsigned long index, void *vctx)
{
    sweep_ctx_t *ctx = vctx;
    const int64_t *pairs;
    int64_t start, end, x;
    int same, k;
    int32_t out[SWEEP_MAX_OUTPUTS];
    char what[160];
    if (n != (size_t)(ctx->n_params + 2 + 2 * ctx->n_out)) return 1;
    start = r[ctx->n_params];
    end = r[ctx->n_params + 1];
    pairs = r + ctx->n_params + 2;
    same = ctx->started;
    for (k = 0; k < ctx->n_params; k++)
        if (ctx->started && ctx->cur[k] != r[k]) same = 0;
    /* Contiguity: a new parameter set starts at lo once the one before ended at hi; a run of the same
     * set starts right after the run before; no run is empty or leaves the swept range. */
    if (same ? start != ctx->next : (start != ctx->lo || (ctx->started && ctx->next != ctx->hi + 1))) return 1;
    if (end < start || end > ctx->hi) return 1;
    for (k = 0; k < ctx->n_params; k++) ctx->cur[k] = r[k];
    ctx->started = 1;
    ctx->next = end + 1;
    for (x = start; x <= end; x++) {
        int bad = 0;
        if (!ctx->eval(r, x, out)) return 1;
        for (k = 0; k < ctx->n_out; k++) {
            int64_t want = pairs[2 * k] + pairs[2 * k + 1] * (x - start);
            mix((uint32_t)out[k]);
            if ((int64_t)out[k] != want) bad = 1;
        }
        g_cases++;
        if (bad) {
            snprintf(what, sizeof what, "params %" PRId64 " %" PRId64 " at %" PRId64 ": got %" PRId32 " %" PRId32,
                     r[0], ctx->n_params > 1 ? r[1] : 0, x, out[0], ctx->n_out > 1 ? out[1] : 0);
            report(ctx->family, index, what);
        }
    }
    return 0;
}

static int run_sweep(const char *text, const char *family, sweep_eval_fn eval, int n_params, int n_out)
{
    sweep_ctx_t ctx;
    int f_lo, f_hi, f_p, f_o;
    memset(&ctx, 0, sizeof ctx);
    ctx.family = family;
    ctx.eval = eval;
    ctx.n_params = n_params;
    ctx.n_out = n_out;
    ctx.lo = get_int(text, "sweep_lo", &f_lo);
    ctx.hi = get_int(text, "sweep_hi", &f_hi);
    family_begin();
    if (!f_lo || !f_hi || get_int(text, "n_params", &f_p) != n_params || !f_p ||
        get_int(text, "n_outputs", &f_o) != n_out || !f_o || read_rows(text, "runs", sweep_row, &ctx) < 0 ||
        !ctx.started || ctx.next != ctx.hi + 1) {
        fprintf(stderr, "%s: unreadable vector file\n", family);
        return 2;
    }
    return family_end(family);
}

/* The guards take int32_t: a value outside it has no case (the row is refused as unreadable). */
static int is_int32(int64_t v)
{
    return v >= INT32_MIN && v <= INT32_MAX;
}

static int eval_edge(const int64_t *p, int64_t x, int32_t *out)
{
    if (!is_int32(p[0]) || !is_int32(x)) return 0;
    out[0] = bp_edge_parked((int32_t)x, (int32_t)p[0]);
    return 1;
}

/* The (goal, present) of an error, the generator's mapping: goal = clamp(error, 0, 4095). */
static int eval_wrong_way(const int64_t *p, int64_t error, int32_t *out)
{
    int64_t goal = error < 0 ? 0 : (error > BP_TICKS_PER_REV - 1 ? BP_TICKS_PER_REV - 1 : error);
    if (!is_int32(p[0]) || !is_int32(goal - error)) return 0;
    out[0] = bp_wrong_way((int32_t)goal, (int32_t)(goal - error), (int32_t)p[0]);
    return 1;
}

static int eval_clamp(const int64_t *p, int64_t x, int32_t *out)
{
    if (!is_int32(p[0]) || !is_int32(x)) return 0;
    out[0] = bp_cmd_clamp((int32_t)x, (int32_t)p[0]);
    return 1;
}

static int eval_seed(const int64_t *p, int64_t x, int32_t *out)
{
    if (p[0] < 0 || p[0] >= BP_ARM_N_SERVOS || !is_int32(x)) return 0;
    return bp_seed_effective_goal((uint8_t)p[0], (int32_t)x, &out[0], &out[1]);
}

static int eval_band(const int64_t *p, int64_t x, int32_t *out)
{
    if (p[0] < 0 || p[0] >= BP_ARM_N_SERVOS || !is_int32(p[1]) || !is_int32(x)) return 0;
    out[0] = bp_boot_band_ok((uint8_t)p[0], (int32_t)x, (int32_t)p[1]);
    return 1;
}

/* ── edge_gate: the transition gate on present sets ─────────────────────── */
#define GATE_MAX_SETS 128

typedef struct {
    int32_t sets[GATE_MAX_SETS][BP_ARM_N_SERVOS];
    size_t n_sets;
} gate_ctx_t;

static int gate_set_row(const int64_t *r, size_t n, unsigned long index, void *vctx)
{
    gate_ctx_t *ctx = vctx;
    size_t k;
    if (n != BP_ARM_N_SERVOS || index >= GATE_MAX_SETS) return 1;
    for (k = 0; k < n; k++) {
        if (!is_int32(r[k])) return 1;
        ctx->sets[index][k] = (int32_t)r[k];
    }
    ctx->n_sets = (size_t)index + 1u;
    return 0;
}

static int gate_row(const int64_t *r, size_t n, unsigned long index, void *vctx)
{
    const gate_ctx_t *ctx = vctx;
    uint8_t got;
    char what[96];
    if (n != 4 || r[0] < 0 || r[0] > 255 || r[1] < 0 || r[1] > 255 || r[2] < 0 || (size_t)r[2] >= ctx->n_sets) return 1;
    got = bp_edge_refusal(ctx->sets[r[2]], (uint8_t)r[0], (uint8_t)r[1]);
    mix(got);
    g_cases++;
    if (got != r[3]) {
        snprintf(what, sizeof what, "mask 0x%02x fault %d set %d: refused 0x%02x, driver 0x%02x", (unsigned)r[0],
                 (int)r[1], (int)r[2], (unsigned)got, (unsigned)r[3]);
        report("edge_gate", index, what);
    }
    return 0;
}

static int run_gate(const char *text)
{
    static gate_ctx_t ctx;
    memset(&ctx, 0, sizeof ctx);
    family_begin();
    if (read_rows(text, "sets", gate_set_row, &ctx) < 1 || read_rows(text, "cases", gate_row, &ctx) < 0) {
        fprintf(stderr, "edge_gate: unreadable vector file\n");
        return 2;
    }
    return family_end("edge_gate");
}

/* ── sm_decode: the whole decode domain, no file ────────────────────────── */
static int run_sm_decode(void)
{
    static const uint8_t bits[] = {10, 11, 15};
    size_t b;
    uint32_t raw;
    family_begin();
    for (b = 0; b < sizeof bits; b++) {
        for (raw = 0; raw <= 0xFFFFu; raw++) {
            mix((uint32_t)bp_fbus_decode_sm((uint16_t)raw, bits[b]));
            g_cases++;
        }
    }
    return family_end("sm_decode");
}

/* ── unit: API rules no driver vector expresses ─────────────────────────── */
static unsigned g_unit_failures;

static void unit_check(int cond, const char *what)
{
    if (!cond) {
        g_unit_failures++;
        fprintf(stderr, "UNIT FAIL: %s\n", what);
    }
}

static int untouched(const uint8_t *buf, size_t n)
{
    size_t k;
    for (k = 0; k < n; k++)
        if (buf[k] != 0xA5) return 0;
    return 1;
}

static int run_unit(void)
{
    uint8_t out[BP_FBUS_MAX_PACKET], byte = 0;
    size_t len = 77;
    const uint8_t ids_dup[] = {1, 1}, ids_desc[] = {2, 1}, ids_ok[] = {1, 2, 3};
    const uint8_t ones[] = {1, 1, 1}, bad3[] = {1, 1, 128}, data_ok[] = {50, 0, 8}, data_bad[] = {0, 2};
    bp_fbus_status_t st;
    size_t consumed = 0;
    const uint8_t reply[] = {0xFF, 0xFF, 0x01, 0x02, 0x00, 0xFC};
    g_unit_failures = 0;

    memset(out, 0xA5, sizeof out);
    unit_check(bp_fbus_build_sync_write(40, 1, ids_dup, ones, 2, out, sizeof out, &len) == BP_FBUS_ERR_ARG,
               "SYNC_WRITE with a repeated id is refused");
    unit_check(bp_fbus_build_sync_write(40, 1, ids_desc, ones, 2, out, sizeof out, &len) == BP_FBUS_ERR_ARG,
               "SYNC_WRITE with descending ids is refused");
    unit_check(bp_fbus_build_sync_write(40, 1, ids_ok, bad3, 3, out, sizeof out, &len) == BP_FBUS_ERR_TORQUE_ENABLE,
               "SYNC_WRITE with Torque_Enable 128 in the last block is refused");
    unit_check(untouched(out, sizeof out), "a refused SYNC_WRITE writes nothing");
    unit_check(bp_fbus_build_write(4, 39, data_bad, 2, out, sizeof out, &len) == BP_FBUS_ERR_TORQUE_ENABLE,
               "WRITE putting 2 into register 40 is refused");
    unit_check(untouched(out, sizeof out), "a refused WRITE writes nothing");
    /* FF FF id len instr addr d0 d1 d2 checksum: 10 bytes */
    unit_check(bp_fbus_build_write(4, 41, data_ok, 3, out, 9, &len) == BP_FBUS_ERR_SPACE,
               "WRITE into a buffer one byte short is refused");
    unit_check(untouched(out, sizeof out), "a WRITE refused for space writes nothing");
    unit_check(bp_fbus_build_write(4, 41, data_ok, 3, out, 10, &len) == BP_FBUS_OK && len == 10,
               "WRITE into an exact buffer succeeds");
    unit_check(bp_fbus_build_sync_write(40, 1, ids_ok, ones, 0, out, sizeof out, &len) == BP_FBUS_OK && len == 0,
               "an empty SYNC_WRITE sends nothing (the driver's no-op)");
    unit_check(bp_torque_enable_byte_in_span(40, data_ok, 1, &byte) == 1 && byte == 50, "addr 40 len 1 is in span");
    unit_check(bp_torque_enable_byte_in_span(41, data_ok, 3, &byte) == 0, "the goal block at 41 is not in span");
    unit_check(bp_torque_enable_byte_in_span(38, data_ok, 3, &byte) == 1 && byte == 8, "addr 38 len 3 reaches 40");
    unit_check(bp_torque_enable_byte_in_span(38, data_ok, 2, &byte) == 0, "addr 38 len 2 stops at 39");
    unit_check(bp_check_safe_torque_enable(40, (const uint8_t *)"\0", 1) == BP_FBUS_OK, "0 into 40 is safe");
    unit_check(bp_check_safe_torque_enable(40, ones, 1) == BP_FBUS_OK, "1 into 40 is safe");
    unit_check(bp_check_safe_torque_enable(40, bad3 + 2, 1) == BP_FBUS_ERR_TORQUE_ENABLE, "128 into 40 is refused");
    unit_check(bp_check_safe_torque_enable(40, data_bad + 1, 1) == BP_FBUS_ERR_TORQUE_ENABLE, "2 into 40 is refused");
    unit_check(bp_fbus_parse_status(reply, sizeof reply, &consumed, &st) == BP_FBUS_OK && consumed == 6 &&
                   st.id == 1 && st.n_params == 0,
               "a PING reply parses");
    unit_check(bp_fbus_parse_status(reply, 3, &consumed, &st) == BP_FBUS_NEED_MORE && consumed == 3,
               "a cut PING reply needs more");
    unit_check(bp_fbus_decode_sm(0x8005, 15) == -5 && bp_fbus_decode_sm(0x8000, 15) == 0 &&
                   bp_fbus_decode_sm(0x0405, 10) == -5 && bp_fbus_decode_sm(0x0805, 11) == -5 &&
                   bp_fbus_decode_sm(0xFFFF, 16) == 65535,
               "sign-magnitude decode");
    {
        bp_probe_servo_t servo;
        bp_fp_verdict_t fv;
        memset(&servo, 0, sizeof servo);
        bp_fingerprint_servo(BP_ARM_N_SERVOS, &servo, &fv);
        unit_check(!fv.ok && fv.servo == 0, "a joint index past the arm is never judged ok");
    }
    {
        int32_t written = 7, effective = 9;
        unit_check(bp_seed_effective_goal(BP_ARM_N_SERVOS, 2048, &written, &effective) == 0 && written == 7 &&
                       effective == 9,
                   "a seed for a joint past the arm is refused and writes nothing");
        unit_check(bp_boot_band_ok(BP_ARM_N_SERVOS, 2048, 400) == 0, "a joint past the arm is never in its band");
        unit_check(bp_edge_parked(INT32_MIN, 40) == 1 && bp_edge_parked(INT32_MAX, 40) == 1,
                   "the edge rule is total: the int32 extremes are parked");
        unit_check(bp_wrong_way(INT32_MAX, INT32_MIN, 2048) == 1 && bp_wrong_way(0, 0, 2048) == 0,
                   "the wrong-way rule is total over int32");
        unit_check(bp_cmd_clamp(INT32_MIN, 0) == 0 && bp_cmd_clamp(INT32_MAX, 0) == 4095 &&
                       bp_cmd_clamp(INT32_MAX, INT32_MAX) == INT32_MAX,
                   "the command clamp is total over int32 (a degenerate margin pins onto itself, as the driver's)");
    }
    printf("unit: %u failures\n", g_unit_failures);
    return g_unit_failures == 0 ? 0 : 1;
}

static int run_info(void)
{
#ifdef BP_VARIANT
    int variant = BP_VARIANT;
#else
    int variant = 0;
#endif
#ifdef BP_MUTANT
    int mutant = BP_MUTANT;
#else
    int mutant = 0;
#endif
    printf("char_min=%d sizeof_long=%u variant=%d mutant=%d\n", (int)CHAR_MIN, (unsigned)sizeof(long), variant, mutant);
    return 0;
}

/* One family: the vector file's text for the families that have one (NULL for sm_decode, unit and
 * info). The one dispatch table, shared by main and by the QEMU runner (hat_a/qemu_vectors), so a
 * family added here runs on the host and on the ESP32 alike. Returns the family's exit code. */
static int run_family(const char *family, const char *text)
{
    if (strcmp(family, "sm_decode") == 0) return run_sm_decode();
    if (strcmp(family, "unit") == 0) return run_unit();
    if (strcmp(family, "info") == 0) return run_info();
    if (text == NULL) {
        fprintf(stderr, "family %s needs its vector file\n", family);
        return 2;
    }
    if (strcmp(family, "reg40_span") == 0) return run_reg40(text);
    if (strcmp(family, "probe") == 0) return run_probe(text);
    if (strcmp(family, "status_bits") == 0) return run_status(text);
    if (strcmp(family, "fbus") == 0) return run_fbus(text);
    if (strcmp(family, "edge") == 0) return run_sweep(text, family, eval_edge, 1, 1);
    if (strcmp(family, "edge_gate") == 0) return run_gate(text);
    if (strcmp(family, "wrong_way") == 0) return run_sweep(text, family, eval_wrong_way, 1, 1);
    if (strcmp(family, "clamp") == 0) return run_sweep(text, family, eval_clamp, 1, 1);
    if (strcmp(family, "seed") == 0) return run_sweep(text, family, eval_seed, 1, 2);
    if (strcmp(family, "band") == 0) return run_sweep(text, family, eval_band, 2, 1);
    fprintf(stderr, "unknown family %s\n", family);
    return 2;
}

int main(int argc, char **argv)
{
    char *text;
    int rc;
    if (argc == 2) return run_family(argv[1], NULL);
    if (argc != 3) {
        fprintf(stderr, "usage: %s <family> <file> | sm_decode | unit | info\n", argv[0]);
        return 2;
    }
    text = slurp(argv[2]);
    if (text == NULL) {
        fprintf(stderr, "cannot read %s\n", argv[2]);
        return 2;
    }
    rc = run_family(argv[1], text);
    free(text);
    return rc;
}
