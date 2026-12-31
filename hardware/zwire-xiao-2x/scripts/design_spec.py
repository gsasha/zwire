#!/usr/bin/env python3
"""
Zwire Dual-XIAO Zero-Component, Zero-Jumper Bare Carrier PCB (v4.1) — Shared Design Spec
========================================================================================
Board:    50.0 x 24.0 mm, 2-Layer FR-4 (1.6 mm, Green HASL, tented vias)
Parts:    ZERO discrete components AND ZERO solder jumpers! Only the two XIAO modules.
          100% buildable with a regular soldering iron (outer castellations + two
          back-solderable Ø1.30 mm PTH wells on U2 for EN(17) and BOOT(21)).
Modules:  U1 = W (Wi-Fi/ESPHome supervisor; XIAO ESP32-C6 or ESP32-S3) — 14P (zero back pads)
          U2 = Z (Zigbee 3.0 router; XIAO ESP32-C6) — 14P + EN(17)/BOOT(21) PTH wells
          (For XIAO ESP32-C3 + C6, use the dedicated zero-jumper zwire-xiao-2x-c3 board!)
Power:    Direct 5V rail from W's USB-C to Z's 5V. Plug ONLY one USB-C cable at a time.
          3V3 pins are strictly NC.
"""

from dataclasses import dataclass
from typing import Dict

BOARD_W = 50.0
BOARD_H = 24.0
CORNER_R = 1.5


@dataclass
class Component:
    ref: str
    value: str
    footprint: str
    lcsc: str
    seeed_sku: str
    mfr_pn: str
    description: str
    jlcpcb_tier: str  # DIY/OPL, Mech
    pins: Dict[str, str]
    x: float = 0.0
    y: float = 0.0
    rot: float = 0.0
    side: str = "top"
    in_bom: bool = True
    in_pos: bool = True
    cpl_rot_offset: float = 0.0
    cpl_dx: float = 0.0
    cpl_dy: float = 0.0


NET_NAMES = [
    "",
    "GND",
    "VBUS",
    "DATA_Z2W",
    "DATA_W2Z",
    "ALIVE",
    "D1_EN",
    "Z_RST",
    "Z_BOOT",
    "DIAG_Z2W",
    "DIAG_W2Z",
]

NET_ID = {name: i for i, name in enumerate(NET_NAMES)}


