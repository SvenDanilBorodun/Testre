# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
# QV_MAIN: qemu_main.c (the vector families) or cost_main.c (what a cycle costs).
file(GLOB_RECURSE core_sources "core/*.c")
idf_component_register(SRCS ${QV_MAIN} "qv_files.c" ${core_sources}
                       INCLUDE_DIRS "." "core"
                       PRIV_REQUIRES esp_system esp_hw_support)
math(EXPR variant "1 + ${BP_TRACKER}") # prod; the tracker exists in the bench variant alone
target_compile_definitions(${COMPONENT_LIB} PRIVATE BP_TRACKER=${BP_TRACKER} BP_VARIANT=${variant}
                           BP_CPU_KHZ=${CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ}000)
