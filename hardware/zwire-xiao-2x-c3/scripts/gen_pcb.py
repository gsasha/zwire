#!/usr/bin/env python3
"""
Generate 2-Layer KiCad 8 PCB (zwire_xiao_2x_c3.kicad_pcb)
for Zwire Dual-XIAO C3+C6 Zero-Component, Zero-Jumper Bare Carrier (v2.1, 50.0 x 24.0 mm).
"""

import json
import math
import re
import uuid
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Tuple
from design_spec import BOARD_W, BOARD_H, CORNER_R, NET_NAMES, NET_ID, SILKSCREEN_TEXTS, build_components
from autoroute_pcb import route_board

OUT_DIR = Path(__file__).resolve().parent.parent
LIB_DIR = OUT_DIR / "lib"
NS = uuid.UUID("44556677-8899-4a7b-8c9d-22c322c30001")


def uid(seed: str) -> str:
    return str(uuid.uuid5(NS, seed))


def kicad_transform(cx: float, cy: float, rot_deg: float, lx: float, ly: float, side: str = "top") -> Tuple[float, float]:
    if side == "bottom":
        lx = -lx
    rad = math.radians(rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    bx = cx + lx * c + ly * s
    by = cy - lx * s + ly * c
    return round(bx, 4), round(by, 4)


@dataclass
class PadGeom:
    num: str
    ptype: str
    shape: str
    lx: float
    ly: float
    lrot: float
    sx: float
    sy: float
    drill_x: float = 0.0
    drill_y: float = 0.0
    layers: Tuple[str, ...] = ("F.Cu", "F.Paste", "F.Mask")
    rratio: float = 0.25


def parse_kicad_mod_pads(path: Path) -> Tuple[List[PadGeom], List[Tuple[str, float, float, float, float, float]]]:
    txt = path.read_text()
    pads: List[PadGeom] = []
    idx = 0
    while True:
        m = re.search(r"\(pad\s+\"([^\"]*)\"\s+(\S+)\s+(\S+)", txt[idx:])
        if not m:
            break
        start = idx + m.start()
        depth = 0
        end = start
        for k in range(start, len(txt)):
            if txt[k] == "(":
                depth += 1
            elif txt[k] == ")":
                depth -= 1
                if depth == 0:
                    end = k + 1
                    break
        blk = txt[start:end]
        idx = end

        num, ptype, shape = m.group(1), m.group(2), m.group(3)
        at_m = re.search(r"\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+([-\d.]+))?\)", blk)
        sz_m = re.search(r"\(size\s+([-\d.]+)\s+([-\d.]+)\)", blk)
        dr_m = re.search(r"\(drill\s+(?:oval\s+)?([-\d.]+)(?:\s+([-\d.]+))?\)", blk)
        ly_m = re.search(r"\(layers\s+([^)]+)\)", blk)
        rr_m = re.search(r"\(roundrect_rratio\s+([-\d.]+)\)", blk)

        lx, ly = float(at_m.group(1)), float(at_m.group(2))
        lrot = float(at_m.group(3)) if at_m.group(3) else 0.0
        sx, sy = float(sz_m.group(1)), float(sz_m.group(2))
        dx = float(dr_m.group(1)) if dr_m else 0.0
        dy = float(dr_m.group(2)) if (dr_m and dr_m.group(2)) else dx
        layers = tuple(re.findall(r'"([^"]+)"', ly_m.group(1))) if ly_m else ("F.Cu", "F.Paste", "F.Mask")
        rr = float(rr_m.group(1)) if rr_m else 0.25
        pads.append(PadGeom(num, ptype, shape, lx, ly, lrot, sx, sy, dx, dy, layers, rr))

    lines = []
    for m in re.finditer(
        r"\(fp_line\s+\(start\s+([-\d.]+)\s+([-\d.]+)\)\s+\(end\s+([-\d.]+)\s+([-\d.]+)\).*?\(width\s+([-\d.]+)\).*?\(layer\s+\"([^\"]+)\"\)",
        txt, re.S,
    ):
        if "(fp_line" in m.group(0)[8:]:
            continue
        lines.append((m.group(6), float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)), float(m.group(5))))
    return pads, lines


