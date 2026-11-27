import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CS2LAB_DATA_DIR", str(tmp_path / "data"))
    yield tmp_path / "data"


@pytest.fixture
def ctx(isolated_data_dir):
    from services.context import AppContext
    c = AppContext.open()
    yield c
    c.close()


@pytest.fixture
def baseline_config():
    from domain.models import CS2Config, HardwareConfig, KeyConfig, MouseConfig, WootingConfig
    key = KeyConfig(actuation_mm=0.4, rapid_trigger=True, rt_press_mm=0.15, rt_release_mm=0.15)
    return HardwareConfig(
        keyboard=WootingConfig(keys={k: key for k in "WASD"}),
        mouse=MouseConfig(dpi=800, polling_hz=8000),
        cs2=CS2Config(sensitivity=1.4),
    )
