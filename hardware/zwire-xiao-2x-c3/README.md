# Zwire Dual-XIAO Bare Carrier PCB — `ESP32-C3 + ESP32-C6` (v2.1)

A dedicated **50.0 × 24.0 mm, 2-layer FR-4 bare carrier PCB with ZERO discrete components AND ZERO solder jumpers** specifically for pairing a **Seeed Studio XIAO ESP32-C3** (`U1 = W`) with a **XIAO ESP32-C6** (`U2 = Z`).

> Looking for **`C6 + C6`** or **`S3 + C6`** (with optional `DIAG` UART on `D8`/`D9`)? Use [zwire-xiao-2x](../zwire-xiao-2x/README.md) (`v4.1`).

## Why a Separate C3+C6 Board?

On the XIAO ESP32-C3, `D0` (`GPIO2`), `D8` (`GPIO8`), and `D9` (`GPIO9/BOOT`) are **boot-strapping pins**. Instead of cluttering one universal board with cut-and-bridge solder jumpers, this board hard-wires:
- `Z.D0` (1 Hz `ALIVE` heartbeat) straight to **`W.D3` (`GPIO5`)**, completely safe during C3 boot.
- C3 pins `D0`, `D8`, and `D9` left strictly **NC** — zero jumpers to cut or bridge.

## Visual Previews

### Top View (`F.Cu` — Zero Parts, Zero Jumpers)
![Top View](renders/pcb_top.png)

### Bottom View (`B.Cu` Unbroken GND Pour + Aligned `5V / GND / Z_TX / Z_RX` + PTH Wells)
![Bottom View](renders/pcb_bottom.png)

---

## Key Specifications

