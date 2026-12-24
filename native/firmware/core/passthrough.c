/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The provisioning passthrough; see passthrough.h. */
#include "passthrough.h"

#include <string.h>

#include "busio.h"
#include "generated/bp_codes.h"

static const char k_domain[] = "EDUBOTICS-PROVISION-V1";
#define NONCE 32u
#define MAC_AT NONCE
#define COUNTER_AT (MAC_AT + 6u)
#define DOMAIN_AT (COUNTER_AT + 4u)
_Static_assert(DOMAIN_AT + sizeof k_domain - 1u == BP_PASS_MESSAGE_SIZE, "the signed message's size");
#define REPLY_HEAD 8u /* PASSTHROUGH_REPLY before its bytes */
_Static_assert(REPLY_HEAD + BP_FBUS_OVERHEAD + BP_PASS_READ_MAX <= BP_OUT_PAYLOAD, "a reply must fit its slot");
_Static_assert(BP_PASSTHROUGH_REG40_N == 1, "register 40 takes one value here, 0");

/* ── the link task: the gate ─────────────────────────────────────────────── */
static int64_t now_us(const bp_pass_t *p)
{
    return p->dfu->board->hal->now_us(p->dfu->board->hal->ctx);
}

void bp_pass_init(bp_pass_t *p, bp_dfu_t *d)
{
    memset(p, 0, sizeof *p);
    p->dfu = d;
    p->locked_until_us = BP_PASS_LOCKOUT_US; /* board time begins at 0 with every start */
}

uint16_t bp_pass_state_refusal(uint8_t state, uint8_t torque_mask)
{
    switch (state) {
    case BP_KERNEL_STATE_HOLD: return BP_CODE_NOT_LIMP;
    case BP_KERNEL_STATE_LIMP:
    case BP_KERNEL_STATE_PROVISION_FAULT: return torque_mask ? BP_CODE_NOT_LIMP : BP_RESULT_OK;
    case BP_KERNEL_STATE_PASSTHROUGH: return BP_RESULT_OK;
    default: return BP_CODE_BAD_MODE;
    }
}

uint16_t bp_pass_challenge(bp_pass_t *p, uint32_t cmd_id, uint8_t state, uint8_t torque_mask, bp_prov_challenge_ack_t *out)
{
    bp_board_t *b = p->dfu->board;
    void *ctx = b->hal->ctx;
    uint16_t refusal = bp_pass_state_refusal(state, torque_mask);
    uint32_t counter;
    size_t k;
    if (refusal != BP_RESULT_OK) return refusal;
    if (bp_dfu_unsettled(p->dfu)) return BP_CODE_DFU_UNCONFIRMED; /* the way out of the passthrough is a restart */
    if (now_us(p) < p->locked_until_us || !bp_board_flash_request(b)) return BP_CODE_BUSY;
    p->live = 0;
    counter = ++p->dfu->record.challenges;
    if (!p->dfu->hal->save(ctx, &p->dfu->record)) return BP_CODE_DFU_FLASH;
    /* The counter is in the message by itself, so no two messages are equal whatever the random numbers are; in the
     * nonce it keeps the nonces apart too, should the generator ever say the same thing twice. */
    p->dfu->hal->random(ctx, p->message, NONCE);
    memcpy(p->message + MAC_AT, b->info.mac, 6);
    for (k = 0; k < 4u; k++) {
        p->message[COUNTER_AT + k] = (uint8_t)(counter >> (8u * k));
        p->message[NONCE - 4u + k] ^= p->message[COUNTER_AT + k];
    }
    memcpy(p->message + DOMAIN_AT, k_domain, sizeof k_domain - 1u);
    p->live = 1;
    p->issued_us = now_us(p);
    p->challenge_session = bp_board_link_session(b);
    out->cmd_id = cmd_id;
    memcpy(out->nonce, p->message, NONCE);
    memcpy(out->mac, b->info.mac, 6);
    out->counter = counter;
    out->expires_in_ms = BP_PASS_CHALLENGE_TTL_US / 1000;
    return BP_RESULT_OK;
}

