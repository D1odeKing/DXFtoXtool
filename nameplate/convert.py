"""DWG -> DXF conversion with LibreDWG's dwg2dxf (GNU, GPL-3.0), bundled inside the exe."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

EXE_NAME = "dwg2dxf.exe"


class ConvertError(RuntimeError):
    pass


def app_dir() -> Path:
    """Folder of the running exe (frozen) or of the project (source)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def find_converter(configured: str | None = None) -> Path | None:
    candidates: list[Path] = []
    if configured:
        p = Path(configured)
        candidates.append(p if p.suffix.lower() == ".exe" else p / EXE_NAME)
    bundled = getattr(sys, "_MEIPASS", None)  # packed inside the one-file exe
    if bundled:
        candidates.append(Path(bundled) / "libredwg" / EXE_NAME)
    base = app_dir()
    candidates += [base / "libredwg" / EXE_NAME, base / "vendor" / "libredwg" / EXE_NAME]
    for c in candidates:
        if c.is_file():
            return c
    found = shutil.which(EXE_NAME)
    return Path(found) if found else None


def dwg_to_dxf(dwg: Path, converter: Path) -> Path:
    """Convert one DWG to a DXF in a new temp folder; returns the DXF path (caller removes work dir)."""
    work = Path(tempfile.mkdtemp(prefix="dxftoxtool_"))
    src, out = work / "in", work / "out"
    src.mkdir()
    out.mkdir()
    shutil.copy2(dwg, src / "drawing.dwg")  # plain name: avoids codepage trouble with odd file names
    result = out / (dwg.stem + ".dxf")
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        proc = subprocess.run(
            [str(converter), "-y", "-o", str(result), str(src / "drawing.dwg")],
            timeout=120, capture_output=True, text=True, errors="replace", **kw,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        raise ConvertError(f"The DWG reader failed to run: {exc}") from exc
    if not result.is_file() or result.stat().st_size == 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        raise ConvertError("The DWG reader couldn't read this drawing."
                           + ("\n" + "\n".join(detail) if detail else ""))
    return result
