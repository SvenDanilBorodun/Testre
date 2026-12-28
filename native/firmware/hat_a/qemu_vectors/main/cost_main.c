/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * What one bus cycle costs the board's CPU, in instructions (spec B, B09; build.sh --qemu-board): the core
 * with its kernel on the ESP32 under QEMU's -icount, where the CPU's cycle counter advances by a fixed step
 * per instruction. Only the core's own code between two calls of the HAL is counted: the wire time and the
 * UART driver are not in it (bench B1 measures those), and neither are cache misses (QEMU has no cache).
 *
 * One line per load: "cost <name> <instructions of its dearest cycle> <calls of the HAL's clock in it>".
 */
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "board.h"
#include "esp_cpu.h"
#include "esp_system.h"
#include "fbus.h"
#include "generated/bp_codes.h"
#include "gravity.h"
#include "kernel.h"
#define MAX_IDS 20
#define QUEUE_CAP 512
#include "fake_bus.h"

#define N BP_ARM_N_SERVOS
#define ICOUNT_NS 16u /* fwbuild.py runs QEMU with -icount shift=4: 16 ns an instruction */

_Noreturn static void die(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    vprintf(fmt, ap);
    va_end(ap);
    printf("\ncost FAILED\n");
    fflush(stdout);
    exit(1);
}

static bp_board_t g_board;
static bp_kernel_t g_kernel;
static uint32_t g_from, g_cost, g_clock_reads;
static bp_word_t g_progress;

static void leave(void) { g_cost += esp_cpu_get_cycle_count() - g_from; }
static void enter(void) { g_from = esp_cpu_get_cycle_count(); }

static int64_t hal_now(void *ctx)
{
    (void)ctx;
    g_clock_reads++;
    return g_now;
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
    leave();
    (void)ctx;
    fake_send(data, n);
    enter();
}

static size_t hal_bus_recv(void *ctx, uint8_t *buf, size_t n, int64_t deadline_us, int64_t *first_byte_us)
{
    size_t got;
    leave();
    (void)ctx;
    got = fake_recv(buf, n, deadline_us, first_byte_us);
    enter();
    return got;
}

static bp_word_t g_idle_keep[2]; /* in RTC memory on the board, whose slower access an instruction count does not show */
static uint64_t hal_rtc_ticks(void *ctx) /* on the board: some 7 µs of waiting for the counter, once a heartbeat */
{
    (void)ctx;
    return (uint64_t)g_now * 3u / 20u + 1u;
}

static const bp_hal_t g_hal = {.now_us = hal_now, .link_write = hal_link_write, .bus_send = hal_bus_send,
                               .bus_recv = hal_bus_recv, .progress = &g_progress, .idle_keep = g_idle_keep,
                               .rtc_ticks = hal_rtc_ticks};

/* ── the host's side, outside the count ──────────────────────────────────── */
static uint32_t g_id;

