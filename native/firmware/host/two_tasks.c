/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The board core with its kernel on two real threads, the link task and the bus task (spec B, B09), built
 * with -fsanitize=thread by hostbuild.build_two_tasks: what core/xcore.h promises, run rather than argued.
 *
 *   two_tasks <seed> <bus ticks> [<up ring stall, 0|1>]
 *
 * The bus thread runs bus ticks on simulated time (fake_bus.h) as fast as it can. The link thread plays the
 * HAT's link task and, behind it, a host that energises, enters and leaves SETPOINT, streams frames, sends
 * paths, stops, re-sends commands, asks for the state ring, opens new sessions and writes flash. Both check:
 *   - every goal block the servos get comes from ONE frame or path: the host's joints always share one
 *     offset, so a half-old frame shows; and a SETPOINT's frame was sent in the episode it runs in
 *   - every command of the open session is ACKed exactly once, in order, a re-send again with the same
 *     result, and at the end nothing is left under way
 *   - the frame after an ACK is judged by the state that ACK announced (no setpoint_refused outside a mode)
 *   - no goal is written while the link task writes flash
 *   - the first chunk of an update, sent right after the ACK of its DFU_BEGIN, is taken; every chunk after it too, until
 *     a HELLO or the refused signature ends the update, and the next one begins from there
 *   - the board leaves UPDATE when its update has ended, also when the session of that order has ended meanwhile
 *   - the wire's seq has no gap unless the board dropped a message, and then exactly that many
 *   - the bus monitor stays quiet while the bus task runs and fires once it has stopped
 * Prints one line of counts (exit 0) or the first broken promise (exit 1); a data race is ThreadSanitizer's
 * to report (exit 66).
 */
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "board.h"
#include "fbus.h"
#include "generated/bp_arm_spec.h"
#include "generated/bp_codes.h"
#include "kernel.h"
#include "monitor.h"
#include "fake_bus.h"

#define N BP_ARM_N_SERVOS
#define MAX_LAG_US 100000 /* how far the link thread may fall behind on simulated time */
#define LEFT_US 3000000 /* the board has left UPDATE by then: a link without room (1 s) holds the order back, and the lag */
#define OFFSETS 800 /* a frame's joints all stand k - OFFSETS / 2 ticks off their middle */

_Noreturn static void die(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    printf("two_tasks: ");
    vprintf(fmt, ap);
    printf("\n");
    va_end(ap);
    fflush(stdout);
    _Exit(1);
}

#if defined(__APPLE__)
/* Apple's ThreadSanitizer does not look at the bytes a struct copy moves (found by the planted faults: a
 * hand-over without its order passed on a Mac), so this program brings that check itself. */
void __tsan_read_range(void *addr, unsigned long size);
void __tsan_write_range(void *addr, unsigned long size);
void *__tsan_memcpy(void *dst, const void *src, unsigned long size);
void *__tsan_memcpy(void *dst, const void *src, unsigned long size)
{
    __tsan_read_range((void *)(uintptr_t)src, size);
    __tsan_write_range(dst, size);
    return memmove(dst, src, size);
}
#endif

static bp_board_t g_board;
static bp_kernel_t g_kernel;
static bp_word_t g_progress;
static _Atomic int64_t g_time; /* the bus thread's clock, for the link thread */
static _Atomic int64_t g_seen; /* where on it the link thread is */
static _Atomic int g_over;     /* the bus thread has run its ticks */
static _Atomic int g_flash;    /* the link thread is writing flash */
static _Atomic uint32_t g_episode_of[OFFSETS]; /* the episode a frame of this offset was sent in */
static _Atomic uint32_t g_goals;
static _Thread_local int t_bus;

static const int32_t k_lo[N] = BP_SETPOINT_LO_INIT;
static const int32_t k_hi[N] = BP_SETPOINT_HI_INIT;

static int32_t middle(int j)
{
    return (k_lo[j] + k_hi[j]) / 2;
}