def get_footprint_library() -> Dict[str, Tuple[List[PadGeom], List[Tuple[str, float, float, float, float, float]]]]:
    lib = {}
    lib["Seeed_XIAO:XIAO_SMD_14P"] = parse_kicad_mod_pads(LIB_DIR / "XIAO_SMD_14P.kicad_mod")
    lib["Seeed_XIAO:XIAO_ESP32C6_SMD_16P"] = parse_kicad_mod_pads(LIB_DIR / "XIAO_ESP32C6_SMD_16P.kicad_mod")

    tp_pads = [PadGeom("1", "smd", "circle", 0.0, 0.0, 0, 1.50, 1.50, layers=("B.Cu", "B.Mask"))]
    tp_lines = [
        ("B.CrtYd", -0.95, -0.95,  0.95, -0.95, 0.05), ("B.CrtYd",  0.95, -0.95,  0.95,  0.95, 0.05),
        ("B.CrtYd",  0.95,  0.95, -0.95,  0.95, 0.05), ("B.CrtYd", -0.95,  0.95, -0.95, -0.95, 0.05),
    ]
    lib["TestPoint:TestPoint_Pad_D1.5mm"] = (tp_pads, tp_lines)

    mh_pads = [PadGeom("", "np_thru_hole", "circle", 0.0, 0.0, 0, 2.20, 2.20, 2.20, 2.20, layers=("*.Cu", "*.Mask"))]
    mh_lines = [
        ("F.CrtYd", -2.05, -2.05,  2.05, -2.05, 0.05), ("F.CrtYd",  2.05, -2.05,  2.05,  2.05, 0.05),
        ("F.CrtYd",  2.05,  2.05, -2.05,  2.05, 0.05), ("F.CrtYd", -2.05,  2.05, -2.05, -2.05, 0.05),
    ]
    lib["MountingHole:MountingHole_2.2mm_M2"] = (mh_pads, mh_lines)
    return lib


def build_board_geometry():
    comps = build_components()
    fp_lib = get_footprint_library()

    all_pads: List[dict] = []
    for c in comps:
        pads, _ = fp_lib[c.footprint]
        for idx, p in enumerate(pads):
            bx, by = kicad_transform(c.x, c.y, c.rot, p.lx, p.ly, c.side)
            net = c.pins.get(p.num, "") if p.num else ""
            tot_rot = (c.rot + p.lrot) % 360.0
            wsx, wsy = (p.sy, p.sx) if abs(tot_rot % 180.0 - 90.0) < 1.0 else (p.sx, p.sy)
            layers = [ly.replace("F.", "B.") for ly in p.layers] if c.side == "bottom" else list(p.layers)
            all_pads.append({
                "ref": c.ref, "num": p.num, "idx": idx, "net": net,
                "x": bx, "y": by, "sx": wsx, "sy": wsy,
                "ptype": p.ptype, "shape": p.shape,
                "drill_x": p.drill_x, "drill_y": p.drill_y,
                "layers": layers,
            })

    # 2-Layer Stackup: solid B.Cu GND pour (clearance 0.254 mm around non-GND copper)
    zones = [
        {
            "net": "GND", "layer": "B.Cu", "priority": 0, "clearance": 0.254,
            "poly": [(0.4, 0.4), (BOARD_W - 0.4, 0.4), (BOARD_W - 0.4, BOARD_H - 0.4), (0.4, BOARD_H - 0.4)],
        },
    ]

    tracks, vias = route_board(BOARD_W, BOARD_H, comps, all_pads, zones)
    return comps, fp_lib, all_pads, zones, tracks, vias


