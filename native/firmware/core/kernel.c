/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The kernel; see kernel.h. */
#include "kernel.h"

#include <string.h>

#include "busio.h"
#include "fbus.h"
#include "generated/bp_codes.h"
#include "guards.h"

/* Mutants exist only in the host mutant tests (-DBP_MUTANT=<n> with -DBP_HOST_BUILD); a firmware build that
 * defines BP_MUTANT does not compile. Here 185–189, 191 and 194 (test_native_collision.py::PathEnd and Detector). */
#if defined(BP_MUTANT) && !defined(BP_HOST_BUILD)
#error "BP_MUTANT is for the host mutant tests only"
#endif
#if defined(BP_MUTANT)
#define BP_MUTANT_IS(n) (BP_MUTANT == (n))
#else
#define BP_MUTANT_IS(n) 0
#endif

/* Whether the collision stop's model is a B6 record's: the arm spec says it, and nothing else in a firmware build. The host
 * tests ask how the stop behaves once it is (-DBP_TEST_FITTED). */
#if defined(BP_TEST_FITTED) && !defined(BP_HOST_BUILD)
#error "BP_TEST_FITTED is for the host tests only"
#endif
#if defined(BP_TEST_FITTED) || BP_MUTANT_IS(194)
#define COLLISION_FITTED 1
#else
#define COLLISION_FITTED BP_COLLISION_FITTED
#endif

/* What the bench image may be built with, for the motion gates X1, X4, X5 and X8 (build.sh --acceleration,
 * --tracker), and no other image: another Acceleration with every goal of every mode, and the tracker. ENERGISE's
 * seed keeps the driver's own. */
#if BP_VARIANT != BP_VARIANT_BENCH && \
    (defined(BP_BENCH_ACCELERATION) || (!defined(BP_HOST_BUILD) && defined(BP_TRACKER) && BP_TRACKER))
#error "another Acceleration or the tracker is for the bench image alone"
#endif
#if defined(BP_BENCH_ACCELERATION)
#if BP_BENCH_ACCELERATION < 0 || BP_BENCH_ACCELERATION > 254
#error "Acceleration (register 41) is 0 to 254"
#endif
#undef BP_ACCELERATION_MOVING
#undef BP_ACCELERATION_TELEOP
#undef BP_ACCELERATION_SETPOINT
#define BP_ACCELERATION_MOVING BP_BENCH_ACCELERATION
#define BP_ACCELERATION_TELEOP BP_BENCH_ACCELERATION
#define BP_ACCELERATION_SETPOINT BP_BENCH_ACCELERATION
#endif

#define N BP_ARM_N_SERVOS
#define ALL ((uint8_t)((1u << N) - 1u))
#define BIT(b) ((uint16_t)(1u << (b)))
#define L_COLLISION BIT(BP_LATCH_BIT_COLLISION)
#define L_LINK_LOST BIT(BP_LATCH_BIT_LINK_LOST)
#define L_TELEOP_LOST BIT(BP_LATCH_BIT_TELEOP_LOST)
#define L_SETPOINT_LOST BIT(BP_LATCH_BIT_SETPOINT_LOST)
#define L_BUS_FAULT BIT(BP_LATCH_BIT_BUS_FAULT)
#define L_SERVO_TORQUE_LOST BIT(BP_LATCH_BIT_SERVO_TORQUE_LOST)
#define L_RUNAWAY BIT(BP_LATCH_BIT_RUNAWAY)
#define L_RESTART_HOLD BIT(BP_LATCH_BIT_RESTART_HOLD)
#define L_STOP_KEY BIT(BP_LATCH_BIT_STOP_KEY)
#define L_IDLE_TORQUE_OFF BIT(BP_LATCH_BIT_IDLE_TORQUE_OFF)
#define L_DEFINED ((uint16_t)0x07FFu)

#define S_BOOT_PROBING BP_KERNEL_STATE_BOOT_PROBING
#define S_BUS_SILENT BP_KERNEL_STATE_BUS_SILENT
#define S_PROVISION_FAULT BP_KERNEL_STATE_PROVISION_FAULT
#define S_LIMP BP_KERNEL_STATE_LIMP
#define S_HOLD BP_KERNEL_STATE_HOLD
#define S_MIXED BP_KERNEL_STATE_MIXED_TORQUE
#define S_MOVING BP_KERNEL_STATE_MOVING
#define S_STOPPING BP_KERNEL_STATE_STOPPING
#define S_TELEOP BP_KERNEL_STATE_TELEOP
#define S_SETPOINT BP_KERNEL_STATE_SETPOINT
#define S_PASSTHROUGH BP_KERNEL_STATE_PASSTHROUGH
#define S_UPDATE BP_KERNEL_STATE_UPDATE

#define HOLD_COMMANDED 0
#define HOLD_MEASURED 1

static const uint8_t k_ids[N] = BP_ARM_SERVO_IDS_INIT;
static const int32_t k_win_lo[N] = BP_ARM_WINDOW_LO_INIT;
static const int32_t k_win_hi[N] = BP_ARM_WINDOW_HI_INIT;
static const uint8_t k_zeros[N] = {0};

/* bp_kernel_t.summary: kernel state in bits 0–7, torque mask in 8–13, SUMMARY_HOLDS, latches in 16–30; SUMMARY_READY once the
 * kernel has taken the first probe's verdict, SUMMARY_TESTED once it has run the self-test's cycles (core/dfu.h). */
#define SUMMARY_READY 0x80000000u
#define SUMMARY_TESTED 0x8000u
#define SUMMARY_HOLDS 0x4000u
_Static_assert((L_DEFINED & 0x8000u) == 0u, "latch bit 15 would hide SUMMARY_READY");
_Static_assert(BP_ARM_N_SERVOS <= 6, "the torque mask would hide SUMMARY_HOLDS");
_Static_assert((BP_KCMD_QUEUE & (BP_KCMD_QUEUE - 1)) == 0, "the command ring's slots must be a power of two");
_Static_assert(BP_KCMD_QUEUE + BP_REQ_SLOTS <= BP_OUT_ANSWERS, "an ACK could find the up ring full");

static int64_t now_us(bp_kernel_t *k) { return k->hal->now_us(k->hal->ctx); }

static int moving_state(uint8_t s) { return s == S_MOVING || s == S_STOPPING; }
static int mode_state(uint8_t s) { return s == S_TELEOP || s == S_SETPOINT; }
static int operational(uint8_t s)
{
    return s == S_LIMP || s == S_HOLD || s == S_MIXED || moving_state(s) || mode_state(s);
}
static uint8_t mode_of(uint8_t s)
{
    return s == S_TELEOP ? BP_MODE_TELEOP : (s == S_SETPOINT ? BP_MODE_SETPOINT : BP_MODE_HOLD);
}

/* ── the wire ────────────────────────────────────────────────────────────── */
static void event(bp_kernel_t *k, uint16_t code, uint32_t cmd_id, uint8_t joint_mask, int32_t d0, int32_t d1,
                  int32_t d2, int32_t d3)
{
    bp_msg_t *m = &k->msg;
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_EVENT;
    m->u.event.board_us = (uint64_t)now_us(k);
    m->u.event.code = code;
    m->u.event.cmd_id = cmd_id;
    m->u.event.joint_mask = joint_mask;
    m->u.event.data[0] = d0;
    m->u.event.data[1] = d1;
    m->u.event.data[2] = d2;
    m->u.event.data[3] = d3;
    bp_board_send(k->board, m);
}

/* What is told of the arm's power: a servo is off only when it was read as off. Whoever reads „limp" takes hold of the arm. */
static uint8_t under_power(const bp_kernel_t *k)
{
    return (uint8_t)(k->torque_mask | k->torque_read_mask);
}

/* Those of them the board knows to hold: switched on by it, or read as on. One that has not said a word is not among them.
 * Who writes the flash or asks for the servo bus goes by this: what a silent servo does is found out there, not told. */
static uint8_t known_to_hold(const bp_kernel_t *k)
{
    return (uint8_t)(k->torque_mask | (k->torque_read_mask & ~k->unsaid));
}

/* What the link side reads of the bus side: before the answer of every command and at the cycle's end. */
static void publish_summary(bp_kernel_t *k)
{
    uint32_t tested = k->cycle >= BP_DFU_TEST_CYCLES ? SUMMARY_TESTED : 0u;
    uint32_t holds = known_to_hold(k) ? SUMMARY_HOLDS : 0u;
    atomic_store_explicit(&k->summary, SUMMARY_READY | tested | holds | (uint32_t)k->latch << 16 | (uint32_t)under_power(k) << 8 |
                                           k->state,
                          memory_order_release);
}

/* The ACK of an applied (or refused) command. */
static void answer(bp_kernel_t *k, uint32_t cmd_id, uint16_t result, uint16_t detail)
{
    publish_summary(k);
    k->last_cmd_id = cmd_id;
    bp_board_answer(k->board, k->session, cmd_id, result, detail);
}

/* ── the bus ─────────────────────────────────────────────────────────────── */
static void ids_of(uint8_t mask, uint8_t *ids, size_t *n)
{
    size_t j;
    *n = 0;
    for (j = 0; j < N; j++)
        if (mask & (1u << j)) ids[(*n)++] = k_ids[j];
}

static int32_t decode_tick(const uint8_t *p)
{
    return bp_fbus_decode_sm(bp_fbus_get_le16(p), BP_SIGN_BIT_POSITION);
}

/* SYNC_READ(40, 1) of the joints in mask: the bits that read non-zero; *unread gets the bits whose reply did
 * not arrive (or was refused). */
static uint8_t read_torque(bp_kernel_t *k, uint8_t mask, uint8_t *unread)
{
    uint8_t ids[N], on = 0;
    bp_bus_reply_t r[N];
    size_t n, i, j;
    *unread = 0;
    ids_of(mask, ids, &n);
    if (n == 0) return 0;
    bp_bus_sync_read(k->hal, BP_REG_TORQUE_ENABLE, 1, ids, n, r);
    for (i = 0; i < n; i++) {
        for (j = 0; j < N; j++)
            if (k_ids[j] == ids[i]) break;
        if (r[i].outcome != BP_BUS_REPLY_OK) *unread = (uint8_t)(*unread | (1u << j));
        else if (r[i].data[0] != 0u) on = (uint8_t)(on | (1u << j));
    }
    return on;
}

/* Torque off the joints in mask from the prebuilt payload, read back in the same cycle, repeated once for a joint
 * that is still on (FX-C7) or does not say: the write may be what got lost. Returns the joints that still read on;
 * *unknown gets those that have not said a word twice: neither on nor proven off. */
