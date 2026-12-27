/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The board's bootstrap and diagnostics; see board.h. */
#include "board.h"

#include <string.h>

#include "busio.h"
#include "generated/bp_codes.h"

static const uint8_t k_schema_hash[8] = BP_SCHEMA_HASH_INIT;
static const uint8_t k_arm_spec_hash[8] = BP_ARM_SPEC_HASH_INIT;

_Static_assert((BP_OUT_SLOTS & (BP_OUT_SLOTS - 1u)) == 0u && (BP_REQ_SLOTS & (BP_REQ_SLOTS - 1u)) == 0u,
               "a ring's slots must be a power of two: its positions wrap at 2^32");
_Static_assert(BP_OUT_ANSWERS + BP_OUT_EVENTS + BP_OUT_RING_SPARE < BP_OUT_SLOTS, "no room left for STATE");

static uint32_t features(void)
{
    uint32_t f = 0;
#if defined(BP_TRACKER) && BP_TRACKER
    f |= 1u << BP_FEATURES_BIT_TRACKER;
#endif
#if defined(BP_FEATURE_ONBOARD_TELEOP) && BP_FEATURE_ONBOARD_TELEOP
    f |= 1u << BP_FEATURES_BIT_ONBOARD_TELEOP;
#endif
    return f;
}

/* ── sending (the link task) ─────────────────────────────────────────────── */
/* One message framed and handed to the link whole: 1, or 0 when there is no room now. */
static int transmit(bp_board_t *b, uint8_t type, const uint8_t *payload, size_t len)
{
    size_t flen = 0;
    if (bp_frame_encode(type, b->tx_seq, payload, len, b->tx_frame, sizeof b->tx_frame, &flen) != 0) return 1;
    if (!b->hal->link_write(b->hal->ctx, b->tx_frame, flen)) return 0;
    b->tx_seq++;
    return 1;
}

/* The link task's own message, now or never. */
static void send(bp_board_t *b, const bp_msg_t *m)
{
    size_t len = 0;
    if (bp_msg_encode(m, b->tx_payload, sizeof b->tx_payload, &len) != BP_MSG_OK) return;
    if (!transmit(b, m->type, b->tx_payload, len)) b->tx_seq++; /* lost: the host sees the gap */
}

static void send_ack(bp_board_t *b, bp_msg_t *m, uint32_t cmd_id, uint16_t result, uint16_t detail)
{
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_ACK;
    m->u.ack.cmd_id = cmd_id;
    m->u.ack.result = result;
    m->u.ack.detail = detail;
    send(b, m);
}

static void send_error(bp_board_t *b, bp_msg_t *m, uint16_t code, uint8_t type, uint32_t cmd_id)
{
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_ERROR;
    m->u.error.code = code;
    m->u.error.related_type = type;
    m->u.error.related_cmd_id = cmd_id;
    send(b, m);
}

void bp_board_link_send(bp_board_t *b, const bp_msg_t *m)
{
    if (b->session_active) send(b, m);
}

void bp_board_link_ack(bp_board_t *b, bp_msg_t *scratch, uint32_t cmd_id, uint16_t result, uint16_t detail)
{
    send_ack(b, scratch, cmd_id, result, detail);
}

uint32_t bp_board_link_session(bp_board_t *b)
{
    return b->session_active ? atomic_load_explicit(&b->session, memory_order_relaxed) : 0u;
}

void bp_board_link_pump(bp_board_t *b)
{
    uint32_t lost, session = bp_board_link_session(b);
    while (bp_spsc_waiting(&b->out_pos) > 0u) {
        const bp_out_t *o = &b->out[bp_spsc_first(&b->out_pos, BP_OUT_SLOTS)];
        if (session != 0u && o->session == session && o->answer != BP_ANSWER_DROPPED &&
            !transmit(b, o->type, o->payload, o->len))
            break; /* no room: it waits, and so does everything behind it */
        if (o->answer == BP_ANSWER_REQUEST) {
            b->req_waiting--;
        } else if (o->answer != BP_ANSWER_NONE && b->hooks) {
            (void)bp_msg_decode(BP_TYPE_ACK, o->payload, o->len, &b->link_msg);
            b->hooks->answered(b->hooks->ctx, o->session, &b->link_msg.u.ack);
        }
        bp_spsc_pop(&b->out_pos);
    }
    if (b->hooks) b->hooks->poll(b->hooks->ctx);
    lost = atomic_load_explicit(&b->out_lost, memory_order_relaxed);
    b->tx_seq = (uint16_t)(b->tx_seq + (lost - b->lost_seen));
    b->lost_seen = lost;
}

