/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 *
 * GENERATED — do not edit. Rendered by native/protocol/render.py from native/protocol/bp_schema.py;
 * change the schema and run render.py (render.py --check fails on any drift).
 */
#include "bp_msgs.h"

#include <string.h>

static uint8_t bp_rd_u8(const uint8_t *p) { return p[0]; }
static uint16_t bp_rd_u16(const uint8_t *p) { return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8)); }
static int16_t bp_rd_i16(const uint8_t *p)
{
    int32_t v = (int32_t)bp_rd_u16(p);
    return (int16_t)(v >= 0x8000 ? v - 0x10000 : v);
}
static uint32_t bp_rd_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static int32_t bp_rd_i32(const uint8_t *p)
{
    uint32_t u = bp_rd_u32(p);
    return u <= 0x7FFFFFFFu ? (int32_t)u : (int32_t)(u - 0x80000000u) - 0x7FFFFFFF - 1;
}
static uint64_t bp_rd_u64(const uint8_t *p)
{
    return (uint64_t)bp_rd_u32(p) | ((uint64_t)bp_rd_u32(p + 4) << 32);
}
static void bp_wr_u8(uint8_t *p, uint8_t v) { p[0] = v; }
static void bp_wr_u16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)(v & 0xFFu); p[1] = (uint8_t)(v >> 8); }
static void bp_wr_i16(uint8_t *p, int16_t v) { bp_wr_u16(p, (uint16_t)v); }
static void bp_wr_u32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)(v >> 24);
}
static void bp_wr_i32(uint8_t *p, int32_t v) { bp_wr_u32(p, (uint32_t)v); }
static void bp_wr_u64(uint8_t *p, uint64_t v)
{
    bp_wr_u32(p, (uint32_t)(v & 0xFFFFFFFFu));
    bp_wr_u32(p + 4, (uint32_t)(v >> 32));
}

const uint8_t bp_schema_hash[8] = BP_SCHEMA_HASH_INIT;

const bp_ack_rule_t bp_ack_rules[] = {
    {BP_TYPE_ENERGISE, 10u, 0u, 100u},
    {BP_TYPE_TORQUE_OFF, 10u, 0u, 100u},
    {BP_TYPE_TRAJ, 10u, 0u, 100u},
    {BP_TYPE_MODE, 10u, 0u, 100u},
    {BP_TYPE_STOP, 10u, 0u, 100u},
    {BP_TYPE_CLEAR_LATCH, 10u, 0u, 100u},
    {BP_TYPE_CONFIG, 10u, 0u, 100u},
    {BP_TYPE_PROV_CHALLENGE, 2u, 0u, 1000u},
    {BP_TYPE_PROV_UNLOCK, 2u, 0u, 3000u},
    {BP_TYPE_PASSTHROUGH, 2u, 1u, 100u},
    {BP_TYPE_PASSTHROUGH_END, 10u, 0u, 100u},
    {BP_TYPE_DFU_BEGIN, 2u, 0u, 5000u},
    {BP_TYPE_DFU_DATA, 2u, 0u, 2000u},
    {BP_TYPE_DFU_END, 2u, 0u, 5000u},
    {BP_TYPE_REBOOT, 2u, 0u, 1000u},
    {BP_TYPE_DFU_CONFIRM, 2u, 0u, 1000u},
    {BP_TYPE_DIAG_BUS_TIMING, 10u, 0u, 100u},
    {BP_TYPE_DIAG_ECHO, 10u, 0u, 100u},
    {BP_TYPE_DIAG_STATE_RING, 10u, 0u, 100u},
};
const size_t bp_ack_rules_count = sizeof bp_ack_rules / sizeof bp_ack_rules[0];

const uint8_t bp_msg_types[] = {
    BP_TYPE_PROBE,
    BP_TYPE_HELLO,
    BP_TYPE_HEARTBEAT,
    BP_TYPE_ENERGISE,
    BP_TYPE_TORQUE_OFF,
    BP_TYPE_TRAJ,
    BP_TYPE_SETPOINT,
    BP_TYPE_MODE,
    BP_TYPE_STOP,
    BP_TYPE_CLEAR_LATCH,
    BP_TYPE_CONFIG,
    BP_TYPE_PROV_CHALLENGE,
    BP_TYPE_PROV_UNLOCK,
    BP_TYPE_PASSTHROUGH,
    BP_TYPE_PASSTHROUGH_END,
    BP_TYPE_DFU_BEGIN,
    BP_TYPE_DFU_DATA,
    BP_TYPE_DFU_END,
    BP_TYPE_REBOOT,
    BP_TYPE_DFU_CONFIRM,
    BP_TYPE_DIAG_BUS_TIMING,
    BP_TYPE_DIAG_ECHO,
    BP_TYPE_DIAG_STATE_RING,
    BP_TYPE_PROBE_ACK,
    BP_TYPE_HELLO_ACK,
    BP_TYPE_STATE,
    BP_TYPE_HEALTH,
    BP_TYPE_ACK,
    BP_TYPE_EVENT,
    BP_TYPE_LOG,
    BP_TYPE_ARM_SPEC,
    BP_TYPE_ERROR,
    BP_TYPE_PROV_CHALLENGE_ACK,
    BP_TYPE_PASSTHROUGH_REPLY,
    BP_TYPE_DIAG_RESULT,
    BP_TYPE_DIAG_ECHO_REPLY,
    BP_TYPE_DIAG_STATE_RING_ITEM,
    BP_TYPE_DIAG_CURRENTS,
};
const size_t bp_msg_types_count = sizeof bp_msg_types / sizeof bp_msg_types[0];

int bp_decode_probe(const uint8_t *p, size_t n, bp_probe_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 4u) return BP_MSG_BAD_LENGTH;
    memcpy(m->magic, p + 0, 4u);
    {
        static const uint8_t want[4] = {0x45u, 0x44u, 0x42u, 0x50u};
        if (memcmp(m->magic, want, 4u) != 0) return BP_MSG_BAD_VALUE;
    }
    return BP_MSG_OK;
}

int bp_encode_probe(const bp_probe_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 4u;
    {
        static const uint8_t want[4] = {0x45u, 0x44u, 0x42u, 0x50u};
        if (memcmp(m->magic, want, 4u) != 0) return BP_MSG_BAD_VALUE;
    }
    if (cap < need) return BP_MSG_NO_SPACE;
    memcpy(out + 0, m->magic, 4u);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_hello(const uint8_t *p, size_t n, bp_hello_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 6u) return BP_MSG_BAD_LENGTH;
    m->proto = bp_rd_u8(p + 0);
    m->host_kind = bp_rd_u8(p + 1);
    m->session_nonce = bp_rd_u32(p + 2);
    return BP_MSG_OK;
}

int bp_encode_hello(const bp_hello_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 6u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u8(out + 0, m->proto);
    bp_wr_u8(out + 1, m->host_kind);
    bp_wr_u32(out + 2, m->session_nonce);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_heartbeat(const uint8_t *p, size_t n, bp_heartbeat_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 4u) return BP_MSG_BAD_LENGTH;
    m->session_nonce = bp_rd_u32(p + 0);
    return BP_MSG_OK;
}

