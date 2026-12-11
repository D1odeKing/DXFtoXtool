# DXFtoXtool

Windows tool for laser-etching the per-unit values (model, serial, ratings…) of an AutoCAD nameplate drawing
onto pre-printed plates with an xTool laser. Drop in a `.dwg` or `.dxf`, keep only the layers you etch, and it
opens in xTool Creative Space as a native `.xcs` at exact 1:1 scale, text as outlines, with an alignment frame
that never burns.

**Download:** grab `DXFtoXtool.exe` from the [latest release](../../releases/latest). It's one file with
everything inside it, including the DWG reader. Nothing to install.

## Use
1. Drag a nameplate drawing onto `DXFtoXtool.exe`, or onto its open window.
2. Pick a profile, or switch on the layers to etch. The preview shows the plate: bright = etched,
   faint = already printed on the plate.
3. **Send to xTool** saves `<drawing> - xTool.xcs` next to the drawing and opens it in xTool Creative Space.
4. In xTool: take a camera snapshot, Ctrl+A, and drag so the frame sits on the plate edges. The frame is marked
   *Ignored*, so it never burns. Check with **Framing**, then Process.

## Profiles
- **Save / Save as new** stores the switched-on layers, units, guide on/off, nudge and the auto-pick text.
- *Pick this profile automatically when the file name contains* (e.g. `ABC-100`): that profile loads by itself
  for matching files.
- **Nudge etch (mm)** moves only the etched parts (not the guide), to correct a consistent offset between the
  drawing and the printed plate. Positive = right / down.
- Stored in `%APPDATA%\DXFtoXtool\settings.json`.

## Settings
- *CAD fonts folder*: a folder with the drawing's `.shx` fonts (copy them from the AutoCAD PC) for letter shapes
  identical to the drawing. Without them a close substitute is used; positions and heights stay exact.
- *Laser model from an .xcs file*: an `.xcs` saved for a different xTool laser (default: F1 Ultra).
- *Save xTool files in*: blank = next to the drawing.

## How DWG files are read
DWG files are converted with [LibreDWG](https://www.gnu.org/software/libredwg/)'s `dwg2dxf` (GNU project,
GPL-3.0), bundled inside the exe, then drawn with [ezdxf](https://ezdxf.mozman.at/). On the test nameplates
(AutoCAD 2018 format) the result matched AutoCAD-grade conversion to 0.000 mm on every layer.

## Build from source
1. Python 3.11+ and `pip install ezdxf customtkinter tkinterdnd2 pyinstaller pytest`.
2. Download `libredwg-<version>-win64.zip` from the [LibreDWG releases](https://github.com/LibreDWG/libredwg/releases)
   and copy `dwg2dxf.exe`, `libredwg-0.dll` and `libiconv-2.dll` into `vendor\libredwg\`.
3. Run from source: `python main.py [drawing.dwg]`, or build the exe:
```
rem optional: set NAMEPLATE_SAMPLES=<folder of your .dwg nameplates> to run the drawing tests
python -m pytest -q tests
python -m PyInstaller --noconfirm --onefile --windowed --name DXFtoXtool --collect-all tkinterdnd2 ^
  --collect-all customtkinter --add-data "nameplate\guide_entry.json;nameplate" ^
  --add-data "vendor\libredwg;libredwg" --exclude-module matplotlib ^
  --distpath build/dist --workpath build/work --specpath build main.py
```

## Licence
GPL-3.0 (see `LICENSE`), because the exe bundles LibreDWG (GPL-3.0). Other parts: ezdxf, CustomTkinter and
tkinterdnd2 (MIT), libiconv (LGPL). The LibreDWG source for the bundled version is attached to each release.
