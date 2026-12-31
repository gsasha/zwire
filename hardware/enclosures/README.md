# Zwire Dual-XIAO — 3D-Printable Snap-Fit Enclosure

A **support-free, 2-part snap-fit FDM enclosure** generated parametrically with **Build123d / OpenCASCADE** for both zero-component Zwire Dual-XIAO Seeed carrier PCBs:

- Fits **`zwire-xiao-2x` (`v4.1`, C6/S3 + C6)** and **`zwire-xiao-2x-c3` (`v2.1`, C3 + C6)** (identical `50.0 × 24.0 mm` footprint, M2 holes, and module placements).
- **ONLY `U1/W`'s USB-C port is open**; `U2/Z`'s USB-C port is blocked by a solid `2.0 mm` wall so two cables can never back-feed the shared `5 V` rail.

---

## Visual Previews & Verified Cross-Sections

### Shared 2-Chip Enclosure (`55.0 × 30.1 × 15.0 mm`)
![2-chip enclosure views](renders/zwire_xiao_2x_views.png)
![2-chip enclosure OpenCASCADE cross-sections](renders/zwire_xiao_2x_section.png)

*(Mockups in the preview renders show the `1.6 mm` carrier PCB, mounted XIAO modules, `12.0 × 6.8 mm` USB-C plug overmold, and `1.37 mm` OD U.FL coax pigtails for visual fit verification. Exported `.stl` and `.step` files contain only the printable shell halves.)*

---

## Dimensions & Port Layout

All coordinates below use the centered CAD top view (`F.Cu` facing `+Z`, `+Y` = USB-C front edge, `-Y` = antenna rear edge, `-X` = `D0..D6` left side, `+X` = `5V..D7` right side):

| Parameter | 2-Chip Enclosure (shared `2x` & `2x-c3`) |
|---|---|
| **Fits carrier PCB** | `50.0 × 24.0 × 1.6 mm` (`R1.5 mm` corners) |
| **Outer envelope** | **`55.0 × 30.1 × 15.0 mm`** |
| **Wall / Floor / Roof** | `2.0 mm` / `1.8 mm` / `1.8 mm` |
| **Underside clearance** | `2.2 mm` (clears hand-soldered `EN`/`BOOT` PTH domes & probe pads) |
| **Board retention** | 4× M2 corner standoffs + `Ø1.90 mm` locating pins + lid hold-down bosses (`Ø2.50 mm` blind sockets; corners at `±22.4, ±9.4 mm`) |
| **Snap latches** | 4× cantilever beams (`1.2 mm` thick, `0.50 mm` flex gap, double-45° barbs) + segmented alignment lip (`1.3 mm`) |
| **OPEN USB-C port** | **`U1/W` only** (`X_kicad = 14.5`, `x = -10.5 mm`) — `13.0 × 8.0 mm` rounded U-notch split at seam |
| **BLOCKED USB-C port** | `U2/Z` (`x = +10.5 mm`) — solid `2.0 mm` wall |
| **U.FL coax exit notches** | **2×** at `x = -14.8, +6.2 mm` (`2.6 × 2.6 mm` semicircular seam notch on `-Y` wall) |
| **Roof features** | 3× cooling / LED-view slots per XIAO + debossed `6.0 × 3.2 mm` pointer triangle toward active USB-C |
| **Exported STLs (print-ready)** | [`zwire-xiao-2x/zwire_xiao_2x_tray.stl`](zwire-xiao-2x/zwire_xiao_2x_tray.stl), [`zwire-xiao-2x/zwire_xiao_2x_lid.stl`](zwire-xiao-2x/zwire_xiao_2x_lid.stl) |
| **Exported STEPs** | [`zwire-xiao-2x/zwire_xiao_2x_tray.step`](zwire-xiao-2x/zwire_xiao_2x_tray.step), [`zwire-xiao-2x/zwire_xiao_2x_lid.step`](zwire-xiao-2x/zwire_xiao_2x_lid.step), [`zwire-xiao-2x/zwire_xiao_2x_assembly.step`](zwire-xiao-2x/zwire_xiao_2x_assembly.step) |

