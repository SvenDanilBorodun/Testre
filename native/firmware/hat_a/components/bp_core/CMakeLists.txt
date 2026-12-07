# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# The portable firmware core (native/firmware/core), which build.sh copies into core/ next to this
# file when it stages the project: everything then lies under the project directory, whose path the
# reproducible build maps away.
idf_component_register(SRCS "core/bp_frame.c" "core/generated/bp_msgs.c" "core/fbus.c" "core/guards.c"
                            "core/busio.c" "core/probe.c" "core/diag.c" "core/board.c"
                       INCLUDE_DIRS "core")
target_compile_definitions(${COMPONENT_LIB} PUBLIC BP_VARIANT=${CONFIG_BP_VARIANT})