uint16_t bp_pass_unlock(bp_pass_t *p, const bp_prov_unlock_t *m, uint8_t state, uint8_t torque_mask)
{
    bp_board_t *b = p->dfu->board;
    uint16_t refusal = bp_pass_state_refusal(state, torque_mask);
    uint8_t live = p->live;
    if (refusal != BP_RESULT_OK) return refusal;
    if (now_us(p) < p->locked_until_us) return BP_CODE_BUSY;
    p->live = 0; /* one attempt, right or wrong */
    if (!live || p->challenge_session != bp_board_link_session(b) || now_us(p) - p->issued_us >= BP_PASS_CHALLENGE_TTL_US)
        return BP_CODE_CHALLENGE_EXPIRED;
    if (!p->dfu->hal->authority_signed(b->hal->ctx, p->message, sizeof p->message, m->sig)) {
        p->locked_until_us = now_us(p) + BP_PASS_LOCKOUT_US;
        return BP_CODE_BAD_SIGNATURE;
    }
    return BP_RESULT_OK;
}

void bp_pass_asked(bp_pass_t *p, uint32_t cmd_id)
{
    p->unlock_id = cmd_id;
    p->frame_us = now_us(p); /* the ten minutes begin here, should nobody read the answer */
}

void bp_pass_answered(bp_pass_t *p, uint32_t cmd_id, uint16_t result)
{
    if (cmd_id != p->unlock_id || p->unlock_id == 0u) return;
    p->unlock_id = 0;
    if (result != BP_RESULT_OK) return;
    p->open = 1;
    p->session = bp_board_link_session(p->dfu->board);
    p->frame_us = now_us(p);
}

static int unlocked(const bp_pass_t *p)
{
    return p->open && p->session == bp_board_link_session(p->dfu->board);
}

uint16_t bp_pass_packet(bp_pass_t *p, const bp_passthrough_t *m)
{
    if (!unlocked(p)) return BP_CODE_NOT_UNLOCKED;
    p->frame_us = now_us(p);
    if (m->timeout_ms == 0u || m->timeout_ms > BP_PASS_TIMEOUT_MS_MAX || m->expected_replies > 1u) return BP_CODE_OUT_OF_WINDOW;
    return BP_RESULT_OK;
}

uint16_t bp_pass_end(bp_pass_t *p)
{
    if (!unlocked(p)) return BP_CODE_NOT_UNLOCKED;
    p->dfu->board->restart = 1;
    return BP_RESULT_OK;
}

int bp_pass_poll(const bp_pass_t *p, uint8_t state)
{
    return state == BP_KERNEL_STATE_PASSTHROUGH && now_us(p) - p->frame_us >= BP_PASS_SILENCE_US;
}

/* ── the bus task: every byte that goes out ──────────────────────────────── */
uint16_t bp_pass_all_limp(const bp_hal_t *hal, uint32_t seen)
{
    uint8_t id;
    for (id = 1; id <= BP_PROBE_PING_IDS; id++) {
        bp_bus_reply_t reply;
        int attempt, got = -1; /* asked as patiently as the probe asks: a servo fresh from the shop answers late */
        if (!(seen & (1u << (id - 1u)))) continue;
        for (attempt = 0; attempt < 2 && got != 0; attempt++)
            got = bp_bus_read(hal, id, BP_REG_TORQUE_ENABLE, 1, BP_PROBE_TIMEOUT_US, &reply);
        if (got != 0) return BP_CODE_READ;
        if (reply.data[0] != 0u) return BP_CODE_NOT_LIMP;
    }
    return BP_RESULT_OK;
}

static int writable(uint32_t reg)
{
    uint32_t mask = reg < 32u ? BP_PASSTHROUGH_WRITE_MASK_LO : BP_PASSTHROUGH_WRITE_MASK_HI;
    return reg < 64u && (mask >> (reg % 32u) & 1u) != 0u;
}

