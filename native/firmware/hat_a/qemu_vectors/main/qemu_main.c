/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The vector runners on the ESP32 (build.sh --qemu-vectors). guard_vectors.c and kernel_vectors.c are
 * included whole with their host mains renamed, so the families and the two dispatch functions (run_family,
 * run_kernel_family) are the very code the host tests run. Which families run, and every vector file they
 * read, is the table fwbuild.py makes out of those two sources (qv_files.c).
 */
#include <stdio.h>

#include "esp_system.h"

#define main guard_vectors_host_main
#include "guard_vectors.c"
#undef main
#define main kernel_vectors_host_main
#include "kernel_vectors.c"
#undef main

typedef struct {
    int kernel;         /* 1: kernel_vectors.c's, 0: guard_vectors.c's */
    const char *family;
    const char *text;   /* its vector file, NULL: it has none */
} qv_family_t;

extern const qv_family_t qv_families[];
extern const size_t qv_families_count;

void app_main(void)
{
    size_t k;
    printf("QEMU-VECTORS begin\n");
    for (k = 0; k < qv_families_count; k++) {
        const qv_family_t *f = &qv_families[k];
        printf("rc %s %d\n", f->family, f->kernel ? run_kernel_family(f->family, f->text) : run_family(f->family, f->text));
    }
    printf("QEMU-VECTORS end\n");
    fflush(stdout);
    esp_restart();
}
