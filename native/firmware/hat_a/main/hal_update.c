/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The board's flash, random numbers and keys (spec B, B10; core/bp_hal.h bp_update_hal_t), all of it the link task's; and
 * what the start finds in the flash, before the tasks run.
 *
 * The slots and their selection are ESP-IDF's (app_update, CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE), the record is one NVS
 * blob, written whole or not at all. Each function that touches flash is one flash epoch (core/monitor.h).
 *
 * TIME. A sector erase stops both cores for up to 400 ms (datasheet), and the 1 s task watchdog watches both tasks. So one
 * function erases one sector, and those that may follow another in the same pass of the link task end in PAUSE: the bus
 * task gets two of its cycles, and both watchdogs are fed. The two calls that check a signature: see unwatched(). Before the tasks run, the main task does
 * its flash work at the idle task's priority: at its own it would keep core 0's idle task, which is watched too, from
 * running for as long as damaged NVS takes to be erased, and the watchdog's reset in an image's first start is held
 * against the image (core/dfu.h).
 */
#include "hal_esp32.h"

#include <string.h>

#include "authority_key.h"
#include "bootloader_common.h"
#include "bootloader_random.h"
#include "esp_check.h"
#include "esp_ota_ops.h"
#include "esp_random.h"
#include "esp_task_wdt.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "psa/crypto.h"

#define PAUSE_MS 20
#define NVS_NAMESPACE "bp"
#define NVS_KEY "record"

static bp_board_t *s_board;
static const esp_partition_t *s_slot; /* the one the running image does not lie in, */
static const esp_partition_t *s_running; /* and the one it lies in */
static nvs_handle_t s_nvs;
static int s_nvs_open;
static esp_ota_handle_t s_ota;
static psa_hash_operation_t s_hash;

/* ── before the tasks run ────────────────────────────────────────────────── */
/* NVS that cannot be read is begun anew: what is lost are the counters, never the way to the next update. */
static void open_nvs(void)
{
    if (nvs_flash_init() != ESP_OK && (nvs_flash_erase() != ESP_OK || nvs_flash_init() != ESP_OK)) return;
    s_nvs_open = nvs_open(NVS_NAMESPACE, NVS_READWRITE, &s_nvs) == ESP_OK;
}

static void read_record(bp_record_t *record)
{
    static uint8_t kept[512]; /* a later firmware's record may be longer than this one's */
    size_t size = sizeof kept;
    memset(record, 0, sizeof *record);
    if (!s_nvs_open || nvs_get_blob(s_nvs, NVS_KEY, kept, &size) != ESP_OK) return;
    memcpy(record, kept, size < sizeof *record ? size : sizeof *record);
}

static int save(void *ctx, const bp_record_t *record);

int hal_update_boot(bp_boot_info_t *info, bp_board_t *board)
{
    esp_ota_img_states_t mine, other;
    UBaseType_t priority = uxTaskPriorityGet(NULL);
    int trial, aborted, good;
    vTaskPrioritySet(NULL, tskIDLE_PRIORITY);
    s_board = board;
    s_running = esp_ota_get_running_partition();
    s_slot = esp_ota_get_next_update_partition(NULL);
    open_nvs();
    read_record(&info->record);
    trial = esp_ota_get_state_partition(s_running, &mine) != ESP_OK ? BP_DFU_UNREAD : mine == ESP_OTA_IMG_PENDING_VERIFY ? BP_DFU_ON_TRIAL : BP_DFU_SETTLED;
    aborted = esp_ota_get_state_partition(s_slot, &other) == ESP_OK &&
              (other == ESP_OTA_IMG_ABORTED || other == ESP_OTA_IMG_INVALID);
    hal_update.slot_size = s_slot->size;
    good = bp_dfu_start(info, &hal_update, NULL, (uint8_t)trial, (uint8_t)aborted);
    vTaskPrioritySet(NULL, priority);
    return good;
}

/* ── the link task ───────────────────────────────────────────────────────── */
/* For the two calls that check a signature (one of them reads the whole image first) and that nobody can feed a watchdog
 * from: 0.5 to 1.9 s in the emulator, unknown on the chip. The arm is limp in both (UPDATE, a closed gate). The link task leaves
 * the task watchdog, and works at the idle task's priority: this core's idle task is watched as well, and a longer
 * watchdog for everybody would leave the bus task alone for that long. */
static esp_err_t unwatched(esp_err_t (*call)(void))
{
    UBaseType_t priority = uxTaskPriorityGet(NULL);
    esp_err_t result;
    ESP_ERROR_CHECK(esp_task_wdt_delete(NULL));
    vTaskPrioritySet(NULL, tskIDLE_PRIORITY);
    result = call();
    vTaskPrioritySet(NULL, priority);
    ESP_ERROR_CHECK(esp_task_wdt_add(NULL));
    return result;
}

