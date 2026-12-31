#!/usr/bin/env python3
"""
Render high-resolution inspection PNGs for Zwire Dual-XIAO Zero-Jumper Bare Carrier PCB (v4.1).
"""

import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from design_spec import BOARD_W, BOARD_H, CORNER_R, SILKSCREEN_TEXTS, build_components
from gen_pcb import get_footprint_library, kicad_transform

OUT_DIR = Path(__file__).resolve().parent.parent
RENDER_DIR = OUT_DIR / "renders"

PPM = 30
MARGIN = 6.0


def get_font(size: int):
    for p in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    ):
        if Path(p).is_file():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def render_all():
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    geom = json.loads((OUT_DIR / "scripts/board_geom.json").read_text())
    comps = build_components()
    fp_lib = get_footprint_library()
    pads, tracks, vias = geom["pads"], geom["tracks"], geom["vias"]

    img_w = int((BOARD_W + 2 * MARGIN) * PPM)
    img_h = int((BOARD_H + 2 * MARGIN + 4.5) * PPM)

    def px(x_mm: float, flip_x: bool = False) -> float:
        return (((BOARD_W - x_mm) if flip_x else x_mm) + MARGIN) * PPM

    def py(y_mm: float) -> float:
        return (y_mm + MARGIN + 2.5) * PPM

    def draw_bg(d, fill_col, border_col, title: str):
        x0, y0, x1, y1 = px(0), py(0), px(BOARD_W), py(BOARD_H)
        d.rounded_rectangle([x0, y0, x1, y1], radius=CORNER_R * PPM, fill=fill_col, outline=border_col, width=3)
        d.text((x0, y0 - 2.3 * PPM), title, fill=(235, 240, 245), font=get_font(22))
        d.text((x0 + 6, y1 + 10), f"{BOARD_W:.1f} x {BOARD_H:.1f} mm | 2L FR-4 | ZERO DISCRETE PARTS | W(C6/S3) + Z(C6) | Zero Jumpers | Soldering-Iron Only",
               fill=(185, 200, 210), font=get_font(15))

    f_sm = get_font(12)

    # TOP VIEW
    im = Image.new("RGB", (img_w, img_h), (24, 28, 34))
    d = ImageDraw.Draw(im)
    draw_bg(d, (17, 74, 42), (220, 200, 90), "ZWIRE-XIAO-2X v4.1 — TOP VIEW (Zero-Part, Zero-Jumper Bare PCB)")

    for t in tracks:
        if t["layer"] == "B.Cu":
            d.line([px(t["x1"]), py(t["y1"]), px(t["x2"]), py(t["y2"])], fill=(22, 56, 62), width=max(2, int(t["w"] * PPM)))
    for t in tracks:
        if t["layer"] == "F.Cu":
            col = (235, 110, 75) if t["net"].startswith("VBUS") else ((230, 210, 100) if t["net"] == "GND" else (72, 185, 110))
            d.line([px(t["x1"]), py(t["y1"]), px(t["x2"]), py(t["y2"])], fill=col, width=max(2, int(t["w"] * PPM)))

    for v in vias:
        cx, cy = px(v["x"]), py(v["y"])
        vr, dr = 0.5 * v["size"] * PPM, 0.5 * v["drill"] * PPM
        d.ellipse([cx - vr, cy - vr, cx + vr, cy + vr], fill=(185, 165, 90), outline=(110, 95, 45))
        d.ellipse([cx - dr, cy - dr, cx + dr, cy + dr], fill=(20, 24, 28))

    for p in pads:
        if p["ptype"] == "np_thru_hole":
            cx, cy = px(p["x"]), py(p["y"])
            r = 0.5 * p["drill_x"] * PPM
            rk = 2.0 * PPM
            d.ellipse([cx - rk, cy - rk, cx + rk, cy + rk], outline=(185, 185, 185), width=1)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(24, 28, 34), outline=(220, 220, 220), width=2)
            continue
        if "F.Cu" not in p["layers"] and "*.Cu" not in p["layers"]:
            continue
        cx, cy = px(p["x"]), py(p["y"])
        hx, hy = 0.5 * p["sx"] * PPM, 0.5 * p["sy"] * PPM
        fill_p = (240, 205, 95) if (p["ref"].startswith("U") and p["num"] in ("17", "21")) else (212, 216, 222)
        if p["shape"] == "circle":
            d.ellipse([cx - hx, cy - hy, cx + hx, cy + hy], fill=fill_p, outline=(120, 125, 130), width=2)
        else:
            d.rounded_rectangle([cx - hx, cy - hy, cx + hx, cy + hy], radius=3, fill=fill_p, outline=(120, 125, 130), width=1)
        if p["drill_x"] > 0:
            dr = 0.5 * p["drill_x"] * PPM
            d.ellipse([cx - dr, cy - dr, cx + dr, cy + dr], fill=(24, 28, 34))

    for c in comps:
        if c.side != "top" or c.ref.startswith("H"):
            continue
        _, flines = fp_lib[c.footprint]
        for ly, lx1, ly1, lx2, ly2, _ in flines:
            if ly == "F.SilkS":
                bx1, by1 = kicad_transform(c.x, c.y, c.rot, lx1, ly1, c.side)
                bx2, by2 = kicad_transform(c.x, c.y, c.rot, lx2, ly2, c.side)
                d.line([px(bx1), py(by1), px(bx2), py(by2)], fill=(245, 245, 245), width=2)
        if c.ref in ("U1", "U2"):
            # Outline module body lightly so underside EN/BOOT pads and silkscreen remain visible in render
            d.rectangle([px(c.x - 8.9), py(c.y - 10.5), px(c.x + 8.9), py(c.y + 10.5)], outline=(235, 235, 235), width=2)
            # USB-C overhang box
            d.rounded_rectangle([px(c.x - 4.4), py(c.y - 12.05), px(c.x + 4.4), py(c.y - 10.2)], radius=3, fill=(165, 175, 185), outline=(235, 240, 245), width=2)
            d.text((px(c.x) - 18, py(c.y - 11.7)), "USB", fill=(20, 24, 28), font=f_sm)

    for txt, tx, ty, ly, sz, _ in SILKSCREEN_TEXTS:
        if ly == "F.SilkS":
            f_silk = get_font(max(11, int(round(sz * PPM * 1.25))))
            d.text((px(tx), py(ty)), txt, fill=(252, 252, 245), font=f_silk, anchor="mm")

    top_path = RENDER_DIR / "pcb_top.png"
    im.save(top_path)

    # BOTTOM VIEW (with carved B.Cu GND plane!)
    imb = Image.new("RGB", (img_w, img_h), (24, 28, 34))
    db = ImageDraw.Draw(imb)
    draw_bg(db, (15, 58, 48), (110, 210, 230), "ZWIRE-XIAO-2X v4.1 — BOTTOM VIEW (Aligned 5V/GND/Z_TX/Z_RX + PTH Wells)")

    # Show subtle GND pour inset
    db.rounded_rectangle([px(BOARD_W - 0.45, True), py(0.45), px(0.45, True), py(BOARD_H - 0.45)],
                         radius=CORNER_R * PPM, fill=(26, 86, 70), outline=(95, 195, 165), width=2)

    for t in tracks:
        if t["layer"] == "B.Cu" and t["net"] != "GND":
            db.line([px(t["x1"], True), py(t["y1"]), px(t["x2"], True), py(t["y2"])], fill=(15, 42, 36), width=max(5, int((t["w"] + 0.508) * PPM)))
            col = (245, 125, 80) if t["net"].startswith("VBUS") else (85, 200, 240)
            db.line([px(t["x1"], True), py(t["y1"]), px(t["x2"], True), py(t["y2"])], fill=col, width=max(3, int(t["w"] * PPM)))

    for v in vias:
        cx, cy = px(v["x"], True), py(v["y"])
        vr, dr = 0.5 * v["size"] * PPM, 0.5 * v["drill"] * PPM
        if v["net"] != "GND":
            ar = (0.5 * v["size"] + 0.254) * PPM
            db.ellipse([cx - ar, cy - ar, cx + ar, cy + ar], fill=(15, 42, 36))
        vcol = (180, 235, 125) if v["net"] == "GND" else (210, 185, 95)
        db.ellipse([cx - vr, cy - vr, cx + vr, cy + vr], fill=vcol, outline=(80, 80, 60))
        db.ellipse([cx - dr, cy - dr, cx + dr, cy + dr], fill=(20, 24, 28))

    for p in pads:
        if p["ptype"] == "np_thru_hole":
            cx, cy = px(p["x"], True), py(p["y"])
            r = 0.5 * p["drill_x"] * PPM
            db.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(24, 28, 34), outline=(215, 215, 215), width=2)
            continue
        if "B.Cu" not in p["layers"] and "*.Cu" not in p["layers"]:
            continue
        cx, cy = px(p["x"], True), py(p["y"])
        hx, hy = 0.5 * p["sx"] * PPM, 0.5 * p["sy"] * PPM
        if p["shape"] == "circle":
            db.ellipse([cx - hx, cy - hy, cx + hx, cy + hy], fill=(235, 200, 95), outline=(255, 255, 255), width=2)
        else:
            db.rounded_rectangle([cx - hx, cy - hy, cx + hx, cy + hy], radius=2, fill=(212, 216, 222), outline=(140, 145, 150))
        if p["drill_x"] > 0:
            dr = 0.5 * p["drill_x"] * PPM
            db.ellipse([cx - dr, cy - dr, cx + dr, cy + dr], fill=(24, 28, 34))

    for txt, tx, ty, ly, sz, _ in SILKSCREEN_TEXTS:
        if ly == "B.SilkS":
            f_silk = get_font(max(11, int(round(sz * PPM * 1.25))))
            db.text((px(tx, True), py(ty)), txt, fill=(250, 252, 250), font=f_silk, anchor="mm")

    bot_path = RENDER_DIR / "pcb_bottom.png"
    imb.save(bot_path)
    print(f"Rendered: {top_path}, {bot_path}")


if __name__ == "__main__":
    render_all()
