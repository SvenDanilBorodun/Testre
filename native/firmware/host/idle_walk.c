/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The idle torque-off across restarts, walked at random (spec B, B09; D-20261223-idle-count-survives-restarts;
 * after the checker's walk). One board on six torqued servos lives many lives. Each ends between two cycles or, if
 * asked, inside one; by a reset that leaves the RTC alone, by one that restarts its counter, or by a power-on that
 * keeps, spoils or replaces the two kept words. Some starts break off before their first cycle. A host comes,
 * speaks, energises and goes.
 *
 * THE TRUTH is the last of: a HEARTBEAT the board's link side took, an ENERGISE whose torque reached the servos,
 * the power-on. The arm must never be let go before the truth plus BP_T_IDLE_TORQUE_OFF_US.
 *
 *   idle_walk <seed> <lives> <oscillator: permille it runs faster than it measured> <permille by which two starts
 *             measure it differently> <seconds the counter has run already> <1: lives also end inside a cycle>
 *
 * Prints "falls=<n> early=<n> named=<n> late_ms=<the latest after its time, of falls no reset of the RTC delayed>".
 * named, of the early ones: the HEARTBEAT or ENERGISE fell into the very cycle in which the board died, which kept
 * nothing of it (the decision file names that gap).
 */
#include <setjmp.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "board.h"
#include "fbus.h"
#include "generated/bp_codes.h"
#include "kernel.h"
#define MAX_IDS 20
#define QUEUE_CAP 512
#include "fake_bus.h"

#define N BP_ARM_N_SERVOS
#define SECOND INT64_C(1000000)
#define TICKS_PER_US 0.15
/* The board counts from the begin of the cycle that energised; the truth is the end of that write on the wire. */
#define WITHIN_A_CYCLE 5000
enum { SOFTWARE = 3, PANIC = 4, TASK_WATCHDOG = 6, OTHER_WATCHDOG = 7, POWER_ON = 1, BROWN_OUT = 9 };

_Noreturn static void die(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    vfprintf(stderr, fmt, ap);
    va_end(ap);
    fputc('\n', stderr);
    exit(2);
}

/* ── chance ─────────────────────────────────────────────────────────────── */
static uint64_t g_chance;
static uint32_t below(uint32_t n)
{
    g_chance = g_chance * UINT64_C(6364136223846793005) + UINT64_C(1442695040888963407);
    return (uint32_t)(g_chance >> 33) % n;
}
static int one_in(uint32_t n) { return below(n) == 0u; }

/* ── the world: the arm, the RTC, the truth ─────────────────────────────── */
static bp_board_t g_board;
static bp_kernel_t g_kernel;
static bp_word_t g_keep[2], g_progress;
static int64_t g_booted;          /* g_now when the board's clock was 0 */
static double g_ticks, g_faster;  /* the counter, and how much faster it runs than TICKS_PER_US */
static int64_t g_ticks_at;
static int64_t g_truth, g_truth_kept; /* kept: as the last whole cycle knew it */
static int g_lost, g_delayed;     /* the truth's event died with its cycle; the counter began again since the truth */
static uint32_t g_falls, g_early, g_named;
static int64_t g_latest;
static jmp_buf g_death;
static int g_die_in = -1;         /* calls of the HAL until this life ends inside a cycle (-1: it does not) */

static uint64_t rtc(void)
{
    g_ticks += (double)(g_now - g_ticks_at) * TICKS_PER_US * g_faster;
    g_ticks_at = g_now;
    return (uint64_t)g_ticks;
}

static int torqued(void)
{
    int id, on = 0;
    for (id = 1; id <= N; id++) on += g_servos[id].regs[BP_REG_TORQUE_ENABLE] == 1u;
    return on;
}

static void torque_all(void)
{
    int id;
    for (id = 1; id <= N; id++) g_servos[id].regs[BP_REG_TORQUE_ENABLE] = 1;
}

static void event_of_a_host(void) { g_truth = g_now; }

static void let_go(void)
{
    int64_t after = g_now - g_truth;
    g_falls++;
    if (after < BP_T_IDLE_TORQUE_OFF_US - WITHIN_A_CYCLE) {
        g_early++;
        g_named += g_lost != 0;
    } else if (!g_delayed && after - BP_T_IDLE_TORQUE_OFF_US > g_latest) {
        g_latest = after - BP_T_IDLE_TORQUE_OFF_US;
    }
}

/* ── the board's HAL ────────────────────────────────────────────────────── */
static void maybe_die(void)
{
    if (g_die_in >= 0 && g_die_in-- == 0) longjmp(g_death, 1);
}

static int64_t hal_now(void *ctx)
{
    (void)ctx;
    return g_now - g_booted;
}

static int hal_link_write(void *ctx, const uint8_t *data, size_t n)
{
    (void)ctx;
    (void)data;
    (void)n;
    return 1;
}

static void hal_bus_send(void *ctx, const uint8_t *data, size_t n)
{
    int before = torqued();
    (void)ctx;
    maybe_die();
    fake_send(data, n);
    if (before != 0 && torqued() == 0) let_go();
    if (before < N && torqued() == N) event_of_a_host(); /* an ENERGISE reached the arm */
}

static size_t hal_bus_recv(void *ctx, uint8_t *buf, size_t n, int64_t deadline_us, int64_t *first_byte_us)
{
    int64_t first = -1;
    size_t got;
    (void)ctx;
    maybe_die();
    got = fake_recv(buf, n, deadline_us + g_booted, &first);
    if (got > 0u && first_byte_us != NULL) *first_byte_us = first - g_booted;
    return got;
}

static uint64_t hal_rtc_ticks(void *ctx)
{
    (void)ctx;
    maybe_die();
    return rtc();
}

static const bp_hal_t g_hal = {.now_us = hal_now, .link_write = hal_link_write, .bus_send = hal_bus_send,
                               .bus_recv = hal_bus_recv, .progress = &g_progress, .idle_keep = g_keep,
                               .rtc_ticks = hal_rtc_ticks};

/* ── the host ───────────────────────────────────────────────────────────── */
static bp_msg_t *message(uint8_t type)
{
    static bp_msg_t m;
    memset(&m, 0, sizeof m);
    m.type = type;
    return &m;
}

static void send(const bp_msg_t *m)
{
    static uint8_t payload[BP_MAX_PAYLOAD], wire[BP_MAX_ENCODED + 1];
    static uint16_t seq;
    size_t len = 0, n = 0;
    if (bp_msg_encode(m, payload, sizeof payload, &len) != BP_MSG_OK ||
        bp_frame_encode(m->type, seq++, payload, len, wire, sizeof wire, &n) != 0)
        die("cannot build type %u", m->type);
    bp_board_link_rx(&g_board, wire, n);
}

static struct {
    int here;
    int64_t comes, goes, speaks;
} g_host;

static void host(int inside)
{
    bp_msg_t *m;
    if (!g_host.here && g_now >= g_host.comes) {
        g_host.here = 1;
        g_host.goes = g_now + (one_in(2) ? below(400000) : below(12) * SECOND);
        g_host.speaks = g_now;
        m = message(BP_TYPE_HELLO);
        m->u.hello.proto = BP_PROTO_MAX;
        m->u.hello.host_kind = BP_HOST_KIND_BENCH;
        m->u.hello.session_nonce = 7;
        send(m);
    }
    if (g_host.here && g_now >= g_host.goes) {
        g_host.here = 0;
        g_host.comes = g_now + below(45) * SECOND;
    }
    if (!g_host.here) return;
    if (g_now >= g_host.speaks) {
        m = message(BP_TYPE_HEARTBEAT);
        m->u.heartbeat.session_nonce = 7;
        send(m);
        event_of_a_host();
        g_host.speaks = g_now + 50000;
        if (inside && one_in(400)) g_die_in = (int)below(20);
    }
    if (torqued() == 0 && one_in(4)) {
        static uint32_t id;
        m = message(BP_TYPE_ENERGISE);
        m->u.energise.cmd_id = ++id;
        m->u.energise.stops = g_kernel.stops;
        send(m);
        if (inside && one_in(20)) g_die_in = 6 + (int)below(60);
    }
}

/* ── the lives ──────────────────────────────────────────────────────────── */
/* What the reset before this start left: a new power-on is a new truth, a counter that begins again delays. */
static void reset_by(int reason)
{
    if (reason == TASK_WATCHDOG) g_now += SECOND;     /* it waited that long */
    if (reason == POWER_ON || reason == BROWN_OUT || (reason == OTHER_WATCHDOG && one_in(2))) {
        (void)rtc();
        g_ticks = 0;
        g_delayed = reason == OTHER_WATCHDOG;
    }
    if (reason == POWER_ON || reason == BROWN_OUT) {
        g_truth = g_truth_kept = g_now;
        g_lost = 0;
        switch (below(6)) { /* the memory without power: most often as it was */
        case 0: atomic_store(&g_keep[0], below(1u << 31)); break;
        case 1: atomic_store(&g_keep[1], UINT32_MAX); break;
        case 2:
            atomic_store(&g_keep[0], 0u);
            atomic_store(&g_keep[1], 0u);
            break;
        default: break;
        }
    }
}

/* The board from its first tick until `g_now >= end`, or until it dies inside a cycle. */
static void live(int64_t end, int inside)
{
    static int64_t next;
    static uint32_t cycles;
    next = g_now;
    cycles = 0;
    g_die_in = -1;
    if (setjmp(g_death)) return;
    while (g_now < end) {
        if (g_now < next) g_now = next;
        while (next <= g_now) next += BP_TICK_US;
        if (cycles > 0u) host(inside);
        if (inside && one_in(20000)) g_die_in = (int)below(24);
        bp_board_bus_tick(&g_board);
        bp_board_link_pump(&g_board);
        if (g_truth != g_truth_kept) g_lost = g_delayed = 0;
        g_truth_kept = g_truth;
        cycles++;
    }
}

int main(int argc, char **argv)
{
    static const bp_kernel_io_t io = {NULL, NULL};
    static const int reasons[] = {SOFTWARE, PANIC, PANIC, TASK_WATCHDOG, TASK_WATCHDOG, OTHER_WATCHDOG, POWER_ON, BROWN_OUT};
    static uint32_t life, lives;
    static int inside, reason = POWER_ON, id;
    static double differs;
    if (argc != 7) die("usage: %s <seed> <lives> <faster> <differs> <age s> <inside>", argv[0]);
    g_chance = strtoull(argv[1], NULL, 10) * UINT64_C(0x9E3779B97F4A7C15) + 77u;
    lives = (uint32_t)strtoul(argv[2], NULL, 10);
    g_faster = 1.0 + atof(argv[3]) / 1000.0;
    differs = atof(argv[4]) / 1000.0;
    inside = atoi(argv[6]);
    for (id = 1; id <= N; id++) provision(id);
    torque_all();
    g_now = SECOND;
    g_ticks_at = g_now;
    for (life = 0; life < lives; life++) {
        bp_boot_info_t info;
        double measured = TICKS_PER_US * (1.0 + differs * ((double)below(2001) / 1000.0 - 1.0));
        reset_by(reason);
        if (life == 0u) g_ticks = atof(argv[5]) * 1e6 * TICKS_PER_US; /* a board that has had power for so long */
        g_now += 300000 + below(300000);
        reason = reasons[below(sizeof reasons / sizeof reasons[0])];
        if (one_in(12)) continue; /* this start broke off before its first cycle */
        g_booted = g_now;
        memset(&g_host, 0, sizeof g_host);
        g_host.comes = g_now + (one_in(3) ? below(2000000) : below(60) * SECOND / 2);
        memset(&info, 0, sizeof info);
        info.boot_id = life + 1u;
        info.reset_reason = (uint8_t)reason;
        info.rtc_tick_q19 = (uint32_t)((1 << 19) / measured);
        bp_board_init(&g_board, &g_hal, &info);
        bp_kernel_attach(&g_kernel, &g_board, &io);
        live(g_now + 20000 + (one_in(5) ? below(60) * SECOND : one_in(3) ? below(20) * SECOND / 2 : below(3000000)), inside);
        if (g_truth != g_truth_kept) {
            g_lost = 1;
            g_truth_kept = g_truth;
        }
        if (inside && one_in(6)) atomic_fetch_add(&g_keep[0], 1000u); /* the reset came between the two words */
        if (torqued() == 0 && one_in(3)) { /* somebody energised the arm anew, and the board began anew */
            torque_all();
            g_truth = g_truth_kept = g_now;
            g_lost = 0;
            atomic_store(&g_keep[1], 0u);
        }
    }
    printf("falls=%u early=%u named=%u late_ms=%lld\n", g_falls, g_early, g_named, (long long)(g_latest / 1000));
    return 0;
}
