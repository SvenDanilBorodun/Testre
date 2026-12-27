/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The signed update; see dfu.h. */
#include "dfu.h"

#include <string.h>

#include "bp_frame.h"
#include "generated/bp_codes.h"

/* A self-test that always fails, for the bench that watches the rollback (P7; build.sh --fail-self-test). */
#if defined(BP_BENCH_FAIL_SELF_TEST) && BP_VARIANT != BP_VARIANT_BENCH
#error "a failing self-test is for the bench image alone"
#endif

_Static_assert(BP_VARIANT_PROD == 1 && BP_VARIANT_BENCH == 2 && BP_VARIANT_DIAG == 3, "bp_record_t.highest is by variant");

/* ── the record ──────────────────────────────────────────────────────────── */
static const bp_image_id_t k_nothing;

static int same(const bp_image_id_t *a, const bp_image_id_t *b)
{
    return a->variant == b->variant && a->build == b->build;
}

/* The running image is confirmed: its number counts, and nothing is on trial. */
static void settle(bp_record_t *r, uint32_t variant, uint32_t build)
{
    if (build > r->highest[variant - 1u]) r->highest[variant - 1u] = build;
    r->trying = r->struck = k_nothing;
    r->strikes = 0;
}

/* The reset reasons (esp_reset_reason_t) with which an image ends its own trial: esp_restart, a panic, the interrupt, the
 * task and the other watchdogs. */
static int ended_itself(uint8_t reset_reason)
{
    return reset_reason >= 3u && reset_reason <= 7u;
}

static void strike(bp_record_t *r)
{
    size_t k;
    if (!same(&r->struck, &r->trying)) {
        r->struck = r->trying;
        r->strikes = 0;
    }
    if (++r->strikes < BP_DFU_TRIALS) return;
    for (k = BP_RECORD_REJECTED - 1u; k > 0u; k--) r->rejected[k] = r->rejected[k - 1u];
    r->rejected[0] = r->struck;
    r->struck = k_nothing;
    r->strikes = 0;
}

int bp_dfu_judge(bp_record_t *r, uint32_t variant, uint32_t build, uint8_t pending, uint8_t other_aborted,
                 uint8_t reset_reason)
{
    const bp_image_id_t running = {variant, build};
    if (r->trying.variant == 0u) return 0;
    if (same(&r->trying, &running)) {
        if (pending) return 0;
        settle(r, variant, build); /* confirmed; the power went before the record was written */
        return 1;
    }
    if (other_aborted && ended_itself(reset_reason)) strike(r);
    r->trying = k_nothing;
    return 1;
}

int bp_dfu_self_check(void)
{
#if defined(BP_BENCH_FAIL_SELF_TEST)
    return 0;
#else
    /* PROBE, seq 0: frozen for ever (FROZEN-BOOTSTRAP.json, golden_probe_wire) */
    static const uint8_t payload[4] = {'E', 'D', 'B', 'P'};
    static const uint8_t golden[] = {0x03, 0x01, 0x01, 0x01, 0x02, 0x04, 0x09, 0x45,
                                     0x44, 0x42, 0x50, 0x7d, 0xa4, 0xdf, 0xf2, 0x00};
    static bp_stream_t stream;
    uint8_t wire[32];
    bp_packet_t packet;
    size_t n = 0, k;
    if (bp_frame_encode(BP_TYPE_PROBE, 0, payload, sizeof payload, wire, sizeof wire, &n) != 0) return 0;
    if (n != sizeof golden || memcmp(wire, golden, n) != 0) return 0;
    bp_stream_init(&stream);
    for (k = 0; k + 1u < n; k++)
        if (bp_stream_push(&stream, wire[k], &packet) == BP_STREAM_FRAME) return 0;
    return bp_stream_push(&stream, wire[n - 1u], &packet) == BP_STREAM_FRAME && packet.type == BP_TYPE_PROBE &&
           packet.len == sizeof payload && memcmp(packet.payload, payload, sizeof payload) == 0;
#endif
}

