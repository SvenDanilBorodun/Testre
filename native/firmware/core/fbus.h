/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The Feetech STS servo-bus codec of the firmware core (spec B, B07a): packets the board sends,
 * status replies it parses, little-endian words, sign-magnitude values and the register-40
 * rule. A port of today's driver bus module (native/protocol/reference_paths.py names it),
 * held equal to it byte for byte by the "fbus", "reg40_span" and "sm_decode" vector families.
 * Portable C11, <stdint.h> fixed-width types only, no allocation, no ESP-IDF include.
 *
 * Wire format (Protocol-1.0 style, 8N1): instruction FF FF id len instr params… checksum with
 * len = n_params + 2 and checksum = ~(id + len + instr + Σparams) & 0xFF; status FF FF id len
 * error params… checksum. 16-bit registers are little-endian; signed registers are
 * sign-magnitude (the sign in a register-specific bit).
 *
 * Register 40 (Torque_Enable) is a command, not a boolean: 128 re-datums the joint where it
 * stands. Every WRITE and every per-servo block of a SYNC_WRITE is judged by the byte it would
 * put INTO register 40 (a span test, not an address test) BEFORE anything is framed; only 0
 * and 1 pass, in every build variant (owner R5). A refused write leaves the output untouched.
 */
#ifndef BP_FBUS_H
#define BP_FBUS_H

#include <stddef.h>
#include <stdint.h>

#define BP_FBUS_INSTR_PING 0x01u
#define BP_FBUS_INSTR_READ 0x02u
#define BP_FBUS_INSTR_WRITE 0x03u
#define BP_FBUS_INSTR_SYNC_READ 0x82u
#define BP_FBUS_INSTR_SYNC_WRITE 0x83u
#define BP_FBUS_BROADCAST_ID 0xFEu

/* The length byte is n_params + 2, so an instruction carries at most 253 parameter bytes; the
 * packet adds FF FF, id, len, instr and the checksum. */
#define BP_FBUS_MAX_PARAMS 253u
#define BP_FBUS_OVERHEAD 6u
#define BP_FBUS_MAX_PACKET (BP_FBUS_MAX_PARAMS + BP_FBUS_OVERHEAD)
/* A status length byte outside 2..250 is refused (the driver's rule), so a reply carries at
 * most 248 parameter bytes. */
#define BP_FBUS_MAX_STATUS_LEN 250u
#define BP_FBUS_MAX_STATUS_PARAMS (BP_FBUS_MAX_STATUS_LEN - 2u)

/* Results. Builders: BP_FBUS_OK or a negative error. Parsers: BP_FBUS_OK or a positive verdict. */
#define BP_FBUS_OK 0
#define BP_FBUS_ERR_TORQUE_ENABLE (-1) /* a byte other than 0/1 would land in register 40 */
#define BP_FBUS_ERR_ARG (-2)           /* too many parameters, ids not strictly ascending */
#define BP_FBUS_ERR_SPACE (-3)         /* the output buffer is too small */
#define BP_FBUS_NEED_MORE 1            /* the bytes end before a whole status packet (a timeout) */
#define BP_FBUS_BAD_LENGTH 2           /* length byte outside 2..250 */
#define BP_FBUS_BAD_CHECKSUM 3

/* ~(Σ body) & 0xFF over id..params. */
uint8_t bp_fbus_checksum(const uint8_t *body, size_t n);

uint16_t bp_fbus_get_le16(const uint8_t *p);
void bp_fbus_put_le16(uint8_t *p, uint16_t value);

/* Sign-magnitude decode of a register word: the sign lives in sign_bit (15 for positions and
 * speeds, 11 for Homing_Offset, 10 for Present_Load), so a position decodes to -32767..32767.
 * Bits above sign_bit are kept as the driver keeps them; sign_bit >= 16 returns raw. */
int32_t bp_fbus_decode_sm(uint16_t raw, uint8_t sign_bit);

/* 1 and *byte = the byte a write of data[0 .. n) starting at addr puts into register 40; 0 when
 * the write does not reach it. */
int bp_torque_enable_byte_in_span(uint8_t addr, const uint8_t *data, size_t n, uint8_t *byte);

/* BP_FBUS_OK, or BP_FBUS_ERR_TORQUE_ENABLE when the write would put anything but 0 or 1 into
 * register 40. */
int bp_check_safe_torque_enable(uint8_t addr, const uint8_t *data, size_t n);

/* Instruction builders: the whole packet into out (cap bytes), *out_len its length. */
int bp_fbus_build_ping(uint8_t id, uint8_t *out, size_t cap, size_t *out_len);
int bp_fbus_build_read(uint8_t id, uint8_t addr, uint8_t len, uint8_t *out, size_t cap, size_t *out_len);
/* WRITE of data[0 .. n) at addr (n <= 252); refused before framing by the register-40 rule. */
int bp_fbus_build_write(uint8_t id, uint8_t addr, const uint8_t *data, size_t n, uint8_t *out, size_t cap,
                        size_t *out_len);
/* SYNC_WRITE (broadcast, no reply) of count blocks of dlen bytes (blocks[k*dlen ..]) to ids[k],
 * the ids strictly ascending (the driver sends its id → data map sorted). Every block is judged
 * by the register-40 rule before anything is framed. count 0 sends nothing (*out_len 0). */
int bp_fbus_build_sync_write(uint8_t addr, uint8_t dlen, const uint8_t *ids, const uint8_t *blocks, size_t count,
                             uint8_t *out, size_t cap, size_t *out_len);
/* SYNC_READ (Feetech 0x82): every listed id answers with its own status packet, in list order. */
int bp_fbus_build_sync_read(uint8_t addr, uint8_t len, const uint8_t *ids, size_t count, uint8_t *out, size_t cap,
                            size_t *out_len);

typedef struct {
    uint8_t id;
    uint8_t error;    /* the status byte (bp_describe_status_bits names its bits) */
    uint8_t n_params;
    uint8_t params[BP_FBUS_MAX_STATUS_PARAMS];
} bp_fbus_status_t;

/* One status packet from buf[0 .. n): hunts the first FF FF (the byte after it is the id, even
 * when it is FF), then id, len, error, params, checksum. *consumed = the bytes used: through the
 * checksum on BP_FBUS_OK and BP_FBUS_BAD_CHECKSUM, through the error byte on BP_FBUS_BAD_LENGTH,
 * all n on BP_FBUS_NEED_MORE. *out is written only on BP_FBUS_OK. */
int bp_fbus_parse_status(const uint8_t *buf, size_t n, size_t *consumed, bp_fbus_status_t *out);

/* The replies to a SYNC_READ of n_ids servos, the driver's way: up to n_ids status packets in
 * turn, stopping at the first that does not parse (a silent servo ends the transaction: the
 * tail break); a reply is kept only when it carries exactly len bytes; a repeated id replaces
 * the earlier reply in its place; an id nobody asked for is kept too (the caller judges).
 * Returns the number of results (<= n_ids) in results[]; *consumed the bytes used. */
size_t bp_fbus_parse_sync_read(const uint8_t *buf, size_t n, uint8_t len, size_t n_ids, bp_fbus_status_t *results,
                               size_t *consumed);

#endif /* BP_FBUS_H */
