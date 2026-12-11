# Nameplate → xTool

Windows tool for laser-etching the per-unit values (model, serial, ratings…) of an AutoCAD nameplate drawing
onto pre-printed plates with an xTool laser. Drop in a `.dwg`, keep only the layers you etch, and it opens in
xTool Creative Space as a native `.xcs` at exact 1:1 scale, text as outlines, with a non-burning alignment frame.

The built exe is one file with everything inside it, including the ODA DWG reader.

## Setup (from source)
1. Python 3.11+ and `pip install ezdxf tkinterdnd2 pyinstaller pytest`.
2. DWG support needs the free [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter)
   (not included here: its licence does not allow redistribution). Install it, or extract it into
   `vendor\ODAFileConverter` with `msiexec /a ODAFileConverter_*.msi /qn TARGETDIR=<full path>\vendor\ODAFileConverter`.
   `.dxf` files work without it.
3. Run from source: `python main.py [drawing.dwg]`, or build the exe (below).

## Use
1. Drag a nameplate `.dwg` (or `.dxf`) onto `NameplateToXtool.exe`, or onto its open window.
2. Pick a profile (or tick the layers to etch). Black in the preview = etched, grey = left off.
3. **Send to xTool ▶** saves `<drawing> - xTool.xcs` next to the drawing and opens it in xTool Creative Space.
4. In xTool: take a camera snapshot, Ctrl+A, drag so the red frame sits on the plate edges.
   The red frame is marked *Ignored* (it never burns). Check with **Framing**, then Process.

## Profiles
- **Save / Save as new…** stores the ticked layers, units, guide on/off, nudge and the auto-pick text.
- *Auto-pick when file name contains* (e.g. `ABC-100`): that profile loads by itself for matching files.
- **Nudge etch X/Y (mm)**: moves only the etched parts (not the guide), to correct a consistent offset
  between the drawing and the printed plate. + = right / down.
- Stored in `%APPDATA%\NameplateToXtool\settings.json`.

## Settings
- *CAD fonts folder*: point at a folder with `DBOLD.shx` (and other .shx fonts from the AutoCAD PC) for
  letter shapes identical to the drawing. Without it a close substitute font is used (positions and heights
  stay exact).
- *Machine template .xcs*: an .xcs saved for another laser, to change the machine type (default F1 Ultra).
- *Save .xcs files in*: blank = next to the drawing.

## Build
```
rem optional: set NAMEPLATE_SAMPLES=<folder of your .dwg nameplates> to run the drawing tests
python -m pytest -q tests
python -m PyInstaller --noconfirm --onefile --windowed --name NameplateToXtool --collect-all tkinterdnd2 ^
  --add-data "nameplate\guide_entry.json;nameplate" --add-data "vendor\ODAFileConverter;ODAFileConverter" ^
  --exclude-module matplotlib --distpath build/dist --workpath build/work --specpath build main.py
```
`vendor\ODAFileConverter` = the free ODA File Converter (opendesign.com), extracted with `msiexec /a`.
