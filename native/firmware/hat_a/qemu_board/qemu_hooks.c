/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * Test only: what tools/qemu_board.py cannot do to the shipped image from outside. tools/fwbuild.py stages a
 * copy of the project, adds this file and four calls to it (HOOK_EDITS there), and runs that image under
 * QEMU after the shipped one. UART2 (QEMU's third serial) takes one command per line and answers each:
 *   k<0|1>  the BOOT key                          h  the bus task spins for ever
 *   H       both tasks spin for ever              p  the bus task writes to address 0 (panic)
 *   b       the bus monitor is deaf and the bus task sleeps for ever: only the bus task's own place
 *           under the task watchdog is left (both cores' idle tasks run on)
 *   c<ms>   the bus task's next cycle takes ms longer
 *   d<ms>   every pass of the link task takes ms longer, until d0: a flood then always finds it busy
 *   a       the link task calls abort()           i  the bus task spins with interrupts off
 *   l       the link task sleeps for ever         L  the link task spins for ever
 *   f<ms>   both cores stall with the caches off for ms, as one flash erase does, under the flash rule
 *   e       a real sector of ota_1 erased, written and read back through esp_partition, under the flash rule
 *   s       bytes of stack the bus task and the link task have never used, and the link task's longest pass, µs
 *           (since the last s), which its task watchdog holds to 1 s
 * Every start of this image takes 1.5 s longer over its flash work, as damaged NVS does that has to be erased: longer than
 * the task watchdog, which the idle task must go on feeding meanwhile, or no scenario of this image begins.
 * And the one thing the chip does and QEMU cannot: a software reset after which the image starts. qemu_board.py resets
 * the machine instead, whose RTC timer then begins at 0; so after an ordered crash this image counts on from where the
 * timer stood. Whether RTC memory and timer really outlive a software reset is the bench's to see (HIL).
 */
#include "qemu_hooks.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "driver/uart.h"
#include "esp_attr.h"
#include "esp_partition.h"
#include "esp_private/cache_utils.h"
#include "esp_rom_sys.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "soc/rtc.h"

#define CTL_UART UART_NUM_2

static volatile int s_key;
static volatile char s_bus_fault, s_link_order;
static volatile int s_link_arg, s_long_ms, s_dawdle_ms, s_monitor_deaf;
static TaskHandle_t s_bus, s_link;
static int64_t s_last_pass, s_longest_pass;

#define CRASHED 0x43A54ED0u
static RTC_NOINIT_ATTR uint32_t s_crashed;
static RTC_NOINIT_ATTR uint64_t s_ticks_at_crash;
static uint64_t s_ticks_before;

static void reply(const char *text)
{
    uart_write_bytes(CTL_UART, text, strlen(text));
}

/* noinline: inlined into its caller it would run from the flash it switches off. */
static void IRAM_ATTR __attribute__((noinline)) stall(uint32_t us)
{
    spi_flash_disable_interrupts_caches_and_other_cpu();
    esp_rom_delay_us(us);
    spi_flash_enable_interrupts_caches_and_other_cpu();
}

static int erase_and_write(void)
{
    static const char text[] = "written by qemu_hooks.c";
    char back[sizeof text];
    const esp_partition_t *p = esp_partition_find_first(ESP_PARTITION_TYPE_APP, ESP_PARTITION_SUBTYPE_APP_OTA_1, NULL);
    return p != NULL && esp_partition_erase_range(p, 0, p->erase_size) == ESP_OK &&
           esp_partition_write(p, 0, text, sizeof text) == ESP_OK &&
           esp_partition_read(p, 0, back, sizeof back) == ESP_OK && memcmp(back, text, sizeof text) == 0;
}

int qemu_io0_low(void)
{
    return s_key;
}

void qemu_bus_hook(void)
{
    s_bus = xTaskGetCurrentTaskHandle();
    if (s_long_ms > 0) {
        esp_rom_delay_us((uint32_t)s_long_ms * 1000u);
        s_long_ms = 0;
    }
    if (s_bus_fault == 'b') vTaskSuspend(NULL);
    if (s_bus_fault == 'p') *(volatile int *)0 = 1;
    if (s_bus_fault == 'i') portDISABLE_INTERRUPTS();
    while (s_bus_fault != 0) {
    }
}

int qemu_monitor_heard(int restart)
{
    return restart && !s_monitor_deaf;
}

void qemu_slow_start(void)
{
    esp_rom_delay_us(1500000);
}

uint64_t qemu_rtc_ticks(void)
{
    return s_ticks_before + rtc_time_get();
}

/* The next start follows a crash. */
static void crash_is_near(void)
{
    s_ticks_at_crash = qemu_rtc_ticks();
    s_crashed = CRASHED;
}

void qemu_link_hook(bp_board_t *board)
{
    char text[64], order = s_link_order;
    int64_t t0 = esp_timer_get_time();
    int ok = 1;
    s_link = xTaskGetCurrentTaskHandle();
    if (s_dawdle_ms > 0) esp_rom_delay_us((uint32_t)s_dawdle_ms * 1000u);
    if (s_last_pass != 0 && t0 - s_last_pass > s_longest_pass) s_longest_pass = t0 - s_last_pass;
    s_last_pass = t0;
    if (order == 0) return;
    if (order == 'a') abort();
    if (order == 'l') vTaskSuspend(NULL);
    while (order == 'H' || order == 'L') {
    }
    /* deferred until the arm's state allows it, as B10's writes will be */
    if (!bp_board_flash_poll(board) && !bp_board_flash_request(board)) return;
    s_link_order = 0;
    bp_board_flash_begin(board);
    t0 = esp_timer_get_time();
    if (order == 'f') stall((uint32_t)s_link_arg * 1000u);
    else ok = erase_and_write();
    t0 = esp_timer_get_time() - t0;
    bp_board_flash_end(board);
    snprintf(text, sizeof text, "%c %s %lld\n", order, ok ? "ok" : "failed", (long long)t0);
    reply(text);
}

static void control(void *arg)
{
    char line[16], text[64];
    size_t n = 0;
    (void)arg;
    for (;;) {
        char c;
        if (uart_read_bytes(CTL_UART, &c, 1, portMAX_DELAY) != 1) continue;
        if (c != '\n') {
            if (n < sizeof line - 1u) line[n++] = c;
            continue;
        }
        line[n] = '\0';
        n = 0;
        switch (line[0]) {
        case 'k':
            s_key = line[1] == '1';
            reply("k ok\n");
            break;
        case 's':
            snprintf(text, sizeof text, "s %u %u %lld\n", (unsigned)uxTaskGetStackHighWaterMark(s_bus),
                     (unsigned)uxTaskGetStackHighWaterMark(s_link), (long long)s_longest_pass);
            s_longest_pass = 0;
            reply(text);
            break;
        case 'H':
            crash_is_near();
            s_bus_fault = 'h';
            s_link_order = 'H';
            break;
        case 'c':
            s_long_ms = atoi(line + 1);
            break;
        case 'd':
            s_dawdle_ms = atoi(line + 1);
            break;
        case 'b':
            crash_is_near();
            s_monitor_deaf = 1;
            s_bus_fault = 'b';
            break;
        case 'h':
        case 'p':
        case 'i':
            crash_is_near();
            s_bus_fault = line[0];
            break;
        case 'a':
        case 'l':
        case 'L':
            crash_is_near();
            s_link_order = line[0];
            break;
        case 'e':
        case 'f':
            s_link_arg = atoi(line + 1);
            s_link_order = line[0];
            break;
        default:
            reply("?\n");
        }
    }
}

void qemu_hooks_start(void)
{
    if (s_crashed == CRASHED) s_ticks_before = s_ticks_at_crash;
    s_crashed = 0;
    ESP_ERROR_CHECK(uart_driver_install(CTL_UART, 256, 256, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_set_baudrate(CTL_UART, 115200));
    xTaskCreatePinnedToCore(control, "qemu_ctl", 4096, NULL, 2, NULL, 0);
}
