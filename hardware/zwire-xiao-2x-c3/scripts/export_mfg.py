#!/usr/bin/env python3
"""
Export 2-Layer Fabrication & Assembly Package for Zwire Dual-XIAO C3+C6 Zero-Jumper Bare Carrier (v2.1):
  - manufacturing/bom_seeed_fusion.csv
  - manufacturing/bom_jlcpcb.csv
  - manufacturing/cpl.csv
  - manufacturing/gerbers/*.gtl, *.gbl, *.gts, *.gbs, *.gtp, *.gto, *.gbo, *.gm1, *.drl
  - manufacturing/zwire_xiao_2x_c3_gerbers.zip
"""

import csv
import json
import math
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple
from design_spec import BOARD_W, BOARD_H, CORNER_R, SILKSCREEN_TEXTS, build_components
from gen_pcb import get_footprint_library, kicad_transform

OUT_DIR = Path(__file__).resolve().parent.parent
MFG_DIR = OUT_DIR / "manufacturing"
GERBER_DIR = MFG_DIR / "gerbers"

MASK_EXP = 0.035
ZONE_CLR = 0.254

STROKE_FONT: Dict[str, List[List[Tuple[float, float]]]] = {
    "A": [[(0, 6), (2, 0), (4, 6)], [(0.7, 4), (3.3, 4)]],
    "B": [[(0, 6), (0, 0), (3, 0), (4, 1), (4, 2), (3, 3), (0, 3)], [(3, 3), (4, 4), (4, 5), (3, 6), (0, 6)]],
    "C": [[(4, 1), (3, 0), (1, 0), (0, 1), (0, 5), (1, 6), (3, 6), (4, 5)]],
    "D": [[(0, 0), (0, 6), (2.5, 6), (4, 4.5), (4, 1.5), (2.5, 0), (0, 0)]],
    "E": [[(4, 0), (0, 0), (0, 6), (4, 6)], [(0, 3), (3, 3)]],
    "F": [[(4, 0), (0, 0), (0, 6)], [(0, 3), (3, 3)]],
    "G": [[(4, 1), (3, 0), (1, 0), (0, 1), (0, 5), (1, 6), (3, 6), (4, 5), (4, 3), (2, 3)]],
    "H": [[(0, 0), (0, 6)], [(4, 0), (4, 6)], [(0, 3), (4, 3)]],
    "I": [[(1, 0), (3, 0)], [(2, 0), (2, 6)], [(1, 6), (3, 6)]],
    "J": [[(1, 0), (4, 0)], [(3, 0), (3, 5), (2, 6), (1, 6), (0, 5)]],
    "K": [[(0, 0), (0, 6)], [(4, 0), (0, 3.5)], [(1.2, 2.5), (4, 6)]],
    "L": [[(0, 0), (0, 6), (4, 6)]],
    "M": [[(0, 6), (0, 0), (2, 3), (4, 0), (4, 6)]],
    "N": [[(0, 6), (0, 0), (4, 6), (4, 0)]],
    "O": [[(1, 0), (3, 0), (4, 1), (4, 5), (3, 6), (1, 6), (0, 5), (0, 1), (1, 0)]],
    "P": [[(0, 6), (0, 0), (3, 0), (4, 1), (4, 2.5), (3, 3.5), (0, 3.5)]],
    "Q": [[(1, 0), (3, 0), (4, 1), (4, 5), (3, 6), (1, 6), (0, 5), (0, 1), (1, 0)], [(2.5, 4), (4, 6)]],
    "R": [[(0, 6), (0, 0), (3, 0), (4, 1), (4, 2.5), (3, 3.5), (0, 3.5)], [(2, 3.5), (4, 6)]],
    "S": [[(4, 1), (3, 0), (1, 0), (0, 1), (0, 2), (1, 3), (3, 3), (4, 4), (4, 5), (3, 6), (1, 6), (0, 5)]],
    "T": [[(0, 0), (4, 0)], [(2, 0), (2, 6)]],
    "U": [[(0, 0), (0, 5), (1, 6), (3, 6), (4, 5), (4, 0)]],
    "V": [[(0, 0), (2, 6), (4, 0)]],
    "W": [[(0, 0), (0.8, 6), (2, 3), (3.2, 6), (4, 0)]],
    "X": [[(0, 0), (4, 6)], [(4, 0), (0, 6)]],
    "Y": [[(0, 0), (2, 3), (4, 0)], [(2, 3), (2, 6)]],
    "Z": [[(0, 0), (4, 0), (0, 6), (4, 6)]],
    "a": [[(0.8, 2.6), (1.5, 2.0), (3.0, 2.0), (3.8, 2.8), (3.8, 6.0)], [(3.8, 4.0), (1.0, 4.0), (0.3, 4.6), (0.3, 5.4), (1.0, 6.0), (3.0, 6.0), (3.8, 5.2)]],
    "b": [[(0.4, 0), (0.4, 6)], [(0.4, 2.8), (1.2, 2.0), (2.8, 2.0), (3.7, 2.9), (3.7, 5.1), (2.8, 6), (1.2, 6), (0.4, 5.2)]],
    "c": [[(3.7, 2.8), (2.9, 2.0), (1.2, 2.0), (0.4, 2.9), (0.4, 5.1), (1.2, 6), (2.9, 6), (3.7, 5.2)]],
    "d": [[(3.7, 0), (3.7, 6)], [(3.7, 2.8), (2.9, 2.0), (1.2, 2.0), (0.4, 2.9), (0.4, 5.1), (1.2, 6), (2.9, 6), (3.7, 5.2)]],
    "e": [[(0.4, 4.0), (3.7, 4.0), (3.7, 2.8), (2.9, 2.0), (1.2, 2.0), (0.4, 2.9), (0.4, 5.1), (1.2, 6), (3.0, 6), (3.7, 5.3)]],
    "f": [[(3.2, 0.5), (2.5, 0), (1.6, 0), (1.2, 0.8), (1.2, 6)], [(0.4, 2.5), (3.0, 2.5)]],
    "g": [[(3.7, 2.8), (2.9, 2.0), (1.2, 2.0), (0.4, 2.9), (0.4, 4.8), (1.2, 5.6), (2.9, 5.6), (3.7, 4.8)], [(3.7, 2.0), (3.7, 6.0), (2.9, 6.8), (1.1, 6.8), (0.5, 6.2)]],
    "h": [[(0.4, 0), (0.4, 6)], [(0.4, 3.0), (1.4, 2.0), (2.9, 2.0), (3.7, 2.9), (3.7, 6)]],
    "i": [[(2.0, 2.2), (2.0, 6)], [(1.2, 6), (2.8, 6)], [(2.0, 0.6), (2.0, 1.1)]],
    "j": [[(2.5, 2.2), (2.5, 6.0), (1.8, 6.8), (1.0, 6.8), (0.5, 6.3)], [(2.5, 0.6), (2.5, 1.1)]],
    "k": [[(0.5, 0), (0.5, 6)], [(3.5, 2.0), (0.5, 4.3)], [(1.6, 3.5), (3.6, 6)]],
    "l": [[(1.6, 0), (2.0, 0), (2.0, 5.5), (2.5, 6), (3.0, 6)]],
    "m": [[(0.2, 6), (0.2, 2.0)], [(0.2, 2.8), (0.9, 2.0), (1.6, 2.0), (2.0, 2.7), (2.0, 6)], [(2.0, 2.8), (2.7, 2.0), (3.4, 2.0), (3.9, 2.8), (3.9, 6)]],
    "n": [[(0.4, 6), (0.4, 2.0)], [(0.4, 3.0), (1.4, 2.0), (2.9, 2.0), (3.7, 2.9), (3.7, 6)]],
    "o": [[(1.2, 2.0), (2.9, 2.0), (3.7, 2.9), (3.7, 5.1), (2.9, 6), (1.2, 6), (0.4, 5.1), (0.4, 2.9), (1.2, 2.0)]],
    "p": [[(0.4, 2.0), (0.4, 6.8)], [(0.4, 2.8), (1.2, 2.0), (2.9, 2.0), (3.7, 2.9), (3.7, 4.9), (2.9, 5.8), (1.2, 5.8), (0.4, 5.0)]],
    "q": [[(3.7, 2.0), (3.7, 6.8)], [(3.7, 2.8), (2.9, 2.0), (1.2, 2.0), (0.4, 2.9), (0.4, 4.9), (1.2, 5.8), (2.9, 5.8), (3.7, 5.0)]],
    "r": [[(0.6, 6), (0.6, 2.0)], [(0.6, 3.3), (1.6, 2.0), (2.9, 2.0), (3.6, 2.6)]],
    "s": [[(3.6, 2.7), (2.8, 2.0), (1.2, 2.0), (0.4, 2.7), (0.4, 3.3), (1.2, 4.0), (2.8, 4.0), (3.6, 4.7), (3.6, 5.3), (2.8, 6.0), (1.2, 6.0), (0.4, 5.3)]],
    "t": [[(1.8, 0.3), (1.8, 5.2), (2.5, 6.0), (3.3, 6.0)], [(0.7, 2.2), (3.1, 2.2)]],
    "u": [[(0.4, 2.0), (0.4, 5.1), (1.2, 6.0), (2.7, 6.0), (3.6, 5.1)], [(3.6, 2.0), (3.6, 6.0)]],
    "v": [[(0.4, 2.0), (2.0, 6.0), (3.6, 2.0)]],
    "w": [[(0.2, 2.0), (0.9, 6.0), (2.0, 3.3), (3.1, 6.0), (3.8, 2.0)]],
    "x": [[(0.5, 2.0), (3.5, 6.0)], [(3.5, 2.0), (0.5, 6.0)]],
    "y": [[(0.4, 2.0), (2.0, 5.6)], [(3.6, 2.0), (1.5, 6.8), (0.8, 6.8)]],
    "z": [[(0.5, 2.0), (3.5, 2.0), (0.5, 6.0), (3.5, 6.0)]],
    "0": [[(1, 0), (3, 0), (4, 1), (4, 5), (3, 6), (1, 6), (0, 5), (0, 1), (1, 0)], [(0.6, 5), (3.4, 1)]],
    "1": [[(1, 1.5), (2, 0), (2, 6)], [(1, 6), (3, 6)]],
    "2": [[(0, 1.5), (1, 0), (3, 0), (4, 1.5), (4, 2.5), (0, 6), (4, 6)]],
    "3": [[(0, 1), (1, 0), (3, 0), (4, 1), (4, 2), (3, 3), (1.5, 3)], [(3, 3), (4, 4), (4, 5), (3, 6), (1, 6), (0, 5)]],
    "4": [[(3, 6), (3, 0), (0, 4), (4, 4)]],
    "5": [[(4, 0), (0, 0), (0, 2.5), (3, 2.5), (4, 3.5), (4, 5), (3, 6), (1, 6), (0, 5)]],
    "6": [[(3.5, 0.5), (2.5, 0), (1, 0), (0, 1.5), (0, 5), (1, 6), (3, 6), (4, 5), (4, 3.5), (3, 2.5), (0, 2.5)]],
    "7": [[(0, 0), (4, 0), (1.5, 6)]],
    "8": [[(1, 3), (0, 2), (0, 1), (1, 0), (3, 0), (4, 1), (4, 2), (3, 3), (1, 3), (0, 4), (0, 5), (1, 6), (3, 6), (4, 5), (4, 4), (3, 3)]],
    "9": [[(4, 3.5), (1, 3.5), (0, 2.5), (0, 1), (1, 0), (3, 0), (4, 1), (4, 4.5), (3, 6), (1, 6)]],
    ".": [[(1.8, 5.5), (2.2, 5.5), (2.2, 6.0), (1.8, 6.0), (1.8, 5.5)]],
    "-": [[(0.5, 3), (3.5, 3)]],
    "_": [[(0, 6), (4, 6)]],
    "/": [[(0.5, 6), (3.5, 0)]],
    "|": [[(2, 0), (2, 6)]],
    "+": [[(0.5, 3), (3.5, 3)], [(2, 1.5), (2, 4.5)]],
    "=": [[(0.5, 2.2), (3.5, 2.2)], [(0.5, 3.8), (3.5, 3.8)]],
    ":": [[(1.8, 2.0), (2.2, 2.0), (2.2, 2.5), (1.8, 2.5), (1.8, 2.0)], [(1.8, 4.7), (2.2, 4.7), (2.2, 5.2), (1.8, 5.2), (1.8, 4.7)]],
    ",": [[(2.1, 5.2), (2.1, 5.8), (1.5, 6.6)]],
    "(": [[(2.7, 0), (1.6, 1.3), (1.3, 3.0), (1.6, 4.7), (2.7, 6.0)]],
    ")": [[(1.3, 0), (2.4, 1.3), (2.7, 3.0), (2.4, 4.7), (1.3, 6.0)]],
    " ": [],
}


