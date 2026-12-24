/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The one seam between the portable firmware core and a board (spec B, B03): everything the core
 * needs from the hardware is a function in bp_hal_t. Two implementations: the ESP32 on the HAT (A)
 * (native/firmware/hat_a/main/hal_esp32.c) and the host harness (native/firmware/host/core_harness.c).
 * Portable C11, <stdint.h> fixed-width types only, no ESP-IDF include.
 *
 * Threads: the core is called from two tasks, the link task (bp_board_link_*) and the bus task
 * (bp_board_bus_tick). Only the bus task calls bus_send/bus_recv, only the link task link_write; what
 * they hand each other crosses in one of core/xcore.h's three forms, and there is no lock.
 */
#ifndef BP_HAL_H
#define BP_HAL_H

#include <stddef.h>
#include <stdint.h>

#include "xcore.h"

typedef struct {
    void *ctx;
    /* Board time in µs: monotonic, 0 at boot (esp_timer_get_time on the ESP32). */
    int64_t (*now_us)(void *ctx);
    /* The host link (UART0, 2 Mbaud): queue n bytes (a whole frame) for sending and return 1, or, when
     * there is no room for all of them now, take none and return 0. It never waits. */
    int (*link_write)(void *ctx, const uint8_t *data, size_t n);
    /* The servo bus (UART1, 1 Mbaud). The HAT switches the half-duplex direction from the TX line
     * itself, so the board hears none of its own bytes and drives no direction pin. bus_send drops
     * whatever stale bytes wait in the receive buffer, sends n bytes and returns once the last bit
     * has left the line. */
    void (*bus_send)(void *ctx, const uint8_t *data, size_t n);
    /* Receive up to n bytes, returning as soon as n have arrived or at the board time deadline_us,
     * whichever is first; the number received. *first_byte_us (when not NULL) = the board time the
     * first of them arrived, written only when at least one did. */
    size_t (*bus_recv)(void *ctx, uint8_t *buf, size_t n, int64_t deadline_us, int64_t *first_byte_us);
    /* The bus progress counter (FW-3): busio counts every bus transaction and the board every bus tick
     * here (bp_bus_count), so the link task's monitor (core/monitor.h) reads one counter that a long
     * boot probe moves too. NULL: nothing counts (a harness without a monitor). */
    bp_word_t *progress;
    /* For the idle torque-off across a restart (core/watchdog.h); the kernel needs both, a board without one neither.
     * idle_keep: two words that a restart of the chip leaves alone. rtc_ticks: a counter that goes on through a
     * restart and begins at 0 with the power, read as it is and never as a time somebody else keeps the books of; it
     * may take a few of its ticks. The bus task alone uses either. */
    bp_word_t *idle_keep;
    uint64_t (*rtc_ticks)(void *ctx);
} bp_hal_t;

/* What the board knows about itself at boot (HELLO_ACK, PROBE_ACK, EVENT boot). */
typedef struct {
    uint32_t boot_id;      /* random per boot, never 0: drawn with the entropy source on (FX-A6) */
    uint32_t boot_count;   /* RTC_NOINIT: survives software restarts only (diagnostic) */
    uint32_t build_number; /* the image's own (bp_image_desc_t) */
    uint16_t chip_rev;     /* major * 100 + minor */
    uint8_t reset_reason;  /* esp_reset_reason_t; an EN-pin reset reads power-on: never a reset detector */
    uint8_t ota_state;     /* BP_OTA_STATE_* */
    uint32_t rtc_tick_q19; /* how long one of rtc_ticks takes, µs · 2^19, measured at this start (0: unknown) */
    uint8_t mac[6];
    uint8_t fw_version[16]; /* PROJECT_VER "b<n>-<variant>", NUL-padded */
    uint8_t git_sha[20];
} bp_boot_info_t;

#endif /* BP_HAL_H */
