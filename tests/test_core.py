import json
import os
from pathlib import Path

import pytest

from nameplate import convert, render, settings, xcs

# Integration tests need real nameplate drawings (not included in the repo):
# set NAMEPLATE_SAMPLES to a folder of .dwg files whose values are on a "Characters" layer.
_SAMPLE_DIR = os.environ.get("NAMEPLATE_SAMPLES")
SAMPLES = sorted(Path(_SAMPLE_DIR).glob("*.dwg")) if _SAMPLE_DIR else []
needs = pytest.mark.skipif(not SAMPLES or not convert.find_converter(), reason="NAMEPLATE_SAMPLES / dwg2dxf not available")


@pytest.fixture(scope="module")
def drawing(tmp_path_factory):
    dwg = SAMPLES[-1]
    return render.load(dwg, dxf_path=convert.dwg_to_dxf(dwg, convert.find_converter()))


@needs
def test_layers_and_exact_plate_size(drawing):
    assert drawing.layers == ["0", "Characters"]
    w, h = drawing.size("in")
    assert w == pytest.approx(152.4, abs=0.01) and h == pytest.approx(152.4, abs=0.01)


@needs
def test_layer_filter_keeps_only_values(drawing):
    shapes, _ = drawing.to_mm("in", {"Characters"})
    assert shapes and all(layer == "Characters" for layer, _, _ in shapes)
    assert len(shapes) == 12  # 11 TEXT + 1 MTEXT


@needs
def test_positions_match_cad(drawing):
    # model MTEXT inserted at x=-25.31in; drawing left edge -26.798in -> ~37.8mm from plate edge
    shapes, _ = drawing.to_mm("in", {"Characters"})
    left = min(x for _, _, polys in shapes for p in polys for x, _ in p)
    assert 37.0 < left < 39.5


@needs
def test_xcs_roundtrip(drawing, tmp_path):
    shapes, plate = drawing.to_mm("in", {"Characters"})
    out = xcs.write_xcs(tmp_path / "t.xcs", shapes, plate, origin=(10, 10), guide=True)
    doc = json.loads(out.read_text(encoding="utf-8"))
    disp = doc["canvas"][0]["displays"]
    guide = disp[-1]
    assert (guide["x"], guide["y"]) == (10, 10)
    assert guide["width"] == pytest.approx(152.4, abs=0.01)
    assert len({d["groupTag"] for d in disp[:-1]}) == 1
    for d in disp:
        assert d["scale"] == {"x": 1, "y": 1} and d["x"] == d["graphicX"]


def test_svg_has_mm_size(tmp_path):
    shapes = [("L", True, [[(0, 0), (10, 0), (10, 5)]])]
    out = xcs.write_svg(tmp_path / "t.svg", shapes, (152.4, 152.4))
    assert 'width="152.4000mm"' in out.read_text()


def test_profiles_roundtrip_and_match(tmp_path):
    p = tmp_path / "s.json"
    s = settings.Settings()
    s.upsert(settings.Profile("ABC", ["Characters"], match="ABC-100"))
    s.upsert(settings.Profile("Generic", ["Characters"], match="JOB"))
    settings.save(s, p)
    s2 = settings.load(p)
    assert s2.profile("ABC").layers == ["Characters"]
    assert s2.match_profile("JOB 1001 ABC-100 Nameplate.dwg").name == "ABC"
    assert s2.match_profile("JOB 1002 Nameplate.dwg").name == "Generic"


def test_nudge_moves_values_not_guide(tmp_path):
    shapes = [("Characters", True, [[(10, 10), (20, 10), (20, 15)]])]
    doc = json.loads(xcs.write_xcs(tmp_path / "n.xcs", shapes, (152.4, 152.4), origin=(10, 10),
                                   nudge=(1.5, -2.0)).read_text(encoding="utf-8"))
    val, guide = doc["canvas"][0]["displays"]
    assert (val["x"], val["y"]) == (21.5, 18.0)
    assert (guide["x"], guide["y"]) == (10, 10)
    entries = dict(doc["device"]["data"]["value"][0][1]["displays"]["value"])
    assert entries[guide["id"]]["processIgnore"] is True


def test_normalize_libredwg_quirks():
    import ezdxf
    from ezdxf.entities.mtext import MTextColumns
    doc = ezdxf.new()
    msp = doc.modelspace()
    h = msp.add_hatch()
    h.set_solid_fill()
    h.dxf.pattern_name = "SOLID,_O"
    m = msp.add_mtext("x")
    cols = MTextColumns()
    cols.column_type, cols.count = 0, 1  # LibreDWG's empty "no columns" placeholder
    m._columns = cols
    render._normalize(msp)
    assert h.dxf.pattern_name == "SOLID"
    assert not m.has_columns
