/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * Runner of the kernel's integer vector families (spec B, B08; appendix protocol §6.3). Built by the tests
 * (hostbuild.build_kernel_vectors) with
 * cc -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined -DBP_HOST_BUILD -DBP_TRACKER=<0|1>
 * (also -funsigned-char and, for the mutant tests, -DBP_MUTANT=<n>).
 *
 *   kernel_vectors stop              <vectors/executor/stop.json>
 *   kernel_vectors read_fail         <vectors/executor/read_fail.json>
 *   kernel_vectors setpoint_validate <vectors/executor/setpoint_validate.json>
 *   kernel_vectors generator         <vectors/executor/generator.json>   (a build without BP_TRACKER)
 *   kernel_vectors tracker           <vectors/executor/tracker.json>     (a BP_TRACKER build)
 *   kernel_vectors sync_read_live    <vectors/guards/fbus.json>          busio's live SYNC_READ vs the driver
 *   kernel_vectors gravity           <vectors/collision/gravity.json>    the float32 gravity port (B16)
 *   kernel_vectors collision         <vectors/collision/detector.json>   the collision detector (B16)
 *   kernel_vectors hold              <vectors/collision/hold.json>       the hold at the measured position (B16)
 *   kernel_vectors closed_loop <seed> <sequences> <frames>   the closed-loop fuzz at full size (2 000)
 *   kernel_vectors info                                       char signedness, sizeof(long), tracker, mutant
 *
 * Each family prints "family=<name> cases=<n> mismatches=<m> hash=<fnv1a>" (exit 1 on a mismatch), the
 * line B07a's guard runner prints and hat_a/tools/fwbuild.py parses: the hash is FNV-1a (one round per
 * 32-bit output word) over THIS build's outputs in file order and must equal the file's "hash" (the
 * Python reference's outputs), the number B09's --qemu-vectors compares on the ESP32. The fuzz blocks are
 * regenerated here from the same splitmix64 stream the reference draws (gen_kernel_vectors.py), every
 * draw in the same order. Everything is static (kv_ prefix), so the ESP32 runner can include this file
 * beside guard_vectors.c with `#define main kernel_vectors_host_main`, as it does that one.
 * The collision stop's two families (B16) are float32 models: gravity's torques (nN·m) and the detector's
 * residuals (10⁻³ load units) are compared within a tolerance and their worst deviation printed as
 * "<family> max_err=<n>"; the hash covers only what is exact — each pose's verdict (the gravity file's hash), and
 * the detector's candidate, trip and overload masks (the detector file's hash), the scope rows checked one by one.
 */
#include <inttypes.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "busio.h"
#include "collision.h"
#include "executor.h"
#include "generated/bp_arm_spec.h"
#include "generated/bp_codes.h"
#include "generated/bp_msgs.h"
#include "generator.h"
#include "gravity.h"
#include "tracker.h"
#include "watchdog.h"

#if defined(BP_TRACKER) && BP_TRACKER
#define KV_TRACKER 1
#else
#define KV_TRACKER 0
#endif

#define KV_N BP_ARM_N_SERVOS
#define KV_ROW_CAP 1024
#define KV_MAX_REPORTS 20
#define KV_T0 1000000
#define KV_MILLION 1000000

static uint32_t kv_hash;
static unsigned long kv_cases;
static unsigned long kv_mismatches;

static void kv_mix(uint32_t word)
{
    kv_hash ^= word;
    kv_hash *= 16777619u;
}

static void kv_begin(void)
{
    kv_hash = 2166136261u;
    kv_cases = 0;
    kv_mismatches = 0;
}

static int kv_end(const char *family)
{
    printf("family=%s cases=%lu mismatches=%lu hash=%08" PRIx32 "\n", family, kv_cases, kv_mismatches, kv_hash);
    return kv_mismatches == 0 ? 0 : 1;
}

static void kv_report(const char *family, unsigned long index, const char *what)
{
    kv_mismatches++;
    if (kv_mismatches <= KV_MAX_REPORTS) fprintf(stderr, "MISMATCH %s case %lu: %s\n", family, index, what);
}

/* ── splitmix64 and FNV-1a of a block ───────────────────────────────────── */
typedef struct {
    uint64_t state;
} kv_rng_t;

static uint64_t kv_next(kv_rng_t *r)
{
    uint64_t z;
    r->state += 0x9E3779B97F4A7C15u;
    z = r->state;
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9u;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBu;
    return z ^ (z >> 31);
}

static int64_t kv_below(kv_rng_t *r, int64_t n)
{
    return (int64_t)(kv_next(r) % (uint64_t)n);
}

static int64_t kv_between(kv_rng_t *r, int64_t lo, int64_t hi)
{
    return lo + kv_below(r, hi - lo + 1);
}

typedef struct {
    uint32_t value;
} kv_fnv_t;

static void kv_fnv_init(kv_fnv_t *h)
{
    h->value = 2166136261u;
}

static void kv_fnv_mix(kv_fnv_t *h, uint32_t word)
{
    h->value = (h->value ^ word) * 16777619u;
}

/* ── the vector file ─────────────────────────────────────────────────────── */
static char *kv_slurp(const char *path)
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

/* The unsigned 32-bit value of the hex string "key": "xxxxxxxx". */
static int kv_get_hex(const char *text, const char *key, uint32_t *out)
{
    char pattern[64];
    const char *p;
    snprintf(pattern, sizeof pattern, "\"%s\": \"", key);
    p = strstr(text, pattern);
    if (p == NULL) return 0;
    *out = (uint32_t)strtoul(p + strlen(pattern), NULL, 16);
    return 1;
}

typedef int (*kv_row_fn)(const int64_t *row, int n, unsigned long index, void *ctx);

/* Calls fn for every inner array of the array "key": [[ints], …]. Returns the number of rows, or -1
 * when the key is missing or a row does not scan. */
static long kv_rows(const char *text, const char *key, kv_row_fn fn, void *ctx)
{
    static int64_t row[KV_ROW_CAP];
    char pattern[64];
    const char *p;
    long rows = 0;
    snprintf(pattern, sizeof pattern, "\"%s\": [", key);
    p = strstr(text, pattern);
    if (p == NULL) return -1;
    p += strlen(pattern);
    for (;;) {
        int n = 0;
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
            if (end == p || n >= KV_ROW_CAP) return -1;
            row[n++] = (int64_t)v;
            p = end;
        }
        p++;
        if (fn(row, n, (unsigned long)rows, ctx) != 0) return -1;
        rows++;
    }
}