static int paused(esp_err_t result)
{
    esp_task_wdt_reset();
    vTaskDelay(pdMS_TO_TICKS(PAUSE_MS));
    return result == ESP_OK;
}

static int save(void *ctx, const bp_record_t *record)
{
    esp_err_t result = ESP_FAIL;
    (void)ctx;
    if (!s_nvs_open) return 0;
    bp_board_flash_begin(s_board);
    result = nvs_set_blob(s_nvs, NVS_KEY, record, sizeof *record);
    if (result == ESP_OK) result = nvs_commit(s_nvs);
    bp_board_flash_end(s_board);
    return paused(result);
}

/* One selection entry, whole, written now and read back: seq names the slot (seq - 1) % 2, confirmed. */
static int name_slot(const esp_partition_t *table, int k, uint32_t seq)
{
    esp_ota_select_entry_t entry, reads;
    esp_err_t result;
    memset(&entry, 0xFF, sizeof entry);
    entry.ota_seq = seq;
    entry.ota_state = ESP_OTA_IMG_VALID;
    entry.crc = bootloader_common_ota_select_crc(&entry);
    bp_board_flash_begin(s_board);
    result = esp_partition_erase_range(table, (size_t)k * table->erase_size, table->erase_size);
    if (result == ESP_OK) result = esp_partition_write(table, (size_t)k * table->erase_size, &entry, sizeof entry);
    bp_board_flash_end(s_board);
    if (!paused(result)) return 0;
    return esp_partition_read(table, (size_t)k * table->erase_size, &reads, sizeof reads) == ESP_OK &&
           memcmp(&reads, &entry, sizeof entry) == 0;
}

/* Before the first byte goes into the other slot BOTH selection entries are made to name the running image, whatever they
 * read. The bootloader checks no signature, and what it finds here can be anything: an entry that a power cut left half
 * programmed reads now this way and now that; one that has gone bad names nobody, and without an entry slot 0 starts; and a
 * confirmed image that no longer loads stays selected for good, while the bootloader starts the other one. A start writes
 * nothing of this: whether an image will never load again or did not load once, it cannot know.
 * The entry that names us now is written last, so at every moment one names us, or none did before. */
static int name_running(void)
{
    const esp_partition_t *table = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_OTA, NULL);
    uint32_t mine = s_running->subtype - ESP_PARTITION_SUBTYPE_APP_OTA_MIN, seq = 0, own_seq = 0;
    esp_ota_select_entry_t entry[2];
    int active, k, first, own = -1;
    for (k = 0; k < 2; k++)
        if (esp_partition_read(table, (size_t)k * table->erase_size, &entry[k], sizeof entry[k]) != ESP_OK) return 0;
    active = bootloader_common_get_active_otadata(entry);
    for (k = 0; k < 2; k++) {
        if (entry[k].ota_seq == UINT32_MAX || entry[k].crc != bootloader_common_ota_select_crc(&entry[k])) continue;
        if (entry[k].ota_seq > seq) seq = entry[k].ota_seq;
        if ((entry[k].ota_seq - 1u) % 2u != mine || entry[k].ota_seq <= own_seq) continue;
        own_seq = entry[k].ota_seq;
        own = k;
    }
    if (own >= 0 && (entry[own].ota_state == ESP_OTA_IMG_NEW || entry[own].ota_state == ESP_OTA_IMG_PENDING_VERIFY))
        return 0; /* on trial: this would confirm it */
    first = own >= 0 ? 1 - own : active >= 0 ? 1 - active : 0;
    for (k = 0; k < 2; k++) {
        seq += seq % 2u == mine ? 1u : 2u; /* the next one that names us */
        if (!name_slot(table, k == 0 ? first : 1 - first, seq)) return 0;
    }
    return 1;
}

static int begin(void *ctx)
{
    esp_err_t result;
    (void)ctx;
    if (!name_running()) return 0;
    psa_hash_abort(&s_hash);
    if (psa_hash_setup(&s_hash, PSA_ALG_SHA_256) != PSA_SUCCESS) return 0;
    bp_board_flash_begin(s_board);
    result = esp_ota_begin(s_slot, OTA_WITH_SEQUENTIAL_WRITES, &s_ota);
    bp_board_flash_end(s_board);
    return paused(result);
}

