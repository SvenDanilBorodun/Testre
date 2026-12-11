/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * Host harness of the board core (spec B, B03): a recording HAL and a fake Feetech bus on
 * simulated time, driven by a scenario on stdin (coreharness.py builds and runs it). Built with
 * cc -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined -DBP_HOST_BUILD
 * -DBP_VARIANT=<1|2|3>.
 *
 * Output, one line each: "bus_tx <board us> <hex>" for every packet the core sends on the servo
 * bus, "link_tx <board us> <hex>" for every write to the host link.
 *
 * Scenario commands (one per line; a servo keeps its registers across a board reset):
 *   servo <id> <reg>=<value> …   set a register (2 bytes for the STS 16-bit registers);
 *                                noread=<reg> makes the servo ignore READs that start there,
 *                                reads=0 every READ (it still answers PING)
 *   absent <id> | add <id>       remove a servo / add a provisioned one (ids 1..6 exist at start)
 *   corrupt <id>                 the servo's replies carry a wrong checksum
 *   turn <id>|all <us>           the servo's turnaround (default 20 µs)
 *   boot [reset_reason]          (re)start the board: a fresh random boot_id, the boot probe
 *   rx <hex>                     bytes from the host
 *   tick [n]                     n bus ticks of 10 ms
 *   ring <n>                     append n snapshots to the state ring (B08's bus cycle will)
 * --serve: the same commands, read as they come; between them the board ticks on its own.
 */
#define _POSIX_C_SOURCE 200809L

#include <errno.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/select.h>
#include <unistd.h>

#include "board.h"
#include "fbus.h"
#include "generated/bp_arm_spec.h"

#define MAX_IDS 254
#define QUEUE_CAP 8192
#define BOOT_US 30000 /* ROM and bootloader before app_main (simulated) */

typedef struct {
    int present;
    int corrupt;
    int reads;  /* 0: the servo answers PING but no READ */
    int noread; /* a READ starting at this register gets no reply (-1: none) */
    int turn_us;
    uint8_t regs[256];
} servo_t;

static servo_t g_servos[MAX_IDS];
static int64_t g_now;
static int64_t g_next_tick;
static uint32_t g_boot_count;
static int g_lock_depth;
static uint8_t g_q_byte[QUEUE_CAP];
static int64_t g_q_time[QUEUE_CAP];
static size_t g_q_head, g_q_tail;
static bp_board_t g_board;
static int g_booted;

static void die(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    vfprintf(stderr, fmt, ap);
    va_end(ap);
    fputc('\n', stderr);
    exit(2);
}

static void print_hex(const char *tag, int64_t t, const uint8_t *data, size_t n)
{
    size_t k;
    printf("%s %lld ", tag, (long long)t);
    for (k = 0; k < n; k++) printf("%02x", data[k]);
    printf("\n");
}

/* ── the fake bus ────────────────────────────────────────────────────────── */
static int two_byte_register(int reg)
{
    static const int regs[] = {3, 9, 11, 16, 28, 31, 42, 44, 46, 48, 56, 58, 60, 69};
    size_t k;
    for (k = 0; k < sizeof regs / sizeof regs[0]; k++)
        if (regs[k] == reg) return 1;
    return 0;
}

static void put(servo_t *s, int reg, int value)
{
    s->regs[reg] = (uint8_t)(value & 0xFF);
    if (two_byte_register(reg) || value > 255) s->regs[reg + 1] = (uint8_t)((value >> 8) & 0xFF);
}

static void provision(int id)
{
    static const int lo[BP_ARM_N_SERVOS] = BP_ARM_WINDOW_LO_INIT;
    static const int hi[BP_ARM_N_SERVOS] = BP_ARM_WINDOW_HI_INIT;
    static const int max_torque[BP_ARM_N_SERVOS] = BP_FP_MAX_TORQUE_INIT;
    servo_t *s = &g_servos[id];
    int j = (id >= 1 && id <= BP_ARM_N_SERVOS) ? id - 1 : 0;
    memset(s, 0, sizeof *s);
    s->present = 1;
    s->reads = 1;
    s->noread = -1;
    s->turn_us = 20;
    s->regs[0] = 3; /* firmware 3.10 */
    s->regs[1] = 10;
    put(s, 3, (j == 1 || j == 2) ? BP_STS3250_MODEL_NUMBER : BP_STS3215_MODEL_NUMBER);
    s->regs[5] = (uint8_t)id;
    s->regs[7] = BP_RETURN_DELAY;
    s->regs[8] = BP_RESPONSE_STATUS_LEVEL;
    put(s, 9, lo[j]);
    put(s, 11, hi[j]);
    put(s, 16, max_torque[j]);
    put(s, 28, BP_PROTECTION_CURRENT);
    s->regs[30] = BP_ANGULAR_RESOLUTION_SINGLE_TURN;
    put(s, 36, BP_OVERLOAD_TORQUE);
    s->regs[41] = BP_WRITE_ACCELERATION;
    put(s, 42, (lo[j] + hi[j]) / 2);
    put(s, 48, max_torque[j]);
    s->regs[55] = 1;
    put(s, 56, (lo[j] + hi[j]) / 2);
    s->regs[62] = 120;
    s->regs[63] = 30;
}

static void queue_byte(uint8_t byte, int64_t t)
{
    if (g_q_tail >= QUEUE_CAP) die("reply queue full");
    g_q_byte[g_q_tail] = byte;
    g_q_time[g_q_tail] = t;
    g_q_tail++;
}

/* Schedules a status reply starting t_start + the servo's turnaround; returns when it ends. */
static int64_t reply(int id, const uint8_t *params, size_t n, int64_t t_start)
{
    servo_t *s = &g_servos[id];
    uint8_t pkt[BP_FBUS_MAX_STATUS_LEN + 6];
    size_t k, len = 6 + n;
    int64_t t = t_start + s->turn_us;
    pkt[0] = 0xFF;
    pkt[1] = 0xFF;
    pkt[2] = (uint8_t)id;
    pkt[3] = (uint8_t)(n + 2);
    pkt[4] = 0; /* status byte */
    if (n) memcpy(pkt + 5, params, n);
    pkt[len - 1] = bp_fbus_checksum(pkt + 2, len - 3);
    if (s->corrupt) pkt[len - 1] ^= 0x5A;
    for (k = 0; k < len; k++) queue_byte(pkt[k], t + (int64_t)(k + 1) * 10);
    return t + (int64_t)len * 10;
}

static int answers(int id, int addr)
{
    return id >= 0 && id < MAX_IDS && g_servos[id].present && g_servos[id].noread != addr &&
           (addr == -2 || g_servos[id].reads);
}

static void bus_process(const uint8_t *pkt, size_t n, int64_t t_end)
{
    bp_fbus_status_t st;
    size_t consumed = 0, k;
    int64_t t = t_end;
    if (bp_fbus_parse_status(pkt, n, &consumed, &st) != BP_FBUS_OK) die("bus: unparsable packet");
    switch (st.error) { /* an instruction packet: the "error" byte is the instruction */
    case BP_FBUS_INSTR_PING:
        if (answers(st.id, -2)) reply(st.id, NULL, 0, t);
        break;
    case BP_FBUS_INSTR_READ:
        if (answers(st.id, st.params[0]) && st.params[0] + st.params[1] <= 256)
            reply(st.id, g_servos[st.id].regs + st.params[0], st.params[1], t);
        break;
    case BP_FBUS_INSTR_WRITE:
        if (st.id < MAX_IDS && g_servos[st.id].present && st.params[0] + st.n_params - 1u <= 256u) {
            memcpy(g_servos[st.id].regs + st.params[0], st.params + 1, st.n_params - 1u);
            reply(st.id, NULL, 0, t);
        }
        break;
    case BP_FBUS_INSTR_SYNC_READ:
        for (k = 2; k < st.n_params; k++)
            if (answers(st.params[k], st.params[0]) && st.params[0] + st.params[1] <= 256)
                t = reply(st.params[k], g_servos[st.params[k]].regs + st.params[0], st.params[1], t);
        break;
    case BP_FBUS_INSTR_SYNC_WRITE: {
        size_t dlen = st.params[1];
        for (k = 2; k + 1u + dlen <= st.n_params; k += dlen + 1u) {
            int id = st.params[k];
            if (id < MAX_IDS && g_servos[id].present && st.params[0] + dlen <= 256u)
                memcpy(g_servos[id].regs + st.params[0], st.params + k + 1, dlen);
        }
        break;
    }
    default:
        die("bus: unknown instruction 0x%02x", st.error);
    }
}

/* ── the recording HAL ───────────────────────────────────────────────────── */
static int64_t hal_now(void *ctx)
{
    (void)ctx;
    return g_now;
}

static void hal_link_write(void *ctx, const uint8_t *data, size_t n)
{
    (void)ctx;
    print_hex("link_tx", g_now, data, n);
}

static void hal_bus_send(void *ctx, const uint8_t *data, size_t n)
{
    (void)ctx;
    print_hex("bus_tx", g_now, data, n);
    g_q_head = g_q_tail = 0; /* stale bytes are dropped */
    g_now += (int64_t)n * 10;
    bus_process(data, n, g_now);
}

static size_t hal_bus_recv(void *ctx, uint8_t *buf, size_t n, int64_t deadline, int64_t *first)
{
    size_t got = 0;
    (void)ctx;
    while (got < n && g_q_head < g_q_tail && g_q_time[g_q_head] <= deadline) {
        if (got == 0 && first != NULL) *first = g_q_time[g_q_head] > g_now ? g_q_time[g_q_head] : g_now;
        if (g_q_time[g_q_head] > g_now) g_now = g_q_time[g_q_head];
        buf[got++] = g_q_byte[g_q_head++];
    }
    if (got < n && deadline > g_now) g_now = deadline;
    return got;
}

static void hal_lock(void *ctx)
{
    (void)ctx;
    if (g_lock_depth++ != 0) die("lock taken twice: the core nests its lock");
}

static void hal_unlock(void *ctx)
{
    (void)ctx;
    if (--g_lock_depth != 0) die("unlock without a lock");
}

static const bp_hal_t g_hal = {NULL, hal_now, hal_link_write, hal_bus_send, hal_bus_recv, hal_lock, hal_unlock,
                                NULL /* no monitor here: nothing counts the bus progress */};

static uint32_t random_boot_id(void)
{
    uint32_t id = 0;
    FILE *f = fopen("/dev/urandom", "rb");
    if (f == NULL) die("no /dev/urandom");
    while (id == 0)
        if (fread(&id, sizeof id, 1, f) != 1) die("short read of /dev/urandom");
    fclose(f);
    return id;
}

static void boot(uint8_t reason)
{
    bp_boot_info_t info;
    memset(&info, 0, sizeof info);
    info.boot_id = random_boot_id();
    info.boot_count = ++g_boot_count;
    info.build_number = 1;
    info.chip_rev = 301;
    info.reset_reason = reason;
    info.mac[0] = 0x02;
    info.mac[5] = 0x01;
    memcpy(info.fw_version, "b1-host", 7);
    info.git_sha[19] = 0x01;
    g_now = BOOT_US; /* esp_timer starts again at 0 on every reset */
    g_next_tick = BOOT_US;
    g_q_head = g_q_tail = 0;
    bp_board_init(&g_board, &g_hal, &info);
    g_booted = 1;
}

/* One bus tick at the next 10 ms timer edge. A tick that overran misses the edges it covered: the
 * ESP32's task notifications collapse into one, so the board never runs a burst of late ticks. */
static void tick(void)
{
    if (g_now > g_next_tick) g_next_tick += ((g_now - g_next_tick + BP_TICK_US - 1) / BP_TICK_US) * BP_TICK_US;
    g_now = g_next_tick;
    g_next_tick += BP_TICK_US;
    bp_board_bus_tick(&g_board);
}

/* ── the scenario ────────────────────────────────────────────────────────── */
static int parse_id(const char *text)
{
    int id = atoi(text);
    if (id < 0 || id >= MAX_IDS) die("bad servo id %s", text);
    return id;
}

static void command(char *line)
{
    char *words[64];
    int n = 0, k;
    char *save = NULL;
    for (char *w = strtok_r(line, " \t\r\n", &save); w && n < 64; w = strtok_r(NULL, " \t\r\n", &save)) words[n++] = w;
    if (n == 0) return;
    if (strcmp(words[0], "servo") == 0 && n >= 2) {
        int id = parse_id(words[1]);
        for (k = 2; k < n; k++) {
            char *eq = strchr(words[k], '=');
            if (eq == NULL) die("servo: expected reg=value");
            *eq = '\0';
            if (strcmp(words[k], "noread") == 0) g_servos[id].noread = atoi(eq + 1);
            else if (strcmp(words[k], "reads") == 0) g_servos[id].reads = atoi(eq + 1);
            else if (atoi(words[k]) < 0 || atoi(words[k]) > 254) die("servo: register %s out of range", words[k]);
            else put(&g_servos[id], atoi(words[k]), atoi(eq + 1));
        }
    } else if (strcmp(words[0], "absent") == 0 && n == 2) {
        g_servos[parse_id(words[1])].present = 0;
    } else if (strcmp(words[0], "add") == 0 && n == 2) {
        provision(parse_id(words[1]));
    } else if (strcmp(words[0], "corrupt") == 0 && n == 2) {
        g_servos[parse_id(words[1])].corrupt = 1;
    } else if (strcmp(words[0], "turn") == 0 && n == 3) {
        if (strcmp(words[1], "all") == 0) {
            for (k = 0; k < MAX_IDS; k++) g_servos[k].turn_us = atoi(words[2]);
        } else {
            g_servos[parse_id(words[1])].turn_us = atoi(words[2]);
        }
    } else if (strcmp(words[0], "boot") == 0) {
        boot((uint8_t)(n >= 2 ? atoi(words[1]) : 1));
        tick(); /* the first tick runs the boot probe */
    } else if (strcmp(words[0], "rx") == 0 && n == 2) {
        size_t len = strlen(words[1]) / 2, i;
        uint8_t *bytes = malloc(len ? len : 1);
        if (bytes == NULL) die("rx: out of memory");
        if (!g_booted) die("rx before boot");
        for (i = 0; i < len; i++) {
            unsigned v;
            if (sscanf(words[1] + 2 * i, "%2x", &v) != 1) die("rx: bad hex");
            bytes[i] = (uint8_t)v;
        }
        bp_board_link_rx(&g_board, bytes, len);
        free(bytes);
    } else if (strcmp(words[0], "tick") == 0) {
        int count = n >= 2 ? atoi(words[1]) : 1;
        if (!g_booted) die("tick before boot");
        for (k = 0; k < count; k++) tick();
    } else if (strcmp(words[0], "ring") == 0 && n == 2) {
        int count = atoi(words[1]);
        for (k = 0; k < count; k++) {
            bp_ring_snapshot_t snap;
            memset(&snap, 0, sizeof snap);
            snap.board_us = g_now;
            snap.kernel_state = 3;
            snap.pos[0] = (int16_t)k;
            g_hal.lock(NULL);
            bp_ring_append(&g_board.ring, &snap);
            g_hal.unlock(NULL);
        }
    } else {
        die("unknown command: %s", words[0]);
    }
    fflush(stdout);
}

static int serve(void)
{
    char buf[1 << 16];
    size_t used = 0;
    setvbuf(stdout, NULL, _IOLBF, 0);
    for (;;) {
        fd_set fds;
        struct timeval tv = {0, 1000};
        ssize_t r;
        char *nl;
        FD_ZERO(&fds);
        FD_SET(0, &fds);
        if (select(1, &fds, NULL, NULL, &tv) > 0) {
            r = read(0, buf + used, sizeof buf - used - 1);
            if (r == 0) return 0;
            if (r < 0) {
                if (errno == EINTR) continue;
                return 1;
            }
            used += (size_t)r;
            buf[used] = '\0';
            while ((nl = strchr(buf, '\n')) != NULL) {
                *nl = '\0';
                command(buf);
                used -= (size_t)(nl + 1 - buf);
                memmove(buf, nl + 1, used + 1);
            }
            if (used >= sizeof buf - 1) die("serve: line too long");
            continue;
        }
        if (g_booted) tick();
    }
}

int main(int argc, char **argv)
{
    char line[1 << 16];
    int k;
    for (k = 1; k <= BP_ARM_N_SERVOS; k++) provision(k);
    if (argc == 2 && strcmp(argv[1], "--serve") == 0) return serve();
    if (argc != 1) die("usage: core_harness [--serve] < scenario");
    while (fgets(line, sizeof line, stdin) != NULL) {
        if (strchr(line, '\n') == NULL && !feof(stdin)) die("line too long");
        command(line);
    }
    return 0;
}
