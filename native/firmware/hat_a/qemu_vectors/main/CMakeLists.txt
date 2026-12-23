# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
idf_component_register(SRCS "qemu_main.c" "qv_files.c" "core/fbus.c" "core/guards.c" "core/busio.c"
                            "core/executor.c" "core/generator.c" "core/tracker.c" "core/watchdog.c"
                            "core/generated/bp_msgs.c"
                       INCLUDE_DIRS "." "core"
                       PRIV_REQUIRES esp_system)
target_compile_definitions(${COMPONENT_LIB} PRIVATE BP_TRACKER=${BP_TRACKER})
