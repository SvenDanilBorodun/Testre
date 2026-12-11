/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * libFuzzer target of the board protocol's C codec (spec B, B01 acceptance 6): the stream
 * decoder, every message decoder, the IPC body and COBS. Run by run_fuzz_container.sh in a
 * pinned Ubuntu 24.04 container with -fsanitize=fuzzer,address,undefined.
 *
 * Every input is used five ways, so the CRC never hides the message decoders:
 *   1. as a byte stream through bp_stream_push;
 *   2. as [type][payload] straight into bp_msg_decode;
 *   3. as [type][seq lo][seq hi][payload], wrapped into a valid frame and streamed;
 *   4. as an IPC body; 5. as one COBS-encoded frame.
 * Anything accepted must re-encode to the bytes it came from; anything refused must be
 * refused through the codec's own reasons. A violation aborts (a libFuzzer finding).
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "bp_frame.h"
#include "generated/bp_msgs.h"

static int extensible(uint8_t type)
{
    return type == BP_TYPE_HELLO_ACK || type == BP_TYPE_STATE || type == BP_TYPE_HEALTH || type == BP_TYPE_EVENT;
}

static void check_message(uint8_t type, const uint8_t *p, size_t n)
{
    static bp_msg_t m;
    uint8_t out[BP_MAX_PAYLOAD + 64];
    size_t got = 0;
    int r = bp_msg_decode(type, p, n, &m);
    if (r == BP_MSG_OK) {
        if (n > BP_MAX_PAYLOAD) abort();
        if (bp_msg_encode(&m, out, sizeof out, &got) != BP_MSG_OK) abort();
        if (got > n || (got > 0u && memcmp(out, p, got) != 0)) abort();
        if (got != n && !extensible(type)) abort();
        if (got < bp_msg_min_size(type)) abort();
    } else if (r != BP_MSG_UNKNOWN_TYPE && r != BP_MSG_BAD_LENGTH && r != BP_MSG_BAD_VALUE) {
        abort();
    }
}

static void stream(const uint8_t *data, size_t size, int expect_one, uint8_t type, uint16_t seq, const uint8_t *payload,
                   size_t len)
{
    static bp_stream_t s;
    uint8_t again[BP_MAX_ENCODED + 1];
    size_t i, got = 0;
    int frames = 0;
    bp_packet_t pkt;
    bp_stream_init(&s);
    for (i = 0; i < size; i++) {
        int r = bp_stream_push(&s, data[i], &pkt);
        if (r == BP_STREAM_FRAME) {
            frames++;
            if (pkt.len > BP_MAX_PAYLOAD) abort();
            if (bp_frame_encode(pkt.type, pkt.seq, pkt.payload, pkt.len, again, sizeof again, &got) != 0) abort();
            if (got != s.last_n + 1u || memcmp(again, s.enc, s.last_n) != 0) abort();
            if (expect_one && (pkt.type != type || pkt.seq != seq || pkt.len != len ||
                               (len > 0u && memcmp(pkt.payload, payload, len) != 0)))
                abort();
            check_message(pkt.type, pkt.payload, pkt.len);
        } else if (r != BP_STREAM_NONE && (r > 0 || r < -BP_FRAME_REJECT_OVERFLOW)) {
            abort();
        }
    }
    if (expect_one && frames != 1) abort();
    if (s.frames + s.bad_frames > size) abort();
}

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    static uint8_t buf[2 * BP_MAX_ENCODED + 8];
    size_t got = 0;
    bp_packet_t pkt;

    stream(data, size, 0, 0, 0, NULL, 0);

    if (size >= 1u && size - 1u <= BP_MAX_PAYLOAD) check_message(data[0], data + 1, size - 1u);

    if (size >= 3u && size - 3u <= BP_MAX_PAYLOAD) {
        uint16_t seq = (uint16_t)(data[1] | (data[2] << 8));
        if (bp_frame_encode(data[0], seq, data + 3, size - 3u, buf, sizeof buf, &got) != 0) abort();
        stream(buf, got, 1, data[0], seq, data + 3, size - 3u);
    }

    if (bp_ipc_decode(data, size, &pkt) == 0) {
        uint8_t *out = malloc(size + 1u);
        if (out == NULL) abort();
        if (bp_ipc_encode(pkt.type, pkt.seq, pkt.payload, pkt.len, out, size, &got) != 0 || got != size ||
            memcmp(out, data, size) != 0)
            abort();
        free(out);
    }

    if (size <= BP_MAX_ENCODED && bp_cobs_decode(data, size, buf, sizeof buf, &got) == 0) {
        static uint8_t enc[2 * BP_MAX_ENCODED + 8];
        size_t back = 0;
        if (bp_cobs_encode(buf, got, enc, sizeof enc, &back) != 0) abort();
        if (back != size || memcmp(enc, data, size) != 0) abort(); /* only the canonical spelling decodes */
        (void)bp_frame_decode(data, size, enc, sizeof enc, &pkt);
    }
    return 0;
}
