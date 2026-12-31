# Zwire Dual-XIAO Bare Carrier PCB — `C6 + C6` / `S3 + C6` (v4.1)

A **50.0 × 24.0 mm, 2-layer FR-4 bare carrier PCB with ZERO discrete components AND ZERO solder jumpers** — just solder two Seeed Studio XIAO modules straight onto the board with a **regular soldering iron**.

> Looking for **`XIAO ESP32-C3 + ESP32-C6`**? Use the dedicated zero-jumper [zwire-xiao-2x-c3](../zwire-xiao-2x-c3/README.md) board (`D3/GPIO5 = ALIVE`, `D0/D8/D9` strapping pins strictly NC).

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
| **Discrete Parts / Jumpers** | **0 / 0** — bare PCB + 2× Seeed Studio XIAO modules |
| **Slot `U1` (`W`)** | `XIAO_SMD_14P` — **14 outer SMD pads only, zero back pads** (XIAO ESP32-C6 `113991254` or ESP32-S3 `113991114`) |
| **Slot `U2` (`Z`)** | `XIAO_ESP32C6_SMD_16P` — 14 outer SMD pads + **2 back-solderable `Ø1.30 mm` PTH wells** for `EN/RST` (17) & `BOOT` (21) |
| **Power & Safety** | Direct `5 V` rail from `W`'s USB-C to `Z`'s `5 V`. **Plug ONLY one USB-C cable at a time!** **`3V3` pins strictly NC** |
| **Bottom Probe Pads** | 4 aligned `Ø1.5 mm` pads at `Y = 21.20 mm`, **`2.54 mm` (0.1") header pitch**: **`5V`, `GND`, `TX`, `RX`** (`Z:` cluster, centered at `X = 25.0 mm`) |

---

## Inter-Chip Signal Map (Direct Pin-to-Pin)

| Signal | `U1` (`W`, C6/S3) Pad | `U2` (`Z`, C6) Pad | Function |
|---|---|---|---|
| `VBUS` | Pad 14 (`5V`) | Pad 14 (`5V`) | Direct shared 5 V rail (power via `W` USB-C only) |
| `GND` | Pad 13 (`GND`) | Pad 13 (`GND`) | Solid unbroken `B.Cu` ground plane |
| `DATA_Z2W` | Pad 7 (`D6`) | Pad 7 (`D6` / `U0TXD`) | 921.6 kbps COBS+CRC16 & ROM flasher (`Z TX → W RX`, pad `Z_TX`) |
| `DATA_W2Z` | Pad 8 (`D7`) | Pad 8 (`D7` / `U0RXD`) | 921.6 kbps COBS+CRC16 & ROM flasher (`W TX → Z RX`, pad `Z_RX`) |
| `ALIVE` | Pad 1 (`D0`) | Pad 1 (`D0`) | 1 Hz heartbeat (`Z → W`) |
| `D1_EN` | Pad 2 (`D1`) | Pad 2 (`D1`) | Hardware forwarding kill-switch (`W → Z`) |
| `Z_RST` | Pad 5 (`D4`) | Pad 17 (`EN/RST` PTH well) | Open-drain Z reset |
| `Z_BOOT` | Pad 6 (`D5`) | Pad 21 (`BOOT` PTH well) | Open-drain Z ROM bootloader |
| `DIAG_Z2W` | Pad 9 (`D8`) | Pad 9 (`D8`) | Optional 460.8 kbps Z diagnostic log |
| `DIAG_W2Z` | Pad 10 (`D9`) | Pad 10 (`D9`) | Optional Z diagnostic console |

---

## Bill of Materials

| Qty | Designators | Part | Package | Seeed SKU |
|---:|---|---|---|---|
| 1 | `U1` | [`XIAO-ESP32C6`](https://www.seeedstudio.com/Seeed-Studio-XIAO-ESP32C6-p-5884.html?sensecap_affiliate=JN3kD6Q&referring_service=link) (fits [`S3`](https://www.seeedstudio.com/XIAO-ESP32S3-p-5627.html?sensecap_affiliate=JN3kD6Q&referring_service=link) `113991114`) | `XIAO_SMD_14P` | `113991254` |
| 1 | `U2` | [`XIAO-ESP32C6`](https://www.seeedstudio.com/Seeed-Studio-XIAO-ESP32C6-p-5884.html?sensecap_affiliate=JN3kD6Q&referring_service=link) | `XIAO_ESP32C6_SMD_16P` | `113991254` |
| 2 | `ANT1, ANT2` | [2.4 GHz U.FL FPC Antenna](https://www.seeedstudio.com/2-4GHz-FPC-Antenna-1-16dBi-for-XIAO-ESP32S3-p-6440.html?sensecap_affiliate=JN3kD6Q&referring_service=link) | `U.FL / IPEX` | [Seeed Store](https://www.seeedstudio.com/XIAO-Series-and-accessories.html?sensecap_affiliate=JN3kD6Q&referring_service=link) |

*(Zero resistors, zero capacitors, zero diodes, zero jumpers, zero headers — order as a plain bare PCB! Browse all modules and cables at [Seeed XIAO Series & Accessories](https://www.seeedstudio.com/XIAO-Series-and-accessories.html?sensecap_affiliate=JN3kD6Q&referring_service=link).)*

## Ordering

<a href="https://www.pcbway.com/project/shareproject/Zwire_Dual_XIAO_Bare_Carrier_PCB_ESP32_C6_ESP32_C6_S3_C6_v4_1_cb138065.html"><img src="https://www.pcbway.com/project/img/images/frompcbway-1220.png" alt="PCB from PCBWay" /></a>

- **Elecrow (1-click bare PCB order):** [Order Zwire Dual-XIAO Carrier PCB on Elecrow](https://www.elecrow.com/sharepj/zwire-zigbee-over-wifi-bridge-1597.html)
- **Manual Gerber upload (any fab — Seeed Fusion, JLCPCB, PCBWay, Elecrow):** upload `manufacturing/zwire_xiao_2x_gerbers.zip` with **2 Layers**, **1.6 mm** FR-4, **Green** solder mask, **Lead-Free HASL**, **Via Covering: Tented**.

> *Disclosure: The PCBWay, Elecrow, and Seeed Studio links above are shared-project / affiliate links — ordering through them costs nothing extra and helps fund Zwire development.*

## 3D-Printable Enclosure

Use the shared 2-chip snap-fit enclosure in [enclosures/README.md](../enclosures/README.md) (`55.0 × 30.1 × 15.0 mm`, support-free FDM, **only `U1/W` USB-C open**, `U2/Z` blocked, 2× `2.6 mm` U.FL coax exit notches):
- Print-ready STLs: [`zwire_xiao_2x_tray.stl`](../enclosures/zwire-xiao-2x/zwire_xiao_2x_tray.stl), [`zwire_xiao_2x_lid.stl`](../enclosures/zwire-xiao-2x/zwire_xiao_2x_lid.stl)
- CAD STEPs: [`zwire_xiao_2x_tray.step`](../enclosures/zwire-xiao-2x/zwire_xiao_2x_tray.step), [`zwire_xiao_2x_lid.step`](../enclosures/zwire-xiao-2x/zwire_xiao_2x_lid.step), [`zwire_xiao_2x_assembly.step`](../enclosures/zwire-xiao-2x/zwire_xiao_2x_assembly.step)

## Regenerating & Verifying Locally

```bash
cd hardware/zwire-xiao-2x/scripts
python3 gen_schematic.py
python3 gen_pcb.py
python3 drc_check.py
python3 export_mfg.py
python3 render_preview.py
```
