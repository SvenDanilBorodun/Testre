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
#include "fake_bus.h"

#define BOOT_US 30000 /* ROM and bootloader before app_main (simulated) */

static int64_t g_next_tick;
static uint32_t g_boot_count;
static bp_board_t g_board;
static int g_booted;

_Noreturn static void die(const char *fmt, ...)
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

/* ── the recording HAL ───────────────────────────────────────────────────── */
static int64_t hal_now(void *ctx)
{
    (void)ctx;
    return g_now;
}

static int hal_link_write(void *ctx, const uint8_t *data, size_t n)
{
    (void)ctx;
    print_hex("link_tx", g_now, data, n);
    return 1;
}

static void hal_bus_send(void *ctx, const uint8_t *data, size_t n)
{
    (void)ctx;
    print_hex("bus_tx", g_now, data, n);
    fake_send(data, n);
}

static size_t hal_bus_recv(void *ctx, uint8_t *buf, size_t n, int64_t deadline, int64_t *first)
{
    (void)ctx;
    return fake_recv(buf, n, deadline, first);
}

static const bp_hal_t g_hal = {NULL, hal_now, hal_link_write, hal_bus_send, hal_bus_recv,
                                NULL /* no monitor here: nothing counts the bus progress */,
                                NULL, NULL, NULL /* and no kernel: nothing keeps an idle time, nothing is updated */};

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
    bp_board_link_pump(&g_board); /* the link task's turn */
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
        bp_board_link_pump(&g_board);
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
            bp_ring_append(&g_board.ring, &snap);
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
