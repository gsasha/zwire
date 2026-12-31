# Hardware Setup & Wiring (Seeed XIAO ESP32-C6)

Each Zwire unit pairs two **Seeed Studio XIAO ESP32-C6** boards with external U.FL 2.4 GHz antennas (kept ~10 cm apart):

- **Z (Zigbee chip, top board):** dedicated 802.15.4 Zigbee 3.0 router (no Wi-Fi).
- **W (Wi-Fi chip, bottom board):** ESPHome supervisor, ROM flasher, and AES-128-GCM UDP bridge.

This guide shows the **no-PCB stacked-header build** — stacking both boards directly on their included 7-pin headers with two short jumper wires for `EN` and `BOOT`.

![Zwire installed on a wall with single USB-C power into W and two spaced U.FL antennas](images/08-installed-in-action.jpg)

> **Optional PCB & enclosure route:** If you prefer a soldering-iron-only bare carrier PCB (zero jumpers, zero back-wire routing) and a 3D-printed snap-fit case, see [`zwire-xiao-2x`](../hardware/zwire-xiao-2x/README.md) (`C6+C6` / `S3+C6`), [`zwire-xiao-2x-c3`](../hardware/zwire-xiao-2x-c3/README.md) (`C3+C6`), and [`hardware/enclosures/`](../hardware/enclosures/README.md).

---

## Parts List

![Zwire parts layout: two XIAO ESP32-C6 boards, two 7-pin headers, two U.FL antennas, hookup wire, and round container](images/01-parts.jpg)

