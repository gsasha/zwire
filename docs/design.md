# Design & Architecture

## Why two ESP32-C6 chips per unit?

Running Wi-Fi and a Zigbee router on a single ESP32-C6 forces one 2.4 GHz radio to time-slice between both protocols, causing high packet loss and 70–200+ ms latency spikes.

Each Zwire unit separates the radios onto two inexpensive **Seeed XIAO ESP32-C6** boards:

- **Z (Zigbee chip):** plain ESP-IDF 5.5 + `esp-zigbee-lib` router with a radio-layer shim (`-Wl,--wrap=ezb_plat_radio_*`). No Wi-Fi, 100% dedicated 802.15.4 radio.
- **W (Wi-Fi chip):** ESPHome supervisor, ROM flasher, and **AES-128-GCM** UDP bridge. Z's firmware is **embedded directly inside W's flash**, so W automatically provisions and updates Z over UART with no extra tools or runtime downloads.

Every Zwire unit runs **identical, symmetric firmware** — add 2, 3, or more bridges and Zigbee's own routing (source routing + additive path cost) builds loop-free paths across the overlay automatically.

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
