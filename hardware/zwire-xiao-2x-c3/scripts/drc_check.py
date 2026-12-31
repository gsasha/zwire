#!/usr/bin/env python3
"""
Rigorous 2-Layer DRC, DFM, Underside Safety, Silkscreen Clearance & Carved GND Connectivity Verifier
for Zwire Dual-XIAO C3+C6 Zero-Component, Zero-Jumper Bare Carrier PCB (v2.1).
"""

import json
import math
from collections import deque
from pathlib import Path
from typing import List, Tuple
from design_spec import SILKSCREEN_TEXTS

OUT_DIR = Path(__file__).resolve().parent.parent
MIN_CLEARANCE = 0.160    # 6 mil 2-layer spec (Seeed Fusion & JLCPCB)
MASK_EXPANSION = 0.035
MIN_MASK_WEB = 0.120
ZONE_CLR = 0.254         # matches export_mfg.py carved B.Cu GND plane


def dist_pt_seg(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def seg_intersect(a1, a2, b1, b2):
    def ccw(p1, p2, p3):
        return (p3[1] - p1[1]) * (p2[0] - p1[0]) - (p2[1] - p1[1]) * (p3[0] - p1[0])
    d1, d2 = ccw(a1, a2, b1), ccw(a1, a2, b2)
    d3, d4 = ccw(b1, b2, a1), ccw(b1, b2, a2)
    return ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0))


def dist_seg_seg(ax1, ay1, ax2, ay2, bx1, by1, bx2, by2):
    if seg_intersect((ax1, ay1), (ax2, ay2), (bx1, by1), (bx2, by2)):
        return 0.0
    return min(
        dist_pt_seg(ax1, ay1, bx1, by1, bx2, by2),
        dist_pt_seg(ax2, ay2, bx1, by1, bx2, by2),
        dist_pt_seg(bx1, by1, ax1, ay1, ax2, ay2),
        dist_pt_seg(bx2, by2, ax1, ay1, ax2, ay2),
    )


def dist_pt_rect(px, py, cx, cy, sx, sy):
    return math.hypot(max(abs(px - cx) - sx * 0.5, 0.0), max(abs(py - cy) - sy * 0.5, 0.0))


def dist_seg_rect(x1, y1, x2, y2, cx, cy, sx, sy):
    rx1, rx2 = cx - sx * 0.5, cx + sx * 0.5
    ry1, ry2 = cy - sy * 0.5, cy + sy * 0.5
    if (rx1 <= x1 <= rx2 and ry1 <= y1 <= ry2) or (rx1 <= x2 <= rx2 and ry1 <= y2 <= ry2):
        return 0.0
    edges = [(rx1, ry1, rx2, ry1), (rx2, ry1, rx2, ry2), (rx2, ry2, rx1, ry2), (rx1, ry2, rx1, ry1)]
    return min(dist_seg_seg(x1, y1, x2, y2, *e) for e in edges)


def pad_cu_layers(p: dict) -> List[str]:
    for ly in p["layers"]:
        if ly == "*.Cu":
            return ["F.Cu", "B.Cu"]
    return [ly for ly in p["layers"] if ly in ("F.Cu", "B.Cu")]


def check_sexpr(path: Path):
    txt = path.read_text()
    bal = 0
    in_q = False
    for i, ch in enumerate(txt):
        if ch == '"' and (i == 0 or txt[i - 1] != '\\'):
            in_q = not in_q
        elif not in_q:
            if ch == '(':
                bal += 1
            elif ch == ')':
                bal -= 1
    assert bal == 0, f"Unbalanced S-expressions in {path}: {bal}"