static uint8_t torque_off(bp_kernel_t *k, uint8_t mask, uint8_t *unknown)
{
    uint8_t ids[N], still;
    size_t n;
    *unknown = 0;
    ids_of(mask, ids, &n);
    if (n == 0) return 0;
    bp_bus_sync_write(k->hal, BP_REG_TORQUE_ENABLE, 1, ids, k_zeros, n);
    still = read_torque(k, mask, unknown);
    mask = (uint8_t)(still | *unknown);
    if (mask) {
        ids_of(mask, ids, &n);
        bp_bus_sync_write(k->hal, BP_REG_TORQUE_ENABLE, 1, ids, k_zeros, n);
        still = read_torque(k, mask, unknown);
    }
    return still;
}

static void write_goals(bp_kernel_t *k, const int32_t goal[N], uint8_t mask, uint8_t accel, int exempt)
{
    uint8_t ids[N], blocks[N * 7];
    size_t n = 0, j;
    for (j = 0; j < N; j++) {
        int32_t tick;
        uint8_t *b;
        if (!(mask & (1u << j))) continue;
        tick = exempt ? (goal[j] < 0 ? 0 : (goal[j] > BP_TICKS_PER_REV - 1 ? BP_TICKS_PER_REV - 1 : goal[j]))
                      : bp_cmd_clamp(goal[j], BP_GOAL_EDGE_MARGIN_TICKS);
        b = &blocks[n * 7];
        b[0] = accel;
        bp_fbus_put_le16(&b[1], (uint16_t)tick);
        bp_fbus_put_le16(&b[3], 0);
        bp_fbus_put_le16(&b[5], (uint16_t)BP_GOAL_SPEED_CAP_STEPS);
        ids[n++] = k_ids[j];
        k->goal[j] = tick;
    }
    if (n == 0) return;
    bp_bus_sync_write(k->hal, BP_REG_ACCELERATION, 7, ids, blocks, n);
    k->wrote = 1;
}

/* ── state changes ───────────────────────────────────────────────────────── */
/* The one place that sets a latch, and it counts, also for one that is set already: whoever asked for something before this
 * moment named an older number, and the board does not do it (stopped_since below). */
static void latch(bp_kernel_t *k, uint16_t bit)
{
    k->latch = (uint16_t)(k->latch | bit);
    if (++k->stops == 0u) k->stops = 1u; /* 0 is nobody's number */
}

/* TELEOP or SETPOINT ends (or was not on): the link side takes no frame from here on. */
static void leave_mode(bp_kernel_t *k)
{
    bp_gen_leave(&k->gen, &k->inbox);
    atomic_store_explicit(&k->accepts, k->episode << 8 | BP_MODE_HOLD, memory_order_release);
}

/* The state a torque mask leaves: no torque → LIMP, some → MIXED_TORQUE (a fault state keeps its name, UPDATE and
 * PASSTHROUGH end in their own way; a full mask keeps the state it has). */
static void settle_state(bp_kernel_t *k)
{
    if (k->state == S_BUS_SILENT || k->state == S_PROVISION_FAULT || k->state == S_BOOT_PROBING ||
        k->state == S_UPDATE || k->state == S_PASSTHROUGH)
        return;
    if ((k->torque_mask & ALL) == ALL) return;
    leave_mode(k); /* no frame is taken in LIMP or MIXED_TORQUE */
    k->state = (k->torque_mask & ALL) == 0u ? S_LIMP : S_MIXED;
}

/* Leave TELEOP or SETPOINT (and a motion) for HOLD with a hold: COMMANDED keeps the goal, MEASURED
 * takes the reading and what the arm hangs there (bp_collision_hold; written once, exempt from the command clamp). */
static void hold(bp_kernel_t *k, int kind)
{
    if (mode_state(k->state)) leave_mode(k);
    bp_exec_clear(&k->exec);
    if (kind == HOLD_MEASURED) {
        bp_collision_hold(&bp_collision_compiled, COLLISION_FITTED, k->pos, k->goal, k->torque_mask, k->missed, k->held);
        k->one_shot = 1;
    }
    if (k->state != S_LIMP && k->state != S_MIXED && !(k->state == S_BUS_SILENT || k->state == S_PROVISION_FAULT))
        k->state = S_HOLD;
    settle_state(k);
}

/* PATH_DECEL in MOVING/STOPPING (a link loss, the BOOT key, STOP 0). */
static void path_decel(bp_kernel_t *k)
{
    if (k->state == S_STOPPING) return; /* already decelerating */
    if (bp_exec_start_stop(&k->exec, k->board_us)) {
        k->state = S_HOLD;
        event(k, BP_CODE_STOP_DONE, 0, 0, 0, 0, 0, 0);
    } else {
        k->state = S_STOPPING;
    }
}

/* A latch set: TELEOP and SETPOINT end in this cycle with the latch's hold (FX-C6). */
static void latch_set(bp_kernel_t *k, uint16_t bit, int kind)
{
    latch(k, bit);
    if (mode_state(k->state)) hold(k, kind);
}

/* The collision stop is disarmed for its settle window after ENERGISE, a mode entry and a CLEAR_LATCH that
 * clears a latch (§7.4). */
static void settle(bp_kernel_t *k)
{
    k->settle_until_us = k->board_us + BP_COLLISION_SETTLE_US;
}

/* ── boot: the probe's verdict ───────────────────────────────────────────── */
/* The servos the probe met and did not read as off, and which of them did not say. */
static void take_torque_of(bp_kernel_t *k, const bp_probe_result_t *p)
{
    size_t j;
    k->torque_read_mask = 0;
    for (j = 0; j < N; j++)
        if (p->servos[j].v[BP_FP_SLOT_PING] == 1 && p->torque_enable[j] != 0)
            k->torque_read_mask = (uint8_t)(k->torque_read_mask | (1u << j));
    k->unsaid = (uint8_t)(k->torque_read_mask & ~p->torque_mask);
}

static void adopt(bp_kernel_t *k, int64_t t)
{
    const bp_probe_result_t *p = &k->board->probe;
    size_t j;
    k->state = p->kernel_state;
    k->torque_mask = (uint8_t)(p->torque_mask & ALL);
    take_torque_of(k, p);
    for (j = 0; j < N; j++) {
        int32_t present = p->servos[j].v[BP_FP_SLOT_PRESENT];
        k->pos[j] = present >= 0 ? bp_fbus_decode_sm((uint16_t)present, BP_SIGN_BIT_POSITION) : 0;
        k->held[j] = k->pos[j];
        if ((k->torque_mask & (1u << j)) && p->goal[j] >= 0) {
            /* the servo clamps its goal into its window; a seed written just before the reset may
             * lie outside it (FX-C3a) */
            int32_t g = bp_fbus_decode_sm((uint16_t)p->goal[j], BP_SIGN_BIT_POSITION);
            k->held[j] = g < k_win_lo[j] ? k_win_lo[j] : (g > k_win_hi[j] ? k_win_hi[j] : g);
        }
        k->goal[j] = k->held[j];
    }
    k->unseen = k->torque_mask != ALL;
    if (k->torque_mask) latch(k, L_RESTART_HOLD); /* FX-C3b */
    bp_exec_init(&k->exec, k->held);
    bp_exec_note(&k->exec, k->held, t);
    k->probed_at_us = t;
}

/* ── the link side ───────────────────────────────────────────────────────── */
static uint32_t cmd_id_of(const bp_msg_t *m)
{
    switch (m->type) {
    case BP_TYPE_ENERGISE: return m->u.energise.cmd_id;
    case BP_TYPE_TORQUE_OFF: return m->u.torque_off.cmd_id;
    case BP_TYPE_TRAJ: return m->u.traj.cmd_id;
    case BP_TYPE_MODE: return m->u.mode.cmd_id;
    case BP_TYPE_STOP: return m->u.stop.cmd_id;
    case BP_TYPE_CLEAR_LATCH: return m->u.clear_latch.cmd_id;
    case BP_TYPE_CONFIG: return m->u.config.cmd_id;
    case BP_TYPE_DFU_BEGIN: return m->u.dfu_begin.cmd_id;
    case BP_TYPE_DFU_DATA: return m->u.dfu_data.cmd_id;
    case BP_TYPE_DFU_END: return m->u.dfu_end.cmd_id;
    case BP_TYPE_DFU_CONFIRM: return m->u.dfu_confirm.cmd_id;
    case BP_TYPE_REBOOT: return m->u.reboot.cmd_id;
    case BP_TYPE_PROV_CHALLENGE: return m->u.prov_challenge.cmd_id;
    case BP_TYPE_PROV_UNLOCK: return m->u.prov_unlock.cmd_id;
    case BP_TYPE_PASSTHROUGH: return m->u.passthrough.cmd_id;
    case BP_TYPE_PASSTHROUGH_END: return m->u.passthrough_end.cmd_id;
    default: return 0;
    }
}

_Static_assert(BP_KCMD_MEMORY > BP_KCMD_QUEUE, "the duplicate memory must outlast the commands under way (FW-1)");

/* A slot for a new command id: a free one, else the oldest answered one. A waiting slot is never taken:
 * at most BP_KCMD_QUEUE (< BP_KCMD_MEMORY) wait. */
static bp_kmem_t *mem_slot(bp_kernel_t *k)
{
    bp_kmem_t *best = NULL;
    size_t i;
    for (i = 0; i < BP_KCMD_MEMORY; i++) {
        bp_kmem_t *s = &k->mem[i];
        if (s->state == 0u) return s;
        if (s->state == 2u && (best == NULL || (int32_t)(s->stamp - best->stamp) < 0)) best = s;
    }
    return best;
}

/* The newest facts into `down`, whole. */
static void hand_down(bp_kernel_t *k)
{
    k->down[k->down_pos.back] = k->facts;
    bp_latest_publish(&k->down_pos);
}

/* A SETPOINT, judged on arrival by the mode the bus side takes frames in now; an accepted one carries that
 * mode's episode, so a mode that ends (or begins) meanwhile never runs on it. */
static void on_setpoint(bp_kernel_t *k, const bp_setpoint_t *f, int64_t rx_us)
{
    uint32_t accepts = atomic_load_explicit(&k->accepts, memory_order_acquire);
    uint8_t mask = 0, verdict;
    if (accepts >> 8 != k->offered_episode) {
        k->offered.has_frame = 0;
        k->offered_episode = accepts >> 8;
    }
    k->offered.mode = (uint8_t)(accepts & 0xFFu);
    verdict = bp_gen_offer(&k->offered, f, rx_us, &mask);
    if (verdict == BP_SP_ACCEPT) {
        k->facts.frame = k->offered.frame;
        k->facts.frame_us = k->offered.arrival_us;
        k->facts.frame_episode = k->offered_episode;
    } else {
        uint32_t latches = atomic_load_explicit(&k->summary, memory_order_acquire) >> 16 & L_DEFINED;
        k->facts.refused++;
        k->facts.refused_rule = verdict;
        k->facts.refused_mask = mask;
        k->facts.refused_code = verdict != BP_SETPOINT_RULE_OUTSIDE_MODE ? 0u
                                : latches ? BP_CODE_LATCHED : BP_CODE_BAD_MODE;
    }
    hand_down(k);
}

