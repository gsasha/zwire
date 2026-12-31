<p align="left">
  <img src="assets/zwire-z.png" alt="Zwire" width="84" align="left" hspace="14" vspace="4">
</p>

# Zwire — Two-Chip ESP32-C6 Zigbee-over-Wi-Fi Bridge

Zwire connects physically isolated Zigbee zones (such as a concrete basement, detached garage, or yard) back to your main Zigbee mesh over Wi-Fi/LAN — keeping **one PAN ID, one coordinator, and one Zigbee2MQTT/ZHA mesh**. Each unit pairs two Seeed XIAO ESP32-C6 boards (one dedicated Zigbee radio, one ESPHome Wi-Fi bridge) running identical, symmetric firmware.

<br clear="left"/>

## Getting Started

### 1. Wire the two boards
Stack two **[Seeed XIAO ESP32-C6](https://www.seeedstudio.com/Seeed-Studio-XIAO-ESP32C6-p-5884.html?sensecap_affiliate=JN3kD6Q&referring_service=link)** boards (`Z` on top, `W` on bottom) per the illustrated [Hardware Setup & Wiring guide](docs/hardware.md) — remove the `3V3` pin, trim `D4`/`D5` and jumper them to `Z`'s back `EN`/`BOOT` pads, space the two [U.FL antennas](https://www.seeedstudio.com/2-4GHz-FPC-Antenna-1-16dBi-for-XIAO-ESP32S3-p-6440.html?sensecap_affiliate=JN3kD6Q&referring_service=link) ~10 cm apart, and power/flash through **W's USB-C port only**. See [Seeed XIAO Series & Accessories](https://www.seeedstudio.com/XIAO-Series-and-accessories.html?sensecap_affiliate=JN3kD6Q&referring_service=link) for compatible boards and cables.

| Zwire in action (wall-mounted, antennas ~90° apart) | Stacked XIAO ESP32-C6 pair (`Z` on `W`) |
| :---: | :---: |
| ![Zwire installed on a wall with single USB-C power into W and two spaced U.FL antennas](docs/images/08-installed-in-action.jpg) | ![Completed stacked XIAO ESP32-C6 pair with Z on top, W on the bottom, and both USB-C ports aligned](docs/images/05-stacked-boards.jpg) |

### Optional Bare Carrier PCBs & 3D-Printable Enclosure

To skip cutting headers and routing loose underside wires, `hardware/` includes two DRC-checked, zero-component, zero-jumper bare 2-layer FR-4 carrier PCBs (buildable with just a regular soldering iron):

| Design | Stackup & Size | Modules | Best For | Order PCB |
|---|---|---|---|---|
| [zwire-xiao-2x](hardware/zwire-xiao-2x/README.md) | 2-layer FR-4, `50 × 24 mm`, **0 parts, 0 jumpers** | `W` (XIAO C6/S3) + `Z` (XIAO C6) | Easiest & cleanest bare PCB — **soldering-iron only**, `Ø1.3 mm` back-solder PTH wells for `EN`/`BOOT`, grouped `2.54 mm` `5V/GND/TX/RX` pads | [PCBWay](https://www.pcbway.com/project/shareproject/Zwire_Dual_XIAO_Bare_Carrier_PCB_ESP32_C6_ESP32_C6_S3_C6_v4_1_cb138065.html) · [Elecrow](https://www.elecrow.com/sharepj/zwire-zigbee-over-wifi-bridge-1597.html) |
| [zwire-xiao-2x-c3](hardware/zwire-xiao-2x-c3/README.md) | 2-layer FR-4, `50 × 24 mm`, **0 parts, 0 jumpers** | `W` (XIAO C3) + `Z` (XIAO C6) | Dedicated C3+C6 bare PCB — **soldering-iron only**, `D3/GPIO5 = ALIVE`, `D0/D8/D9` strapping pins NC, grouped `2.54 mm` `5V/GND/TX/RX` pads | [PCBWay](https://www.pcbway.com/project/shareproject/Zwire_Dual_XIAO_Bare_Carrier_PCB_ESP32_C3_ESP32_C6_v2_1_6edca36d.html) · [Elecrow](https://www.elecrow.com/sharepj/zwire-zigbee-over-wifi-bridge-using-esp32-c3-and-esp32-c6-1598.html) |

Both carriers share the support-free **3D-printable snap-fit FDM enclosure** in [hardware/enclosures/README.md](hardware/enclosures/README.md) (`.stl` and `.step`, blocks `U2/Z` USB-C, 2× `2.6 mm` U.FL coax exit notches).

> *Disclosure: The PCBWay, Elecrow, and Seeed Studio links above are shared-project / affiliate links — ordering through them costs nothing extra and helps fund Zwire development.*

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
- [Bare Carrier PCBs & Enclosure](hardware/zwire-xiao-2x/README.md) — zero-component 2-chip carrier PCBs ([`zwire-xiao-2x`](hardware/zwire-xiao-2x/README.md), [`zwire-xiao-2x-c3`](hardware/zwire-xiao-2x-c3/README.md)) and shared snap-fit FDM enclosure ([`hardware/enclosures/`](hardware/enclosures/README.md)).
- [Design & Performance](docs/design.md) — two-chip architecture, AES-128-GCM transport & anti-replay, same-channel routing (`prefer_rssi` / `drop_peer_radio`), channel split, and soak/field measurements.
