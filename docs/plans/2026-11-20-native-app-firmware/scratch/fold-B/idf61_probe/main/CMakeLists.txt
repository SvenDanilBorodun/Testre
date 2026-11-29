idf_component_register(SRCS "main.c" INCLUDE_DIRS "." PRIV_REQUIRES esp_driver_uart esp_driver_gpio esp_timer app_update esp_system nvs_flash mbedtls bootloader_support esp_app_format)
target_link_libraries(${COMPONENT_LIB} "-u bp_image_desc")
