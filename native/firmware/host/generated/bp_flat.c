/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 *
 * GENERATED — do not edit. Rendered by native/protocol/render.py from native/protocol/bp_schema.py;
 * change the schema and run render.py (render.py --check fails on any drift).
 */
#include "bp_flat.h"

#include <inttypes.h>
#include <stdio.h>
#include <string.h>

typedef struct {
    char *buf;
    size_t cap;
    size_t len;
    int err;
} bp_flatbuf_t;

static void bp_flat_put(bp_flatbuf_t *b, const char *text, int n)
{
    size_t sep = b->len ? 1u : 0u;
    if (b->err || n < 0 || b->len + sep + (size_t)n + 1u > b->cap) {
        b->err = 1;
        return;
    }
    if (sep) b->buf[b->len++] = ' ';
    memcpy(b->buf + b->len, text, (size_t)n);
    b->len += (size_t)n;
    b->buf[b->len] = '\0';
}

static void bp_flat_u(bp_flatbuf_t *b, uint64_t v)
{
    char t[24];
    bp_flat_put(b, t, snprintf(t, sizeof t, "%" PRIu64, v));
}

static void bp_flat_i(bp_flatbuf_t *b, int64_t v)
{
    char t[24];
    bp_flat_put(b, t, snprintf(t, sizeof t, "%" PRId64, v));
}

static void bp_flat_probe(bp_flatbuf_t *b, const bp_probe_t *m)
{
    size_t i0;
    for (i0 = 0; i0 < 4u; i0++) bp_flat_u(b, m->magic[i0]);
}

static void bp_flat_hello(bp_flatbuf_t *b, const bp_hello_t *m)
{
    bp_flat_u(b, m->proto);
    bp_flat_u(b, m->host_kind);
    bp_flat_u(b, m->session_nonce);
}

static void bp_flat_heartbeat(bp_flatbuf_t *b, const bp_heartbeat_t *m)
{
    bp_flat_u(b, m->session_nonce);
}

static void bp_flat_energise(bp_flatbuf_t *b, const bp_energise_t *m)
{
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->stops);
}

static void bp_flat_torque_off(bp_flatbuf_t *b, const bp_torque_off_t *m)
{
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->mask);
    bp_flat_u(b, m->reserved);
}

static void bp_flat_traj(bp_flatbuf_t *b, const bp_traj_t *m)
{
    size_t i0;
    size_t i1;
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->stops);
    bp_flat_u(b, m->flags);
    bp_flat_u(b, m->purpose);
    bp_flat_u(b, m->start_at_us);
    bp_flat_u(b, m->n);
    for (i0 = 0; i0 < m->n; i0++) {
        bp_flat_u(b, m->points[i0].t_us);
        for (i1 = 0; i1 < 6u; i1++) bp_flat_i(b, m->points[i0].tick[i1]);
    }
}

static void bp_flat_setpoint(bp_flatbuf_t *b, const bp_setpoint_t *m)
{
    size_t i0;
    bp_flat_u(b, m->seq);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_i(b, m->tick[i0]);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_i(b, m->v_ff[i0]);
    bp_flat_u(b, m->span_us);
}

static void bp_flat_mode(bp_flatbuf_t *b, const bp_mode_t *m)
{
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->stops);
    bp_flat_u(b, m->mode);
    bp_flat_u(b, m->reserved);
}

static void bp_flat_stop(bp_flatbuf_t *b, const bp_stop_t *m)
{
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->kind);
    bp_flat_u(b, m->reserved);
}

static void bp_flat_clear_latch(bp_flatbuf_t *b, const bp_clear_latch_t *m)
{
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->stops);
    bp_flat_u(b, m->mask);
}

static void bp_flat_config(bp_flatbuf_t *b, const bp_config_t *m)
{
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->key);
    bp_flat_u(b, m->reserved);
    bp_flat_i(b, m->value);
}

static void bp_flat_prov_challenge(bp_flatbuf_t *b, const bp_prov_challenge_t *m)
{
    bp_flat_u(b, m->cmd_id);
}