static int kv_file_end(const char *text, const char *family)
{
    uint32_t want;
    if (!kv_get_hex(text, "hash", &want)) {
        fprintf(stderr, "%s: no hash in the file\n", family);
        return 2;
    }
    if (want != kv_hash) kv_report(family, 0, "the family hash differs from the file's");
    return kv_end(family);
}

/* ── stop: PATH_DECEL after a JUMP ───────────────────────────────────────── */
static const int16_t kv_home[KV_N] = {2048, 2465, 2465, 2048, 2048, 2635};

static int kv_stop_row(const int64_t *r, int n, unsigned long index, void *ctx)
{
    bp_exec_t *ex = ctx;
    int32_t hold[KV_N], goal[KV_N], got[8];
    bp_traj_t t;
    int c, k, n_known = (int)r[2], k_stop = (int)r[8];
    int64_t dt = r[9], stop_tau = -1;
    int done = 0;
    char what[128];
    if (n != 18) return 1;
    for (k = 0; k < KV_N; k++) hold[k] = kv_home[k];
    hold[0] = (int32_t)r[0];
    hold[1] = (int32_t)r[1];
    bp_exec_init(ex, hold);
    for (k = 0; k < n_known; k++) bp_exec_note(ex, hold, KV_T0 - (int64_t)(n_known - k) * dt);
    memset(&t, 0, sizeof t);
    t.n = 2;
    for (k = 0; k < KV_N; k++) t.points[0].tick[k] = t.points[1].tick[k] = kv_home[k];
    t.points[0].tick[0] = (int16_t)r[3];
    t.points[1].tick[0] = (int16_t)r[4];
    t.points[0].tick[1] = (int16_t)r[5];
    t.points[1].tick[1] = (int16_t)r[6];
    t.points[1].t_us = (uint32_t)r[7];
    for (c = 0; c < 1000 && !done; c++) {
        int64_t now = KV_T0 + c * dt;
        uint8_t flags;
        if (c == 0 && bp_exec_apply(ex, &t, now, hold) != BP_RESULT_OK) return 1;
        if (c == k_stop) {
            if (bp_exec_start_stop(ex, now)) {
                got[0] = 0;
                got[1] = 0;
                for (k = 0; k < KV_N; k++) got[2 + k] = ex->goal[k];
                done = 1;
                break;
            }
            stop_tau = ex->tau_us;
        }
        flags = bp_exec_cycle(ex, now, goal);
        bp_exec_note(ex, goal, now);
        if (stop_tau >= 0 && (flags & BP_EXEC_STOP_DONE)) {
            got[0] = c - k_stop + 1;
            got[1] = (int32_t)(ex->tau_us - stop_tau);
            for (k = 0; k < KV_N; k++) got[2 + k] = goal[k];
            done = 1;
        }
    }
    if (!done) return 1;
    kv_cases++;
    for (k = 0; k < 8; k++) kv_mix((uint32_t)got[k]);
    for (k = 0; k < 8; k++) {
        if (got[k] != r[10 + k]) {
            snprintf(what, sizeof what, "output %d: %" PRId32 ", reference %" PRId64, k, got[k], r[10 + k]);
            kv_report("stop", index, what);
            break;
        }
    }
    return 0;
}

static int kv_run_stop(const char *text)
{
    static bp_exec_t ex;
    kv_begin();
    if (kv_rows(text, "cases", kv_stop_row, &ex) < 0) {
        fprintf(stderr, "stop: unreadable vector file\n");
        return 2;
    }
    return kv_file_end(text, "stop");
}

/* ── read_fail: the BUS_FAULT latch on a miss timeline ───────────────────── */
static int kv_read_fail_row(const int64_t *r, int n, unsigned long index, void *ctx)
{
    int64_t dt = r[0], cycles = r[1], runs = r[2];
    int32_t latch[2] = {-1, -1}, clear[2] = {-1, -1}, got[4];
    int nl = 0, nc = 0, i, k;
    uint8_t latched = 0;
    bp_read_fail_t rf;
    (void)ctx;
    if (n != 3 + 2 * (int)runs + 4) return 1;
    bp_read_fail_init(&rf);
    for (i = 0; i < cycles; i++) {
        uint8_t missed = 0, v;
        for (k = 0; k < runs; k++)
            if (i >= r[3 + 2 * k] && i < r[3 + 2 * k] + r[4 + 2 * k]) missed = 0x08;
        v = bp_read_fail_update(&rf, KV_T0 + i * dt, missed, latched);
        if (v == BP_RF_LATCH) {
            latched = 1;
            if (nl < 2) latch[nl] = i;
            nl++;
        } else if (v == BP_RF_CLEAR) {
            latched = 0;
            if (nc < 2) clear[nc] = i;
            nc++;
        }
    }
    got[0] = latch[0];
    got[1] = latch[1];
    got[2] = clear[0];
    got[3] = clear[1];
    kv_cases++;
    for (k = 0; k < 4; k++) {
        kv_mix((uint32_t)got[k]);
        if (got[k] != r[n - 4 + k]) {
            kv_report("read_fail", index, "the latch/clear cycles differ from the reference");
            break;
        }
    }
    return 0;
}

static int kv_run_read_fail(const char *text)
{
    kv_begin();
    if (kv_rows(text, "cases", kv_read_fail_row, NULL) < 0) {
        fprintf(stderr, "read_fail: unreadable vector file\n");
        return 2;
    }
    return kv_file_end(text, "read_fail");
}

/* ── the windows, V and the research's fuzz frame ────────────────────────── */
static const int32_t kv_lo[KV_N] = BP_SETPOINT_LO_INIT;
static const int32_t kv_hi[KV_N] = BP_SETPOINT_HI_INIT;
static const int32_t kv_v[KV_N] = BP_SETPOINT_V_INIT;

static int64_t kv_reach_us(uint32_t span, uint8_t mode)
{
    if (mode == BP_MODE_TELEOP) return BP_H_TELE_US;
    return span ? (int64_t)span + BP_GENERATOR_GRACE_US : 0;
}

