/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * bp_hal.h on the ESP32 of the Waveshare Bus Servo Driver HAT (A) (spec B, B03, B09): the boot identity
 * and the start. The two tasks and their halves of the HAL are hal_bus.c and hal_link.c.
 * Boot identity: a random boot_id drawn with the entropy source on (the one reset detector), an
 * RTC_NOINIT boot counter (software restarts only), the reset reason, chip revision and MAC.
 */
#include "hal_esp32.h"

#include <string.h>

#include "bootloader_random.h"
#include "esp_app_desc.h"
#include "esp_attr.h"
#include "esp_chip_info.h"
#include "esp_mac.h"
#include "esp_ota_ops.h"
#include "esp_random.h"
#include "esp_rtc_time.h"
#include "esp_system.h"
#include "image_desc.h"
#include "kernel.h"

#define RTC_MAGIC 0xEDB0B007u

static RTC_NOINIT_ATTR uint32_t s_rtc_magic;
static RTC_NOINIT_ATTR uint32_t s_rtc_boot_count;
/* The idle time across a restart (core/watchdog.h). RTC memory and not .noinit of the internal RAM: a software or
 * watchdog reset leaves the whole RTC alone (ESP32 technical reference manual 5.9, §7.1.1), the bootloader does not
 * load anything into .rtc_noinit, and ESP-IDF keeps its own clock across restarts in RTC memory too (esp_clk.c).
 * Another image may have put other variables here: the check over the value is the core's. */
static RTC_NOINIT_ATTR bp_word_t s_idle_keep[2];

static bp_board_t s_board;
static bp_word_t s_bus_progress; /* core/busio.c counts, the link task's monitor reads (FW-3) */

static const bp_hal_t s_hal = {
    .now_us = hal_bus_now,
    .link_write = hal_link_write,
    .bus_send = hal_bus_send,
    .bus_recv = hal_bus_recv,
    .progress = &s_bus_progress,
    .idle_keep = s_idle_keep,
};

static uint8_t hex_nibble(char c)
{
    if (c >= '0' && c <= '9') return (uint8_t)(c - '0');
    if (c >= 'a' && c <= 'f') return (uint8_t)(c - 'a' + 10);
    if (c >= 'A' && c <= 'F') return (uint8_t)(c - 'A' + 10);
    return 0;
}

/* The numbers core/watchdog.c judges a restart by. */
_Static_assert(ESP_RST_POWERON == 1 && ESP_RST_SW == 3 && ESP_RST_PANIC == 4 && ESP_RST_INT_WDT == 5 &&
                   ESP_RST_TASK_WDT == 6 && ESP_RST_WDT == 7 && ESP_RST_BROWNOUT == 9,
               "the reset reasons' numbers changed");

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
    info->power_us = (int64_t)esp_rtc_get_time_us(); /* the RTC timer: every reset but a system reset leaves it running */
    esp_efuse_mac_get_default(info->mac);
    info->ota_state = (running != NULL && esp_ota_get_state_partition(running, &state) == ESP_OK &&
                       state == ESP_OTA_IMG_PENDING_VERIFY)
                          ? BP_OTA_STATE_PENDING_VERIFY
                          : BP_OTA_STATE_VALID;
    memcpy(info->fw_version, app->version, strnlen(app->version, sizeof info->fw_version));
    for (k = 0; k < sizeof info->git_sha && 2u * k + 1u < sizeof sha - 1u; k++)
        info->git_sha[k] = (uint8_t)(hex_nibble(sha[2u * k]) << 4 | hex_nibble(sha[2u * k + 1u]));
}

void hal_esp32_start(void)
{
    bp_boot_info_t info;
    boot_info(&info);
    hal_link_setup();
    bp_board_init(&s_board, &s_hal, &info);
#if BP_VARIANT != BP_VARIANT_DIAG
    {
        static bp_kernel_t kernel;
        static const bp_kernel_io_t io = {.io0_low = hal_bus_io0_low};
        bp_kernel_attach(&kernel, &s_board, &io);
    }
#endif
    hal_bus_start(&s_board);
    hal_link_start(&s_board);
}
