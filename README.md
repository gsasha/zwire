<p align="left">
  <img src="assets/zwire-z.png" alt="Zwire" width="84" align="left" hspace="14" vspace="4">
</p>

# Zwire — Two-Chip ESP32-C6 Zigbee-over-Wi-Fi Bridge

Zwire connects physically isolated Zigbee zones (such as a concrete basement, detached garage, or yard) back to your main Zigbee mesh over Wi-Fi/LAN — keeping **one PAN ID, one coordinator, and one Zigbee2MQTT/ZHA mesh**.

<br clear="left"/>

## Why two ESP32-C6 chips per unit?

Running Wi-Fi and a Zigbee router on a single ESP32-C6 forces one 2.4 GHz radio to time-slice between both protocols, causing high packet loss and 70–200+ ms latency spikes.

Each Zwire unit pairs two inexpensive **Seeed XIAO ESP32-C6** boards:
- **Z (Zigbee chip):** plain ESP-IDF 5.5 + `esp-zigbee-lib` router with a radio-layer shim (`-Wl,--wrap=ezb_plat_radio_*`). No Wi-Fi, 100% dedicated 802.15.4 radio.
- **W (Wi-Fi chip):** ESPHome supervisor, ROM flasher, and **AES-128-GCM** UDP bridge. Z's firmware is **embedded directly inside W's flash**, so W automatically provisions and updates Z over UART with no extra tools or runtime downloads.

Every Zwire unit runs **identical, symmetric firmware** — add 2, 3, or more bridges and Zigbee's own routing (source routing + additive path cost) builds loop-free paths across the overlay automatically.

## Hardware & Wiring (Seeed XIAO ESP32-C6)

Each unit uses two Seeed XIAO ESP32-C6 boards with external U.FL 2.4 GHz antennas (kept ~10 cm apart) wired straight-through pin-to-pin (TX/RX are crossed in firmware):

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

## Quick Start

### Option 1 — 1-Click Web Installer (easiest)
Open the GitHub Pages installer in Chrome/Edge, plug USB-C into **W**, and click **Install**. Z's firmware is already embedded inside W's factory image; on first boot W automatically provisions Z over UART (`auto_provision: true`). Wi-Fi is configured over USB-C via Improv Serial (no open fallback AP), and the UDP bridge stays hard-disabled (`factory_mode: true`, `NO KEY`) until adopted.

> **Security notice before adoption:** Like other ESPHome `dashboard_import` factory images, the unadopted factory firmware leaves ESPHome `api:` and `ota:` unauthenticated so ESPHome Dashboard can discover and adopt the board over Wi-Fi. **Anyone on the same Wi-Fi network can control or reflash an unadopted unit** — flash and adopt immediately on a trusted setup LAN so your own API encryption key, OTA password, and `zwire_link_key` are installed.

### Option 2 — ESPHome External Component
Release tags (`release-v*`, published automatically by CI) commit the built `zwire_z_blob.h` and W headers directly inside `components/zwire/` — no Docker, no ESP-IDF, and no external downloads during compile or install:

```yaml
external_components:
  - source: github://gsasha/zwire@release-v1.0.0
    components: [zwire]

zwire:
  link_key: !secret zwire_link_key   # 32 hex chars (shared across all bridges)
  peers: []                          # [] = VLAN broadcast auto-discover; or ["10.0.0.10", "zwire-2.local"]
  auto_flash: true                   # keep Z updated automatically when W updates
  auto_provision: true               # auto-format a blank/factory Z on first boot
  auto_enable: true                  # bring bridge up automatically after a power cut
  prefer_rssi: -75                   # optional: drop weak radio control frames (< -75 dBm) while bridge is up
  drop_peer_radio: true              # optional: ignore over-the-air frames from active Zwire peers while bridge is up
  # split_channel: 20                # optional: force radio to ch 20 while bridge is up
```

See [examples/xiao-esp32c6.yaml](examples/xiao-esp32c6.yaml) for a full runnable configuration.

### Option 3 — Build Z from Source
```bash
./zchip/build.sh
```
Builds `zchip/` reproducibly inside `espressif/idf:v5.5` and generates `esphome/zwire_z_blob.h`. Point your YAML at it with `z_blob_path: ./esphome/zwire_z_blob.h`.

## Joining Your Zigbee Network