/* One entry for the bus side; there is room (k->waiting < BP_KCMD_QUEUE). */
static void push(bp_kernel_t *k, const bp_msg_t *m, uint8_t leave)
{
    bp_kcmd_t *c = &k->commands[bp_spsc_next(&k->command_pos, BP_KCMD_QUEUE)];
    if (m) c->msg = *m;
    c->session = bp_board_link_session(k->board);
    c->leave = leave;
    k->waiting++;
    bp_spsc_push(&k->command_pos);
}

/* REBOOT: not in a motion, nor with a command under way that may begin one. The servos keep what they hold. An image on
 * trial is let go first: flash is written here in every state REBOOT is taken in, for nothing moves, and the restart itself
 * leaves the arm alone for longer. */
static uint16_t reboot(bp_kernel_t *k, uint8_t state)
{
    if (state == S_BOOT_PROBING || moving_state(state) || mode_state(state)) return BP_CODE_BAD_MODE;
    if (k->waiting != 0u) return BP_CODE_BUSY;
    bp_dfu_let_go(&k->dfu);
    k->board->restart = 1;
    return BP_RESULT_OK;
}

/* The commands the link side answers itself or judges first (B10): it owns the flash and the keys. BP_RESULT_OK for one
 * that needs the bus side too: it goes down. */
static uint16_t link_side(bp_kernel_t *k, const bp_msg_t *m, uint16_t *detail)
{
    uint32_t w = atomic_load_explicit(&k->summary, memory_order_acquire);
    uint8_t state = w & SUMMARY_READY ? (uint8_t)(w & 0xFFu) : S_BOOT_PROBING;
    int holds = (w & SUMMARY_HOLDS) != 0u;
    int bench = k->board->session_bench;
    uint16_t result;
    if (k->hal->update == NULL) return BP_CODE_NOT_IN_VARIANT;
    switch (m->type) {
    case BP_TYPE_DFU_BEGIN: return bp_dfu_begin(&k->dfu, &m->u.dfu_begin, bench, detail);
    case BP_TYPE_DFU_DATA: return bp_dfu_data(&k->dfu, &m->u.dfu_data, bench, detail);
    case BP_TYPE_DFU_END: return bp_dfu_end(&k->dfu, detail);
    case BP_TYPE_DFU_CONFIRM:
        return bp_dfu_confirm(&k->dfu, m->u.dfu_confirm.build_number, (w & SUMMARY_TESTED) != 0u,
                              bp_board_link_probe_code(k->board), detail);
    case BP_TYPE_REBOOT: return reboot(k, state);
    case BP_TYPE_PROV_CHALLENGE:
        memset(&k->link_msg, 0, sizeof k->link_msg);
        k->link_msg.type = BP_TYPE_PROV_CHALLENGE_ACK;
        result = bp_pass_challenge(&k->pass, m->u.prov_challenge.cmd_id, state, holds, &k->link_msg.u.prov_challenge_ack);
        if (result == BP_RESULT_OK) bp_board_link_send(k->board, &k->link_msg);
        return result;
    case BP_TYPE_PROV_UNLOCK: return bp_pass_unlock(&k->pass, &m->u.prov_unlock, state, holds);
    case BP_TYPE_PASSTHROUGH: return bp_pass_packet(&k->pass, &m->u.passthrough);
    default: return bp_pass_end(&k->pass); /* PASSTHROUGH_END */
    }
}

static int of_the_link_side(uint8_t type)
{
    return type == BP_TYPE_DFU_DATA || type == BP_TYPE_DFU_END || type == BP_TYPE_DFU_CONFIRM || type == BP_TYPE_REBOOT ||
           type == BP_TYPE_PROV_CHALLENGE || type == BP_TYPE_PASSTHROUGH_END;
}

static int on_command(void *ctx, const bp_msg_t *m, int64_t rx_us)
{
    bp_kernel_t *k = ctx;
    uint32_t cmd_id;
    uint16_t result = BP_RESULT_OK, detail = 0;
    int down = !of_the_link_side(m->type);
    size_t i;
    bp_kmem_t *slot;
    if (m->type == BP_TYPE_SETPOINT) {
        on_setpoint(k, &m->u.setpoint, rx_us);
        return 1;
    }
    cmd_id = cmd_id_of(m);
    for (i = 0; i < BP_KCMD_MEMORY; i++) {
        const bp_kmem_t *known = &k->mem[i];
        if (known->state == 0u || known->cmd_id != cmd_id) continue;
        /* a duplicate: answered from the memory, never re-applied; one still under way gets its one ACK
         * when it is applied */
        if (known->state == 2u) bp_board_link_ack(k->board, &k->link_msg, cmd_id, known->result, known->detail);
        return 1;
    }
    if (down && k->waiting == BP_KCMD_QUEUE) result = BP_CODE_BUSY;
    else if (!down || m->type == BP_TYPE_DFU_BEGIN || m->type == BP_TYPE_PROV_UNLOCK || m->type == BP_TYPE_PASSTHROUGH)
        result = link_side(k, m, &detail);
    if (result == BP_CODE_BUSY) {
        /* refused, not remembered: the host may send the same id again later (FW-1) */
        bp_board_link_ack(k->board, &k->link_msg, cmd_id, BP_CODE_BUSY, 0);
        return 1;
    }
    slot = mem_slot(k);
    slot->cmd_id = cmd_id;
    slot->stamp = k->mem_stamp++;
    slot->result = result;
    slot->detail = detail;
    if (!down || result != BP_RESULT_OK) {
        slot->state = 2;
        bp_board_link_ack(k->board, &k->link_msg, cmd_id, result, detail);
        return 1;
    }
    slot->state = 1;
    push(k, m, BP_DFU_LEAVE_NO);
    if (m->type == BP_TYPE_DFU_BEGIN) bp_dfu_asked(&k->dfu, &m->u.dfu_begin);
    if (m->type == BP_TYPE_PROV_UNLOCK) bp_pass_asked(&k->pass, cmd_id);
    return 1;
}

static void on_answered(void *ctx, uint32_t session, const bp_ack_t *ack)
{
    bp_kernel_t *k = ctx;
    size_t i;
    k->waiting--;
    if (session != bp_board_link_session(k->board)) return; /* the memory belongs to the session after it */
    bp_dfu_answered(&k->dfu, ack->cmd_id, ack->result);
    bp_pass_answered(&k->pass, ack->cmd_id, ack->result);
    for (i = 0; i < BP_KCMD_MEMORY; i++) {
        if (k->mem[i].state != 1u || k->mem[i].cmd_id != ack->cmd_id) continue;
        k->mem[i].state = 2;
        k->mem[i].result = ack->result;
        k->mem[i].detail = ack->detail;
        return;
    }
}

static uint8_t on_waiting(void *ctx)
{
    return ((bp_kernel_t *)ctx)->waiting;
}

static void on_heartbeat(void *ctx, int64_t rx_us)
{
    bp_kernel_t *k = ctx;
    k->facts.heartbeat_us = rx_us;
    k->facts.heartbeat_session = bp_board_link_session(k->board);
    hand_down(k);
}

static void on_session(void *ctx)
{
    bp_kernel_t *k = ctx;
    memset(k->mem, 0, sizeof k->mem); /* command ids belong to their session */
    k->mem_stamp = 0;
    bp_dfu_hello(&k->dfu);
}

/* Every pass of the link task. */
static void on_poll(void *ctx)
{
    bp_kernel_t *k = ctx;
    uint32_t w = atomic_load_explicit(&k->summary, memory_order_acquire);
    if (k->hal->update == NULL) return;
    bp_dfu_poll(&k->dfu);
    if (k->dfu.leave != BP_DFU_LEAVE_NO && k->waiting < BP_KCMD_QUEUE) {
        push(k, NULL, k->dfu.leave);
        k->dfu.leave = BP_DFU_LEAVE_NO;
    }
    if (bp_pass_poll(&k->pass, (uint8_t)(w & 0xFFu))) k->board->restart = 1;
}

static void on_status(void *ctx, uint8_t *kernel_state, uint8_t *torque_mask)
{
    bp_kernel_t *k = ctx;
    uint32_t w = atomic_load_explicit(&k->summary, memory_order_acquire);
    if (!(w & SUMMARY_READY)) return;
    *kernel_state = (uint8_t)(w & 0xFFu);
    *torque_mask = (uint8_t)(w >> 8 & ALL);
}

static int on_holds(void *ctx)
{
    const bp_kernel_t *k = ctx;
    return (atomic_load_explicit(&k->summary, memory_order_acquire) & SUMMARY_HOLDS) != 0u;
}

static void on_boot_events(void *ctx)
{
    bp_kernel_t *k = ctx; /* the first EVENT boot of this boot has just gone out */
    uint32_t w = atomic_load_explicit(&k->summary, memory_order_acquire);
    if (!(w >> 16 & L_RESTART_HOLD)) return;
    memset(&k->link_msg, 0, sizeof k->link_msg);
    k->link_msg.type = BP_TYPE_EVENT;
    k->link_msg.u.event.board_us = (uint64_t)now_us(k);
    k->link_msg.u.event.code = BP_CODE_RESTART_HOLD;
    k->link_msg.u.event.joint_mask = (uint8_t)(w >> 8 & ALL);
    bp_board_link_send(k->board, &k->link_msg);
}

/* ── the bus side of the hand-over ───────────────────────────────────────── */
/* The newest heartbeat, frame and session. Asked at the cycle's start and again after every command
 * taken: what the link side knew when it handed a command down is then known here too. */
static void take_down(bp_kernel_t *k)
{
    const bp_down_t *d;
    int fresh = bp_latest_take(&k->down_pos);
    uint32_t session = bp_board_bus_session(k->board);
    d = &k->down[k->down_pos.front];
    if (session != k->session) {
        k->session = session;
        bp_watch_session(&k->watch); /* its own heartbeat is still to come */
    }
    if (!fresh) return;
    if (d->heartbeat_session != 0u) {
        if (d->heartbeat_us > k->watch.last_hb_us) bp_watch_heartbeat(&k->watch, d->heartbeat_us);
        k->watch.hb_this_session = d->heartbeat_session == k->session;
    }
    if (d->frame_episode == k->episode && mode_state(k->state)) {
        k->inbox.frame = d->frame;
        k->inbox.arrival_us = d->frame_us;
        k->inbox.has_frame = 1;
        if (d->frame_us > k->watch.stream_ref_us) k->watch.stream_ref_us = d->frame_us;
    }
}

