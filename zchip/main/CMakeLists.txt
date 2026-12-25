idf_component_register(SRCS "main.cpp" "shim.cpp" INCLUDE_DIRS "." "../../esphome"
                       REQUIRES app_update nvs_flash esp_driver_uart esp_driver_gpio esp_partition esp_timer esp_hw_support espcoredump)
# The shim intercepts the stack's platform radio calls, as in the single-chip unit.
target_link_libraries(${COMPONENT_LIB} INTERFACE "-Wl,--wrap=ezb_plat_radio_transmit"
                      "-Wl,--wrap=ezb_plat_radio_receive" "-Wl,--wrap=ezb_plat_radio_receive_done" "-Wl,--wrap=ezb_plat_radio_transmit_done")