def mm_to_g(val_mm: float) -> int:
    return int(round(val_mm * 1_000_000))


def y_flip(y_kicad: float) -> float:
    return BOARD_H - y_kicad


class GerberWriter:
    def __init__(self, title: str, file_func: str):
        self.title = title
        self.file_func = file_func
        self.apertures: Dict[Tuple, int] = {}
        self.next_d = 10
        self.body: List[str] = []

    def ap_circle(self, dia: float) -> int:
        key = ("C", round(dia, 4))
        if key not in self.apertures:
            self.apertures[key] = self.next_d
            self.next_d += 1
        return self.apertures[key]

    def ap_rect(self, sx: float, sy: float) -> int:
        key = ("R", round(sx, 4), round(sy, 4))
        if key not in self.apertures:
            self.apertures[key] = self.next_d
            self.next_d += 1
        return self.apertures[key]

    def ap_oval(self, sx: float, sy: float) -> int:
        key = ("O", round(sx, 4), round(sy, 4))
        if key not in self.apertures:
            self.apertures[key] = self.next_d
            self.next_d += 1
        return self.apertures[key]

    def set_polarity(self, dark: bool):
        self.body.append("%LPD*%" if dark else "%LPC*%")

    def flash(self, dcode: int, x: float, y: float):
        self.body.append(f"D{dcode}*")
        self.body.append(f"X{mm_to_g(x)}Y{mm_to_g(y)}D03*")

    def line(self, dcode: int, x1: float, y1: float, x2: float, y2: float):
        self.body.append(f"D{dcode}*")
        self.body.append(f"X{mm_to_g(x1)}Y{mm_to_g(y1)}D02*")
        self.body.append(f"X{mm_to_g(x2)}Y{mm_to_g(y2)}D01*")

    def region(self, pts: List[Tuple[float, float]]):
        self.body.append("G36*")
        x0, y0 = pts[0]
        self.body.append(f"X{mm_to_g(x0)}Y{mm_to_g(y0)}D02*")
        for x, y in pts[1:] + [pts[0]]:
            self.body.append(f"X{mm_to_g(x)}Y{mm_to_g(y)}D01*")
        self.body.append("G37*")

    def write(self, path: Path):
        hdr = [
            f"G04 Zwire Dual-XIAO C3+C6 Carrier v2.1 - {self.title}*",
            f"%TF.FileFunction,{self.file_func}*%",
            "%TF.GenerationSoftware,ZwireXiao2xC3Gen,2.1*%",
            "%FSLAX46Y46*%",
            "%MOMM*%",
            "%LPD*%",
        ]
        for key, d in sorted(self.apertures.items(), key=lambda kv: kv[1]):
            if key[0] == "C":
                hdr.append(f"%ADD{d}C,{key[1]:.4f}*%")
            elif key[0] == "R":
                hdr.append(f"%ADD{d}R,{key[1]:.4f}X{key[2]:.4f}*%")
            elif key[0] == "O":
                hdr.append(f"%ADD{d}O,{key[1]:.4f}X{key[2]:.4f}*%")
        hdr.append("G01*")
        path.write_text("\n".join(hdr + self.body + ["M02*"]) + "\n")


