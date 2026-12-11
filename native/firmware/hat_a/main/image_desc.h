/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/*
 * The image's own identity (appendix protocol §3.6, FX-A5, FX-B2): in .rodata_custom_desc, at file
 * offset 288 (image header 24 + segment header 8 + esp_app_desc_t 256), so the first 512 bytes of
 * an update carry it. esp_app_desc_t has no build number; PROJECT_VER "b<n>-<variant>" is for humans.
 */
#ifndef BP_IMAGE_DESC_H
#define BP_IMAGE_DESC_H

#include <stdint.h>

typedef struct {
    char magic[4]; /* "EDBD" */
    uint32_t build_number;
    uint8_t variant;    /* 1 prod, 2 bench, 3 diag */
    uint8_t board_kind; /* 1 = HAT (A) */
    uint8_t proto_min;
    uint8_t proto_max;
    uint8_t reserved[4];
} bp_image_desc_t;

_Static_assert(sizeof(bp_image_desc_t) == 16, "bp_image_desc_t is 16 bytes on the wire");

extern const bp_image_desc_t bp_image_desc;

#endif /* BP_IMAGE_DESC_H */
