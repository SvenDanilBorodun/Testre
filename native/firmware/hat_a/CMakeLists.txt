# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# The HAT (A) firmware (spec B, B03; ESP-IDF v6.1.1 in the digest-pinned image, D-B3). Built only by
# build.sh, which stages this project with the portable core as the component bp_core and passes
# the variant, the build number and the commit; never from the repository directly.
cmake_minimum_required(VERSION 3.16)

if(NOT DEFINED BP_BUILD_NUMBER OR NOT DEFINED BP_VARIANT_NAME OR NOT DEFINED BP_GIT_SHA)
    message(FATAL_ERROR "build.sh sets BP_BUILD_NUMBER, BP_VARIANT_NAME and BP_GIT_SHA")
endif()

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
idf_build_set_property(MINIMAL_BUILD ON)
set(PROJECT_VER "b${BP_BUILD_NUMBER}-${BP_VARIANT_NAME}")
project(edubotics_hat_a)