/* ── sending (the bus task) ──────────────────────────────────────────────── */
/* A message into the up ring when more than `keep` slots are free, else dropped and counted. */
static void emit(bp_board_t *b, const bp_msg_t *m, uint32_t session, uint32_t keep, uint8_t kind)
{
    bp_out_t *o;
    size_t len = 0;
    if (bp_spsc_room(&b->out_pos, BP_OUT_SLOTS) <= keep) {
        atomic_fetch_add_explicit(&b->out_lost, 1u, memory_order_relaxed);
        return;
    }
    o = &b->out[bp_spsc_next(&b->out_pos, BP_OUT_SLOTS)];
    if (bp_msg_encode(m, o->payload, sizeof o->payload, &len) != BP_MSG_OK) return;
    o->session = session;
    o->type = m->type;
    o->answer = kind;
    o->len = (uint16_t)len;
    bp_spsc_push(&b->out_pos);
}

uint32_t bp_board_bus_session(bp_board_t *b)
{
    return atomic_load_explicit(&b->session, memory_order_acquire);
}

void bp_board_send(bp_board_t *b, const bp_msg_t *m)
{
    uint32_t keep = m->type == BP_TYPE_STATE || m->type == BP_TYPE_HEALTH ? BP_OUT_ANSWERS + BP_OUT_EVENTS
                                                                          : BP_OUT_ANSWERS;
#if BP_VARIANT == BP_VARIANT_BENCH
    if (m->type == BP_TYPE_DIAG_CURRENTS) keep = BP_OUT_ANSWERS + BP_OUT_EVENTS;
#endif
    emit(b, m, bp_board_bus_session(b), keep, BP_ANSWER_NONE);
}

static void answer(bp_board_t *b, uint32_t session, uint32_t cmd_id, uint16_t result, uint16_t detail, uint8_t kind)
{
    bp_msg_t *m = &b->bus_msg;
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_ACK;
    m->u.ack.cmd_id = cmd_id;
    m->u.ack.result = result;
    m->u.ack.detail = detail;
    emit(b, m, session, 0, kind);
}

void bp_board_answer(bp_board_t *b, uint32_t session, uint32_t cmd_id, uint16_t result, uint16_t detail)
{
    answer(b, session, cmd_id, result, detail, BP_ANSWER_COMMAND);
}

void bp_board_drop(bp_board_t *b, uint32_t session, uint32_t cmd_id)
{
    answer(b, session, cmd_id, 0, 0, BP_ANSWER_DROPPED);
}

/* A LOG line (English). */
static void log_line(bp_board_t *b, uint8_t level, const char *text)
{
    bp_msg_t *m = &b->bus_msg;
    size_t n = strlen(text), cap = BP_OUT_PAYLOAD - 2u; /* LOG: level, len, text */
    if (n > cap) n = cap;
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_LOG;
    m->u.log.level = level;
    m->u.log.len = (uint8_t)n;
    memcpy(m->u.log.text, text, n);
    bp_board_send(b, m);
}

/* ── what each command is ────────────────────────────────────────────────── */
/* Board-family ids below 0x40 are the host's (§3.1–§3.7); 0x41..0x5F the board's, 0x80.. the IPC's. */
static int is_host_type(uint8_t type)
{
    return type < 0x40u && bp_msg_name(type) != NULL;
}

/* Every command with an ACK rule starts with its cmd_id (u32, little-endian). */
static int has_cmd_id(uint8_t type)
{
    size_t k;
    for (k = 0; k < bp_ack_rules_count; k++)
        if (bp_ack_rules[k].type == type) return 1;
    return 0;
}

static int is_update_type(uint8_t type)
{
    return type == BP_TYPE_DFU_BEGIN || type == BP_TYPE_DFU_DATA || type == BP_TYPE_DFU_END ||
           type == BP_TYPE_REBOOT || type == BP_TYPE_DFU_CONFIRM;
}