### Verified U.FL Coax Notch Offset
On Seeed Studio's official `XIAO ESP32 C6.kicad_pcb` reference design, `Connector:U-FL3P-SMD-2.6X2.6X1.0MM` sits **`4.30 mm` laterally off the module centerline toward the `D0..D6` (`-X`) pin edge** (`9.01 mm` from center toward the `-Y` antenna edge, leaving a `5.49 mm` straight corridor to the `24 mm` rear edge). XIAO `ESP32-S3` and `ESP32-C3` likewise place the U.FL receptacle in the bottom-left corner when viewed from the front with USB-C up. Each `2.6 mm` wide rounded notch clears both `1.13 mm` and `1.37 mm` coax jackets with generous lateral tolerance.

---

## FDM Printing & Assembly

- **Orientation:** Both exported `*_tray.stl` and `*_lid.stl` files are **already pre-oriented flat on `Z = 0`** (tray upright on its bottom, lid inverted flat on its exterior roof).
- **Supports:** **None.** All openings split cleanly across `Z = 9.0 mm`, coax exits are open-topped U-notches, alignment lips bridge into the lid skirt via `45°` gussets, and snap barbs use `45°` ramps.
- **Recommended slicer settings:** `0.4 mm` nozzle, `0.20 mm` layer height, `3` perimeters, `20–25%` infill, **PETG** (recommended for snap-latch flexibility and warm enclosures) or PLA.
- **Assembly:**
  1. Seat the carrier PCB onto the 4× M2 corner locating pins (USB-C end toward the tray's open U-notch).
  2. Snap U.FL coax pigtails onto each XIAO and lay each coax cable straight into its `-Y` wall notch.
  3. Confirm the lid's debossed roof triangle points toward the active USB-C port, align the lid over the tray, and press down until all cantilever snaps click into the outer catch windows.
  4. To reopen, gently flex the snap tabs inward through the side/front/rear catch windows with a fingernail or plastic spudger and lift the lid straight up.

---

## Verification Summary (Build123d / OpenCASCADE `7.9.3.1.1`)

- **B-Rep validity & fit-check:**
  - Both tray and lid are **single connected valid solids** (`solids == 1`, zero `ShapeFix` heals).
  - Assembled `tray`/`lid` overlap: **`0.0 mm³`** (`interference_free: true`, `0` collisions across all 28 pairs including PCB, XIAOs, `12.0 × 6.8 mm` USB-C plug, and `1.37 mm` coax mockups).
  - Physical USB-C lockout (approaching `12.0 × 6.8 mm` plug hits solid wall): `U2/Z` blocked (`92.57 mm³` tray + `63.77 mm³` lid).
  - Snap retention (`+0.8 mm` upward pull test): `1.23 mm³` engagement across 4 latches.
- **FDM STEP check (`process="fdm"`, `print_up=[0, 0, 1]` on print-oriented parts):**
  - `zwire_xiao_2x_tray.step`: **PASS** (`0` findings, `min_wall = 1.25 mm`, overhangs `1.16%` vs `5.0%` limit, `0` sharp slivers).
  - `zwire_xiao_2x_assembly.step` (B-Rep / overlap / connectivity): **PASS** (`2` valid solids, `interference_free: true`, `mechanically_connected: true`, `spatial_audit_passed: true`).
  - `zwire_xiao_2x_lid.step` (inverted for bed printing): `0` blatant defects, `0` sharp slivers (`min_wedge_angle = 75.75°`), overhangs `0.79%` (vs `5.0%` limit), `p10 = 1.30 mm`, `p50 = 1.80 mm`, `1` heuristic wall-thickness ray sample (`p01_mm = 0.75 mm`, `min_mm = 0.31 mm`) hitting the intentional `45°` tapered apex of the rear cantilever snap-latch barb (`[-3.099, 12.937, 8.149]` inverted).

---

## Regenerating Locally

```bash
# Requires build123d (OpenCASCADE) + matplotlib
cd hardware/enclosures/scripts
python3 build_zwire_2x_enclosure.py
python3 render_sections.py
```