/* gen_kernel_vectors.py::fuzz_frame, draw for draw. */
static void kv_fuzz_frame(kv_rng_t *r, uint8_t mode, bp_setpoint_t *f)
{
    static const int64_t spans[10] = {0, 0, 1, BP_SPAN_MIN_US - 1, BP_SPAN_MIN_US, 33333, 50000, BP_SPAN_MAX_US,
                                      BP_SPAN_MAX_US + 1, 4294967295};
    int j;
    int64_t pick;
    memset(f, 0, sizeof *f);
    if (kv_below(r, 5) == 0) {
        int64_t s_us = mode == BP_MODE_SETPOINT ? 33333 + BP_GENERATOR_GRACE_US : BP_H_TELE_US;
        for (j = 0; j < KV_N; j++) {
            int64_t q, v;
            if (kv_below(r, 2)) {
                q = kv_between(r, kv_hi[j] - 200, kv_hi[j]);
                v = (kv_hi[j] - q) * KV_MILLION / s_us;
                if (v > kv_v[j]) v = kv_v[j];
            } else {
                q = kv_between(r, kv_lo[j], kv_lo[j] + 200);
                v = (q - kv_lo[j]) * KV_MILLION / s_us;
                if (v > kv_v[j]) v = kv_v[j];
                v = -v;
            }
            f->tick[j] = (int16_t)q;
            f->v_ff[j] = (int16_t)v;
        }
        f->span_us = mode == BP_MODE_SETPOINT ? 33333u : 0u;
        return;
    }
    for (j = 0; j < KV_N; j++) {
        pick = kv_below(r, 3);
        if (pick == 0) f->tick[j] = (int16_t)kv_between(r, -200, 4300);
        else if (pick == 1) f->tick[j] = (int16_t)kv_between(r, kv_lo[j], kv_hi[j]);
        else {
            const int32_t opts[4] = {kv_lo[j], kv_hi[j], kv_lo[j] - 1, kv_hi[j] + 1};
            f->tick[j] = (int16_t)opts[kv_below(r, 4)];
        }
    }
    for (j = 0; j < KV_N; j++) {
        pick = kv_below(r, 4);
        if (pick == 0) f->v_ff[j] = (int16_t)kv_between(r, -32768, 32767);
        else if (pick == 1) f->v_ff[j] = (int16_t)kv_between(r, -3000, 3000);
        else if (pick == 2) f->v_ff[j] = 0;
        else {
            const int32_t opts[6] = {kv_v[j], -kv_v[j], kv_v[j] + 1, -kv_v[j] - 1, 32767, -32768};
            f->v_ff[j] = (int16_t)opts[kv_below(r, 6)];
        }
    }
    pick = kv_below(r, 11);
    f->span_us = (uint32_t)(pick == 10 ? kv_below(r, 200000) : spans[pick]);
    if (mode == BP_MODE_TELEOP && kv_below(r, 10) < 7) f->span_us = 0;
}

/* ── setpoint_validate: R0–R4 and rule 5 ─────────────────────────────────── */
static int kv_sp_row(const int64_t *r, int n, unsigned long index, void *ctx)
{
    bp_setpoint_t f;
    uint8_t mask, rule;
    int j;
    char what[96];
    (void)ctx;
    if (n != 16) return 1;
    memset(&f, 0, sizeof f);
    for (j = 0; j < KV_N; j++) {
        f.tick[j] = (int16_t)r[1 + j];
        f.v_ff[j] = (int16_t)r[7 + j];
    }
    f.span_us = (uint32_t)r[13];
    rule = bp_setpoint_check(&f, (uint8_t)r[0], &mask);
    kv_cases++;
    kv_mix(rule);
    kv_mix(mask);
    if (rule != r[14] || mask != r[15]) {
        snprintf(what, sizeof what, "rule %u mask 0x%02x, reference rule %" PRId64 " mask 0x%02" PRIx64, rule, mask,
                 r[14], (uint64_t)r[15]);
        kv_report("setpoint_validate", index, what);
    }
    return 0;
}

/* The 200 000-frame fuzz (gen_kernel_vectors.py::setpoint_fuzz): the block hash and the P1 count. */
static void kv_sp_fuzz(uint64_t seed, int64_t frames, uint32_t *hash, uint32_t *violations)
{
    kv_rng_t r = {seed};
    kv_fnv_t h;
    int64_t i, ages[6];
    int j, a;
    kv_fnv_init(&h);
    *violations = 0;
    for (i = 0; i < frames; i++) {
        uint8_t mode = i % 2 == 0 ? BP_MODE_SETPOINT : BP_MODE_TELEOP, mask, rule;
        bp_setpoint_t f;
        kv_fuzz_frame(&r, mode, &f);
        rule = bp_setpoint_check(&f, mode, &mask);
        kv_fnv_mix(&h, rule);
        kv_fnv_mix(&h, mask);
        if (rule == BP_SP_ACCEPT) {
            int64_t s = kv_reach_us(f.span_us, mode);
            ages[0] = 0;
            ages[1] = s / 3;
            ages[2] = s / 2;
            ages[3] = s;
            ages[4] = s + 1;
            ages[5] = 10 * s + 7;
            for (j = 0; j < KV_N; j++)
                for (a = 0; a < 6; a++) {
                    int64_t age = ages[a] < s ? ages[a] : s;
                    int64_t x = (int64_t)f.tick[j] * KV_MILLION + (int64_t)f.v_ff[j] * age;
                    if (x < (int64_t)kv_lo[j] * KV_MILLION || x > (int64_t)kv_hi[j] * KV_MILLION) (*violations)++;
                }
        }
    }
    *hash = h.value;
}

static int kv_sp_fuzz_row(const int64_t *r, int n, unsigned long index, void *ctx)
{
    uint32_t hash, violations;
    (void)ctx;
    if (n != 4) return 1;
    kv_sp_fuzz((uint64_t)r[0], r[1], &hash, &violations);
    kv_cases += (unsigned long)r[1];
    kv_mix(hash);
    if (hash != (uint32_t)r[2]) kv_report("setpoint_validate", index, "fuzz block hash differs");
    if (violations != 0 || r[3] != 0) kv_report("setpoint_validate", index, "an accepted target leaves W_j (P1)");
    return 0;
}

static int kv_run_setpoint_validate(const char *text)
{
    kv_begin();
    if (kv_rows(text, "cases", kv_sp_row, NULL) < 0 || kv_rows(text, "fuzz", kv_sp_fuzz_row, NULL) < 0) {
        fprintf(stderr, "setpoint_validate: unreadable vector file\n");
        return 2;
    }
    return kv_file_end(text, "setpoint_validate");
}

/* ── the generator's op sequences (both builds) ──────────────────────────── */
typedef struct {
    bp_gen_t g;
    bp_gen_inbox_t in;
    const char *family;
} kv_seq_t;