/* May a DIAG_BUS_TIMING run take the bus? Not with a servo torqued or a command waiting (an ENERGISE). */
static int on_diag_allowed(void *ctx)
{
    bp_kernel_t *k = ctx;
    if (!k->initialised || under_power(k) != 0u || bp_spsc_waiting(&k->command_pos) != 0u) return 0;
    return k->state == S_LIMP || k->state == S_BUS_SILENT || k->state == S_PROVISION_FAULT;
}

/* ── the commands (bus task) ─────────────────────────────────────────────── */
/* TRAJ and MODE TELEOP/SETPOINT in a state that may move (footnote ¹ of §5.1). */
static uint16_t motion_refusal(bp_kernel_t *k)
{
    if ((k->torque_mask & ALL) != ALL) return BP_CODE_TORQUE_OFF;
    if (k->latch & L_BUS_FAULT) return BP_CODE_BUS_FAULT;
    if (k->latch & L_COLLISION) return BP_CODE_COLLISION_LATCHED;
    if (k->latch & L_DEFINED) return BP_CODE_LATCHED;
    return bp_watch_link_fresh(&k->watch, k->board_us) ? BP_RESULT_OK : BP_CODE_LINK_STALE;
}

static uint16_t probe_code(const bp_kernel_t *k)
{
    return k->board->probe.probe_code;
}

/* ENERGISE: the torque choke point, one cycle, synchronous (§5.3; the driver's set_torque(True)). */
static uint16_t do_energise(bp_kernel_t *k, uint16_t *detail, uint8_t bus_fault_at_start)
{
    bp_bus_reply_t r[N];
    int32_t present[N], written[N], effective[N], after[N];
    uint8_t blocks[N * 7], ones[N], lost, known = 0, wrong = 0;
    size_t j, attempt;
    bp_exec_clear(&k->exec); /* (1) */
    hold(k, HOLD_COMMANDED);
    /* (2) the seed read: a missing servo refuses before anything is written */
    bp_bus_sync_read(k->hal, BP_REG_PRESENT_POSITION, 2, k_ids, N, r);
    for (j = 0; j < N; j++) {
        if (r[j].outcome != BP_BUS_REPLY_OK) return BP_CODE_READ;
        present[j] = decode_tick(r[j].data);
    }
    /* (3) the edge, on a transition or under the read-fail latch */
    if (bp_edge_refusal(present, k->torque_mask, bus_fault_at_start)) {
        *detail = bp_edge_refusal(present, k->torque_mask, bus_fault_at_start);
        return BP_CODE_EDGE;
    }
    /* … and the band of the start's look, for an arm that has been limp and that nobody has looked at since: a hand may have
     * turned a joint past its end, and the servo would drive it back the long way round. Not after a host's „off": then a
     * hand guides it, and nobody refuses (owner, D-20261224-no-look-after-hand-guiding). */
    if ((k->unseen || k->look) && bp_band_refusal(present)) {
        *detail = bp_band_refusal(present);
        return BP_PROBE_BAND;
    }
    /* (4) the seed: Goal = Present (exempt from the command clamp), Acceleration 50, Goal_Speed 200 */
    for (j = 0; j < N; j++) {
        uint8_t *b = &blocks[j * 7];
        bp_seed_effective_goal((uint8_t)j, present[j], &written[j], &effective[j]); /* (5) */
        b[0] = BP_WRITE_ACCELERATION;
        bp_fbus_put_le16(&b[1], (uint16_t)written[j]);
        bp_fbus_put_le16(&b[3], 0);
        bp_fbus_put_le16(&b[5], (uint16_t)BP_SEED_SPEED_STEPS);
        ones[j] = 1;
    }
    bp_bus_sync_write(k->hal, BP_REG_ACCELERATION, 7, k_ids, blocks, N);
    /* (6) the enable, read back in the same cycle (FX-C7) */
    bp_bus_sync_write(k->hal, BP_REG_TORQUE_ENABLE, 1, k_ids, ones, N);
    {
        bp_bus_reply_t rb[N];
        bp_bus_sync_read(k->hal, BP_REG_TORQUE_ENABLE, 1, k_ids, N, rb);
        lost = 0;
        for (j = 0; j < N; j++)
            if (rb[j].outcome == BP_BUS_REPLY_OK && rb[j].data[0] == 0u) lost = (uint8_t)(lost | (1u << j));
    }
    /* (7) up to two reads; the wrong way or a missing servo drops the torque at once */
    for (attempt = 0; attempt < BP_POST_ENERGISE_READ_ATTEMPTS; attempt++) {
        known = 0;
        bp_bus_sync_read(k->hal, BP_REG_PRESENT_POSITION, 2, k_ids, N, r);
        for (j = 0; j < N; j++) {
            if (r[j].outcome != BP_BUS_REPLY_OK) continue;
            after[j] = decode_tick(r[j].data);
            known = (uint8_t)(known | (1u << j));
        }
        if (known == ALL) break;
    }
    for (j = 0; j < N; j++)
        if ((known & (1u << j)) && bp_wrong_way(effective[j], after[j], BP_TORQUE_ABORT_ERROR_TICKS))
            wrong = (uint8_t)(wrong | (1u << j));
    if (wrong || known != ALL) {
        uint8_t unknown, still = torque_off(k, ALL, &unknown); /* nothing between the verdict and this write */
        if (k->torque_mask) k->unseen = 1; /* it was under power, and fell */
        k->torque_mask = 0;               /* G15: belief off, even if the drop failed */
        k->torque_read_mask = (uint8_t)(still | unknown);
        k->unsaid = unknown;
        if (still) event(k, BP_CODE_TORQUE_OFF_FAILED, 0, still, still, 0, 0, 0);
        bp_exec_clear(&k->exec);
        k->state = (k->state == S_PROVISION_FAULT || k->state == S_BUS_SILENT) ? k->state : S_LIMP;
        *detail = wrong ? wrong : (uint8_t)(ALL & ~known);
        return wrong ? BP_CODE_WRONGWAY : BP_CODE_READ_AFTER_ENERGISE;
    }
    /* (8) */
    k->torque_mask = (uint8_t)(ALL & ~lost);
    k->torque_read_mask = k->torque_mask;
    k->unsaid = 0;
    for (j = 0; j < N; j++) {
        k->held[j] = effective[j];
        k->goal[j] = effective[j];
    }
    k->one_shot = 0;
    k->mode_accel = BP_WRITE_ACCELERATION;
    k->latch = (uint16_t)(k->latch & ~(L_RUNAWAY | L_SERVO_TORQUE_LOST | L_IDLE_TORQUE_OFF));
    k->state = S_HOLD;
    k->look = 0;
    k->unseen = lost != 0u;
#if !BP_MUTANT_IS(189)
    settle(k);
#endif
    bp_watch_energised(&k->watch, k->board_us); /* the idle torque-off counts from here (R5, D1) */
    if (lost) {
        /* a servo that reads 0 after the enable: a brown-out, never a re-write (§5.3); the rest hold */
        latch(k, L_SERVO_TORQUE_LOST);
        settle_state(k);
        event(k, BP_CODE_SERVO_TORQUE_LOST, 0, lost, 0, 0, 0, 0);
    }
    *detail = lost;
    return BP_RESULT_OK;
}

static uint16_t cmd_energise(bp_kernel_t *k, uint16_t *detail, uint8_t bus_fault_at_start)
{
    switch (k->state) {
    case S_BOOT_PROBING:
    case S_BUS_SILENT:
        return BP_CODE_NOT_PROBED;
    case S_PROVISION_FAULT:
        *detail = probe_code(k);
        return BP_CODE_PROVISION_FAULT;
    case S_TELEOP:
    case S_SETPOINT:
    case S_PASSTHROUGH:
    case S_UPDATE:
        return BP_CODE_BAD_MODE;
    default: /* MIXED, LIMP, HOLD (re-seed), MOVING and STOPPING (stopped, re-seeded) */
        return do_energise(k, detail, bus_fault_at_start);
    }
}

static uint16_t cmd_torque_off(bp_kernel_t *k, const bp_torque_off_t *c, uint16_t *detail)
{
    uint8_t mask = (uint8_t)(c->mask & ALL), still, unknown;
    if (mask == 0u) return BP_RESULT_OK;
    bp_exec_clear(&k->exec);
    if (mode_state(k->state) || moving_state(k->state)) hold(k, HOLD_COMMANDED);
    still = torque_off(k, mask, &unknown);
    /* the belief follows the reading; a servo that did not say is told of as one that holds, until it is read as off */
    k->torque_mask = (uint8_t)((k->torque_mask & ~mask) | still);
    k->torque_read_mask = (uint8_t)((k->torque_read_mask & ~mask) | still | unknown);
    k->unsaid = (uint8_t)((k->unsaid & ~mask) | unknown);
    settle_state(k);
    *detail = still;
    return still ? BP_CODE_TORQUE_OFF_FAILED : BP_RESULT_OK;
}

static uint16_t cmd_traj(bp_kernel_t *k, const bp_traj_t *t, uint16_t *detail)
{
    uint16_t refusal, result;
    switch (k->state) {
    case S_BOOT_PROBING: return BP_CODE_NOT_PROBED;
    case S_BUS_SILENT: return BP_CODE_BUS_FAULT;
    case S_PROVISION_FAULT: *detail = probe_code(k); return BP_CODE_PROVISION_FAULT;
    case S_MIXED:
    case S_LIMP: return BP_CODE_TORQUE_OFF;
    case S_HOLD:
    case S_MOVING:
    case S_STOPPING: break;
    default: return BP_CODE_BAD_MODE; /* TELEOP, SETPOINT, PASSTHROUGH, UPDATE */
    }
    refusal = motion_refusal(k);
    if (refusal != BP_RESULT_OK) return refusal;
    result = bp_exec_apply(&k->exec, t, k->board_us, k->held);
    if (result != BP_RESULT_OK) return result;
    k->one_shot = 0;
    if (k->state == S_HOLD) settle(k); /* entering PROGRAM */
    if (k->state == S_HOLD || (k->state == S_STOPPING && !k->exec.stopping)) k->state = S_MOVING;
    return BP_RESULT_OK;
}