/* The commands an attached kernel answers (B08); without one they are refused not_in_variant. */
static int is_kernel_type(uint8_t type)
{
    switch (type) {
    case BP_TYPE_ENERGISE:
    case BP_TYPE_TORQUE_OFF:
    case BP_TYPE_TRAJ:
    case BP_TYPE_SETPOINT:
    case BP_TYPE_MODE:
    case BP_TYPE_STOP:
    case BP_TYPE_CLEAR_LATCH:
    case BP_TYPE_CONFIG:
    case BP_TYPE_PROV_CHALLENGE:
    case BP_TYPE_PROV_UNLOCK:
    case BP_TYPE_PASSTHROUGH:
    case BP_TYPE_PASSTHROUGH_END:
        return 1;
    default:
        return is_update_type(type);
    }
}

static uint32_t raw_cmd_id(const bp_packet_t *pkt)
{
    if (!has_cmd_id(pkt->type) || pkt->len < 4u) return 0;
    return (uint32_t)pkt->payload[0] | ((uint32_t)pkt->payload[1] << 8) | ((uint32_t)pkt->payload[2] << 16) |
           ((uint32_t)pkt->payload[3] << 24);
}

/* A command this build does not carry out: an ACK when it has a cmd_id, else an ERROR. */
static void refuse(bp_board_t *b, uint8_t type, uint32_t cmd_id, uint16_t code)
{
    if (has_cmd_id(type)) send_ack(b, &b->link_msg, cmd_id, code, 0);
    else send_error(b, &b->link_msg, code, type, 0);
}

/* ── bootstrap ───────────────────────────────────────────────────────────── */
static void on_probe(bp_board_t *b)
{
    bp_msg_t *m = &b->link_msg;
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_PROBE_ACK;
    memcpy(m->u.probe_ack.magic, "EDBA", 4);
    m->u.probe_ack.board_kind = BP_BOARD_KIND_HAT_A;
    m->u.probe_ack.proto_min = BP_PROTO_MIN;
    m->u.probe_ack.proto_max = BP_PROTO_MAX;
    m->u.probe_ack.variant = BP_VARIANT;
    m->u.probe_ack.build_number = b->info.build_number;
    memcpy(m->u.probe_ack.mac, b->info.mac, 6);
    send(b, m);
}

/* HELLO_ACK from the newest probe that has come up. */
static void fill_hello_ack(bp_board_t *b, bp_hello_ack_t *a, uint8_t accepted, uint16_t refuse_code, uint32_t nonce)
{
    size_t k;
    int probed = bp_board_link_probed(b); /* takes the newest: before p names its slot */
    const bp_probe_result_t *p = &b->probe_up[b->probe_pos.front];
    uint64_t uptime = (uint64_t)b->hal->now_us(b->hal->ctx) / 1000u;
    memset(a, 0, sizeof *a);
    a->proto_accepted = accepted;
    a->refuse_code = refuse_code;
    a->session_nonce = nonce;
    a->variant = BP_VARIANT;
    memcpy(a->fw_version, b->info.fw_version, sizeof a->fw_version);
    memcpy(a->git_sha, b->info.git_sha, sizeof a->git_sha);
    a->build_number = b->info.build_number;
    a->chip_rev = b->info.chip_rev;
    memcpy(a->mac, b->info.mac, 6);
    a->reset_reason = b->info.reset_reason;
    a->boot_count = b->info.boot_count;
    a->uptime_ms = (uint32_t)uptime;
    a->ota_state = b->info.ota_state;
    a->kernel_state = probed ? p->kernel_state : BP_KERNEL_STATE_BOOT_PROBING;
    a->n_servos = BP_ARM_N_SERVOS;
    if (probed) {
        a->torque_mask = p->torque_mask;
        a->probe_code = p->probe_code;
        a->seen_ids = p->seen_ids;
    }
    if (b->hooks) b->hooks->status(b->hooks->ctx, &a->kernel_state, &a->torque_mask);
    for (k = 0; k < BP_ARM_N_SERVOS; k++) {
        static const uint8_t ids[BP_ARM_N_SERVOS] = BP_ARM_SERVO_IDS_INIT;
        bp_hello_ack_servos_t *s = &a->servos[k];
        const int32_t *v = p->servos[k].v;
        s->id = ids[k];
        if (!probed) continue;
        s->present = v[BP_FP_SLOT_PING] == 1;
        s->model = v[BP_FP_SLOT_MODEL] > 0 ? (uint16_t)v[BP_FP_SLOT_MODEL] : 0u;
        s->fw_major = v[BP_FP_SLOT_FIRMWARE] >= 0 ? (uint8_t)(v[BP_FP_SLOT_FIRMWARE] & 0xFF) : 0u;
        s->fw_minor = v[BP_FP_SLOT_FIRMWARE] >= 0 ? (uint8_t)((v[BP_FP_SLOT_FIRMWARE] >> 8) & 0xFF) : 0u;
        s->angular_resolution = v[BP_FP_SLOT_ANGULAR_RESOLUTION] >= 0 ? (uint8_t)v[BP_FP_SLOT_ANGULAR_RESOLUTION] : 0u;
        s->fp_code = p->servo[k].code;
        s->fp_register = p->servo[k].reg;
        s->fp_read = p->servo[k].read;
        s->fp_expected = p->servo[k].expected;
    }
    a->boot_id = b->info.boot_id;
    if (accepted) memcpy(a->schema_hash, k_schema_hash, sizeof a->schema_hash);
    a->features = features();
}