static bp_msg_t *message(uint8_t type)
{
    static bp_msg_t m;
    memset(&m, 0, sizeof m);
    m.type = type;
    m.u.energise.cmd_id = ++g_id;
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

static void heartbeat(void)
{
    static bp_msg_t m;
    m.type = BP_TYPE_HEARTBEAT;
    m.u.heartbeat.session_nonce = 7;
    send(&m);
}

/* TRAJ of 60 points, 10 ms apart, from t0. */
static void path(uint8_t flags, uint64_t start_at, uint32_t t0)
{
    bp_msg_t *m = message(BP_TYPE_TRAJ);
    int k, j;
    m->u.traj.stops = g_kernel.stops;
    m->u.traj.flags = flags;
    m->u.traj.start_at_us = start_at;
    m->u.traj.n = BP_TRAJ_POINTS_MAX;
    for (k = 0; k < BP_TRAJ_POINTS_MAX; k++) {
        m->u.traj.points[k].t_us = t0 + (uint32_t)k * 10000u;
        for (j = 0; j < N; j++) m->u.traj.points[k].tick[j] = (int16_t)(2560 + (k * 7 + j) % 200);
    }
    send(m);
}

static uint32_t g_worst, g_worst_reads;

static void cycles(int n)
{
    while (n-- > 0) {
        g_now += BP_TICK_US;
        g_cost = 0;
        g_clock_reads = 0;
        enter();
        bp_board_bus_tick(&g_board);
        leave();
        if (g_cost > g_worst) {
            g_worst = g_cost;
            g_worst_reads = g_clock_reads;
        }
        bp_board_link_pump(&g_board);
        heartbeat();
    }
}

/* Rows of SETPOINT, 100 a second, which hold the arm where it stands. */
static void rows(int n)
{
    int j;
    while (n-- > 0) {
        static bp_msg_t m;
        m.type = BP_TYPE_SETPOINT;
        for (j = 0; j < N; j++) m.u.setpoint.tick[j] = (int16_t)g_kernel.held[j];
        send(&m);
        cycles(1);
    }
}

/* Present_Load of joints 1 to 5 as the collision stop expects it at rest. */
static void hold_the_arms_weight(void)
{
    static const int32_t sign[N] = BP_ARM_JOINT_SIGNS_INIT;
    float q[BP_GRAVITY_N], tau[BP_GRAVITY_N];
    int j;
    for (j = 0; j < BP_GRAVITY_N; j++) q[j] = (float)((g_kernel.pos[j] - BP_CENTER_TICK) * sign[j]) * BP_RAD_PER_TICK_F;
    bp_gravity_tau(q, tau);
    for (j = 0; j < BP_GRAVITY_N; j++) {
        int load = (int)(bp_collision_compiled.a[j] * tau[j] * (float)sign[j] + bp_collision_compiled.d[j]);
        put(&g_servos[j + 1], BP_REG_PRESENT_LOAD, load < 0 ? -load | 1 << BP_SIGN_BIT_LOAD : load);
    }
}

static void report(const char *name)
{
    printf("cost %s %u %u\n", name, (unsigned)((uint64_t)g_worst * 1000000u / (BP_CPU_KHZ / 1000u) / 1000u / ICOUNT_NS),
           (unsigned)g_worst_reads);
    g_worst = 0;
}

static void simple(uint8_t type, int32_t value)
{
    bp_msg_t *m = message(type);
    if (type == BP_TYPE_ENERGISE) m->u.energise.stops = g_kernel.stops;
    if (type == BP_TYPE_MODE) {
        m->u.mode.stops = g_kernel.stops;
        m->u.mode.mode = (uint8_t)value;
    }
    if (type == BP_TYPE_STOP) m->u.stop.kind = (uint8_t)value;
    if (type == BP_TYPE_DIAG_STATE_RING) m->u.diag_state_ring.count = (uint16_t)value;
    if (type == BP_TYPE_CONFIG) {
        m->u.config.key = value ? BP_CONFIG_KEY_COLLISION_SCOPE_ADD : BP_CONFIG_KEY_LINK_TIMEOUT_MS;
        m->u.config.value = value ? (uint32_t)value : 1000u;
    }
    send(m);
}

void app_main(void)
{
    static const bp_kernel_io_t io = {NULL, NULL};
    static bp_msg_t m;
    bp_boot_info_t info;
    int k, j;
    for (k = 1; k <= N; k++) {
        provision(k);
        put(&g_servos[k], BP_REG_PRESENT_POSITION, 2560);
    }
    memset(&info, 0, sizeof info);
    info.boot_id = 1;
    g_now = 30000;
    bp_board_init(&g_board, &g_hal, &info);
    bp_kernel_attach(&g_kernel, &g_board, &io);
    cycles(2);
    m.type = BP_TYPE_HELLO;
    m.u.hello.proto = BP_PROTO_MAX;
    m.u.hello.host_kind = BP_HOST_KIND_BENCH;
    m.u.hello.session_nonce = 7;
    send(&m);
    heartbeat();
    g_worst = 0;
    printf("COST begin\n");
    cycles(40);
    report("limp");
    simple(BP_TYPE_ENERGISE, 0);
    cycles(1);
    if (g_kernel.state != BP_KERNEL_STATE_HOLD) die("ENERGISE left state %u", g_kernel.state);
    report("energise");
    path(0, 0, 0);
    for (k = 1; k < 8; k++) path(1u << BP_TRAJ_FLAGS_BIT_APPEND, 0, (uint32_t)k * 600000u);
    cycles(1);
    if (g_kernel.exec.count < 470u) die("the queue holds %u points", g_kernel.exec.count);
    report("traj_eight_appends");
    cycles(100);
    report("moving");
    /* The dearest command, spliced deep into a full queue. A frame of 60 points is 1 KB, 5 ms of the wire: two
     * a cycle, and five at once at most, after a link task held up (hal_link.c LINK_RX_BUF, and one on the wire). */
    for (k = 0; k < 5; k++) path(1u << BP_TRAJ_FLAGS_BIT_FROM_CURRENT, (uint64_t)g_now + 3500000u, 10000);
    cycles(1);
    report("traj_five_splices");
    for (k = 0; k < (int)BP_KCMD_QUEUE; k++) simple(BP_TYPE_CONFIG, 0);
    simple(BP_TYPE_DIAG_STATE_RING, 1000);
    cycles(8);
    report("moving_ring_download");
    simple(BP_TYPE_STOP, 1);
    cycles(2);
    simple(BP_TYPE_MODE, BP_MODE_SETPOINT);
    cycles(1);
    g_worst = 0;
    for (k = 0; k < 40; k++) {
        m.type = BP_TYPE_SETPOINT;
        for (j = 0; j < N; j++) {
            m.u.setpoint.tick[j] = (int16_t)(2560 + k);
            m.u.setpoint.v_ff[j] = 100;
        }
        m.u.setpoint.span_us = 33333;
        send(&m);
        cycles(1);
    }
    if (g_kernel.state != BP_KERNEL_STATE_SETPOINT || g_kernel.goal[0] == 2560) die("SETPOINT did not run");
    report("setpoint");
    /* The collision stop judging every cycle (SETPOINT, which CONFIG arms while the model is not fitted; its gravity model): each
     * servo reports the load it holds. */
    simple(BP_TYPE_MODE, BP_MODE_HOLD);
    cycles(1);
    hold_the_arms_weight();
    simple(BP_TYPE_CONFIG, 1 << BP_COLLISION_SCOPE_BIT_SETPOINT);
    simple(BP_TYPE_MODE, BP_MODE_SETPOINT);
    rows(BP_COLLISION_SETTLE_US / BP_TICK_US + 1);
    g_worst = 0;
    rows(40);
    if (!g_kernel.armed || g_kernel.state != BP_KERNEL_STATE_SETPOINT) die("the collision stop was not judging");
    report("setpoint_armed");
    put(&g_servos[2], BP_REG_PRESENT_LOAD, 1000);
    rows(BP_COLLISION_DEBOUNCE_CYCLES);
    if (!(g_kernel.latch & (1u << BP_LATCH_BIT_COLLISION))) die("the collision stop did not trip");
    report("collision_trip");
    /* What a fitted model adds to the cycle of a trip, which this image does not have: the hang of the pose. */
    {
        int32_t held[BP_ARM_N_SERVOS];
        g_cost = 0;
        enter();
        bp_collision_hold(&bp_collision_compiled, 1, g_kernel.pos, g_kernel.goal, 0x3F, 0, held);
        leave();
        if (held[2] == g_kernel.pos[2]) die("the hold gave no hang");
        g_worst = g_cost;
        report("hold_with_hang");
    }
    for (k = 1; k <= N; k++) g_servos[k].present = 0;
    cycles(20);
    report("all_servos_missing");
    cycles(100);
    report("bus_fault");
    printf("COST end\n");
    fflush(stdout);
    esp_restart();
}
