#!/usr/bin/env python3
"""
Generate KiCad 8 Project (.kicad_pro) and Schematic (.kicad_sch)
for Zwire Dual-XIAO C3+C6 Zero-Component, Zero-Jumper Bare Carrier PCB (v2.1).
"""

import json
import uuid
from pathlib import Path
from design_spec import build_components

OUT_DIR = Path(__file__).resolve().parent.parent
NS = uuid.UUID("99112233-4455-4c3d-9e8f-22c322c30002")


def uid(seed: str) -> str:
    return str(uuid.uuid5(NS, seed))


def write_kicad_pro():
    pro = {
        "board": {
            "3dviewports": [],
            "design_settings": {
                "rules": {
                    "min_clearance": 0.16,
                    "min_copper_edge_clearance": 0.35,
                    "min_hole_clearance": 0.25,
                    "min_hole_to_hole": 0.25,
                    "min_silk_clearance": 0.1,
                    "min_track_width": 0.16,
                    "min_via_annular_width": 0.15,
                    "min_via_diameter": 0.60,
                    "solder_mask_clearance": 0.035,
                    "solder_mask_min_width": 0.1,
                },
                "track_widths": [0.0, 0.25, 0.35, 0.6],
                "via_dimensions": [{"diameter": 0.0, "drill": 0.0}, {"diameter": 0.6, "drill": 0.3}],
            },
        },
        "meta": {"filename": "zwire_xiao_2x_c3.kicad_pro", "version": 1},
        "net_settings": {
            "classes": [
                {"name": "Default", "clearance": 0.16, "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3},
                {"name": "Power", "clearance": 0.20, "track_width": 0.60, "via_diameter": 0.6, "via_drill": 0.3},
            ],
            "netclass_assignments": {"GND": "Power", "VBUS": "Power"},
        },
        "sheets": [[uid("root_sheet"), "Root"]],
    }
    (OUT_DIR / "zwire_xiao_2x_c3.kicad_pro").write_text(json.dumps(pro, indent=2) + "\n")


def sym_xiao(name: str, with_prog: bool) -> str:
    left_pins = [("1", "D0"), ("2", "D1"), ("3", "D2"), ("4", "D3"), ("5", "D4"), ("6", "D5"), ("7", "D6")]
    right_pins = [("14", "5V"), ("13", "GND"), ("12", "3V3_NC"), ("11", "D10"), ("10", "D9"), ("9", "D8"), ("8", "D7")]
    short = name.split(":")[-1]
    lines = [
        f'    (symbol "{name}" (pin_names (offset 1.016)) (in_bom yes) (on_board yes)',
        f'      (symbol "{short}_0_1" (rectangle (start -8.89 11.43) (end 8.89 -11.43) (stroke (width 0.254) (type default)) (fill (type background))))',
        f'      (symbol "{short}_1_1"',
    ]
    for i, (num, pname) in enumerate(left_pins):
        lines.append(f'        (pin bidirectional line (at -11.43 {7.62 - i * 2.54:.2f} 0) (length 2.54) (name "{pname}" (effects (font (size 1.27 1.27)))) (number "{num}" (effects (font (size 1.27 1.27)))))')
    for i, (num, pname) in enumerate(right_pins):
        lines.append(f'        (pin bidirectional line (at 11.43 {7.62 - i * 2.54:.2f} 180) (length 2.54) (name "{pname}" (effects (font (size 1.27 1.27)))) (number "{num}" (effects (font (size 1.27 1.27)))))')
    if with_prog:
        lines.append('        (pin input line (at -2.54 -13.97 90) (length 2.54) (name "EN_PTH" (effects (font (size 1.27 1.27)))) (number "17" (effects (font (size 1.27 1.27)))))')
        lines.append('        (pin input line (at 2.54 -13.97 90) (length 2.54) (name "BOOT_PTH" (effects (font (size 1.27 1.27)))) (number "21" (effects (font (size 1.27 1.27)))))')
    lines.append('      )\n    )')
    return "\n".join(lines)


def write_kicad_sch():
    comps = build_components()
    by_ref = {c.ref: c for c in comps}
    lines = [
        '(kicad_sch (version 20231120) (generator "zwire_xiao_2x_c3_sch") (generator_version "2.1")',
        f'  (uuid "{uid("sch_root")}")',
        '  (paper "A3")',
        '  (title_block',
        '    (title "Zwire Dual-XIAO C3+C6 Bare Carrier PCB")',
        '    (date "2026-12-30")',
        '    (rev "2.1")',
        '    (comment 1 "50 x 24 mm 2L FR-4 | ZERO discrete parts | ZERO jumpers | Soldering-iron only")',
        '    (comment 2 "C3 D3/GPIO5=ALIVE | C3 D0/D8/D9 NC | U2.17/U2.21 back-solder PTH wells")',
        '  )',
        '  (lib_symbols',
        sym_xiao("Seeed_XIAO:XIAO_SMD_14P", False),
        sym_xiao("Seeed_XIAO:XIAO_ESP32C6_SMD_16P", True),
        '  )',
    ]

    def add_label(net: str, x: float, y: float, angle: float = 0):
        if net:
            lines.append(f'  (global_label "{net}" (shape bidirectional) (at {x:.2f} {y:.2f} {angle:.0f}) (effects (font (size 1.0 1.0))) (uuid "{uid(f"gl_{net}_{x:.2f}_{y:.2f}")}"))')

    for ref, px, py, sym, with_prog in [
        ("U1", 88.9,  88.9, "Seeed_XIAO:XIAO_SMD_14P", False),
        ("U2", 190.5, 88.9, "Seeed_XIAO:XIAO_ESP32C6_SMD_16P", True),
    ]:
        c = by_ref[ref]
        lines.append(f'  (symbol (lib_id "{sym}") (at {px:.2f} {py:.2f} 0) (unit 1) (in_bom yes) (on_board yes) (uuid "{uid("sch_" + ref)}")')
        lines.append(f'    (property "Reference" "{c.ref}" (at {px:.2f} {py - 15.24:.2f} 0) (effects (font (size 1.27 1.27))))')
        lines.append(f'    (property "Value" "{c.value}" (at {px:.2f} {py + 16.51:.2f} 0) (effects (font (size 1.27 1.27))))')
        lines.append(f'    (property "Footprint" "{c.footprint}" (at {px:.2f} {py:.2f} 0) (effects (font (size 1.27 1.27)) hide))')
        lines.append('  )')
        for i in range(7):
            add_label(c.pins.get(str(i + 1), ""), px - 11.43, py - 7.62 + i * 2.54, 180)
            add_label(c.pins.get(str(14 - i), ""), px + 11.43, py - 7.62 + i * 2.54, 0)
        if with_prog:
            add_label(c.pins.get("17", ""), px - 2.54, py + 13.97, 270)
            add_label(c.pins.get("21", ""), px + 2.54, py + 13.97, 270)

    for i, (txt, nx, ny) in enumerate([
        ("ZERO-COMPONENT, ZERO-JUMPER C3+C6 BARE PCB: U1 (XIAO ESP32-C3) + U2 (XIAO ESP32-C6). No parts, no cut jumpers.", 50.8, 139.70),
        ("Direct 5V rail (VBUS): power via W (C3) USB-C only — plug ONLY one USB-C cable at a time. 3V3 strictly NC.", 50.8, 146.05),
        ("ESP32-C3 strapping-safe wiring: Z.D0 -> W.D3 (GPIO5). C3 D0/D8/D9 left NC. Set alive_pin=GPIO5 & disable DIAG in YAML.", 50.8, 152.40),
    ]):
        lines.append(f'  (text "{txt}" (at {nx:.2f} {ny:.2f} 0) (effects (font (size 1.27 1.27)) (justify left)) (uuid "{uid(f"note_{i}")}"))')

    lines.append(')')
    sch_path = OUT_DIR / "zwire_xiao_2x_c3.kicad_sch"
    sch_path.write_text("\n".join(lines) + "\n")
    print(f"Wrote {sch_path} ({len(lines)} lines)")


if __name__ == "__main__":
    write_kicad_pro()
    write_kicad_sch()
