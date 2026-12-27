/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The faults and readings of the image that build.sh --qemu-board runs beside the shipped one; see
 * qemu_hooks.c. Never part of an image that leaves the container. */
#ifndef BP_QEMU_HOOKS_H
#define BP_QEMU_HOOKS_H

#include "board.h"

void qemu_hooks_start(void);
int qemu_io0_low(void);                   /* instead of the pin, which QEMU always reads low */
void qemu_bus_hook(void);                 /* the bus task, before every tick */
void qemu_link_hook(bp_board_t *board);   /* the link task, every pass of its loop */
int qemu_monitor_heard(int restart);      /* around the bus monitor's verdict */
uint64_t qemu_rtc_ticks(void);            /* instead of rtc_time_get */
void qemu_slow_start(void);               /* the start's flash work, every start */

#endif /* BP_QEMU_HOOKS_H */