static void on_hello(bp_board_t *b, const bp_hello_t *h)
{
    bp_msg_t *m = &b->link_msg;
    uint16_t refuse_code = 0;
    uint8_t update_only = 0, send_boot;
    if (h->session_nonce == 0u || h->host_kind < BP_HOST_KIND_ARMLINK || h->host_kind > BP_HOST_KIND_UPDATE_ONLY)
        refuse_code = BP_CODE_SESSION;
    else if (h->host_kind == BP_HOST_KIND_UPDATE_ONLY && h->proto == BP_PROTO_MAX)
        update_only = 1; /* always accepted: the way to update a board whose range no app overlaps (FX-A2) */
    else if (h->proto < BP_PROTO_MIN)
        refuse_code = BP_CODE_APP_TOO_OLD;
    else if (h->proto > BP_PROTO_MAX)
        refuse_code = BP_CODE_FIRMWARE_TOO_OLD;
    else
        update_only = h->host_kind == BP_HOST_KIND_UPDATE_ONLY;

    /* A new HELLO starts a new session (a refused one leaves none); latches and the arm are kept.
     * What the bus task made for the session before is dropped by its number, an old command's ACK
     * above all: the new session counts its cmd_ids from the start. */
    b->session_active = refuse_code == 0u;
    b->session_update_only = update_only;
    b->session_bench = h->host_kind == BP_HOST_KIND_BENCH;
    b->session_nonce = h->session_nonce;
    atomic_store_explicit(&b->session, atomic_load_explicit(&b->session, memory_order_relaxed) + 1u,
                          memory_order_release);
    if (b->hooks) b->hooks->session(b->hooks->ctx);
    send_boot = b->session_active && !b->boot_event_sent;
    if (send_boot) b->boot_event_sent = 1;
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_HELLO_ACK;
    fill_hello_ack(b, &m->u.hello_ack, refuse_code == 0u ? h->proto : 0u, refuse_code, h->session_nonce);
    send(b, m);
    if (send_boot) {
        /* The first frame after the first accepted HELLO_ACK of each boot (appendix §2): the reset
         * reason and the torque mask the boot adopted (the probe's). */
        uint8_t mask = bp_board_link_probed(b) ? b->probe_up[b->probe_pos.front].torque_mask : 0u;
        memset(m, 0, sizeof *m);
        m->type = BP_TYPE_EVENT;
        m->u.event.board_us = (uint64_t)b->hal->now_us(b->hal->ctx);
        m->u.event.code = BP_CODE_BOOT;
        m->u.event.data[0] = b->info.reset_reason;
        m->u.event.data[1] = mask;
        send(b, m);
        if (b->hooks) b->hooks->boot_events(b->hooks->ctx);
    }
    if (b->session_active && !update_only) {
        /* The arm spec this build carries (owner decision D6), after every accepted HELLO_ACK of a
         * session that is not update-only: the arm link refuses a board built from another arm spec. */
        memset(m, 0, sizeof *m);
        m->type = BP_TYPE_ARM_SPEC;
        memcpy(m->u.arm_spec.arm_spec_hash, k_arm_spec_hash, sizeof k_arm_spec_hash);
        send(b, m);
    }
}

