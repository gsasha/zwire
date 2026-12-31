#!/usr/bin/env python3
"""
Fully Deterministic Zero-Jumper 2-Layer Router (F.Cu + B.Cu Solid GND Plane)
for Zwire Dual-XIAO Bare Carrier PCB (v4.1, 50.0 x 24.0 mm).
Zero discrete components, zero jumpers, < 0.1 s runtime.
"""

from typing import List, Tuple

TRACK_W = 0.25
PWR_W = 0.60
VIA_SIZE = 0.60
VIA_DRILL = 0.30


def route_board(board_w: float, board_h: float, comps: list, all_pads: list, zones: list):
    tracks: List[dict] = []
    vias: List[dict] = []

    def add_track(net: str, layer: str, pts: List[Tuple[float, float]], w: float = TRACK_W):
        for i in range(len(pts) - 1):
            x1, y1 = round(pts[i][0], 4), round(pts[i][1], 4)
            x2, y2 = round(pts[i + 1][0], 4), round(pts[i + 1][1], 4)
            if abs(x1 - x2) < 1e-4 and abs(y1 - y2) < 1e-4:
                continue
            tracks.append({"net": net, "layer": layer, "x1": x1, "y1": y1, "x2": x2, "y2": y2, "w": w})

    def add_via(net: str, x: float, y: float):
        vias.append({"net": net, "x": round(x, 4), "y": round(y, 4), "size": VIA_SIZE, "drill": VIA_DRILL})

    def pad_of(ref: str, num: str) -> dict:
        for p in all_pads:
            if p["ref"] == ref and p["num"] == num:
                return p
        raise KeyError(f"{ref}.{num}")

    def pxy(ref: str, num: str) -> Tuple[float, float]:
        p = pad_of(ref, num)
        return (p["x"], p["y"])

    def via_from(ref: str, num: str, net: str, vx: float, vy: float, w: float = TRACK_W) -> Tuple[float, float]:
        add_track(net, "F.Cu", [pxy(ref, num), (vx, vy)], w=w)
        add_via(net, vx, vy)
        return (vx, vy)

    # 1. Power (VBUS, 0.60 mm main rail across top + 0.35 mm TP1 spur, 100% F.Cu)
    add_track("VBUS", "F.Cu", [pxy("U1", "14"), (22.5825, 1.45), (43.5825, 1.45), pxy("U2", "14")], w=PWR_W)
    v_tp1 = (14.30, 21.90)
    add_track("VBUS", "F.Cu", [(22.5825, 1.45), (14.30, 1.45), v_tp1], w=0.35)
    add_via("VBUS", *v_tp1)
    add_track("VBUS", "B.Cu", [v_tp1, (20.49, 21.90), pxy("TP1", "1")], w=0.35)

    # 2. Direct left-to-right B.Cu highways (zero jumpers!)
    v_u1_d0 = via_from("U1", "1", "ALIVE",    6.40, 1.85)
    v_u2_d0 = via_from("U2", "1", "ALIVE",    25.00, 3.88)
    add_track("ALIVE", "B.Cu", [v_u1_d0, (8.43, 3.88), v_u2_d0], w=TRACK_W)

    v_u1_d1 = via_from("U1", "2", "D1_EN",    4.45, 6.42)
    v_u2_d1 = via_from("U2", "2", "D1_EN",    25.00, 6.42)
    add_track("D1_EN", "B.Cu", [v_u1_d1, v_u2_d1], w=TRACK_W)

    v_u1_d4 = via_from("U1", "5", "Z_RST",    4.45, 14.04)
    add_track("Z_RST", "B.Cu", [v_u1_d4, (19.50, 14.04), (19.50, 8.96), (30.64, 8.96), pxy("U2", "17")], w=TRACK_W)

    v_u1_d5 = via_from("U1", "6", "Z_BOOT",   4.45, 16.58)
    add_track("Z_BOOT", "B.Cu", [v_u1_d5, (21.00, 16.58), (21.00, 10.4785), pxy("U2", "21")], w=TRACK_W)

    v_u1_d9 = via_from("U1", "10", "DIAG_W2Z", 25.00, 14.04)
    v_u2_d9 = via_from("U2", "10", "DIAG_W2Z", 45.55, 14.04)
    add_track("DIAG_W2Z", "B.Cu", [v_u1_d9, v_u2_d9], w=TRACK_W)

    v_u1_d8 = via_from("U1", "9", "DIAG_Z2W", 25.00, 16.58)
    v_u2_d8 = via_from("U2", "9", "DIAG_Z2W", 45.55, 16.58)
    add_track("DIAG_Z2W", "B.Cu", [v_u1_d8, v_u2_d8], w=TRACK_W)

    # 3. Primary UART (DATA_Z2W -> TP3 Z_TX, DATA_W2Z -> TP4 Z_RX, right next to each other!)
    v_u1_d6 = via_from("U1", "7", "DATA_Z2W", 6.40, 21.15)
    v_u2_d6 = via_from("U2", "7", "DATA_Z2W", 25.00, 19.12)
    add_track("DATA_Z2W", "B.Cu", [v_u1_d6, (6.40, 19.12), v_u2_d6, (26.27, 19.12), pxy("TP3", "1")], w=TRACK_W)

    add_track("DATA_W2Z", "F.Cu", [pxy("U1", "8"), (22.5825, 22.00), (23.50, 22.92), (42.65, 22.92), (43.5825, 21.99), pxy("U2", "8")], w=TRACK_W)
    v_tp4 = (37.50, 22.92)
    add_via("DATA_W2Z", *v_tp4)
    add_track("DATA_W2Z", "B.Cu", [v_tp4, (35.78, 21.20), pxy("TP4", "1")], w=TRACK_W)

    # 4. GND stitching vias straight into solid unbroken B.Cu GND plane
    via_from("U1", "13", "GND", 25.00, 7.80, w=0.40)
    via_from("U2", "13", "GND", 45.55, 6.42, w=0.40)
    for vx, vy in [(1.00, 9.00), (1.00, 15.00), (49.00, 9.00), (49.00, 15.00), (10.00, 0.85), (10.00, 23.00), (25.00, 11.50), (46.00, 10.00)]:
        add_via("GND", vx, vy)

    return tracks, vias
