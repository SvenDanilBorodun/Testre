/* Architect-B toolchain probe: not product code. */
#include <stdint.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/uart.h"
#include "esp_timer.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "esp_task_wdt.h"
#include "mbedtls/ecdsa.h"
#include "mbedtls/sha256.h"

static TaskHandle_t s_bus_task;
static volatile int64_t s_worst_late_us;

static void tick_cb(void *arg) { (void)arg; vTaskNotifyGiveFromISR(s_bus_task, NULL); }

static void bus_task(void *arg) {
    (void)arg;
    int64_t next = esp_timer_get_time() + 10000;
    uint8_t req[14] = {0xFF, 0xFF, 0xFE, 0x0A, 0x82, 56, 6, 1, 2, 3, 4, 5, 6, 0};
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        int64_t now = esp_timer_get_time();
        int64_t late = now - next;
        if (late > s_worst_late_us) s_worst_late_us = late;
        next += 10000;
        uart_flush_input(UART_NUM_1);
        uart_write_bytes(UART_NUM_1, (const char *)req, sizeof req);
        uart_wait_tx_done(UART_NUM_1, pdMS_TO_TICKS(2));
    }
}

static int verify_probe(const uint8_t *pub, size_t publen, const uint8_t *msg, size_t n,
                        const uint8_t *sig, size_t siglen) {
    unsigned char h[32];
    mbedtls_sha256(msg, n, h, 0);
    mbedtls_ecdsa_context ctx;
    mbedtls_ecdsa_init(&ctx);
    int rc = mbedtls_ecp_group_load(&ctx.MBEDTLS_PRIVATE(grp), MBEDTLS_ECP_DP_SECP256R1);
    if (!rc) rc = mbedtls_ecp_point_read_binary(&ctx.MBEDTLS_PRIVATE(grp), &ctx.MBEDTLS_PRIVATE(Q), pub, publen);
    if (!rc) rc = mbedtls_ecdsa_read_signature(&ctx, h, sizeof h, sig, siglen);
    mbedtls_ecdsa_free(&ctx);
    return rc;
}

void app_main(void) {
    const uart_config_t bus = {.baud_rate = 1000000, .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE, .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE, .source_clk = UART_SCLK_DEFAULT};
    uart_driver_install(UART_NUM_1, 512, 512, 0, NULL, 0);
    uart_param_config(UART_NUM_1, &bus);
    uart_set_pin(UART_NUM_1, 19, 18, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE);
    const uart_config_t host = {.baud_rate = 2000000, .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE, .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE, .source_clk = UART_SCLK_DEFAULT};
    uart_driver_install(UART_NUM_0, 2048, 2048, 0, NULL, 0);
    uart_param_config(UART_NUM_0, &host);
    xTaskCreatePinnedToCore(bus_task, "bus", 4096, NULL, configMAX_PRIORITIES - 2, &s_bus_task, 1);
    const esp_timer_create_args_t a = {.callback = tick_cb, .dispatch_method = ESP_TIMER_ISR, .name = "tick"};
    esp_timer_handle_t t;
    esp_timer_create(&a, &t);
    esp_timer_start_periodic(t, 10000);
    esp_reset_reason_t why = esp_reset_reason();
    esp_ota_img_states_t st;
    const esp_partition_t *run = esp_ota_get_running_partition();
    if (esp_ota_get_state_partition(run, &st) == ESP_OK && st == ESP_OTA_IMG_PENDING_VERIFY) {
        esp_ota_mark_app_valid_cancel_rollback();
    }
    uint8_t dummy[65] = {4};
    (void)verify_probe(dummy, sizeof dummy, (const uint8_t *)"x", 1, dummy, 8);
    char line[64];
    int n = snprintf(line, sizeof line, "reset=%d\n", (int)why);
    uart_write_bytes(UART_NUM_0, line, n);
}