/* ── diagnostics ─────────────────────────────────────────────────────────── */
/* A request of the board's own handed to the bus task, which answers it; `busy` when too many wait. */
static void request(bp_board_t *b, uint8_t type, const bp_msg_t *m, uint32_t cmd_id)
{
    bp_req_t *r;
    if (b->req_waiting == BP_REQ_SLOTS) {
        send_ack(b, &b->link_msg, cmd_id, BP_CODE_BUSY, 0);
        return;
    }
    r = &b->req[bp_spsc_next(&b->req_pos, BP_REQ_SLOTS)];
    r->session = bp_board_link_session(b);
    r->type = type;
    if (type == BP_TYPE_DIAG_BUS_TIMING) r->u.timing = m->u.diag_bus_timing;
    else r->u.ring = m->u.diag_state_ring;
    b->req_waiting++;
    bp_spsc_push(&b->req_pos);
}

static void on_bus_timing(bp_board_t *b, const bp_msg_t *m)
{
    uint32_t cmd_id = m->u.diag_bus_timing.cmd_id;
#if BP_VARIANT == BP_VARIANT_PROD
    send_ack(b, &b->link_msg, cmd_id, BP_CODE_NOT_IN_VARIANT, 0);
#else
    uint16_t result = bp_diag_check(&m->u.diag_bus_timing);
    if (result == BP_RESULT_OK) request(b, BP_TYPE_DIAG_BUS_TIMING, m, cmd_id);
    else send_ack(b, &b->link_msg, cmd_id, result, 0);
#endif
}

static void on_echo(bp_board_t *b, const bp_diag_echo_t *req)
{
#if BP_VARIANT == BP_VARIANT_PROD
    send_ack(b, &b->link_msg, req->cmd_id, BP_CODE_NOT_IN_VARIANT, 0);
#else
    bp_msg_t *m = &b->link_msg;
    uint32_t cmd_id = req->cmd_id;
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_DIAG_ECHO_REPLY;
    m->u.diag_echo_reply.cmd_id = cmd_id;
    m->u.diag_echo_reply.len = req->len;
    memcpy(m->u.diag_echo_reply.data, req->data, req->len);
    send(b, m);
    send_ack(b, m, cmd_id, BP_RESULT_OK, 0);
#endif
}