static uint16_t cmd_mode(bp_kernel_t *k, const bp_mode_t *c, uint16_t *detail)
{
    uint16_t refusal;
    if (c->mode == BP_MODE_TELEOP_ONBOARD) return BP_CODE_NOT_IN_VARIANT; /* O8 builds only */
    if (c->mode > BP_MODE_TELEOP_ONBOARD) return BP_CODE_OUT_OF_WINDOW;
    if (c->mode == BP_MODE_HOLD) {
        switch (k->state) {
        case S_BOOT_PROBING: return BP_CODE_NOT_PROBED;
        case S_LIMP: return BP_CODE_TORQUE_OFF;
        case S_HOLD: return BP_RESULT_OK;
        case S_MOVING:
        case S_STOPPING:
        case S_TELEOP:
        case S_SETPOINT:
            hold(k, HOLD_COMMANDED); /* entry and exit change no goal */
            return BP_RESULT_OK;
        default: return BP_CODE_BAD_MODE; /* BUS_SILENT, PROVISION_FAULT, MIXED, PASSTHROUGH, UPDATE */
        }
    }
    switch (k->state) {
    case S_BOOT_PROBING: return BP_CODE_NOT_PROBED;
    case S_BUS_SILENT: return BP_CODE_BUS_FAULT;
    case S_PROVISION_FAULT: *detail = probe_code(k); return BP_CODE_PROVISION_FAULT;
    case S_MIXED:
    case S_LIMP: return BP_CODE_TORQUE_OFF;
    case S_TELEOP:
    case S_SETPOINT: return mode_of(k->state) == c->mode ? BP_RESULT_OK : BP_CODE_BAD_MODE;
    case S_HOLD: break;
    default: return BP_CODE_BAD_MODE; /* MOVING, STOPPING, PASSTHROUGH, UPDATE */
    }
    refusal = motion_refusal(k);
    if (refusal != BP_RESULT_OK) return refusal;
    bp_gen_enter(&k->gen, &k->inbox, c->mode, k->held, k->scale_pct);
    k->watch.stream_ref_us = k->board_us; /* TELEOP's stream clock starts at the entry */
    k->episode = (k->episode + 1u) & 0xFFFFFFu;
    if (k->episode == 0u) k->episode = 1u;
    atomic_store_explicit(&k->accepts, k->episode << 8 | c->mode, memory_order_release);
    k->one_shot = 0;
    k->state = c->mode == BP_MODE_TELEOP ? S_TELEOP : S_SETPOINT;
    k->mode_accel = c->mode == BP_MODE_TELEOP ? BP_ACCELERATION_TELEOP : BP_ACCELERATION_SETPOINT;
    settle(k);
    return BP_RESULT_OK;
}

static uint16_t cmd_stop(bp_kernel_t *k, const bp_stop_t *c)
{
    if (c->kind > BP_STOP_KIND_HOLD_MEASURED) return BP_CODE_OUT_OF_WINDOW;
    switch (k->state) {
    case S_BOOT_PROBING: return BP_CODE_NOT_PROBED;
    case S_LIMP: return BP_CODE_TORQUE_OFF;
    case S_HOLD:
        if (c->kind == BP_STOP_KIND_HOLD_MEASURED) hold(k, HOLD_MEASURED);
        else if (c->kind == BP_STOP_KIND_PATH_DECEL) event(k, BP_CODE_STOP_DONE, 0, 0, 0, 0, 0, 0);
        return BP_RESULT_OK;
    case S_MOVING:
    case S_STOPPING:
        if (c->kind == BP_STOP_KIND_PATH_DECEL) path_decel(k);
        else hold(k, c->kind == BP_STOP_KIND_HOLD_MEASURED ? HOLD_MEASURED : HOLD_COMMANDED);
        return BP_RESULT_OK;
    case S_TELEOP:
    case S_SETPOINT:
        /* any stop returns to HOLD (no latch); there is no path to decelerate along */
        hold(k, c->kind == BP_STOP_KIND_HOLD_MEASURED ? HOLD_MEASURED : HOLD_COMMANDED);
        return BP_RESULT_OK;
    default: return BP_CODE_BAD_MODE; /* BUS_SILENT, PROVISION_FAULT, MIXED, PASSTHROUGH, UPDATE */
    }
}

static uint16_t cmd_clear_latch(bp_kernel_t *k, const bp_clear_latch_t *c)
{
    /* BUS_FAULT clears itself on the first full read and has no key */
    uint16_t mask = (uint16_t)(c->mask & L_DEFINED & ~L_BUS_FAULT);
    if ((mask & L_STOP_KEY) && (k->latch & L_STOP_KEY) && k->key_down) return BP_CODE_STOP_KEY_HELD;
#if BP_MUTANT_IS(188)
    settle(k);
#else
    if (k->latch & mask) settle(k); /* one that clears nothing never opens the stop */
#endif
    k->latch = (uint16_t)(k->latch & ~mask);
    return BP_RESULT_OK;
}

static uint16_t tighten_ms(int64_t *slot, int32_t value, int32_t lo, int32_t hi)
{
    int64_t us = (int64_t)value * 1000;
    if (value < lo || value > hi) return BP_CODE_OUT_OF_WINDOW;
    if (us > *slot) return BP_CODE_CONFIG_LOOSEN;
    *slot = us;
    return BP_RESULT_OK;
}

static uint16_t cmd_config(bp_kernel_t *k, const bp_config_t *c)
{
    switch (c->key) {
    case BP_CONFIG_KEY_COLLISION_SCOPE_ADD: {
        int32_t known = (1 << BP_COLLISION_SCOPE_BIT_SETPOINT) | (1 << BP_COLLISION_SCOPE_BIT_PROGRAM);
        if (c->value < 0 || (c->value & ~known)) return BP_CODE_OUT_OF_WINDOW;
        k->collision_scope = (uint8_t)(k->collision_scope | c->value); /* add only, never remove */
        return BP_RESULT_OK;
    }
    case BP_CONFIG_KEY_LINK_TIMEOUT_MS:
        return tighten_ms(&k->watch.t_link_us, c->value, BP_LINK_TIMEOUT_MS_MIN, BP_LINK_TIMEOUT_MS_MAX);
    case BP_CONFIG_KEY_TELEOP_TIMEOUT_MS:
        return tighten_ms(&k->watch.t_stream_us, c->value, BP_TELEOP_TIMEOUT_MS_MIN, BP_TELEOP_TIMEOUT_MS_MAX);
    case BP_CONFIG_KEY_TRACKER_SCALE_PCT:
        if (c->value < BP_TRACKER_SCALE_PCT_MIN || c->value > BP_TRACKER_SCALE_PCT_MAX) return BP_CODE_OUT_OF_WINDOW;
        if (c->value > k->scale_pct) return BP_CODE_CONFIG_LOOSEN;
        k->scale_pct = (uint8_t)c->value; /* from the next MODE entry on, never inside a mode */
        return BP_RESULT_OK;
    default:
        return BP_CODE_OUT_OF_WINDOW;
    }
}

/* A new probe of the arm; what it changes, the kernel takes on. The latches stay. */
static void probe_again(bp_kernel_t *k, int64_t now)
{
    uint8_t was = k->state;
    bp_board_probe(k->board);
    k->probed_at_us = now;
    k->look = 0;
    k->unseen = 1; /* until the torque-on: a hand has it */
    take_torque_of(k, &k->board->probe);
    if (k->board->probe.kernel_state != was || (k->board->probe.torque_mask & ALL) != k->torque_mask) adopt(k, now);
}

/* Is the arm limp? The belief does not say it: servos can be switched on behind the board's back. So every servo of the arm
 * that has answered since the start is asked now, and one that says nothing any more is unknown, not off (*detail: which). A
 * board that has met none is not held up: for a firmware that cannot speak to its servos the update is the cure. */
static uint16_t arm_refusal(bp_kernel_t *k, uint16_t *detail)
{
    uint32_t silent;
    if (bp_probe_torqued(k->hal, k->board->met_ids & ALL, &silent)) return BP_CODE_DFU_STATE;
    *detail = (uint16_t)silent;
    return silent ? BP_CODE_DFU_STATE : BP_RESULT_OK;
}

/* DFU_BEGIN: UPDATE, only with every servo off, so nothing the board guards is left to guard there. A refusal leaves the
 * belief and the state as they were. Then the arm is probed: the new image's confirm compares with this moment (core/dfu.h),
 * a limp arm that was well is not probed again, and who was not there before is asked too. */
static uint16_t cmd_dfu_begin(bp_kernel_t *k, uint16_t *detail)
{
    uint16_t refusal;
    if (k->state != S_BUS_SILENT && k->state != S_LIMP && k->state != S_PROVISION_FAULT && k->state != S_MIXED)
        return BP_CODE_DFU_STATE; /* BOOT_PROBING, HOLD (torque off first), MOVING … UPDATE */
    if (k->torque_mask & ALL) return BP_CODE_DFU_STATE;
    refusal = arm_refusal(k, detail);
    if (refusal != BP_RESULT_OK) return refusal;
    probe_again(k, k->board_us);
    refusal = arm_refusal(k, detail);
    if (refusal != BP_RESULT_OK) return refusal;
    k->torque_read_mask = 0; /* they have just said so */
    k->unsaid = 0;
    k->before_update = k->state;
    k->state = S_UPDATE;
    return BP_RESULT_OK;
}

/* The link side's own order. A HELLO may give it although the DFU_BEGIN before it was never applied. */
static void leave_update(bp_kernel_t *k, uint8_t leave)
{
    if (k->state != S_UPDATE) return;
    k->state = k->before_update;
    if (leave == BP_DFU_LEAVE_TELL) event(k, BP_CODE_DFU_ABORTED, 0, 0, 0, 0, 0, 0);
}

/* PROV_UNLOCK, its signature already checked: every servo is asked, never the belief. */
static uint16_t cmd_unlock(bp_kernel_t *k)
{
    uint16_t refusal = bp_pass_state_refusal(k->state, k->torque_mask != 0u);
    uint32_t silent;
    if (refusal != BP_RESULT_OK) return refusal;
    if (bp_probe_torqued(k->hal, k->board->probe.seen_ids, &silent)) return BP_CODE_NOT_LIMP;
    if (silent) return BP_CODE_READ;
    k->state = S_PASSTHROUGH;
    return BP_RESULT_OK;
}

static uint16_t cmd_passthrough(bp_kernel_t *k, const bp_passthrough_t *c, uint16_t *detail)
{
    bp_msg_t *m = &k->msg;
    uint16_t result;
    if (k->state != S_PASSTHROUGH) return BP_CODE_NOT_UNLOCKED;
    m->type = BP_TYPE_PASSTHROUGH_REPLY;
    result = bp_pass_run(k->hal, c, &m->u.passthrough_reply, detail);
    if (result == BP_RESULT_OK) bp_board_send(k->board, m);
    return result;
}

/* Whoever gives power or motion or clears a latch names the stops he knew of (STATE's `stops`). There was one since, or a
 * restart: what he asks for was meant for another moment, and time cannot tell, for it is he who may have stood still.
 * What stops the arm is not asked for a number. */