int bp_dfu_start(bp_boot_info_t *info, const bp_update_hal_t *hal, void *ctx, uint8_t trial, uint8_t other_aborted)
{
    const bp_image_id_t running = {BP_VARIANT, info->build_number};
    uint8_t pending = trial == BP_DFU_ON_TRIAL || (trial == BP_DFU_UNREAD && same(&info->record.trying, &running));
    if (bp_dfu_judge(&info->record, BP_VARIANT, info->build_number, pending, other_aborted, info->reset_reason))
        (void)hal->save(ctx, &info->record);
    /* The bootloader takes slot 0 when it can read no selection, and there may lie the image that failed. It stays, whole and
     * ours: should the running one go bad, it is all there is. */
    if (other_aborted && !pending) (void)hal->keep(ctx);
    info->ota_state = pending         ? BP_OTA_STATE_PENDING_VERIFY
                      : other_aborted ? BP_OTA_STATE_ROLLED_BACK
                                      : BP_OTA_STATE_VALID;
    return !pending || bp_dfu_self_check();
}

/* ── the link task ───────────────────────────────────────────────────────── */
void bp_dfu_init(bp_dfu_t *d, bp_board_t *b)
{
    memset(d, 0, sizeof *d);
    d->board = b;
    d->hal = b->hal->update;
    d->record = b->info.record;
    d->pending = b->info.ota_state == BP_OTA_STATE_PENDING_VERIFY;
}

int bp_dfu_unsettled(const bp_dfu_t *d)
{
    return d->pending || d->selected;
}

static void heard(bp_dfu_t *d)
{
    d->frame_us = d->board->hal->now_us(d->board->hal->ctx);
}

/* The update ends here: what was written is never started, the kernel leaves UPDATE. */
static void stop(bp_dfu_t *d, uint8_t leave)
{
    if (d->open) d->hal->abort(d->board->hal->ctx);
    d->open = 0;
    d->phase = BP_DFU_IDLE;
    d->leave = leave;
}

static uint16_t fail(bp_dfu_t *d, uint16_t code)
{
    stop(d, BP_DFU_LEAVE);
    return code;
}

/* May this build of this variant be installed here? What counts against a downgrade is the counter and the running image's
 * own number: the counter is empty on a board flashed over USB, and it is written after the confirm, so a power cut can lie
 * between. The counter's own number is let in while an older image runs: that board was repaired over USB with the kit's
 * files, and the counter outlived the image it came from. */
static uint16_t build_refusal(const bp_dfu_t *d, uint32_t variant, uint32_t build)
{
    const bp_image_id_t offered = {variant, build};
    size_t k;
    for (k = 0; k < BP_RECORD_REJECTED; k++)
        if (same(&d->record.rejected[k], &offered)) return BP_CODE_DFU_REJECTED;
    if (variant == BP_VARIANT && build <= d->board->info.build_number) return BP_CODE_DOWNGRADE;
    return build >= d->record.highest[variant - 1u] ? BP_RESULT_OK : BP_CODE_DOWNGRADE;
}

uint16_t bp_dfu_begin(bp_dfu_t *d, const bp_dfu_begin_t *m, int bench, uint16_t *detail)
{
    *detail = 0;
    if (d->phase != BP_DFU_IDLE && d->phase != BP_DFU_INSTALLED) return BP_CODE_DFU_STATE;
    if (bp_dfu_unsettled(d)) return BP_CODE_DFU_UNCONFIRMED;
    if (d->leave != BP_DFU_LEAVE_NO) return BP_CODE_BUSY; /* the update before is still being left */
    if (m->size < BP_DFU_DESC_OFFSET + BP_DFU_DESC_SIZE || m->size > d->hal->slot_size) return BP_CODE_OUT_OF_WINDOW;
    return bench ? BP_RESULT_OK : build_refusal(d, BP_VARIANT, m->build_number); /* a bench's variant is in chunk 0 */
}