def draw_stroke_text(gw: GerberWriter, text: str, cx_kicad: float, cy_kicad: float,
                     char_h: float = 0.65, stroke_w: float = 0.12, mirror_x: bool = False):
    scale = char_h / 6.0
    char_w, step = 4.0 * scale, 5.4 * scale
    total_w = max(0.0, (len(text) - 1) * step + char_w)
    d = gw.ap_circle(stroke_w)
    for idx, ch in enumerate(text):
        if ch not in STROKE_FONT:
            raise KeyError(f"Missing STROKE_FONT glyph for {ch!r} in {text!r}")
        x_base = -0.5 * total_w + idx * step
        for poly in STROKE_FONT[ch]:
            for k in range(len(poly) - 1):
                lx1 = x_base + poly[k][0] * scale
                ly1 = (poly[k][1] - 3.0) * scale
                lx2 = x_base + poly[k + 1][0] * scale
                ly2 = (poly[k + 1][1] - 3.0) * scale
                if mirror_x:
                    lx1, lx2 = -lx1, -lx2
                bx1 = max(0.15, min(BOARD_W - 0.15, cx_kicad + lx1))
                bx2 = max(0.15, min(BOARD_W - 0.15, cx_kicad + lx2))
                gy1 = max(0.15, min(BOARD_H - 0.15, y_flip(cy_kicad + ly1)))
                gy2 = max(0.15, min(BOARD_H - 0.15, y_flip(cy_kicad + ly2)))
                gw.line(d, bx1, gy1, bx2, gy2)