static void bp_flat_prov_unlock(bp_flatbuf_t *b, const bp_prov_unlock_t *m)
{
    size_t i0;
    bp_flat_u(b, m->cmd_id);
    for (i0 = 0; i0 < 64u; i0++) bp_flat_u(b, m->sig[i0]);
}

static void bp_flat_passthrough(bp_flatbuf_t *b, const bp_passthrough_t *m)
{
    size_t i0;
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->timeout_ms);
    bp_flat_u(b, m->expected_replies);
    bp_flat_u(b, m->pkt_len);
    for (i0 = 0; i0 < m->pkt_len; i0++) bp_flat_u(b, m->pkt[i0]);
}

static void bp_flat_passthrough_end(bp_flatbuf_t *b, const bp_passthrough_end_t *m)
{
    bp_flat_u(b, m->cmd_id);
}

static void bp_flat_dfu_begin(bp_flatbuf_t *b, const bp_dfu_begin_t *m)
{
    size_t i0;
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->size);
    for (i0 = 0; i0 < 32u; i0++) bp_flat_u(b, m->sha256[i0]);
    bp_flat_u(b, m->build_number);
}

static void bp_flat_dfu_data(bp_flatbuf_t *b, const bp_dfu_data_t *m)
{
    size_t i0;
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->offset);
    bp_flat_u(b, m->len);
    for (i0 = 0; i0 < m->len; i0++) bp_flat_u(b, m->data[i0]);
}

static void bp_flat_dfu_end(bp_flatbuf_t *b, const bp_dfu_end_t *m)
{
    bp_flat_u(b, m->cmd_id);
}

static void bp_flat_reboot(bp_flatbuf_t *b, const bp_reboot_t *m)
{
    bp_flat_u(b, m->cmd_id);
}

static void bp_flat_dfu_confirm(bp_flatbuf_t *b, const bp_dfu_confirm_t *m)
{
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->build_number);
}

static void bp_flat_diag_bus_timing(bp_flatbuf_t *b, const bp_diag_bus_timing_t *m)
{
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->shape);
    bp_flat_u(b, m->reserved);
    bp_flat_u(b, m->cycles);
    bp_flat_u(b, m->period_us);
}

static void bp_flat_diag_echo(bp_flatbuf_t *b, const bp_diag_echo_t *m)
{
    size_t i0;
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->len);
    for (i0 = 0; i0 < m->len; i0++) bp_flat_u(b, m->data[i0]);
}

static void bp_flat_diag_state_ring(bp_flatbuf_t *b, const bp_diag_state_ring_t *m)
{
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->from_index);
    bp_flat_u(b, m->count);
}

static void bp_flat_probe_ack(bp_flatbuf_t *b, const bp_probe_ack_t *m)
{
    size_t i0;
    for (i0 = 0; i0 < 4u; i0++) bp_flat_u(b, m->magic[i0]);
    bp_flat_u(b, m->board_kind);
    bp_flat_u(b, m->proto_min);
    bp_flat_u(b, m->proto_max);
    bp_flat_u(b, m->variant);
    bp_flat_u(b, m->build_number);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_u(b, m->mac[i0]);
}