void bp_dfu_asked(bp_dfu_t *d, const bp_dfu_begin_t *m)
{
    d->phase = BP_DFU_ASKED;
    d->begin_id = m->cmd_id;
    d->size = m->size;
    d->build = m->build_number;
    memcpy(d->sha256, m->sha256, sizeof d->sha256);
    d->written = 0;
}

void bp_dfu_answered(bp_dfu_t *d, uint32_t cmd_id, uint16_t result)
{
    if (d->phase != BP_DFU_ASKED || cmd_id != d->begin_id) return;
    d->phase = result == BP_RESULT_OK ? BP_DFU_RECEIVING : BP_DFU_IDLE;
    heard(d);
}

static uint32_t le32(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

/* Chunk 0 carries the image's own description (bp_image_desc_t): judged before anything is written. */
static uint16_t image_refusal(const bp_dfu_t *d, const uint8_t *chunk, int bench, uint16_t *detail)
{
    const uint8_t *desc = chunk + BP_DFU_DESC_OFFSET;
    uint8_t variant = desc[8];
    if (memcmp(desc, "EDBD", 4) != 0) {
        *detail = BP_DFU_IMAGE_MAGIC;
    } else if (desc[9] != BP_BOARD_KIND_HAT_A) {
        *detail = BP_DFU_IMAGE_BOARD;
    } else if (le32(desc + 4) != d->build) {
        *detail = BP_DFU_IMAGE_BUILD;
    } else if (variant < BP_VARIANT_PROD || variant > BP_VARIANT_DIAG) {
        *detail = BP_DFU_IMAGE_VARIANT;
    } else if (variant != BP_VARIANT && !bench) {
        return BP_CODE_WRONG_VARIANT;
    } else {
        return build_refusal(d, variant, d->build);
    }
    return BP_CODE_DFU_IMAGE;
}

/* dfu_offset's detail: the chunk that is due, one past the last once the image is there (its last chunk may be short). */
static uint16_t waits_for(const bp_dfu_t *d)
{
    return (uint16_t)((d->written + BP_DFU_CHUNK - 1u) / BP_DFU_CHUNK);
}

uint16_t bp_dfu_data(bp_dfu_t *d, const bp_dfu_data_t *m, int bench, uint16_t *detail)
{
    void *ctx = d->board->hal->ctx;
    uint32_t left = d->size - d->written;
    uint16_t refusal;
    *detail = 0;
    if (d->phase != BP_DFU_RECEIVING) return BP_CODE_DFU_STATE;
    heard(d);
    if (m->offset != d->written) {
        *detail = waits_for(d);
        return BP_CODE_DFU_OFFSET;
    }
    if (m->len != (left < BP_DFU_CHUNK ? left : BP_DFU_CHUNK)) return BP_CODE_BAD_LENGTH;
    if (!bp_board_flash_request(d->board)) return BP_CODE_BUSY;
    if (d->written == 0u) {
        refusal = image_refusal(d, m->data, bench, detail);
        if (refusal != BP_RESULT_OK) return fail(d, refusal);
        d->variant = m->data[BP_DFU_DESC_OFFSET + 8u];
        if (!d->hal->keep(ctx) || !d->hal->begin(ctx)) return fail(d, BP_CODE_DFU_FLASH);
        d->open = 1;
    }
    if (!d->hal->write(ctx, m->data, m->len)) return fail(d, BP_CODE_DFU_FLASH);
    d->written += m->len;
    return BP_RESULT_OK;
}

/* What was sent is not ours, or not what was announced. It goes: the bootloader checks no signature, and a whole image that
 * lies in a slot is one misread selection away from its start. */
static uint16_t refused(bp_dfu_t *d, uint16_t code)
{
    uint16_t answer = fail(d, code);
    d->hal->wipe(d->board->hal->ctx);
    return answer;
}

uint16_t bp_dfu_end(bp_dfu_t *d, uint16_t *detail)
{
    void *ctx = d->board->hal->ctx;
    uint8_t sha256[32];
    *detail = 0;
    if (d->phase != BP_DFU_RECEIVING) return BP_CODE_DFU_STATE;
    heard(d);
    if (d->written != d->size) {
        *detail = waits_for(d);
        return BP_CODE_DFU_OFFSET;
    }
    if (!bp_board_flash_request(d->board)) return BP_CODE_BUSY;
    if (!d->hal->digest(ctx, sha256) || memcmp(sha256, d->sha256, sizeof sha256) != 0) return refused(d, BP_CODE_DFU_SHA_MISMATCH);
    d->open = 0;
    if (!d->hal->finish(ctx)) return refused(d, BP_CODE_DFU_SIGNATURE);
    /* The record first: the start that judges the image must know that it was on trial. A record that cannot be written
     * stops no update: then nothing is compared at the confirm and nothing can be banned. */
    d->record.trying.variant = d->variant;
    d->record.trying.build = d->build;
    d->record.trying_probe_ok = bp_board_link_probe_code(d->board) == BP_PROBE_OK; /* DFU_BEGIN's (kernel.c) */
    if (d->variant != d->record.struck.variant || d->build > d->record.struck.build) { /* a newer one begins at nothing */
        d->record.struck = k_nothing;
        d->record.strikes = 0;
    }
    (void)d->hal->save(ctx, &d->record);
    d->selected = 1; /* whatever comes of it: a slot that may be selected is not written again before a restart */
    if (!d->hal->select(ctx)) return fail(d, BP_CODE_DFU_FLASH);
    d->phase = BP_DFU_INSTALLED;
    heard(d); /* the two checks of the whole image took their time */
    return BP_RESULT_OK;
}

uint16_t bp_dfu_confirm(bp_dfu_t *d, uint32_t build, int tested, uint16_t probe_code, uint16_t *detail)
{
    const bp_image_id_t running = {BP_VARIANT, build};
    void *ctx = d->board->hal->ctx;
    *detail = 0;
    if (build != d->board->info.build_number) return BP_CODE_DFU_STATE;
    if (!d->pending) return BP_RESULT_OK;
    if (!tested) return BP_CODE_DFU_STATE;
    if (same(&d->record.trying, &running) && d->record.trying_probe_ok && probe_code != BP_PROBE_OK) {
        *detail = probe_code; /* the arm was fine before the update: a cable, the 12 V, or this image */
        return BP_CODE_DFU_UNCONFIRMED;
    }
    if (!bp_board_flash_request(d->board)) return BP_CODE_BUSY;
    if (!d->hal->confirm(ctx)) return BP_CODE_DFU_FLASH;
    d->pending = 0;
    d->board->info.ota_state = BP_OTA_STATE_VALID;
    settle(&d->record, BP_VARIANT, build);
    (void)d->hal->save(ctx, &d->record); /* not written: the running image's number stands in, and the next start asks again */
    return BP_RESULT_OK;
}

void bp_dfu_let_go(bp_dfu_t *d)
{
    if (!d->pending) return;
    d->record.trying = k_nothing;
    (void)d->hal->save(d->board->hal->ctx, &d->record);
}

void bp_dfu_hello(bp_dfu_t *d)
{
    if (d->phase != BP_DFU_IDLE) stop(d, d->phase == BP_DFU_INSTALLED ? BP_DFU_LEAVE : BP_DFU_LEAVE_TELL);
}

void bp_dfu_poll(bp_dfu_t *d)
{
    if (d->phase != BP_DFU_RECEIVING && d->phase != BP_DFU_INSTALLED) return;
    if (d->board->hal->now_us(d->board->hal->ctx) - d->frame_us < BP_DFU_SILENCE_US) return;
    stop(d, d->phase == BP_DFU_INSTALLED ? BP_DFU_LEAVE : BP_DFU_LEAVE_TELL);
}
