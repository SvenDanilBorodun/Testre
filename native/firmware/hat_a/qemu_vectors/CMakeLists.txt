# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# The vector runners as an esp32 app, run under the pinned image's QEMU by build.sh --qemu-vectors
# (FX-B4, D-B15): the families of native/firmware/host/guard_vectors.c and kernel_vectors.c on the board's
# own CPU, whose char is unsigned and whose long is 4 bytes, once without and once with BP_TRACKER.
# fwbuild.py stages it with both runners, core/ and every vector file embedded (qv_files.c).
cmake_minimum_required(VERSION 3.16)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
idf_build_set_property(MINIMAL_BUILD ON)
project(qemu_vectors)
