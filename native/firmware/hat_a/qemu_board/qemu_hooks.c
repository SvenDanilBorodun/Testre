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
 *   a       the link task calls abort()           i  the bus task spins with interrupts off
 *   f<ms>   both cores stall with the caches off for ms, as one flash erase does, under the flash rule
 *   e       a real sector of ota_1 erased, written and read back through esp_partition, under the flash rule
 *   s       bytes of stack the bus task and the link task have never used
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
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define CTL_UART UART_NUM_2

static volatile int s_key;
static volatile char s_bus_fault, s_link_order;
static volatile int s_link_arg;
static TaskHandle_t s_bus, s_link;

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
    if (s_bus_fault == 'p') *(volatile int *)0 = 1;
    if (s_bus_fault == 'i') portDISABLE_INTERRUPTS();
    while (s_bus_fault != 0) {
    }
}

void qemu_link_hook(bp_board_t *board)
{
    char text[64], order = s_link_order;
    int64_t t0;
    int ok = 1;
    s_link = xTaskGetCurrentTaskHandle();
    if (order == 0) return;
    if (order == 'a') abort();
    while (order == 'H') {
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
            snprintf(text, sizeof text, "s %u %u\n", (unsigned)uxTaskGetStackHighWaterMark(s_bus),
                     (unsigned)uxTaskGetStackHighWaterMark(s_link));
            reply(text);
            break;
        case 'H':
            s_bus_fault = 'h';
            s_link_order = 'H';
            break;
        case 'h':
        case 'p':
        case 'i':
            s_bus_fault = line[0];
            break;
        case 'a':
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
    ESP_ERROR_CHECK(uart_driver_install(CTL_UART, 256, 256, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_set_baudrate(CTL_UART, 115200));
    xTaskCreatePinnedToCore(control, "qemu_ctl", 4096, NULL, 2, NULL, 0);
}