- **2× [Seeed Studio XIAO ESP32-C6](https://www.seeedstudio.com/Seeed-Studio-XIAO-ESP32C6-p-5884.html?sensecap_affiliate=JN3kD6Q&referring_service=link)** (`W` = Wi-Fi supervisor, `Z` = Zigbee router)
- **2× 7-pin `2.54 mm` male pin headers** (included with the XIAO boards)
- **2× [external 2.4 GHz U.FL adhesive PCB antennas](https://www.seeedstudio.com/2-4GHz-FPC-Antenna-1-16dBi-for-XIAO-ESP32S3-p-6440.html?sensecap_affiliate=JN3kD6Q&referring_service=link)**
- **2× short insulated hookup wires** (~15–20 mm, 26–30 AWG) for `Z`'s back-side `EN` and `BOOT` pads
- **1× small non-conductive enclosure** (shown: a small clear round PP screw-top container)

More modules and cables: [Seeed XIAO Series & Accessories](https://www.seeedstudio.com/XIAO-Series-and-accessories.html?sensecap_affiliate=JN3kD6Q&referring_service=link).

> *Disclosure: The Seeed Studio links above are affiliate links — ordering through them costs nothing extra and helps fund Zwire development.*

---

## Step 1 — Prepare the 7-pin headers

Modify the **long-pin side** (the side that will face **`Z`**, the top board) before soldering:

![Two 7-pin headers showing pin 3 (3V3) removed on the left header and pins 5–6 (D4, D5) trimmed short on the right header](images/02-headers-trimmed.jpg)

1. **`5V`–`D7` header (left in photo):** Remove/clip the long leg of **pin 3 (`3V3`)** completely. This keeps `W`'s and `Z`'s 3.3 V LDO regulators strictly isolated from each other.
2. **`D0`–`D6` header (right in photo):** Trim the long legs of **pin 5 (`D4`)** and **pin 6 (`D5`)** short so they stop underneath `Z` instead of passing through `Z`'s `D4`/`D5` pads. These two stubs carry `W.D4` and `W.D5` to `Z`'s back-side `EN` and `BOOT` pads.

---

## Step 2 — Solder headers onto `Z` and wire `EN` / `BOOT`

Place **`Z`** upside down (silver RF shield facing down, back test pads facing up) and seat the headers with the **black plastic spacer on the short-pin side** (facing upward toward where `W` will sit) and the **long pins soldered into `Z`**.

Leave `Z`'s three isolated pads — **`3V3`**, **`D4`**, and **`D5`** — empty/unsoldered.

![Underside of XIAO ESP32-C6 Z board showing red EN jumper and black BOOT jumper routed from trimmed D4 and D5 pins](images/03-z-back-wires-side.jpg)

Solder two short jumper wires on the underside of `Z`:
- **Red wire:** trimmed **`D4`** pin → `Z` back **`EN`** (reset) pad
- **Black wire:** trimmed **`D5`** pin → `Z` back **`BOOT`** pad

![Close-up from the USB-C end of Z showing clearance from adjacent underside pads and the empty 3V3 pad](images/04-z-back-wires-usbc.jpg)

Double-check clearance from the neighboring underside pads (`MTDI`, `MTDO`, `GND`, `MTCK`, and `3V3`), and verify that `Z`'s **`3V3`** pad stays completely disconnected (visible on the right side above).

---

## Step 3 — Stack onto `W`

Seat **`W`** (the bottom board) flush against the black plastic header spacers with **both USB-C ports facing the same direction**, then solder all header pins to `W`.

![Completed stacked XIAO ESP32-C6 pair with Z on top, W on the bottom, and both USB-C ports aligned](images/05-stacked-boards.jpg)

Before applying power, confirm:
- `Z` (top board) has its **`3V3`**, **`D4`**, and **`D5`** pads visibly empty.
- No solder bridges exist between adjacent castellations or underneath `Z`.

> **Warning:** Never plug a second USB-C cable into **Z** while the `5V` pins are joined. Power and flash through **W's USB-C port (bottom board) only**.

---

## Step 4 — Enclosure cutouts & antenna routing

If using a small plastic container like the one shown, make three openings before closing it:
1. A **USB-C cutout** aligned with the **lower board (`W`)** so `Z`'s USB-C port stays covered (preventing accidental dual-USB connection).
2. Two small **coax exit holes** on opposite sides of the container.

![Clear round plastic container with a USB-C opening aligned to the lower board and a coax exit hole on the side](images/06-enclosure-cutouts.jpg)

Click both U.FL connectors firmly onto `W` and `Z`, seat the stacked boards inside, and route the two coax pigtails out **opposite sides** so the antennas can be mounted well apart.

![Stacked Zwire assembly seated in the container with two U.FL coax pigtails exiting opposite sides to adhesive PCB antennas](images/07-enclosure-antennas.jpg)

---

## Step 5 — Mount, power, and flash

Close the enclosure, mount the unit in its final spot, and stick the two adhesive 2.4 GHz antennas **at least ~10 cm apart** (roughly 90° apart as shown at the top of this page) to minimize Wi-Fi / Zigbee near-field desense.

Plug USB-C power into **`W`** (bottom board) and follow [Step 2 in the README](../README.md#2-flash--adopt-w) to flash and adopt. On first boot, `W` automatically provisions and flashes `Z` over UART.

---

## Pinout Reference (`Z` ↔ `W`)

Wire straight-through pin-to-pin (TX/RX are crossed in firmware):

| Z pin (top) | W pin (bottom) | Function |
|---|---|---|
| `5V` | `5V` | Shared power from one USB-C cable (**never** join `3V3` — the two 3.3 V LDOs will fight) |
| `GND` | `GND` | Common ground (mandatory) |
| *(NC — pin removed)* | `3V3` | **Do not connect** (`3.3 V` LDOs must stay separate) |
| `D6` (GPIO16) | `D6` (GPIO16) | 921,600 baud COBS+CRC16 data link & ROM flasher (`Z TX -> W RX`) |
| `D7` (GPIO17) | `D7` (GPIO17) | 921,600 baud data link & ROM flasher (`W TX -> Z RX`) |
| `D0` (GPIO0) | `D0` (GPIO0) | 1 Hz heartbeat (`Z -> W`) |
| `D1` (GPIO1) | `D1` (GPIO1) | Hardware kill-switch / forwarding enable (`W -> Z`) |
| Back `EN` / `RST` pad *(wire)* | `D4` (GPIO22) *(trimmed)* | Reset control (`W` pulses Z reset for ROM flashing) |
| Back `BOOT` pad *(wire)* | `D5` (GPIO23) *(trimmed)* | Boot mode control (`W` enters Z's ROM bootloader) |
| `D8` (GPIO19) | `D8` (GPIO19) | Optional 460,800 baud Z diagnostic log (`Z TX -> W RX`) |
| `D9` (GPIO20) | `D9` (GPIO20) | Optional Z console (`W TX -> Z RX`) |

---

## Building Z from Source

Release tags (`release-v*`) already bundle the built Z firmware blob inside `components/zwire/`. To rebuild `zchip/` locally from source:

```bash
./zchip/build.sh
```

This builds `zchip/` reproducibly inside `espressif/idf:v5.5` and generates `esphome/zwire_z_blob.h`. Point your ESPHome YAML at it with `z_blob_path: ./esphome/zwire_z_blob.h`.
