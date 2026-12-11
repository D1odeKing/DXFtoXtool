"""DWG -> DXF conversion through the ODA File Converter."""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

EXE_NAME = "ODAFileConverter.exe"


class ConvertError(RuntimeError):
    pass


def app_dir() -> Path:
    """Folder of the running exe (frozen) or of the project (source)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def find_oda(configured: str | None = None) -> Path | None:
    candidates: list[Path] = []
    if configured:
        p = Path(configured)
        candidates.append(p if p.suffix.lower() == ".exe" else p / EXE_NAME)
    base = app_dir()
    bundled = getattr(sys, "_MEIPASS", None)  # packed inside the one-file exe
    if bundled:
        candidates.append(Path(bundled) / "ODAFileConverter" / EXE_NAME)
    candidates += [base / "ODAFileConverter" / EXE_NAME, base / "vendor" / "ODAFileConverter" / EXE_NAME]
    for root in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")):
        if root:
            candidates += [Path(p) for p in glob.glob(os.path.join(root, "ODA", "*", EXE_NAME))]
    for c in candidates:
        if c.is_file():
            return c
    return None


def dwg_to_dxf(dwg: Path, oda_exe: Path) -> Path:
    """Convert one DWG to a DXF in a temp folder; returns the DXF path."""
    work = Path(tempfile.mkdtemp(prefix="nameplate_"))
    src, out = work / "in", work / "out"
    src.mkdir()
    out.mkdir()
    shutil.copy2(dwg, src / dwg.name)
    kw = {}
    if os.name == "nt":
        # ODA is a GUI app: start its window hidden so it does not flash on screen
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0  # SW_HIDE
        kw = {"startupinfo": si, "creationflags": subprocess.CREATE_NO_WINDOW}
    try:
        subprocess.run(
            [str(oda_exe), str(src), str(out), "ACAD2018", "DXF", "0", "1", dwg.name],
            check=True, timeout=120, capture_output=True, **kw,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        raise ConvertError(f"ODA File Converter failed: {exc}") from exc
    result = out / (dwg.stem + ".dxf")
    if not result.is_file():
        raise ConvertError("ODA File Converter produced no DXF (is the DWG valid?)")
    return result
