/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The bus-cycle monitor rule and the flash rule (spec B, B08 acceptance 15; appendix protocol §3.6,
 * §5.2; FX-A3, FX-B5). Pure: the counters and the clock are the caller's (the link task samples them
 * every 50 ms, bp_board_link_monitor). Portable C11, <stdint.h> fixed-width types only.
 *
 * bus_progress: one counter, the HAL's (bp_hal_t.progress), counted in one place, core/busio.c:
 * once per bus transaction of every caller (the boot probe, the diagnostics, the kernel) and once
 * per bus tick (board.c, so a BUS_SILENT cycle that sends nothing is progress too). A long boot
 * probe therefore moves it (FW-3). flash_epoch: whoever writes flash increments it
 * before and after the operation (odd = in progress); flash writes stall both cores. The monitor
 * restarts the chip only when, outside PASSTHROUGH and UPDATE, bus_progress has not moved for
 * ≥ 200 ms AND flash_epoch was even and unchanged over that span.
 *
 * Flash is written only in UPDATE, PASSTHROUGH, LIMP, HOLD (idle: nothing moves) and the mask-0 fault states
 * (BUS_SILENT, PROVISION_FAULT with every servo off); a request in any other state is deferred until
 * one of those is reached, never executed there.
 */
#ifndef BP_MONITOR_H
#define BP_MONITOR_H

#include <stdint.h>

#define BP_MONITOR_SAMPLE_US 50000
#define BP_MONITOR_HANG_US 200000

typedef struct {
    uint8_t started;
    uint32_t progress;  /* the last bus_progress seen */
    uint32_t epoch;     /* flash_epoch when the current quiet span began */
    int64_t since_us;   /* when the current quiet span began */
} bp_monitor_t;

void bp_monitor_init(bp_monitor_t *m);

/* One sample: 1 when the chip must be restarted. The clock was read before and after the counters: a
 * quiet span is counted from the later reading to the earlier one, so a sampler held up between two of
 * its readings never makes a running bus look quiet. */
int bp_monitor_should_restart(bp_monitor_t *m, uint32_t bus_progress, uint32_t flash_epoch, int64_t before_us,
                              int64_t after_us, uint8_t kernel_state);

/* May flash be written in this state? */
int bp_flash_allowed(uint8_t kernel_state, uint8_t torque_mask);

typedef struct {
    uint32_t epoch;
    uint8_t pending; /* a request waits for a state that allows it */
} bp_flash_t;

/* A flash write is wanted: 1 = write it now (bracketed by bp_flash_begin/end); 0 = deferred. */
int bp_flash_request(bp_flash_t *f, uint8_t kernel_state, uint8_t torque_mask);

/* A deferred request, polled: 1 = it may run now (no longer pending). */
int bp_flash_poll(bp_flash_t *f, uint8_t kernel_state, uint8_t torque_mask);

void bp_flash_begin(bp_flash_t *f);
void bp_flash_end(bp_flash_t *f);

#endif /* BP_MONITOR_H */