/* ── the bus thread ──────────────────────────────────────────────────────── */
static void check_goals(const uint8_t *pkt, size_t n)
{
    static int32_t last_offset;
    bp_fbus_status_t st;
    size_t consumed = 0, k;
    int32_t offset = 0;
    uint8_t state = g_kernel.state;
    if (bp_fbus_parse_status(pkt, n, &consumed, &st) != BP_FBUS_OK || st.error != BP_FBUS_INSTR_SYNC_WRITE ||
        st.params[0] != BP_REG_ACCELERATION)
        return;
    for (k = 0; k < N; k++) {
        const uint8_t *block = st.params + 2 + k * 8u; /* id, acceleration, goal, … */
        int32_t goal = (int32_t)(block[2] | block[3] << 8), o = goal - middle((int)k);
        if (2u + (k + 1u) * 8u > st.n_params) die("a goal block for %u servos", (unsigned)k);
        if (k == 0) offset = o;
        else if (o != offset) die("a torn goal: joint 1 stands %d off its middle, joint %u %d", offset, (unsigned)k + 1u, o);
    }
    atomic_fetch_add_explicit(&g_goals, 1u, memory_order_relaxed);
    if (state == BP_KERNEL_STATE_SETPOINT && g_kernel.inbox.has_frame && offset != last_offset) {
        uint32_t sent_in = atomic_load_explicit(&g_episode_of[offset + OFFSETS / 2], memory_order_relaxed);
        if (sent_in != g_kernel.episode) die("episode %u runs on a frame of episode %u", g_kernel.episode, sent_in);
    }
    last_offset = offset;
    if (state != BP_KERNEL_STATE_HOLD && atomic_load_explicit(&g_flash, memory_order_relaxed))
        die("a goal written in state %u while flash is written", state);
}

static int64_t hal_now(void *ctx)
{
    (void)ctx;
    return t_bus ? g_now : atomic_load_explicit(&g_time, memory_order_relaxed);
}

static void tell_time(void)
{
    atomic_store_explicit(&g_time, g_now, memory_order_relaxed);
}

static void hal_bus_send(void *ctx, const uint8_t *data, size_t n)
{
    (void)ctx;
    check_goals(data, n);
    fake_send(data, n);
    tell_time();
}

static size_t hal_bus_recv(void *ctx, uint8_t *buf, size_t n, int64_t deadline_us, int64_t *first_byte_us)
{
    size_t got = fake_recv(buf, n, deadline_us, first_byte_us);
    (void)ctx;
    tell_time();
    return got;
}

static void *bus_thread(void *arg)
{
    long ticks = *(const long *)arg, k;
    int64_t next = g_now;
    t_bus = 1;
    for (k = 0; k < ticks; k++) {
        if (g_now > next) next += ((g_now - next + BP_TICK_US - 1) / BP_TICK_US) * BP_TICK_US;
        g_now = next;
        next += BP_TICK_US;
        tell_time();
        /* a link thread the computer has put aside is not a hung link task: wait for it (relaxed: this
         * orders nothing the two sides hand each other) */
        while (g_now - atomic_load_explicit(&g_seen, memory_order_relaxed) > MAX_LAG_US) {
        }
        bp_board_bus_tick(&g_board);
    }
    atomic_store_explicit(&g_over, 1, memory_order_release);
    return NULL;
}

/* ── the link thread: what the host sees ─────────────────────────────────── */
#define COMMANDS 4096u
static struct {
    uint8_t sent;     /* times sent */
    uint8_t acked;    /* times answered */
    uint8_t busy;     /* refused: too many under way */
    uint8_t type;
    uint16_t result;
} h_cmd[COMMANDS];
static uint32_t h_next = 1, h_last_acked, h_nonce, h_acks, h_states, h_items, h_sessions, h_frames, h_busy, h_drops;
static uint32_t h_mode_cmd;     /* the MODE SETPOINT not answered yet: the host waits for it (0: none) */
static uint32_t h_episode;      /* episodes opened so far */
static int h_in_mode;           /* it was answered ok, and nothing sent since could have ended the mode */
static int h_torqued, h_stalled;
static uint16_t h_seq;
static int h_seq_known;
static uint8_t h_state;
static uint32_t h_cycle;
static uint16_t h_latch;
static uint32_t h_stops;

