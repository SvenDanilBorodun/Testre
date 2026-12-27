# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
idf_component_register(SRCS "app_main.c" "hal_bus.c" "hal_esp32.c" "hal_link.c" "hal_update.c" "image_desc.c"
                       INCLUDE_DIRS "."
                       PRIV_REQUIRES bp_core esp_driver_uart esp_driver_gpio esp_timer esp_system esp_hw_support
                                     app_update bootloader_support esp_app_format esp_partition nvs_flash mbedtls)
target_compile_definitions(${COMPONENT_LIB} PRIVATE BP_BUILD_NUMBER=${BP_BUILD_NUMBER}u BP_GIT_SHA_HEX="${BP_GIT_SHA}")
# The custom image description at offset 288 (appendix protocol §3.6): without this the linker
# drops the section (main spec §12 P42).
target_link_libraries(${COMPONENT_LIB} "-u bp_image_desc")
# The update verifier and the key it reads (CONFIG_SECURE_BOOT_VERIFICATION_KEY), kept in the diag image too,
# which takes no update and calls neither: build.sh --check-key proves for every variant that the key lives in
# the app and not in the bootloader.
target_link_libraries(${COMPONENT_LIB} "-u esp_secure_boot_verify_ecdsa_signature_block")