Each Zwire unit's **Z** chip is a standard Zigbee 3.0 router and must be paired to your Zigbee network **before** moving the remote unit out of radio range:

1. **Confirm Z is running:** After flashing and adopting W (with the same `zwire_link_key` on both units), wait for `Z state` in Home Assistant to read `RUN: Z has our firmware` (or `RUN: Z flashed and running`).
2. **Pair both units in radio range:** Place both units within radio range of your Zigbee coordinator (or an existing router) and open **Permit Join** in Zigbee2MQTT or ZHA.
   - Z automatically retries network steering every 15 s while unjoined (or press **Z reboot** in Home Assistant to trigger steering immediately).
   - Wait until **`Z joined`** turns **ON** on both units and both appear as routers in Zigbee2MQTT/ZHA (model `zwire-z`; a generic/minimal router definition is expected).
   - Close **Permit Join** once both units have joined.
3. **Move the remote unit to its target location:** Unplug the far unit and install it in the remote zone (basement, garage, shed, etc.). Z preserves its Zigbee network credentials and short address in NVS across power cycles.
4. **Verify the bridge is live:** In Home Assistant, confirm both units show **`Wire`** ON, **`Wire link`** ON, and `peers=1(...)` in **`Zwire status`**. Once traffic crosses the bridge, **`Wire transit frames`** increments on both ends.

## Security & Networking

- **Transport:** UDP port `6710` encrypted and authenticated with hardware-accelerated **AES-128-GCM** (`<psa/crypto.h>`, 128-bit auth tag, 20-byte AAD, 96-bit `boot_id || tx_ctr` nonce).
- **Anti-replay:** 2-step `boot_id` challenge/confirmation handshake on `T_HELLO` + per-peer 64-packet sliding replay window (`rx_max_ctr` + bitmap). Unconfirmed hellos allocate no peer slots and cannot overwrite active peer IPs.
- **Key hygiene:** `link_key` is validated at compile time and boot time to be strictly 32 non-zero hex characters (stored in `secrets.yaml`).
- **Wi-Fi isolation note:** Direct bridge-to-bridge UDP requires a network without Wi-Fi client isolation (`l2_isolation: false`).

## Prefer Mode & Peer-Radio Drop (Same-Channel Routing)

When a far unit still faintly hears the coordinator or house routers on the same Zigbee channel, the Zigbee stack's direct-neighbor rule can cling to that weak direct radio link instead of routing through the bridge. Set two symmetric YAML options on every unit:

- **`prefer_rssi: -75`** (`0` = off, or `-100..-30` dBm): while the Wi-Fi link is up, drops incoming radio NWK control/broadcast frames (link-status, RREQ, RREP) weaker than the threshold while still passing unicast NWK data and child/join MAC frames. Weak house routers age out of the far unit's neighbor table while nearby strong devices stay unaffected; if Wi-Fi drops (>6 s), the filter disables automatically so radio serves as a fallback.
- **`drop_peer_radio: true`**: while the Wi-Fi link is up, ignores over-the-air frames from active Zwire peers so weak radio copies never race or degrade the `-10 dBm` (cost 1) wired link.

## Channel Split (Optional)

When testing in-house or at a borderline RF spot where a far unit faintly hears house routers, set `split_channel: 20` (or send `split 20` via `Z command`). The far unit's radio retunes to channel 20 while its Zigbee stack still sees the network channel, eliminating marginal radio flaps and forcing 100% bridge transit. If the Wi-Fi link drops, the radio automatically falls back to the network channel.

## Measured Performance (Two-Chip Pair over Wi-Fi)

- **1,000 AES-128-GCM echo probes:** `1000 / 1000` answered, **p95 = 31 ms** (58% under 10 ms, 0% loss).
- **20-hour split-mode soak:** `15,932 / 15,932` frames acknowledged, 0 drops, 0 failures, 0 reboots.
- **Sleepy end-device pairing (`SONOFF SNZB-02D`):** joined, interviewed, configured, and reporting in 15 s over the bridge with zero house routers heard on air (`ls=0`).
- **Live same-channel field deployment (`prefer_rssi: -75`, `drop_peer_radio: true`):** basement workshop unit LQI at coordinator jumped `88 → 240`; bidirectional third-party router transit (`47` frames in 6 min) with `0` wire retries, `0` failures, `0` drops, RTT `< 20 ms`.