static void bp_flat_hello_ack(bp_flatbuf_t *b, const bp_hello_ack_t *m)
{
    size_t i0;
    bp_flat_u(b, m->proto_accepted);
    bp_flat_u(b, m->refuse_code);
    bp_flat_u(b, m->session_nonce);
    bp_flat_u(b, m->variant);
    for (i0 = 0; i0 < 16u; i0++) bp_flat_u(b, m->fw_version[i0]);
    for (i0 = 0; i0 < 20u; i0++) bp_flat_u(b, m->git_sha[i0]);
    bp_flat_u(b, m->build_number);
    bp_flat_u(b, m->chip_rev);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_u(b, m->mac[i0]);
    bp_flat_u(b, m->reset_reason);
    bp_flat_u(b, m->boot_count);
    bp_flat_u(b, m->uptime_ms);
    bp_flat_u(b, m->ota_state);
    bp_flat_u(b, m->kernel_state);
    bp_flat_u(b, m->torque_mask);
    bp_flat_u(b, m->probe_code);
    bp_flat_u(b, m->seen_ids);
    bp_flat_u(b, m->n_servos);
    for (i0 = 0; i0 < 6u; i0++) {
        bp_flat_u(b, m->servos[i0].id);
        bp_flat_u(b, m->servos[i0].present);
        bp_flat_u(b, m->servos[i0].model);
        bp_flat_u(b, m->servos[i0].fw_major);
        bp_flat_u(b, m->servos[i0].fw_minor);
        bp_flat_u(b, m->servos[i0].angular_resolution);
        bp_flat_u(b, m->servos[i0].fp_code);
        bp_flat_u(b, m->servos[i0].fp_register);
        bp_flat_u(b, m->servos[i0].fp_read);
        bp_flat_u(b, m->servos[i0].fp_expected);
    }
    bp_flat_u(b, m->boot_id);
    for (i0 = 0; i0 < 8u; i0++) bp_flat_u(b, m->schema_hash[i0]);
    bp_flat_u(b, m->features);
}

static void bp_flat_state(bp_flatbuf_t *b, const bp_state_t *m)
{
    size_t i0;
    bp_flat_u(b, m->board_us);
    bp_flat_u(b, m->cycle);
    bp_flat_u(b, m->kernel_state);
    bp_flat_u(b, m->mode);
    bp_flat_u(b, m->torque_mask);
    bp_flat_u(b, m->latch_mask);
    bp_flat_u(b, m->stops);
    bp_flat_u(b, m->flags);
    bp_flat_u(b, m->missed_mask);
    bp_flat_u(b, m->last_cmd_id);
    bp_flat_u(b, m->queue_free);
    bp_flat_u(b, m->horizon_us);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_i(b, m->pos[i0]);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_i(b, m->vel[i0]);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_i(b, m->load[i0]);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_i(b, m->goal[i0]);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_u(b, m->status[i0]);
    bp_flat_u(b, m->has_onboard);
    if (m->has_onboard) {
        bp_flat_u(b, m->onboard.leader_ok_mask);
        for (i0 = 0; i0 < 6u; i0++) bp_flat_i(b, m->onboard.leader_pos[i0]);
        for (i0 = 0; i0 < 6u; i0++) bp_flat_i(b, m->onboard.action_tick[i0]);
    }
}

static void bp_flat_health(bp_flatbuf_t *b, const bp_health_t *m)
{
    size_t i0;
    bp_flat_u(b, m->board_us);
    for (i0 = 0; i0 < 6u; i0++) {
        bp_flat_u(b, m->servos[i0].voltage_dv);
        bp_flat_u(b, m->servos[i0].temp_c);
        bp_flat_u(b, m->servos[i0].current_raw);
        bp_flat_u(b, m->servos[i0].status);
        bp_flat_u(b, m->servos[i0].torque_enable);
        bp_flat_u(b, m->servos[i0].age_cycles);
    }
    bp_flat_u(b, m->rx_bad_frames);
    bp_flat_u(b, m->bus_corrupt);
    bp_flat_u(b, m->bus_missed);
    bp_flat_u(b, m->cycle_overruns);
    bp_flat_u(b, m->max_cycle_us);
}

static void bp_flat_ack(bp_flatbuf_t *b, const bp_ack_t *m)
{
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->result);
    bp_flat_u(b, m->detail);
}

static void bp_flat_event(bp_flatbuf_t *b, const bp_event_t *m)
{
    size_t i0;
    bp_flat_u(b, m->board_us);
    bp_flat_u(b, m->code);
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->joint_mask);
    bp_flat_u(b, m->reserved);
    for (i0 = 0; i0 < 4u; i0++) bp_flat_i(b, m->data[i0]);
}

static void bp_flat_log(bp_flatbuf_t *b, const bp_log_t *m)
{
    size_t i0;
    bp_flat_u(b, m->level);
    bp_flat_u(b, m->len);
    for (i0 = 0; i0 < m->len; i0++) bp_flat_u(b, m->text[i0]);
}

