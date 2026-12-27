/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The signed update with rollback (spec B, B10; appendix protocol §3.6). The link task's: it alone writes flash.
 * Portable C11, <stdint.h> fixed-width types only, no ESP-IDF include; the flash is the HAL's (bp_update_hal_t).
 *
 * The way of an update: DFU_BEGIN (the kernel goes to UPDATE, only with every servo off) → DFU_DATA, one 512-byte
 * chunk per answer → DFU_END (hash, then signature, then the other slot is selected) → REBOOT → the new image runs ON
 * TRIAL → DFU_CONFIRM. Until then the next start of the chip, whatever its cause, brings the old image back (ESP-IDF's
 * bootloader does that). UPDATE ends without an answer to give after 30 s without a DFU frame and at a new HELLO.
 *
 * What an unconfirmed image leaves behind is judged once, at the next start (bp_dfu_judge). A build is banned here for good
 * when it has ended BP_DFU_TRIALS trials BY ITSELF: a panic, a watchdog, the bus monitor, its self-test. Nothing else
 * says anything about the image: not a power cut, the RESET key or a port opened with DTR/RTS, not a restart somebody
 * asked for (bp_dfu_let_go), and so not an arm that answers worse than before either, whatever is wrong with its plugs.
 *
 * No update begins while the running image is on trial or another one has been selected and waits for the restart
 * (dfu_unconfirmed). The second is more than order: the chip's bootloader checks no signature, so nothing may be written
 * into a selected slot. It is a matter of one run of the board: at a start the bootloader has just tried the selected
 * image, so one that does not run then does not load, and an update is what cures it. No refusal rests on it.
 *
 * What a power cut can still do: gone in the very write of the verdict „this image failed", the image may be offered once
 * more, fails again and is judged then (test_native_dfu_walk.py). And what no selection can prevent: goes the RUNNING image
 * bad in its slot while an update is being written beside it, the next start takes the only image that loads, checked or not.
 * And a state word, which no checksum covers, can come out of a cut as „confirmed": then an image on trial stays. It is ours;
 * only one that crashes at every start would do so for ever.
 */
#ifndef BP_DFU_H
#define BP_DFU_H

#include <stdint.h>

#include "board.h"

#define BP_DFU_CHUNK 512u         /* every DFU_DATA but the last carries so many bytes */
#define BP_DFU_DESC_OFFSET 288u   /* bp_image_desc_t in the file: image header 24 + segment header 8 + esp_app_desc_t 256 */
#define BP_DFU_DESC_SIZE 16u
#define BP_DFU_SILENCE_US 30000000 /* UPDATE ends after so long without a DFU frame (FX-C13) */
#define BP_DFU_TRIALS 3u          /* so many trials an image must have ended by itself, as Android and RAUC give it */
#define BP_DFU_TEST_CYCLES 100u   /* the self-test's share of the bus task: so many cycles have run (FX-C16) */

/* DFU_ACK detail of dfu_image: what of the image's own description does not fit. */
#define BP_DFU_IMAGE_MAGIC 1u
#define BP_DFU_IMAGE_BOARD 2u
#define BP_DFU_IMAGE_BUILD 3u
#define BP_DFU_IMAGE_VARIANT 4u

#define BP_DFU_IDLE 0u
#define BP_DFU_ASKED 1u     /* DFU_BEGIN is with the bus task */
#define BP_DFU_RECEIVING 2u
#define BP_DFU_INSTALLED 3u /* selected, waiting for the restart */

typedef struct {
    bp_board_t *board;
    const bp_update_hal_t *hal;
    bp_record_t record;
    uint8_t phase;    /* BP_DFU_* */
    uint8_t open;     /* the slot is being written */
    uint8_t pending;  /* the running image is on trial */
    uint8_t selected; /* since this start: the next one takes the other slot */
    uint8_t leave;    /* the kernel is to leave UPDATE: BP_DFU_LEAVE_* not handed down yet */
    uint32_t begin_id, size, build, variant; /* DFU_BEGIN's; the variant is chunk 0's */
    uint8_t sha256[32];
    uint32_t written;
    int64_t frame_us; /* the last DFU frame */
} bp_dfu_t;

/* What the selection says of the running image at the start. */
#define BP_DFU_SETTLED 0u
#define BP_DFU_ON_TRIAL 1u
#define BP_DFU_UNREAD 2u /* nothing: its entry cannot be read, or there is none yet */

#define BP_DFU_LEAVE_NO 0u
#define BP_DFU_LEAVE 1u      /* the command's own answer said why */
#define BP_DFU_LEAVE_TELL 2u /* with EVENT dfu_aborted */

/* ── before the tasks run ── */
/* What became of the image on trial, asked once per start by the image that runs. other_aborted: the other slot's image
 * was started and not confirmed. 1: the record changed and is to be saved. */
int bp_dfu_judge(bp_record_t *record, uint32_t variant, uint32_t build, uint8_t pending, uint8_t other_aborted,
                 uint8_t reset_reason);

/* The part of the self-test that needs no arm: the framing against its frozen bytes, there and back. */
int bp_dfu_self_check(void);

/* Both, for the start of the board: info->record, build_number and reset_reason are filled, info->ota_state comes out
 * of it. trial: BP_DFU_SETTLED, _ON_TRIAL, or _UNREAD, and then the record decides: an image it names as being tried is on
 * trial. 0: the running image is on trial and failed; restart the chip now, which is the evidence above. */
int bp_dfu_start(bp_boot_info_t *info, const bp_update_hal_t *hal, void *ctx, uint8_t trial, uint8_t other_aborted);

/* ── the link task ── */
void bp_dfu_init(bp_dfu_t *d, bp_board_t *b);

/* Each command's answer (BP_RESULT_OK or a code). DFU_BEGIN's OK here means only that the bus task is to be asked:
 * then bp_dfu_asked, and its answer comes back through bp_dfu_answered. bench: the session is a bench's. */
uint16_t bp_dfu_begin(bp_dfu_t *d, const bp_dfu_begin_t *m, int bench, uint16_t *detail);
void bp_dfu_asked(bp_dfu_t *d, const bp_dfu_begin_t *m);
void bp_dfu_answered(bp_dfu_t *d, uint32_t cmd_id, uint16_t result);
uint16_t bp_dfu_data(bp_dfu_t *d, const bp_dfu_data_t *m, int bench, uint16_t *detail);
uint16_t bp_dfu_end(bp_dfu_t *d, uint16_t *detail);
/* tested: the bus task has run BP_DFU_TEST_CYCLES cycles. probe_code: the arm's newest probe. */
uint16_t bp_dfu_confirm(bp_dfu_t *d, uint32_t build, int tested, uint16_t probe_code, uint16_t *detail);

/* Right before a restart a host asked for: the image on trial is let go, and the start after it says nothing about it. */
void bp_dfu_let_go(bp_dfu_t *d);

/* A HELLO ends a running update. */
void bp_dfu_hello(bp_dfu_t *d);
/* In every pass: ends an update nobody goes on with. */
void bp_dfu_poll(bp_dfu_t *d);

/* 1 while the running image is on trial or another one is selected: no update, no provisioning. */
int bp_dfu_unsettled(const bp_dfu_t *d);

#endif /* BP_DFU_H */