def build_components():
    comps = []

    # 1. Mounting Holes (4x M2 NPTH, 2.2 mm drill, R=2.05 mm keepout)
    for ref, (hx, hy) in [
        ("H1", (2.6, 2.6)),
        ("H2", (47.4, 2.6)),
        ("H3", (2.6, 21.4)),
        ("H4", (47.4, 21.4)),
    ]:
        comps.append(Component(
            ref=ref, value="M2", footprint="MountingHole:MountingHole_2.2mm_M2",
            lcsc="", seeed_sku="", mfr_pn="M2_NPTH",
            description="M2 mounting hole (2.2 mm drill, 4.0 mm keepout)",
            jlcpcb_tier="Mech", pins={}, x=hx, y=hy, in_bom=False, in_pos=False,
        ))

    # 2. XIAO Modules (USB-C top overhang 0.55 mm; U.FL at Y=22.0)
    comps.append(Component(
        ref="U1", value="XIAO-W", footprint="Seeed_XIAO:XIAO_SMD_14P",
        lcsc="", seeed_sku="113991254", mfr_pn="XIAO-ESP32C6",
        description="W supervisor (XIAO ESP32-C6 113991254; also fits S3 113991114; use zwire-xiao-2x-c3 for C3)",
        jlcpcb_tier="DIY/OPL",
        pins={
            "1": "ALIVE",     # D0
            "2": "D1_EN",     # D1
            "5": "Z_RST",     # D4
            "6": "Z_BOOT",    # D5
            "7": "DATA_Z2W",  # D6
            "8": "DATA_W2Z",  # D7
            "9": "DIAG_Z2W",  # D8
            "10": "DIAG_W2Z", # D9
            "13": "GND",
            "14": "VBUS",
        },
        x=14.5, y=11.5, rot=0.0,
    ))

    comps.append(Component(
        ref="U2", value="XIAO-Z", footprint="Seeed_XIAO:XIAO_ESP32C6_SMD_16P",
        lcsc="", seeed_sku="113991254", mfr_pn="XIAO-ESP32C6",
        description="Z dedicated Zigbee router (Seeed XIAO ESP32-C6, SKU 113991254; EN/BOOT PTH wells)",
        jlcpcb_tier="DIY/OPL",
        pins={
            "1": "ALIVE",     # D0
            "2": "D1_EN",     # D1
            "7": "DATA_Z2W",  # D6 (U0TXD)
            "8": "DATA_W2Z",  # D7 (U0RXD)
            "9": "DIAG_Z2W",  # D8
            "10": "DIAG_W2Z", # D9
            "13": "GND",
            "14": "VBUS",
            "17": "Z_RST",    # Ø1.9/1.3 mm back-solder PTH well
            "21": "Z_BOOT",   # Ø1.9/1.3 mm back-solder PTH well
        },
        x=35.5, y=11.5, rot=0.0,
    ))

    # 3. Bottom-Side Probe Pads (B.Cu, Ø1.5 mm, 2.54 mm pitch; U2.17/U2.21 PTH wells double as Z_RST/Z_BOOT)
    tps = [
        ("TP1", "5V",   "VBUS",     21.19, 21.20),
        ("TP2", "GND",  "GND",      23.73, 21.20),
        ("TP3", "Z_TX", "DATA_Z2W", 26.27, 21.20),
        ("TP4", "Z_RX", "DATA_W2Z", 28.81, 21.20),
    ]
    for ref, lbl, net, tx, ty in tps:
        comps.append(Component(
            ref=ref, value=lbl, footprint="TestPoint:TestPoint_Pad_D1.5mm",
            lcsc="", seeed_sku="", mfr_pn="TESTPAD",
            description=f"Bottom probe pad: {lbl} ({net})",
            jlcpcb_tier="Mech", pins={"1": net},
            x=tx, y=ty, side="bottom", in_bom=False, in_pos=False,
        ))

    return comps


SILKSCREEN_TEXTS = [
    # Top silkscreen (F.SilkS) — zero jumpers, large readable labels under chips
    ("U1: W",                         14.5,  8.20, "F.SilkS", 2.30, 0.32),
    ("ESP32-C6/S3",                   14.5, 12.60, "F.SilkS", 1.20, 0.18),
    ("USB-C IN",                      14.5, 16.60, "F.SilkS", 1.25, 0.18),
    ("EN",                            37.9,  5.40, "F.SilkS", 0.90, 0.15),
    ("BOOT",                          38.6, 10.50, "F.SilkS", 0.90, 0.15),
    ("U2: Z",                         35.5, 14.60, "F.SilkS", 2.15, 0.30),
    ("ESP32-C6",                      35.5, 18.30, "F.SilkS", 1.35, 0.20),
    ("ZWIRE-XIAO-2X v4.1 | 1 USB ONLY", 25.0, 23.00, "F.SilkS", 0.85, 0.14),
    # Bottom silkscreen (B.SilkS — mirrored so readable when flipped: Z: RX TX GND 5V)
    ("Meda design by gsasha",         25.0,  1.90, "B.SilkS", 1.10, 0.18),
    ("Z_RST",                         38.9,  5.40, "B.SilkS", 1.20, 0.20),
    ("Z_BOOT",                        39.4, 10.48, "B.SilkS", 1.20, 0.20),
    ("ZWIRE-XIAO-2X",                 12.0,  9.20, "B.SilkS", 0.95, 0.16),
    ("v4.1 | 1 USB ONLY",             12.0, 11.10, "B.SilkS", 0.85, 0.14),
    ("5V",                            21.19, 22.85, "B.SilkS", 0.85, 0.14),
    ("GND",                           23.73, 22.85, "B.SilkS", 0.80, 0.14),
    ("TX",                            26.27, 22.85, "B.SilkS", 0.85, 0.14),
    ("RX",                            28.81, 22.85, "B.SilkS", 0.85, 0.14),
    ("Z:",                            31.15, 22.85, "B.SilkS", 0.85, 0.14),
]