static void bp_flat_arm_spec(bp_flatbuf_t *b, const bp_arm_spec_t *m)
{
    size_t i0;
    for (i0 = 0; i0 < 8u; i0++) bp_flat_u(b, m->arm_spec_hash[i0]);
}

static void bp_flat_error(bp_flatbuf_t *b, const bp_error_t *m)
{
    bp_flat_u(b, m->code);
    bp_flat_u(b, m->related_type);
    bp_flat_u(b, m->reserved);
    bp_flat_u(b, m->related_cmd_id);
}

static void bp_flat_prov_challenge_ack(bp_flatbuf_t *b, const bp_prov_challenge_ack_t *m)
{
    size_t i0;
    bp_flat_u(b, m->cmd_id);
    for (i0 = 0; i0 < 32u; i0++) bp_flat_u(b, m->nonce[i0]);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_u(b, m->mac[i0]);
    bp_flat_u(b, m->counter);
    bp_flat_u(b, m->expires_in_ms);
}

static void bp_flat_passthrough_reply(bp_flatbuf_t *b, const bp_passthrough_reply_t *m)
{
    size_t i0;
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->n_replies);
    bp_flat_u(b, m->reserved);
    bp_flat_u(b, m->total_len);
    for (i0 = 0; i0 < m->total_len; i0++) bp_flat_u(b, m->bytes[i0]);
}

static void bp_flat_diag_result(bp_flatbuf_t *b, const bp_diag_result_t *m)
{
    size_t i0;
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->shape);
    bp_flat_u(b, m->reserved);
    bp_flat_u(b, m->n);
    for (i0 = 0; i0 < 32u; i0++) bp_flat_u(b, m->hist[i0]);
    bp_flat_u(b, m->p50_us);
    bp_flat_u(b, m->p99_us);
    bp_flat_u(b, m->max_us);
    bp_flat_u(b, m->missed);
    bp_flat_u(b, m->corrupt);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_u(b, m->t_first_byte_median_us[i0]);
}

static void bp_flat_diag_echo_reply(bp_flatbuf_t *b, const bp_diag_echo_reply_t *m)
{
    size_t i0;
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->len);
    for (i0 = 0; i0 < m->len; i0++) bp_flat_u(b, m->data[i0]);
}

static void bp_flat_diag_state_ring_item(bp_flatbuf_t *b, const bp_diag_state_ring_item_t *m)
{
    size_t i0;
    bp_flat_u(b, m->cmd_id);
    bp_flat_u(b, m->index);
    bp_flat_u(b, m->board_us);
    bp_flat_u(b, m->kernel_state);
    bp_flat_u(b, m->mode);
    bp_flat_u(b, m->latch_mask);
    bp_flat_u(b, m->torque_mask);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_i(b, m->pos[i0]);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_i(b, m->goal[i0]);
}

static void bp_flat_diag_currents(bp_flatbuf_t *b, const bp_diag_currents_t *m)
{
    size_t i0;
    bp_flat_u(b, m->board_us);
    bp_flat_u(b, m->cycle);
    for (i0 = 0; i0 < 6u; i0++) bp_flat_i(b, m->current[i0]);
}

