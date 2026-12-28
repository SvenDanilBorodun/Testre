# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
# QV_MAIN: qemu_main.c (the vector families) or cost_main.c (what a cycle costs).
file(GLOB_RECURSE core_sources "core/*.c")
idf_component_register(SRCS ${QV_MAIN} "qv_files.c" ${core_sources}
                       INCLUDE_DIRS "." "core"
                       PRIV_REQUIRES esp_system esp_hw_support)
# The bench variant: the tracker exists in no other, and collision.c refuses a prod build until its model is fitted (B6).
target_compile_definitions(${COMPONENT_LIB} PRIVATE BP_TRACKER=${BP_TRACKER} BP_VARIANT=2
                           BP_CPU_KHZ=${CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ}000)
