"""Overlay, hotkey and sound settings (stored in the database's user_settings table)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields, replace

from database.database import Database

KEY = "feedback"
MODE_MINIMAL, MODE_EXPANDED = "minimal", "expanded"


@dataclass(frozen=True)
class FeedbackSettings:
    overlay_enabled: bool = False
    mode: str = MODE_MINIMAL
    x: float = 0.5            # overlay centre, as a fraction of the screen width
    y: float = 0.14           # overlay centre, as a fraction of the screen height
    scale: float = 1.0        # size multiplier (base size follows the screen height)
    opacity: float = 0.85
    compensate_stretch: bool = False   # draw 25% narrower so it looks normal on 4:3 stretched to 16:9
    hotkey_overlay: str = "Ctrl+Alt+F9"
    hotkey_monitor: str = "Ctrl+Alt+F10"
    sound_enabled: bool = False
    sound_volume: int = 35    # 0–100
    sound_on_perfect: bool = False

    def clamped(self) -> "FeedbackSettings":
        return replace(
            self,
            mode=self.mode if self.mode in (MODE_MINIMAL, MODE_EXPANDED) else MODE_MINIMAL,
            x=min(max(float(self.x), 0.0), 1.0), y=min(max(float(self.y), 0.0), 1.0),
            scale=min(max(float(self.scale), 0.5), 3.0), opacity=min(max(float(self.opacity), 0.15), 1.0),
            sound_volume=int(min(max(int(self.sound_volume), 0), 100)),
        )


def load(db: Database) -> FeedbackSettings:
    row = db.query_one("SELECT value FROM user_settings WHERE key = ?", (KEY,))
    if not row:
        return FeedbackSettings()
    try:
        data = json.loads(row["value"])
        known = {f.name for f in fields(FeedbackSettings)}
        return FeedbackSettings(**{k: v for k, v in data.items() if k in known}).clamped()
    except (ValueError, TypeError):
        return FeedbackSettings()


def save(db: Database, settings: FeedbackSettings) -> None:
    db.execute(
        "INSERT INTO user_settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (KEY, json.dumps(asdict(settings.clamped()))),
    )