static uint32_t h_update_cmd, h_chunk_cmd; /* DFU_BEGIN and the chunk under way (0: none) */
static uint32_t h_updates, h_chunks, h_offset;
static int h_updating;                     /* the board is in UPDATE and takes the next chunk */
static int64_t h_ended_us;                 /* when the host ended the last one */

static uint32_t rng_state;
static uint32_t rnd(uint32_t n)
{
    rng_state = rng_state * 1664525u + 1013904223u;
    return (rng_state >> 8) % n;
}

static void on_frame(const bp_packet_t *p)
{
    static bp_msg_t m;
    uint16_t gap = (uint16_t)(p->seq - h_seq);
    if (h_seq_known && gap != 1u) h_drops += (uint32_t)(uint16_t)(gap - 1u);
    h_seq = p->seq;
    h_seq_known = 1;
    if (bp_msg_decode(p->type, p->payload, p->len, &m) != BP_MSG_OK) die("frame type 0x%02x does not decode", p->type);
    if (m.type == BP_TYPE_ACK) {
        uint32_t id = m.u.ack.cmd_id;
        h_acks++;
        if (id == 0 || id >= h_next) die("an ACK of command %u, never sent in this session", id);
        if (m.u.ack.result == BP_CODE_BUSY) {
            h_busy++;
            h_cmd[id].busy = 1;
            return;
        }
        if (h_cmd[id].acked >= h_cmd[id].sent)
            die("command %u ACKed %u times, sent %u times", id, h_cmd[id].acked + 1u, h_cmd[id].sent);
        if (h_cmd[id].acked > 0) {
            if (h_cmd[id].result != m.u.ack.result)
                die("command %u answered %u, then %u", id, h_cmd[id].result, m.u.ack.result);
        } else if (h_cmd[id].type != BP_TYPE_DIAG_STATE_RING) {
            uint32_t k;
            for (k = h_last_acked + 1u; k < id; k++)
                if (h_cmd[k].type != BP_TYPE_DIAG_STATE_RING && !h_cmd[k].busy)
                    die("command %u ACKed, command %u never", id, k);
            if (id < h_last_acked) die("command %u ACKed after command %u", id, h_last_acked);
            h_last_acked = id;
        }
        h_cmd[id].acked++;
        h_cmd[id].result = m.u.ack.result;
        if (id == h_update_cmd || id == h_chunk_cmd) {
            if (id == h_chunk_cmd && m.u.ack.result != BP_RESULT_OK) die("a chunk of an update was refused (%u)", m.u.ack.result);
            h_updating = m.u.ack.result == BP_RESULT_OK;
            h_offset = id == h_update_cmd ? 0u : h_offset + BP_DFU_CHUNK;
            h_updates += id == h_update_cmd && h_updating;
            h_chunks += id == h_chunk_cmd;
            h_update_cmd = h_chunk_cmd = 0;
        }
        if (id == h_mode_cmd) {
            h_mode_cmd = 0;
            h_in_mode = m.u.ack.result == BP_RESULT_OK;
            h_episode += (uint32_t)h_in_mode;
        }
    } else if (m.type == BP_TYPE_STATE) {
        if (m.u.state.cycle <= h_cycle && h_cycle != 0) die("STATE of cycle %u after cycle %u", m.u.state.cycle, h_cycle);
        h_cycle = m.u.state.cycle;
        h_state = m.u.state.kernel_state;
        h_torqued = m.u.state.torque_mask == (1u << N) - 1u;
        h_latch = m.u.state.latch_mask;
        h_stops = m.u.state.stops;
        h_states++;
        if (h_state == BP_KERNEL_STATE_UPDATE && !h_updating && h_update_cmd == 0u && (int64_t)m.u.state.board_us > h_ended_us + LEFT_US)
            die("the board is still in UPDATE, long after the update ended");
    } else if (m.type == BP_TYPE_DIAG_STATE_RING_ITEM) {
        h_items++;
    } else if (m.type == BP_TYPE_EVENT) {
        if (m.u.event.code == BP_CODE_SETPOINT_REFUSED)
            die("a SETPOINT was refused (rule %d, code %d): the ACK of its MODE came before the mode", m.u.event.data[0],
                m.u.event.data[2]);
        if (m.u.event.code == BP_CODE_TELEOP_LOST || m.u.event.code == BP_CODE_SETPOINT_LOST ||
            m.u.event.code == BP_CODE_LINK_LOST)
            die("the link watchdog fired (code %u) while heartbeats flow", m.u.event.code);
    } else if (m.type == BP_TYPE_ERROR) {
        die("ERROR %u about type 0x%02x", m.u.error.code, m.u.error.related_type);
    }
}