/* ── the link ────────────────────────────────────────────────────────────── */
static void on_packet(bp_board_t *b, const bp_packet_t *pkt)
{
    bp_msg_t *m = &b->rx_msg;
    uint8_t type = pkt->type;
    uint32_t cmd_id = raw_cmd_id(pkt);
    int64_t rx_us = b->hal->now_us(b->hal->ctx); /* the frame's CRC has just checked */

    if (type == BP_TYPE_PROBE) {
        /* A PROBE that is not ours (wrong magic) gets no answer at all. */
        if (bp_msg_decode(type, pkt->payload, pkt->len, m) == BP_MSG_OK) on_probe(b);
        return;
    }
    if (type == BP_TYPE_HELLO) {
        if (bp_msg_decode(type, pkt->payload, pkt->len, m) != BP_MSG_OK)
            send_error(b, &b->link_msg, BP_CODE_BAD_LENGTH, type, 0);
        else
            on_hello(b, &m->u.hello);
        return;
    }
    if (!b->session_active) {
        send_error(b, &b->link_msg, BP_CODE_SESSION, type, cmd_id);
        return;
    }
    if (!is_host_type(type)) {
        b->rx_rejects++;
        send_error(b, &b->link_msg, BP_CODE_UNKNOWN_TYPE, type, 0);
        return;
    }
    if (bp_msg_decode(type, pkt->payload, pkt->len, m) != BP_MSG_OK) {
        b->rx_rejects++;
        send_error(b, &b->link_msg, BP_CODE_BAD_LENGTH, type, cmd_id);
        return;
    }
    if (type == BP_TYPE_HEARTBEAT) {
        /* Accepted silently and handed to the kernel's watchdogs; one of another session is refused. */
        if (m->u.heartbeat.session_nonce != b->session_nonce) send_error(b, &b->link_msg, BP_CODE_SESSION, type, 0);
        else if (b->hooks) b->hooks->heartbeat(b->hooks->ctx, rx_us);
        return;
    }
    if (b->session_update_only && !is_update_type(type)) {
        refuse(b, type, cmd_id, BP_CODE_UPDATE_ONLY_SESSION); /* only the bootstrap, DFU_* and REBOOT (FX-A2) */
        return;
    }
    if (b->hooks && is_kernel_type(type) && b->hooks->command(b->hooks->ctx, m, rx_us)) return;
    switch (type) {
    case BP_TYPE_DIAG_BUS_TIMING:
        on_bus_timing(b, m);
        return;
    case BP_TYPE_DIAG_ECHO:
        on_echo(b, &m->u.diag_echo);
        return;
    case BP_TYPE_DIAG_STATE_RING:
        request(b, BP_TYPE_DIAG_STATE_RING, m, cmd_id); /* read-only, in every variant (FX-D4) */
        return;
    default:
        refuse(b, type, cmd_id, BP_CODE_NOT_IN_VARIANT);
        return;
    }
}

void bp_board_link_rx(bp_board_t *b, const uint8_t *data, size_t n)
{
    size_t k;
    for (k = 0; k < n; k++) {
        bp_packet_t pkt;
        if (bp_stream_push(&b->rx, data[k], &pkt) == BP_STREAM_FRAME) on_packet(b, &pkt);
    }
    atomic_store_explicit(&b->rx_bad, b->rx.bad_frames + b->rx_rejects, memory_order_relaxed);
}

int bp_board_link_probed(bp_board_t *b)
{
    if (bp_latest_take(&b->probe_pos)) b->probe_seen = 1;
    return b->probe_seen;
}

uint16_t bp_board_link_probe_code(bp_board_t *b)
{
    return bp_board_link_probed(b) ? b->probe_up[b->probe_pos.front].probe_code : 0u;
}

/* ── the link task's flash rule and bus monitor ──────────────────────────── */
/* The arm's state as the link task knows it: the kernel's own, else the newest probe's; and whether a servo is known to hold. */
static uint8_t arm_state(bp_board_t *b, uint8_t *holds)
{
    uint8_t state = BP_KERNEL_STATE_BOOT_PROBING, told;
    *holds = 0;
    if (bp_board_link_probed(b)) {
        state = b->probe_up[b->probe_pos.front].kernel_state;
        *holds = b->probe_up[b->probe_pos.front].torque_mask != 0u;
    }
    if (b->hooks) {
        b->hooks->status(b->hooks->ctx, &state, &told);
        *holds = b->hooks->holds(b->hooks->ctx) != 0;
    }
    return state;
}

/* With a command under way the state may be about to change: as good as moving. Asked before the state is
 * read: an answer that has come up brings the state it made with it. UPDATE is left only by the link task's own order. */
static uint8_t flash_state(bp_board_t *b, uint8_t *holds)
{
    int waiting = b->hooks && b->hooks->waiting(b->hooks->ctx) != 0u;
    uint8_t state = arm_state(b, holds);
    return waiting && state != BP_KERNEL_STATE_UPDATE ? BP_KERNEL_STATE_BOOT_PROBING : state;
}

int bp_board_flash_request(bp_board_t *b)
{
    uint8_t holds, state = flash_state(b, &holds);
    return bp_flash_request(&b->flash, state, holds);
}

int bp_board_flash_poll(bp_board_t *b)
{
    uint8_t holds, state = flash_state(b, &holds);
    return bp_flash_poll(&b->flash, state, holds);
}

void bp_board_flash_begin(bp_board_t *b)
{
    bp_flash_begin(&b->flash);
}

void bp_board_flash_end(bp_board_t *b)
{
    bp_flash_end(&b->flash);
}

