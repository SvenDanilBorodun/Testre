/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The ESP32 side of bp_hal.h on the Waveshare Bus Servo Driver HAT (A): hal_bus.c is the bus task's half,
 * hal_link.c the link task's, hal_esp32.c what runs before either. */
#ifndef BP_HAL_ESP32_H
#define BP_HAL_ESP32_H

#include "board.h"
#include "dfu.h"

/* Reads the boot identity, sets the link and the board up (prod and bench: with the kernel) and starts the
 * bus task and the link task. Returns once both run. */
void hal_esp32_start(void);

/* ── the bus task's half ── */
/* Starts the bus task on core 1 and the 100 Hz tick that wakes it. */
void hal_bus_start(bp_board_t *board);
int64_t hal_bus_now(void *ctx); /* the board's clock (the link task reads it too) */
void hal_bus_send(void *ctx, const uint8_t *data, size_t n);
size_t hal_bus_recv(void *ctx, uint8_t *buf, size_t n, int64_t deadline_us, int64_t *first_byte_us);
/* The RTC timer's count: it goes on through a restart and begins at 0 with the power. Waits up to a tick (7 µs). */
uint64_t hal_bus_rtc_ticks(void *ctx);
/* 1 while the BOOT key's pin reads low (R4). */
int hal_bus_io0_low(void *ctx);

/* ── the link task's flash (hal_update.c) ── */
extern bp_update_hal_t hal_update;
/* What the start finds in the flash, before either task runs: fills the update's part of *info and judges what became
 * of an image on trial (core/dfu.h). 0: the running image is on trial and failed its self-test; restart now. */
int hal_update_boot(bp_boot_info_t *info, bp_board_t *board);

/* ── the link task's half ── */
/* The host link's UART, for hal_link_write; then the link task on core 0. */
void hal_link_setup(void);
void hal_link_start(bp_board_t *board);
int hal_link_write(void *ctx, const uint8_t *data, size_t n);

#endif /* BP_HAL_ESP32_H */