def rounded_rect_pts(w: float, h: float, r: float, segs: int = 8) -> List[Tuple[float, float]]:
    pts = []
    for cx, cy, a0, a1 in [
        (r, r, math.pi, 1.5 * math.pi),
        (w - r, r, 1.5 * math.pi, 2.0 * math.pi),
        (w - r, h - r, 0.0, 0.5 * math.pi),
        (r, h - r, 0.5 * math.pi, math.pi),
    ]:
        for i in range(segs + 1):
            a = a0 + (a1 - a0) * i / segs
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def export_boms_cpl(comps):
    MFG_DIR.mkdir(parents=True, exist_ok=True)
    groups = defaultdict(list)
    meta = {}
    for c in comps:
        if not c.in_bom:
            continue
        key = (c.value, c.footprint, c.lcsc, c.seeed_sku)
        groups[key].append(c.ref)
        meta[key] = (c.mfr_pn, c.jlcpcb_tier, c.description)

    # 1. JLCPCB BOM (all SMD passives are Basic parts!)
    bom_jlc = MFG_DIR / "bom_jlcpcb.csv"
    with bom_jlc.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #", "Quantity", "JLCPCB Tier", "Description"])
        for (val, fp, lcsc, _), refs in sorted(groups.items(), key=lambda kv: kv[1][0]):
            _, tier, desc = meta[(val, fp, lcsc, _)]
            note = " (DIY reflow / consigned / Seeed Fusion OPL)" if tier == "DIY/OPL" and not lcsc else ""
            w.writerow([val, ", ".join(refs), fp.split(":")[-1], lcsc or "CONSIGNED/DIY", len(refs), tier, desc + note])

    # 2. Seeed Fusion BOM (uses verified Seeed OPL SKUs for XIAO modules)
    bom_seeed = MFG_DIR / "bom_seeed_fusion.csv"
    with bom_seeed.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "MPN / Value", "Package", "Quantity", "Seeed SKU / LCSC", "Notes"])
        for (val, fp, lcsc, sku), refs in sorted(groups.items(), key=lambda kv: kv[1][0]):
            mpn, _, desc = meta[(val, fp, lcsc, sku)]
            part_id = f"Seeed:{sku}" if sku else (f"LCSC:{lcsc}" if lcsc else "Standard")
            w.writerow([", ".join(refs), mpn, fp.split(":")[-1], len(refs), part_id, desc])

    # 3. Universal Pick-and-Place CPL
    cpl_path = MFG_DIR / "cpl.csv"
    with cpl_path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for c in comps:
            if not c.in_pos:
                continue
            cx, cy = kicad_transform(c.x, c.y, c.rot, c.cpl_dx, c.cpl_dy, c.side)
            rot = (c.rot + c.cpl_rot_offset) % 360.0
            w.writerow([c.ref, f"{cx:.4f}mm", f"{y_flip(cy):.4f}mm", "Top" if c.side == "top" else "Bottom", f"{rot:.1f}"])

    print(f"Wrote {bom_jlc}, {bom_seeed}, {cpl_path}")