static int hal_link_write(void *ctx, const uint8_t *data, size_t n)
{
    static bp_stream_t rx;
    static int ready;
    size_t k;
    (void)ctx;
    if (h_stalled) return 0;
    if (!ready) {
        bp_stream_init(&rx);
        ready = 1;
    }
    for (k = 0; k < n; k++) {
        bp_packet_t p;
        int r = bp_stream_push(&rx, data[k], &p);
        if (r == BP_STREAM_FRAME) on_frame(&p);
        else if (r < 0) die("a broken frame on the wire (%d)", r);
    }
    return 1;
}

/* The flash of an update: a write takes its time, and the signature is never right. */
#define UPDATE_SIZE (6u * BP_DFU_CHUNK)
static int up_wait(void)
{
    volatile uint32_t k;
    bp_board_flash_begin(&g_board);
    atomic_store_explicit(&g_flash, 1, memory_order_relaxed);
    for (k = 0; k < 2000u; k++) {
    }
    atomic_store_explicit(&g_flash, 0, memory_order_relaxed);
    bp_board_flash_end(&g_board);
    return 1;
}
static int up_keep(void *ctx) { (void)ctx; return up_wait(); }
static int up_begin(void *ctx) { (void)ctx; return up_wait(); }
static int up_write(void *ctx, const uint8_t *data, size_t n) { (void)ctx; (void)data; (void)n; return up_wait(); }
static int up_digest(void *ctx, uint8_t sha256[32]) { (void)ctx; memset(sha256, 0, 32); return 1; }
static int up_finish(void *ctx) { (void)ctx; return 0; }
static void up_abort(void *ctx) { (void)ctx; }
static void up_wipe(void *ctx) { (void)ctx; (void)up_wait(); }
static const bp_update_hal_t g_update = {.slot_size = 1u << 20, .keep = up_keep, .begin = up_begin, .write = up_write, .digest = up_digest,
                                         .finish = up_finish, .abort = up_abort, .wipe = up_wipe};

static bp_word_t g_idle_keep[2];
static uint64_t hal_rtc_ticks(void *ctx) { return (uint64_t)hal_now(ctx) * 3u / 20u + 1u; }
static const bp_hal_t g_hal = {NULL,          hal_now,     hal_link_write, hal_bus_send,
                               hal_bus_recv,  &g_progress, g_idle_keep,    hal_rtc_ticks, &g_update};

/* ── the link thread: what the host sends ────────────────────────────────── */
static void send(bp_msg_t *m)
{
    static uint16_t seq;
    uint8_t payload[BP_MAX_PAYLOAD], wire[BP_MAX_ENCODED + 1];
    size_t len = 0, n = 0;
    if (bp_msg_encode(m, payload, sizeof payload, &len) != BP_MSG_OK ||
        bp_frame_encode(m->type, seq++, payload, len, wire, sizeof wire, &n) != 0)
        die("the host cannot build type 0x%02x", m->type);
    bp_board_link_rx(&g_board, wire, n);
}

static bp_msg_t *message(uint8_t type)
{
    static bp_msg_t m;
    memset(&m, 0, sizeof m);
    m.type = type;
    return &m;
}

/* Every command starts with its cmd_id (bp_msgs.h), so the union's first word is it; the second one of those that name the
 * stops they know of is that. */
static uint32_t command(bp_msg_t *m)
{
    uint32_t id = h_next++;
    if (h_next >= COMMANDS) die("a session of more than %u commands", COMMANDS);
    m->u.energise.cmd_id = id;
    if (m->type == BP_TYPE_ENERGISE || m->type == BP_TYPE_TRAJ || m->type == BP_TYPE_MODE || m->type == BP_TYPE_CLEAR_LATCH)
        m->u.energise.stops = h_stops;
    h_cmd[id].sent = 1;
    h_cmd[id].acked = 0;
    h_cmd[id].busy = 0;
    h_cmd[id].type = m->type;
    send(m);
    return id;
}

