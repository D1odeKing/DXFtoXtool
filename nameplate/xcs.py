"""Write xTool Creative Space project files (.xcs) and plain mm SVGs.

Format reverse-read from an XCS 2.7.22 project: JSON, canvas units mm, y down. Each object
is a PATH display with an SVG path string; we write the path already in canvas mm with
scale 1 and x/y = offset = graphic = its own bounding-box corner, so no transform applies.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from .render import Poly

_GUIDE_ENTRY = Path(__file__).with_name("guide_entry.json")
KEEP_COLOR = "#000000"
GUIDE_COLOR = "#ff0000"


def _d(polys: list[Poly], close: bool, dx: float, dy: float) -> str:
    parts = []
    for p in polys:
        pts = [(x + dx, y + dy) for x, y in p]
        seg = "M" + " L".join(f"{x:.4f} {y:.4f}" for x, y in pts)
        if close:
            seg += " Z"
        parts.append(seg)
    return " ".join(parts)


def _bbox(polys: list[Poly], dx: float, dy: float) -> tuple[float, float, float, float]:
    xs = [x + dx for p in polys for x, _ in p]
    ys = [y + dy for p in polys for _, y in p]
    return min(xs), min(ys), max(xs), max(ys)


def _path_display(polys: list[Poly], filled: bool, dx: float, dy: float, color: str, z: int, group: str) -> dict:
    x0, y0, x1, y1 = _bbox(polys, dx, dy)
    w, h = max(x1 - x0, 1e-4), max(y1 - y0, 1e-4)
    return {
        "id": str(uuid.uuid4()), "name": None, "type": "PATH",
        "x": x0, "y": y0, "angle": 0,
        "scale": {"x": 1, "y": 1}, "skew": {"x": 0, "y": 0}, "pivot": {"x": 0, "y": 0},
        "localSkew": {"x": 0, "y": 0},
        "offsetX": x0, "offsetY": y0,
        "lockRatio": True, "isClosePath": filled, "zOrder": z,
        "groupTag": group, "layerTag": color, "layerColor": color,
        "visible": True, "originColor": "#000000", "enableTransform": True,
        "visibleState": True, "lockState": False, "resourceOrigin": "", "customData": {},
        "fill": {"paintType": "color", "visible": filled, "color": 0, "alpha": 1},
        "stroke": {"paintType": "color", "visible": True, "color": 0, "alpha": 1, "width": 0.1,
                   "cap": "butt", "join": "miter", "miterLimit": 4, "alignment": 0.5},
        "width": w, "height": h, "isFill": filled,
        "lineColor": 0, "fillColor": "#000000",
        "points": [], "dPath": _d(polys, filled, dx, dy), "fillRule": "nonzero",
        "graphicX": x0, "graphicY": y0, "isCompoundPath": len(polys) > 1,
    }


def build_displays(shapes, plate: tuple[float, float], origin: tuple[float, float], guide: bool,
                   nudge: tuple[float, float] = (0.0, 0.0)) -> list[dict]:
    dx, dy = origin[0] + nudge[0], origin[1] + nudge[1]
    displays: list[dict] = []
    z = 1
    group = str(uuid.uuid4())
    # Strokes merged per layer (CAD linework); filled shapes (each text, each hatch) kept separate.
    strokes: dict[str, list[Poly]] = {}
    for layer, filled, polys in shapes:
        if filled:
            displays.append(_path_display(polys, True, dx, dy, KEEP_COLOR, z, group))
            z += 1
        else:
            strokes.setdefault(layer, []).extend(polys)
    for polys in strokes.values():
        displays.append(_path_display(polys, False, dx, dy, KEEP_COLOR, z, group))
        z += 1
    if guide:
        w, h = plate
        frame = [[(0, 0), (w, 0), (w, h), (0, h), (0, 0)]]
        dx, dy = origin
        # own group: grouped with the values, xTool merges them into one "score" job
        g = _path_display(frame, False, dx, dy, GUIDE_COLOR, z, str(uuid.uuid4()))
        g["name"] = "Alignment guide (not burned)"
        displays.append(g)
    return displays


# Default machine (xTool F1 Ultra); a template .xcs in Settings overrides this.
DEFAULT_MACHINE = {"extId": "F1Ultra", "extName": "F1 Ultra", "power": [20, 20]}
DEFAULT_LASER_PLANE = {
    "material": None, "lightSourceMode": "blue", "thickness": None, "perimeter": None, "diameter": None,
    "isProcessByLayer": False, "pathPlanning": "auto", "fillPlanning": "separate", "dreedyTsp": False,
    "avoidSmokeModal": False, "scanDirection": "topToBottom",
}


def _process_entries(displays: list[dict], only_guide: bool = False) -> list:
    """Per-object processing: text/fills = fill engrave, lines = vector engrave, guide = never processed."""
    out = []
    for d in displays:
        guide = d["layerTag"] == GUIDE_COLOR
        if only_guide and not guide:
            continue  # let xTool pick its own defaults for the etched parts
        if guide:
            # entry as saved by xTool 2.7 with Output switched off; without full "data" xTool resets it
            entry = json.loads(_GUIDE_ENTRY.read_text(encoding="utf-8"))
            entry["processIgnore"] = True
            out.append([d["id"], entry])
            continue
        out.append([d["id"], {
            "isFill": d["isFill"], "type": d["type"],
            "processingType": "FILL_VECTOR_ENGRAVING" if d["isFill"] else "VECTOR_ENGRAVING",
            "data": {}, "processIgnore": guide,
        }])
    return out


def write_xcs(out: Path, shapes, plate, *, origin=(10.0, 10.0), guide=True, title="Nameplate",
              template: dict | None = None, nudge=(0.0, 0.0)) -> Path:
    canvas_id = str(uuid.uuid4())
    displays = build_displays(shapes, plate, origin, guide, nudge)
    layer_data = {KEEP_COLOR: {"name": "{Black}", "order": 1, "visible": True}}
    if guide:
        layer_data[GUIDE_COLOR] = {"name": "Alignment guide (not burned)", "order": 2, "visible": True}
    now = int(time.time() * 1000)
    machine = {**DEFAULT_MACHINE, **(template or {})}
    ext_id = machine["extId"]
    laser_plane = machine.get("laserPlane") or DEFAULT_LASER_PLANE
    doc = {
        "canvasId": canvas_id,
        "canvas": [{
            "id": canvas_id, "title": title, "layerData": layer_data, "groupData": {},
            "displays": displays,
            "extendInfo": {"version": "2.13.129", "rulerPluginData": {"rulerGuide": []},
                           "gridOptions": {"color": "normal", "isShow": True}},
        }],
        "extId": ext_id,
        "extName": machine["extName"],
        "device": {
            "id": ext_id,
            "power": machine["power"],
            "data": {"dataType": "Map", "value": [[canvas_id, {
                "mode": "LASER_PLANE", "data": {"LASER_PLANE": laser_plane},
                "displays": {"dataType": "Map", "value": _process_entries(displays, only_guide=True)},
            }]]},
        },
        "version": "2.7.22", "created": now, "modify": now, "meta": [],
        "cover": "", "minRequiredVersion": "",
    }
    out.write_text(json.dumps(doc), encoding="utf-8")
    return out


def read_template(path: str | None) -> dict | None:
    """Machine info (extId/extName/power) from an existing .xcs saved for your laser."""
    if not path or not Path(path).is_file():
        return None
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        dev = d.get("device", {})
        lp = None
        for _cid, entry in dev.get("data", {}).get("value", []):
            lp = entry.get("data", {}).get("LASER_PLANE") or lp
        t = {"extId": d.get("extId", ""), "extName": d.get("extName", ""), "power": dev.get("power", [])}
        if lp:
            t["laserPlane"] = lp
        return t if t["extId"] else None
    except (OSError, ValueError):
        return None


def write_svg(out: Path, shapes, plate, *, guide=True, nudge=(0.0, 0.0)) -> Path:
    w, h = plate
    body = []
    for _layer, filled, polys in shapes:
        fill = 'fill="#000" fill-rule="nonzero" stroke="none"' if filled else 'fill="none" stroke="#000" stroke-width="0.05"'
        body.append(f'<path {fill} d="{_d(polys, filled, nudge[0], nudge[1])}"/>')
    if guide:
        body.append(f'<rect x="0" y="0" width="{w:.4f}" height="{h:.4f}" fill="none" stroke="#f00" stroke-width="0.05"/>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.4f}mm" height="{h:.4f}mm" '
           f'viewBox="0 0 {w:.4f} {h:.4f}">\n' + "\n".join(body) + "\n</svg>\n")
    out.write_text(svg, encoding="utf-8")
    return out
