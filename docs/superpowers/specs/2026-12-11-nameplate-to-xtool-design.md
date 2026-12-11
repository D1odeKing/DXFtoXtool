# DXFtoXtool: design

## Intent
Nameplate drawings (AutoCAD DWG) contain a whole nameplate: printed labels, boxes, logo, address
(all on layer `0`) and the per-unit values (layer `Characters`: model, serial, kW/kVA/amps, volts, cycles, RPM,
phase). The blank plates already have the printed parts, so only the values get laser-etched on an xTool laser
(plate in a fixed jig, lined up with the camera). The tool removes the manual clean-up: drop in a file, pick a
profile, and xTool Creative Space opens with only the parts to etch, at exact 1:1 scale, text untouched.

## Goals
- Drop a `.dwg` (or `.dxf`) on the exe or its window.
- Tick layers to keep, with a live preview; save the ticks as a named profile (per nameplate type).
- A profile can auto-select from a filename keyword (e.g. `ABC-100`).
- Exact scale; positions of kept parts relative to the full plate preserved.
- Opens straight in xTool Creative Space (native `.xcs`); SVG (mm) as fallback output.

## Non-goals
- Editing text in xTool (text comes in as exact outlines, not live text, per the user).
- Setting laser power/speed (left to xTool as usual).

## Anti-goals
- Any change of size or of spacing between kept parts.
- Text reflowed or substituted silently: if the CAD (SHX) fonts are not available the tool says so.

## Approaches
1. **Native `.xcs` with outlined text (chosen).** Write xTool's own project JSON with PATH objects and open it
   (`.xcs` opens in xTool Creative Space; checked with 2.7.22). One click, exact geometry.
2. SVG in millimetres, imported by hand in xTool. Robust, but an extra import step. Kept as fallback button.
3. DXF straight into xTool. xTool's DXF import drops or mangles text and unitless scale. Rejected.

## Decisions
- DWG read via LibreDWG dwg2dxf (GNU, GPL-3.0), embedded in the one-file exe. ODA File Converter was tried first and dropped: its terms forbid bundling and commercial use by non-members.
- Python + ezdxf rendering (handles TEXT/MTEXT/hatch/spline/blocks); tkinter GUI; PyInstaller one-file exe.
- Drawing units: from `$INSUNITS`; these files are unitless (6 × 6 plate), so default is inches, set per profile.
- Optional alignment frame = full drawing extents (the plate outline), on its own xTool layer "Guide", to line
  up on the camera image, then hide/delete before burning.
- Text uses the drawing's SHX fonts (SIMPLEX, DBOLD.shx) when a fonts folder is set; otherwise ezdxf's nearest
  substitute, with a visible warning.
- Profiles and settings in `%APPDATA%\DXFtoXtool\settings.json`.
- Output: `<file name> - xTool.xcs` next to the source drawing (configurable folder).
