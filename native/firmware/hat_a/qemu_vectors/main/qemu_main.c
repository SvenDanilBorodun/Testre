/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The guard-vector runner on the ESP32 (build.sh --qemu-vectors). guard_vectors.c is included whole
 * with its host main renamed, so the families and their one dispatch table (run_family) are the very
 * code the host tests run. Every vector file is embedded by build.sh (qv_files.c); the families
 * without a file are listed below and compared with the host runner's hashes.
 */
#include <stdio.h>

#include "esp_system.h"

#define main guard_vectors_host_main
#include "guard_vectors.c"
#undef main

typedef struct {
    const char *family;
    const char *text;
} qv_file_t;

extern const qv_file_t qv_files[];
extern const size_t qv_files_count;

static const char *const k_without_file[] = {"sm_decode", "unit", "info"};

void app_main(void)
{
    size_t k;
    printf("QEMU-VECTORS begin\n");
    for (k = 0; k < qv_files_count; k++)
        printf("rc %s %d\n", qv_files[k].family, run_family(qv_files[k].family, qv_files[k].text));
    for (k = 0; k < sizeof k_without_file / sizeof k_without_file[0]; k++)
        printf("rc %s %d\n", k_without_file[k], run_family(k_without_file[k], NULL));
    printf("QEMU-VECTORS end\n");
    fflush(stdout);
    esp_restart();
}
