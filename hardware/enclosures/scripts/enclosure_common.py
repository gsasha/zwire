#!/usr/bin/env python3
"""
Parametric Build123d generator for the DEV-908 (Zwire Zigbee bridge)
3D-printable 2-part snap-fit enclosures.

Coordinate frame (assembled coordinates, right-handed, zero mirroring):
  - KiCad PCB top view (F.Cu facing +Z) maps to centered CAD (x, y) via:
      x = X_kicad - board_w / 2.0      (-X = left / D0..D6, +X = right / 5V..D7)
      y = board_h / 2.0 - Y_kicad      (+Y = USB-C front edge, -Y = antenna rear edge)
  - Z = 0.0 is the exterior bottom of the tray.
  - Tray occupies Z in [0.0, Z_SEAM].
  - Lid occupies Z in [Z_SEAM, LID_TOP_Z] (assembled), or inverted flat on its
    exterior roof at Z = 0.0 when exported with print_oriented=True (100% support-free).

Verified XIAO module geometry:
  - Module PCB: 17.8 mm (X) x 21.0 mm (Y), centered at Y_kicad = 11.5 (y = board_h / 2.0 - 11.5 = +0.5 mm on 24 mm boards).
  - USB-C overhang past carrier edge (+Y): ~0.55 mm (y = board_h / 2.0 + 0.55 mm).
  - U.FL connector (Seeed XIAO ESP32-C6 reference PCB + S3/C3 bottom-left layout):
      x_local = -4.30 mm (pin 1..7 / D0..D6 / -X side of module centerline)
      y_local = -9.01 mm (5.49 mm straight run to PCB rear edge on 24 mm boards).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

from build123d import (
    Align,
    Axis,
    Box,
    BuildLine,
    BuildPart,
    BuildSketch,
    Compound,
    Cylinder,
    Line,
    Locations,
    Mode,
    Plane,
    Polygon,
    Pos,
    Rectangle,
    RectangleRounded,
    Rot,
    SlotOverall,
    Solid,
    extrude,
    fillet,
    make_face,
)

# ---------------------------------------------------------------------------
# Shared parametric shell & FDM tolerances (mm)
# ---------------------------------------------------------------------------
WALL_T = 2.0
FLOOR_T = 1.8
ROOF_T = 1.8
EXT_CHAMFER = 0.8

CLEAR_X = 0.5
CLEAR_Y_REAR = 0.6
CLEAR_Y_FRONT = 1.5  # 0.95 mm air gap ahead of blocked USB-C shells (y=+14.55)

R_OUTER = 3.0
R_INNER = 1.0  # concentric with R_OUTER - WALL_T

# Z stackup (assembled coordinates)
UNDERSIDE_CLEAR = 2.2  # EN/BOOT hand-soldered PTH domes + bottom probe pads
Z_PCB_BOT = FLOOR_T + UNDERSIDE_CLEAR  # 4.0
PCB_T = 1.6
Z_PCB_TOP = Z_PCB_BOT + PCB_T          # 5.6
XIAO_H = 5.0                           # XIAO PCB + shield / USB-C height above carrier
Z_XIAO_TOP = Z_PCB_TOP + XIAO_H        # 10.6
Z_USBC_CENTER = 8.4                    # centerline of XIAO USB-C receptacle
Z_SEAM = 9.0                           # shell split plane
LID_CEIL_Z = 13.2                      # 2.6 mm headroom above XIAO envelope
LID_TOP_Z = LID_CEIL_Z + ROOF_T        # 15.0

# M2 locating standoffs & hold-down bosses
BOSS_OD = 4.0
PIN_OD = 1.90                          # centers in Ø2.20 mm M2 NPTH hole
PIN_HEIGHT = 1.80                      # Z = 4.0 -> 5.8 (0.2 mm above PCB top)
HOLD_BOSS_GAP = 0.15                   # lid boss bottom at Z = 5.75
HOLD_SOCKET_DIA = 2.50                 # clears Ø1.90 locating pin
HOLD_SOCKET_DEPTH = 1.30               # blind socket up to Z = 7.05

# Active USB-C overmold cutout (split across Z_SEAM -> U-notches, support-free)
USBC_CUT_W = 13.0
USBC_CUT_H = 8.0
USBC_CUT_R = 2.5
USBC_CUT_Z_BOT = Z_USBC_CENTER - USBC_CUT_H / 2.0  # 4.4
USBC_CUT_Z_TOP = Z_USBC_CENTER + USBC_CUT_H / 2.0  # 12.4

# U.FL coax exit notches (tray rim only; flat lid edge closes overhead)
UFL_DX_LOCAL = -4.30                   # D0..D6 (-X) side of module centerline
UFL_DY_LOCAL = -9.01                   # toward -Y antenna edge
COAX_NOTCH_W = 2.60                    # fits 1.13 / 1.37 mm coax jacket easily
COAX_NOTCH_DEPTH = 2.60                # Z = 6.4 -> 9.0 (semicircular R1.3 bottom)

# Alignment lip (on lid, pointing down inside tray wall)
LIP_HEIGHT = 1.80                      # Z = 7.2 -> 9.0
LIP_THICK = 1.30                       # >= 1.20 mm FDM min wall (3+ perimeters)
LIP_CLEAR = 0.20                       # radial clearance inside tray inner wall

# Cantilever snap latches (on lid, catching into tray wall windows)
SNAP_BEAM_T = 1.20
SNAP_WALL_GAP = 0.50                   # >= 0.40 mm nozzle width -> no slicer fusion
SNAP_BEAM_Z_BOT = 5.80                 # 0.20 mm clear above PCB top (Z=5.6)
SNAP_BARB_Z_BOT = 6.20
SNAP_BARB_Z_MID = 6.90
SNAP_BARB_Z_TOP = 7.60
SNAP_BARB_PROTRUDE = 0.90              # 0.40 mm engagement past tray inner wall
SNAP_WIN_Z_BOT = 6.05                  # 0.15 mm bottom clearance
SNAP_WIN_Z_TOP = 7.75                  # 0.15 mm top clearance (1.25 mm rim above)
SNAP_WIN_SIDE_CLEAR = 0.40             # lateral clearance per side in catch window

# Roof ventilation / LED-view slots & active USB-C pointer
VENT_SLOT_W = 2.0
VENT_SLOT_L = 9.0
VENT_SLOT_PITCH = 4.0                  # 2.0 mm ribs between 3 slots per module
POINTER_DEPTH = 0.60                   # debossed triangle (leaves 1.20 mm solid roof)

# XIAO physical envelope constants (for fit-check mockup & assertions)
XIAO_W = 17.8
XIAO_L = 21.0
XIAO_USBC_W = 9.0
XIAO_USBC_H = 3.25
XIAO_USBC_OVERHANG_CARRIER = 0.55      # protrudes to y = +14.55


@dataclass(frozen=True)
class ModuleSpec:
    ref: str
    role: str
    x_kicad: float
    y_kicad: float
    active_usbc: bool = False


@dataclass(frozen=True)
class SnapSpec:
    side: str        # "left", "right", "front", "rear"
    pos: float       # y for left/right; x for front/rear
    width: float


@dataclass(frozen=True)
class EnclosureSpec:
    name: str
    board_w: float
    board_h: float
    corner_r: float
    holes_kicad: Tuple[Tuple[float, float], ...]
    modules: Tuple[ModuleSpec, ...]
    snaps: Tuple[SnapSpec, ...]
    # Non-colliding alignment lip intervals along each wall:
    lip_left_segs: Tuple[Tuple[float, float], ...]
    lip_right_segs: Tuple[Tuple[float, float], ...]
    lip_front_segs: Tuple[Tuple[float, float], ...]
    lip_rear_segs: Tuple[Tuple[float, float], ...]

    @property
    def inner_w(self) -> float:
        return self.board_w + 2.0 * CLEAR_X

    @property
    def outer_w(self) -> float:
        return self.inner_w + 2.0 * WALL_T

    @property
    def x_in_left(self) -> float:
        return -self.inner_w / 2.0

    @property
    def x_in_right(self) -> float:
        return self.inner_w / 2.0

    @property
    def y_in_rear(self) -> float:
        return -self.board_h / 2.0 - CLEAR_Y_REAR

    @property
    def y_in_front(self) -> float:
        return self.board_h / 2.0 + CLEAR_Y_FRONT

    @property
    def inner_d(self) -> float:
        return self.y_in_front - self.y_in_rear

    @property
    def outer_d(self) -> float:
        return self.inner_d + 2.0 * WALL_T

    @property
    def y_mid(self) -> float:
        return 0.5 * (self.y_in_rear + self.y_in_front)

    def to_cad(self, x_kicad: float, y_kicad: float) -> Tuple[float, float]:
        return (x_kicad - self.board_w / 2.0, self.board_h / 2.0 - y_kicad)

    @property
    def holes_cad(self) -> List[Tuple[float, float]]:
        return [self.to_cad(hx, hy) for hx, hy in self.holes_kicad]

    @property
    def active_module(self) -> ModuleSpec:
        actives = [m for m in self.modules if m.active_usbc]
        if len(actives) != 1:
            raise ValueError(f"{self.name}: expected exactly 1 active USB-C module, got {len(actives)}")
        return actives[0]

    @property
    def coax_x_positions(self) -> List[float]:
        return [self.to_cad(m.x_kicad, m.y_kicad)[0] + UFL_DX_LOCAL for m in self.modules]


# Shared 2-chip enclosure: fits BOTH zwire-xiao-2x (v4.0) and zwire-xiao-2x-c3 (v2.0)
# ONLY U1/W (X_kicad=14.5 -> x_cad=-10.5) USB-C open; U2/Z (X_kicad=35.5 -> x_cad=+10.5) blocked.
SPEC_2X = EnclosureSpec(
    name="zwire_xiao_2x",
    board_w=50.0,
    board_h=24.0,
    corner_r=1.5,
    holes_kicad=((2.6, 2.6), (47.4, 2.6), (2.6, 21.4), (47.4, 21.4)),
    modules=(
        ModuleSpec("U1", "W", 14.5, 11.5, active_usbc=True),
        ModuleSpec("U2", "Z", 35.5, 11.5, active_usbc=False),
    ),
    snaps=(
        SnapSpec("left", 0.0, 7.0),
        SnapSpec("right", 0.0, 7.0),
        SnapSpec("front", +1.0, 6.0),     # between U1 cutout [-17.0,-4.0] and U2 shell [+6.0,+15.0]
        SnapSpec("rear", -4.3, 8.0),      # centered between coax notches -14.8 and +6.2
    ),
    lip_left_segs=((-6.8, -4.8), (4.8, 6.8)),
    lip_right_segs=((-6.8, -4.8), (4.8, 6.8)),
    lip_front_segs=((-23.0, -18.5), (16.5, 23.0)),
    lip_rear_segs=((-19.8, -17.3), (-12.3, -9.8), (1.3, 3.8), (8.7, 19.8)),
)

# 3-chip enclosure: fits zwire-xiao-3x (v5.0)
# ONLY center U2/M (X_kicad=35.5 -> x_cad=0.0) USB-C open; U1/Z (-21.0) & U3/T (+21.0) blocked.
SPEC_3X = EnclosureSpec(
    name="zwire_xiao_3x",
    board_w=71.0,
    board_h=24.0,
    corner_r=1.5,
    holes_kicad=((2.6, 2.6), (68.4, 2.6), (2.6, 21.4), (68.4, 21.4)),
    modules=(
        ModuleSpec("U1", "Z", 14.5, 11.5, active_usbc=False),
        ModuleSpec("U2", "M", 35.5, 11.5, active_usbc=True),
        ModuleSpec("U3", "T", 56.5, 11.5, active_usbc=False),
    ),
    snaps=(
        SnapSpec("left", 0.0, 7.0),
        SnapSpec("right", 0.0, 7.0),
        SnapSpec("front", -11.5, 6.0),    # between U1 shell [-25.5,-16.5] and U2 cutout [-6.5,+6.5]
        SnapSpec("front", +11.5, 6.0),    # between U2 cutout [-6.5,+6.5] and U3 shell [+16.5,+25.5]
        SnapSpec("rear", -14.8, 7.0),     # between coax notches -25.3 and -4.3
        SnapSpec("rear", +6.2, 7.0),      # between coax notches -4.3 and +16.7
    ),
    lip_left_segs=((-6.8, -4.8), (4.8, 6.8)),
    lip_right_segs=((-6.8, -4.8), (4.8, 6.8)),
    lip_front_segs=((-33.5, -27.5), (27.5, 33.5)),
    lip_rear_segs=((-30.2, -27.8), (-22.8, -19.9), (-9.7, -6.8), (-1.8, 1.1), (11.3, 14.2), (19.2, 30.2)),
)


# ---------------------------------------------------------------------------
# Private geometric helpers
# ---------------------------------------------------------------------------
def _shell_ring_solid(spec: EnclosureSpec, z0: float, z1: float) -> Solid:
    """Hollow rounded-rectangle perimeter wall spanning [z0, z1]."""
    h = z1 - z0
    with BuildPart() as p:
        with BuildSketch(Plane.XY.offset(z0)):
            with Locations((0.0, spec.y_mid)):
                RectangleRounded(spec.outer_w, spec.outer_d, R_OUTER)
                RectangleRounded(spec.inner_w, spec.inner_d, R_INNER, mode=Mode.SUBTRACT)
        extrude(amount=h)
    return p.part


def _solid_cap_slab(spec: EnclosureSpec, z0: float, z1: float) -> Solid:
    """Solid rounded-rectangle base/roof slab spanning [z0, z1]."""
    h = z1 - z0
    with BuildPart() as p:
        with BuildSketch(Plane.XY.offset(z0)):
            with Locations((0.0, spec.y_mid)):
                RectangleRounded(spec.outer_w, spec.outer_d, R_OUTER)
        extrude(amount=h)
    return p.part


def _chamfer_z_boundary(part: Solid, z_val: float, dist: float) -> Solid:
    """Chamfer exterior outer-perimeter edges lying on plane Z == z_val."""
    from build123d import chamfer as bd_chamfer

    bb = part.bounding_box()
    x_guard = bb.max.X - 1.5
    y_min_guard = bb.min.Y + 1.5
    y_max_guard = bb.max.Y - 1.5
    edges = [
        e for e in part.edges()
        if abs(e.bounding_box().min.Z - z_val) < 1e-3
        and abs(e.bounding_box().max.Z - z_val) < 1e-3
        and (
            abs(e.bounding_box().min.X) > x_guard
            or abs(e.bounding_box().max.X) > x_guard
            or e.bounding_box().min.Y < y_min_guard
            or e.bounding_box().max.Y > y_max_guard
        )
    ]
    if edges:
        part = bd_chamfer(edges, length=dist)
    return part


def spec_outer_guard(part: Solid) -> float:
    return part.bounding_box().max.X - 1.5


def _active_usbc_cutter(spec: EnclosureSpec) -> Solid:
    """Rounded stadium cutter through the +Y wall at the single active USB-C port."""
    active = spec.active_module
    x_act, _ = spec.to_cad(active.x_kicad, active.y_kicad)
    y_cut_start = spec.y_in_front - 1.0
    cut_depth = WALL_T + 2.5
    with BuildPart() as c:
        with BuildSketch(Plane.XZ.offset(-y_cut_start)):
            with Locations((x_act, Z_USBC_CENTER)):
                RectangleRounded(USBC_CUT_W, USBC_CUT_H, USBC_CUT_R)
        extrude(amount=-cut_depth)
    return c.part


def _coax_notch_cutter(spec: EnclosureSpec, x_pos: float) -> Solid:
    """Rounded U-notch cutter on -Y wall opening upward to Z_SEAM."""
    r = COAX_NOTCH_W / 2.0
    z_circle = Z_SEAM - COAX_NOTCH_DEPTH + r
    y_start = spec.y_in_rear + 1.0
    cut_depth = WALL_T + 2.5
    with BuildPart() as c:
        with BuildSketch(Plane.XZ.offset(-y_start)):
            with BuildLine():
                p1 = (x_pos - r, Z_SEAM + 1.0)
                p2 = (x_pos + r, Z_SEAM + 1.0)
                p3 = (x_pos + r, z_circle)
                p4 = (x_pos - r, z_circle)
                Line(p1, p2)
                Line(p2, p3)
                Line(p3, p4)
                Line(p4, p1)
            make_face()
            with Locations((x_pos, z_circle)):
                from build123d import Circle
                Circle(radius=r)
        extrude(amount=cut_depth)
    return c.part


def _snap_window_cutter(spec: EnclosureSpec, snap: SnapSpec) -> Solid:
    """Through-wall catch window in the tray for a single cantilever snap latch."""
    w = snap.width + 2.0 * SNAP_WIN_SIDE_CLEAR
    h = SNAP_WIN_Z_TOP - SNAP_WIN_Z_BOT
    z_mid = 0.5 * (SNAP_WIN_Z_BOT + SNAP_WIN_Z_TOP)
    depth = WALL_T + 2.0
    if snap.side == "left":
        loc = Pos(spec.x_in_left - WALL_T / 2.0, snap.pos, z_mid)
        return loc * Box(depth, w, h)
    if snap.side == "right":
        loc = Pos(spec.x_in_right + WALL_T / 2.0, snap.pos, z_mid)
        return loc * Box(depth, w, h)
    if snap.side == "front":
        loc = Pos(snap.pos, spec.y_in_front + WALL_T / 2.0, z_mid)
        return loc * Box(w, depth, h)
    if snap.side == "rear":
        loc = Pos(snap.pos, spec.y_in_rear - WALL_T / 2.0, z_mid)
        return loc * Box(w, depth, h)
    raise ValueError(f"Unknown snap side: {snap.side}")


def _snap_latch_solid(spec: EnclosureSpec, snap: SnapSpec) -> Solid:
    """
    Cantilever beam attached solidly to LID_CEIL_Z with a double-45° barb.
    Built in local coordinates:
      local X: outward toward wall (0 = beam outer face at wall_in - SNAP_WALL_GAP)
      local Y: beam width centered at 0
      local Z: assembled Z (beam goes from SNAP_BEAM_Z_BOT to LID_CEIL_Z + 0.4)
    """
    # 2D side profile in (local_x, Z) extruded along local_y by snap.width
    pts = [
        (-SNAP_BEAM_T, SNAP_BEAM_Z_BOT),
        (0.0, SNAP_BEAM_Z_BOT),
        (0.0, SNAP_BARB_Z_BOT),
        (SNAP_BARB_PROTRUDE, SNAP_BARB_Z_MID),
        (0.0, SNAP_BARB_Z_TOP),
        (0.0, LID_CEIL_Z + 0.4),
        (-SNAP_BEAM_T, LID_CEIL_Z + 0.4),
    ]
    with BuildPart() as latch:
        with BuildSketch(Plane.XZ):
            Polygon(*pts, align=None)
        extrude(amount=snap.width / 2.0, both=True)

    solid = latch.part
    if snap.side == "right":
        return Pos(spec.x_in_right - SNAP_WALL_GAP, snap.pos, 0.0) * solid
    if snap.side == "left":
        return Pos(spec.x_in_left + SNAP_WALL_GAP, snap.pos, 0.0) * Rot(0, 0, 180) * solid
    if snap.side == "front":
        return Pos(snap.pos, spec.y_in_front - SNAP_WALL_GAP, 0.0) * Rot(0, 0, 90) * solid
    if snap.side == "rear":
        return Pos(snap.pos, spec.y_in_rear + SNAP_WALL_GAP, 0.0) * Rot(0, 0, -90) * solid
    raise ValueError(f"Unknown snap side: {snap.side}")


def _lip_segment_solid(
    spec: EnclosureSpec, side: str, lo: float, hi: float
) -> Solid:
    """
    Single alignment lip strip with a 45° bottom lead-in chamfer and a 45°
    support-free upper gusset fusing solidly into the lid inner wall above Z_SEAM.
    """
    length = hi - lo
    mid = 0.5 * (lo + hi)
    z_bot = Z_SEAM - LIP_HEIGHT
    lead = 0.10
    # Outer face below Z_SEAM sits at x = -LIP_CLEAR (0.20 mm clear of tray inner wall).
    # Above Z_SEAM, a 45° gusset bridges inward from x = +0.50 (inside lid wall) at
    # Z_SEAM + 1.50 down to x = -(LIP_CLEAR + LIP_THICK) at Z_SEAM so lid prints
    # upside-down with zero overhang and remains a single solid (solids=1).
    x_outer = -LIP_CLEAR
    x_inner = -(LIP_CLEAR + LIP_THICK)
    x_fuse = 0.50
    z_gusset_top = Z_SEAM + LIP_THICK + LIP_CLEAR
    pts = [
        (x_inner, z_bot),
        (x_outer - lead, z_bot),
        (x_outer, z_bot + lead),
        (x_outer, Z_SEAM),
        (x_fuse, Z_SEAM),
        (x_fuse, z_gusset_top),
        (0.0, z_gusset_top),
        (x_inner, Z_SEAM),
    ]
    with BuildPart() as seg:
        with BuildSketch(Plane.XZ):
            Polygon(*pts, align=None)
        extrude(amount=length / 2.0, both=True)

    s = seg.part
    if side == "right":
        return Pos(spec.x_in_right, mid, 0.0) * s
    if side == "left":
        return Pos(spec.x_in_left, mid, 0.0) * Rot(0, 0, 180) * s
    if side == "front":
        return Pos(mid, spec.y_in_front, 0.0) * Rot(0, 0, 90) * s
    if side == "rear":
        return Pos(mid, spec.y_in_rear, 0.0) * Rot(0, 0, -90) * s
    raise ValueError(f"Unknown lip side: {side}")


# ---------------------------------------------------------------------------
# Public builders
# ---------------------------------------------------------------------------
def build_tray(spec: EnclosureSpec) -> Solid:
    """Build the bottom tray (upright, exterior bottom at Z=0, seam at Z=Z_SEAM)."""
    base = _solid_cap_slab(spec, 0.0, FLOOR_T)
    walls = _shell_ring_solid(spec, FLOOR_T - 0.1, Z_SEAM)
    tray = base.fuse(walls).clean()

    # 4x M2 corner standoffs + chamfered locating pins
    standoff_parts = []
    for hx, hy in spec.holes_cad:
        with BuildPart() as st:
            with Locations((hx, hy, FLOOR_T - 0.1)):
                Cylinder(
                    radius=BOSS_OD / 2.0,
                    height=(Z_PCB_BOT - FLOOR_T) + 0.1,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                )
            with Locations((hx, hy, Z_PCB_BOT - 0.05)):
                Cylinder(
                    radius=PIN_OD / 2.0,
                    height=PIN_HEIGHT + 0.05,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                )
            # 45° tip lead-in chamfer on locating pin
            pin_top_edges = st.edges().sort_by(Axis.Z)[-1:]
            if pin_top_edges:
                from build123d import chamfer as bd_chamfer
                st_solid = bd_chamfer(pin_top_edges, length=0.35)
            else:
                st_solid = st.part
        standoff_parts.append(st_solid)

    for sp in standoff_parts:
        tray = tray.fuse(sp)
    tray = tray.clean()

    # Cut single active USB-C U-notch (+Y wall ONLY)
    tray = tray.cut(_active_usbc_cutter(spec))

    # Cut U.FL coax exit notches (-Y wall, offset -4.30 mm per module)
    for cx in spec.coax_x_positions:
        tray = tray.cut(_coax_notch_cutter(spec, cx))

    # Cut snap latch catch windows
    for snap in spec.snaps:
        tray = tray.cut(_snap_window_cutter(spec, snap))

    tray = tray.clean()

    # Crisp 45° bottom exterior chamfer (bed-friendly, zero elephant's foot)
    tray = _chamfer_z_boundary(tray, 0.0, EXT_CHAMFER)
    return tray.clean()


def build_lid(spec: EnclosureSpec, print_oriented: bool = False) -> Solid:
    """
    Build the snap-on lid (assembled coordinates: seam Z=Z_SEAM, exterior roof Z=LID_TOP_Z).
    When print_oriented=True, rotates 180° around X and sits flat on Z=0 (support-free).
    """
    roof = _solid_cap_slab(spec, LID_CEIL_Z, LID_TOP_Z)
    skirt = _shell_ring_solid(spec, Z_SEAM, LID_CEIL_Z + 0.1)
    lid = roof.fuse(skirt).clean()

    # 4x PCB hold-down bosses with blind pin-clearance sockets
    for hx, hy in spec.holes_cad:
        boss_z_bot = Z_PCB_TOP + HOLD_BOSS_GAP
        with BuildPart() as hb:
            with Locations((hx, hy, boss_z_bot)):
                Cylinder(
                    radius=BOSS_OD / 2.0,
                    height=(LID_CEIL_Z + 0.2) - boss_z_bot,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                )
            with Locations((hx, hy, boss_z_bot - 0.1)):
                Cylinder(
                    radius=HOLD_SOCKET_DIA / 2.0,
                    height=HOLD_SOCKET_DEPTH + 0.1,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
        lid = lid.fuse(hb.part)

    # Non-colliding alignment lip segments
    for lo, hi in spec.lip_left_segs:
        lid = lid.fuse(_lip_segment_solid(spec, "left", lo, hi))
    for lo, hi in spec.lip_right_segs:
        lid = lid.fuse(_lip_segment_solid(spec, "right", lo, hi))
    for lo, hi in spec.lip_front_segs:
        lid = lid.fuse(_lip_segment_solid(spec, "front", lo, hi))
    for lo, hi in spec.lip_rear_segs:
        lid = lid.fuse(_lip_segment_solid(spec, "rear", lo, hi))

    # Cantilever snap latches
    for snap in spec.snaps:
        lid = lid.fuse(_snap_latch_solid(spec, snap))

    lid = lid.clean()

    # Cut upper half of single active USB-C U-notch (+Y wall ONLY)
    lid = lid.cut(_active_usbc_cutter(spec))

    # Roof cooling / LED-view slots (3 pill slots per XIAO module)
    for mod in spec.modules:
        mx, my = spec.to_cad(mod.x_kicad, mod.y_kicad)
        for dx in (-VENT_SLOT_PITCH, 0.0, VENT_SLOT_PITCH):
            with BuildPart() as vc:
                with BuildSketch(Plane.XY.offset(LID_CEIL_Z - 0.5)):
                    with Locations((mx + dx, my)):
                        SlotOverall(VENT_SLOT_L, VENT_SLOT_W, rotation=90)
                extrude(amount=ROOF_T + 1.0)
            lid = lid.cut(vc.part)

    # Clean geometric debossed pointer triangle toward the single active USB-C port
    x_act, _ = spec.to_cad(spec.active_module.x_kicad, spec.active_module.y_kicad)
    y_tip = spec.y_in_front - 1.5   # points clearly toward +Y active USB-C wall
    y_base = y_tip - 3.2
    with BuildPart() as ptr:
        with BuildSketch(Plane.XY.offset(LID_TOP_Z - POINTER_DEPTH)):
            Polygon(
                (x_act - 3.0, y_base),
                (x_act + 3.0, y_base),
                (x_act, y_tip),
                align=None,
            )
        extrude(amount=POINTER_DEPTH + 0.5)
    lid = lid.cut(ptr.part)

    lid = lid.clean()

    # Crisp 45° top exterior chamfer (prints flat against bed when inverted!)
    lid = _chamfer_z_boundary(lid, LID_TOP_Z, EXT_CHAMFER)
    lid = lid.clean()

    if print_oriented:
        # Flip upside-down so flat exterior roof sits cleanly on Z=0
        lid = Rot(180, 0, 0) * lid
        bb = lid.bounding_box()
        lid = Pos(0.0, 0.0, -bb.min.Z) * lid
        lid = lid.clean()
    return lid


def build_assembly(spec: EnclosureSpec) -> Compound:
    """Assembled 2-part shell [tray, lid]."""
    tray = build_tray(spec)
    lid = build_lid(spec, print_oriented=False)
    tray.label = f"{spec.name}_tray"
    lid.label = f"{spec.name}_lid"
    return Compound(children=[tray, lid])


# ---------------------------------------------------------------------------
# Fit-check mockups & programmatic verification assertions
# ---------------------------------------------------------------------------
def _build_pcb_mockup(spec: EnclosureSpec) -> Solid:
    with BuildPart() as pcb:
        with BuildSketch(Plane.XY.offset(Z_PCB_BOT)):
            RectangleRounded(spec.board_w, spec.board_h, spec.corner_r)
        extrude(amount=PCB_T)
        for hx, hy in spec.holes_cad:
            with Locations((hx, hy, Z_PCB_BOT - 0.1)):
                Cylinder(
                    radius=1.10,  # Ø2.20 mm M2 NPTH drill
                    height=PCB_T + 0.2,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
    s = pcb.part
    s.label = f"{spec.name}_pcb"
    return s


def _build_xiao_mockup(spec: EnclosureSpec, mod: ModuleSpec) -> Solid:
    mx, my = spec.to_cad(mod.x_kicad, mod.y_kicad)
    with BuildPart() as xm:
        # XIAO PCB + RF shield envelope
        with Locations((mx, my, Z_PCB_TOP)):
            Box(
                XIAO_W,
                XIAO_L,
                XIAO_H - 0.3,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )
        # USB-C metal receptacle protruding ~0.55 mm past carrier +Y edge
        y_usbc_front = spec.board_h / 2.0 + XIAO_USBC_OVERHANG_CARRIER
        y_usbc_back = my + XIAO_L / 2.0 - 4.0
        usbc_len = y_usbc_front - y_usbc_back
        with Locations((mx, 0.5 * (y_usbc_front + y_usbc_back), Z_USBC_CENTER)):
            Box(XIAO_USBC_W, usbc_len, XIAO_USBC_H)
    s = xm.part
    s.label = f"xiao_{mod.ref}_{mod.role}"
    return s


def _build_usbc_plug_mockup(spec: EnclosureSpec, mod: ModuleSpec) -> Solid:
    """Typical USB-C cable overmold approaching along -Y (12.0 x 6.8 mm)."""
    mx, _ = spec.to_cad(mod.x_kicad, mod.y_kicad)
    y_tip = spec.board_h / 2.0 + XIAO_USBC_OVERHANG_CARRIER + 0.20
    plug_len = 10.0
    with BuildPart() as plug:
        with BuildSketch(Plane.XZ.offset(-(y_tip + plug_len))):
            with Locations((mx, Z_USBC_CENTER)):
                RectangleRounded(12.0, 6.8, 2.0)
        extrude(amount=plug_len)
    s = plug.part
    s.label = f"usbc_plug_{mod.ref}"
    return s


def _build_coax_mockup(spec: EnclosureSpec, mod: ModuleSpec) -> Solid:
    """1.37 mm OD U.FL coax pigtail exiting straight out the -Y notch from module rear edge."""
    mx, my = spec.to_cad(mod.x_kicad, mod.y_kicad)
    cx = mx + UFL_DX_LOCAL
    y_start = my - XIAO_L / 2.0 - 0.05  # exits rear edge of XIAO body (-8.05 mm)
    y_exit = spec.y_in_rear - WALL_T - 4.0
    z_coax = Z_SEAM - COAX_NOTCH_DEPTH / 2.0
    with BuildPart() as coax:
        with BuildSketch(Plane.XZ.offset(-y_exit)):
            with Locations((cx, z_coax)):
                from build123d import Circle
                Circle(radius=1.37 / 2.0)
        extrude(amount=-(y_start - y_exit))
    s = coax.part
    s.label = f"coax_{mod.ref}"
    return s


def _overlap_vol(a: Solid, b: Solid) -> float:
    common = a.intersect(b)
    if common is None:
        return 0.0
    solids = common.solids() if hasattr(common, "solids") else [common]
    return float(sum(s.volume for s in solids))


def verify_fit(spec: EnclosureSpec) -> Dict[str, object]:
    """Run real OpenCASCADE B-Rep validity, clearance, snap-retention, and lockout checks."""
    tray = build_tray(spec)
    lid = build_lid(spec, print_oriented=False)
    lid_print = build_lid(spec, print_oriented=True)
    pcb = _build_pcb_mockup(spec)

    xiaos = [_build_xiao_mockup(spec, m) for m in spec.modules]
    active_plug = _build_usbc_plug_mockup(spec, spec.active_module)
    coaxes = [_build_coax_mockup(spec, m) for m in spec.modules]

    all_parts = {
        "tray": tray,
        "lid": lid,
        "lid_print": lid_print,
        "pcb": pcb,
        **{x.label: x for x in xiaos},
        "active_plug": active_plug,
        **{c.label: c for c in coaxes},
    }
    invalid = [k for k, v in all_parts.items() if not v.is_valid]
    if invalid:
        raise AssertionError(f"{spec.name}: invalid solids: {invalid}")

    # Check zero overlap in assembled fit-check set
    fit_items = [tray, lid, pcb, *xiaos, active_plug, *coaxes]
    overlaps = []
    for i in range(len(fit_items)):
        for j in range(i + 1, len(fit_items)):
            v = _overlap_vol(fit_items[i], fit_items[j])
            if v > 1e-4:
                overlaps.append((fit_items[i].label, fit_items[j].label, round(v, 4)))
    if overlaps:
        raise AssertionError(f"{spec.name}: unexpected overlaps: {overlaps}")

    # Check blocked USB-C ports physically block an approaching 12.0 x 6.8 mm plug
    blocked_results = {}
    for mod in spec.modules:
        if mod.active_usbc:
            continue
        bplug = _build_usbc_plug_mockup(spec, mod)
        hit_tray = _overlap_vol(bplug, tray)
        hit_lid = _overlap_vol(bplug, lid)
        blocked_results[mod.ref] = {"tray_mm3": round(hit_tray, 2), "lid_mm3": round(hit_lid, 2)}
        if (hit_tray + hit_lid) < 10.0:
            raise AssertionError(
                f"{spec.name}: blocked port {mod.ref} failed lockout check: {blocked_results[mod.ref]}"
            )

    # Check snap retention: pulling lid up +0.8 mm engages tray catch rim
    lid_pulled = Pos(0.0, 0.0, 0.8) * lid
    pull_engage_mm3 = _overlap_vol(tray, lid_pulled)
    if pull_engage_mm3 < 1.0:
        raise AssertionError(
            f"{spec.name}: snap latch pull-up engagement too small ({pull_engage_mm3:.3f} mm^3)"
        )

    # Check print orientation rests cleanly on Z = 0
    tray_bb = tray.bounding_box()
    lid_p_bb = lid_print.bounding_box()
    if abs(tray_bb.min.Z) > 1e-3 or abs(lid_p_bb.min.Z) > 1e-3:
        raise AssertionError(f"{spec.name}: print parts not resting on Z=0: {tray_bb.min.Z}, {lid_p_bb.min.Z}")

    return {
        "spec": spec.name,
        "outer_mm": [round(spec.outer_w, 2), round(spec.outer_d, 2), round(LID_TOP_Z, 2)],
        "tray_vol_mm3": round(tray.volume, 1),
        "lid_vol_mm3": round(lid.volume, 1),
        "tray_lid_assembled_overlap_mm3": round(_overlap_vol(tray, lid), 6),
        "snap_pull_0p8mm_engage_mm3": round(pull_engage_mm3, 2),
        "blocked_usbc_lockout": blocked_results,
        "active_usbc_port": spec.active_module.ref,
        "coax_notch_x_mm": [round(x, 2) for x in spec.coax_x_positions],
        "overlaps": overlaps,
        "all_valid": True,
    }


def build_fitcheck_assembly(spec: EnclosureSpec) -> Compound:
    """Build complete fit-check assembly including PCB, XIAOs, active USB-C plug, and coaxes."""
    tray = build_tray(spec)
    lid = build_lid(spec, print_oriented=False)
    pcb = _build_pcb_mockup(spec)
    xiaos = [_build_xiao_mockup(spec, m) for m in spec.modules]
    plug = _build_usbc_plug_mockup(spec, spec.active_module)
    coaxes = [_build_coax_mockup(spec, m) for m in spec.modules]
    tray.label = f"{spec.name}_tray"
    lid.label = f"{spec.name}_lid"
    return Compound(children=[tray, lid, pcb, *xiaos, plug, *coaxes])