static void hello(void)
{
    bp_msg_t *m = message(BP_TYPE_HELLO);
    h_nonce = 1u + rnd(1u << 20);
    h_next = 1;
    h_last_acked = 0;
    h_mode_cmd = 0;
    h_update_cmd = h_chunk_cmd = 0;
    if (h_updating) h_ended_us = hal_now(NULL);
    h_updating = 0;
    memset(h_cmd, 0, sizeof h_cmd);
    m->u.hello.proto = BP_PROTO_MAX;
    m->u.hello.host_kind = BP_HOST_KIND_BENCH;
    m->u.hello.session_nonce = h_nonce;
    send(m);
    h_sessions++;
}

/* A host that starts over twice at once. The first HELLO ends the update, the next pass hands the order to leave UPDATE down, and the second
 * HELLO ends that order's session before the bus task has taken it. */
static void hello_twice(void)
{
    hello();
    bp_board_link_pump(&g_board);
    hello();
}

static void heartbeat(void)
{
    bp_msg_t *m = message(BP_TYPE_HEARTBEAT);
    m->u.heartbeat.session_nonce = h_nonce;
    send(m);
}

static int32_t offset(void)
{
    static uint32_t k;
    k = (k + 1u) % OFFSETS;
    return (int32_t)k - OFFSETS / 2;
}

static void setpoint(void)
{
    bp_msg_t *m = message(BP_TYPE_SETPOINT);
    int32_t o = offset();
    int j;
    for (j = 0; j < N; j++) m->u.setpoint.tick[j] = (int16_t)(middle(j) + o);
    atomic_store_explicit(&g_episode_of[o + OFFSETS / 2], h_episode, memory_order_relaxed);
    send(m);
    h_frames++;
}

static void path(void)
{
    bp_msg_t *m = message(BP_TYPE_TRAJ);
    int k, j;
    m->u.traj.n = BP_TRAJ_POINTS_MAX;
    for (k = 0; k < BP_TRAJ_POINTS_MAX; k++) {
        int32_t o = offset();
        m->u.traj.points[k].t_us = (uint32_t)k * 7000u;
        for (j = 0; j < N; j++) m->u.traj.points[k].tick[j] = (int16_t)(middle(j) + o);
    }
    (void)command(m);
}

static void mode(uint8_t which)
{
    bp_msg_t *m = message(BP_TYPE_MODE);
    uint32_t id;
    m->u.mode.mode = which;
    id = command(m);
    if (which == BP_MODE_SETPOINT) h_mode_cmd = id;
}

static void simple(uint8_t type)
{
    bp_msg_t *m = message(type);
    if (type == BP_TYPE_CLEAR_LATCH) m->u.clear_latch.mask = 0x07FF;
    if (type == BP_TYPE_STOP) m->u.stop.kind = (uint8_t)rnd(3);
    if (type == BP_TYPE_CONFIG) {
        m->u.config.key = BP_CONFIG_KEY_LINK_TIMEOUT_MS;
        m->u.config.value = 1000;
    }
    if (type == BP_TYPE_TORQUE_OFF) m->u.torque_off.mask = 0x3F;
    if (type == BP_TYPE_DIAG_STATE_RING) m->u.diag_state_ring.count = (uint16_t)(1u + rnd(60));
    (void)command(m);
}