static int kv_seq_row(const int64_t *r, int n, unsigned long index, void *vctx)
{
    kv_seq_t *s = vctx;
    int32_t held[KV_N], goal[KV_N];
    int j;
    char what[128];
    kv_cases++;
    switch (r[0]) {
    case 0:
        if (n != 8) return 1;
        for (j = 0; j < KV_N; j++) held[j] = (int32_t)r[2 + j];
        bp_gen_enter(&s->g, &s->in, (uint8_t)r[1], held, 100);
        return 0;
    case 1: {
        bp_setpoint_t f;
        uint8_t mask, v;
        if (n != 16) return 1;
        memset(&f, 0, sizeof f);
        for (j = 0; j < KV_N; j++) {
            f.tick[j] = (int16_t)r[2 + j];
            f.v_ff[j] = (int16_t)r[8 + j];
        }
        f.span_us = (uint32_t)r[14];
        v = bp_gen_offer(&s->in, &f, r[1], &mask);
        kv_mix(v);
        if (v != r[15]) {
            snprintf(what, sizeof what, "offer verdict %u, reference %" PRId64, v, r[15]);
            kv_report(s->family, index, what);
        }
        return 0;
    }
    case 2:
        if (n != 8) return 1;
        bp_gen_cycle(&s->g, &s->in, r[1], goal);
        for (j = 0; j < KV_N; j++) {
            kv_mix((uint32_t)goal[j]);
            if (goal[j] != r[2 + j]) {
                snprintf(what, sizeof what, "cycle at %" PRId64 ": joint %d goal %" PRId32 ", reference %" PRId64,
                         r[1], j, goal[j], r[2 + j]);
                kv_report(s->family, index, what);
            }
        }
        return 0;
    case 3:
        bp_gen_leave(&s->g, &s->in);
        return 0;
    default:
        return 1;
    }
}

/* gen_kernel_vectors.py::closed_loop: frames through the generator, every goal in W_j; with the tracker
 * the goal's second difference ≤ A_s·h² + 2 ticks. */
static void kv_closed_loop(uint64_t seed, int64_t sequences, int64_t frames, uint32_t *hash, uint32_t *violations,
                           int32_t *max_d2)
{
    static const int64_t gaps[5] = {10000, 33333, 33333, 80000, 300000};
    static bp_gen_t g;
    static bp_gen_inbox_t in;
    kv_rng_t r = {seed};
    kv_fnv_t h;
    int64_t s, f;
    kv_fnv_init(&h);
    *violations = 0;
    *max_d2 = 0;
    for (s = 0; s < sequences; s++) {
        uint8_t mode = s % 2 == 0 ? BP_MODE_SETPOINT : BP_MODE_TELEOP, mask;
        int32_t p0[KV_N], goal[KV_N], prev[KV_N], prev2[KV_N];
        int64_t t = 0;
        int have = 0, j;
        memset(prev, 0, sizeof prev);
        memset(prev2, 0, sizeof prev2);
        for (j = 0; j < KV_N; j++) p0[j] = (int32_t)kv_between(&r, kv_lo[j], kv_hi[j]);
        memset(&g, 0, sizeof g);
        memset(&in, 0, sizeof in);
        bp_gen_enter(&g, &in, mode, p0, 100);
        for (f = 0; f < frames; f++) {
            bp_setpoint_t fr;
            int64_t gap, c, cycles;
            kv_fuzz_frame(&r, mode, &fr);
            (void)bp_gen_offer(&in, &fr, t + kv_below(&r, 2001), &mask);
            gap = gaps[kv_below(&r, 5)];
            cycles = gap / 10000 > 1 ? gap / 10000 : 1;
            for (c = 0; c < cycles; c++) {
                t += 10000;
                bp_gen_cycle(&g, &in, t, goal);
                for (j = 0; j < KV_N; j++) {
                    kv_fnv_mix(&h, (uint32_t)goal[j]);
                    if (goal[j] < kv_lo[j] || goal[j] > kv_hi[j]) (*violations)++;
                }
#if KV_TRACKER
                if (have >= 2) {
                    int32_t d2 = 0;
                    for (j = 0; j < KV_N; j++) {
                        int32_t d = goal[j] - 2 * prev[j] + prev2[j];
                        if (d < 0) d = -d;
                        if (d > d2) d2 = d;
                    }
                    if (d2 > *max_d2) *max_d2 = d2;
                    if ((int64_t)d2 * BP_TRACKER_Q > BP_TRACKER_STOP_AQ + 2 * BP_TRACKER_Q) (*violations)++;
                }
#endif
                memcpy(prev2, prev, sizeof prev);
                memcpy(prev, goal, sizeof goal);
                if (have < 2) have++;
            }
        }
    }
    *hash = h.value;
}

#if !KV_TRACKER
/* ── generator (tracker off) ─────────────────────────────────────────────── */
static int32_t kv_clamp_w(int j, int64_t x)
{
    return (int32_t)(x < kv_lo[j] ? kv_lo[j] : (x > kv_hi[j] ? kv_hi[j] : x));
}

static int kv_goal_row(const int64_t *r, int n, unsigned long index, void *ctx)
{
    int j = (int)r[0];
    int32_t goal;
    char what[128];
    (void)ctx;
    if (n != 7 || j < 0 || j >= KV_N) return 1;
    goal = r[1] == 0 ? kv_clamp_w(j, bp_gen_row_goal((int16_t)r[2], (int16_t)r[3], (uint32_t)r[4], r[5]))
                     : kv_clamp_w(j, r[2]);
    kv_cases++;
    kv_mix((uint32_t)goal);
    if (goal != r[6]) {
        snprintf(what, sizeof what, "goal %" PRId32 ", reference %" PRId64, goal, r[6]);
        kv_report("generator", index, what);
    }
    return 0;
}

static int kv_gen_fuzz_row(const int64_t *r, int n, unsigned long index, void *ctx)
{
    kv_rng_t rng = {(uint64_t)r[0]};
    kv_fnv_t h;
    int64_t i;
    (void)ctx;
    if (n != 4) return 1;
    kv_fnv_init(&h);
    for (i = 0; i < r[1]; i++) {
        int j = (int)kv_below(&rng, KV_N), kind = (int)kv_below(&rng, 3);
        int64_t q = kv_between(&rng, kv_lo[j], kv_hi[j]);
        int64_t v = kv_between(&rng, -kv_v[j], kv_v[j]);
        int64_t span = kind == 0 ? kv_between(&rng, BP_SPAN_MIN_US, BP_SPAN_MAX_US) : 0;
        int64_t age = kv_between(&rng, -20000, 200000);
        int32_t goal = kind == 0 ? kv_clamp_w(j, bp_gen_row_goal((int16_t)q, (int16_t)v, (uint32_t)span, age))
                                 : kv_clamp_w(j, q);
        kv_fnv_mix(&h, (uint32_t)goal);
    }
    kv_cases += (unsigned long)r[1];
    kv_mix(h.value);
    if (h.value != (uint32_t)r[2]) kv_report("generator", index, "fuzz block hash differs");
    return 0;
}

