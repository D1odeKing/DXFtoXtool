"""Load a drawing, render it once, then filter by layer and map to millimetres.

All coordinates handed out are in mm, y pointing DOWN (canvas/xTool convention), with the
full drawing extents' top-left at (0, 0). Positions are relative to the whole drawing, so a
subset of layers keeps its exact place on the plate.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import ezdxf
from ezdxf import bbox as ezbbox
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.config import Configuration, LineweightPolicy
from ezdxf.addons.drawing.recorder import (
    FilledPathsRecord, PathRecord, PointsRecord, Recorder, SolidLinesRecord,
)

# $INSUNITS code -> mm per drawing unit
UNIT_MM = {"in": 25.4, "mm": 1.0, "cm": 10.0, "ft": 304.8, "m": 1000.0}
INSUNITS_CODE = {1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}
FLATTEN_MM = 0.005  # curve flattening tolerance in mm

Poly = list[tuple[float, float]]


@dataclass
class Shape:
    layer: str
    filled: bool          # True: closed filled outline (hatch, TTF text); False: stroked line
    polys: list[Poly]     # drawing units, y up


@dataclass
class Drawing:
    path: Path
    layers: list[str]
    shapes: list[Shape]
    extmin: tuple[float, float]
    extmax: tuple[float, float]
    units: str | None             # from $INSUNITS, None when unitless
    missing_fonts: list[str] = field(default_factory=list)
    layer_counts: dict[str, int] = field(default_factory=dict)

    def size(self, units: str) -> tuple[float, float]:
        k = UNIT_MM[units]
        return ((self.extmax[0] - self.extmin[0]) * k, (self.extmax[1] - self.extmin[1]) * k)

    def to_mm(self, units: str, layers: set[str]) -> tuple[list[tuple[str, bool, list[Poly]]], tuple[float, float]]:
        """Kept shapes in mm, y down, origin = drawing top-left. Returns (shapes, plate size)."""
        k = UNIT_MM[units]
        x0, ytop = self.extmin[0], self.extmax[1]
        out = []
        for s in self.shapes:
            if s.layer not in layers:
                continue
            out.append((s.layer, s.filled, [[((x - x0) * k, (ytop - y) * k) for x, y in p] for p in s.polys]))
        return out, self.size(units)


def use_font_folder(folder: str | None) -> None:
    """Let ezdxf find SHX/TTF fonts in an extra folder (e.g. AutoCAD's Fonts folder)."""
    if not folder or not Path(folder).is_dir():
        return
    from ezdxf.fonts import fonts
    if folder not in ezdxf.options.support_dirs:
        ezdxf.options.support_dirs = list(ezdxf.options.support_dirs) + [folder]
    try:
        fonts.font_manager.scan_folder(folder)
    except Exception:
        pass


def _font_available(name: str) -> bool:
    from ezdxf.fonts import fonts
    low = name.lower()
    if low.endswith((".shx", ".shp", ".lff")) or "." not in low:
        fname = low if "." in low else low + ".shx"
        for d in ezdxf.options.support_dirs:
            for cand in Path(d).glob("*"):
                if cand.name.lower() == fname:
                    return True
        return False
    return fonts.font_manager.has_font(name)


def _normalize(msp) -> None:
    """Even out quirks of LibreDWG's DXF output so it renders exactly like AutoCAD's."""
    for m in msp.query("MTEXT"):
        cols = m.columns
        if cols is not None and cols.column_type == 0 and cols.count <= 1:
            m._columns = None  # empty "no columns" record: drawn as extra column boxes otherwise
    for h in msp.query("HATCH"):
        name = h.dxf.get("pattern_name", "")
        if h.dxf.get("solid_fill", 0) and name.upper().startswith("SOLID,"):
            h.dxf.pattern_name = "SOLID"  # "SOLID,_O" (outer style suffix)


def load(path: Path, *, dxf_path: Path | None = None) -> Drawing:
    doc = ezdxf.readfile(dxf_path or path)
    msp = doc.modelspace()
    _normalize(msp)

    missing = sorted({st.dxf.font for st in doc.styles
                      if st.dxf.font and not _font_available(st.dxf.font)
                      and any(e.dxf.get("style", "").lower() == st.dxf.name.lower()
                              for e in msp.query("TEXT MTEXT"))})

    rec = Recorder()
    cfg = Configuration(lineweight_policy=LineweightPolicy.ABSOLUTE)
    Frontend(RenderContext(doc), rec, config=cfg).draw_layout(msp, finalize=True)
    player = rec.player()

    shapes: list[Shape] = []
    tol = None
    ext = ezbbox.extents(msp, fast=False)
    if ext.has_data:
        span = max(ext.size.x, ext.size.y) or 1.0
        tol = span / 20000.0
    else:
        tol = 0.001
    for record, props in player.recordings():
        layer = props.layer
        if isinstance(record, FilledPathsRecord):
            polys = []
            for p in record.paths:
                for sub in p.sub_paths():
                    pts = [(v.x, v.y) for v in sub.flattening(tol)]
                    if len(pts) >= 2:
                        polys.append(pts)
            if polys:
                shapes.append(Shape(layer, True, polys))
        elif isinstance(record, PathRecord):
            polys = []
            for sub in record.path.sub_paths():
                pts = [(v.x, v.y) for v in sub.flattening(tol)]
                if len(pts) >= 2:
                    polys.append(pts)
            if polys:
                shapes.append(Shape(layer, False, polys))
        elif isinstance(record, SolidLinesRecord):
            v = record.lines.vertices()
            polys = [[(v[i].x, v[i].y), (v[i + 1].x, v[i + 1].y)] for i in range(0, len(v) - 1, 2)]
            if polys:
                shapes.append(Shape(layer, False, polys))
        elif isinstance(record, PointsRecord):
            v = record.points.vertices()
            if len(v) > 2:
                shapes.append(Shape(layer, True, [[(p.x, p.y) for p in v]]))
            elif len(v) == 2:
                shapes.append(Shape(layer, False, [[(p.x, p.y) for p in v]]))

    # Extents from the rendered geometry (what actually shows), fallback to header.
    xs = [x for s in shapes for p in s.polys for x, _ in p]
    ys = [y for s in shapes for p in s.polys for _, y in p]
    if xs:
        extmin, extmax = (min(xs), min(ys)), (max(xs), max(ys))
    else:
        extmin, extmax = (0.0, 0.0), (1.0, 1.0)

    counts: dict[str, int] = {}
    for e in msp:
        counts[e.dxf.layer] = counts.get(e.dxf.layer, 0) + 1
    layers = sorted(counts, key=lambda n: (n != "0", n.lower()))
    units = INSUNITS_CODE.get(doc.header.get("$INSUNITS", 0))
    return Drawing(Path(path), layers, shapes, extmin, extmax, units, missing, counts)
