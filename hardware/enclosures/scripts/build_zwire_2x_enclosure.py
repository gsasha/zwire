#!/usr/bin/env python3
"""Build and export the shared 2-chip Zwire XIAO snap-fit enclosure (zwire-xiao-2x & zwire-xiao-2x-c3)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from build123d import export_step, export_stl
from enclosure_common import SPEC_2X, build_assembly, build_lid, build_tray, verify_fit


def main() -> None:
    out_dir = SCRIPT_DIR.parent / "zwire-xiao-2x"
    out_dir.mkdir(parents=True, exist_ok=True)

    tray = build_tray(SPEC_2X)
    lid_print = build_lid(SPEC_2X, print_oriented=True)
    assy = build_assembly(SPEC_2X)

    export_step(tray, str(out_dir / "zwire_xiao_2x_tray.step"))
    export_stl(tray, str(out_dir / "zwire_xiao_2x_tray.stl"), tolerance=0.02, angular_tolerance=0.1)

    export_step(lid_print, str(out_dir / "zwire_xiao_2x_lid.step"))
    export_stl(lid_print, str(out_dir / "zwire_xiao_2x_lid.stl"), tolerance=0.02, angular_tolerance=0.1)

    export_step(assy, str(out_dir / "zwire_xiao_2x_assembly.step"))

    report = verify_fit(SPEC_2X)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