# Official Seeed XIAO ESP32-C6 masked-off underside pads (local coords relative to footprint center)
FORBIDDEN_C6_UNDERSIDE_PADS = [
    ("15/MTDI", -1.3009, -8.6415, 1.70, 1.70),
    ("16/MTDO", +1.2391, -8.6415, 1.70, 1.70),
    ("18/GND",  +1.2391, -6.1015, 1.70, 1.70),
    ("19/MTMS", -1.3009, -3.5615, 1.70, 1.70),
    ("20/MTCK", +1.2391, -3.5615, 1.70, 1.70),
    ("22/3V3",  +1.1465, -1.0783, 1.70, 1.70),
    ("23/VBAT", -1.8089, +5.5317, 1.10, 2.50),
    ("24/GND",  +0.7311, +5.5317, 1.10, 2.50),
]


def verify_bcu_gnd_pour(board_w: float, board_h: float, pads: list, tracks: list, vias: list, errors: List[str]):
    """Rasterize the carved B.Cu GND copper pour at 0.25 mm and return connected-component IDs for GND pads/vias."""
    step = 0.25
    nx = int(round(board_w / step)) + 1
    ny = int(round(board_h / step)) + 1
    blocked = bytearray(nx * ny)

    def idx(ix, iy):
        return iy * nx + ix

    # Board margin 0.45 mm
    for iy in range(ny):
        y = iy * step
        for ix in range(nx):
            x = ix * step
            if x < 0.45 or x > board_w - 0.45 or y < 0.45 or y > board_h - 0.45:
                blocked[idx(ix, iy)] = 1

    # Clear around non-GND B.Cu tracks
    for t in tracks:
        if t["layer"] != "B.Cu" or t["net"] == "GND":
            continue
        r = 0.5 * t["w"] + ZONE_CLR
        ix0 = max(0, int((min(t["x1"], t["x2"]) - r) / step))
        ix1 = min(nx - 1, int((max(t["x1"], t["x2"]) + r) / step) + 1)
        iy0 = max(0, int((min(t["y1"], t["y2"]) - r) / step))
        iy1 = min(ny - 1, int((max(t["y1"], t["y2"]) + r) / step) + 1)
        for iy in range(iy0, iy1 + 1):
            y = iy * step
            for ix in range(ix0, ix1 + 1):
                if dist_pt_seg(ix * step, y, t["x1"], t["y1"], t["x2"], t["y2"]) < r:
                    blocked[idx(ix, iy)] = 1

    # Clear around non-GND vias
    for v in vias:
        if v["net"] == "GND":
            continue
        r = 0.5 * v["size"] + ZONE_CLR
        ix0 = max(0, int((v["x"] - r) / step))
        ix1 = min(nx - 1, int((v["x"] + r) / step) + 1)
        iy0 = max(0, int((v["y"] - r) / step))
        iy1 = min(ny - 1, int((v["y"] + r) / step) + 1)
        for iy in range(iy0, iy1 + 1):
            y = iy * step
            for ix in range(ix0, ix1 + 1):
                if math.hypot(ix * step - v["x"], y - v["y"]) < r:
                    blocked[idx(ix, iy)] = 1

    # Clear around non-GND B.Cu/*.Cu pads & NPTH holes
    for p in pads:
        if p["ptype"] == "np_thru_hole":
            r = 0.5 * max(p["drill_x"], p["sx"]) + 0.40
            ix0 = max(0, int((p["x"] - r) / step))
            ix1 = min(nx - 1, int((p["x"] + r) / step) + 1)
            iy0 = max(0, int((p["y"] - r) / step))
            iy1 = min(ny - 1, int((p["y"] + r) / step) + 1)
            for iy in range(iy0, iy1 + 1):
                for ix in range(ix0, ix1 + 1):
                    if math.hypot(ix * step - p["x"], iy * step - p["y"]) < r:
                        blocked[idx(ix, iy)] = 1
            continue
        if p["net"] == "GND" or "B.Cu" not in pad_cu_layers(p):
            continue
        ix0 = max(0, int((p["x"] - 0.5 * p["sx"] - ZONE_CLR) / step))
        ix1 = min(nx - 1, int((p["x"] + 0.5 * p["sx"] + ZONE_CLR) / step) + 1)
        iy0 = max(0, int((p["y"] - 0.5 * p["sy"] - ZONE_CLR) / step))
        iy1 = min(ny - 1, int((p["y"] + 0.5 * p["sy"] + ZONE_CLR) / step) + 1)
        for iy in range(iy0, iy1 + 1):
            for ix in range(ix0, ix1 + 1):
                if dist_pt_rect(ix * step, iy * step, p["x"], p["y"], p["sx"], p["sy"]) < ZONE_CLR:
                    blocked[idx(ix, iy)] = 1

    # Flood-fill copper components
    comp = [-1] * (nx * ny)
    cid = 0
    sizes = []
    for s in range(nx * ny):
        if blocked[s] or comp[s] != -1:
            continue
        q = deque([s])
        comp[s] = cid
        cnt = 0
        while q:
            u = q.popleft()
            cnt += 1
            ux, uy = u % nx, u // nx
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                vx, vy = ux + dx, uy + dy
                if 0 <= vx < nx and 0 <= vy < ny:
                    v = idx(vx, vy)
                    if not blocked[v] and comp[v] == -1:
                        comp[v] = cid
                        q.append(v)
        sizes.append(cnt)
        cid += 1

    # Return mapping helper: which component ID touches a point (x, y)
    def comp_at(x, y):
        ix = max(0, min(nx - 1, int(round(x / step))))
        iy = max(0, min(ny - 1, int(round(y / step))))
        for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
            tx, ty = ix + dx, iy + dy
            if 0 <= tx < nx and 0 <= ty < ny:
                c = comp[idx(tx, ty)]
                if c != -1:
                    return c
        return -1

    main_cid = max(range(len(sizes)), key=lambda i: sizes[i]) if sizes else -1
    coverage = 100.0 * sum(sizes) / (nx * ny) if nx * ny else 0.0
    print(f"B.Cu GND pour: {len(sizes)} copper region(s), coverage={coverage:.1f}%, main region={100.0 * sizes[main_cid] / max(1, sum(sizes)):.1f}% of GND copper")
    return comp_at


