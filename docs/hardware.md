# Hardware & Wiring (Seeed XIAO ESP32-C6)

Each Zwire unit pairs two **Seeed XIAO ESP32-C6** boards with external U.FL 2.4 GHz antennas (kept ~10 cm apart):

- **Z (Zigbee chip):** dedicated 802.15.4 Zigbee 3.0 router (no Wi-Fi).
- **W (Wi-Fi chip):** ESPHome supervisor, ROM flasher, and AES-128-GCM UDP bridge.

Wire the two boards straight-through pin-to-pin (TX/RX are crossed in firmware):

| Z pin | W pin | Function |
|---|---|---|
| `5V` | `5V` | Shared power from one USB-C cable (**never** join `3V3` — the two 3.3 V LDOs will fight) |
| `GND` | `GND` | Common ground (mandatory) |
| `D6` (GPIO16) | `D6` (GPIO16) | 921,600 baud COBS+CRC16 data link & ROM flasher (`Z TX -> W RX`) |
| `D7` (GPIO17) | `D7` (GPIO17) | 921,600 baud data link & ROM flasher (`W TX -> Z RX`) |
| `D0` (GPIO0) | `D0` (GPIO0) | 1 Hz heartbeat (`Z -> W`) |
| `D1` (GPIO1) | `D1` (GPIO1) | Hardware kill-switch / forwarding enable (`W -> Z`) |
| `RST` pad on Z | `D4` (GPIO22) | Reset control (`W` pulses Z reset for ROM flashing) |
| `BOOT` pad on Z | `D5` (GPIO23) | Boot mode control (`W` enters Z's ROM bootloader) |
| `D8` (GPIO19) | `D8` (GPIO19) | Optional 460,800 baud Z diagnostic log (`Z TX -> W RX`) |
| `D9` (GPIO20) | `D9` (GPIO20) | Optional Z console (`W TX -> Z RX`) |

> **Warning:** Never plug a second USB-C cable into Z while the `5V` wires are joined. Power and flash through **W's USB-C port only**.

## Building Z from Source

Release tags (`release-v*`) already bundle the built Z firmware blob inside `components/zwire/`. To rebuild `zchip/` locally from source:

```bash
./zchip/build.sh
```

This builds `zchip/` reproducibly inside `espressif/idf:v5.5` and generates `esphome/zwire_z_blob.h`. Point your ESPHome YAML at it with `z_blob_path: ./esphome/zwire_z_blob.h`.
