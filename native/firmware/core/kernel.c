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
 * defines BP_MUTANT does not compile. Here 185–189 and 191 (test_native_collision.py::PathEnd and Detector). */
#if defined(BP_MUTANT) && !defined(BP_HOST_BUILD)
#error "BP_MUTANT is for the host mutant tests only"
#endif
#if defined(BP_MUTANT)
#define BP_MUTANT_IS(n) (BP_MUTANT == (n))
#else
#define BP_MUTANT_IS(n) 0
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

static void lock(bp_kernel_t *k) { k->hal->lock(k->hal->ctx); }
static void unlock(bp_kernel_t *k) { k->hal->unlock(k->hal->ctx); }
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

/* The ACK of an applied (or refused) command, and its result kept for a duplicate. */
static void answer(bp_kernel_t *k, uint32_t cmd_id, uint16_t result, uint16_t detail)
{
    size_t i;
    lock(k);
    for (i = 0; i < BP_KCMD_MEMORY; i++) {
        if (k->mem[i].state == 1u && k->mem[i].cmd_id == cmd_id) {
            k->mem[i].state = 2;
            k->mem[i].result = result;
            k->mem[i].detail = detail;
            break;
        }
    }
    unlock(k);
    k->last_cmd_id = cmd_id;
    bp_board_ack(k->board, &k->msg, cmd_id, result, detail);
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

/* Torque off the joints in mask from the prebuilt payload, read back in the same cycle, repeated
 * once for a joint still on (FX-C7). Returns the joints that still read on; *unknown (when not NULL) gets
 * the joints whose last read-back went unanswered: neither on nor proven off. */
static uint8_t torque_off(bp_kernel_t *k, uint8_t mask, uint8_t *unknown)
{
    uint8_t ids[N], still, unread, unread_again = 0;
    size_t n;
    if (unknown) *unknown = 0;
    ids_of(mask, ids, &n);
    if (n == 0) return 0;
    bp_bus_sync_write(k->hal, BP_REG_TORQUE_ENABLE, 1, ids, k_zeros, n);
    still = read_torque(k, mask, &unread);
    if (still) {
        ids_of(still, ids, &n);
        bp_bus_sync_write(k->hal, BP_REG_TORQUE_ENABLE, 1, ids, k_zeros, n);
        still = read_torque(k, still, &unread_again);
    }
    if (unknown) *unknown = (uint8_t)(unread | unread_again);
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
/* The state a torque mask leaves: no torque → LIMP, some → MIXED_TORQUE (a fault state keeps its name;
 * a full mask keeps the state it has). */
static void settle_state(bp_kernel_t *k)
{
    if (k->state == S_BUS_SILENT || k->state == S_PROVISION_FAULT || k->state == S_BOOT_PROBING) return;
    if ((k->torque_mask & ALL) == ALL) return;
    lock(k);
    bp_gen_leave(&k->gen, &k->inbox); /* no frame is taken in LIMP or MIXED_TORQUE */
    unlock(k);
    k->state = (k->torque_mask & ALL) == 0u ? S_LIMP : S_MIXED;
}

/* Leave TELEOP or SETPOINT (and a motion) for HOLD with a hold: COMMANDED keeps the goal, MEASURED
 * takes the reading (written once, exempt from the command clamp). */
static void hold(bp_kernel_t *k, int kind)
{
    size_t j;
    if (mode_state(k->state)) {
        lock(k);
        bp_gen_leave(&k->gen, &k->inbox);
        unlock(k);
    }
    bp_exec_clear(&k->exec);
    if (kind == HOLD_MEASURED) {
        /* A servo that did not answer this cycle keeps its commanded goal (HOLD_COMMANDED for that
         * joint): its pos is its last good reading, up to a second old, and never a goal (FW-6). */
        for (j = 0; j < N; j++)
            if (k->torque_mask & (1u << j)) k->held[j] = (k->missed & (1u << j)) ? k->goal[j] : k->pos[j];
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
    k->latch = (uint16_t)(k->latch | bit);
    if (mode_state(k->state)) hold(k, kind);
}

/* The collision stop is disarmed for its settle window after ENERGISE, a mode entry and a CLEAR_LATCH that
 * clears a latch (§7.4). */
static void settle(bp_kernel_t *k)
{
    k->settle_until_us = k->board_us + BP_COLLISION_SETTLE_US;
}

/* ── boot: the probe's verdict ───────────────────────────────────────────── */
static void adopt(bp_kernel_t *k, int64_t t)
{
    bp_probe_result_t p;
    size_t j;
    lock(k);
    p = k->board->probe;
    unlock(k);
    k->state = p.kernel_state;
    k->torque_mask = (uint8_t)(p.torque_mask & ALL);
    k->torque_read_mask = k->torque_mask;
    for (j = 0; j < N; j++) {
        int32_t present = p.servos[j].v[BP_FP_SLOT_PRESENT];
        k->pos[j] = present >= 0 ? bp_fbus_decode_sm((uint16_t)present, BP_SIGN_BIT_POSITION) : 0;
        k->held[j] = k->pos[j];
        if ((k->torque_mask & (1u << j)) && p.goal[j] >= 0) {
            /* the servo clamps its goal into its window; a seed written just before the reset may
             * lie outside it (FX-C3a) */
            int32_t g = bp_fbus_decode_sm((uint16_t)p.goal[j], BP_SIGN_BIT_POSITION);
            k->held[j] = g < k_win_lo[j] ? k_win_lo[j] : (g > k_win_hi[j] ? k_win_hi[j] : g);
        }
        k->goal[j] = k->held[j];
    }
    if (k->torque_mask) k->latch = (uint16_t)(k->latch | L_RESTART_HOLD); /* FX-C3b */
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
    case BP_TYPE_PROV_CHALLENGE: return m->u.prov_challenge.cmd_id;
    case BP_TYPE_PROV_UNLOCK: return m->u.prov_unlock.cmd_id;
    default: return 0;
    }
}

_Static_assert(BP_KCMD_MEMORY > BP_KCMD_QUEUE, "the duplicate memory must outlast a full queue (FW-1)");

/* A slot for a new command id (lock held): a free one, else the oldest answered one. A queued slot
 * is never taken: at most q_count (< BP_KCMD_QUEUE < BP_KCMD_MEMORY) slots are queued. */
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

static int on_command(void *ctx, const bp_msg_t *m, int64_t rx_us)
{
    bp_kernel_t *k = ctx;
    uint32_t cmd_id;
    size_t i;
    int dup = -1, busy = 0;
    uint16_t result = 0, detail = 0;
    bp_kmem_t *slot;
    if (m->type == BP_TYPE_SETPOINT) {
        uint8_t mask = 0, verdict;
        lock(k);
        verdict = bp_gen_offer(&k->inbox, &m->u.setpoint, rx_us, &mask);
        if (verdict == BP_SP_ACCEPT) {
            k->last_setpoint_us = rx_us;
            if (rx_us > k->watch.stream_ref_us) k->watch.stream_ref_us = rx_us;
        } else {
            k->sp_refused++;
            k->sp_rule = verdict;
            k->sp_mask = mask;
            k->sp_code = (uint16_t)(verdict == BP_SETPOINT_RULE_OUTSIDE_MODE
                                        ? ((k->pub_latch & L_DEFINED) ? BP_CODE_LATCHED : BP_CODE_BAD_MODE)
                                        : 0u);
        }
        unlock(k);
        return 1;
    }
    cmd_id = cmd_id_of(m);
    lock(k);
    for (i = 0; i < BP_KCMD_MEMORY; i++) {
        if (k->mem[i].state != 0u && k->mem[i].cmd_id == cmd_id) {
            dup = (int)k->mem[i].state;
            result = k->mem[i].result;
            detail = k->mem[i].detail;
            break;
        }
    }
    if (dup < 0 && k->q_count < BP_KCMD_QUEUE && (slot = mem_slot(k)) != NULL) {
        bp_kcmd_t *c = &k->queue[(k->q_head + k->q_count) % BP_KCMD_QUEUE];
        slot->cmd_id = cmd_id;
        slot->stamp = k->mem_stamp++;
        slot->state = 1;
        c->msg = *m;
        c->rx_us = rx_us;
        c->session = k->session;
        k->q_count++;
    } else if (dup < 0) {
        busy = 1; /* refused, not remembered: the host may send the same id again later (FW-1) */
    }
    unlock(k);
    if (dup == 2) bp_board_ack(k->board, &k->link_msg, cmd_id, result, detail); /* answered: never re-applied */
    if (busy) bp_board_ack(k->board, &k->link_msg, cmd_id, BP_CODE_BUSY, 0);
    return 1; /* a duplicate still queued gets its one ACK when it is applied */
}

static void on_heartbeat(void *ctx, int64_t rx_us)
{
    bp_kernel_t *k = ctx;
    lock(k);
    bp_watch_heartbeat(&k->watch, rx_us);
    unlock(k);
}

static void on_session(void *ctx, uint8_t active)
{
    bp_kernel_t *k = ctx; /* lock held */
    (void)active;
    k->session++;
    memset(k->mem, 0, sizeof k->mem); /* command ids belong to their session */
    k->mem_stamp = 0;
    bp_watch_session(&k->watch);
}

static void on_status(void *ctx, uint8_t *kernel_state, uint8_t *torque_mask)
{
    bp_kernel_t *k = ctx; /* lock held */
    if (!k->pub_ready) return;
    *kernel_state = k->pub_state;
    *torque_mask = k->pub_mask;
}

static void on_boot_events(void *ctx)
{
    bp_kernel_t *k = ctx; /* lock held: the first EVENT boot of this boot has just gone out */
    if (!k->pub_latch_restart) return;
    memset(&k->link_msg, 0, sizeof k->link_msg);
    k->link_msg.type = BP_TYPE_EVENT;
    k->link_msg.u.event.board_us = (uint64_t)now_us(k);
    k->link_msg.u.event.code = BP_CODE_RESTART_HOLD;
    k->link_msg.u.event.joint_mask = k->pub_mask;
    bp_board_send_locked(k->board, &k->link_msg);
}

static int on_diag_allowed(void *ctx)
{
    bp_kernel_t *k = ctx; /* lock held */
    if (!k->pub_ready || k->pub_mask != 0u || k->q_count != 0u) return 0;
    return k->pub_state == S_LIMP || k->pub_state == S_BUS_SILENT || k->pub_state == S_PROVISION_FAULT;
}

/* ── the commands (bus task) ─────────────────────────────────────────────── */
/* TRAJ and MODE TELEOP/SETPOINT in a state that may move (footnote ¹ of §5.1). */
static uint16_t motion_refusal(bp_kernel_t *k)
{
    int fresh;
    if ((k->torque_mask & ALL) != ALL) return BP_CODE_TORQUE_OFF;
    if (k->latch & L_BUS_FAULT) return BP_CODE_BUS_FAULT;
    if (k->latch & L_COLLISION) return BP_CODE_COLLISION_LATCHED;
    if (k->latch & L_DEFINED) return BP_CODE_LATCHED;
    lock(k);
    fresh = bp_watch_link_fresh(&k->watch, k->board_us);
    unlock(k);
    return fresh ? BP_RESULT_OK : BP_CODE_LINK_STALE;
}

static uint16_t probe_code(bp_kernel_t *k)
{
    uint16_t c;
    lock(k);
    c = k->board->probe.probe_code;
    unlock(k);
    return c;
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
        uint8_t still = torque_off(k, ALL, NULL); /* nothing between the verdict and this write */
        k->torque_mask = 0;               /* G15: belief off, even if the drop failed */
        k->torque_read_mask = still;
        if (still) event(k, BP_CODE_TORQUE_OFF_FAILED, 0, still, still, 0, 0, 0);
        bp_exec_clear(&k->exec);
        k->state = (k->state == S_PROVISION_FAULT || k->state == S_BUS_SILENT) ? k->state : S_LIMP;
        *detail = wrong ? wrong : (uint8_t)(ALL & ~known);
        return wrong ? BP_CODE_WRONGWAY : BP_CODE_READ_AFTER_ENERGISE;
    }
    /* (8) */
    k->torque_mask = (uint8_t)(ALL & ~lost);
    k->torque_read_mask = k->torque_mask;
    for (j = 0; j < N; j++) {
        k->held[j] = effective[j];
        k->goal[j] = effective[j];
    }
    k->one_shot = 0;
    k->mode_accel = BP_WRITE_ACCELERATION;
    k->latch = (uint16_t)(k->latch & ~(L_RUNAWAY | L_SERVO_TORQUE_LOST | L_IDLE_TORQUE_OFF));
    k->state = S_HOLD;
#if !BP_MUTANT_IS(189)
    settle(k);
#endif
    lock(k);
    bp_watch_energised(&k->watch, k->board_us); /* the idle torque-off counts from here (R5, D1) */
    unlock(k);
    if (lost) {
        /* a servo that reads 0 after the enable: a brown-out, never a re-write (§5.3); the rest hold */
        k->latch = (uint16_t)(k->latch | L_SERVO_TORQUE_LOST);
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
    uint8_t mask = (uint8_t)(c->mask & ALL), still;
    if (mask == 0u) return BP_RESULT_OK;
    bp_exec_clear(&k->exec);
    if (mode_state(k->state) || moving_state(k->state)) hold(k, HOLD_COMMANDED);
    still = torque_off(k, mask, NULL);
    /* the belief follows the reading */
    k->torque_mask = (uint8_t)((k->torque_mask & ~mask) | still);
    k->torque_read_mask = (uint8_t)((k->torque_read_mask & ~mask) | still);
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
    lock(k);
    bp_gen_enter(&k->gen, &k->inbox, c->mode, k->held, k->scale_pct);
    k->watch.stream_ref_us = k->board_us; /* TELEOP's stream clock starts at the entry */
    unlock(k);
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

static uint16_t tighten_ms(bp_kernel_t *k, int64_t *slot, int32_t value, int32_t lo, int32_t hi)
{
    int64_t us;
    if (value < lo || value > hi) return BP_CODE_OUT_OF_WINDOW;
    us = (int64_t)value * 1000;
    lock(k);
    if (us > *slot) {
        unlock(k);
        return BP_CODE_CONFIG_LOOSEN;
    }
    *slot = us;
    unlock(k);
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
        return tighten_ms(k, &k->watch.t_link_us, c->value, BP_LINK_TIMEOUT_MS_MIN, BP_LINK_TIMEOUT_MS_MAX);
    case BP_CONFIG_KEY_TELEOP_TIMEOUT_MS:
        return tighten_ms(k, &k->watch.t_stream_us, c->value, BP_TELEOP_TIMEOUT_MS_MIN, BP_TELEOP_TIMEOUT_MS_MAX);
    case BP_CONFIG_KEY_TRACKER_SCALE_PCT:
        if (c->value < BP_TRACKER_SCALE_PCT_MIN || c->value > BP_TRACKER_SCALE_PCT_MAX) return BP_CODE_OUT_OF_WINDOW;
        if (c->value > k->scale_pct) return BP_CODE_CONFIG_LOOSEN;
        k->scale_pct = (uint8_t)c->value; /* from the next MODE entry on, never inside a mode */
        return BP_RESULT_OK;
    default:
        return BP_CODE_OUT_OF_WINDOW;
    }
}

/* DFU_BEGIN and PROV_*: the state refusals of §5.1's table; the update path and the passthrough are
 * B10's, so an accepted one is not_in_variant in this build. */
static uint16_t cmd_dfu_begin(bp_kernel_t *k)
{
    switch (k->state) {
    case S_BUS_SILENT:
    case S_LIMP:
        return BP_CODE_NOT_IN_VARIANT;
    case S_PROVISION_FAULT:
    case S_MIXED:
        return k->torque_mask ? BP_CODE_DFU_STATE : BP_CODE_NOT_IN_VARIANT;
    default:
        return BP_CODE_DFU_STATE; /* BOOT_PROBING, HOLD (torque off first), MOVING … UPDATE */
    }
}

static uint16_t cmd_prov(bp_kernel_t *k)
{
    switch (k->state) {
    case S_HOLD: return BP_CODE_NOT_LIMP;
    case S_LIMP:
    case S_PROVISION_FAULT: return k->torque_mask ? BP_CODE_NOT_LIMP : BP_CODE_NOT_IN_VARIANT;
    case S_PASSTHROUGH: return BP_CODE_NOT_IN_VARIANT;
    default: return BP_CODE_BAD_MODE;
    }
}

static void apply(bp_kernel_t *k, const bp_kcmd_t *c, uint8_t bus_fault_at_start)
{
    const bp_msg_t *m = &c->msg;
    uint16_t result = BP_RESULT_OK, detail = 0;
    switch (m->type) {
    case BP_TYPE_ENERGISE: result = cmd_energise(k, &detail, bus_fault_at_start); break;
    case BP_TYPE_TORQUE_OFF: result = cmd_torque_off(k, &m->u.torque_off, &detail); break;
    case BP_TYPE_TRAJ: result = cmd_traj(k, &m->u.traj, &detail); break;
    case BP_TYPE_MODE: result = cmd_mode(k, &m->u.mode, &detail); break;
    case BP_TYPE_STOP: result = cmd_stop(k, &m->u.stop); break;
    case BP_TYPE_CLEAR_LATCH: result = cmd_clear_latch(k, &m->u.clear_latch); break;
    case BP_TYPE_CONFIG: result = cmd_config(k, &m->u.config); break;
    case BP_TYPE_DFU_BEGIN: result = cmd_dfu_begin(k); break;
    case BP_TYPE_PROV_CHALLENGE:
    case BP_TYPE_PROV_UNLOCK: result = cmd_prov(k); break;
    default: result = BP_CODE_NOT_IN_VARIANT; break;
    }
    answer(k, cmd_id_of(m), result, detail);
}

static void apply_commands(bp_kernel_t *k, uint8_t bus_fault_at_start)
{
    for (;;) {
        bp_kcmd_t c;
        uint32_t session;
        lock(k);
        if (k->q_count == 0u) {
            unlock(k);
            return;
        }
        c = k->queue[k->q_head];
        k->q_head = (uint8_t)((k->q_head + 1u) % BP_KCMD_QUEUE);
        k->q_count--;
        session = k->session;
        unlock(k);
        if (c.session != session) continue; /* a command never crosses a session (FX-C14) */
        apply(k, &c, bus_fault_at_start);
    }
}

/* ── the cycle (bus task) ────────────────────────────────────────────────── */
static void read_arm(bp_kernel_t *k)
{
    bp_bus_reply_t r[N];
    size_t j;
    k->missed = 0;
    k->cycle_missed = k->cycle_corrupt = 0;
    bp_bus_sync_read(k->hal, BP_REG_PRESENT_POSITION, 6, k_ids, N, r);
    for (j = 0; j < N; j++) {
        bp_bus_reply_t one;
        const bp_bus_reply_t *got = &r[j];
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
    if (k->state == S_PASSTHROUGH || k->state == S_UPDATE) return; /* every servo is off there */
    k->latch = (uint16_t)(k->latch | L_STOP_KEY);
    if (moving_state(k->state)) path_decel(k);
    else if (mode_state(k->state)) hold(k, HOLD_COMMANDED); /* no TELEOP_LOST / SETPOINT_LOST on top */
    event(k, BP_CODE_STOP_KEY, 0, 0, 0, 0, 0, 0);
}

static void brown_out(bp_kernel_t *k, uint8_t index, int32_t torque)
{
    uint8_t bit = (uint8_t)(1u << index);
    if (torque < 0) return;
    if (torque == 0) {
        k->torque_read_mask = (uint8_t)(k->torque_read_mask & ~bit);
        if (k->torque_mask & bit) {
            /* believed on, reads 0: a brown-out (no automatic re-energise) */
            k->torque_mask = (uint8_t)(k->torque_mask & ~bit);
            latch_set(k, L_SERVO_TORQUE_LOST, HOLD_COMMANDED);
            if (moving_state(k->state)) hold(k, HOLD_COMMANDED);
            settle_state(k);
            event(k, BP_CODE_SERVO_TORQUE_LOST, 0, bit, 0, 0, 0, 0);
        }
        return;
    }
    if (!(k->torque_mask & bit) && !(k->torque_read_mask & bit))
        event(k, BP_CODE_SERVO_TORQUE_UNEXPECTED, 0, bit, torque, 0, 0, 0);
    k->torque_read_mask = (uint8_t)(k->torque_read_mask | bit);
}

static void watchdogs(bp_kernel_t *k)
{
    int link, stream, idle, retry;
    uint8_t torqued = (uint8_t)(k->torque_mask | k->torque_read_mask), failed;
    lock(k);
    link = bp_watch_link_expired(&k->watch, k->board_us);
    stream = bp_watch_stream_expired(&k->watch, k->board_us);
    idle = bp_watch_idle_due(&k->watch, k->board_us);
    k->watch.idle_failed = (uint8_t)(k->watch.idle_failed & torqued); /* off since, or re-read: counts again */
    failed = k->watch.idle_failed;
    retry = bp_watch_idle_retry_due(&k->watch, k->board_us);
    unlock(k);
    if (link && moving_state(k->state) && !(k->latch & L_LINK_LOST)) {
        k->latch = (uint16_t)(k->latch | L_LINK_LOST);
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
        settle_state(k);
        k->latch = (uint16_t)(k->latch | L_IDLE_TORQUE_OFF);
        lock(k);
        k->watch.idle_failed = still;
        k->watch.idle_retry_us = k->board_us;
        unlock(k);
        event(k, BP_CODE_IDLE_TORQUE_OFF, 0, before, before, 0, 0, 0);
        if (still) event(k, BP_CODE_TORQUE_OFF_FAILED, 0, still, still, 0, 0, 0);
    } else if (retry && k->state != S_PASSTHROUGH && k->state != S_UPDATE) {
        /* Q1: only the servos that refused, the write, its read-back and its one repeat (§5.3); no new
         * idle event or latch, and torque_off_failed only when the set of refusing servos changes. */
        uint8_t unknown, still = torque_off(k, failed, &unknown);
        still = (uint8_t)(still | unknown);
        k->torque_read_mask = (uint8_t)((k->torque_read_mask & ~failed) | still);
        lock(k);
        k->watch.idle_failed = still;
        k->watch.idle_retry_us = k->board_us;
        unlock(k);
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
 * — TELEOP always, SETPOINT and PROGRAM (MOVING/STOPPING) when compiled in or added by CONFIG key 1 — once the
 * settle window has passed, and in the tail of each of them (owner decision 2026-12-14, TELEOP's by the
 * coordinator's): in HOLD after it, until every torqued arm joint has read |vel| within the gate for
 * BP_COLLISION_TAIL_REST_US, at most BP_COLLISION_TAIL_MAX_US after the last cycle judged there. A trip freezes
 * the source (the path dropped, TELEOP or SETPOINT left: mode HOLD, no second latch, FX-C6), relaxes in place
 * (goal := the reading of every torqued joint, written once, exempt from the command clamp: HOLD_MEASURED),
 * latches COLLISION and raises collision: joint_mask = the tripped joints, data = the residuals of joints 1–5 as
 * signed 16-bit halves (r1 | r2 << 16, r3 | r4 << 16, r5) and the joints the overload bit tripped. The reading is
 * held again at +0.35 s and +0.70 s while COLLISION stays latched (nothing moves then: TRAJ and MODE are refused;
 * CLEAR_LATCH ends the re-captures, a torque-off leaves nothing to write). */
static void collision(bp_kernel_t *k)
{
    const uint8_t scope = (uint8_t)(BP_COLLISION_SCOPE_COMPILED_ADD | k->collision_scope);
    const int scoped = bp_collision_in_scope(k->state, scope);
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
    k->latch = (uint16_t)(k->latch | L_COLLISION);
    hold(k, HOLD_MEASURED);
    k->armed = k->tail = 0;
    k->relax_left = BP_COLLISION_RELAX_SENDS - 1;
    k->relax_at_us = k->board_us + BP_COLLISION_RELAX_EVERY_US; /* HOLD from here: the next cycle resets the counts */
    for (j = 0; j < BP_COLLISION_N; j++) r[j] = bp_collision_residual_word(out.residual[j]);
    event(k, BP_CODE_COLLISION, 0, out.trip, pack16(r[0], r[1]), pack16(r[2], r[3]), pack16(r[4], 0), out.overload);
}

static void read_fail(bp_kernel_t *k)
{
    uint8_t v = bp_read_fail_update(&k->rf, k->board_us, k->missed, (k->latch & L_BUS_FAULT) != 0u);
    if (v == BP_RF_LATCH) {
        k->latch = (uint16_t)(k->latch | L_BUS_FAULT);
        if (mode_state(k->state)) hold(k, HOLD_COMMANDED);
        else if (moving_state(k->state)) hold(k, HOLD_COMMANDED); /* queue cleared, writes silenced */
        event(k, BP_CODE_BUS_FAULT_LATCHED, 0, k->missed, 0, 0, 0, 0);
    } else if (v == BP_RF_CLEAR) {
        k->clear_bus_fault = 1;
    }
}

static void compute_goal(bp_kernel_t *k)
{
    uint8_t write = 0, exempt = 0, accel = k->mode_accel;
    size_t j;
    int32_t g[N];
    k->wrote = 0;
    if (moving_state(k->state)) {
        uint8_t f = bp_exec_cycle(&k->exec, k->board_us, g);
        memcpy(k->goal, g, sizeof g);
        write = 1;
        accel = BP_ACCELERATION_MOVING;
        if (f & BP_EXEC_DONE) {
            k->state = S_HOLD;
            event(k, BP_CODE_TRAJ_DONE, 0, 0, 0, 0, 0, 0);
        }
        if (f & BP_EXEC_STOP_DONE) {
            k->state = S_HOLD;
            event(k, BP_CODE_STOP_DONE, 0, 0, 0, 0, 0, 0);
        }
    } else if (mode_state(k->state)) {
        bp_gen_inbox_t in;
        lock(k);
        in = k->inbox;
        unlock(k);
        bp_gen_cycle(&k->gen, &in, k->board_us, g);
        memcpy(k->goal, g, sizeof g);
        write = 1;
        exempt = !in.has_frame; /* until the first frame: exactly the held goal (entering moves nothing) */
        accel = k->state == S_TELEOP ? BP_ACCELERATION_TELEOP : BP_ACCELERATION_SETPOINT;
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

static void publish(bp_kernel_t *k, int64_t start)
{
    bp_msg_t *m = &k->msg;
    bp_state_t *s = &m->u.state;
    bp_ring_snapshot_t snap;
    size_t j;
    uint8_t flags = 0, probe_ok;
    int link_ok;
    int64_t end;
    lock(k);
    link_ok = bp_watch_link_fresh(&k->watch, k->board_us);
    probe_ok = k->board->probe.probe_code == BP_PROBE_OK;
    unlock(k);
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
    s->torque_mask = k->torque_mask;
    s->latch_mask = k->latch;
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
    if (k->cycle % BP_HEALTH_EVERY == 0u) {
        uint32_t rx_bad = k->board->rx.bad_frames + k->board->rx_rejects;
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
    snap.torque_mask = k->torque_mask;
    lock(k);
    bp_ring_append(&k->board->ring, &snap);
    unlock(k);
    if (k->clear_bus_fault) { /* after the STATE of the full read (the driver's order) */
        k->clear_bus_fault = 0;
        k->latch = (uint16_t)(k->latch & ~L_BUS_FAULT);
        event(k, BP_CODE_BUS_OK, 0, 0, 0, 0, 0, 0);
    }
    end = now_us(k);
    bp_health_count(&k->health, k->cycle_missed, k->cycle_corrupt, end - start, end - start > BP_TICK_US);
}

static void publish_status(bp_kernel_t *k)
{
    uint32_t refused;
    uint8_t rule, mask;
    uint16_t code;
    lock(k);
    k->pub_ready = 1;
    k->pub_state = k->state;
    k->pub_mask = k->torque_mask;
    k->pub_latch = k->latch;
    refused = k->sp_refused;
    rule = k->sp_rule;
    mask = k->sp_mask;
    code = k->sp_code;
    if (refused && (k->sp_event_us < 0 || k->board_us - k->sp_event_us >= BP_SETPOINT_REFUSED_EVENT_US)) {
        k->sp_refused = 0;
        k->sp_event_us = k->board_us;
    } else {
        refused = 0;
    }
    unlock(k);
    if (refused) event(k, BP_CODE_SETPOINT_REFUSED, 0, mask, rule, (int32_t)refused, code, 0);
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
        lock(k);
        /* the boot is the first "last heartbeat": the first tick, where the boot probe began */
        bp_watch_init(&k->watch, k->board->probed_at_us);
        k->pub_latch_restart = (k->latch & L_RESTART_HOLD) != 0u;
        unlock(k);
        k->board_us = start;
        publish_status(k);
        return;
    }
    k->cycle++;
    bus_fault_at_start = (k->latch & L_BUS_FAULT) != 0u;
    if ((k->state == S_BUS_SILENT || k->state == S_PROVISION_FAULT) && start - k->probed_at_us >= BP_PROBE_RETRY_US) {
        uint8_t was = k->state;
        uint16_t keep = k->latch;
        bp_board_probe(k->board); /* re-probed every second while not ok; a fault that heals moves on */
        k->probed_at_us = start;
        {
            bp_probe_result_t p;
            lock(k);
            p = k->board->probe;
            unlock(k);
            if (p.kernel_state != was || (p.torque_mask & ALL) != k->torque_mask) {
                adopt(k, start);
                k->latch = (uint16_t)(k->latch | keep);
            }
        }
        /* the probe took this tick's bus time: the STATE, and the rest next cycle */
        k->board_us = now_us(k);
        k->missed = k->state == S_BUS_SILENT ? ALL : k->missed;
        memcpy(k->goal, k->held, sizeof k->held);
        publish(k, start);
        publish_status(k);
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
    compute_goal(k);
    publish(k, start);
    publish_status(k);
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
    k->scale_pct = BP_TRACKER_SCALE_PCT_MAX;
    k->mode_accel = BP_WRITE_ACCELERATION;
    k->sp_event_us = -1;
    bp_exec_init(&k->exec, zero);
    bp_read_fail_init(&k->rf);
    bp_health_init(&k->health);
    bp_watch_init(&k->watch, 0);
    k->inbox.mode = BP_MODE_HOLD;
    k->gen.mode = BP_MODE_HOLD;
    k->hooks.ctx = k;
    k->hooks.command = on_command;
    k->hooks.heartbeat = on_heartbeat;
    k->hooks.session = on_session;
    k->hooks.status = on_status;
    k->hooks.boot_events = on_boot_events;
    k->hooks.cycle = cycle;
    k->hooks.diag_allowed = on_diag_allowed;
    bp_board_set_hooks(b, &k->hooks);
}

void bp_kernel_view(bp_kernel_t *k, bp_kernel_view_t *v)
{
    lock(k);
    memset(v, 0, sizeof *v);
    v->initialised = k->initialised;
    v->state = k->state;
    v->mode = mode_of(k->state);
    v->torque_mask = k->torque_mask;
    v->torque_read_mask = k->torque_read_mask;
    v->key_down = k->key_down;
    v->latch = k->latch;
    memcpy(v->goal, k->goal, sizeof v->goal);
    v->cycle = k->cycle;
    v->bus_progress = k->hal->progress ? *k->hal->progress : 0u; /* busio's counter (FW-3) */
    v->flash_epoch = k->flash.epoch;
    v->queued = k->q_count;
    unlock(k);
}

int bp_kernel_flash_request(bp_kernel_t *k)
{
    int now;
    lock(k);
    now = bp_flash_request(&k->flash, k->pub_ready ? k->pub_state : S_BOOT_PROBING, k->pub_mask);
    unlock(k);
    return now;
}

int bp_kernel_flash_poll(bp_kernel_t *k)
{
    int now;
    lock(k);
    now = bp_flash_poll(&k->flash, k->pub_ready ? k->pub_state : S_BOOT_PROBING, k->pub_mask);
    unlock(k);
    return now;
}

void bp_kernel_flash_begin(bp_kernel_t *k)
{
    lock(k);
    bp_flash_begin(&k->flash);
    unlock(k);
}

void bp_kernel_flash_end(bp_kernel_t *k)
{
    lock(k);
    bp_flash_end(&k->flash);
    unlock(k);
}