static int stopped_since(const bp_kernel_t *k, const bp_msg_t *m)
{
    switch (m->type) {
    case BP_TYPE_ENERGISE: return m->u.energise.stops != k->stops;
    case BP_TYPE_TRAJ: return m->u.traj.stops != k->stops;
    case BP_TYPE_MODE: return m->u.mode.mode != BP_MODE_HOLD && m->u.mode.stops != k->stops;
    case BP_TYPE_CLEAR_LATCH: return m->u.clear_latch.stops != k->stops;
    default: return 0;
    }
}

static void apply(bp_kernel_t *k, const bp_kcmd_t *c, uint8_t bus_fault_at_start)
{
    const bp_msg_t *m = &c->msg;
    uint16_t result = BP_RESULT_OK, detail = 0;
    if (stopped_since(k, m)) {
        answer(k, cmd_id_of(m), BP_CODE_STOPPED_SINCE, 0);
        return;
    }
    switch (m->type) {
    case BP_TYPE_ENERGISE: result = cmd_energise(k, &detail, bus_fault_at_start); break;
    case BP_TYPE_TORQUE_OFF: result = cmd_torque_off(k, &m->u.torque_off, &detail); break;
    case BP_TYPE_TRAJ: result = cmd_traj(k, &m->u.traj, &detail); break;
    case BP_TYPE_MODE: result = cmd_mode(k, &m->u.mode, &detail); break;
    case BP_TYPE_STOP: result = cmd_stop(k, &m->u.stop); break;
    case BP_TYPE_CLEAR_LATCH: result = cmd_clear_latch(k, &m->u.clear_latch); break;
    case BP_TYPE_CONFIG: result = cmd_config(k, &m->u.config); break;
    case BP_TYPE_DFU_BEGIN: result = cmd_dfu_begin(k, &detail); break;
    case BP_TYPE_PROV_UNLOCK: result = cmd_unlock(k); break;
    case BP_TYPE_PASSTHROUGH: result = cmd_passthrough(k, &m->u.passthrough, &detail); break;
    default: result = BP_CODE_NOT_IN_VARIANT; break;
    }
    answer(k, cmd_id_of(m), result, detail);
}

/* What waits, and what comes while it is applied (a TORQUE_OFF is never a cycle late); but no more than can be under
 * way at once, so that a host which never stops sending does not keep the cycle from ending. And one PASSTHROUGH a
 * cycle: it may wait half a second for its reply, and the task watchdog wants a cycle every second. */
static void apply_commands(bp_kernel_t *k, uint8_t bus_fault_at_start)
{
    int left = BP_KCMD_QUEUE;
    while (left-- > 0 && bp_spsc_waiting(&k->command_pos) > 0u) {
        const bp_kcmd_t *c = &k->commands[bp_spsc_first(&k->command_pos, BP_KCMD_QUEUE)];
        take_down(k);
        if (c->leave != BP_DFU_LEAVE_NO) {
            leave_update(k, c->leave);
            publish_summary(k);
            bp_board_drop(k->board, c->session, 0);
        } else if (c->session == k->session) { /* a command never crosses a session (FX-C14) */
            if (c->msg.type == BP_TYPE_PASSTHROUGH) left = 0;
            apply(k, c, bus_fault_at_start);
        } else {
            bp_board_drop(k->board, c->session, cmd_id_of(&c->msg));
        }
        bp_spsc_pop(&k->command_pos);
    }
}

/* ── the cycle (bus task) ────────────────────────────────────────────────── */
/* What it reads of all servos at once: position, speed and load (56 to 61); the bench image on to the current (70). A servo
 * that is asked again is asked for the six bytes in every image, so a cycle with a lost reply stays short. */
#if BP_VARIANT == BP_VARIANT_BENCH
#define CURRENT_AT (BP_REG_PRESENT_CURRENT - BP_REG_PRESENT_POSITION)
#define READ_LEN (CURRENT_AT + BP_REG_PRESENT_CURRENT_SIZE)
#else
#define READ_LEN 6
#endif

static void read_arm(bp_kernel_t *k)
{
    bp_bus_reply_t r[N];
    size_t j;
    k->missed = 0;
    k->cycle_missed = k->cycle_corrupt = 0;
    bp_bus_sync_read(k->hal, BP_REG_PRESENT_POSITION, READ_LEN, k_ids, N, r);
    for (j = 0; j < N; j++) {
        bp_bus_reply_t one;
        const bp_bus_reply_t *got = &r[j];
#if BP_VARIANT == BP_VARIANT_BENCH
        k->current[j] = BP_CURRENT_UNREAD;
        if (r[j].outcome == BP_BUS_REPLY_OK)
            k->current[j] = bp_fbus_decode_sm(bp_fbus_get_le16(&r[j].data[CURRENT_AT]), BP_SIGN_BIT_POSITION);
#endif
        if (r[j].outcome != BP_BUS_REPLY_OK) {
            if (r[j].outcome == BP_BUS_REPLY_CORRUPT) k->cycle_corrupt++;
            else k->cycle_missed++;
            /* one immediate per-id retry within the cycle (spec B's own rule) */
            bp_bus_read(k->hal, k_ids[j], BP_REG_PRESENT_POSITION, 6, BP_BUS_REPLY_WINDOW_US(6), &one);
            if (one.outcome != BP_BUS_REPLY_OK) {
                k->missed = (uint8_t)(k->missed | (1u << j));
                continue;
            }
            got = &one;
        }
        k->heard[j] = k->goal[j];
        k->pos[j] = decode_tick(&got->data[0]);
        k->vel[j] = bp_fbus_decode_sm(bp_fbus_get_le16(&got->data[2]), BP_SIGN_BIT_POSITION);
        k->load[j] = bp_fbus_decode_sm(bp_fbus_get_le16(&got->data[4]), BP_SIGN_BIT_LOAD);
        k->status[j] = got->error;
    }
}

static void stop_key(bp_kernel_t *k)
{
    int low = k->io.io0_low ? k->io.io0_low(k->io.ctx) : 0;
    if (low) {
        k->key_high = 0;
        if (k->key_low < 255u) k->key_low++;
    } else {
        k->key_low = 0;
        if (k->key_high < 255u) k->key_high++;
    }
    if (k->key_down && k->key_high >= BP_STOP_KEY_DEBOUNCE_CYCLES) k->key_down = 0;
    if (k->key_down || k->key_low < BP_STOP_KEY_DEBOUNCE_CYCLES) return;
    k->key_down = 1; /* a press */
    if (k->state == S_PASSTHROUGH || k->state == S_UPDATE) return; /* no servo the board knows of has torque there */
    latch(k, L_STOP_KEY);
    if (moving_state(k->state)) path_decel(k);
    else if (mode_state(k->state)) hold(k, HOLD_COMMANDED); /* no TELEOP_LOST / SETPOINT_LOST on top */
    event(k, BP_CODE_STOP_KEY, 0, 0, 0, 0, 0, 0);
}

static void brown_out(bp_kernel_t *k, uint8_t index, int32_t torque)
{
    uint8_t bit = (uint8_t)(1u << index);
    if (torque < 0) return;
    k->unsaid = (uint8_t)(k->unsaid & ~bit);
    if (torque == 0) {
        k->torque_read_mask = (uint8_t)(k->torque_read_mask & ~bit);
        if (k->torque_mask & bit) {
            /* believed on, reads 0: a brown-out (no automatic re-energise) */
            k->torque_mask = (uint8_t)(k->torque_mask & ~bit);
            k->look = 1; /* the 12 V went, and with them perhaps the servo */
            latch_set(k, L_SERVO_TORQUE_LOST, HOLD_COMMANDED);
            if (moving_state(k->state)) hold(k, HOLD_COMMANDED);
            settle_state(k);
            event(k, BP_CODE_SERVO_TORQUE_LOST, 0, bit, 0, 0, 0, 0);
        }
        return;
    }
    if (!(k->torque_mask & bit) && !(k->torque_read_mask & bit)) {
        k->look = 1; /* somebody else had the arm */
        event(k, BP_CODE_SERVO_TORQUE_UNEXPECTED, 0, bit, torque, 0, 0, 0);
    }
    k->torque_read_mask = (uint8_t)(k->torque_read_mask | bit);
}

static void watchdogs(bp_kernel_t *k)
{
    int link, stream, idle, retry;
    uint8_t torqued = under_power(k), failed;
    link = bp_watch_link_expired(&k->watch, k->board_us);
    stream = bp_watch_stream_expired(&k->watch, k->board_us);
    idle = bp_watch_idle_due(&k->watch, k->board_us);
    k->watch.idle_failed = (uint8_t)(k->watch.idle_failed & torqued); /* off since, or re-read: counts again */
    failed = k->watch.idle_failed;
    retry = bp_watch_idle_retry_due(&k->watch, k->board_us);
    if (link && moving_state(k->state) && !(k->latch & L_LINK_LOST)) {
        latch(k, L_LINK_LOST);
        path_decel(k);
        event(k, BP_CODE_LINK_LOST, 0, 0, 1, 0, 0, 0);
    } else if (link && k->state == S_TELEOP) {
        latch_set(k, L_TELEOP_LOST, HOLD_COMMANDED);
        event(k, BP_CODE_TELEOP_LOST, 0, 0, 1, 0, 0, 0);
    } else if (link && k->state == S_SETPOINT) {
        latch_set(k, L_SETPOINT_LOST, HOLD_COMMANDED);
        event(k, BP_CODE_SETPOINT_LOST, 0, 0, 1, 0, 0, 0);
    } else if (stream && k->state == S_TELEOP) {
        latch_set(k, L_TELEOP_LOST, HOLD_COMMANDED);
        event(k, BP_CODE_TELEOP_LOST, 0, 0, 2, 0, 0, 0);
    }
    /* R5 (D1): past the reference every believed-torqued servo is switched off, again and again if a
     * servo is energised behind the board's back; one that refused it is asked again once a second (Q1).
     * FW-R5: a read-back that went unanswered is unknown, not off — the servo stays in the refusing set and
     * the read mask until a read shows 0 (the retry's next read-back, or the health round), so a flaky
     * connection to a refusing servo never makes the health round fire the whole torque-off again; the
     * events name every servo whose torque-off is not confirmed. */
    if (idle && (torqued & ~failed) && k->state != S_PASSTHROUGH && k->state != S_UPDATE) {
        uint8_t before = torqued, still, unknown;
        if (mode_state(k->state) || moving_state(k->state)) hold(k, HOLD_COMMANDED);
        bp_exec_clear(&k->exec);
        still = torque_off(k, ALL, &unknown);
        still = (uint8_t)(still | unknown);
        k->torque_mask = 0;
        k->torque_read_mask = still;
        k->unsaid = unknown;
        k->unseen = 1;
        settle_state(k);
        latch(k, L_IDLE_TORQUE_OFF);
        k->watch.idle_failed = still;
        k->watch.idle_retry_us = k->board_us;
        event(k, BP_CODE_IDLE_TORQUE_OFF, 0, before, before, 0, 0, 0);
        if (still) event(k, BP_CODE_TORQUE_OFF_FAILED, 0, still, still, 0, 0, 0);
    } else if (retry && k->state != S_PASSTHROUGH && k->state != S_UPDATE) {
        /* Q1: only the servos that refused, the write, its read-back and its one repeat (§5.3); no new
         * idle event or latch, and torque_off_failed only when the set of refusing servos changes. */
        uint8_t unknown, still = torque_off(k, failed, &unknown);
        still = (uint8_t)(still | unknown);
        k->torque_read_mask = (uint8_t)((k->torque_read_mask & ~failed) | still);
        k->unsaid = (uint8_t)((k->unsaid & ~failed) | unknown);
        k->watch.idle_failed = still;
        k->watch.idle_retry_us = k->board_us;
        if (still && still != failed) event(k, BP_CODE_TORQUE_OFF_FAILED, 0, still, still, 0, 0, 0);
    }
}

