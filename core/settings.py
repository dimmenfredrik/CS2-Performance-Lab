"""Loads bundled JSON configuration files."""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from core.paths import config_dir


@lru_cache(maxsize=None)
def _load(name: str) -> dict[str, Any]:
    with open(config_dir() / name, encoding="utf-8") as f:
        return json.load(f)


def app_settings() -> dict[str, Any]:
    return _load("application_settings.json")


def hardware_profiles() -> dict[str, Any]:
    return _load("hardware_profiles.json")