int bp_msg_flat(const bp_msg_t *m, char *buf, size_t cap)
{
    bp_flatbuf_t b;
    b.buf = buf;
    b.cap = cap;
    b.len = 0;
    b.err = 0;
    if (cap == 0u) return -1;
    buf[0] = '\0';
    switch (m->type) {
    case BP_TYPE_PROBE: bp_flat_probe(&b, &m->u.probe); break;
    case BP_TYPE_HELLO: bp_flat_hello(&b, &m->u.hello); break;
    case BP_TYPE_HEARTBEAT: bp_flat_heartbeat(&b, &m->u.heartbeat); break;
    case BP_TYPE_ENERGISE: bp_flat_energise(&b, &m->u.energise); break;
    case BP_TYPE_TORQUE_OFF: bp_flat_torque_off(&b, &m->u.torque_off); break;
    case BP_TYPE_TRAJ: bp_flat_traj(&b, &m->u.traj); break;
    case BP_TYPE_SETPOINT: bp_flat_setpoint(&b, &m->u.setpoint); break;
    case BP_TYPE_MODE: bp_flat_mode(&b, &m->u.mode); break;
    case BP_TYPE_STOP: bp_flat_stop(&b, &m->u.stop); break;
    case BP_TYPE_CLEAR_LATCH: bp_flat_clear_latch(&b, &m->u.clear_latch); break;
    case BP_TYPE_CONFIG: bp_flat_config(&b, &m->u.config); break;
    case BP_TYPE_PROV_CHALLENGE: bp_flat_prov_challenge(&b, &m->u.prov_challenge); break;
    case BP_TYPE_PROV_UNLOCK: bp_flat_prov_unlock(&b, &m->u.prov_unlock); break;
    case BP_TYPE_PASSTHROUGH: bp_flat_passthrough(&b, &m->u.passthrough); break;
    case BP_TYPE_PASSTHROUGH_END: bp_flat_passthrough_end(&b, &m->u.passthrough_end); break;
    case BP_TYPE_DFU_BEGIN: bp_flat_dfu_begin(&b, &m->u.dfu_begin); break;
    case BP_TYPE_DFU_DATA: bp_flat_dfu_data(&b, &m->u.dfu_data); break;
    case BP_TYPE_DFU_END: bp_flat_dfu_end(&b, &m->u.dfu_end); break;
    case BP_TYPE_REBOOT: bp_flat_reboot(&b, &m->u.reboot); break;
    case BP_TYPE_DFU_CONFIRM: bp_flat_dfu_confirm(&b, &m->u.dfu_confirm); break;
    case BP_TYPE_DIAG_BUS_TIMING: bp_flat_diag_bus_timing(&b, &m->u.diag_bus_timing); break;
    case BP_TYPE_DIAG_ECHO: bp_flat_diag_echo(&b, &m->u.diag_echo); break;
    case BP_TYPE_DIAG_STATE_RING: bp_flat_diag_state_ring(&b, &m->u.diag_state_ring); break;
    case BP_TYPE_PROBE_ACK: bp_flat_probe_ack(&b, &m->u.probe_ack); break;
    case BP_TYPE_HELLO_ACK: bp_flat_hello_ack(&b, &m->u.hello_ack); break;
    case BP_TYPE_STATE: bp_flat_state(&b, &m->u.state); break;
    case BP_TYPE_HEALTH: bp_flat_health(&b, &m->u.health); break;
    case BP_TYPE_ACK: bp_flat_ack(&b, &m->u.ack); break;
    case BP_TYPE_EVENT: bp_flat_event(&b, &m->u.event); break;
    case BP_TYPE_LOG: bp_flat_log(&b, &m->u.log); break;
    case BP_TYPE_ARM_SPEC: bp_flat_arm_spec(&b, &m->u.arm_spec); break;
    case BP_TYPE_ERROR: bp_flat_error(&b, &m->u.error); break;
    case BP_TYPE_PROV_CHALLENGE_ACK: bp_flat_prov_challenge_ack(&b, &m->u.prov_challenge_ack); break;
    case BP_TYPE_PASSTHROUGH_REPLY: bp_flat_passthrough_reply(&b, &m->u.passthrough_reply); break;
    case BP_TYPE_DIAG_RESULT: bp_flat_diag_result(&b, &m->u.diag_result); break;
    case BP_TYPE_DIAG_ECHO_REPLY: bp_flat_diag_echo_reply(&b, &m->u.diag_echo_reply); break;
    case BP_TYPE_DIAG_STATE_RING_ITEM: bp_flat_diag_state_ring_item(&b, &m->u.diag_state_ring_item); break;
    case BP_TYPE_DIAG_CURRENTS: bp_flat_diag_currents(&b, &m->u.diag_currents); break;
    default: return -1;
    }
    return b.err ? -1 : (int)b.len;
}