/* An update of a limp arm: BEGIN, then a chunk the moment the answer is there; END, or a HELLO in the middle, mostly two. */
static void update(void)
{
    static const uint8_t desc[] = {'E', 'D', 'B', 'D', 2, 0, 0, 0, BP_VARIANT, BP_BOARD_KIND_HAT_A, 1, 1};
    bp_msg_t *m;
    if (!h_updating) {
        m = message(BP_TYPE_DFU_BEGIN);
        m->u.dfu_begin.size = UPDATE_SIZE;
        m->u.dfu_begin.build_number = 2;
        h_update_cmd = h_next; /* before it is sent: the link task's own answers come at once */
        (void)command(m);
    } else if (rnd(12) == 0) {
        if (rnd(4) == 0) hello();
        else hello_twice();
    } else if (h_offset == UPDATE_SIZE) {
        h_ended_us = hal_now(NULL);
        h_updating = 0;
        simple(BP_TYPE_DFU_END);
    } else {
        m = message(BP_TYPE_DFU_DATA);
        m->u.dfu_data.offset = h_offset;
        m->u.dfu_data.len = BP_DFU_CHUNK;
        if (h_offset == 0u) memcpy(m->u.dfu_data.data + BP_DFU_DESC_OFFSET, desc, sizeof desc);
        h_chunk_cmd = h_next;
        (void)command(m);
    }
}

/* The host's next step, from what it has been told. */
static void act(void)
{
    uint32_t pick = rnd(100);
    if (h_update_cmd != 0u || h_chunk_cmd != 0u) return;
    if (h_updating) {
        update();
        return;
    }
    if (h_in_mode) {
        if (pick < 90) {
            setpoint();
            return;
        }
        h_in_mode = 0; /* from here on it sends no frame until the next MODE is answered */
        if (pick < 94) mode(BP_MODE_HOLD);
        else simple(pick < 98 ? BP_TYPE_STOP : BP_TYPE_TORQUE_OFF);
        return;
    }
    if (h_mode_cmd != 0u) return;
    if (h_next - 1u != h_last_acked && rnd(4) != 0) return; /* mostly waits for its answers */
    if (pick < 6 && h_next > 1u && h_cmd[h_next - 1u].sent < 200u && h_cmd[h_next - 1u].acked > 0u &&
        h_cmd[h_next - 1u].type != BP_TYPE_DIAG_STATE_RING) {
        /* the ACK got lost, thinks the host: the same id again (the board looks at nothing else) */
        bp_msg_t *m = message(BP_TYPE_CONFIG);
        m->u.config.cmd_id = h_next - 1u;
        m->u.config.key = BP_CONFIG_KEY_LINK_TIMEOUT_MS;
        m->u.config.value = 1000;
        h_cmd[h_next - 1u].sent++;
        send(m);
        return;
    }
    if (pick < 10) simple(BP_TYPE_DIAG_STATE_RING);
    else if (pick < 13) simple(BP_TYPE_CONFIG);
    else if (pick < 14 || h_next > COMMANDS - 64u) hello();
    else if (!h_torqued && h_next - 1u == h_last_acked && pick < 70) update();
    else if (!h_torqued) simple(BP_TYPE_ENERGISE);
    else if (h_latch) simple(BP_TYPE_CLEAR_LATCH);
    else if (pick < 55 && h_state == BP_KERNEL_STATE_HOLD) mode(BP_MODE_SETPOINT);
    else if (pick < 85) path();
    else if (pick < 95) simple(BP_TYPE_STOP);
    else simple(BP_TYPE_ENERGISE);
}

/* Bus cycles and link passes in turn, on one thread. */
static void settle(void)
{
    int k;
    for (k = 0; k < 8; k++) {
        g_now += BP_TICK_US;
        t_bus = 1;
        bp_board_bus_tick(&g_board);
        t_bus = 0;
        bp_board_link_pump(&g_board);
    }
}

/* Whether two threads bring ``hello_twice`` between the order and the bus task hangs on the computer; one thread does it for sure. */
static void two_hellos_end_an_update(void)
{
    hello(); /* ends an update of the run */
    settle();
    simple(BP_TYPE_TORQUE_OFF);
    settle();
    update();
    settle();
    if (!h_updating) die("a limp arm's update does not begin");
    hello_twice();
    settle();
    if (g_kernel.state == BP_KERNEL_STATE_UPDATE) die("the board stays in UPDATE: its order to leave was dropped with the session");
}

