<p align="left">
  <img src="assets/zwire-z.png" alt="Zwire" width="84" align="left" hspace="14" vspace="4">
</p>

# Zwire — Two-Chip ESP32-C6 Zigbee-over-Wi-Fi Bridge

Zwire connects physically isolated Zigbee zones (such as a concrete basement, detached garage, or yard) back to your main Zigbee mesh over Wi-Fi/LAN — keeping **one PAN ID, one coordinator, and one Zigbee2MQTT/ZHA mesh**. Each unit pairs two Seeed XIAO ESP32-C6 boards (one dedicated Zigbee radio, one ESPHome Wi-Fi bridge) running identical, symmetric firmware.

<br clear="left"/>

## Getting Started

### 1. Wire the two boards
Stack two **Seeed XIAO ESP32-C6** boards (`Z` on top, `W` on bottom) per the illustrated [Hardware Setup & Wiring guide](docs/hardware.md) — remove the `3V3` pin, trim `D4`/`D5` and jumper them to `Z`'s back `EN`/`BOOT` pads, space the two U.FL antennas ~10 cm apart, and power/flash through **W's USB-C port only**.

| Zwire in action (wall-mounted, antennas ~90° apart) | Stacked XIAO ESP32-C6 pair (`Z` on `W`) |
| :---: | :---: |
| ![Zwire installed on a wall with single USB-C power into W and two spaced U.FL antennas](docs/images/08-installed-in-action.jpg) | ![Completed stacked XIAO ESP32-C6 pair with Z on top, W on the bottom, and both USB-C ports aligned](docs/images/05-stacked-boards.jpg) |

### 2. Flash & adopt W

- **1-Click Web Installer (easiest):** Open the GitHub Pages installer in Chrome/Edge, plug USB-C into **W**, and click **Install**. W embeds Z's firmware and auto-provisions Z over UART on first boot; configure Wi-Fi over USB-C via Improv Serial, then adopt immediately in ESPHome Dashboard.
  > **Security note:** Like other ESPHome `dashboard_import` factory images, unadopted factory firmware leaves `api:`/`ota:` unauthenticated for discovery (while keeping the UDP bridge hard-disabled). Adopt immediately on a trusted setup LAN to install your API key, OTA password, and `zwire_link_key`.
- **ESPHome External Component:** Release tags (`release-v*`) bundle Z's firmware inside `components/zwire/` with no Docker or ESP-IDF needed:
  ```yaml
  external_components:
    - source: github://gsasha/zwire@release-v0.1.1
      components: [zwire]

  zwire:
    link_key: !secret zwire_link_key   # 32 hex chars, shared across all bridges
    peers: []                          # [] = VLAN auto-discover, or explicit host/IP list
    auto_flash: true
    auto_provision: true
    auto_enable: true
    prefer_rssi: -75
    drop_peer_radio: true
  ```
  See [examples/xiao-esp32c6.yaml](examples/xiao-esp32c6.yaml) for a full runnable config.

### 3. Join your Zigbee network
Pair every unit **in radio range** before moving the remote unit to its target location:

1. Confirm `Z state` in Home Assistant reads `RUN: Z has our firmware` (or `RUN: Z flashed and running`).
2. Open **Permit Join** in Zigbee2MQTT or ZHA — Z retries steering every 15 s (or press **Z reboot**). Wait until **`Z joined`** is **ON** on all units (model `zwire-z`), then close Permit Join.
3. Move the remote unit to its target location (NVS retains network credentials and short address across power cycles).
4. Verify **`Wire`** ON, **`Wire link`** ON, `peers=1(...)` in **`Zwire status`**, and **`Wire transit frames`** incrementing.

## Documentation

- [Hardware Setup & Wiring](docs/hardware.md) — 8-photo stacked XIAO build guide, pinout table, power rules, and building Z from source.
- [Design & Performance](docs/design.md) — two-chip architecture, AES-128-GCM transport & anti-replay, same-channel routing (`prefer_rssi` / `drop_peer_radio`), channel split, and soak/field measurements.