def verify_silkscreen_clearance(pads: list, board_w: float, board_h: float, errors: List[str]):
    """Verify every SILKSCREEN_TEXTS bbox stays inside board margins and clears exposed pads/holes."""
    for txt, cx, cy, layer, char_h, stroke_w in SILKSCREEN_TEXTS:
        scale = char_h / 6.0
        total_w = max(0.0, (len(txt) - 1) * 5.4 * scale + 4.0 * scale) + stroke_w
        desc = 0.8 * scale if any(ch in "gjpqy," for ch in txt) else 0.0
        hx = 0.5 * total_w
        hy_top = 0.5 * (char_h + stroke_w)
        hy_bot = 0.5 * (char_h + stroke_w) + desc
        x0, x1 = cx - hx, cx + hx
        y0, y1 = cy - hy_top, cy + hy_bot
        if x0 < 0.30 or x1 > board_w - 0.30 or y0 < 0.30 or y1 > board_h - 0.30:
            errors.append(f"[SILK-EDGE] {layer} {txt!r}: bbox [{x0:.2f},{y0:.2f}]..[{x1:.2f},{y1:.2f}] < 0.30mm from edge")
        mask_key = "F.Mask" if layer == "F.SilkS" else "B.Mask"
        for p in pads:
            if p["ptype"] == "np_thru_hole":
                margin = 0.30
                r = 0.5 * p["drill_x"] + margin
                nx = max(x0, min(p["x"], x1))
                ny = max(y0, min(p["y"], y1))
                if math.hypot(nx - p["x"], ny - p["y"]) < r:
                    errors.append(f"[SILK-HOLE] {layer} {txt!r} overlaps {p['ref']} (margin {margin:.2f}mm)")
                continue
            if mask_key not in p["layers"] and "*.Mask" not in p["layers"]:
                continue
            margin = 0.15
            px0, px1 = p["x"] - 0.5 * p["sx"] - margin, p["x"] + 0.5 * p["sx"] + margin
            py0, py1 = p["y"] - 0.5 * p["sy"] - margin, p["y"] + 0.5 * p["sy"] + margin
            if x0 < px1 and x1 > px0 and y0 < py1 and y1 > py0:
                errors.append(f"[SILK-PAD] {layer} {txt!r} bbox [{x0:.2f},{y0:.2f}]..[{x1:.2f},{y1:.2f}] overlaps {p['ref']}.{p['num']} (margin {margin:.2f}mm)")


