/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * bp_hal.h on the ESP32 of the Waveshare Bus Servo Driver HAT (A) (spec B, B03; D-B4, D-B5).
 *
 * Host link: UART0, 2 Mbaud 8N1, the CH343P behind the ESP32's USB-C socket (its DTR/RTS drive the
 * auto-program circuit; the ROM prints its boot log here at 115 200 baud, which nothing silences
 * without an eFuse, so the board writes one 0x00 before its first frame).
 * Servo bus: UART1, 1 Mbaud 8N1, TX GPIO19, RX GPIO18, reaching the bus through SW1 in its ESP32
 * position. Plain UART: the HAT switches the half-duplex direction from the TX line itself (a low
 * TX enables the driver and disables the receiver), so no direction pin is driven, no RS-485 mode
 * set and no echo of the board's own bytes expected.
 * Tasks: the bus task on core 1 at configMAX_PRIORITIES - 2, woken by a 100 Hz esp_timer ISR and
 * watched by the task watchdog; the link task on core 0, started once the boot probe is done.
 * Boot identity: a random boot_id drawn with the entropy source on (the one reset detector), an
 * RTC_NOINIT boot counter (software restarts only), the reset reason, chip revision and MAC.
 * BOOT key: IO0 is an input with its pull-up (R4; the kernel reads it, B08).
 */
#include "hal_esp32.h"

#include <string.h>

#include "bootloader_random.h"
#include "driver/gpio.h"
#include "driver/uart.h"
#include "esp_app_desc.h"
#include "esp_attr.h"
#include "esp_chip_info.h"
#include "esp_mac.h"
#include "esp_ota_ops.h"
#include "esp_random.h"
#include "esp_system.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "image_desc.h"

#define BP_LINK_UART UART_NUM_0
#define BP_BUS_UART UART_NUM_1
#define BP_LINK_BAUD 2000000
#define BP_BUS_BAUD 1000000
#define LINK_RX_BUF 4096
#define LINK_TX_BUF 8192
#define BUS_RX_BUF 1024
#define TASK_STACK 8192
#define BUS_PRIORITY (configMAX_PRIORITIES - 2)
#define LINK_PRIORITY (configMAX_PRIORITIES - 3)
#define LONG_WAIT_US 2000 /* a wait longer than this sleeps in ticks, so the idle task (and the TWDT) runs */
#define RTC_MAGIC 0xEDB0B007u

static RTC_NOINIT_ATTR uint32_t s_rtc_magic;
static RTC_NOINIT_ATTR uint32_t s_rtc_boot_count;

static SemaphoreHandle_t s_mutex;
static TaskHandle_t s_bus_task;

/* ── bp_hal_t ────────────────────────────────────────────────────────────── */
static int64_t hal_now(void *ctx)
{
    (void)ctx;
    return esp_timer_get_time();
}

static void hal_link_write(void *ctx, const uint8_t *data, size_t n)
{
    (void)ctx;
    uart_write_bytes(BP_LINK_UART, data, n);
}

static void hal_bus_send(void *ctx, const uint8_t *data, size_t n)
{
    (void)ctx;
    uart_flush_input(BP_BUS_UART);
    uart_write_bytes(BP_BUS_UART, data, n);
    uart_wait_tx_done(BP_BUS_UART, pdMS_TO_TICKS(20));
}

static size_t hal_bus_recv(void *ctx, uint8_t *buf, size_t n, int64_t deadline_us, int64_t *first_byte_us)
{
    size_t got = 0;
    (void)ctx;
    while (got < n) {
        size_t avail = 0;
        int64_t now;
        uart_get_buffered_data_len(BP_BUS_UART, &avail);
        if (avail > 0) {
            int r;
            if (got == 0 && first_byte_us != NULL) *first_byte_us = esp_timer_get_time();
            if (avail > n - got) avail = n - got;
            r = uart_read_bytes(BP_BUS_UART, buf + got, avail, 0);
            if (r > 0) {
                got += (size_t)r;
                continue;
            }
        }
        now = esp_timer_get_time();
        if (now >= deadline_us) break;
        if (deadline_us - now > LONG_WAIT_US) vTaskDelay(1);
    }
    return got;
}

static void hal_lock(void *ctx)
{
    (void)ctx;
    xSemaphoreTake(s_mutex, portMAX_DELAY);
}

static void hal_unlock(void *ctx)
{
    (void)ctx;
    xSemaphoreGive(s_mutex);
}

/* The bus progress counter core/busio.c counts (FW-3); the link task's monitor samples it (B09). */
static volatile uint32_t s_bus_progress;

static const bp_hal_t s_hal = {NULL, hal_now, hal_link_write, hal_bus_send, hal_bus_recv, hal_lock, hal_unlock,
                               &s_bus_progress};

/* ── boot identity ───────────────────────────────────────────────────────── */
static uint8_t hex_nibble(char c)
{
    if (c >= '0' && c <= '9') return (uint8_t)(c - '0');
    if (c >= 'a' && c <= 'f') return (uint8_t)(c - 'a' + 10);
    if (c >= 'A' && c <= 'F') return (uint8_t)(c - 'A' + 10);
    return 0;
}