static int kv_gen_loop_row(const int64_t *r, int n, unsigned long index, void *ctx)
{
    uint32_t hash, violations;
    int32_t d2;
    (void)ctx;
    if (n != 5) return 1;
    kv_closed_loop((uint64_t)r[0], r[1], r[2], &hash, &violations, &d2);
    kv_cases += (unsigned long)r[1];
    kv_mix(hash);
    if (hash != (uint32_t)r[3]) kv_report("generator", index, "closed-loop block hash differs");
    if (violations != 0 || r[4] != 0) kv_report("generator", index, "a goal outside W_j");
    return 0;
}

static int kv_run_generator(const char *text)
{
    static kv_seq_t seq;
    memset(&seq, 0, sizeof seq);
    seq.family = "generator";
    kv_begin();
    if (kv_rows(text, "cases", kv_goal_row, NULL) < 0 || kv_rows(text, "sequences", kv_seq_row, &seq) < 0 ||
        kv_rows(text, "fuzz", kv_gen_fuzz_row, NULL) < 0 || kv_rows(text, "closed_loop", kv_gen_loop_row, NULL) < 0) {
        fprintf(stderr, "generator: unreadable vector file\n");
        return 2;
    }
    return kv_file_end(text, "generator");
}
#else
/* ── tracker (BP_TRACKER builds) ─────────────────────────────────────────── */
/* gen_kernel_vectors.py::LIMSETS 1–3 (0 is the arm spec): Vq, Aq, Jq, stop Aq, stop Jq, nv, nlin. */
static const int32_t kv_limsets[4][7] = {
    {0, 0, 0, 0, 0, 0, 0}, {7270, 512, 256, 650, 512, 2, 8}, {2560, 128, 26, 205, 51, 3, 12}, {7270, 1024, 768, 1024, 768, 1, 4}};

static void kv_limset_cfg(int limset, bp_track_cfg_t cfg[KV_N])
{
    int j;
    if (limset == 0) {
        bp_tracker_config(cfg, 100);
        return;
    }
    for (j = 0; j < KV_N; j++) {
        const int32_t *l = kv_limsets[limset];
        bp_law_init(&cfg[j].law, l[0], l[1], l[2], l[5]);
        bp_law_init(&cfg[j].stop, l[0], l[3], l[4], l[5]);
        cfg[j].lo = 128 * BP_TRACKER_Q;
        cfg[j].hi = 3967 * BP_TRACKER_Q;
        cfg[j].nv = l[5];
        cfg[j].nlin = l[6];
    }
}

static uint32_t kv_law_stream(uint64_t seed, int limset, int stream, int64_t cycles)
{
    kv_rng_t r = {seed};
    kv_fnv_t h;
    bp_track_cfg_t cfg[KV_N];
    bp_track_state_t st[KV_N];
    int32_t target[KV_N], frozen[KV_N];
    uint8_t braking[KV_N];
    int64_t k;
    int j;
    kv_fnv_init(&h);
    kv_limset_cfg(limset, cfg);
    for (j = 0; j < KV_N; j++) {
        int32_t p0 = (int32_t)kv_between(&r, cfg[j].lo / BP_TRACKER_Q, cfg[j].hi / BP_TRACKER_Q);
        bp_tracker_reset(&st[j], &cfg[j], p0);
        target[j] = p0 * BP_TRACKER_Q;
        braking[j] = 0;
        frozen[j] = 0;
    }
    for (k = 0; k < cycles; k++)
        for (j = 0; j < KV_N; j++) {
            const bp_track_cfg_t *c = &cfg[j];
            int32_t vt, pt;
            int law;
            if (stream == 0) target[j] += (int32_t)kv_between(&r, -3 * BP_TRACKER_Q, 3 * BP_TRACKER_Q);
            else if (stream == 1) {
                if (kv_below(&r, 50) == 0) target[j] = c->lo + (int32_t)kv_below(&r, c->hi - c->lo + 1);
            } else if (stream == 2) target[j] += (int32_t)kv_between(&r, -12 * BP_TRACKER_Q, 12 * BP_TRACKER_Q);
            else if (stream == 3) target[j] += ((k / 50) % 2 == 0 ? 1 : -1) * 45 * BP_TRACKER_Q;
            else target[j] = (k / 60) % 2 == 0 ? c->lo : c->hi;
            if (target[j] < c->lo) target[j] = c->lo;
            if (target[j] > c->hi) target[j] = c->hi;
            vt = stream != 1 ? (int32_t)kv_between(&r, -c->law.Vq, c->law.Vq) : 0;
            law = kv_below(&r, 100) < 15 ? BP_BRAKE : BP_TRACK;
            if (law == BP_BRAKE) {
                if (!braking[j]) frozen[j] = st[j].p;
                braking[j] = 1;
                pt = frozen[j];
            } else {
                braking[j] = 0;
                pt = target[j];
            }
            kv_fnv_mix(&h, (uint32_t)bp_track_step(c, &st[j], pt, vt, law));
        }
    return h.value;
}

static int kv_law_row(const int64_t *r, int n, unsigned long index, void *ctx)
{
    uint32_t hash;
    (void)ctx;
    if (n != 6 || r[1] < 0 || r[1] > 3) return 1;
    hash = kv_law_stream((uint64_t)r[0], (int)r[1], (int)r[2], r[3]);
    kv_cases += (unsigned long)r[3];
    kv_mix(hash);
    if (hash != (uint32_t)r[4]) kv_report("tracker", index, "law stream hash differs");
    return 0;
}

static int kv_trk_loop_row(const int64_t *r, int n, unsigned long index, void *ctx)
{
    uint32_t hash, violations;
    int32_t d2;
    (void)ctx;
    if (n != 6) return 1;
    kv_closed_loop((uint64_t)r[0], r[1], r[2], &hash, &violations, &d2);
    kv_cases += (unsigned long)r[1];
    kv_mix(hash);
    if (hash != (uint32_t)r[3] || d2 != r[5]) kv_report("tracker", index, "closed-loop block differs");
    if (violations != 0 || r[4] != 0) kv_report("tracker", index, "a goal outside W_j or a second difference over A_s");
    return 0;
}

