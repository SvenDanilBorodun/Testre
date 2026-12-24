/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The link task and the host link (spec B, B03, B09; D-B4, D-B5).
 *
 * Host link: UART0, 2 Mbaud 8N1, the CH343P behind the ESP32's USB-C socket (its DTR/RTS drive the
 * auto-program circuit; the ROM prints its boot log here at 115 200 baud, which nothing silences without an
 * eFuse, so the board writes one 0x00 before its first frame). No flow control: what the PC does not read is
 * lost there, and the line always drains.
 * The task runs on core 0. It takes the host's bytes, sends what the bus task has made, samples the bus
 * monitor every 50 ms, and it alone may write flash (an update, the kept record: hal_update.c). The 1 s task
 * watchdog watches it as it watches the bus task (D-20261223-link-task-watchdog): a link task that hangs would
 * leave a held arm nobody can reach, a restart keeps the arm and answers again. So nothing on this task may take a
 * second: a sector erase is 400 ms by the flash's datasheet. The one call that may, the check of a whole new image, is
 * hal_update.c's unwatched().
 */
#include "hal_esp32.h"

#include "driver/uart.h"
#include "esp_check.h"
#include "esp_freertos_hooks.h"
#include "esp_system.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

#define LINK_UART UART_NUM_0
#define LINK_BAUD 2000000
/* 20 ms of a host that sends without a pause. Only a flash write keeps this task away for longer (a sector erase, up to
 * 400 ms), and then the UART's interrupt stands still as well: more than its 128-byte FIFO holds is lost. */
#define LINK_RX_BUF 4096
/* 10 ms of the line, so an ACK never waits behind more; the longest frame (HELLO_ACK) is a tenth of it. */
#define LINK_TX_BUF 2048
#define LINK_PRIORITY (configMAX_PRIORITIES - 3)
#define LINK_STACK 8192
#define LINK_LAST_WORD_MS 100 /* ten times what a full LINK_TX_BUF takes */
#define IDLE_WAIT_MS 200 /* with a sector erase before it far inside the watchdog's second */

static StackType_t s_link_stack[LINK_STACK];
static StaticTask_t s_link_tcb;
static StaticSemaphore_t s_idled_buffer;
static SemaphoreHandle_t s_idled; /* this core's idle task has run since it was last asked */

int hal_link_write(void *ctx, const uint8_t *data, size_t n)
{
    size_t room = 0;
    (void)ctx;
    /* ESP-IDF's uart_write_bytes spins, at the caller's priority, while its buffer is full: ask first. This
     * task is the only writer, so the room can only grow in between. */
    if (uart_get_tx_buffer_free_size(LINK_UART, &room) != ESP_OK || room < n) return 0;
    return uart_write_bytes(LINK_UART, data, n) == (int)n;
}

/* In the idle task, behind the watchdog's own hook (registered at the start): when this gives, that has been fed. */
static bool idled(void)
{
    xSemaphoreGive(s_idled);
    return true;
}

static void link_task(void *arg)
{
    static uint8_t buf[256];
    static bp_monitor_t monitor;
    bp_board_t *board = arg;
    int64_t next_sample = 0;
    bp_monitor_init(&monitor);
    ESP_ERROR_CHECK(esp_task_wdt_add(NULL));
    for (;;) {
        esp_task_wdt_reset();
        /* The first answer waits for the boot probe, so HELLO_ACK always carries its result. */
        if (!bp_board_link_probed(board)) {
            vTaskDelay(1);
        } else {
            size_t avail = 0;
            int r = uart_read_bytes(LINK_UART, buf, 1, 1); /* until a byte comes, a tick at most */
            if (r > 0) {
                uart_get_buffered_data_len(LINK_UART, &avail);
                if (avail > sizeof buf - 1u) avail = sizeof buf - 1u;
                if (avail > 0) r += uart_read_bytes(LINK_UART, buf + 1, avail, 0);
                bp_board_link_rx(board, buf, (size_t)r);
            }
            bp_board_link_pump(board);
            if (bp_board_link_restart(board)) { /* a host's command, whose ACK leaves first */
                uart_wait_tx_done(LINK_UART, pdMS_TO_TICKS(LINK_LAST_WORD_MS));
                esp_restart();
            }
        }
        if (esp_timer_get_time() < next_sample) continue;
        next_sample = esp_timer_get_time() + BP_MONITOR_SAMPLE_US;
        if (bp_board_link_monitor(board, &monitor)) esp_restart(); /* adopt, hold, RESTART_HOLD (§5.1) */
        /* A host whose next bytes are always here already must not starve this core's idle task: its watchdog would
         * restart us, and in an image's first start that is held against the image (core/dfu.h). So it is asked whether
         * it has run, and waited for if not. A wait of fixed length proves nothing: one tick may end at once, and how
         * much the idle task needs is a matter of the core's speed. */
        xSemaphoreTake(s_idled, pdMS_TO_TICKS(IDLE_WAIT_MS));
    }
}

void hal_link_setup(void)
{
    const uart_config_t link = {
        .baud_rate = LINK_BAUD,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    ESP_ERROR_CHECK(uart_driver_install(LINK_UART, LINK_RX_BUF, LINK_TX_BUF, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(LINK_UART, &link));
}

void hal_link_start(bp_board_t *board)
{
    s_idled = xSemaphoreCreateBinaryStatic(&s_idled_buffer);
    ESP_ERROR_CHECK(esp_register_freertos_idle_hook_for_cpu(idled, 0));
    xTaskCreateStaticPinnedToCore(link_task, "bp_link", LINK_STACK, board, LINK_PRIORITY, s_link_stack, &s_link_tcb, 0);
}