static int write(void *ctx, const uint8_t *data, size_t n)
{
    esp_err_t result;
    (void)ctx;
    if (psa_hash_update(&s_hash, data, n) != PSA_SUCCESS) return 0;
    bp_board_flash_begin(s_board);
    result = esp_ota_write(s_ota, data, n); /* n <= 512 on a grid of 512: one sector erased at most */
    bp_board_flash_end(s_board);
    return result == ESP_OK;
}

static int digest(void *ctx, uint8_t sha256[32])
{
    size_t n = 0;
    (void)ctx;
    return psa_hash_finish(&s_hash, sha256, 32, &n) == PSA_SUCCESS && n == 32u;
}

static esp_err_t end_ota(void)
{
    esp_err_t result;
    bp_board_flash_begin(s_board);
    result = esp_ota_end(s_ota);
    bp_board_flash_end(s_board);
    return result;
}

static int finish(void *ctx)
{
    (void)ctx;
    return unwatched(end_ota) == ESP_OK;
}

static void abort_ota(void *ctx)
{
    (void)ctx;
    psa_hash_abort(&s_hash);
    bp_board_flash_begin(s_board);
    (void)esp_ota_abort(s_ota);
    bp_board_flash_end(s_board);
}

/* Once: a start asks for it as long as the selection says „failed". */
static void wipe(void *ctx)
{
    uint32_t first = 0;
    esp_err_t result;
    (void)ctx;
    if (esp_partition_read(s_slot, 0, &first, sizeof first) == ESP_OK && first == UINT32_MAX) return;
    bp_board_flash_begin(s_board);
    result = esp_partition_erase_range(s_slot, 0, s_slot->erase_size);
    bp_board_flash_end(s_board);
    (void)paused(result);
}

/* Without a second look at the image: finish() has just read it whole, and nothing has written into the slot since. */
static int select_slot(void *ctx)
{
    esp_err_t result;
    (void)ctx;
    bp_board_flash_begin(s_board);
    result = esp_ota_set_boot_partition_skip_validate(s_slot);
    bp_board_flash_end(s_board);
    return paused(result);
}

/* ESP-IDF marks the entry that counts now, whichever image it names. When ours cannot be read any more that is the old
 * image's, so ours are written anew: a confirmed image needs no way back. */
static int confirm(void *ctx)
{
    esp_err_t result = ESP_OK;
    int ours;
    (void)ctx;
    bp_board_flash_begin(s_board);
    ours = esp_ota_get_boot_partition() == s_running;
    if (ours) result = esp_ota_mark_app_valid_cancel_rollback();
    bp_board_flash_end(s_board);
    return ours ? paused(result) : name_running();
}

/* No radio runs: the SAR ADC feeds the generator between these two calls, or its numbers would be pseudo-random only. */
static void true_random(void *ctx, uint8_t *out, size_t n)
{
    (void)ctx;
    bootloader_random_enable();
    esp_fill_random(out, n);
    bootloader_random_disable();
}

static struct {
    const uint8_t *message, *signature;
    size_t n;
} s_signed;

static esp_err_t check_authority(void)
{
    static const uint8_t point[65] = {0x04, BP_AUTHORITY_KEY};
    psa_key_attributes_t attributes = PSA_KEY_ATTRIBUTES_INIT;
    psa_key_id_t key;
    esp_err_t result = ESP_FAIL;
    psa_set_key_usage_flags(&attributes, PSA_KEY_USAGE_VERIFY_MESSAGE);
    psa_set_key_algorithm(&attributes, PSA_ALG_ECDSA(PSA_ALG_SHA_256));
    psa_set_key_type(&attributes, PSA_KEY_TYPE_ECC_PUBLIC_KEY(PSA_ECC_FAMILY_SECP_R1));
    psa_set_key_bits(&attributes, 256);
    if (psa_import_key(&attributes, point, sizeof point, &key) != PSA_SUCCESS) return ESP_FAIL;
    if (psa_verify_message(key, PSA_ALG_ECDSA(PSA_ALG_SHA_256), s_signed.message, s_signed.n, s_signed.signature, 64) == PSA_SUCCESS)
        result = ESP_OK;
    psa_destroy_key(key);
    return result;
}

static int authority_signed(void *ctx, const uint8_t *message, size_t n, const uint8_t signature[64])
{
    (void)ctx;
    s_signed.message = message;
    s_signed.n = n;
    s_signed.signature = signature;
    return unwatched(check_authority) == ESP_OK;
}

bp_update_hal_t hal_update = {
    .save = save,
    .begin = begin,
    .write = write,
    .digest = digest,
    .finish = finish,
    .abort = abort_ota,
    .wipe = wipe,
    .select = select_slot,
    .confirm = confirm,
    .random = true_random,
    .authority_signed = authority_signed,
};