/* BrakeNoReturn (gen_kernel_vectors.py::brake_no_return). */
static int kv_brake_row(const int64_t *r, int n, unsigned long index, void *ctx)
{
    bp_track_cfg_t cfg[KV_N];
    kv_fnv_t h;
    uint32_t violations = 0;
    long cases = 0;
    int j;
    (void)ctx;
    if (n != 3) return 1;
    kv_fnv_init(&h);
    bp_tracker_config(cfg, 100);
    for (j = 0; j < KV_N; j++) {
        const bp_track_cfg_t *c = &cfg[j];
        int32_t m;
        /* every multiple of 64 up to V, then V itself (Python: sorted(set(range(64, Vq + 1, 64)) | {Vq})) */
        for (m = 64;; m += 64) {
            int sign;
            int32_t speed = m < c->law.Vq ? m : c->law.Vq;
            for (sign = 1; sign >= -1; sign -= 2) {
                bp_track_state_t s;
                int32_t far = sign > 0 ? c->hi : c->lo, last = 0;
                int i, have = 0;
                bp_tracker_reset(&s, c, (c->lo + c->hi) / 2 / BP_TRACKER_Q);
                for (i = 0; i < 400; i++) {
                    if ((s.v < 0 ? -s.v : s.v) >= speed) break;
                    (void)bp_track_step(c, &s, far, sign * speed, BP_TRACK);
                }
                for (i = 0; i < 400; i++) {
                    int32_t g = bp_track_step(c, &s, 0, 0, BP_BRAKE);
                    if (have && (int64_t)(g - last) * sign < 0) violations++;
                    last = g;
                    have = 1;
                }
                kv_fnv_mix(&h, (uint32_t)last);
                cases++;
            }
            if (m >= c->law.Vq) break;
        }
    }
    kv_cases += (unsigned long)cases;
    kv_mix(h.value);
    if (cases != r[0] || h.value != (uint32_t)r[1]) kv_report("tracker", index, "BrakeNoReturn block differs");
    if (violations != 0 || r[2] != 0) kv_report("tracker", index, "the goal moved back while braking");
    return 0;
}

static int kv_run_tracker(const char *text)
{
    static kv_seq_t seq;
    memset(&seq, 0, sizeof seq);
    seq.family = "tracker";
    kv_begin();
    if (kv_rows(text, "sequences", kv_seq_row, &seq) < 0 || kv_rows(text, "law", kv_law_row, NULL) < 0 ||
        kv_rows(text, "closed_loop", kv_trk_loop_row, NULL) < 0 || kv_rows(text, "brake", kv_brake_row, NULL) < 0) {
        fprintf(stderr, "tracker: unreadable vector file\n");
        return 2;
    }
    return kv_file_end(text, "tracker");
}
#endif

/* ── sync_read_live: the SYNC_READ the kernel calls (busio.c) against the driver ────────────────
 * Every OP_SYNC_PARSE row of the fbus family (a reply stream and what today's driver's sync_read
 * returns for it) is played through bp_bus_sync_read on a HAL that serves the stream at once; the ids
 * asked for are 1 … n (as in the rows). An id must read OK with the driver's status byte and data exactly
 * when the driver returns it (an id not asked for, which the driver also returns, is not the kernel's
 * business). A read of 0 bytes is never asked by the board (busio refuses it): those rows are skipped. */
typedef struct {
    const uint8_t *data;
    size_t n, pos;
    int64_t now;
} kv_stream_t;

static kv_stream_t kv_stream;

static int64_t kv_hal_now(void *ctx)
{
    (void)ctx;
    return kv_stream.now;
}

static int kv_hal_link(void *ctx, const uint8_t *data, size_t n)
{
    (void)ctx;
    (void)data;
    (void)n;
    return 1;
}

static void kv_hal_send(void *ctx, const uint8_t *data, size_t n)
{
    (void)ctx;
    (void)data;
    kv_stream.now += (int64_t)n * BP_BUS_US_PER_BYTE;
}

static size_t kv_hal_recv(void *ctx, uint8_t *buf, size_t n, int64_t deadline_us, int64_t *first_byte_us)
{
    size_t got = kv_stream.n - kv_stream.pos;
    (void)ctx;
    if (got > n) got = n;
    if (got > 0 && first_byte_us != NULL) *first_byte_us = kv_stream.now;
    memcpy(buf, kv_stream.data + kv_stream.pos, got);
    kv_stream.pos += got;
    if (got < n && deadline_us > kv_stream.now) kv_stream.now = deadline_us; /* waited for the rest */
    else kv_stream.now += (int64_t)got * BP_BUS_US_PER_BYTE;
    return got;
}

static int64_t kv_sync_op;
static unsigned long kv_skipped;

static int kv_live_row(const int64_t *r, int n, unsigned long index, void *ctx)
{
    static uint8_t bytes[KV_ROW_CAP];
    bp_hal_t hal;
    uint8_t ids[BP_BUS_MAX_IDS];
    bp_bus_reply_t replies[BP_BUS_MAX_IDS];
    int64_t len, n_ids, count, at, results, k;
    char what[160];
    (void)ctx;
    if (r[0] != kv_sync_op) return 0;
    memset(&hal, 0, sizeof hal); /* every member not named here (a counter) stays absent */
    hal.now_us = kv_hal_now;
    hal.link_write = kv_hal_link;
    hal.bus_send = kv_hal_send;
    hal.bus_recv = kv_hal_recv;
    len = r[1];
    n_ids = r[2];
    count = r[3];
    if (n < 4 + count + 2 || count > KV_ROW_CAP || n_ids < 0) return 1;
    if (len < 1 || len > BP_BUS_MAX_READ || n_ids < 1 || n_ids > BP_BUS_MAX_IDS) {
        kv_skipped++;
        return 0;
    }
    for (k = 0; k < count; k++) bytes[k] = (uint8_t)r[4 + k];
    for (k = 0; k < n_ids; k++) ids[k] = (uint8_t)(k + 1);
    kv_stream.data = bytes;
    kv_stream.n = (size_t)count;
    kv_stream.pos = 0;
    kv_stream.now = 1000000;
    (void)bp_bus_sync_read(&hal, 56, (uint8_t)len, ids, (size_t)n_ids, replies);
    kv_cases++;
    at = 4 + count + 1; /* skip the driver's consumed count */
    results = r[at++];
    for (k = 0; k < n_ids; k++) {
        /* the driver's entry for id k + 1, if any */
        int64_t p = at, j, found = -1;
        for (j = 0; j < results; j++) {
            int64_t sid = r[p], dlen = r[p + 2];
            if (sid == k + 1) found = p;
            p += 3 + dlen;
        }
        kv_mix(replies[k].outcome == BP_BUS_REPLY_OK ? 1u : 0u);
        if ((found >= 0) != (replies[k].outcome == BP_BUS_REPLY_OK)) {
            snprintf(what, sizeof what, "id %d: live %s, driver %s", (int)(k + 1),
                     replies[k].outcome == BP_BUS_REPLY_OK ? "ok" : "no reply", found >= 0 ? "a reply" : "none");
            kv_report("sync_read_live", index, what);
            continue;
        }
        if (found >= 0) {
            int64_t m;
            int same = r[found + 1] == replies[k].error && r[found + 2] == len;
            for (m = 0; same && m < len; m++) same = r[found + 3 + m] == replies[k].data[m];
            for (m = 0; m < len; m++) kv_mix(replies[k].data[m]);
            if (!same) kv_report("sync_read_live", index, "the status byte or the data differ from the driver's");
        }
    }
    return 0;
}

