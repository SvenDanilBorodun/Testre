# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# The portable firmware core (native/firmware/core), which build.sh copies into core/ next to this
# file when it stages the project: everything then lies under the project directory, whose path the
# reproducible build maps away.
# Every core/*.c, in every variant: the diag image attaches no kernel, and the linker leaves its units out.
idf_component_register(SRCS "core/bp_frame.c" "core/generated/bp_msgs.c" "core/fbus.c" "core/guards.c"
                            "core/busio.c" "core/probe.c" "core/diag.c" "core/board.c" "core/executor.c"
                            "core/generator.c" "core/tracker.c" "core/watchdog.c" "core/health.c"
                            "core/monitor.c" "core/dfu.c" "core/passthrough.c" "core/gravity.c" "core/collision.c"
                            "core/kernel.c"
                       INCLUDE_DIRS "core")
target_compile_definitions(${COMPONENT_LIB} PUBLIC BP_VARIANT=${CONFIG_BP_VARIANT})
# build.sh --variant bench --acceleration N / --tracker / --fail-self-test; kernel.c and dfu.c refuse them in any
# other image.
if(DEFINED BP_BENCH_ACCELERATION)
    target_compile_definitions(${COMPONENT_LIB} PUBLIC BP_BENCH_ACCELERATION=${BP_BENCH_ACCELERATION})
endif()
if(DEFINED BP_BENCH_FAIL_SELF_TEST)
    target_compile_definitions(${COMPONENT_LIB} PUBLIC BP_BENCH_FAIL_SELF_TEST=1)
endif()
if(DEFINED BP_TRACKER)
    target_compile_definitions(${COMPONENT_LIB} PUBLIC BP_TRACKER=${BP_TRACKER})
endif()
