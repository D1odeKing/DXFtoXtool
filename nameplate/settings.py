"""Profiles and settings, stored as JSON in %APPDATA%\\DXFtoXtool\\settings.json."""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path


def settings_path() -> Path:
    root = Path(os.environ.get("APPDATA", Path.home()))
    base = root / "DXFtoXtool"
    base.mkdir(parents=True, exist_ok=True)
    path = base / "settings.json"
    old = root / "NameplateToXtool" / "settings.json"  # name used before the rename
    if not path.exists() and old.exists():
        shutil.copy2(old, path)
    return path


@dataclass
class Profile:
    name: str
    layers: list[str] = field(default_factory=list)   # layers to KEEP
    units: str = "in"                                  # used when the drawing has no units
    guide: bool = True                                 # add the plate frame as alignment guide
    match: str = ""                                    # auto-pick when the file name contains this
    nudge_x: float = 0.0                               # mm, + = right; moves etched parts, not the guide
    nudge_y: float = 0.0                               # mm, + = down


@dataclass
class Settings:
    profiles: list[Profile] = field(default_factory=list)
    last_profile: str = ""
    converter_path: str = ""      # blank: bundled LibreDWG dwg2dxf
    fonts_dir: str = ""
    output_dir: str = ""          # empty: next to the source drawing
    template_xcs: str = ""        # optional .xcs saved for your laser (machine type)
    open_in_xtool: bool = True

    def profile(self, name: str) -> Profile | None:
        return next((p for p in self.profiles if p.name == name), None)

    def match_profile(self, filename: str) -> Profile | None:
        low = filename.lower()
        hits = [p for p in self.profiles if p.match and p.match.lower() in low]
        return max(hits, key=lambda p: len(p.match)) if hits else None

    def upsert(self, prof: Profile) -> None:
        self.profiles = [p for p in self.profiles if p.name != prof.name] + [prof]
        self.profiles.sort(key=lambda p: p.name.lower())

    def delete(self, name: str) -> None:
        self.profiles = [p for p in self.profiles if p.name != name]


def load(path: Path | None = None) -> Settings:
    path = path or settings_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings(profiles=[Profile("Values only (Characters)", ["Characters"])],
                        last_profile="Values only (Characters)")
    profs = [Profile(**{k: v for k, v in p.items() if k in Profile.__dataclass_fields__})
             for p in raw.pop("profiles", [])]
    known = {k: v for k, v in raw.items() if k in Settings.__dataclass_fields__}
    return Settings(profiles=profs, **known)


def save(s: Settings, path: Path | None = None) -> None:
    path = path or settings_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(s), indent=2), encoding="utf-8")
    tmp.replace(path)
