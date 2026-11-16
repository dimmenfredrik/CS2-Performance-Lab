"""Read-only detection of CS2 settings from the user's config files.

CS2 stores per-account convars (including `sensitivity`) in
  <Steam>/userdata/<account id>/730/remote/cfg/cs2_user_convars_0_slot0.vcfg
(older installs: .../730/local/cfg/). This module only READS those files.
It never writes them: CS2 overwrites them while running, and editing them is
not needed — Milestone 4 changes sensitivity through a separate exec cfg that
you run yourself from the console.
"""
from __future__ import annotations

import logging
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional

log = logging.getLogger(__name__)

_CONVAR_RE = re.compile(r'"(?P<name>[A-Za-z0-9_]+)"\s+"(?P<value>[^"]*)"')
VCFG_GLOBS = ("730/remote/cfg/cs2_user_convars*.vcfg", "730/local/cfg/cs2_user_convars*.vcfg",
              "730/remote/cs2_user_convars*.vcfg")


@dataclass(frozen=True)
class DetectedSettings:
    path: Path
    account_id: str
    modified: datetime
    sensitivity: Optional[float]
    zoom_sensitivity_ratio: Optional[float]


def parse_convars(text: str) -> dict[str, str]:
    return {m.group("name"): m.group("value") for m in _CONVAR_RE.finditer(text)}


def _float(v: Optional[str]) -> Optional[float]:
    try:
        return float(v) if v is not None else None
    except ValueError:
        return None


def steam_roots() -> list[Path]:
    roots: list[Path] = []
    if sys.platform == "win32":
        try:
            import winreg  # type: ignore
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                roots.append(Path(winreg.QueryValueEx(k, "SteamPath")[0]))
        except OSError:
            pass
        for env in ("ProgramFiles(x86)", "ProgramFiles"):
            if os.environ.get(env):
                roots.append(Path(os.environ[env]) / "Steam")
    else:
        roots += [Path.home() / ".steam" / "steam", Path.home() / ".local" / "share" / "Steam"]
    seen, unique = set(), []
    for r in roots:
        key = str(r).lower()
        if key not in seen and r.exists():
            seen.add(key)
            unique.append(r)
    return unique


def detect(roots: Iterable[Path] | None = None) -> list[DetectedSettings]:
    """Find every CS2 user-convar file, newest first."""
    found: list[DetectedSettings] = []
    for root in roots if roots is not None else steam_roots():
        userdata = Path(root) / "userdata"
        if not userdata.is_dir():
            continue
        for account in userdata.iterdir():
            if not account.is_dir():
                continue
            for pattern in VCFG_GLOBS:
                for path in account.glob(pattern):
                    try:
                        convars = parse_convars(path.read_text(encoding="utf-8", errors="replace"))
                    except OSError as e:
                        log.warning("Could not read %s: %s", path, e)
                        continue
                    found.append(DetectedSettings(
                        path=path, account_id=account.name,
                        modified=datetime.fromtimestamp(path.stat().st_mtime),
                        sensitivity=_float(convars.get("sensitivity")),
                        zoom_sensitivity_ratio=_float(convars.get("zoom_sensitivity_ratio")),
                    ))
    found.sort(key=lambda d: d.modified, reverse=True)
    return found