static int kv_run_sync_read_live(const char *text)
{
    const char *p = strstr(text, "\"sync_parse\": ");
    if (p == NULL) {
        fprintf(stderr, "sync_read_live: no sync_parse op in the file\n");
        return 2;
    }
    kv_sync_op = strtoll(p + strlen("\"sync_parse\": "), NULL, 10);
    kv_skipped = 0;
    kv_begin();
    if (kv_rows(text, "cases", kv_live_row, NULL) < 0) {
        fprintf(stderr, "sync_read_live: unreadable vector file\n");
        return 2;
    }
    printf("sync_read_live skipped=%lu (a read of 0 bytes, never asked by the board)\n", kv_skipped);
    return kv_end("sync_read_live");
}

/* ── the collision stop (B16): the gravity model within its tolerance, the detector's decisions exactly ── */
#define KV_TAU_TOL_NNM 100000    /* 1·10⁻⁴ N·m: appendix protocol §7.4's tolerance of the float32 port */
/* What that tolerance allows joint j's residual, in 10⁻³ load units: |a_j| × 1·10⁻⁴ N·m, plus 1 for float32's
 * rounding of a prediction below 2 000 load units (0.12) and the file's own rounding (0.5). */
#define KV_RESIDUAL_TOL_MILLI(a) (((a) < 0 ? -(double)(a) : (double)(a)) * (double)KV_TAU_TOL_NNM * 1e-6 + 1.0)
#define KV_MODELS 8
static int64_t kv_worst;

static int kv_gravity_row(const int64_t *r, int n, unsigned long index, void *ctx)
{
    float q[BP_GRAVITY_N], tau[BP_GRAVITY_N];
    int j, bad = 0;
    (void)ctx;
    if (n != 2 * BP_GRAVITY_N) return 1;
    for (j = 0; j < BP_GRAVITY_N; j++) q[j] = (float)((double)r[j] / 1e6);
    bp_gravity_tau(q, tau);
    for (j = 0; j < BP_GRAVITY_N; j++) {
        double diff = (double)tau[j] * 1e9 - (double)r[BP_GRAVITY_N + j];
        int64_t err = (int64_t)(diff < 0 ? -diff : diff);
        if (err > kv_worst) kv_worst = err;
        if (err > KV_TAU_TOL_NNM) bad = 1;
    }
    kv_cases++;
    kv_mix((uint32_t)bad);
    if (bad) kv_report("gravity", index, "a torque more than 1e-4 N m from the driver's");
    return 0;
}

static int kv_run_gravity(const char *text)
{
    uint32_t want;
    kv_begin();
    kv_worst = 0;
    if (kv_rows(text, "poses", kv_gravity_row, NULL) < 0) {
        fprintf(stderr, "gravity: unreadable vector file\n");
        return 2;
    }
    if (!kv_get_hex(text, "hash", &want)) {
        fprintf(stderr, "gravity: no hash in the file\n");
        return 2;
    }
    if (want != kv_hash) kv_report("gravity", 0, "the verdicts' hash differs from the file's");
    printf("gravity max_err=%" PRId64 "\n", kv_worst);
    return kv_end("gravity");
}

typedef struct {
    bp_collision_model_t models[KV_MODELS];
    int n_models;
    bp_collision_t det;
    int64_t seq;
} kv_collision_t;

static int kv_model_row(const int64_t *r, int n, unsigned long index, void *vctx)
{
    kv_collision_t *x = vctx;
    bp_collision_model_t *m;
    int j;
    if (n != 1 + 7 * BP_COLLISION_N || r[0] != (int64_t)index || x->n_models >= KV_MODELS) return 1;
    m = &x->models[x->n_models++];
    for (j = 0; j < BP_COLLISION_N; j++) {
        m->a[j] = (float)((double)r[1 + j] / 1e6);
        m->b[j] = (float)((double)r[1 + BP_COLLISION_N + j] / 1e6);
        m->c[j] = (float)((double)r[1 + 2 * BP_COLLISION_N + j] / 1e6);
        m->d[j] = (float)((double)r[1 + 3 * BP_COLLISION_N + j] / 1e6);
        m->theta[j] = (float)((double)r[1 + 4 * BP_COLLISION_N + j] / 1e6);
        m->omega0_steps[j] = (int32_t)r[1 + 5 * BP_COLLISION_N + j];
        m->hang[j] = (float)((double)r[1 + 6 * BP_COLLISION_N + j] / 1e6);
    }
    return 0;
}

static int kv_cycle_row(const int64_t *r, int n, unsigned long index, void *vctx)
{
    kv_collision_t *x = vctx;
    int32_t pos[KV_N], vel[KV_N], load[KV_N];
    uint8_t status[KV_N];
    bp_collision_out_t out;
    int j, bad = 0;
    if (n != 4 + 4 * KV_N + 3 + BP_COLLISION_N || r[1] < 0 || r[1] >= x->n_models) return 1;
    if (index == 0 || r[0] != x->seq) bp_collision_reset(&x->det);
    x->seq = r[0];
    for (j = 0; j < KV_N; j++) {
        pos[j] = (int32_t)r[4 + j];
        vel[j] = (int32_t)r[4 + KV_N + j];
        load[j] = (int32_t)r[4 + 2 * KV_N + j];
        status[j] = (uint8_t)r[4 + 3 * KV_N + j];
    }
    bp_collision_step(&x->det, &x->models[r[1]], pos, vel, load, status, (uint8_t)r[2], (uint8_t)r[3], &out);
    kv_cases++;
    kv_mix(out.candidate);
    kv_mix(out.trip);
    kv_mix(out.overload);
    if (out.candidate != r[4 + 4 * KV_N] || out.trip != r[5 + 4 * KV_N] || out.overload != r[6 + 4 * KV_N]) bad = 1;
    for (j = 0; j < BP_COLLISION_N; j++) {
        double diff = (double)out.residual[j] * 1000.0 - (double)r[7 + 4 * KV_N + j];
        double err = diff < 0 ? -diff : diff;
        if ((int64_t)err > kv_worst) kv_worst = (int64_t)err;
        if (err > KV_RESIDUAL_TOL_MILLI(x->models[r[1]].a[j])) bad = 1;
    }
    if (bad) kv_report("collision", index, "a decision or a residual differs from the reference");
    return 0;
}

