"""Pure data models for hardware/game configurations.

A HardwareConfig is an immutable snapshot of every setting that can influence a
result. Its `content_hash` covers only the settings (not the name or notes), so
saving identical settings twice yields the same configuration record, and any
change — however small — yields a new one. That is what lets the analytics
attribute every trial to exactly one configuration.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Optional

from core.settings import hardware_profiles

MOVEMENT_KEYS = ("W", "A", "S", "D")


class ValidationError(ValueError):
    pass


def _check_range(label: str, value: float, spec: dict[str, Any]) -> None:
    if value is None:
        raise ValidationError(f"{label} is required")
    if not (spec["min"] - 1e-9 <= value <= spec["max"] + 1e-9):
        raise ValidationError(f"{label} = {value} is outside the allowed range {spec['min']}–{spec['max']}")


@dataclass(frozen=True)
class KeyConfig:
    actuation_mm: float = 2.0
    rapid_trigger: bool = False
    rt_press_mm: Optional[float] = None    # press sensitivity (re-actuate after this much downward travel)
    rt_release_mm: Optional[float] = None  # release sensitivity (de-actuate after this much upward travel)
    continuous_rt: bool = False

    def validate(self, key: str) -> None:
        spec = hardware_profiles()["keyboard"]
        _check_range(f"{key} actuation", self.actuation_mm, spec["actuation_mm"])
        if self.rapid_trigger:
            rt = spec["rapid_trigger_sensitivity_mm"]
            _check_range(f"{key} RT press sensitivity", self.rt_press_mm, rt)
            _check_range(f"{key} RT release sensitivity", self.rt_release_mm, rt)

    def summary(self) -> str:
        s = f"{self.actuation_mm:.2f} mm"
        if self.rapid_trigger:
            s += f" · RT {self.rt_press_mm:.2f}/{self.rt_release_mm:.2f}"
            if self.continuous_rt:
                s += " cont."
        else:
            s += " · RT off"
        return s


@dataclass(frozen=True)
class WootingConfig:
    keys: dict[str, KeyConfig] = field(default_factory=lambda: {k: KeyConfig() for k in MOVEMENT_KEYS})
    onboard_profile: Optional[int] = None  # which on-board profile slot holds this config, if any
    firmware: str = ""
    model: str = "Wooting 60HE+"           # free text — a label only, nothing here validates against it
    switch_type: str = "magnetic"          # "magnetic" (Hall Effect / adjustable-travel) or "mechanical"
                                           # (fixed-actuation switches — no per-key travel or Rapid Trigger)
    split_rt: bool = True                  # False: driver only exposes one RT slider — press and release are
                                           # kept identical in the editor rather than set independently
    socd_active: bool = False              # metadata only: SOCD/Snap Tap was on for this setup, so its sessions
                                           # are tagged rather than silently treated as ordinary counter-strafing

    def is_magnetic(self) -> bool:
        return self.switch_type != "mechanical"

    def validate(self) -> None:
        missing = [k for k in MOVEMENT_KEYS if k not in self.keys]
        if missing:
            raise ValidationError(f"Missing key settings for {', '.join(missing)}")
        if self.is_magnetic():   # a standard mechanical board has no travel/RT values to range-check
            for k in MOVEMENT_KEYS:
                self.keys[k].validate(k)

    def is_uniform(self) -> bool:
        first = self.keys["W"]
        return all(self.keys[k] == first for k in MOVEMENT_KEYS)

    def summary(self) -> str:
        if not self.is_magnetic():
            return f"{self.model or 'Standard mechanical'} · fixed actuation"
        if self.is_uniform():
            return "WASD " + self.keys["W"].summary()
        return " | ".join(f"{k} {self.keys[k].summary()}" for k in MOVEMENT_KEYS)


@dataclass(frozen=True)
class MouseConfig:
    dpi: int = 800
    polling_hz: int = 8000
    firmware: str = ""
    motion_sync: Optional[bool] = None
    lift_off_distance: str = "unknown"
    angle_snapping: Optional[bool] = None
    debounce_ms: Optional[float] = None
    windows_pointer_speed: Optional[int] = None  # 1–20 slider position (10 = default); CS2 raw input ignores it
    enhance_pointer_precision: Optional[bool] = None
    model: str = "Endgame Gear OP1 8K V2"   # free text — a label only, nothing here validates against it

    def validate(self) -> None:
        spec = hardware_profiles()["mouse"]
        _check_range("DPI", self.dpi, spec["dpi"])
        if self.polling_hz not in spec["polling_rates_hz"]:
            raise ValidationError(f"Polling rate {self.polling_hz} Hz is not one of {spec['polling_rates_hz']}")
        if self.debounce_ms is not None and not (0 <= self.debounce_ms <= 50):
            raise ValidationError("Debounce must be between 0 and 50 ms")
        if self.windows_pointer_speed is not None and not (1 <= self.windows_pointer_speed <= 20):
            raise ValidationError("Windows pointer speed must be between 1 and 20")


@dataclass(frozen=True)
class CS2Config:
    sensitivity: float = 1.25
    zoom_sensitivity_ratio: float = 1.0
    m_yaw: float = 0.022
    resolution: str = ""

    def validate(self) -> None:
        _check_range("CS2 sensitivity", self.sensitivity, hardware_profiles()["cs2"]["sensitivity"])
        if not (0.01 <= self.zoom_sensitivity_ratio <= 3):
            raise ValidationError("zoom_sensitivity_ratio must be between 0.01 and 3")


@dataclass(frozen=True)
class HardwareConfig:
    keyboard: WootingConfig = field(default_factory=WootingConfig)
    mouse: MouseConfig = field(default_factory=MouseConfig)
    cs2: CS2Config = field(default_factory=CS2Config)

    def validate(self) -> None:
        self.keyboard.validate()
        self.mouse.validate()
        self.cs2.validate()

    # ---- serialisation -------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def canonical_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.canonical_json().encode()).hexdigest()[:16]

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "HardwareConfig":
        kb = d.get("keyboard", {})
        keys = {k: KeyConfig(**v) for k, v in kb.get("keys", {}).items()}
        # every other WootingConfig field round-trips via **kwargs (not hand-listed) so a future field never
        # needs a matching edit here to survive a save/reload — an earlier hand-listed version of this silently
        # dropped new fields twice before this fix.
        kb_kwargs = {k: v for k, v in kb.items() if k != "keys"}
        return HardwareConfig(
            keyboard=WootingConfig(keys=keys, **kb_kwargs),
            mouse=MouseConfig(**d.get("mouse", {})),
            cs2=CS2Config(**d.get("cs2", {})),
        )

    @staticmethod
    def from_json(s: str) -> "HardwareConfig":
        return HardwareConfig.from_dict(json.loads(s))

    # ---- derived values ------------------------------------------------
    @property
    def label(self) -> str:
        """Readable name from the key values, e.g. '0.35mm · RT 0.70/0.40 · 600 eDPI'."""
        kb = self.keyboard
        if kb.is_uniform():
            k = kb.keys["W"]
            keys = f"{k.actuation_mm:.2f}mm · " + (f"RT {k.rt_press_mm:.2f}/{k.rt_release_mm:.2f}"
                                                   if k.rapid_trigger else "RT off")
        else:
            keys = "Per-key"
        return f"{keys} · {self.edpi:g} eDPI"

    @property
    def edpi(self) -> float:
        return self.cs2.sensitivity * self.mouse.dpi

    @property
    def cm_per_360(self) -> float:
        """Physical mouse travel for a full turn: 360° / (sens × m_yaw × DPI) inches → cm."""
        counts_per_360 = 360.0 / (self.cs2.sensitivity * self.cs2.m_yaw)
        return counts_per_360 / self.mouse.dpi * 2.54

    def with_changes(self, *, keyboard=None, mouse=None, cs2=None) -> "HardwareConfig":
        return replace(self, keyboard=keyboard or self.keyboard, mouse=mouse or self.mouse, cs2=cs2 or self.cs2)

    def diff(self, other: "HardwareConfig") -> list[str]:
        """Human-readable list of settings that differ from `other`."""
        a, b = _flatten(self.to_dict()), _flatten(other.to_dict())
        return [f"{k}: {b.get(k)} → {a.get(k)}" for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]


def _flatten(d: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(_flatten(v, key + "."))
        else:
            out[key] = v
    return out