| Parameter | Specification |
|---|---|
| **Dimensions** | **`50.0 × 24.0 mm`**, `1.5 mm` corner fillets, 4× M2 NPTH corner mounting holes (`2.2 mm` drill, `Ø4.0 mm` keepout) |
| **Stackup** | **2-Layer FR-4** (`1.6 mm`, Green solder mask, Lead-Free HASL, **tented vias** — zero via-in-pads) |
| **Discrete Parts / Jumpers** | **0 / 0** — bare PCB + `XIAO-ESP32C3` + `XIAO-ESP32C6` |
| **Slot `U1` (`W`)** | `XIAO_SMD_14P` — XIAO ESP32-C3 (`113991054`), **zero back pads** |
| **Slot `U2` (`Z`)** | `XIAO_ESP32C6_SMD_16P` — XIAO ESP32-C6 (`113991254`), **2 back-solderable `Ø1.30 mm` PTH wells** (`EN`/`BOOT`) |
| **Power & Safety** | Direct `5 V` rail from `W`'s USB-C to `Z`'s `5 V`. **Plug ONLY one USB-C cable at a time!** **`3V3` pins strictly NC** |
| **Bottom Probe Pads** | 4 aligned `Ø1.5 mm` pads at `Y = 21.20 mm`, **`2.54 mm` (0.1") header pitch**: **`5V`, `GND`, `TX`, `RX`** (`Z:` cluster, centered at `X = 25.0 mm`) |

---

## Inter-Chip Signal Map (Direct Pin-to-Pin)

| Signal | `U1` (`W`, C3) Pad | `U2` (`Z`, C6) Pad | Function |
|---|---|---|---|
| `VBUS` | Pad 14 (`5V`) | Pad 14 (`5V`) | Direct shared 5 V rail (power via `W` USB-C only) |
| `GND` | Pad 13 (`GND`) | Pad 13 (`GND`) | Solid unbroken `B.Cu` ground plane |
| `DATA_Z2W` | Pad 7 (`D6` / `GPIO21`) | Pad 7 (`D6` / `U0TXD`) | 921.6 kbps COBS+CRC16 & ROM flasher (`Z TX → W RX`, pad `Z_TX`) |
| `DATA_W2Z` | Pad 8 (`D7` / `GPIO20`) | Pad 8 (`D7` / `U0RXD`) | 921.6 kbps COBS+CRC16 & ROM flasher (`W TX → Z RX`, pad `Z_RX`) |
| `ALIVE` | **Pad 4 (`D3` / `GPIO5`)** | Pad 1 (`D0`) | 1 Hz heartbeat (`Z → W`, strapping-safe!) |
| `D1_EN` | Pad 2 (`D1` / `GPIO3`) | Pad 2 (`D1`) | Hardware forwarding kill-switch (`W → Z`) |
| `Z_RST` | Pad 5 (`D4` / `GPIO6`) | Pad 17 (`EN/RST` PTH well) | Open-drain Z reset |
| `Z_BOOT` | Pad 6 (`D5` / `GPIO7`) | Pad 21 (`BOOT` PTH well) | Open-drain Z ROM bootloader |
| `D0 / D8 / D9` | **NC** | **NC** | C3 strapping pins left unconnected |

> **ESPHome YAML note:** Because `ALIVE` moves to `D3` (`GPIO5`) and `DIAG` UART (`D8`/`D9`) is disconnected, set `alive_pin: GPIO5` and leave optional `DIAG` disabled in your C3 config.

---

## Bill of Materials

| Qty | Designators | Part | Package | Seeed SKU |
|---:|---|---|---|---|
| 1 | `U1` | [`XIAO-ESP32C3`](https://www.seeedstudio.com/Seeed-XIAO-ESP32C3-p-5431.html?sensecap_affiliate=JN3kD6Q&referring_service=link) | `XIAO_SMD_14P` | `113991054` |
| 1 | `U2` | [`XIAO-ESP32C6`](https://www.seeedstudio.com/Seeed-Studio-XIAO-ESP32C6-p-5884.html?sensecap_affiliate=JN3kD6Q&referring_service=link) | `XIAO_ESP32C6_SMD_16P` | `113991254` |
| 2 | `ANT1, ANT2` | [2.4 GHz U.FL FPC Antenna](https://www.seeedstudio.com/2-4GHz-FPC-Antenna-1-16dBi-for-XIAO-ESP32S3-p-6440.html?sensecap_affiliate=JN3kD6Q&referring_service=link) | `U.FL / IPEX` | [Seeed Store](https://www.seeedstudio.com/XIAO-Series-and-accessories.html?sensecap_affiliate=JN3kD6Q&referring_service=link) |

*(Zero resistors, zero capacitors, zero diodes, zero jumpers, zero headers — order as a plain bare PCB! Browse all modules and cables at [Seeed XIAO Series & Accessories](https://www.seeedstudio.com/XIAO-Series-and-accessories.html?sensecap_affiliate=JN3kD6Q&referring_service=link).)*

## Ordering

<a href="https://www.pcbway.com/project/shareproject/Zwire_Dual_XIAO_Bare_Carrier_PCB_ESP32_C3_ESP32_C6_v2_1_6edca36d.html"><img src="https://www.pcbway.com/project/img/images/frompcbway-1220.png" alt="PCB from PCBWay" /></a>

- **Elecrow (1-click bare PCB order):** [Order Zwire Dual-XIAO C3+C6 Carrier PCB on Elecrow](https://www.elecrow.com/sharepj/zwire-zigbee-over-wifi-bridge-using-esp32-c3-and-esp32-c6-1598.html)
- **Manual Gerber upload (any fab — Seeed Fusion, JLCPCB, PCBWay, Elecrow):** upload `manufacturing/zwire_xiao_2x_c3_gerbers.zip` with **2 Layers**, **1.6 mm** FR-4, **Green** solder mask, **Lead-Free HASL**, **Via Covering: Tented**.

> *Disclosure: The PCBWay, Elecrow, and Seeed Studio links above are shared-project / affiliate links — ordering through them costs nothing extra and helps fund Zwire development.*

## 3D-Printable Enclosure

Shares the identical `50.0 × 24.0 mm` footprint, M2 mounting holes, and `U1/W` / `U2/Z` placements with `zwire-xiao-2x` — use the shared 2-chip snap-fit enclosure in [enclosures/README.md](../enclosures/README.md) (`55.0 × 30.1 × 15.0 mm`, support-free FDM, **only `U1/W` USB-C open**, `U2/Z` blocked, 2× `2.6 mm` U.FL coax exit notches):
- Print-ready STLs: [`zwire_xiao_2x_tray.stl`](../enclosures/zwire-xiao-2x/zwire_xiao_2x_tray.stl), [`zwire_xiao_2x_lid.stl`](../enclosures/zwire-xiao-2x/zwire_xiao_2x_lid.stl)
- CAD STEPs: [`zwire_xiao_2x_tray.step`](../enclosures/zwire-xiao-2x/zwire_xiao_2x_tray.step), [`zwire_xiao_2x_lid.step`](../enclosures/zwire-xiao-2x/zwire_xiao_2x_lid.step), [`zwire_xiao_2x_assembly.step`](../enclosures/zwire-xiao-2x/zwire_xiao_2x_assembly.step)

## Regenerating & Verifying Locally

```bash
cd hardware/zwire-xiao-2x-c3/scripts
python3 gen_schematic.py
python3 gen_pcb.py
python3 drc_check.py
python3 export_mfg.py
python3 render_preview.py
```