int bp_encode_heartbeat(const bp_heartbeat_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 4u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->session_nonce);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_energise(const uint8_t *p, size_t n, bp_energise_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 8u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->stops = bp_rd_u32(p + 4);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_energise(const bp_energise_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 8u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u32(out + 4, m->stops);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_torque_off(const uint8_t *p, size_t n, bp_torque_off_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 6u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->mask = bp_rd_u8(p + 4);
    m->reserved = bp_rd_u8(p + 5);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_torque_off(const bp_torque_off_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 6u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u8(out + 4, m->mask);
    bp_wr_u8(out + 5, m->reserved);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_traj(const uint8_t *p, size_t n, bp_traj_t *m)
{
    size_t i0;
    size_t i1;
    memset(m, 0, sizeof *m);
    if (n < 20u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->stops = bp_rd_u32(p + 4);
    m->flags = bp_rd_u8(p + 8);
    m->purpose = bp_rd_u8(p + 9);
    m->start_at_us = bp_rd_u64(p + 10);
    m->n = bp_rd_u16(p + 18);
    if (m->n < 1u || m->n > 60u) return BP_MSG_BAD_VALUE;
    if (n != 20u + (size_t)m->n * 16u) return BP_MSG_BAD_LENGTH;
    for (i0 = 0; i0 < m->n; i0++) {
        m->points[i0].t_us = bp_rd_u32(p + 20 + 16u * i0);
        for (i1 = 0; i1 < 6u; i1++) m->points[i0].tick[i1] = bp_rd_i16(p + 20 + 16u * i0 + 4 + 2u * i1);
    }
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_traj(const bp_traj_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    size_t i0;
    size_t i1;
    if (m->n < 1u || m->n > 60u) return BP_MSG_BAD_VALUE;
    need = 20u + (size_t)m->n * 16u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u32(out + 4, m->stops);
    bp_wr_u8(out + 8, m->flags);
    bp_wr_u8(out + 9, m->purpose);
    bp_wr_u64(out + 10, m->start_at_us);
    bp_wr_u16(out + 18, m->n);
    for (i0 = 0; i0 < m->n; i0++) {
        bp_wr_u32(out + 20 + 16u * i0, m->points[i0].t_us);
        for (i1 = 0; i1 < 6u; i1++) bp_wr_i16(out + 20 + 16u * i0 + 4 + 2u * i1, m->points[i0].tick[i1]);
    }
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_setpoint(const uint8_t *p, size_t n, bp_setpoint_t *m)
{
    size_t i0;
    memset(m, 0, sizeof *m);
    if (n != 32u) return BP_MSG_BAD_LENGTH;
    m->seq = bp_rd_u32(p + 0);
    for (i0 = 0; i0 < 6u; i0++) m->tick[i0] = bp_rd_i16(p + 4 + 2u * i0);
    for (i0 = 0; i0 < 6u; i0++) m->v_ff[i0] = bp_rd_i16(p + 16 + 2u * i0);
    m->span_us = bp_rd_u32(p + 28);
    return BP_MSG_OK;
}

int bp_encode_setpoint(const bp_setpoint_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    size_t i0;
    need = 32u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->seq);
    for (i0 = 0; i0 < 6u; i0++) bp_wr_i16(out + 4 + 2u * i0, m->tick[i0]);
    for (i0 = 0; i0 < 6u; i0++) bp_wr_i16(out + 16 + 2u * i0, m->v_ff[i0]);
    bp_wr_u32(out + 28, m->span_us);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_mode(const uint8_t *p, size_t n, bp_mode_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 10u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->stops = bp_rd_u32(p + 4);
    m->mode = bp_rd_u8(p + 8);
    m->reserved = bp_rd_u8(p + 9);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_mode(const bp_mode_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 10u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u32(out + 4, m->stops);
    bp_wr_u8(out + 8, m->mode);
    bp_wr_u8(out + 9, m->reserved);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_stop(const uint8_t *p, size_t n, bp_stop_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 6u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->kind = bp_rd_u8(p + 4);
    m->reserved = bp_rd_u8(p + 5);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_stop(const bp_stop_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 6u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u8(out + 4, m->kind);
    bp_wr_u8(out + 5, m->reserved);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_clear_latch(const uint8_t *p, size_t n, bp_clear_latch_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 10u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->stops = bp_rd_u32(p + 4);
    m->mask = bp_rd_u16(p + 8);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_clear_latch(const bp_clear_latch_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 10u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u32(out + 4, m->stops);
    bp_wr_u16(out + 8, m->mask);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_config(const uint8_t *p, size_t n, bp_config_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 10u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->key = bp_rd_u8(p + 4);
    m->reserved = bp_rd_u8(p + 5);
    m->value = bp_rd_i32(p + 6);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_config(const bp_config_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 10u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u8(out + 4, m->key);
    bp_wr_u8(out + 5, m->reserved);
    bp_wr_i32(out + 6, m->value);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_prov_challenge(const uint8_t *p, size_t n, bp_prov_challenge_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 4u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_prov_challenge(const bp_prov_challenge_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 4u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_prov_unlock(const uint8_t *p, size_t n, bp_prov_unlock_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 68u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    memcpy(m->sig, p + 4, 64u);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_prov_unlock(const bp_prov_unlock_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 68u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    memcpy(out + 4, m->sig, 64u);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_passthrough(const uint8_t *p, size_t n, bp_passthrough_t *m)
{
    memset(m, 0, sizeof *m);
    if (n < 8u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->timeout_ms = bp_rd_u16(p + 4);
    m->expected_replies = bp_rd_u8(p + 6);
    m->pkt_len = bp_rd_u8(p + 7);
    if (m->pkt_len > 250u) return BP_MSG_BAD_VALUE;
    if (n != 8u + (size_t)m->pkt_len * 1u) return BP_MSG_BAD_LENGTH;
    if (m->pkt_len > 0u) memcpy(m->pkt, p + 8, m->pkt_len);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_passthrough(const bp_passthrough_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    if (m->pkt_len > 250u) return BP_MSG_BAD_VALUE;
    need = 8u + (size_t)m->pkt_len * 1u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u16(out + 4, m->timeout_ms);
    bp_wr_u8(out + 6, m->expected_replies);
    bp_wr_u8(out + 7, m->pkt_len);
    if (m->pkt_len > 0u) memcpy(out + 8, m->pkt, m->pkt_len);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_passthrough_end(const uint8_t *p, size_t n, bp_passthrough_end_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 4u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_passthrough_end(const bp_passthrough_end_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 4u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_dfu_begin(const uint8_t *p, size_t n, bp_dfu_begin_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 44u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->size = bp_rd_u32(p + 4);
    memcpy(m->sha256, p + 8, 32u);
    m->build_number = bp_rd_u32(p + 40);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_dfu_begin(const bp_dfu_begin_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 44u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u32(out + 4, m->size);
    memcpy(out + 8, m->sha256, 32u);
    bp_wr_u32(out + 40, m->build_number);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_dfu_data(const uint8_t *p, size_t n, bp_dfu_data_t *m)
{
    memset(m, 0, sizeof *m);
    if (n < 10u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->offset = bp_rd_u32(p + 4);
    m->len = bp_rd_u16(p + 8);
    if (m->len < 1u || m->len > 512u) return BP_MSG_BAD_VALUE;
    if (n != 10u + (size_t)m->len * 1u) return BP_MSG_BAD_LENGTH;
    if (m->len > 0u) memcpy(m->data, p + 10, m->len);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if ((m->offset % 512u) != 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_dfu_data(const bp_dfu_data_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    if (m->len < 1u || m->len > 512u) return BP_MSG_BAD_VALUE;
    need = 10u + (size_t)m->len * 1u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if ((m->offset % 512u) != 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u32(out + 4, m->offset);
    bp_wr_u16(out + 8, m->len);
    if (m->len > 0u) memcpy(out + 10, m->data, m->len);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_dfu_end(const uint8_t *p, size_t n, bp_dfu_end_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 4u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_dfu_end(const bp_dfu_end_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 4u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_reboot(const uint8_t *p, size_t n, bp_reboot_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 4u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_reboot(const bp_reboot_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 4u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_dfu_confirm(const uint8_t *p, size_t n, bp_dfu_confirm_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 8u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->build_number = bp_rd_u32(p + 4);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_dfu_confirm(const bp_dfu_confirm_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 8u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u32(out + 4, m->build_number);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_diag_bus_timing(const uint8_t *p, size_t n, bp_diag_bus_timing_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 12u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->shape = bp_rd_u8(p + 4);
    m->reserved = bp_rd_u8(p + 5);
    m->cycles = bp_rd_u16(p + 6);
    m->period_us = bp_rd_u32(p + 8);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_diag_bus_timing(const bp_diag_bus_timing_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 12u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u8(out + 4, m->shape);
    bp_wr_u8(out + 5, m->reserved);
    bp_wr_u16(out + 6, m->cycles);
    bp_wr_u32(out + 8, m->period_us);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_diag_echo(const uint8_t *p, size_t n, bp_diag_echo_t *m)
{
    memset(m, 0, sizeof *m);
    if (n < 5u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->len = bp_rd_u8(p + 4);
    if (m->len > 64u) return BP_MSG_BAD_VALUE;
    if (n != 5u + (size_t)m->len * 1u) return BP_MSG_BAD_LENGTH;
    if (m->len > 0u) memcpy(m->data, p + 5, m->len);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_diag_echo(const bp_diag_echo_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    if (m->len > 64u) return BP_MSG_BAD_VALUE;
    need = 5u + (size_t)m->len * 1u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u8(out + 4, m->len);
    if (m->len > 0u) memcpy(out + 5, m->data, m->len);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_diag_state_ring(const uint8_t *p, size_t n, bp_diag_state_ring_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 8u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->from_index = bp_rd_u16(p + 4);
    m->count = bp_rd_u16(p + 6);
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    return BP_MSG_OK;
}

int bp_encode_diag_state_ring(const bp_diag_state_ring_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 8u;
    if (m->cmd_id == 0u) return BP_MSG_BAD_VALUE;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u16(out + 4, m->from_index);
    bp_wr_u16(out + 6, m->count);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_probe_ack(const uint8_t *p, size_t n, bp_probe_ack_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 18u) return BP_MSG_BAD_LENGTH;
    memcpy(m->magic, p + 0, 4u);
    m->board_kind = bp_rd_u8(p + 4);
    m->proto_min = bp_rd_u8(p + 5);
    m->proto_max = bp_rd_u8(p + 6);
    m->variant = bp_rd_u8(p + 7);
    m->build_number = bp_rd_u32(p + 8);
    memcpy(m->mac, p + 12, 6u);
    {
        static const uint8_t want[4] = {0x45u, 0x44u, 0x42u, 0x41u};
        if (memcmp(m->magic, want, 4u) != 0) return BP_MSG_BAD_VALUE;
    }
    return BP_MSG_OK;
}

int bp_encode_probe_ack(const bp_probe_ack_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 18u;
    {
        static const uint8_t want[4] = {0x45u, 0x44u, 0x42u, 0x41u};
        if (memcmp(m->magic, want, 4u) != 0) return BP_MSG_BAD_VALUE;
    }
    if (cap < need) return BP_MSG_NO_SPACE;
    memcpy(out + 0, m->magic, 4u);
    bp_wr_u8(out + 4, m->board_kind);
    bp_wr_u8(out + 5, m->proto_min);
    bp_wr_u8(out + 6, m->proto_max);
    bp_wr_u8(out + 7, m->variant);
    bp_wr_u32(out + 8, m->build_number);
    memcpy(out + 12, m->mac, 6u);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_hello_ack(const uint8_t *p, size_t n, bp_hello_ack_t *m)
{
    size_t i0;
    memset(m, 0, sizeof *m);
    if (n < 175u) return BP_MSG_BAD_LENGTH;
    m->proto_accepted = bp_rd_u8(p + 0);
    m->refuse_code = bp_rd_u16(p + 1);
    m->session_nonce = bp_rd_u32(p + 3);
    m->variant = bp_rd_u8(p + 7);
    memcpy(m->fw_version, p + 8, 16u);
    memcpy(m->git_sha, p + 24, 20u);
    m->build_number = bp_rd_u32(p + 44);
    m->chip_rev = bp_rd_u16(p + 48);
    memcpy(m->mac, p + 50, 6u);
    m->reset_reason = bp_rd_u8(p + 56);
    m->boot_count = bp_rd_u32(p + 57);
    m->uptime_ms = bp_rd_u32(p + 61);
    m->ota_state = bp_rd_u8(p + 65);
    m->kernel_state = bp_rd_u8(p + 66);
    m->torque_mask = bp_rd_u8(p + 67);
    m->probe_code = bp_rd_u16(p + 68);
    m->seen_ids = bp_rd_u32(p + 70);
    m->n_servos = bp_rd_u8(p + 74);
    for (i0 = 0; i0 < 6u; i0++) {
        m->servos[i0].id = bp_rd_u8(p + 75 + 14u * i0);
        m->servos[i0].present = bp_rd_u8(p + 75 + 14u * i0 + 1);
        m->servos[i0].model = bp_rd_u16(p + 75 + 14u * i0 + 2);
        m->servos[i0].fw_major = bp_rd_u8(p + 75 + 14u * i0 + 4);
        m->servos[i0].fw_minor = bp_rd_u8(p + 75 + 14u * i0 + 5);
        m->servos[i0].angular_resolution = bp_rd_u8(p + 75 + 14u * i0 + 6);
        m->servos[i0].fp_code = bp_rd_u16(p + 75 + 14u * i0 + 7);
        m->servos[i0].fp_register = bp_rd_u8(p + 75 + 14u * i0 + 9);
        m->servos[i0].fp_read = bp_rd_u16(p + 75 + 14u * i0 + 10);
        m->servos[i0].fp_expected = bp_rd_u16(p + 75 + 14u * i0 + 12);
    }
    m->boot_id = bp_rd_u32(p + 159);
    memcpy(m->schema_hash, p + 163, 8u);
    m->features = bp_rd_u32(p + 171);
    return BP_MSG_OK;
}

int bp_encode_hello_ack(const bp_hello_ack_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    size_t i0;
    need = 175u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u8(out + 0, m->proto_accepted);
    bp_wr_u16(out + 1, m->refuse_code);
    bp_wr_u32(out + 3, m->session_nonce);
    bp_wr_u8(out + 7, m->variant);
    memcpy(out + 8, m->fw_version, 16u);
    memcpy(out + 24, m->git_sha, 20u);
    bp_wr_u32(out + 44, m->build_number);
    bp_wr_u16(out + 48, m->chip_rev);
    memcpy(out + 50, m->mac, 6u);
    bp_wr_u8(out + 56, m->reset_reason);
    bp_wr_u32(out + 57, m->boot_count);
    bp_wr_u32(out + 61, m->uptime_ms);
    bp_wr_u8(out + 65, m->ota_state);
    bp_wr_u8(out + 66, m->kernel_state);
    bp_wr_u8(out + 67, m->torque_mask);
    bp_wr_u16(out + 68, m->probe_code);
    bp_wr_u32(out + 70, m->seen_ids);
    bp_wr_u8(out + 74, m->n_servos);
    for (i0 = 0; i0 < 6u; i0++) {
        bp_wr_u8(out + 75 + 14u * i0, m->servos[i0].id);
        bp_wr_u8(out + 75 + 14u * i0 + 1, m->servos[i0].present);
        bp_wr_u16(out + 75 + 14u * i0 + 2, m->servos[i0].model);
        bp_wr_u8(out + 75 + 14u * i0 + 4, m->servos[i0].fw_major);
        bp_wr_u8(out + 75 + 14u * i0 + 5, m->servos[i0].fw_minor);
        bp_wr_u8(out + 75 + 14u * i0 + 6, m->servos[i0].angular_resolution);
        bp_wr_u16(out + 75 + 14u * i0 + 7, m->servos[i0].fp_code);
        bp_wr_u8(out + 75 + 14u * i0 + 9, m->servos[i0].fp_register);
        bp_wr_u16(out + 75 + 14u * i0 + 10, m->servos[i0].fp_read);
        bp_wr_u16(out + 75 + 14u * i0 + 12, m->servos[i0].fp_expected);
    }
    bp_wr_u32(out + 159, m->boot_id);
    memcpy(out + 163, m->schema_hash, 8u);
    bp_wr_u32(out + 171, m->features);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_state(const uint8_t *p, size_t n, bp_state_t *m)
{
    size_t i0;
    memset(m, 0, sizeof *m);
    if (n < 87u) return BP_MSG_BAD_LENGTH;
    m->board_us = bp_rd_u64(p + 0);
    m->cycle = bp_rd_u32(p + 8);
    m->kernel_state = bp_rd_u8(p + 12);
    m->mode = bp_rd_u8(p + 13);
    m->torque_mask = bp_rd_u8(p + 14);
    m->latch_mask = bp_rd_u16(p + 15);
    m->stops = bp_rd_u32(p + 17);
    m->flags = bp_rd_u8(p + 21);
    m->missed_mask = bp_rd_u8(p + 22);
    m->last_cmd_id = bp_rd_u32(p + 23);
    m->queue_free = bp_rd_u16(p + 27);
    m->horizon_us = bp_rd_u32(p + 29);
    for (i0 = 0; i0 < 6u; i0++) m->pos[i0] = bp_rd_i16(p + 33 + 2u * i0);
    for (i0 = 0; i0 < 6u; i0++) m->vel[i0] = bp_rd_i16(p + 45 + 2u * i0);
    for (i0 = 0; i0 < 6u; i0++) m->load[i0] = bp_rd_i16(p + 57 + 2u * i0);
    for (i0 = 0; i0 < 6u; i0++) m->goal[i0] = bp_rd_i16(p + 69 + 2u * i0);
    for (i0 = 0; i0 < 6u; i0++) m->status[i0] = bp_rd_u8(p + 81 + 1u * i0);
    if (n >= 112u) {
        m->has_onboard = 1;
        m->onboard.leader_ok_mask = bp_rd_u8(p + 87);
        for (i0 = 0; i0 < 6u; i0++) m->onboard.leader_pos[i0] = bp_rd_i16(p + 88 + 2u * i0);
        for (i0 = 0; i0 < 6u; i0++) m->onboard.action_tick[i0] = bp_rd_i16(p + 100 + 2u * i0);
    }
    return BP_MSG_OK;
}

int bp_encode_state(const bp_state_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    size_t i0;
    need = m->has_onboard ? 112u : 87u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u64(out + 0, m->board_us);
    bp_wr_u32(out + 8, m->cycle);
    bp_wr_u8(out + 12, m->kernel_state);
    bp_wr_u8(out + 13, m->mode);
    bp_wr_u8(out + 14, m->torque_mask);
    bp_wr_u16(out + 15, m->latch_mask);
    bp_wr_u32(out + 17, m->stops);
    bp_wr_u8(out + 21, m->flags);
    bp_wr_u8(out + 22, m->missed_mask);
    bp_wr_u32(out + 23, m->last_cmd_id);
    bp_wr_u16(out + 27, m->queue_free);
    bp_wr_u32(out + 29, m->horizon_us);
    for (i0 = 0; i0 < 6u; i0++) bp_wr_i16(out + 33 + 2u * i0, m->pos[i0]);
    for (i0 = 0; i0 < 6u; i0++) bp_wr_i16(out + 45 + 2u * i0, m->vel[i0]);
    for (i0 = 0; i0 < 6u; i0++) bp_wr_i16(out + 57 + 2u * i0, m->load[i0]);
    for (i0 = 0; i0 < 6u; i0++) bp_wr_i16(out + 69 + 2u * i0, m->goal[i0]);
    for (i0 = 0; i0 < 6u; i0++) bp_wr_u8(out + 81 + 1u * i0, m->status[i0]);
    if (m->has_onboard) {
        bp_wr_u8(out + 87, m->onboard.leader_ok_mask);
        for (i0 = 0; i0 < 6u; i0++) bp_wr_i16(out + 88 + 2u * i0, m->onboard.leader_pos[i0]);
        for (i0 = 0; i0 < 6u; i0++) bp_wr_i16(out + 100 + 2u * i0, m->onboard.action_tick[i0]);
    }
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_health(const uint8_t *p, size_t n, bp_health_t *m)
{
    size_t i0;
    memset(m, 0, sizeof *m);
    if (n < 66u) return BP_MSG_BAD_LENGTH;
    m->board_us = bp_rd_u64(p + 0);
    for (i0 = 0; i0 < 6u; i0++) {
        m->servos[i0].voltage_dv = bp_rd_u8(p + 8 + 8u * i0);
        m->servos[i0].temp_c = bp_rd_u8(p + 8 + 8u * i0 + 1);
        m->servos[i0].current_raw = bp_rd_u16(p + 8 + 8u * i0 + 2);
        m->servos[i0].status = bp_rd_u8(p + 8 + 8u * i0 + 4);
        m->servos[i0].torque_enable = bp_rd_u8(p + 8 + 8u * i0 + 5);
        m->servos[i0].age_cycles = bp_rd_u16(p + 8 + 8u * i0 + 6);
    }
    m->rx_bad_frames = bp_rd_u16(p + 56);
    m->bus_corrupt = bp_rd_u16(p + 58);
    m->bus_missed = bp_rd_u16(p + 60);
    m->cycle_overruns = bp_rd_u16(p + 62);
    m->max_cycle_us = bp_rd_u16(p + 64);
    return BP_MSG_OK;
}

int bp_encode_health(const bp_health_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    size_t i0;
    need = 66u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u64(out + 0, m->board_us);
    for (i0 = 0; i0 < 6u; i0++) {
        bp_wr_u8(out + 8 + 8u * i0, m->servos[i0].voltage_dv);
        bp_wr_u8(out + 8 + 8u * i0 + 1, m->servos[i0].temp_c);
        bp_wr_u16(out + 8 + 8u * i0 + 2, m->servos[i0].current_raw);
        bp_wr_u8(out + 8 + 8u * i0 + 4, m->servos[i0].status);
        bp_wr_u8(out + 8 + 8u * i0 + 5, m->servos[i0].torque_enable);
        bp_wr_u16(out + 8 + 8u * i0 + 6, m->servos[i0].age_cycles);
    }
    bp_wr_u16(out + 56, m->rx_bad_frames);
    bp_wr_u16(out + 58, m->bus_corrupt);
    bp_wr_u16(out + 60, m->bus_missed);
    bp_wr_u16(out + 62, m->cycle_overruns);
    bp_wr_u16(out + 64, m->max_cycle_us);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_ack(const uint8_t *p, size_t n, bp_ack_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 8u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->result = bp_rd_u16(p + 4);
    m->detail = bp_rd_u16(p + 6);
    return BP_MSG_OK;
}

int bp_encode_ack(const bp_ack_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 8u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u16(out + 4, m->result);
    bp_wr_u16(out + 6, m->detail);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_event(const uint8_t *p, size_t n, bp_event_t *m)
{
    size_t i0;
    memset(m, 0, sizeof *m);
    if (n < 32u) return BP_MSG_BAD_LENGTH;
    m->board_us = bp_rd_u64(p + 0);
    m->code = bp_rd_u16(p + 8);
    m->cmd_id = bp_rd_u32(p + 10);
    m->joint_mask = bp_rd_u8(p + 14);
    m->reserved = bp_rd_u8(p + 15);
    for (i0 = 0; i0 < 4u; i0++) m->data[i0] = bp_rd_i32(p + 16 + 4u * i0);
    return BP_MSG_OK;
}

int bp_encode_event(const bp_event_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    size_t i0;
    need = 32u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u64(out + 0, m->board_us);
    bp_wr_u16(out + 8, m->code);
    bp_wr_u32(out + 10, m->cmd_id);
    bp_wr_u8(out + 14, m->joint_mask);
    bp_wr_u8(out + 15, m->reserved);
    for (i0 = 0; i0 < 4u; i0++) bp_wr_i32(out + 16 + 4u * i0, m->data[i0]);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_log(const uint8_t *p, size_t n, bp_log_t *m)
{
    memset(m, 0, sizeof *m);
    if (n < 2u) return BP_MSG_BAD_LENGTH;
    m->level = bp_rd_u8(p + 0);
    m->len = bp_rd_u8(p + 1);
    if (m->len > 200u) return BP_MSG_BAD_VALUE;
    if (n != 2u + (size_t)m->len * 1u) return BP_MSG_BAD_LENGTH;
    if (m->len > 0u) memcpy(m->text, p + 2, m->len);
    return BP_MSG_OK;
}

int bp_encode_log(const bp_log_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    if (m->len > 200u) return BP_MSG_BAD_VALUE;
    need = 2u + (size_t)m->len * 1u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u8(out + 0, m->level);
    bp_wr_u8(out + 1, m->len);
    if (m->len > 0u) memcpy(out + 2, m->text, m->len);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_arm_spec(const uint8_t *p, size_t n, bp_arm_spec_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 8u) return BP_MSG_BAD_LENGTH;
    memcpy(m->arm_spec_hash, p + 0, 8u);
    return BP_MSG_OK;
}

int bp_encode_arm_spec(const bp_arm_spec_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 8u;
    if (cap < need) return BP_MSG_NO_SPACE;
    memcpy(out + 0, m->arm_spec_hash, 8u);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_error(const uint8_t *p, size_t n, bp_error_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 8u) return BP_MSG_BAD_LENGTH;
    m->code = bp_rd_u16(p + 0);
    m->related_type = bp_rd_u8(p + 2);
    m->reserved = bp_rd_u8(p + 3);
    m->related_cmd_id = bp_rd_u32(p + 4);
    return BP_MSG_OK;
}

int bp_encode_error(const bp_error_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 8u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u16(out + 0, m->code);
    bp_wr_u8(out + 2, m->related_type);
    bp_wr_u8(out + 3, m->reserved);
    bp_wr_u32(out + 4, m->related_cmd_id);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_prov_challenge_ack(const uint8_t *p, size_t n, bp_prov_challenge_ack_t *m)
{
    memset(m, 0, sizeof *m);
    if (n != 48u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    memcpy(m->nonce, p + 4, 32u);
    memcpy(m->mac, p + 36, 6u);
    m->counter = bp_rd_u32(p + 42);
    m->expires_in_ms = bp_rd_u16(p + 46);
    return BP_MSG_OK;
}

int bp_encode_prov_challenge_ack(const bp_prov_challenge_ack_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    need = 48u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    memcpy(out + 4, m->nonce, 32u);
    memcpy(out + 36, m->mac, 6u);
    bp_wr_u32(out + 42, m->counter);
    bp_wr_u16(out + 46, m->expires_in_ms);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_passthrough_reply(const uint8_t *p, size_t n, bp_passthrough_reply_t *m)
{
    memset(m, 0, sizeof *m);
    if (n < 8u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->n_replies = bp_rd_u8(p + 4);
    m->reserved = bp_rd_u8(p + 5);
    m->total_len = bp_rd_u16(p + 6);
    if (m->total_len > 600u) return BP_MSG_BAD_VALUE;
    if (n != 8u + (size_t)m->total_len * 1u) return BP_MSG_BAD_LENGTH;
    if (m->total_len > 0u) memcpy(m->bytes, p + 8, m->total_len);
    return BP_MSG_OK;
}

int bp_encode_passthrough_reply(const bp_passthrough_reply_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    if (m->total_len > 600u) return BP_MSG_BAD_VALUE;
    need = 8u + (size_t)m->total_len * 1u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u8(out + 4, m->n_replies);
    bp_wr_u8(out + 5, m->reserved);
    bp_wr_u16(out + 6, m->total_len);
    if (m->total_len > 0u) memcpy(out + 8, m->bytes, m->total_len);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_diag_result(const uint8_t *p, size_t n, bp_diag_result_t *m)
{
    size_t i0;
    memset(m, 0, sizeof *m);
    if (n != 104u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->shape = bp_rd_u8(p + 4);
    m->reserved = bp_rd_u8(p + 5);
    m->n = bp_rd_u16(p + 6);
    for (i0 = 0; i0 < 32u; i0++) m->hist[i0] = bp_rd_u16(p + 8 + 2u * i0);
    m->p50_us = bp_rd_u32(p + 72);
    m->p99_us = bp_rd_u32(p + 76);
    m->max_us = bp_rd_u32(p + 80);
    m->missed = bp_rd_u32(p + 84);
    m->corrupt = bp_rd_u32(p + 88);
    for (i0 = 0; i0 < 6u; i0++) m->t_first_byte_median_us[i0] = bp_rd_u16(p + 92 + 2u * i0);
    return BP_MSG_OK;
}

int bp_encode_diag_result(const bp_diag_result_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    size_t i0;
    need = 104u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u8(out + 4, m->shape);
    bp_wr_u8(out + 5, m->reserved);
    bp_wr_u16(out + 6, m->n);
    for (i0 = 0; i0 < 32u; i0++) bp_wr_u16(out + 8 + 2u * i0, m->hist[i0]);
    bp_wr_u32(out + 72, m->p50_us);
    bp_wr_u32(out + 76, m->p99_us);
    bp_wr_u32(out + 80, m->max_us);
    bp_wr_u32(out + 84, m->missed);
    bp_wr_u32(out + 88, m->corrupt);
    for (i0 = 0; i0 < 6u; i0++) bp_wr_u16(out + 92 + 2u * i0, m->t_first_byte_median_us[i0]);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_diag_echo_reply(const uint8_t *p, size_t n, bp_diag_echo_reply_t *m)
{
    memset(m, 0, sizeof *m);
    if (n < 5u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->len = bp_rd_u8(p + 4);
    if (m->len > 64u) return BP_MSG_BAD_VALUE;
    if (n != 5u + (size_t)m->len * 1u) return BP_MSG_BAD_LENGTH;
    if (m->len > 0u) memcpy(m->data, p + 5, m->len);
    return BP_MSG_OK;
}

int bp_encode_diag_echo_reply(const bp_diag_echo_reply_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    if (m->len > 64u) return BP_MSG_BAD_VALUE;
    need = 5u + (size_t)m->len * 1u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u8(out + 4, m->len);
    if (m->len > 0u) memcpy(out + 5, m->data, m->len);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_diag_state_ring_item(const uint8_t *p, size_t n, bp_diag_state_ring_item_t *m)
{
    size_t i0;
    memset(m, 0, sizeof *m);
    if (n != 43u) return BP_MSG_BAD_LENGTH;
    m->cmd_id = bp_rd_u32(p + 0);
    m->index = bp_rd_u16(p + 4);
    m->board_us = bp_rd_u64(p + 6);
    m->kernel_state = bp_rd_u8(p + 14);
    m->mode = bp_rd_u8(p + 15);
    m->latch_mask = bp_rd_u16(p + 16);
    m->torque_mask = bp_rd_u8(p + 18);
    for (i0 = 0; i0 < 6u; i0++) m->pos[i0] = bp_rd_i16(p + 19 + 2u * i0);
    for (i0 = 0; i0 < 6u; i0++) m->goal[i0] = bp_rd_i16(p + 31 + 2u * i0);
    return BP_MSG_OK;
}

int bp_encode_diag_state_ring_item(const bp_diag_state_ring_item_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    size_t i0;
    need = 43u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u32(out + 0, m->cmd_id);
    bp_wr_u16(out + 4, m->index);
    bp_wr_u64(out + 6, m->board_us);
    bp_wr_u8(out + 14, m->kernel_state);
    bp_wr_u8(out + 15, m->mode);
    bp_wr_u16(out + 16, m->latch_mask);
    bp_wr_u8(out + 18, m->torque_mask);
    for (i0 = 0; i0 < 6u; i0++) bp_wr_i16(out + 19 + 2u * i0, m->pos[i0]);
    for (i0 = 0; i0 < 6u; i0++) bp_wr_i16(out + 31 + 2u * i0, m->goal[i0]);
    *len = need;
    return BP_MSG_OK;
}

int bp_decode_diag_currents(const uint8_t *p, size_t n, bp_diag_currents_t *m)
{
    size_t i0;
    memset(m, 0, sizeof *m);
    if (n != 24u) return BP_MSG_BAD_LENGTH;
    m->board_us = bp_rd_u64(p + 0);
    m->cycle = bp_rd_u32(p + 8);
    for (i0 = 0; i0 < 6u; i0++) m->current[i0] = bp_rd_i16(p + 12 + 2u * i0);
    return BP_MSG_OK;
}

int bp_encode_diag_currents(const bp_diag_currents_t *m, uint8_t *out, size_t cap, size_t *len)
{
    size_t need;
    size_t i0;
    need = 24u;
    if (cap < need) return BP_MSG_NO_SPACE;
    bp_wr_u64(out + 0, m->board_us);
    bp_wr_u32(out + 8, m->cycle);
    for (i0 = 0; i0 < 6u; i0++) bp_wr_i16(out + 12 + 2u * i0, m->current[i0]);
    *len = need;
    return BP_MSG_OK;
}

int bp_msg_decode(uint8_t type, const uint8_t *p, size_t n, bp_msg_t *m)
{
    m->type = type;
    switch (type) {
    case BP_TYPE_PROBE: return bp_decode_probe(p, n, &m->u.probe);
    case BP_TYPE_HELLO: return bp_decode_hello(p, n, &m->u.hello);
    case BP_TYPE_HEARTBEAT: return bp_decode_heartbeat(p, n, &m->u.heartbeat);
    case BP_TYPE_ENERGISE: return bp_decode_energise(p, n, &m->u.energise);
    case BP_TYPE_TORQUE_OFF: return bp_decode_torque_off(p, n, &m->u.torque_off);
    case BP_TYPE_TRAJ: return bp_decode_traj(p, n, &m->u.traj);
    case BP_TYPE_SETPOINT: return bp_decode_setpoint(p, n, &m->u.setpoint);
    case BP_TYPE_MODE: return bp_decode_mode(p, n, &m->u.mode);
    case BP_TYPE_STOP: return bp_decode_stop(p, n, &m->u.stop);
    case BP_TYPE_CLEAR_LATCH: return bp_decode_clear_latch(p, n, &m->u.clear_latch);
    case BP_TYPE_CONFIG: return bp_decode_config(p, n, &m->u.config);
    case BP_TYPE_PROV_CHALLENGE: return bp_decode_prov_challenge(p, n, &m->u.prov_challenge);
    case BP_TYPE_PROV_UNLOCK: return bp_decode_prov_unlock(p, n, &m->u.prov_unlock);
    case BP_TYPE_PASSTHROUGH: return bp_decode_passthrough(p, n, &m->u.passthrough);
    case BP_TYPE_PASSTHROUGH_END: return bp_decode_passthrough_end(p, n, &m->u.passthrough_end);
    case BP_TYPE_DFU_BEGIN: return bp_decode_dfu_begin(p, n, &m->u.dfu_begin);
    case BP_TYPE_DFU_DATA: return bp_decode_dfu_data(p, n, &m->u.dfu_data);
    case BP_TYPE_DFU_END: return bp_decode_dfu_end(p, n, &m->u.dfu_end);
    case BP_TYPE_REBOOT: return bp_decode_reboot(p, n, &m->u.reboot);
    case BP_TYPE_DFU_CONFIRM: return bp_decode_dfu_confirm(p, n, &m->u.dfu_confirm);
    case BP_TYPE_DIAG_BUS_TIMING: return bp_decode_diag_bus_timing(p, n, &m->u.diag_bus_timing);
    case BP_TYPE_DIAG_ECHO: return bp_decode_diag_echo(p, n, &m->u.diag_echo);
    case BP_TYPE_DIAG_STATE_RING: return bp_decode_diag_state_ring(p, n, &m->u.diag_state_ring);
    case BP_TYPE_PROBE_ACK: return bp_decode_probe_ack(p, n, &m->u.probe_ack);
    case BP_TYPE_HELLO_ACK: return bp_decode_hello_ack(p, n, &m->u.hello_ack);
    case BP_TYPE_STATE: return bp_decode_state(p, n, &m->u.state);
    case BP_TYPE_HEALTH: return bp_decode_health(p, n, &m->u.health);
    case BP_TYPE_ACK: return bp_decode_ack(p, n, &m->u.ack);
    case BP_TYPE_EVENT: return bp_decode_event(p, n, &m->u.event);
    case BP_TYPE_LOG: return bp_decode_log(p, n, &m->u.log);
    case BP_TYPE_ARM_SPEC: return bp_decode_arm_spec(p, n, &m->u.arm_spec);
    case BP_TYPE_ERROR: return bp_decode_error(p, n, &m->u.error);
    case BP_TYPE_PROV_CHALLENGE_ACK: return bp_decode_prov_challenge_ack(p, n, &m->u.prov_challenge_ack);
    case BP_TYPE_PASSTHROUGH_REPLY: return bp_decode_passthrough_reply(p, n, &m->u.passthrough_reply);
    case BP_TYPE_DIAG_RESULT: return bp_decode_diag_result(p, n, &m->u.diag_result);
    case BP_TYPE_DIAG_ECHO_REPLY: return bp_decode_diag_echo_reply(p, n, &m->u.diag_echo_reply);
    case BP_TYPE_DIAG_STATE_RING_ITEM: return bp_decode_diag_state_ring_item(p, n, &m->u.diag_state_ring_item);
    case BP_TYPE_DIAG_CURRENTS: return bp_decode_diag_currents(p, n, &m->u.diag_currents);
    default: return BP_MSG_UNKNOWN_TYPE;
    }
}

int bp_msg_encode(const bp_msg_t *m, uint8_t *out, size_t cap, size_t *len)
{
    switch (m->type) {
    case BP_TYPE_PROBE: return bp_encode_probe(&m->u.probe, out, cap, len);
    case BP_TYPE_HELLO: return bp_encode_hello(&m->u.hello, out, cap, len);
    case BP_TYPE_HEARTBEAT: return bp_encode_heartbeat(&m->u.heartbeat, out, cap, len);
    case BP_TYPE_ENERGISE: return bp_encode_energise(&m->u.energise, out, cap, len);
    case BP_TYPE_TORQUE_OFF: return bp_encode_torque_off(&m->u.torque_off, out, cap, len);
    case BP_TYPE_TRAJ: return bp_encode_traj(&m->u.traj, out, cap, len);
    case BP_TYPE_SETPOINT: return bp_encode_setpoint(&m->u.setpoint, out, cap, len);
    case BP_TYPE_MODE: return bp_encode_mode(&m->u.mode, out, cap, len);
    case BP_TYPE_STOP: return bp_encode_stop(&m->u.stop, out, cap, len);
    case BP_TYPE_CLEAR_LATCH: return bp_encode_clear_latch(&m->u.clear_latch, out, cap, len);
    case BP_TYPE_CONFIG: return bp_encode_config(&m->u.config, out, cap, len);
    case BP_TYPE_PROV_CHALLENGE: return bp_encode_prov_challenge(&m->u.prov_challenge, out, cap, len);
    case BP_TYPE_PROV_UNLOCK: return bp_encode_prov_unlock(&m->u.prov_unlock, out, cap, len);
    case BP_TYPE_PASSTHROUGH: return bp_encode_passthrough(&m->u.passthrough, out, cap, len);
    case BP_TYPE_PASSTHROUGH_END: return bp_encode_passthrough_end(&m->u.passthrough_end, out, cap, len);
    case BP_TYPE_DFU_BEGIN: return bp_encode_dfu_begin(&m->u.dfu_begin, out, cap, len);
    case BP_TYPE_DFU_DATA: return bp_encode_dfu_data(&m->u.dfu_data, out, cap, len);
    case BP_TYPE_DFU_END: return bp_encode_dfu_end(&m->u.dfu_end, out, cap, len);
    case BP_TYPE_REBOOT: return bp_encode_reboot(&m->u.reboot, out, cap, len);
    case BP_TYPE_DFU_CONFIRM: return bp_encode_dfu_confirm(&m->u.dfu_confirm, out, cap, len);
    case BP_TYPE_DIAG_BUS_TIMING: return bp_encode_diag_bus_timing(&m->u.diag_bus_timing, out, cap, len);
    case BP_TYPE_DIAG_ECHO: return bp_encode_diag_echo(&m->u.diag_echo, out, cap, len);
    case BP_TYPE_DIAG_STATE_RING: return bp_encode_diag_state_ring(&m->u.diag_state_ring, out, cap, len);
    case BP_TYPE_PROBE_ACK: return bp_encode_probe_ack(&m->u.probe_ack, out, cap, len);
    case BP_TYPE_HELLO_ACK: return bp_encode_hello_ack(&m->u.hello_ack, out, cap, len);
    case BP_TYPE_STATE: return bp_encode_state(&m->u.state, out, cap, len);
    case BP_TYPE_HEALTH: return bp_encode_health(&m->u.health, out, cap, len);
    case BP_TYPE_ACK: return bp_encode_ack(&m->u.ack, out, cap, len);
    case BP_TYPE_EVENT: return bp_encode_event(&m->u.event, out, cap, len);
    case BP_TYPE_LOG: return bp_encode_log(&m->u.log, out, cap, len);
    case BP_TYPE_ARM_SPEC: return bp_encode_arm_spec(&m->u.arm_spec, out, cap, len);
    case BP_TYPE_ERROR: return bp_encode_error(&m->u.error, out, cap, len);
    case BP_TYPE_PROV_CHALLENGE_ACK: return bp_encode_prov_challenge_ack(&m->u.prov_challenge_ack, out, cap, len);
    case BP_TYPE_PASSTHROUGH_REPLY: return bp_encode_passthrough_reply(&m->u.passthrough_reply, out, cap, len);
    case BP_TYPE_DIAG_RESULT: return bp_encode_diag_result(&m->u.diag_result, out, cap, len);
    case BP_TYPE_DIAG_ECHO_REPLY: return bp_encode_diag_echo_reply(&m->u.diag_echo_reply, out, cap, len);
    case BP_TYPE_DIAG_STATE_RING_ITEM: return bp_encode_diag_state_ring_item(&m->u.diag_state_ring_item, out, cap, len);
    case BP_TYPE_DIAG_CURRENTS: return bp_encode_diag_currents(&m->u.diag_currents, out, cap, len);
    default: return BP_MSG_UNKNOWN_TYPE;
    }
}

const char *bp_msg_name(uint8_t type)
{
    switch (type) {
    case BP_TYPE_PROBE: return "PROBE";
    case BP_TYPE_HELLO: return "HELLO";
    case BP_TYPE_HEARTBEAT: return "HEARTBEAT";
    case BP_TYPE_ENERGISE: return "ENERGISE";
    case BP_TYPE_TORQUE_OFF: return "TORQUE_OFF";
    case BP_TYPE_TRAJ: return "TRAJ";
    case BP_TYPE_SETPOINT: return "SETPOINT";
    case BP_TYPE_MODE: return "MODE";
    case BP_TYPE_STOP: return "STOP";
    case BP_TYPE_CLEAR_LATCH: return "CLEAR_LATCH";
    case BP_TYPE_CONFIG: return "CONFIG";
    case BP_TYPE_PROV_CHALLENGE: return "PROV_CHALLENGE";
    case BP_TYPE_PROV_UNLOCK: return "PROV_UNLOCK";
    case BP_TYPE_PASSTHROUGH: return "PASSTHROUGH";
    case BP_TYPE_PASSTHROUGH_END: return "PASSTHROUGH_END";
    case BP_TYPE_DFU_BEGIN: return "DFU_BEGIN";
    case BP_TYPE_DFU_DATA: return "DFU_DATA";
    case BP_TYPE_DFU_END: return "DFU_END";
    case BP_TYPE_REBOOT: return "REBOOT";
    case BP_TYPE_DFU_CONFIRM: return "DFU_CONFIRM";
    case BP_TYPE_DIAG_BUS_TIMING: return "DIAG_BUS_TIMING";
    case BP_TYPE_DIAG_ECHO: return "DIAG_ECHO";
    case BP_TYPE_DIAG_STATE_RING: return "DIAG_STATE_RING";
    case BP_TYPE_PROBE_ACK: return "PROBE_ACK";
    case BP_TYPE_HELLO_ACK: return "HELLO_ACK";
    case BP_TYPE_STATE: return "STATE";
    case BP_TYPE_HEALTH: return "HEALTH";
    case BP_TYPE_ACK: return "ACK";
    case BP_TYPE_EVENT: return "EVENT";
    case BP_TYPE_LOG: return "LOG";
    case BP_TYPE_ARM_SPEC: return "ARM_SPEC";
    case BP_TYPE_ERROR: return "ERROR";
    case BP_TYPE_PROV_CHALLENGE_ACK: return "PROV_CHALLENGE_ACK";
    case BP_TYPE_PASSTHROUGH_REPLY: return "PASSTHROUGH_REPLY";
    case BP_TYPE_DIAG_RESULT: return "DIAG_RESULT";
    case BP_TYPE_DIAG_ECHO_REPLY: return "DIAG_ECHO_REPLY";
    case BP_TYPE_DIAG_STATE_RING_ITEM: return "DIAG_STATE_RING_ITEM";
    case BP_TYPE_DIAG_CURRENTS: return "DIAG_CURRENTS";
    default: return NULL;
    }
}

size_t bp_msg_min_size(uint8_t type)
{
    switch (type) {
    case BP_TYPE_PROBE: return 4u;
    case BP_TYPE_HELLO: return 6u;
    case BP_TYPE_HEARTBEAT: return 4u;
    case BP_TYPE_ENERGISE: return 8u;
    case BP_TYPE_TORQUE_OFF: return 6u;
    case BP_TYPE_TRAJ: return 20u;
    case BP_TYPE_SETPOINT: return 32u;
    case BP_TYPE_MODE: return 10u;
    case BP_TYPE_STOP: return 6u;
    case BP_TYPE_CLEAR_LATCH: return 10u;
    case BP_TYPE_CONFIG: return 10u;
    case BP_TYPE_PROV_CHALLENGE: return 4u;
    case BP_TYPE_PROV_UNLOCK: return 68u;
    case BP_TYPE_PASSTHROUGH: return 8u;
    case BP_TYPE_PASSTHROUGH_END: return 4u;
    case BP_TYPE_DFU_BEGIN: return 44u;
    case BP_TYPE_DFU_DATA: return 10u;
    case BP_TYPE_DFU_END: return 4u;
    case BP_TYPE_REBOOT: return 4u;
    case BP_TYPE_DFU_CONFIRM: return 8u;
    case BP_TYPE_DIAG_BUS_TIMING: return 12u;
    case BP_TYPE_DIAG_ECHO: return 5u;
    case BP_TYPE_DIAG_STATE_RING: return 8u;
    case BP_TYPE_PROBE_ACK: return 18u;
    case BP_TYPE_HELLO_ACK: return 175u;
    case BP_TYPE_STATE: return 87u;
    case BP_TYPE_HEALTH: return 66u;
    case BP_TYPE_ACK: return 8u;
    case BP_TYPE_EVENT: return 32u;
    case BP_TYPE_LOG: return 2u;
    case BP_TYPE_ARM_SPEC: return 8u;
    case BP_TYPE_ERROR: return 8u;
    case BP_TYPE_PROV_CHALLENGE_ACK: return 48u;
    case BP_TYPE_PASSTHROUGH_REPLY: return 8u;
    case BP_TYPE_DIAG_RESULT: return 104u;
    case BP_TYPE_DIAG_ECHO_REPLY: return 5u;
    case BP_TYPE_DIAG_STATE_RING_ITEM: return 43u;
    case BP_TYPE_DIAG_CURRENTS: return 24u;
    default: return 0u;
    }
}

uint32_t bp_ack_deadline_ms(const bp_msg_t *m)
{
    switch (m->type) {
    case BP_TYPE_ENERGISE: return 100u;
    case BP_TYPE_TORQUE_OFF: return 100u;
    case BP_TYPE_TRAJ: return 100u;
    case BP_TYPE_MODE: return 100u;
    case BP_TYPE_STOP: return 100u;
    case BP_TYPE_CLEAR_LATCH: return 100u;
    case BP_TYPE_CONFIG: return 100u;
    case BP_TYPE_PROV_CHALLENGE: return 1000u;
    case BP_TYPE_PROV_UNLOCK: return 3000u;
    case BP_TYPE_PASSTHROUGH: return 100u + (uint32_t)m->u.passthrough.timeout_ms;
    case BP_TYPE_PASSTHROUGH_END: return 100u;
    case BP_TYPE_DFU_BEGIN: return 5000u;
    case BP_TYPE_DFU_DATA: return 2000u;
    case BP_TYPE_DFU_END: return 5000u;
    case BP_TYPE_REBOOT: return 1000u;
    case BP_TYPE_DFU_CONFIRM: return 1000u;
    case BP_TYPE_DIAG_BUS_TIMING: return 100u;
    case BP_TYPE_DIAG_ECHO: return 100u;
    case BP_TYPE_DIAG_STATE_RING: return 100u;
    default: return 0u;
    }
}