static void boot_info(bp_boot_info_t *info)
{
    static const char sha[] = BP_GIT_SHA_HEX;
    const esp_app_desc_t *app = esp_app_get_description();
    const esp_partition_t *running = esp_ota_get_running_partition();
    esp_ota_img_states_t state;
    esp_chip_info_t chip;
    size_t k;

    memset(info, 0, sizeof *info);
    /* The SAR ADC feeds the RNG only between these two calls (no radio runs): a true-random boot_id. */
    bootloader_random_enable();
    do {
        info->boot_id = esp_random();
    } while (info->boot_id == 0u);
    bootloader_random_disable();
    if (s_rtc_magic != RTC_MAGIC) {
        s_rtc_magic = RTC_MAGIC;
        s_rtc_boot_count = 0;
    }
    info->boot_count = ++s_rtc_boot_count;
    info->build_number = bp_image_desc.build_number;
    esp_chip_info(&chip);
    info->chip_rev = chip.revision;
    info->reset_reason = (uint8_t)esp_reset_reason();
    esp_efuse_mac_get_default(info->mac);
    info->ota_state = (running != NULL && esp_ota_get_state_partition(running, &state) == ESP_OK &&
                       state == ESP_OTA_IMG_PENDING_VERIFY)
                          ? BP_OTA_STATE_PENDING_VERIFY
                          : BP_OTA_STATE_VALID;
    memcpy(info->fw_version, app->version, strnlen(app->version, sizeof info->fw_version));
    for (k = 0; k < sizeof info->git_sha && 2u * k + 1u < sizeof sha - 1u; k++)
        info->git_sha[k] = (uint8_t)(hex_nibble(sha[2u * k]) << 4 | hex_nibble(sha[2u * k + 1u]));
}

/* ── tasks ───────────────────────────────────────────────────────────────── */
static void IRAM_ATTR tick_isr(void *arg)
{
    BaseType_t woken = pdFALSE;
    (void)arg;
    vTaskNotifyGiveFromISR(s_bus_task, &woken);
    if (woken == pdTRUE) esp_timer_isr_dispatch_need_yield();
}

static void bus_task(void *arg)
{
    bp_board_t *board = arg;
    const uart_config_t bus = {
        .baud_rate = BP_BUS_BAUD,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    /* Installed here, so its interrupt runs on this task's core. No TX buffer: a write returns once
     * its bytes are in the FIFO, and uart_wait_tx_done once they have left the line. */
    ESP_ERROR_CHECK(uart_driver_install(BP_BUS_UART, BUS_RX_BUF, 0, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(BP_BUS_UART, &bus));
    ESP_ERROR_CHECK(uart_set_pin(BP_BUS_UART, 19, 18, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
    /* Every received byte reaches the buffer at once (the first-byte time of DIAG_BUS_TIMING). */
    ESP_ERROR_CHECK(uart_set_rx_full_threshold(BP_BUS_UART, 1));
    ESP_ERROR_CHECK(esp_task_wdt_add(NULL));
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        esp_task_wdt_reset();
        bp_board_bus_tick(board);
    }
}

static void link_task(void *arg)
{
    bp_board_t *board = arg;
    uint8_t buf[256];
    /* The first answer waits for the boot probe, so HELLO_ACK always carries a probe result. */
    while (!bp_board_probed(board)) vTaskDelay(pdMS_TO_TICKS(5));
    for (;;) {
        size_t avail = 0;
        int r = uart_read_bytes(BP_LINK_UART, buf, 1, portMAX_DELAY);
        if (r <= 0) continue;
        bp_board_link_rx(board, buf, (size_t)r);
        uart_get_buffered_data_len(BP_LINK_UART, &avail);
        while (avail > 0) {
            r = uart_read_bytes(BP_LINK_UART, buf, avail > sizeof buf ? sizeof buf : avail, 0);
            if (r <= 0) break;
            bp_board_link_rx(board, buf, (size_t)r);
            avail = avail > (size_t)r ? avail - (size_t)r : 0;
        }
    }
}

void hal_esp32_start(bp_board_t *board)
{
    bp_boot_info_t info;
    esp_timer_handle_t timer;
    const uart_config_t link = {
        .baud_rate = BP_LINK_BAUD,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    const gpio_config_t io0 = {
        .pin_bit_mask = 1ULL << GPIO_NUM_0,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    const esp_timer_create_args_t tick = {
        .callback = tick_isr,
        .arg = NULL,
        .dispatch_method = ESP_TIMER_ISR,
        .name = "bp_tick",
        .skip_unhandled_events = true,
    };

    boot_info(&info);
    s_mutex = xSemaphoreCreateMutex();
    ESP_ERROR_CHECK(uart_driver_install(BP_LINK_UART, LINK_RX_BUF, LINK_TX_BUF, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(BP_LINK_UART, &link));
    ESP_ERROR_CHECK(gpio_config(&io0));
    bp_board_init(board, &s_hal, &info);
    xTaskCreatePinnedToCore(bus_task, "bp_bus", TASK_STACK, board, BUS_PRIORITY, &s_bus_task, 1);
    xTaskCreatePinnedToCore(link_task, "bp_link", TASK_STACK, board, LINK_PRIORITY, NULL, 0);
    ESP_ERROR_CHECK(esp_timer_create(&tick, &timer));
    ESP_ERROR_CHECK(esp_timer_start_periodic(timer, BP_TICK_US));
}
