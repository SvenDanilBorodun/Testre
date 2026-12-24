/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * A small Feetech bus for the host harnesses (core_harness.c, two_tasks.c): provisioned servos that answer
 * PING, READ and SYNC_READ from their registers and take WRITE and SYNC_WRITE into them, byte by byte on a
 * clock of its own (g_now, moved by the traffic and by whoever includes this). No motion, no protection:
 * that is the simulator's (native/devboard/edubotics_devboard/feetech_sim.py). One user per program:
 * everything is static. The includer defines die().
 */
#ifndef BP_FAKE_BUS_H
#define BP_FAKE_BUS_H

#ifndef MAX_IDS /* cost_main.c has less memory */
#define MAX_IDS 254
#define QUEUE_CAP 8192
#endif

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
static uint8_t g_q_byte[QUEUE_CAP];
static int64_t g_q_time[QUEUE_CAP];
static size_t g_q_head, g_q_tail;

_Noreturn static void die(const char *fmt, ...);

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

/* The bus of bp_hal_t: stale bytes dropped, the packet's wire time, the replies queued. */
static void fake_send(const uint8_t *data, size_t n)
{
    g_q_head = g_q_tail = 0;
    g_now += (int64_t)n * 10;
    bus_process(data, n, g_now);
}

static size_t fake_recv(uint8_t *buf, size_t n, int64_t deadline, int64_t *first)
{
    size_t got = 0;
    while (got < n && g_q_head < g_q_tail && g_q_time[g_q_head] <= deadline) {
        if (got == 0 && first != NULL) *first = g_q_time[g_q_head] > g_now ? g_q_time[g_q_head] : g_now;
        if (g_q_time[g_q_head] > g_now) g_now = g_q_time[g_q_head];
        buf[got++] = g_q_byte[g_q_head++];
    }
    if (got < n && deadline > g_now) g_now = deadline;
    return got;
}

#endif /* BP_FAKE_BUS_H */