static int kv_scope_row(const int64_t *r, int n, unsigned long index, void *ctx)
{
    int got;
    (void)ctx;
    if (n != 4) return 1;
    got = bp_collision_in_scope((uint8_t)r[0], (uint8_t)r[1], (int)r[2]);
    kv_cases++;
    kv_mix((uint32_t)got);
    if (got != r[3]) kv_report("collision", index, "the scope differs from the reference");
    return 0;
}

static int kv_run_collision(const char *text)
{
    static kv_collision_t x;
    uint32_t decisions;
    memset(&x, 0, sizeof x);
    kv_begin();
    kv_worst = 0;
    if (kv_rows(text, "models", kv_model_row, &x) < 0 || kv_rows(text, "cycles", kv_cycle_row, &x) < 0) {
        fprintf(stderr, "collision: unreadable vector file\n");
        return 2;
    }
    decisions = kv_hash; /* the file's hash covers the cycles' decisions */
    if (kv_rows(text, "scope", kv_scope_row, NULL) < 0) {
        fprintf(stderr, "collision: unreadable scope table\n");
        return 2;
    }
    {
        uint32_t want;
        if (!kv_get_hex(text, "hash", &want)) {
            fprintf(stderr, "collision: no hash in the file\n");
            return 2;
        }
        if (want != decisions) kv_report("collision", 0, "the decisions' hash differs from the file's");
    }
    printf("collision max_err=%" PRId64 "\n", kv_worst);
    kv_hash = decisions;
    return kv_end("collision");
}

static int kv_hold_row(const int64_t *r, int n, unsigned long index, void *vctx)
{
    kv_collision_t *x = vctx;
    int32_t pos[KV_N], goal[KV_N], held[KV_N];
    int j, bad = 0;
    if (n != 4 + 3 * KV_N || r[0] < 0 || r[0] >= x->n_models) return 1;
    for (j = 0; j < KV_N; j++) {
        pos[j] = (int32_t)r[4 + j];
        goal[j] = (int32_t)r[4 + KV_N + j];
    }
    bp_collision_hold(&x->models[r[0]], (int)r[1], pos, goal, (uint8_t)r[2], (uint8_t)r[3], held);
    kv_cases++;
    for (j = 0; j < KV_N; j++) {
        kv_mix((uint32_t)held[j]);
        if (held[j] != r[4 + 2 * KV_N + j]) bad = 1;
    }
    if (bad) kv_report("hold", index, "a goal differs from the reference");
    return 0;
}

static int kv_run_hold(const char *text)
{
    static kv_collision_t x;
    uint32_t want;
    memset(&x, 0, sizeof x);
    kv_begin();
    if (kv_rows(text, "models", kv_model_row, &x) < 0 || kv_rows(text, "holds", kv_hold_row, &x) < 0 || !kv_get_hex(text, "hash", &want)) {
        fprintf(stderr, "hold: unreadable vector file\n");
        return 2;
    }
    if (want != kv_hash) kv_report("hold", 0, "the goals' hash differs from the file's");
    return kv_end("hold");
}

static int kv_run_info(void)
{
#ifdef BP_MUTANT
    int mutant = BP_MUTANT;
#else
    int mutant = 0;
#endif
    printf("char_min=%d sizeof_long=%u tracker=%d mutant=%d\n", (int)CHAR_MIN, (unsigned)sizeof(long), KV_TRACKER,
           mutant);
    return 0;
}

/* One family (the vector file's text, NULL for info). Returns the family's exit code; 3 = a family this
 * build does not run (the generator family without the tracker, the tracker family with it). */
static int run_kernel_family(const char *family, const char *text)
{
    if (strcmp(family, "info") == 0) return kv_run_info();
    if (text == NULL) {
        fprintf(stderr, "family %s needs its vector file\n", family);
        return 2;
    }
    if (strcmp(family, "stop") == 0) return kv_run_stop(text);
    if (strcmp(family, "read_fail") == 0) return kv_run_read_fail(text);
    if (strcmp(family, "sync_read_live") == 0) return kv_run_sync_read_live(text);
    if (strcmp(family, "setpoint_validate") == 0) return kv_run_setpoint_validate(text);
    if (strcmp(family, "gravity") == 0) return kv_run_gravity(text);
    if (strcmp(family, "collision") == 0) return kv_run_collision(text);
    if (strcmp(family, "hold") == 0) return kv_run_hold(text);
#if KV_TRACKER
    if (strcmp(family, "tracker") == 0) return kv_run_tracker(text);
#else
    if (strcmp(family, "generator") == 0) return kv_run_generator(text);
#endif
    if (strcmp(family, "generator") == 0 || strcmp(family, "tracker") == 0) {
        printf("family=%s not_in_this_build tracker=%d\n", family, KV_TRACKER);
        return 3;
    }
    fprintf(stderr, "unknown family %s\n", family);
    return 2;
}

int main(int argc, char **argv)
{
    char *text;
    int rc;
    if (argc == 5 && strcmp(argv[1], "closed_loop") == 0) {
        uint32_t hash, violations;
        int32_t d2;
        kv_closed_loop(strtoull(argv[2], NULL, 0), strtoll(argv[3], NULL, 10), strtoll(argv[4], NULL, 10), &hash,
                       &violations, &d2);
        printf("closed_loop sequences=%s frames=%s tracker=%d violations=%" PRIu32 " max_d2=%" PRId32
               " hash=%08" PRIx32 "\n",
               argv[3], argv[4], KV_TRACKER, violations, d2, hash);
        return violations == 0 ? 0 : 1;
    }
    if (argc == 2) return run_kernel_family(argv[1], NULL);
    if (argc != 3) {
        fprintf(stderr, "usage: %s <family> <file> | closed_loop <seed> <sequences> <frames> | info\n", argv[0]);
        return 2;
    }
    text = kv_slurp(argv[2]);
    if (text == NULL) {
        fprintf(stderr, "cannot read %s\n", argv[2]);
        return 2;
    }
    rc = run_kernel_family(argv[1], text);
    free(text);
    return rc;
}
