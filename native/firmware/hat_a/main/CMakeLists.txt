# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
idf_component_register(SRCS "app_main.c" "hal_bus.c" "hal_esp32.c" "hal_link.c" "image_desc.c"
                       INCLUDE_DIRS "."
                       PRIV_REQUIRES bp_core esp_driver_uart esp_driver_gpio esp_timer esp_system esp_hw_support
                                     app_update bootloader_support esp_app_format)
target_compile_definitions(${COMPONENT_LIB} PRIVATE BP_BUILD_NUMBER=${BP_BUILD_NUMBER}u BP_GIT_SHA_HEX="${BP_GIT_SHA}")
# The custom image description at offset 288 (appendix protocol §3.6): without this the linker
# drops the section (main spec §12 P42).
target_link_libraries(${COMPONENT_LIB} "-u bp_image_desc")
# The update verifier and the key it reads (CONFIG_SECURE_BOOT_VERIFICATION_KEY), kept from the first
# build on: nothing calls them before B10's DFU (esp_ota_end), and without this the linker drops both,
# so build.sh --check-key could not prove that the key lives in the app and not in the bootloader.
target_link_libraries(${COMPONENT_LIB} "-u esp_secure_boot_verify_ecdsa_signature_block")
