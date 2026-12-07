# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
idf_component_register(SRCS "qemu_main.c" "fbus.c" "guards.c" "qv_files.c"
                       INCLUDE_DIRS "."
                       PRIV_REQUIRES esp_system)
