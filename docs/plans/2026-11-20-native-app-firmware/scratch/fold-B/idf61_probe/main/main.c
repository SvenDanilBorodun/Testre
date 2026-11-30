/* fold-B toolchain probe for spec B rev 4 (ESP-IDF v6.1.x): not product code.
   Exercises every IDF API the revised spec leans on. */
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/uart.h"
#include "driver/gpio.h"
#include "esp_timer.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "esp_random.h"
#include "esp_task_wdt.h"
#include "esp_app_desc.h"
#include "bootloader_random.h"
#include "nvs_flash.h"
#include "nvs.h"
#include "psa/crypto.h"

/* FX-A5: a custom application description at a fixed offset (after esp_app_desc_t). */
typedef struct { char magic[4]; uint32_t build_number; uint8_t variant, board_kind, proto_min, proto_max; uint8_t reserved[4]; } bp_image_desc_t;
const __attribute__((section(".rodata_custom_desc"))) bp_image_desc_t bp_image_desc = {
    {'E','D','B','D'}, 7u, 1u, 1u, 1u, 1u, {0} };

static TaskHandle_t s_bus_task;
static void tick_cb(void *arg) { (void)arg; vTaskNotifyGiveFromISR(s_bus_task, NULL); }

static void bus_task(void *arg) {
    (void)arg;
    uint8_t req[14] = {0xFF, 0xFF, 0xFE, 0x0A, 0x82, 56, 6, 1, 2, 3, 4, 5, 6, 0};
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        uart_flush_input(UART_NUM_1);
        uart_write_bytes(UART_NUM_1, (const char *)req, sizeof req);
        uart_wait_tx_done(UART_NUM_1, pdMS_TO_TICKS(2));
        (void)gpio_get_level(GPIO_NUM_0);          /* R4: BOOT key read at runtime */
    }
}

/* PROV_UNLOCK: raw r||s ECDSA-P256-SHA256 verify through PSA (mbedTLS 4 removed mbedtls/ecdsa.h). */
static int verify_raw(const uint8_t pub65[65], const uint8_t *msg, size_t n, const uint8_t sig64[64]) {
    psa_key_attributes_t a = PSA_KEY_ATTRIBUTES_INIT;
    psa_set_key_type(&a, PSA_KEY_TYPE_ECC_PUBLIC_KEY(PSA_ECC_FAMILY_SECP_R1));
    psa_set_key_bits(&a, 256);
    psa_set_key_usage_flags(&a, PSA_KEY_USAGE_VERIFY_MESSAGE);
    psa_set_key_algorithm(&a, PSA_ALG_ECDSA(PSA_ALG_SHA_256));
    psa_key_id_t k = 0;
    if (psa_import_key(&a, pub65, 65, &k) != PSA_SUCCESS) return -1;
    psa_status_t st = psa_verify_message(k, PSA_ALG_ECDSA(PSA_ALG_SHA_256), msg, n, sig64, 64);
    psa_destroy_key(k);
    return st == PSA_SUCCESS ? 0 : -2;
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
    const gpio_config_t io0 = {.pin_bit_mask = 1ULL << GPIO_NUM_0, .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE, .pull_down_en = GPIO_PULLDOWN_DISABLE, .intr_type = GPIO_INTR_DISABLE};
    gpio_config(&io0);
    xTaskCreatePinnedToCore(bus_task, "bus", 4096, NULL, configMAX_PRIORITIES - 2, &s_bus_task, 1);
    const esp_timer_create_args_t ta = {.callback = tick_cb, .dispatch_method = ESP_TIMER_ISR, .name = "tick"};
    esp_timer_handle_t t;
    esp_timer_create(&ta, &t);
    esp_timer_start_periodic(t, 10000);
    /* FX-D2 / FX-A6: true-random nonce and boot_id with the SAR-ADC entropy source enabled. */
    uint8_t nonce[32]; uint32_t boot_id;
    bootloader_random_enable();
    esp_fill_random(nonce, sizeof nonce);
    boot_id = esp_random();
    bootloader_random_disable();
    /* FX-C13 / FX-D2: an NVS counter. */
    nvs_flash_init();
    nvs_handle_t h;
    if (nvs_open("bp", NVS_READWRITE, &h) == ESP_OK) { uint32_t c = 0; nvs_get_u32(h, "chal", &c); nvs_set_u32(h, "chal", c + 1); nvs_commit(h); nvs_close(h); }
    /* FX-A3: OTA with sequential erase. */
    const esp_partition_t *next = esp_ota_get_next_update_partition(NULL);
    esp_ota_handle_t oh;
    if (next && esp_ota_begin(next, OTA_WITH_SEQUENTIAL_WRITES, &oh) == ESP_OK) { esp_ota_abort(oh); }
    /* FX-C16: confirm only on request. */
    esp_ota_img_states_t st;
    const esp_partition_t *run = esp_ota_get_running_partition();
    if (esp_ota_get_state_partition(run, &st) == ESP_OK && st == ESP_OTA_IMG_PENDING_VERIFY) {
        esp_ota_mark_app_valid_cancel_rollback();
    }
    psa_crypto_init();
    uint8_t pub[65] = {4}; uint8_t sig[64] = {0};
    int rc = verify_raw(pub, nonce, sizeof nonce, sig);
    const esp_app_desc_t *d = esp_app_get_description();
    char line[96];
    int n = snprintf(line, sizeof line, "reset=%d v=%s b=%lu rc=%d id=%08lx\n", (int)esp_reset_reason(), d->version,
                     (unsigned long)bp_image_desc.build_number, rc, (unsigned long)boot_id);
    uart_write_bytes(UART_NUM_0, line, n);
}
