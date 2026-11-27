"""Short, consistent wording for a saved setup (v1.07): used by the Dashboard strip, the Movement Lab chip,
the Analytics profile cards and Hardware & Settings. Display only; values come from the saved configuration."""
from __future__ import annotations

import datetime as dt
from typing import Optional

from domain.models import HardwareConfig, KeyConfig


def key_line(k: KeyConfig, arrows: bool = True) -> str:
    """'0.80 mm · RT 0.60 ↓ / 0.40 ↑' (or '… · RT off')."""
    s = f"{k.actuation_mm:.2f} mm"
    if k.rapid_trigger and k.rt_press_mm is not None and k.rt_release_mm is not None:
        rt = (f"RT {k.rt_press_mm:.2f} ↓ / {k.rt_release_mm:.2f} ↑" if arrows
              else f"RT {k.rt_press_mm:.2f} / {k.rt_release_mm:.2f}")
        s += f" · {rt}" + (" · continuous" if k.continuous_rt else "")
    else:
        s += " · RT off"
    return s


def ad_line(cfg: HardwareConfig, arrows: bool = True) -> str:
    """The strafe keys: one line when A and D match, otherwise 'A … · D …' — or 'fixed actuation' for a
    standard mechanical board, which has no per-key travel to show."""
    if not cfg.keyboard.is_magnetic():
        return "fixed actuation"
    a, d = cfg.keyboard.keys["A"], cfg.keyboard.keys["D"]
    if a == d:
        return key_line(a, arrows)
    return f"A {key_line(a, arrows)}  ·  D {key_line(d, arrows)}"


def chip_line(cfg: HardwareConfig) -> str:
    """'<model> · 0.80 mm · RT 0.60 / 0.40 · 800 DPI · 680 eDPI' for the Movement Lab context chip, using the
    saved keyboard model's own name — or '<model> · fixed actuation · ...' for a standard mechanical board."""
    model = cfg.keyboard.model or "Keyboard"
    if not cfg.keyboard.is_magnetic():
        return f"{model} · fixed actuation · {cfg.edpi:g} eDPI"
    a, d = cfg.keyboard.keys["A"], cfg.keyboard.keys["D"]
    if a == d:
        keys = key_line(a, arrows=False)
    else:   # compact per-key form so the chip fits next to the session picker
        def short(k):
            rt = f" · {k.rt_press_mm:.2f}/{k.rt_release_mm:.2f}" if k.rapid_trigger and k.rt_press_mm is not None else ""
            return f"{k.actuation_mm:.2f}{rt}"
        keys = f"A {short(a)} · D {short(d)}"
    return f"{model} · {keys} · {cfg.edpi:g} eDPI"


def resolution(cfg: HardwareConfig) -> str:
    return cfg.cs2.resolution.replace("x", "×") if cfg.cs2.resolution else "—"


def active_since(db, config_id: int) -> Optional[dt.datetime]:
    row = db.query_one("SELECT MAX(created_at) AS t FROM config_events WHERE config_id = ? "
                       "AND event_type IN ('set_current', 'restored', 'created')", (config_id,))
    if not row or not row["t"]:
        row = db.query_one("SELECT MIN(created_at) AS t FROM config_events WHERE config_id = ?", (config_id,))
    if not row or not row["t"]:
        return None
    return dt.datetime.fromisoformat(row["t"]).astimezone()
