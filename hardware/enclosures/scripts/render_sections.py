#!/usr/bin/env python3
"""Render clean 2D OpenCASCADE B-Rep cross-section engineering sheets via matplotlib."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import PathPatch
from matplotlib.path import Path as MplPath
import numpy as np

from build123d import Plane, Solid, section

from enclosure_common import (
    COAX_NOTCH_DEPTH,
    COAX_NOTCH_W,
    LID_CEIL_Z,
    LID_TOP_Z,
    PCB_T,
    SPEC_2X,
    UFL_DX_LOCAL,
    WALL_T,
    XIAO_L,
    Z_PCB_BOT,
    Z_PCB_TOP,
    Z_SEAM,
    EnclosureSpec,
    _build_coax_mockup,
    _build_pcb_mockup,
    _build_usbc_plug_mockup,
    _build_xiao_mockup,
    build_lid,
    build_tray,
)


def _wire_pts(wire, u_axis, v_axis, origin) -> np.ndarray:
    """Sample a Build123d Wire into 2D (u, v) coordinates."""
    pts = []
    for edge in wire.edges():
        n = 32 if edge.geom_type.name in ("CIRCLE", "ELLIPSE", "BSPLINE") else 4
        for t in np.linspace(0.0, 1.0, n, endpoint=False):
            p = edge.position_at(float(t))
            d = (p.X - origin[0], p.Y - origin[1], p.Z - origin[2])
            pts.append((
                d[0] * u_axis[0] + d[1] * u_axis[1] + d[2] * u_axis[2],
                d[0] * v_axis[0] + d[1] * v_axis[1] + d[2] * v_axis[2],
            ))
    if not pts:
        return np.zeros((0, 2))
    arr = np.array(pts)
    return arr


def _plot_solid_slice(
    ax,
    solid: Solid,
    plane: Plane,
    u_axis: Tuple[float, float, float],
    v_axis: Tuple[float, float, float],
    origin: Tuple[float, float, float],
    color: str,
    edgecolor: str = "#1f2937",
    alpha: float = 0.88,
    lw: float = 0.9,
    label: str | None = None,
) -> bool:
    sec = section(solid, section_by=plane)
    if sec is None:
        return False
    faces = sec.faces() if hasattr(sec, "faces") else []
    drawn = False
    for face in faces:
        verts = []
        codes = []
        outer = _wire_pts(face.outer_wire(), u_axis, v_axis, origin)
        if len(outer) < 3:
            continue
        verts.extend(outer.tolist())
        verts.append(outer[0].tolist())
        codes.append(MplPath.MOVETO)
        codes.extend([MplPath.LINETO] * (len(outer) - 1))
        codes.append(MplPath.CLOSEPOLY)
        for iw in face.inner_wires():
            hole = _wire_pts(iw, u_axis, v_axis, origin)
            if len(hole) < 3:
                continue
            verts.extend(hole.tolist())
            verts.append(hole[0].tolist())
            codes.append(MplPath.MOVETO)
            codes.extend([MplPath.LINETO] * (len(hole) - 1))
            codes.append(MplPath.CLOSEPOLY)
        patch = PathPatch(
            MplPath(verts, codes),
            facecolor=color,
            edgecolor=edgecolor,
            linewidth=lw,
            alpha=alpha,
            label=label if not drawn else None,
        )
        ax.add_patch(patch)
        drawn = True
    return drawn


def render_section_sheet(spec: EnclosureSpec, out_path: Path) -> Path:
    tray = build_tray(spec)
    lid = build_lid(spec, print_oriented=False)
    pcb = _build_pcb_mockup(spec)
    xiaos = [(m, _build_xiao_mockup(spec, m)) for m in spec.modules]
    plug = _build_usbc_plug_mockup(spec, spec.active_module)
    coaxes = [(m, _build_coax_mockup(spec, m)) for m in spec.modules]

    active_m = spec.active_module
    blocked_m = next(m for m in spec.modules if not m.active_usbc)
    x_act, _ = spec.to_cad(active_m.x_kicad, active_m.y_kicad)
    x_blk, _ = spec.to_cad(blocked_m.x_kicad, blocked_m.y_kicad)
    y_rear_wall = spec.y_in_rear - WALL_T / 2.0

    # Shared palette
    palette = [
        ("Tray", tray, "#4e86c6"),
        ("Lid", lid, "#d6604d"),
        ("PCB (1.6 mm)", pcb, "#2f9e8f"),
    ]

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 8.2), dpi=150)
    fig.patch.set_facecolor("#f8fafc")
    fig.suptitle(
        f"{spec.name} — OpenCASCADE Cross-Sections ({spec.outer_w:.1f} × {spec.outer_d:.1f} × {LID_TOP_Z:.1f} mm)",
        fontsize=13,
        fontweight="bold",
        color="#0f172a",
        y=0.97,
    )

    def setup_ax(ax, title: str, xlabel: str, ylabel: str, xlim, ylim):
        ax.set_facecolor("#ffffff")
        ax.set_title(title, fontsize=10.5, fontweight="bold", color="#1e293b", pad=8)
        ax.set_xlabel(xlabel, fontsize=9, color="#475569")
        ax.set_ylabel(ylabel, fontsize=9, color="#475569")
        ax.set_xlim(*xlim)
        ax.set_ylim(*ylim)
        ax.set_aspect("equal", adjustable="box")
        ax.grid(True, linestyle=":", linewidth=0.5, color="#cbd5e1", alpha=0.8)
        ax.tick_params(labelsize=8, colors="#475569")

    # Panel A: YZ through Active USB-C
    ax = axes[0, 0]
    p_act = Plane(origin=(x_act, 0.0, 0.0), z_dir=(1.0, 0.0, 0.0))
    for lbl, s, col in palette:
        _plot_solid_slice(ax, s, p_act, (0, 1, 0), (0, 0, 1), (x_act, 0, 0), col, label=lbl)
    for m, xm in xiaos:
        if m.ref == active_m.ref:
            _plot_solid_slice(ax, xm, p_act, (0, 1, 0), (0, 0, 1), (x_act, 0, 0), "#e5a93b", label=f"{m.ref}/{m.role} XIAO")
    _plot_solid_slice(ax, plug, p_act, (0, 1, 0), (0, 0, 1), (x_act, 0, 0), "#9370b8", label="USB-C plug (12×6.8)")
    ax.axhline(Z_SEAM, color="#64748b", linestyle="--", linewidth=0.8, alpha=0.7)
    ax.text(-16.0, Z_SEAM + 0.35, f"Seam Z={Z_SEAM:.1f}", fontsize=7.5, color="#475569")
    ax.text(19.5, 13.0, "OPEN\nport", fontsize=8, color="#6d28d9", fontweight="bold", ha="center")
    setup_ax(ax, f"A. YZ Cut — Active USB-C ({active_m.ref}/{active_m.role}, X={x_act:+.1f} mm)", "Y (mm): −Y Antenna  ←  →  +Y USB-C", "Z (mm)", (-20, 26), (-1.5, 17.5))
    ax.legend(loc="upper left", fontsize=7.5, frameon=True, framealpha=0.9)

    # Panel B: YZ through Blocked USB-C
    ax = axes[0, 1]
    p_blk = Plane(origin=(x_blk, 0.0, 0.0), z_dir=(1.0, 0.0, 0.0))
    for lbl, s, col in palette:
        _plot_solid_slice(ax, s, p_blk, (0, 1, 0), (0, 0, 1), (x_blk, 0, 0), col)
    for m, xm in xiaos:
        if m.ref == blocked_m.ref:
            _plot_solid_slice(ax, xm, p_blk, (0, 1, 0), (0, 0, 1), (x_blk, 0, 0), "#7aa85c", label=f"{m.ref}/{m.role} XIAO")
    bplug = _build_usbc_plug_mockup(spec, blocked_m)
    _plot_solid_slice(ax, bplug, p_blk, (0, 1, 0), (0, 0, 1), (x_blk, 0, 0), "#ef4444", edgecolor="#991b1b", alpha=0.45, label="Blocked plug test")
    ax.axhline(Z_SEAM, color="#64748b", linestyle="--", linewidth=0.8, alpha=0.7)
    ax.text(16.5, 13.3, "SOLID\n2.0 mm wall", fontsize=7.5, color="#b91c1c", fontweight="bold", ha="center")
    ax.annotate("2.2 mm\nunderside", xy=(-10.0, 2.9), xytext=(-10.0, -0.9), fontsize=7, ha="center", color="#0f172a")
    setup_ax(ax, f"B. YZ Cut — Blocked USB-C ({blocked_m.ref}/{blocked_m.role}, X={x_blk:+.1f} mm)", "Y (mm): −Y Antenna  ←  →  +Y USB-C", "Z (mm)", (-20, 26), (-1.5, 17.5))
    ax.legend(loc="upper left", fontsize=7.5, frameon=True, framealpha=0.9)

    # Panel C: XZ through Side Snap Latches (Y = 0.0)
    ax = axes[1, 0]
    p_snap = Plane(origin=(0.0, 0.0, 0.0), z_dir=(0.0, 1.0, 0.0))
    for lbl, s, col in palette:
        _plot_solid_slice(ax, s, p_snap, (1, 0, 0), (0, 0, 1), (0, 0, 0), col)
    for m, xm in xiaos:
        _plot_solid_slice(ax, xm, p_snap, (1, 0, 0), (0, 0, 1), (0, 0, 0), "#e5a93b" if m.active_usbc else "#7aa85c")
    ax.axhline(Z_SEAM, color="#64748b", linestyle="--", linewidth=0.8, alpha=0.7)
    x_lim = spec.outer_w / 2.0 + 3.0
    setup_ax(ax, "C. XZ Cut — Side Snap Latches & Catch Windows (Y=0.0 mm)", "X (mm)", "Z (mm)", (-x_lim, x_lim), (-1.5, 17.5))

    # Panel D: XZ through Rear Wall (−Y U.FL Coax Notches)
    ax = axes[1, 1]
    p_coax = Plane(origin=(0.0, y_rear_wall, 0.0), z_dir=(0.0, 1.0, 0.0))
    for lbl, s, col in palette:
        _plot_solid_slice(ax, s, p_coax, (1, 0, 0), (0, 0, 1), (0, y_rear_wall, 0), col)
    for m, cm in coaxes:
        _plot_solid_slice(ax, cm, p_coax, (1, 0, 0), (0, 0, 1), (0, y_rear_wall, 0), "#334155", label="1.37 mm coax" if m is spec.modules[0] else None)
    for cx in spec.coax_x_positions:
        ax.text(cx, Z_SEAM - COAX_NOTCH_DEPTH - 1.6, f"{cx:+.1f}", fontsize=7, ha="center", color="#0f172a")
    setup_ax(
        ax,
        f"D. XZ Cut — Rear −Y Wall U.FL Coax Notches (ΔX={UFL_DX_LOCAL:.2f} mm, {COAX_NOTCH_W:.1f}×{COAX_NOTCH_DEPTH:.1f} mm)",
        "X (mm)",
        "Z (mm)",
        (-x_lim, x_lim),
        (-1.5, 17.5),
    )
    ax.legend(loc="upper right", fontsize=7.5, frameon=True, framealpha=0.9)

    plt.tight_layout(rect=[0, 0, 1, 0.94])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path


if __name__ == "__main__":
    renders = Path(__file__).resolve().parent.parent / "renders"
    render_section_sheet(SPEC_2X, renders / "zwire_xiao_2x_section.png")
    print("SECTIONS_RENDERED=OK")
