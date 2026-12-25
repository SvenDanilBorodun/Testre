/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The bus task and its servo bus (spec B, B03, B09; D-B4, D-B5). Every line of this file runs on the bus
 * task (or on the tick that wakes it): it allocates nothing, logs nothing and touches no flash
 * (test_native_hat_a_static.py).
 *
 * Servo bus: UART1, 1 Mbaud 8N1, TX GPIO19, RX GPIO18, reaching the bus through SW1 in its ESP32
 * position. Plain UART: the HAT switches the half-duplex direction from the TX line itself (a low TX
 * enables the driver and disables the receiver), so no direction pin is driven, no RS-485 mode set and no
 * echo of the board's own bytes expected.
 * The task runs on core 1 at configMAX_PRIORITIES - 2, woken by a 100 Hz esp_timer ISR and watched by the
 * 1 s task watchdog; nothing else of ours runs on that core.
 *
 * The tick wakes it through a semaphore, never through a task notification. The tick's interrupt runs on core 0, and a
 * flash write suspends both schedulers; core 0's comes back a moment earlier. A notification given in that moment parks
 * the task in the list of tasks to wake of core 0 (ESP-IDF v6.1.1, tasks.c, vTaskGenericNotifyGiveFromISR:
 * xPendingReadyList[xCurCoreID]), which core 1 never empties: the task sleeps until the next flash write, after the last
 * one until the watchdog restarts the board, or the next tick ends in an assert (seen in an emulator, 1 in some 2 000 chunks
 * of an update). A semaphore parks it in the list of its own core (xTaskRemoveFromEventList).
 */
#include "hal_esp32.h"

#include "driver/gpio.h"
#include "driver/uart.h"
#include "esp_attr.h"
#include "esp_check.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "soc/rtc.h"

#define BUS_UART UART_NUM_1
#define BUS_BAUD 1000000
#define BUS_TX_PIN 19
#define BUS_RX_PIN 18
#define BUS_RX_BUF 1024
#define BUS_PRIORITY (configMAX_PRIORITIES - 2)
#define BUS_STACK 8192
#define LONG_WAIT_US 2000 /* a wait longer than this blocks on the driver, so the idle task (and its watchdog) runs */

static StackType_t s_bus_stack[BUS_STACK];
static StaticTask_t s_bus_tcb;
static StaticSemaphore_t s_tick_buffer;
static SemaphoreHandle_t s_tick;

int64_t hal_bus_now(void *ctx)
{
    (void)ctx;
    return esp_timer_get_time();
}

void hal_bus_send(void *ctx, const uint8_t *data, size_t n)
{
    (void)ctx;
    uart_flush_input(BUS_UART);
    uart_write_bytes(BUS_UART, data, n);
    uart_wait_tx_done(BUS_UART, pdMS_TO_TICKS(20));
}

size_t hal_bus_recv(void *ctx, uint8_t *buf, size_t n, int64_t deadline_us, int64_t *first_byte_us)
{
    size_t got = 0;
    (void)ctx;
    while (got < n) {
        size_t want = 0;
        int64_t left = deadline_us - esp_timer_get_time();
        int r;
        uart_get_buffered_data_len(BUS_UART, &want);
        if (want > n - got) want = n - got;
        if (want == 0 && left > LONG_WAIT_US) r = uart_read_bytes(BUS_UART, buf + got, 1, 1); /* a tick at most */
        else r = want > 0 ? uart_read_bytes(BUS_UART, buf + got, want, 0) : 0;
        if (r > 0) {
            if (got == 0 && first_byte_us != NULL) *first_byte_us = esp_timer_get_time();
            got += (size_t)r;
        } else if (left <= 0) {
            break;
        }
    }
    return got;
}

/* The raw count and not esp_rtc_get_time_us(): that keeps books of its own in RTC memory, and when they do not add up
 * (a reset while it wrote them) it values the whole count by the newest calibration, which is a jump. */
uint64_t hal_bus_rtc_ticks(void *ctx)
{
    (void)ctx;
    return rtc_time_get();
}

int hal_bus_io0_low(void *ctx)
{
    (void)ctx;
    return gpio_get_level(GPIO_NUM_0) == 0;
}

static void IRAM_ATTR tick_isr(void *arg)
{
    BaseType_t woken = pdFALSE;
    (void)arg;
    xSemaphoreGiveFromISR(s_tick, &woken);
    if (woken == pdTRUE) esp_timer_isr_dispatch_need_yield();
}

static void bus_task(void *arg)
{
    bp_board_t *board = arg;
    const uart_config_t bus = {
        .baud_rate = BUS_BAUD,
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
    /* Installed here, so its interrupt runs on this task's core. No TX buffer: a write returns once its
     * bytes are in the FIFO, and uart_wait_tx_done once they have left the line. */
    ESP_ERROR_CHECK(uart_driver_install(BUS_UART, BUS_RX_BUF, 0, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(BUS_UART, &bus));
    ESP_ERROR_CHECK(uart_set_pin(BUS_UART, BUS_TX_PIN, BUS_RX_PIN, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
    /* Every received byte reaches the buffer at once (the first-byte time of DIAG_BUS_TIMING). */
    ESP_ERROR_CHECK(uart_set_rx_full_threshold(BUS_UART, 1));
    ESP_ERROR_CHECK(gpio_config(&io0));
    ESP_ERROR_CHECK(esp_task_wdt_add(NULL));
    for (;;) {
        xSemaphoreTake(s_tick, portMAX_DELAY);
        esp_task_wdt_reset();
        bp_board_bus_tick(board);
        /* The slots this tick ran over are skipped, never caught up (§5.2): the next one starts on time,
         * and the task always waits in between, so the idle task runs even when every cycle is too long. */
        xSemaphoreTake(s_tick, 0);
    }
}

void hal_bus_start(bp_board_t *board)
{
    static esp_timer_handle_t timer;
    const esp_timer_create_args_t tick = {
        .callback = tick_isr,
        .arg = NULL,
        .dispatch_method = ESP_TIMER_ISR,
        .name = "bp_tick",
        .skip_unhandled_events = true,
    };
    s_tick = xSemaphoreCreateBinaryStatic(&s_tick_buffer);
    xTaskCreateStaticPinnedToCore(bus_task, "bp_bus", BUS_STACK, board, BUS_PRIORITY, s_bus_stack, &s_bus_tcb, 1);
    ESP_ERROR_CHECK(esp_timer_create(&tick, &timer));
    ESP_ERROR_CHECK(esp_timer_start_periodic(timer, BP_TICK_US));
}
