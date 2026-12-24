/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The gated provisioning passthrough, for a servo swapped on an assembled kit (spec B, B10; appendix protocol §3.5).
 * Portable C11, <stdint.h> fixed-width types only, no ESP-IDF include.
 *
 * The link task keeps the gate (bp_pass_t): PROV_CHALLENGE answers a nonce that never comes twice, PROV_UNLOCK must
 * bring the provisioning authority's signature over it, once, within a minute; a wrong one locks the gate for 2 s, and
 * so does every start of the board, so that a reset never shortens that. The unlock belongs to the session that asked.
 * The bus task opens it only while every servo the last probe heard reads Torque_Enable 0, and it alone judges and sends each
 * packet (bp_pass_run): PING, READ and WRITE of one servo, a WRITE only inside the registers the provisioning tool
 * writes, register 40 only with 0. Whatever a host sends, nothing else reaches the servo bus. The way out is a restart
 * of the board: PASSTHROUGH_END, REBOOT, or 10 min without a frame.
 */
#ifndef BP_PASSTHROUGH_H
#define BP_PASSTHROUGH_H

#include <stdint.h>

#include "dfu.h"

#define BP_PASS_CHALLENGE_TTL_US 60000000
#define BP_PASS_LOCKOUT_US 2000000   /* after a wrong signature and after a start */
#define BP_PASS_SILENCE_US 600000000 /* 10 min without a frame: the board restarts */
#define BP_PASS_TIMEOUT_MS_MAX 500u  /* an EEPROM commit (FX-D1) */
#define BP_PASS_READ_MAX 106u /* a READ's bytes: the reply (8 + 6 + n) must fit BP_OUT_PAYLOAD; the servos' registers end at 86 */
#define BP_PASS_NO_REGISTER 0xFFFFu /* passthrough_forbidden for the packet itself, not for a register of a WRITE */
#define BP_PASS_MESSAGE_SIZE 64u  /* nonce 32, MAC 6, counter 4 (little-endian), "EDUBOTICS-PROVISION-V1" 22 */

typedef struct {
    bp_dfu_t *dfu; /* the record, the flash and the board */
    uint8_t open;  /* for `session` */
    uint8_t live;  /* a challenge waits for its one unlock */
    uint8_t message[BP_PASS_MESSAGE_SIZE]; /* what its signature must cover */
    uint32_t challenge_session, unlock_id, session; /* unlock_id: the PROV_UNLOCK that is with the bus task, or 0 */
    int64_t issued_us, locked_until_us, frame_us;
} bp_pass_t;

/* ── the link task ── */
void bp_pass_init(bp_pass_t *p, bp_dfu_t *d);

/* PROV_CHALLENGE: on BP_RESULT_OK *out is the PROV_CHALLENGE_ACK to send before the ACK. */
uint16_t bp_pass_challenge(bp_pass_t *p, uint32_t cmd_id, uint8_t state, uint8_t torque_mask, bp_prov_challenge_ack_t *out);
/* PROV_UNLOCK: BP_RESULT_OK = the bus task is to be asked: then bp_pass_asked, and its answer comes back through
 * bp_pass_answered. Any attempt spends the challenge. */
uint16_t bp_pass_unlock(bp_pass_t *p, const bp_prov_unlock_t *m, uint8_t state, uint8_t torque_mask);
void bp_pass_asked(bp_pass_t *p, uint32_t cmd_id);
void bp_pass_answered(bp_pass_t *p, uint32_t cmd_id, uint16_t result);
/* PASSTHROUGH, before it goes to the bus task. */
uint16_t bp_pass_packet(bp_pass_t *p, const bp_passthrough_t *m);
uint16_t bp_pass_end(bp_pass_t *p);
/* In every pass: 1 when nobody has used the passthrough for BP_PASS_SILENCE_US. By the kernel's state: a host that went
 * away before it read the answer to its unlock leaves the gate open too. */
int bp_pass_poll(const bp_pass_t *p, uint8_t state);

/* Where the kernel may open the gate (appendix §5.1's table). */
uint16_t bp_pass_state_refusal(uint8_t state, uint8_t torque_mask);

/* ── the bus task ── */
/* BP_RESULT_OK when every servo the last probe heard (bit n − 1 of seen: id n) reads Torque_Enable 0 now; not_limp when one
 * does not, read when one says nothing any more, asked twice: unknown is not off. */
uint16_t bp_pass_all_limp(const bp_hal_t *hal, uint32_t seen);
/* May these bytes go onto the servo bus? BP_RESULT_OK or passthrough_forbidden with *detail. */
uint16_t bp_pass_judge(const uint8_t *packet, size_t n, uint16_t *detail);
/* Judges one packet, sends it and collects its reply: BP_RESULT_OK with *reply filled (n_replies 0: none came that
 * could be read), or the refusal, and then nothing was sent. */
uint16_t bp_pass_run(const bp_hal_t *hal, const bp_passthrough_t *m, bp_passthrough_reply_t *reply, uint16_t *detail);

#endif /* BP_PASSTHROUGH_H */
