/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The board's bootstrap and diagnostics; see board.h. */
#include "board.h"

#include <stdio.h>
#include <string.h>

#include "busio.h"
#include "generated/bp_codes.h"

static const uint8_t k_schema_hash[8] = BP_SCHEMA_HASH_INIT;
static const uint8_t k_arm_spec_hash[8] = BP_ARM_SPEC_HASH_INIT;

static void lock(bp_board_t *b) { b->hal->lock(b->hal->ctx); }
static void unlock(bp_board_t *b) { b->hal->unlock(b->hal->ctx); }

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

/* ── sending ─────────────────────────────────────────────────────────────── */
/* With the lock held: encode one message into a frame and hand it to the link whole. */
static void send_locked(bp_board_t *b, const bp_msg_t *m)
{
    size_t plen = 0, flen = 0;
    if (bp_msg_encode(m, b->tx_payload, sizeof b->tx_payload, &plen) != BP_MSG_OK) return;
    if (bp_frame_encode(m->type, b->tx_seq, b->tx_payload, plen, b->tx_frame, sizeof b->tx_frame, &flen) != 0) return;
    b->tx_seq++;
    b->hal->link_write(b->hal->ctx, b->tx_frame, flen);
}

static void send(bp_board_t *b, const bp_msg_t *m)
{
    lock(b);
    send_locked(b, m);
    unlock(b);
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

void bp_board_send_locked(bp_board_t *b, const bp_msg_t *m)
{
    if (b->session_active) send_locked(b, m);
}

void bp_board_send(bp_board_t *b, const bp_msg_t *m)
{
    lock(b);
    bp_board_send_locked(b, m);
    unlock(b);
}

void bp_board_ack(bp_board_t *b, bp_msg_t *scratch, uint32_t cmd_id, uint16_t result, uint16_t detail)
{
    send_ack(b, scratch, cmd_id, result, detail);
}

/* A LOG line (English), only within a session. Bus task only (it uses the bus task's message). */
static void log_line(bp_board_t *b, uint8_t level, const char *text)
{
    bp_msg_t *m = &b->bus_msg;
    size_t n = strlen(text);
    if (n > BP_LOG_TEXT_MAX) n = BP_LOG_TEXT_MAX;
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_LOG;
    m->u.log.level = level;
    m->u.log.len = (uint8_t)n;
    memcpy(m->u.log.text, text, n);
    lock(b);
    if (b->session_active) send_locked(b, m);
    unlock(b);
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
    case BP_TYPE_DFU_BEGIN:
    case BP_TYPE_PROV_CHALLENGE:
    case BP_TYPE_PROV_UNLOCK:
        return 1;
    default:
        return 0;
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

/* With the lock held: HELLO_ACK from the published probe. */
static void fill_hello_ack(bp_board_t *b, bp_hello_ack_t *a, uint8_t accepted, uint16_t refuse_code, uint32_t nonce)
{
    size_t k;
    const bp_probe_result_t *p = &b->probe;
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
    a->kernel_state = b->probed ? p->kernel_state : BP_KERNEL_STATE_BOOT_PROBING;
    a->n_servos = BP_ARM_N_SERVOS;
    if (b->probed) {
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
        if (!b->probed) continue;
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

    lock(b);
    /* A new HELLO starts a new session (a refused one leaves none); latches and the arm are kept. */
    b->session_active = refuse_code == 0u;
    b->session_update_only = update_only;
    b->session_nonce = h->session_nonce;
    if (b->hooks) b->hooks->session(b->hooks->ctx, b->session_active);
    send_boot = b->session_active && !b->boot_event_sent;
    if (send_boot) b->boot_event_sent = 1;
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_HELLO_ACK;
    fill_hello_ack(b, &m->u.hello_ack, refuse_code == 0u ? h->proto : 0u, refuse_code, h->session_nonce);
    send_locked(b, m);
    if (send_boot) {
        /* The first frame after the first accepted HELLO_ACK of each boot (appendix §2): the reset
         * reason and the torque mask the boot adopted (the probe's). */
        uint8_t mask = b->probed ? b->probe.torque_mask : 0u;
        memset(m, 0, sizeof *m);
        m->type = BP_TYPE_EVENT;
        m->u.event.board_us = (uint64_t)b->hal->now_us(b->hal->ctx);
        m->u.event.code = BP_CODE_BOOT;
        m->u.event.data[0] = b->info.reset_reason;
        m->u.event.data[1] = mask;
        send_locked(b, m);
        if (b->hooks) b->hooks->boot_events(b->hooks->ctx);
    }
    if (b->session_active && !update_only) {
        /* The arm spec this build carries (owner decision D6), after every accepted HELLO_ACK of a
         * session that is not update-only: the arm link refuses a board built from another arm spec. */
        memset(m, 0, sizeof *m);
        m->type = BP_TYPE_ARM_SPEC;
        memcpy(m->u.arm_spec.arm_spec_hash, k_arm_spec_hash, sizeof k_arm_spec_hash);
        send_locked(b, m);
    }
    unlock(b);
}

/* ── diagnostics ─────────────────────────────────────────────────────────── */
static void on_bus_timing(bp_board_t *b, const bp_diag_bus_timing_t *req)
{
    uint16_t result;
#if BP_VARIANT == BP_VARIANT_PROD
    result = BP_CODE_NOT_IN_VARIANT;
#else
    result = bp_diag_check(req);
    if (result == BP_RESULT_OK) {
        lock(b);
        if (b->diag_pending || b->diag_active) {
            result = BP_CODE_BUSY;
        } else if (b->hooks && !b->hooks->diag_allowed(b->hooks->ctx)) {
            result = BP_CODE_BAD_MODE; /* the bus belongs to the kernel while the arm is torqued */
        } else {
            b->diag_request = *req;
            b->diag_pending = 1;
        }
        unlock(b);
    }
#endif
    send_ack(b, &b->link_msg, req->cmd_id, result, 0);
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

/* Read-only in every variant (FX-D4): what the ring holds is sent, then the ACK with the count. */
static void on_state_ring(bp_board_t *b, const bp_diag_state_ring_t *req)
{
    bp_msg_t *m = &b->link_msg;
    uint32_t cmd_id = req->cmd_id, first = 0, k;
    uint16_t n, sent = 0;
    lock(b);
    n = bp_ring_range(&b->ring, req->from_index, req->count, &first);
    unlock(b);
    for (k = 0; k < n; k++) {
        uint32_t seq = first + k;
        bp_ring_snapshot_t snap;
        int held;
        lock(b);
        /* The bus task keeps appending: a snapshot overwritten meanwhile is skipped, never sent stale. */
        held = b->ring.appended - seq <= BP_RING_ITEMS;
        snap = *bp_ring_at(&b->ring, seq);
        unlock(b);
        if (!held) continue;
        memset(m, 0, sizeof *m);
        m->type = BP_TYPE_DIAG_STATE_RING_ITEM;
        m->u.diag_state_ring_item.cmd_id = cmd_id;
        m->u.diag_state_ring_item.index = (uint16_t)(seq & 0xFFFFu);
        m->u.diag_state_ring_item.board_us = (uint64_t)snap.board_us;
        m->u.diag_state_ring_item.kernel_state = snap.kernel_state;
        m->u.diag_state_ring_item.mode = snap.mode;
        m->u.diag_state_ring_item.latch_mask = snap.latch_mask;
        m->u.diag_state_ring_item.torque_mask = snap.torque_mask;
        memcpy(m->u.diag_state_ring_item.pos, snap.pos, sizeof snap.pos);
        memcpy(m->u.diag_state_ring_item.goal, snap.goal, sizeof snap.goal);
        send(b, m);
        sent++;
    }
    send_ack(b, m, cmd_id, BP_RESULT_OK, sent);
}

/* ── the link ────────────────────────────────────────────────────────────── */
static void on_packet(bp_board_t *b, const bp_packet_t *pkt)
{
    bp_msg_t *m = &b->rx_msg;
    uint8_t type = pkt->type;
    uint32_t cmd_id = raw_cmd_id(pkt);
    uint8_t active, update_only;
    uint32_t nonce;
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
    lock(b);
    active = b->session_active;
    update_only = b->session_update_only;
    nonce = b->session_nonce;
    unlock(b);
    if (!active) {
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
        if (m->u.heartbeat.session_nonce != nonce) send_error(b, &b->link_msg, BP_CODE_SESSION, type, 0);
        else if (b->hooks) b->hooks->heartbeat(b->hooks->ctx, rx_us);
        return;
    }
    if (update_only) {
        /* Only the bootstrap, DFU_* and REBOOT (FX-A2); this build has no update path yet (B10). */
        refuse(b, type, cmd_id, is_update_type(type) ? BP_CODE_NOT_IN_VARIANT : BP_CODE_UPDATE_ONLY_SESSION);
        return;
    }
    if (b->hooks && is_kernel_type(type) && b->hooks->command(b->hooks->ctx, m, rx_us)) return;
    switch (type) {
    case BP_TYPE_DIAG_BUS_TIMING:
        on_bus_timing(b, &m->u.diag_bus_timing);
        return;
    case BP_TYPE_DIAG_ECHO:
        on_echo(b, &m->u.diag_echo);
        return;
    case BP_TYPE_DIAG_STATE_RING:
        on_state_ring(b, &m->u.diag_state_ring);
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
}

/* ── the bus task ────────────────────────────────────────────────────────── */
static void probe_now(bp_board_t *b)
{
    char text[96];
    int changed;
    b->probed_at_us = b->hal->now_us(b->hal->ctx);
    bp_probe_run(b->hal, &b->probe_work);
    lock(b);
    changed = !b->probed || b->probe.probe_code != b->probe_work.probe_code ||
              b->probe.kernel_state != b->probe_work.kernel_state || b->probe.seen_ids != b->probe_work.seen_ids;
    b->probe = b->probe_work;
    b->probed = 1;
    unlock(b);
    if (changed) {
        snprintf(text, sizeof text, "probe: code=%u kernel_state=%u seen_ids=0x%04x torque_mask=0x%02x",
                 (unsigned)b->probe_work.probe_code, (unsigned)b->probe_work.kernel_state,
                 (unsigned)b->probe_work.seen_ids, (unsigned)b->probe_work.torque_mask);
        log_line(b, BP_LOG_INFO, text);
    }
}

static void end_run(bp_board_t *b, const bp_diag_result_t *result)
{
    bp_msg_t *m = &b->bus_msg;
    lock(b);
    b->diag_active = 0;
    unlock(b);
    if (result->n == 0u && result->missed > 0u)
        log_line(b, BP_LOG_WARNING, "diag: register 41 of a servo did not read back; nothing written");
    memset(m, 0, sizeof *m);
    m->type = BP_TYPE_DIAG_RESULT;
    m->u.diag_result = *result;
    lock(b);
    if (b->session_active) send_locked(b, m);
    unlock(b);
}

void bp_board_bus_tick(bp_board_t *b)
{
    bp_diag_bus_timing_t req;
    bp_diag_result_t result;
    uint8_t start = 0, active, probed;
    int ok;

    bp_bus_count(b->hal); /* every tick is progress, a BUS_SILENT one too (FW-3; core/monitor.h) */
    lock(b);
    probed = b->probed;
    if (probed && b->diag_pending) {
        req = b->diag_request;
        b->diag_pending = 0;
        b->diag_active = 1;
        start = 1;
    }
    active = b->diag_active;
    ok = b->probe.probe_code == BP_PROBE_OK;
    unlock(b);

    if (!probed) {
        probe_now(b);
        if (b->hooks) b->hooks->cycle(b->hooks->ctx); /* the kernel takes the probe's verdict */
        return;
    }
    if (start && bp_diag_begin(&b->diag, b->hal, &req, &result)) {
        end_run(b, &result);
        return;
    }
    if (active) {
        if (bp_diag_tick(&b->diag, b->hal, &result)) end_run(b, &result);
        return;
    }
    if (b->hooks) {
        b->hooks->cycle(b->hooks->ctx); /* the kernel's cycle (it re-probes a faulty arm itself) */
        return;
    }
    if (!ok && b->hal->now_us(b->hal->ctx) - b->probed_at_us >= BP_PROBE_RETRY_US) probe_now(b);
}

void bp_board_set_hooks(bp_board_t *b, const bp_board_hooks_t *hooks)
{
    b->hooks = hooks;
}

void bp_board_probe(bp_board_t *b)
{
    probe_now(b);
}

int bp_board_probed(bp_board_t *b)
{
    int probed;
    lock(b);
    probed = b->probed;
    unlock(b);
    return probed;
}

void bp_board_init(bp_board_t *b, const bp_hal_t *hal, const bp_boot_info_t *info)
{
    static const uint8_t flush = 0x00;
    memset(b, 0, sizeof *b);
    b->hal = hal;
    b->info = *info;
    bp_stream_init(&b->rx);
    hal->link_write(hal->ctx, &flush, 1);
}