/* Two signed 16-bit values in one word (EVENT collision's data), without an implementation-defined conversion. */
static int32_t pack16(int32_t lo, int32_t hi)
{
    uint32_t u = ((uint32_t)lo & 0xFFFFu) | (((uint32_t)hi & 0xFFFFu) << 16);
    return u <= 0x7FFFFFFFu ? (int32_t)u : -(int32_t)(~u) - 1;
}

/* Every torqued arm joint answered this cycle and reads |vel| within the collision stop's gate. */
static int at_rest(const bp_kernel_t *k)
{
    size_t j;
    for (j = 0; j < BP_COLLISION_N; j++) {
        if (!(k->torque_mask & (1u << j))) continue;
        if ((k->missed & (1u << j)) || k->vel[j] > BP_COLLISION_GATE_STEPS || k->vel[j] < -BP_COLLISION_GATE_STEPS)
            return 0;
    }
    return 1;
}

/* The collision stop (B16; appendix protocol §7.4), before the cycle's commands (§5.2 step 4). Armed in its scope
 * — TELEOP once its model is fitted, SETPOINT and PROGRAM (MOVING/STOPPING) when compiled in or added by CONFIG key 1 — once the
 * settle window has passed, and in the tail of each of them (owner decision 2026-12-14, TELEOP's by the
 * coordinator's): in HOLD after it, until every torqued arm joint has read |vel| within the gate for
 * BP_COLLISION_TAIL_REST_US, at most BP_COLLISION_TAIL_MAX_US after the last cycle judged there. A trip freezes
 * the source (the path dropped, TELEOP or SETPOINT left: mode HOLD, no second latch, FX-C6), relaxes in place
 * (HOLD_MEASURED: every torqued joint at its reading plus its hang, bp_collision_hold; written once, exempt from the
 * command clamp), latches COLLISION and raises collision: joint_mask = the tripped joints, data = the residuals of joints
 * 1–5 as signed 16-bit halves (r1 | r2 << 16, r3 | r4 << 16, r5) and the joints the overload bit tripped. It is taken once
 * more at +0.35 s while COLLISION stays latched, when the thing it met has let go of what it had been pressed by
 * (nothing moves then: TRAJ and MODE are refused; CLEAR_LATCH ends it, a torque-off leaves nothing to write). */