int bp_board_link_restart(const bp_board_t *b)
{
    return b->restart;
}

int bp_board_link_monitor(bp_board_t *b, bp_monitor_t *m)
{
    uint8_t holds, state = arm_state(b, &holds);
    int64_t before = b->hal->now_us(b->hal->ctx);
    uint32_t progress = b->hal->progress ? atomic_load_explicit(b->hal->progress, memory_order_acquire) : 0u;
    return bp_monitor_should_restart(m, progress, b->flash.epoch, before, b->hal->now_us(b->hal->ctx), state);
}

/* ── the bus task ────────────────────────────────────────────────────────── */
/* " name=" and `digits` hexadecimal digits of v at *at (no printf in a bus-task unit). */
static void put_hex(char *text, size_t *at, const char *name, uint32_t v, unsigned digits)
{
    size_t n = strlen(name);
    text[(*at)++] = ' ';
    memcpy(text + *at, name, n);
    *at += n;
    text[(*at)++] = '=';
    while (digits-- > 0u) text[(*at)++] = "0123456789abcdef"[(v >> (4u * digits)) & 0xFu];
}

void bp_board_probe(bp_board_t *b)
{
    uint32_t was_seen = b->probe.seen_ids;
    uint16_t was_code = b->probe.probe_code;
    uint8_t was_state = b->probe.kernel_state;
    b->probed_at_us = b->hal->now_us(b->hal->ctx);
    bp_probe_run(b->hal, &b->probe);
    b->met_ids |= b->probe.seen_ids;
    b->probe_up[b->probe_pos.back] = b->probe;
    bp_latest_publish(&b->probe_pos);
    if (!b->probed || was_code != b->probe.probe_code || was_state != b->probe.kernel_state ||
        was_seen != b->probe.seen_ids) {
        char text[96] = "probe:";
        size_t at = 6;
        put_hex(text, &at, "code", b->probe.probe_code, 4);
        put_hex(text, &at, "kernel_state", b->probe.kernel_state, 2);
        put_hex(text, &at, "seen_ids", b->probe.seen_ids, 4);
        put_hex(text, &at, "torque_mask", b->probe.torque_mask, 2);
        text[at] = '\0';
        log_line(b, BP_LOG_INFO, text);
    }
    b->probed = 1;
}

static void end_run(bp_board_t *b, const bp_diag_result_t *result)
{
    bp_msg_t *m = &b->bus_msg;
    b->diag_active = 0;
    if (result->n == 0u && result->missed > 0u)
        log_line(b, BP_LOG_WARNING, "diag: register 41 of a servo did not read back; nothing written");
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_DIAG_RESULT;
    m->u.diag_result = *result;
    emit(b, m, b->diag_session, BP_OUT_ANSWERS, BP_ANSWER_NONE);
}

/* DIAG_STATE_RING (FX-D4): the next snapshots the ring holds, then the ACK with their count. The bus
 * task alone touches the ring, so no snapshot is ever sent half-overwritten; one the ring has lost
 * meanwhile is skipped. */
static void ring_step(bp_board_t *b)
{
    bp_msg_t *m = &b->bus_msg;
    uint32_t k;
    if (b->ring_job.session != bp_board_bus_session(b)) b->ring_job.left = 0; /* nobody waits for it */
    for (k = 0; k < BP_RING_PER_TICK && b->ring_job.left > 0u; k++) {
        const bp_ring_snapshot_t *snap = bp_ring_at(&b->ring, b->ring_job.next);
        if (b->ring.appended - b->ring_job.next > BP_RING_ITEMS) {
            b->ring_job.next++;
            b->ring_job.left--;
            continue;
        }
        if (bp_spsc_room(&b->out_pos, BP_OUT_SLOTS) <= BP_OUT_ANSWERS + BP_OUT_EVENTS + BP_OUT_RING_SPARE) return;
        memset(m, 0, sizeof *m);
        m->type = BP_TYPE_DIAG_STATE_RING_ITEM;
        m->u.diag_state_ring_item.cmd_id = b->ring_job.cmd_id;
        m->u.diag_state_ring_item.index = (uint16_t)(b->ring_job.next & 0xFFFFu);
        m->u.diag_state_ring_item.board_us = (uint64_t)snap->board_us;
        m->u.diag_state_ring_item.kernel_state = snap->kernel_state;
        m->u.diag_state_ring_item.mode = snap->mode;
        m->u.diag_state_ring_item.latch_mask = snap->latch_mask;
        m->u.diag_state_ring_item.torque_mask = snap->torque_mask;
        memcpy(m->u.diag_state_ring_item.pos, snap->pos, sizeof snap->pos);
        memcpy(m->u.diag_state_ring_item.goal, snap->goal, sizeof snap->goal);
        emit(b, m, b->ring_job.session, 0, BP_ANSWER_NONE);
        b->ring_job.next++;
        b->ring_job.left--;
        b->ring_job.sent++;
    }
    if (b->ring_job.left > 0u) return;
    b->ring_job.active = 0;
    answer(b, b->ring_job.session, b->ring_job.cmd_id, BP_RESULT_OK, b->ring_job.sent, BP_ANSWER_REQUEST);
}