uint16_t bp_pass_judge(const uint8_t *packet, size_t n, uint16_t *detail)
{
    static const uint8_t reg40[BP_PASSTHROUGH_REG40_N] = BP_PASSTHROUGH_REG40_INIT;
    size_t k;
    *detail = BP_PASS_NO_REGISTER;
    /* one whole instruction packet for one servo: FF FF id len instr params checksum */
    if (n < BP_FBUS_OVERHEAD || packet[0] != 0xFFu || packet[1] != 0xFFu || packet[2] >= BP_FBUS_BROADCAST_ID ||
        packet[3] != n - 4u || bp_fbus_checksum(packet + 2, n - 3u) != packet[n - 1u])
        return BP_CODE_PASSTHROUGH_FORBIDDEN;
    switch (packet[4]) {
    case BP_FBUS_INSTR_PING:
        if (n != BP_FBUS_OVERHEAD) return BP_CODE_PASSTHROUGH_FORBIDDEN;
        break;
    case BP_FBUS_INSTR_READ:
        if (n != BP_FBUS_OVERHEAD + 2u || packet[6] == 0u || packet[6] > BP_PASS_READ_MAX) return BP_CODE_PASSTHROUGH_FORBIDDEN;
        break;
    case BP_FBUS_INSTR_WRITE:
        if (n < BP_FBUS_OVERHEAD + 2u) return BP_CODE_PASSTHROUGH_FORBIDDEN;
        for (k = 6; k < n - 1u; k++) {
            uint32_t reg = (uint32_t)packet[5] + (uint32_t)(k - 6u);
            if (writable(reg) && (reg != BP_REG_TORQUE_ENABLE || packet[k] == reg40[0])) continue;
            *detail = (uint16_t)reg;
            return BP_CODE_PASSTHROUGH_FORBIDDEN;
        }
        break;
    default:
        return BP_CODE_PASSTHROUGH_FORBIDDEN;
    }
    *detail = 0;
    return BP_RESULT_OK;
}

/* One status packet as it came, whole and with a right checksum: its length, or 0. */
static size_t collect(const bp_hal_t *hal, uint8_t *buf, size_t cap, int64_t deadline)
{
    size_t got = 0, need = BP_FBUS_OVERHEAD;
    for (;;) {
        got += hal->bus_recv(hal->ctx, buf + got, need - got, deadline, NULL);
        while (got >= 2u && (buf[0] != 0xFFu || buf[1] != 0xFFu)) memmove(buf, buf + 1, --got); /* hunt the header */
        if (got >= 4u) {
            need = (size_t)buf[3] + 4u;
            if (buf[3] < 2u || need > cap) return 0;
        }
        if (got >= need) return bp_fbus_checksum(buf + 2, got - 3u) == buf[got - 1u] ? got : 0u;
        if (hal->now_us(hal->ctx) >= deadline) return 0;
    }
}

uint16_t bp_pass_run(const bp_hal_t *hal, const bp_passthrough_t *m, bp_passthrough_reply_t *reply, uint16_t *detail)
{
    uint16_t refusal = bp_pass_judge(m->pkt, m->pkt_len, detail);
    int64_t sent;
    size_t n;
    if (refusal != BP_RESULT_OK) return refusal;
    memset(reply, 0, sizeof *reply);
    reply->cmd_id = m->cmd_id;
    sent = bp_bus_send(hal, m->pkt, m->pkt_len);
    if (m->expected_replies == 0u) return BP_RESULT_OK;
    n = collect(hal, reply->bytes, BP_FBUS_OVERHEAD + BP_PASS_READ_MAX, sent + (int64_t)m->timeout_ms * 1000);
    reply->n_replies = n > 0u;
    reply->total_len = (uint16_t)n;
    return BP_RESULT_OK;
}
