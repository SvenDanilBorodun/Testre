/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* The image's own identity; see image_desc.h. Kept by the link flag "-u bp_image_desc". */
#include "image_desc.h"

#include "board.h"

const __attribute__((section(".rodata_custom_desc"))) bp_image_desc_t bp_image_desc = {
    {'E', 'D', 'B', 'D'}, BP_BUILD_NUMBER, BP_VARIANT, BP_BOARD_KIND_HAT_A, BP_PROTO_MIN, BP_PROTO_MAX, {0, 0, 0, 0},
};