/* The board's own requests, oldest first; one waits while a DIAG_STATE_RING is being answered. */
static void take_requests(bp_board_t *b)
{
    bp_diag_result_t result;
    while (!b->ring_job.active && bp_spsc_waiting(&b->req_pos) > 0u) {
        const bp_req_t r = b->req[bp_spsc_first(&b->req_pos, BP_REQ_SLOTS)];
        bp_spsc_pop(&b->req_pos);
        if (r.type == BP_TYPE_DIAG_STATE_RING) {
            memset(&b->ring_job, 0, sizeof b->ring_job);
            b->ring_job.session = r.session;
            b->ring_job.cmd_id = r.u.ring.cmd_id;
            b->ring_job.left = bp_ring_range(&b->ring, r.u.ring.from_index, r.u.ring.count, &b->ring_job.next);
            b->ring_job.active = 1;
        } else if (b->diag_active) {
            answer(b, r.session, r.u.timing.cmd_id, BP_CODE_BUSY, 0, BP_ANSWER_REQUEST);
        } else if (b->hooks && !b->hooks->diag_allowed(b->hooks->ctx)) {
            /* the bus belongs to the kernel while the arm is torqued */
            answer(b, r.session, r.u.timing.cmd_id, BP_CODE_BAD_MODE, 0, BP_ANSWER_REQUEST);
        } else {
            answer(b, r.session, r.u.timing.cmd_id, BP_RESULT_OK, 0, BP_ANSWER_REQUEST);
            b->diag_active = 1;
            b->diag_session = r.session;
            if (bp_diag_begin(&b->diag, b->hal, &r.u.timing, &result)) end_run(b, &result);
        }
    }
}

void bp_board_bus_tick(bp_board_t *b)
{
    bp_diag_result_t result;
    bp_bus_count(b->hal); /* every tick is progress, a BUS_SILENT one too (FW-3; core/monitor.h) */
    if (!b->probed) {
        bp_board_probe(b);
        if (b->hooks) b->hooks->cycle(b->hooks->ctx); /* the kernel takes the probe's verdict */
        return;
    }
    take_requests(b);
    if (b->diag_active) {
        if (bp_diag_tick(&b->diag, b->hal, &result)) end_run(b, &result);
    } else if (b->hooks) {
        b->hooks->cycle(b->hooks->ctx); /* the kernel's cycle (it re-probes a faulty arm itself) */
    } else if (b->probe.probe_code != BP_PROBE_OK &&
               b->hal->now_us(b->hal->ctx) - b->probed_at_us >= BP_PROBE_RETRY_US) {
        bp_board_probe(b);
    }
    if (b->ring_job.active) ring_step(b);
}

void bp_board_set_hooks(bp_board_t *b, const bp_board_hooks_t *hooks)
{
    b->hooks = hooks;
}

void bp_board_init(bp_board_t *b, const bp_hal_t *hal, const bp_boot_info_t *info)
{
    static const uint8_t flush = 0x00;
    memset(b, 0, sizeof *b);
    b->hal = hal;
    b->info = *info;
    bp_latest_init(&b->probe_pos);
    bp_stream_init(&b->rx);
    (void)hal->link_write(hal->ctx, &flush, 1);
}
