/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */
/* HAT (A) firmware entry point (spec B, B03): the portable board core on the ESP32 HAL. */
#include "hal_esp32.h"

void app_main(void)
{
    hal_esp32_start();
}