def write_kicad_pcb():
    comps, fp_lib, all_pads, zones, tracks, vias = build_board_geometry()

    lines = []
    lines.append('(kicad_pcb (version 20240108) (generator "zwire_xiao_2x_c3_gen") (generator_version "2.1")')
    lines.append('  (general (thickness 1.6) (legacy_teardrops no))')
    lines.append('  (paper "A4")')
    lines.append('  (title_block')
    lines.append('    (title "Zwire Dual-XIAO C3+C6 Zero-Component, Zero-Jumper Bare Carrier PCB")')
    lines.append('    (date "2026-12-30")')
    lines.append('    (rev "2.1")')
    lines.append('    (comment 1 "50.0 x 24.0 mm | 2L FR-4 | ZERO discrete parts | ZERO jumpers | W(C3) + Z(C6)")')
    lines.append('  )')

    lines.append('  (layers')
    lines.append('    (0 "F.Cu" signal)')
    lines.append('    (31 "B.Cu" signal)')
    lines.append('    (32 "B.Adhes" user "B.Adhesive")')
    lines.append('    (33 "F.Adhes" user "F.Adhesive")')
    lines.append('    (34 "B.Paste" user)')
    lines.append('    (35 "F.Paste" user)')
    lines.append('    (36 "B.SilkS" user "B.Silkscreen")')
    lines.append('    (37 "F.SilkS" user "F.Silkscreen")')
    lines.append('    (38 "B.Mask" user)')
    lines.append('    (39 "F.Mask" user)')
    lines.append('    (40 "Dwgs.User" user "User.Drawings")')
    lines.append('    (41 "Cmts.User" user "User.Comments")')
    lines.append('    (42 "Eco1.User" user "User.Eco1")')
    lines.append('    (43 "Eco2.User" user "User.Eco2")')
    lines.append('    (44 "Edge.Cuts" user)')
    lines.append('    (45 "Margin" user)')
    lines.append('    (46 "B.CrtYd" user "B.Courtyard")')
    lines.append('    (47 "F.CrtYd" user "F.Courtyard")')
    lines.append('    (48 "B.Fab" user)')
    lines.append('    (49 "F.Fab" user)')
    lines.append('  )')

    lines.append('  (setup')
    lines.append('    (stackup')
    lines.append('      (layer "F.SilkS" (type "Top Silk Screen"))')
    lines.append('      (layer "F.Paste" (type "Top Solder Paste"))')
    lines.append('      (layer "F.Mask" (type "Top Solder Mask") (color "Green") (thickness 0.01))')
    lines.append('      (layer "F.Cu" (type "copper") (thickness 0.035))')
    lines.append('      (layer "dielectric 1" (type "core") (thickness 1.51) (material "FR4") (epsilon_r 4.6) (loss_tangent 0.02))')
    lines.append('      (layer "B.Cu" (type "copper") (thickness 0.035))')
    lines.append('      (layer "B.Mask" (type "Bottom Solder Mask") (color "Green") (thickness 0.01))')
    lines.append('      (layer "B.Paste" (type "Bottom Solder Paste"))')
    lines.append('      (layer "B.SilkS" (type "Bottom Silk Screen"))')
    lines.append('      (copper_finish "HASL lead free")')
    lines.append('      (dielectric_constraints no)')
    lines.append('    )')
    lines.append('    (pad_to_mask_clearance 0.035)')
    lines.append('    (allow_soldermask_bridges_in_footprints no)')
    lines.append('  )')

    for nid, nname in enumerate(NET_NAMES):
        lines.append(f'  (net {nid} "{nname}")')

    r, w, h = CORNER_R, BOARD_W, BOARD_H
    for i, (x1, y1, x2, y2) in enumerate([(r, 0, w - r, 0), (w, r, w, h - r), (w - r, h, r, h), (0, h - r, 0, r)]):
        lines.append(f'  (gr_line (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f}) (stroke (width 0.1) (type solid)) (layer "Edge.Cuts") (uuid "{uid(f"edge_l_{i}")}"))')
    k = r * (1.0 - math.sqrt(0.5))
    for i, (s, m, e) in enumerate([
        ((0, r), (k, k), (r, 0)), ((w - r, 0), (w - k, k), (w, r)),
        ((w, h - r), (w - k, h - k), (w - r, h)), ((r, h), (k, h - k), (0, h - r)),
    ]):
        lines.append(f'  (gr_arc (start {s[0]:.3f} {s[1]:.3f}) (mid {m[0]:.3f} {m[1]:.3f}) (end {e[0]:.3f} {e[1]:.3f}) (stroke (width 0.1) (type solid)) (layer "Edge.Cuts") (uuid "{uid(f"edge_a_{i}")}"))')

    for idx, (txt, tx, ty, ly, sz, th) in enumerate(SILKSCREEN_TEXTS):
        mirror = (ly == "B.SilkS")
        j = "(justify mirror)" if mirror else ""
        lines.append(f'  (gr_text "{txt}" (at {tx:.2f} {ty:.2f} 0) (layer "{ly}") (uuid "{uid(f"stxt_{idx}_{txt}")}") (effects (font (size {sz} {sz}) (thickness {th})) {j}))')

    for c in comps:
        pads, flines = fp_lib[c.footprint]
        flayer = "B.Cu" if c.side == "bottom" else "F.Cu"
        slayer = "B.SilkS" if c.side == "bottom" else "F.SilkS"
        fablayer = "B.Fab" if c.side == "bottom" else "F.Fab"
        lines.append(f'  (footprint "{c.footprint}" (layer "{flayer}") (uuid "{uid("fp_" + c.ref)}")')
        lines.append(f'    (at {c.x:.4f} {c.y:.4f} {c.rot:.1f})')
        lines.append(f'    (property "Reference" "{c.ref}" (at 0 -1.5 0) (layer "{slayer}") (hide yes) (uuid "{uid("ref_" + c.ref)}") (effects (font (size 0.7 0.7) (thickness 0.12)) {"(justify mirror)" if c.side == "bottom" else ""}))')
        val_layer = slayer if c.ref.startswith("TP") else fablayer
        val_y = 1.6 if c.ref.startswith("TP") else 1.5
        lines.append(f'    (property "Value" "{c.value}" (at 0 {val_y} 0) (layer "{val_layer}") (hide yes) (uuid "{uid("val_" + c.ref)}") (effects (font (size 0.7 0.7) (thickness 0.12)) {"(justify mirror)" if c.side == "bottom" else ""}))')
        if c.lcsc:
            lines.append(f'    (property "LCSC" "{c.lcsc}" (at 0 0 0) (layer "{fablayer}") (hide yes) (uuid "{uid("lcsc_" + c.ref)}") (effects (font (size 0.8 0.8) (thickness 0.12))))')
        lines.append('    (attr smd)' if c.in_pos else '    (attr board_only exclude_from_pos_files exclude_from_bom)')

        for li, (ly, x1, y1, x2, y2, wline) in enumerate(flines):
            if c.side == "bottom":
                ly = ly.replace("F.", "B.")
                x1, x2 = -x1, -x2
            lines.append(f'    (fp_line (start {x1:.4f} {y1:.4f}) (end {x2:.4f} {y2:.4f}) (stroke (width {wline}) (type solid)) (layer "{ly}") (uuid "{uid(f"fl_{c.ref}_{li}")}"))')

        for pi, p in enumerate(pads):
            net_name = c.pins.get(p.num, "") if p.num else ""
            nid = NET_ID.get(net_name, 0)
            lx = -p.lx if c.side == "bottom" else p.lx
            ly = p.ly
            pad_layers = [l.replace("F.", "B.") for l in p.layers] if c.side == "bottom" else list(p.layers)
            layers_str = " ".join(f'"{l}"' for l in pad_layers)
            prot = (c.rot + p.lrot) % 360.0
            drill_str = ""
            if p.drill_x > 0:
                drill_str = f' (drill oval {p.drill_x:.4f} {p.drill_y:.4f})' if abs(p.drill_x - p.drill_y) > 1e-4 else f' (drill {p.drill_x:.4f})'
            rr_str = f' (roundrect_rratio {p.rratio})' if p.shape == "roundrect" else ""
            net_str = f' (net {nid} "{net_name}")' if nid > 0 else ""
            lines.append(
                f'    (pad "{p.num}" {p.ptype} {p.shape} (at {lx:.4f} {ly:.4f} {prot:.1f}) '
                f'(size {p.sx:.4f} {p.sy:.4f}){drill_str} (layers {layers_str}){rr_str}{net_str} '
                f'(uuid "{uid(f"pad_{c.ref}_{pi}")}"))'
            )
        lines.append('  )')

    for ti, t in enumerate(tracks):
        lines.append(
            f'  (segment (start {t["x1"]:.4f} {t["y1"]:.4f}) (end {t["x2"]:.4f} {t["y2"]:.4f}) '
            f'(width {t["w"]:.3f}) (layer "{t["layer"]}") (net {NET_ID[t["net"]]}) (uuid "{uid(f"seg_{ti}")}"))'
        )
    for vi, v in enumerate(vias):
        lines.append(
            f'  (via (at {v["x"]:.4f} {v["y"]:.4f}) (size {v["size"]:.3f}) (drill {v["drill"]:.3f}) '
            f'(layers "F.Cu" "B.Cu") (net {NET_ID[v["net"]]}) (uuid "{uid(f"via_{vi}")}"))'
        )
    for zi, z in enumerate(zones):
        pts_str = " ".join(f"(xy {x:.3f} {y:.3f})" for x, y in z["poly"])
        lines.append(f'  (zone (net {NET_ID[z["net"]]}) (net_name "{z["net"]}") (layer "{z["layer"]}") (uuid "{uid(f"zone_{zi}")}")')
        lines.append('    (hatch edge 0.5)')
        lines.append(f'    (priority {z["priority"]})')
        lines.append(f'    (connect_pads (clearance {z["clearance"]}))')
        lines.append('    (min_thickness 0.2)')
        lines.append('    (filled_areas_thickness no)')
        lines.append('    (fill yes (thermal_gap 0.3) (thermal_bridge_width 0.35))')
        lines.append(f'    (polygon (pts {pts_str}))')
        lines.append('  )')

    lines.append(')')
    pcb_path = OUT_DIR / "zwire_xiao_2x_c3.kicad_pcb"
    pcb_path.write_text("\n".join(lines) + "\n")

    geom = {
        "board_w": BOARD_W, "board_h": BOARD_H, "corner_r": CORNER_R,
        "components": [asdict(c) for c in comps],
        "pads": all_pads, "zones": zones, "tracks": tracks, "vias": vias,
    }
    (OUT_DIR / "scripts/board_geom.json").write_text(json.dumps(geom, indent=2))
    print(f"Wrote {pcb_path} ({len(lines)} lines, {len(comps)} footprints, {len(tracks)} track segments, {len(vias)} vias, {len(zones)} copper zones)")


if __name__ == "__main__":
    write_kicad_pcb()