def export_gerbers_and_drills():
    GERBER_DIR.mkdir(parents=True, exist_ok=True)
    geom = json.loads((OUT_DIR / "scripts/board_geom.json").read_text())
    comps = build_components()
    fp_lib = get_footprint_library()
    pads, tracks, vias = geom["pads"], geom["tracks"], geom["vias"]

    def flash_pad(gw: GerberWriter, p: dict, expand: float = 0.0):
        x, y = p["x"], y_flip(p["y"])
        sx, sy = p["sx"] + 2 * expand, p["sy"] + 2 * expand
        if p["shape"] == "circle":
            d = gw.ap_circle(sx)
        elif p["shape"] == "oval":
            d = gw.ap_oval(sx, sy)
        else:
            d = gw.ap_rect(sx, sy)
        gw.flash(d, x, y)

    # 1. F.Cu (Top Copper)
    g_fcu = GerberWriter("Top Copper (F.Cu)", "Copper,L1,Top")
    for p in pads:
        if p["ptype"] != "np_thru_hole" and ("F.Cu" in p["layers"] or "*.Cu" in p["layers"]):
            flash_pad(g_fcu, p)
    for t in tracks:
        if t["layer"] == "F.Cu":
            g_fcu.line(g_fcu.ap_circle(t["w"]), t["x1"], y_flip(t["y1"]), t["x2"], y_flip(t["y2"]))
    for v in vias:
        g_fcu.flash(g_fcu.ap_circle(v["size"]), v["x"], y_flip(v["y"]))
    g_fcu.write(GERBER_DIR / "zwire_xiao_2x_c3-F_Cu.gtl")

    # 2. B.Cu (Bottom Copper — REAL carved solid GND pour + tracks + pads + vias!)
    g_bcu = GerberWriter("Bottom Copper (B.Cu - Carved GND Pour + Signals)", "Copper,L2,Bot")
    g_bcu.set_polarity(True)
    # Inset 0.45 mm from board edge
    pour_pts = [(x + 0.45 if x < BOARD_W / 2 else x - 0.45, y + 0.45 if y < BOARD_H / 2 else y - 0.45)
                for x, y in rounded_rect_pts(BOARD_W, BOARD_H, CORNER_R, segs=6)]
    g_bcu.region([(x, y_flip(y)) for x, y in pour_pts])

    # Clear anti-pads & isolation channels for every non-GND track, via, pad, and NPTH
    g_bcu.set_polarity(False)
    for t in tracks:
        if t["layer"] == "B.Cu" and t["net"] != "GND":
            g_bcu.line(g_bcu.ap_circle(t["w"] + 2.0 * ZONE_CLR), t["x1"], y_flip(t["y1"]), t["x2"], y_flip(t["y2"]))
    for v in vias:
        if v["net"] != "GND":
            g_bcu.flash(g_bcu.ap_circle(v["size"] + 2.0 * ZONE_CLR), v["x"], y_flip(v["y"]))
    for p in pads:
        if p["ptype"] == "np_thru_hole":
            g_bcu.flash(g_bcu.ap_circle(max(p["drill_x"], p["sx"]) + 0.80), p["x"], y_flip(p["y"]))
        elif p["net"] != "GND" and ("B.Cu" in p["layers"] or "*.Cu" in p["layers"]):
            flash_pad(g_bcu, p, expand=ZONE_CLR)

    # Restore dark polarity & draw all B.Cu copper features
    g_bcu.set_polarity(True)
    for p in pads:
        if p["ptype"] != "np_thru_hole" and ("B.Cu" in p["layers"] or "*.Cu" in p["layers"]):
            flash_pad(g_bcu, p)
    for t in tracks:
        if t["layer"] == "B.Cu":
            g_bcu.line(g_bcu.ap_circle(t["w"]), t["x1"], y_flip(t["y1"]), t["x2"], y_flip(t["y2"]))
    for v in vias:
        g_bcu.flash(g_bcu.ap_circle(v["size"]), v["x"], y_flip(v["y"]))
    g_bcu.write(GERBER_DIR / "zwire_xiao_2x_c3-B_Cu.gbl")

    # 3. Solder Mask (vias tented!)
    g_fmask = GerberWriter("Top Solder Mask (F.Mask)", "Soldermask,Top")
    g_bmask = GerberWriter("Bottom Solder Mask (B.Mask)", "Soldermask,Bot")
    for p in pads:
        if "F.Mask" in p["layers"] or "*.Mask" in p["layers"]:
            flash_pad(g_fmask, p, expand=MASK_EXP)
        if "B.Mask" in p["layers"] or "*.Mask" in p["layers"]:
            flash_pad(g_bmask, p, expand=MASK_EXP)
    g_fmask.write(GERBER_DIR / "zwire_xiao_2x_c3-F_Mask.gts")
    g_bmask.write(GERBER_DIR / "zwire_xiao_2x_c3-B_Mask.gbs")

    # 4. Top Solder Paste Stencil (skip non-paste & THT pads)
    g_fpaste = GerberWriter("Top Solder Paste (F.Paste)", "Paste,Top")
    for p in pads:
        if "F.Paste" in p["layers"]:
            flash_pad(g_fpaste, p, expand=-0.02)
    g_fpaste.write(GERBER_DIR / "zwire_xiao_2x_c3-F_Paste.gtp")

    # 5. Silkscreen (F.SilkS & B.SilkS)
    g_fsilk = GerberWriter("Top Silkscreen (F.SilkS)", "Legend,Top")
    g_bsilk = GerberWriter("Bottom Silkscreen (B.SilkS)", "Legend,Bot")
    for c in comps:
        _, flines = fp_lib[c.footprint]
        for ly, lx1, ly1, lx2, ly2, lw in flines:
            if c.side == "bottom":
                ly = ly.replace("F.", "B.")
            if ly not in ("F.SilkS", "B.SilkS"):
                continue
            bx1, by1 = kicad_transform(c.x, c.y, c.rot, lx1, ly1, c.side)
            bx2, by2 = kicad_transform(c.x, c.y, c.rot, lx2, ly2, c.side)
            target = g_fsilk if ly == "F.SilkS" else g_bsilk
            target.line(target.ap_circle(lw), max(0.05, min(BOARD_W - 0.05, bx1)),
                        max(0.05, min(BOARD_H - 0.05, y_flip(by1))),
                        max(0.05, min(BOARD_W - 0.05, bx2)),
                        max(0.05, min(BOARD_H - 0.05, y_flip(by2))))

    for txt, tx, ty, ly, sz, th in SILKSCREEN_TEXTS:
        target = g_fsilk if ly == "F.SilkS" else g_bsilk
        draw_stroke_text(target, txt, tx, ty, sz, th, mirror_x=(ly == "B.SilkS"))

    g_fsilk.write(GERBER_DIR / "zwire_xiao_2x_c3-F_SilkS.gto")
    g_bsilk.write(GERBER_DIR / "zwire_xiao_2x_c3-B_SilkS.gbo")

    # 6. Board Outline
    g_edge = GerberWriter("Board Outline (Edge.Cuts)", "Profile,NP")
    d_edge = g_edge.ap_circle(0.10)
    outline = rounded_rect_pts(BOARD_W, BOARD_H, CORNER_R, segs=12)
    for i in range(len(outline)):
        g_edge.line(d_edge, outline[i][0], outline[i][1], outline[(i + 1) % len(outline)][0], outline[(i + 1) % len(outline)][1])
    g_edge.write(GERBER_DIR / "zwire_xiao_2x_c3-Edge_Cuts.gm1")

    # 7. Excellon Drills
    def write_excellon(path: Path, holes: List[Tuple[float, float, float]]):
        tools: Dict[float, int] = {}
        by_t = defaultdict(list)
        next_t = 1
        for dia, x, y in holes:
            d = round(dia, 3)
            if d not in tools:
                tools[d] = next_t
                next_t += 1
            by_t[tools[d]].append((x, y_flip(y)))
        lines = ["M48", "; Zwire Dual-XIAO C3+C6 Carrier v2.1 Excellon Drill", "FMAT,2", "METRIC,TZ"]
        for d, tid in sorted(tools.items(), key=lambda kv: kv[1]):
            lines.append(f"T{tid}C{d:.3f}")
        lines += ["%", "G90", "G05"]
        for d, tid in sorted(tools.items(), key=lambda kv: kv[1]):
            lines.append(f"T{tid}")
            for x, y in by_t[tid]:
                lines.append(f"X{x:.4f}Y{y:.4f}")
        lines += ["T0", "M30"]
        path.write_text("\n".join(lines) + "\n")

    pth = [(v["drill"], v["x"], v["y"]) for v in vias] + [(p["drill_x"], p["x"], p["y"]) for p in pads if p["ptype"] == "thru_hole"]
    npth = [(p["drill_x"], p["x"], p["y"]) for p in pads if p["ptype"] == "np_thru_hole"]
    write_excellon(GERBER_DIR / "zwire_xiao_2x_c3-PTH.drl", pth)
    write_excellon(GERBER_DIR / "zwire_xiao_2x_c3-NPTH.drl", npth)

    zip_path = MFG_DIR / "zwire_xiao_2x_c3_gerbers.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for fp in sorted(GERBER_DIR.iterdir()):
            zf.write(fp, fp.name)
    print(f"Wrote {zip_path} ({len(list(GERBER_DIR.iterdir()))} Gerber/Drill files)")


if __name__ == "__main__":
    export_boms_cpl(build_components())
    export_gerbers_and_drills()
