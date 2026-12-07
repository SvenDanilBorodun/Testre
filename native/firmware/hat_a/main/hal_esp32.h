/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The ESP32 side of bp_hal.h on the Waveshare Bus Servo Driver HAT (A); see hal_esp32.c. */
#ifndef BP_HAL_ESP32_H
#define BP_HAL_ESP32_H

#include "board.h"

/* Reads the boot identity, sets up both UARTs and the BOOT key, and starts the bus task, the link
 * task and the 100 Hz timer around the board. Returns once everything runs. */
void hal_esp32_start(bp_board_t *board);

#endif /* BP_HAL_ESP32_H */