static void collision(bp_kernel_t *k)
{
    const uint8_t scope = (uint8_t)(BP_COLLISION_SCOPE_COMPILED_ADD | k->collision_scope);
    const int scoped = bp_collision_in_scope(k->state, scope, COLLISION_FITTED);
    bp_collision_out_t out;
    int32_t r[BP_COLLISION_N];
    size_t j;
    if (k->relax_left) {
        if (!(k->latch & L_COLLISION)) {
            k->relax_left = 0;
        } else if (k->board_us >= k->relax_at_us) {
            hold(k, HOLD_MEASURED);
            k->relax_left--;
            k->relax_at_us += BP_COLLISION_RELAX_EVERY_US;
        }
    }
#if !BP_MUTANT_IS(185)
#if BP_MUTANT_IS(191)
    if (scoped && k->state != S_TELEOP) {
#else
    if (scoped) { /* every state in scope judges motion: TELEOP, SETPOINT, MOVING, STOPPING */
#endif
        k->tail = 1;
        k->tail_until_us = k->board_us + BP_COLLISION_TAIL_MAX_US;
        k->rest_since_us = -1;
    } else
#endif
    if (k->tail) {
#if BP_MUTANT_IS(187)
        if (k->state != S_HOLD) {
#else
        if (k->state != S_HOLD || k->board_us >= k->tail_until_us) {
#endif
            k->tail = 0;
        } else if (!at_rest(k)) {
            k->rest_since_us = -1;
#if BP_MUTANT_IS(186)
        } else {
            k->tail = 0;
#else
        } else if (k->rest_since_us < 0) {
            k->rest_since_us = k->board_us;
        } else if (k->board_us - k->rest_since_us >= BP_COLLISION_TAIL_REST_US) {
            k->tail = 0;
#endif
        }
    }
    k->armed = (uint8_t)((scoped || k->tail) && k->board_us >= k->settle_until_us);
    if (!k->armed) {
        bp_collision_reset(&k->det);
        return;
    }
    bp_collision_step(&k->det, &bp_collision_compiled, k->pos, k->vel, k->load, k->status, k->torque_mask,
                      k->missed, &out);
    if (!out.trip) return;
    latch(k, L_COLLISION);
    hold(k, HOLD_MEASURED);
    k->armed = k->tail = 0;
    k->relax_left = BP_COLLISION_RELAX_SENDS - 1;
    k->relax_at_us = k->board_us + BP_COLLISION_RELAX_EVERY_US; /* HOLD from here: the next cycle resets the counts */
    for (j = 0; j < BP_COLLISION_N; j++) r[j] = bp_collision_residual_word(out.residual[j]);
    event(k, BP_CODE_COLLISION, 0, out.trip, pack16(r[0], r[1]), pack16(r[2], r[3]), pack16(r[4], 0), out.overload);
}

/* Servos do not answer, and whatever moved the arm is over: the queue cleared, the writes silenced until all six answer. */
static void bus_fault(bp_kernel_t *k)
{
    latch(k, L_BUS_FAULT);
    if (k->torque_mask == 0u) k->look = 1; /* who answers next may be another servo; one that kept its power is not */
    k->unsaid = (uint8_t)(k->unsaid | (ALL & ~k->torque_read_mask)); /* and nobody knows whether somebody else switched it on */
    k->torque_read_mask = ALL;
    if (mode_state(k->state) || moving_state(k->state)) hold(k, HOLD_COMMANDED);
    event(k, BP_CODE_BUS_FAULT_LATCHED, 0, k->missed, (int32_t)((k->board_us - k->rf.since_us) / 1000), 0, 0, 0);
}

/* Would this goal take a servo that does not answer further than BP_SILENT_GOAL_TICKS from the last one it has heard? It
 * jumps to whatever stands when it answers again: by distance, for a time would be 1 degree of a slow motion and 71 of a
 * fast one. From the goal and not from the reading, since a sound joint trails its goal and hangs below it. */
static int leaves_a_silent_servo_behind(const bp_kernel_t *k, const int32_t goal[N])
{
    size_t j;
    for (j = 0; j < N; j++) {
        int32_t away = goal[j] - k->heard[j];
        if ((k->missed & (1u << j)) && (away > BP_SILENT_GOAL_TICKS || away < -BP_SILENT_GOAL_TICKS)) return 1;
    }
    return 0;
}

static void read_fail(bp_kernel_t *k)
{
    uint8_t v = bp_read_fail_update(&k->rf, k->board_us, k->missed, (k->latch & L_BUS_FAULT) != 0u);
    if (v == BP_RF_LATCH) {
        bus_fault(k);
    } else if (v == BP_RF_CLEAR) {
        k->clear_bus_fault = 1;
    }
}

static void compute_goal(bp_kernel_t *k)
{
    uint8_t write = 0, exempt = 0, accel = k->mode_accel, f = 0;
    int moves = moving_state(k->state) || mode_state(k->state);
    size_t j;
    int32_t g[N];
    k->wrote = 0;
    if (moving_state(k->state)) f = bp_exec_cycle(&k->exec, k->board_us, g);
    else if (moves) bp_gen_cycle(&k->gen, &k->inbox, k->board_us, g);
    if (moves && leaves_a_silent_servo_behind(k, g)) {
        bus_fault(k);
        moves = 0;
    }
    if (moves) {
        memcpy(k->goal, g, sizeof g);
        write = 1;
        if (moving_state(k->state)) {
            accel = BP_ACCELERATION_MOVING;
        } else {
            exempt = !k->inbox.has_frame; /* until the first frame: exactly the held goal (entering moves nothing) */
            accel = k->state == S_TELEOP ? BP_ACCELERATION_TELEOP : BP_ACCELERATION_SETPOINT;
        }
        if (f & (BP_EXEC_DONE | BP_EXEC_STOP_DONE)) {
            k->state = S_HOLD;
            event(k, f & BP_EXEC_DONE ? BP_CODE_TRAJ_DONE : BP_CODE_STOP_DONE, 0, 0, 0, 0, 0, 0);
        }
    } else if (k->state == S_HOLD && k->one_shot) {
        memcpy(k->goal, k->held, sizeof k->held);
        write = 1;
        exempt = 1; /* HOLD_MEASURED of a joint resting in the band: a guard must not create motion */
        k->one_shot = 0;
    } else {
        memcpy(k->goal, k->held, sizeof k->held);
    }
    if (write && !(k->latch & L_BUS_FAULT)) { /* a latched fault silences every write */
        k->mode_accel = accel;
        write_goals(k, k->goal, k->torque_mask, accel, exempt);
    }
    for (j = 0; j < N; j++) {
        if (k->torque_mask & (1u << j)) k->held[j] = k->goal[j];
        else k->held[j] = k->goal[j] = k->pos[j]; /* a limp joint holds nothing: report its reading */
    }
    bp_exec_note(&k->exec, k->goal, k->board_us);
}

#if BP_VARIANT == BP_VARIANT_BENCH
static void publish_currents(bp_kernel_t *k)
{
    bp_msg_t *m = &k->msg;
    bp_diag_currents_t *c = &m->u.diag_currents;
    size_t j;
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_DIAG_CURRENTS;
    c->board_us = (uint64_t)k->board_us;
    c->cycle = k->cycle;
    /* k->current is older where this cycle read nobody (no 12 V, or the probe took its time) */
    for (j = 0; j < N; j++) c->current[j] = (int16_t)(k->missed & (1u << j) ? BP_CURRENT_UNREAD : k->current[j]);
    bp_board_send(k->board, m);
}
#endif

static void publish(bp_kernel_t *k, int64_t start)
{
    bp_msg_t *m = &k->msg;
    bp_state_t *s = &m->u.state;
    bp_ring_snapshot_t snap;
    size_t j;
    uint8_t flags = 0, probe_ok;
    /* a HELLO since the cycle's last look has not had its heartbeat yet */
    int link_ok = k->session == bp_board_bus_session(k->board) && bp_watch_link_fresh(&k->watch, k->board_us);
    int64_t end;
    probe_ok = probe_code(k) == BP_PROBE_OK;
    if (k->latch & L_BUS_FAULT) flags |= 1u << BP_STATE_FLAGS_BIT_BUS_FAULT;
    if (moving_state(k->state)) flags |= 1u << BP_STATE_FLAGS_BIT_EXECUTING;
    if (k->armed) flags |= 1u << BP_STATE_FLAGS_BIT_DETECTOR_ARMED;
    if (link_ok) flags |= 1u << BP_STATE_FLAGS_BIT_LINK_OK;
    if (probe_ok) flags |= 1u << BP_STATE_FLAGS_BIT_PROBE_OK;
    if (k->key_down) flags |= 1u << BP_STATE_FLAGS_BIT_STOP_KEY_DOWN;
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_STATE;
    s->board_us = (uint64_t)k->board_us;
    s->cycle = k->cycle;
    s->kernel_state = k->state;
    s->mode = mode_of(k->state);
    s->torque_mask = under_power(k);
    s->latch_mask = k->latch;
    s->stops = k->stops;
    s->flags = flags;
    s->missed_mask = k->missed;
    s->last_cmd_id = k->last_cmd_id;
    s->queue_free = bp_exec_free(&k->exec);
    s->horizon_us = bp_exec_horizon_us(&k->exec, k->board_us);
    for (j = 0; j < N; j++) {
        s->pos[j] = (int16_t)k->pos[j];
        s->vel[j] = (int16_t)k->vel[j];
        s->load[j] = (int16_t)k->load[j];
        s->goal[j] = (int16_t)k->goal[j];
        s->status[j] = k->status[j];
    }
    bp_board_send(k->board, m);
#if BP_VARIANT == BP_VARIANT_BENCH
    publish_currents(k);
#endif
    if (k->cycle % BP_HEALTH_EVERY == 0u) {
        uint32_t rx_bad = atomic_load_explicit(&k->board->rx_bad, memory_order_relaxed);
        bp_health_message(&k->health, k->cycle, rx_bad, k->board_us, m);
        bp_board_send(k->board, m);
    }
    memset(&snap, 0, sizeof snap);
    snap.board_us = k->board_us;
    for (j = 0; j < N; j++) {
        snap.pos[j] = (int16_t)k->pos[j];
        snap.goal[j] = (int16_t)k->goal[j];
    }
    snap.latch_mask = k->latch;
    snap.kernel_state = k->state;
    snap.mode = mode_of(k->state);
    snap.torque_mask = under_power(k);
    bp_ring_append(&k->board->ring, &snap);
    if (k->clear_bus_fault) { /* after the STATE of the full read (the driver's order) */
        k->clear_bus_fault = 0;
        k->latch = (uint16_t)(k->latch & ~L_BUS_FAULT);
        event(k, BP_CODE_BUS_OK, 0, 0, 0, 0, 0, 0);
    }
    end = now_us(k);
    bp_health_count(&k->health, k->cycle_missed, k->cycle_corrupt, end - start, end - start > BP_TICK_US);
}

/* The idle torque-off's reference moved (a HEARTBEAT, an ENERGISE, a start that begins at zero): its moment is kept
 * for a restart. */
static void keep_reference(bp_kernel_t *k)
{
    int64_t reference = bp_watch_reference(&k->watch);
    if (reference == k->idle_reference) return;
    bp_idle_keep(k->hal->idle_keep, k->hal->rtc_ticks(k->hal->ctx));
    k->idle_reference = reference;
}

/* The cycle's end: the summary, the idle torque-off's reference, and the SETPOINTs refused since the last event, at
 * most once a second. */
static void end_cycle(bp_kernel_t *k)
{
    const bp_down_t *d = &k->down[k->down_pos.front];
    uint32_t refused = d->refused - k->refused_told;
    publish_summary(k);
    keep_reference(k);
    if (refused == 0u || (k->sp_event_us >= 0 && k->board_us - k->sp_event_us < BP_SETPOINT_REFUSED_EVENT_US)) return;
    k->refused_told = d->refused;
    k->sp_event_us = k->board_us;
    event(k, BP_CODE_SETPOINT_REFUSED, 0, d->refused_mask, d->refused_rule, (int32_t)refused, d->refused_code, 0);
}

/* The boot is the first "last heartbeat": the first tick, where the boot probe began. Unless the one before the
 * restart is known: then the idle time goes on from there. */
static void begin_watch(bp_kernel_t *k)
{
    int64_t idle = bp_idle_since(k->hal->idle_keep, k->hal->rtc_ticks(k->hal->ctx), k->board->info.rtc_tick_q19);
    bp_watch_init(&k->watch, idle >= 0 ? now_us(k) - idle : k->board->probed_at_us);
    k->idle_reference = idle >= 0 ? bp_watch_reference(&k->watch) : INT64_MIN;
}

static void cycle(void *ctx)
{
    bp_kernel_t *k = ctx;
    int64_t start = now_us(k);
    uint8_t bus_fault_at_start;
    if (!k->initialised) {
        /* the first tick ran the board's boot probe: take its verdict */
        k->initialised = 1;
        adopt(k, start);
        begin_watch(k);
        k->board_us = start;
        end_cycle(k);
        return;
    }
    k->cycle++;
    take_down(k);
    bus_fault_at_start = (k->latch & L_BUS_FAULT) != 0u;
    if (k->state == S_PASSTHROUGH) { /* the bus belongs to the provisioning tool: its packets and nothing else */
        k->board_us = start;
        apply_commands(k, bus_fault_at_start);
        end_cycle(k);
        return;
    }
    if ((k->look && k->state == S_LIMP) ||
        ((k->state == S_BUS_SILENT || k->state == S_PROVISION_FAULT) && start - k->probed_at_us >= BP_PROBE_RETRY_US)) {
        probe_again(k, start); /* a limp arm that was out of the board's hands; and every second while not ok: a fault that heals moves on */
        /* the probe took this tick's bus time: the STATE, a reading of nobody, and the rest next cycle */
        k->board_us = now_us(k);
        k->missed = ALL;
        memcpy(k->goal, k->held, sizeof k->held);
        publish(k, start);
        end_cycle(k);
        return;
    }
    if (k->state != S_BUS_SILENT) {
        uint8_t index;
        int32_t torque, value[BP_HEALTH_WARN_KINDS];
        uint8_t warn;
        read_arm(k);
        k->board_us = now_us(k);
        torque = bp_health_round(&k->health, k->hal, k->cycle, &index);
        brown_out(k, index, torque);
        warn = bp_health_warnings(&k->health, index, k->board_us, value);
        if (warn & 1u) event(k, BP_CODE_HEALTH_WARN, 0, (uint8_t)(1u << index), BP_HEALTH_WARN_KIND_TEMPERATURE, value[0], 0, 0);
        if (warn & 2u) event(k, BP_CODE_HEALTH_WARN, 0, (uint8_t)(1u << index), BP_HEALTH_WARN_KIND_CURRENT, value[1], 0, 0);
        if (warn & 4u) event(k, BP_CODE_HEALTH_WARN, 0, (uint8_t)(1u << index), BP_HEALTH_WARN_KIND_VOLTAGE, value[2], 0, 0);
        {
            size_t j;
            for (j = 0; j < N; j++)
                if (!(k->missed & (1u << j)) && bp_health_status_event(&k->health, (uint8_t)j, k->status[j], k->board_us))
                    event(k, BP_CODE_STATUS_BITS, 0, (uint8_t)(1u << j), k->status[j], 0, 0, 0);
        }
    } else {
        k->missed = ALL;
        k->board_us = now_us(k);
    }
    stop_key(k);
    if (operational(k->state)) read_fail(k);
    watchdogs(k);
    collision(k);
    apply_commands(k, bus_fault_at_start);
    take_down(k); /* the frame of this cycle's goal: the newest there is */
    compute_goal(k);
    publish(k, start);
    end_cycle(k);
}

/* ── setup and views ─────────────────────────────────────────────────────── */
void bp_kernel_attach(bp_kernel_t *k, bp_board_t *b, const bp_kernel_io_t *io)
{
    int32_t zero[N] = {0};
    memset(k, 0, sizeof *k);
    k->board = b;
    k->hal = b->hal;
    if (io) k->io = *io;
    k->state = S_BOOT_PROBING;
    k->stops = b->info.boot_id; /* so no number of another start, or of another board, is ours */
    k->scale_pct = BP_TRACKER_SCALE_PCT_MAX;
    k->mode_accel = BP_WRITE_ACCELERATION;
    k->sp_event_us = -1;
    bp_exec_init(&k->exec, zero);
    bp_read_fail_init(&k->rf);
    bp_health_init(&k->health);
    bp_watch_init(&k->watch, 0);
    bp_latest_init(&k->down_pos);
    bp_dfu_init(&k->dfu, b);
    bp_pass_init(&k->pass, &k->dfu);
    k->inbox.mode = BP_MODE_HOLD;
    k->gen.mode = BP_MODE_HOLD;
    k->hooks.ctx = k;
    k->hooks.command = on_command;
    k->hooks.answered = on_answered;
    k->hooks.waiting = on_waiting;
    k->hooks.heartbeat = on_heartbeat;
    k->hooks.session = on_session;
    k->hooks.poll = on_poll;
    k->hooks.status = on_status;
    k->hooks.holds = on_holds;
    k->hooks.boot_events = on_boot_events;
    k->hooks.cycle = cycle;
    k->hooks.diag_allowed = on_diag_allowed;
    bp_board_set_hooks(b, &k->hooks);
}

void bp_kernel_view(bp_kernel_t *k, bp_kernel_view_t *v)
{
    memset(v, 0, sizeof *v);
    v->initialised = k->initialised;
    v->state = k->state;
    v->mode = mode_of(k->state);
    v->torque_mask = k->torque_mask;
    v->torque_read_mask = k->torque_read_mask;
    v->key_down = k->key_down;
    v->latch = k->latch;
    v->stops = k->stops;
    memcpy(v->goal, k->goal, sizeof v->goal);
    v->cycle = k->cycle;
    v->bus_progress = k->hal->progress ? atomic_load(k->hal->progress) : 0u; /* busio's counter (FW-3) */
    v->flash_epoch = k->board->flash.epoch;
    v->queued = k->waiting;
}