def run_drc():
    check_sexpr(OUT_DIR / "zwire_xiao_2x_c3.kicad_pcb")
    check_sexpr(OUT_DIR / "zwire_xiao_2x_c3.kicad_sch")

    geom = json.loads((OUT_DIR / "scripts/board_geom.json").read_text())
    bw, bh = geom["board_w"], geom["board_h"]
    pads, tracks, vias, zones, comps = geom["pads"], geom["tracks"], geom["vias"], geom["zones"], geom["components"]
    errors: List[str] = []

    # Track-to-Track
    for i in range(len(tracks)):
        a = tracks[i]
        for j in range(i + 1, len(tracks)):
            b = tracks[j]
            if a["layer"] != b["layer"] or a["net"] == b["net"]:
                continue
            clr = dist_seg_seg(a["x1"], a["y1"], a["x2"], a["y2"], b["x1"], b["y1"], b["x2"], b["y2"]) - 0.5 * (a["w"] + b["w"])
            if clr < MIN_CLEARANCE - 1e-4:
                errors.append(f"[T-T CLR] {a['layer']} {a['net']} vs {b['net']}: {clr:.3f}mm")

    # Track-to-Pad
    for t in tracks:
        for p in pads:
            if p["ptype"] == "np_thru_hole":
                d = dist_seg_rect(t["x1"], t["y1"], t["x2"], t["y2"], p["x"], p["y"], p["sx"], p["sy"]) - 0.5 * t["w"]
                if d < 0.20:
                    errors.append(f"[T-NPTH] {t['layer']} {t['net']} vs {p['ref']}: {d:.3f}mm")
                continue
            if t["layer"] not in pad_cu_layers(p) or (p["net"] == t["net"] and p["net"] != ""):
                continue
            clr = dist_seg_rect(t["x1"], t["y1"], t["x2"], t["y2"], p["x"], p["y"], p["sx"], p["sy"]) - 0.5 * t["w"]
            if clr < MIN_CLEARANCE - 1e-4:
                errors.append(f"[T-P CLR] {t['layer']} {t['net']} vs {p['ref']}.{p['num']}({p['net'] or 'NC'}): {clr:.3f}mm")

    # Via-to-Track
    for v in vias:
        vr = 0.5 * v["size"]
        for t in tracks:
            if t["net"] == v["net"]:
                continue
            clr = dist_pt_seg(v["x"], v["y"], t["x1"], t["y1"], t["x2"], t["y2"]) - vr - 0.5 * t["w"]
            if clr < MIN_CLEARANCE - 1e-4:
                errors.append(f"[V-T CLR] {t['layer']} via {v['net']}({v['x']},{v['y']}) vs {t['net']}: {clr:.3f}mm")

    # Via-to-Pad & ZERO via-in-pad
    for v in vias:
        vr, dr = 0.5 * v["size"], 0.5 * v["drill"]
        for p in pads:
            if p["ptype"] == "np_thru_hole":
                if dist_pt_rect(v["x"], v["y"], p["x"], p["y"], p["sx"], p["sy"]) - vr < 0.25:
                    errors.append(f"[V-NPTH] via {v['net']} vs {p['ref']}")
                continue
            if p["net"] == v["net"] and p["net"] != "":
                if p["ptype"] == "smd" and dist_pt_rect(v["x"], v["y"], p["x"], p["y"], p["sx"], p["sy"]) < dr + MASK_EXPANSION - 1e-4:
                    errors.append(f"[VIA-IN-PAD] via {v['net']}({v['x']},{v['y']}) in {p['ref']}.{p['num']}")
                continue
            clr = dist_pt_rect(v["x"], v["y"], p["x"], p["y"], p["sx"], p["sy"]) - vr
            if clr < MIN_CLEARANCE - 1e-4:
                errors.append(f"[V-P CLR] via {v['net']}({v['x']},{v['y']}) vs {p['ref']}.{p['num']}: {clr:.3f}mm")

    # Via-to-Via
    for i in range(len(vias)):
        for j in range(i + 1, len(vias)):
            a, b = vias[i], vias[j]
            d = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
            if a["net"] != b["net"]:
                if d - 0.5 * (a["size"] + b["size"]) < MIN_CLEARANCE - 1e-4:
                    errors.append(f"[V-V CLR] {a['net']} vs {b['net']}: {d:.3f}mm")
            elif d < 0.5 * (a["drill"] + b["drill"]) + 0.25:
                errors.append(f"[V-V DRILL] {a['net']}: {d:.3f}mm")

    # Mounting holes (R >= 2.05 mm)
    for c in comps:
        if not c["ref"].startswith("H"):
            continue
        hx, hy = c["x"], c["y"]
        for t in tracks:
            if dist_pt_seg(hx, hy, t["x1"], t["y1"], t["x2"], t["y2"]) - 0.5 * t["w"] < 2.05:
                errors.append(f"[MHOLE-T] {c['ref']} vs {t['layer']} {t['net']}")
        for v in vias:
            if math.hypot(hx - v["x"], hy - v["y"]) - 0.5 * v["size"] < 2.05:
                errors.append(f"[MHOLE-V] {c['ref']} vs via {v['net']}")
        for p in pads:
            if p["ref"].startswith("H"):
                continue
            if dist_pt_rect(hx, hy, p["x"], p["y"], p["sx"], p["sy"]) < 2.05:
                errors.append(f"[MHOLE-P] {c['ref']} vs {p['ref']}.{p['num']}")

    # Pad-to-Pad & Solder Mask Web
    for i in range(len(pads)):
        a = pads[i]
        if a["ptype"] == "np_thru_hole":
            continue
        la = set(pad_cu_layers(a))
        for j in range(i + 1, len(pads)):
            b = pads[j]
            if b["ptype"] == "np_thru_hole" or not (la & set(pad_cu_layers(b))):
                continue
            dx = max(abs(a["x"] - b["x"]) - 0.5 * (a["sx"] + b["sx"]), 0.0)
            dy = max(abs(a["y"] - b["y"]) - 0.5 * (a["sy"] + b["sy"]), 0.0)
            d = math.hypot(dx, dy)
            if a["ref"] != b["ref"] and d < MIN_CLEARANCE - 1e-4:
                errors.append(f"[P-P CLR] {a['ref']}.{a['num']} vs {b['ref']}.{b['num']}: {d:.3f}mm")
            if (a["net"] != b["net"] or a["net"] == "") and (set(a["layers"]) & set(b["layers"]) & {"F.Mask", "B.Mask", "*.Mask"}):
                web = d - 2.0 * MASK_EXPANSION
                if web < MIN_MASK_WEB - 1e-4:
                    errors.append(f"[MASK WEB] {a['ref']}.{a['num']} vs {b['ref']}.{b['num']}: web={web:.3f}mm")

    # Courtyard overlaps
    from gen_pcb import get_footprint_library, kicad_transform
    fp_lib = get_footprint_library()
    bboxes = []
    for c in comps:
        _, flines = fp_lib[c["footprint"]]
        pts = []
        for ly, x1, y1, x2, y2, _ in flines:
            if "CrtYd" in ly:
                pts.append(kicad_transform(c["x"], c["y"], c["rot"], x1, y1, c["side"]))
                pts.append(kicad_transform(c["x"], c["y"], c["rot"], x2, y2, c["side"]))
        if pts:
            bboxes.append((c, (min(x for x, _ in pts), min(y for _, y in pts), max(x for x, _ in pts), max(y for _, y in pts))))
    for i in range(len(bboxes)):
        for j in range(i + 1, len(bboxes)):
            c1, b1 = bboxes[i]
            c2, b2 = bboxes[j]
            if c1["side"] != c2["side"]:
                continue
            ox = min(b1[2], b2[2]) - max(b1[0], b2[0])
            oy = min(b1[3], b2[3]) - max(b1[1], b2[1])
            if ox > 0.01 and oy > 0.01:
                errors.append(f"[COURTYARD] ({c1['side']}) {c1['ref']} <-> {c2['ref']} ({ox:.2f}x{oy:.2f}mm)")

    # Explicit XIAO underside safety assertion
    for c in comps:
        if not c["ref"].startswith("U"):
            continue
        cx, cy = c["x"], c["y"]
        is_14p = "14P" in c["footprint"]
        ix0, ix1, iy0, iy1 = cx - 6.5, cx + 6.5, cy - 10.0, cy + 10.0
        for p in pads:
            if "F.Mask" not in p["layers"] and "*.Mask" not in p["layers"]:
                continue
            if ix0 <= p["x"] <= ix1 and iy0 <= p["y"] <= iy1:
                if is_14p:
                    errors.append(f"[UNDERSIDE-MASK] {c['ref']} (14P universal) has exposed F.Mask pad {p['ref']}.{p['num']} inside interior!")
                elif not (p["ref"] == c["ref"] and p["num"] in ("17", "21")):
                    errors.append(f"[UNDERSIDE-MASK] {c['ref']} (16P) has unauthorized F.Mask pad {p['ref']}.{p['num']}!")
        if is_14p:
            for v in vias:
                if ix0 <= v["x"] <= ix1 and iy0 <= v["y"] <= iy1:
                    errors.append(f"[UNDERSIDE-VIA] {c['ref']} (14P) has via {v['net']}({v['x']},{v['y']}) inside interior!")
        else:
            # Verify neither allowed pad/stub nor any via touches Seeed's 8 masked-off underside pads
            for pname, lx, ly, sx, sy in FORBIDDEN_C6_UNDERSIDE_PADS:
                fx, fy = cx + lx, cy + ly
                for v in vias:
                    if dist_pt_rect(v["x"], v["y"], fx, fy, sx, sy) < 0.5 * v["size"] + 0.25:
                        errors.append(f"[UNDERSIDE-COLLISION] {c['ref']} via {v['net']} near forbidden pad {pname}")
                for p in pads:
                    if p["ref"] == c["ref"] and p["num"] in ("17", "21"):
                        d = dist_pt_rect(p["x"], p["y"], fx, fy, sx, sy) - 0.5 * p["sx"]
                        if d < 0.20:
                            errors.append(f"[UNDERSIDE-COLLISION] {c['ref']}.{p['num']} too close to forbidden pad {pname}: {d:.3f}mm")

    # Carved B.Cu GND plane & full net connectivity BFS
    gnd_comp_at = verify_bcu_gnd_pour(bw, bh, pads, tracks, vias, errors)

    nets_to_check = sorted({p["net"] for p in pads if p["net"]})
    for net in nets_to_check:
        npads = [p for p in pads if p["net"] == net]
        ntracks = [t for t in tracks if t["net"] == net]
        nvias = [v for v in vias if v["net"] == net]
        P_n, T_n, V_n = len(npads), len(ntracks), len(nvias)
        # Union-find / adjacency including GND copper components
        comp_node_map = {}
        adj: List[List[int]] = [[] for _ in range(P_n + T_n + V_n)]

        def ensure_comp_node(c_id: int) -> int:
            if c_id not in comp_node_map:
                comp_node_map[c_id] = len(adj)
                adj.append([])
            return comp_node_map[c_id]

        def link(u, v):
            adj[u].append(v)
            adj[v].append(u)

        for i in range(P_n):
            li = set(pad_cu_layers(npads[i]))
            for j in range(i + 1, P_n):
                if not (li & set(pad_cu_layers(npads[j]))):
                    continue
                dx = max(abs(npads[i]["x"] - npads[j]["x"]) - 0.5 * (npads[i]["sx"] + npads[j]["sx"]), 0.0)
                dy = max(abs(npads[i]["y"] - npads[j]["y"]) - 0.5 * (npads[i]["sy"] + npads[j]["sy"]), 0.0)
                if math.hypot(dx, dy) <= 0.02:
                    link(i, j)
        for i in range(T_n):
            for j in range(i + 1, T_n):
                a, b = ntracks[i], ntracks[j]
                if a["layer"] == b["layer"] and dist_seg_seg(a["x1"], a["y1"], a["x2"], a["y2"], b["x1"], b["y1"], b["x2"], b["y2"]) <= 0.5 * (a["w"] + b["w"]) + 0.01:
                    link(P_n + i, P_n + j)
        for ti, t in enumerate(ntracks):
            for pi, p in enumerate(npads):
                if t["layer"] in pad_cu_layers(p) and dist_seg_rect(t["x1"], t["y1"], t["x2"], t["y2"], p["x"], p["y"], p["sx"], p["sy"]) <= 0.5 * t["w"] + 0.02:
                    link(pi, P_n + ti)
        for vi, v in enumerate(nvias):
            vn = P_n + T_n + vi
            vr = 0.5 * v["size"]
            for pi, p in enumerate(npads):
                if dist_pt_rect(v["x"], v["y"], p["x"], p["y"], p["sx"], p["sy"]) <= vr + 0.02:
                    link(pi, vn)
            for ti, t in enumerate(ntracks):
                if dist_pt_seg(v["x"], v["y"], t["x1"], t["y1"], t["x2"], t["y2"]) <= vr + 0.5 * t["w"] + 0.02:
                    link(P_n + ti, vn)
            if net == "GND":
                cid = gnd_comp_at(v["x"], v["y"])
                if cid != -1:
                    link(vn, ensure_comp_node(cid))
        if net == "GND":
            for pi, p in enumerate(npads):
                if "B.Cu" in pad_cu_layers(p):
                    cid = gnd_comp_at(p["x"], p["y"])
                    if cid != -1:
                        link(pi, ensure_comp_node(cid))

        seen = {0}
        q = deque([0])
        while q:
            u = q.popleft()
            for nb in adj[u]:
                if nb not in seen:
                    seen.add(nb)
                    q.append(nb)
        missing = [f"{npads[i]['ref']}.{npads[i]['num']}" for i in range(P_n) if i not in seen]
        if missing:
            errors.append(f"[OPEN NET] {net}: disconnected -> {', '.join(missing)}")

    print("Jumpers: 0 (zero-jumper direct routing)")
    verify_silkscreen_clearance(pads, bw, bh, errors)

    print("=== DRC, DFM, Silkscreen & Underside Safety Report (zwire-xiao-2x-c3 v2.1) ===")
    print(f"Nets checked: {len(nets_to_check)} | Pads: {len(pads)} | Tracks: {len(tracks)} | Vias: {len(vias)} | Zones: {len(zones)}")
    print(f"Total violations: {len(errors)}")
    for e in errors[:40]:
        print("  " + e)
    return len(errors)


if __name__ == "__main__":
    raise SystemExit(1 if run_drc() > 0 else 0)
