/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * Framing of the board protocol and the arm-link IPC (spec B appendix protocol §1, §3.8).
 * Portable C11, <stdint.h> fixed-width types only, no allocation, no ESP-IDF include.
 *
 * Serial link: COBS(body) ‖ 0x00, body = header(fver u8, type u8, seq u16, len u16) ‖
 * payload ‖ crc32 (CRC-32/ISO-HDLC over header and payload, little-endian). COBS is the
 * shortest form and the decoder refuses the one other spelling of the same data, so an
 * accepted frame always re-encodes to the bytes it arrived as. IPC: header(fver u8,
 * type u8, seq u16, len u32) ‖ payload ‖ crc32, no COBS. The decoders share one drop
 * order with the Python codec: COBS, short, length, too long, CRC, framing version.
 */
#ifndef BP_FRAME_H
#define BP_FRAME_H

#include <stddef.h>
#include <stdint.h>

#include "generated/bp_msgs.h"

/* bp_stream_push results (> 0 a frame, < 0 the negated BP_FRAME_REJECT_* reason). */
#define BP_STREAM_NONE 0
#define BP_STREAM_FRAME 1

/* A frame's content; payload points into the decoder's (or the caller's) buffer. */
typedef struct {
    uint8_t type;
    uint16_t seq;
    uint32_t len;
    const uint8_t *payload;
} bp_packet_t;

/* CRC-32/ISO-HDLC; crc continues a previous result (zlib.crc32 semantics), 0 to start. */
uint32_t bp_crc32_update(uint32_t crc, const uint8_t *data, size_t len);
uint32_t bp_crc32(const uint8_t *data, size_t len);

/* COBS, shortest form. 0 on success, -1 when out is too small (encode) or the input is
 * not a canonical COBS encoding (decode). */
int bp_cobs_encode(const uint8_t *in, size_t n, uint8_t *out, size_t cap, size_t *out_len);
int bp_cobs_decode(const uint8_t *in, size_t n, uint8_t *out, size_t cap, size_t *out_len);

/* COBS(body) ‖ 0x00 of one packet. 0, BP_FRAME_REJECT_TOO_LONG for len > BP_MAX_PAYLOAD,
 * or -1 when out is too small (BP_MAX_ENCODED + 1 always suffices). */
int bp_frame_encode(uint8_t type, uint16_t seq, const uint8_t *payload, size_t len, uint8_t *out, size_t cap,
                    size_t *out_len);

/* One frame between delimiters (COBS-encoded, no 0x00). Decodes into body (cap bytes);
 * 0 and *out filled, or a BP_FRAME_REJECT_* reason. */
int bp_frame_decode(const uint8_t *enc, size_t n, uint8_t *body, size_t cap, bp_packet_t *out);

/* Bounded stream decoder (appendix protocol §1). */
typedef struct {
    uint8_t enc[BP_MAX_ENCODED];
    uint8_t body[BP_MAX_ENCODED];
    size_t n;            /* encoded bytes of the frame being collected */
    size_t last_n;       /* encoded length of the frame the last push completed */
    int overflow;        /* discarding until the next delimiter */
    uint32_t frames;
    uint32_t bad_frames; /* every dropped frame (HEALTH rx_bad_frames) */
    uint32_t overflows;
} bp_stream_t;

void bp_stream_init(bp_stream_t *s);

/* Push one byte. BP_STREAM_NONE; BP_STREAM_FRAME with *out valid until the next push
 * (s->enc[0 .. s->last_n) then holds the frame's encoded bytes); or -reason for a
 * dropped frame (-BP_FRAME_REJECT_OVERFLOW the moment the buffer overflows). Empty
 * frames (consecutive delimiters, the flush byte) are skipped silently. */
int bp_stream_push(bp_stream_t *s, uint8_t byte, bp_packet_t *out);

/* IPC body (no COBS). encode: 0, BP_FRAME_REJECT_TOO_LONG, or -1 when out is too small.
 * decode: 0 (payload points into body) or a BP_FRAME_REJECT_* reason. */
int bp_ipc_encode(uint8_t type, uint16_t seq, const uint8_t *payload, size_t len, uint8_t *out, size_t cap,
                  size_t *out_len);
int bp_ipc_decode(const uint8_t *body, size_t n, bp_packet_t *out);

#endif /* BP_FRAME_H */