int main(int argc, char **argv)
{
    static bp_monitor_t monitor;
    static const bp_kernel_io_t io = {NULL, NULL};
    bp_boot_info_t info;
    pthread_t bus;
    long ticks;
    uint32_t acks;
    int k, stall, flash = 0, flashes = 0, fired = 0;
    int64_t last_act = 0, last_hb = 0, last_sample = 0, now = 0;
    if (argc != 3 && argc != 4) die("usage: two_tasks <seed> <bus ticks> [0|1]");
    rng_state = (uint32_t)strtoul(argv[1], NULL, 0);
    ticks = strtol(argv[2], NULL, 10);
    stall = argc == 4 && argv[3][0] == '1';
    for (k = 1; k <= N; k++) {
        provision(k);
        put(&g_servos[k], BP_REG_PRESENT_POSITION, middle(k - 1));
        put(&g_servos[k], BP_REG_GOAL_POSITION, middle(k - 1));
    }
    memset(&info, 0, sizeof info);
    info.boot_id = 1;
    g_now = 30000;
    bp_board_init(&g_board, &g_hal, &info);
    bp_kernel_attach(&g_kernel, &g_board, &io);
    bp_monitor_init(&monitor);
    if (pthread_create(&bus, NULL, bus_thread, &ticks) != 0) die("no second thread");

    while (!bp_board_link_probed(&g_board)) atomic_store_explicit(&g_seen, atomic_load(&g_time), memory_order_relaxed);
    hello();
    while (!atomic_load_explicit(&g_over, memory_order_acquire)) {
        now = atomic_load_explicit(&g_time, memory_order_relaxed);
        atomic_store_explicit(&g_seen, now, memory_order_relaxed);
        if (stall && now / 1000000 % 3 == 2) { /* every third second the link has no room, */
            if (!h_stalled && h_next < COMMANDS - 64u)
                for (k = 0; k < (int)BP_KCMD_QUEUE; k++) simple(BP_TYPE_CONFIG); /* and many answers to keep */
            h_stalled = 1;
        } else {
            h_stalled = 0;
        }
        acks = h_acks;
        bp_board_link_pump(&g_board);
        if (now - last_hb >= 50000) {
            heartbeat();
            last_hb = now;
        }
        if (now - last_sample >= BP_MONITOR_SAMPLE_US) {
            if (bp_board_link_monitor(&g_board, &monitor)) die("the monitor would restart a running board");
            last_sample = now;
        }
        if (flash > 0 && --flash == 0) {
            atomic_store_explicit(&g_flash, 0, memory_order_relaxed);
            bp_board_flash_end(&g_board);
        }
        if (flash > 0 || h_stalled) continue;
        /* flash is wanted now and then, and most of all right behind an answer, when the state has just changed */
        if (rnd(h_acks != acks ? 3 : 20000) == 0 && bp_board_flash_request(&g_board)) {
            bp_board_flash_begin(&g_board);
            atomic_store_explicit(&g_flash, 1, memory_order_relaxed);
            flash = 1 + (int)rnd(40);
            flashes++;
            continue;
        }
        if (now - last_act < 700) continue; /* a host sends at most every 0.7 ms */
        last_act = now;
        act();
    }
    pthread_join(bus, NULL);
    h_stalled = 0;
    if (flash > 0) bp_board_flash_end(&g_board);
    two_hellos_end_an_update(); /* one thread now: everything under way comes to its end */
    if (g_kernel.waiting != 0 || g_board.req_waiting != 0)
        die("%u commands and %u requests were never answered", g_kernel.waiting, g_board.req_waiting);
    if (h_drops != atomic_load(&g_board.out_lost))
        die("the wire shows %u lost frames, the board dropped %u", h_drops, atomic_load(&g_board.out_lost));
    for (k = 0; k <= 5; k++) { /* the bus task has stopped: the monitor says so within 250 ms */
        atomic_fetch_add(&g_time, BP_MONITOR_SAMPLE_US);
        fired |= bp_board_link_monitor(&g_board, &monitor);
    }
    if (!fired) die("the monitor did not see that the bus task stopped");
    printf("two_tasks ok ticks=%ld states=%u acks=%u busy=%u frames=%u episodes=%u goals=%u items=%u sessions=%u flashes=%d "
           "drops=%u updates=%u chunks=%u\n",
           ticks, h_states, h_acks, h_busy, h_frames, h_episode, atomic_load(&g_goals), h_items, h_sessions, flashes, h_drops, h_updates,
           h_chunks);
    return 0;
}
