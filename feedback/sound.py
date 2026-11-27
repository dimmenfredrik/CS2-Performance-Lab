"""Optional sound cues. Completely separate from the monitoring engine: this only
listens to its results. Off by default.

Three short, soft tones, generated once as small WAV files in the data folder:
    late release  → low tone
    early release → high tone
    perfect       → very short tick (only if enabled)
Playback uses Windows' own PlaySound, asynchronously, so it never blocks.
"""
from __future__ import annotations

import logging
import sys
import wave
from pathlib import Path

import numpy as np

from core.paths import data_dir
from monitoring.classify import EARLY, LATE, PERFECT

log = logging.getLogger(__name__)

RATE = 44100
TONES = {LATE: (330.0, 0.075), EARLY: (880.0, 0.075), PERFECT: (1320.0, 0.030)}  # (Hz, seconds)


def sound_dir() -> Path:
    p = data_dir() / "sounds"
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_tone(path: Path, freq: float, seconds: float, volume: int) -> None:
    n = int(RATE * seconds)
    t = np.arange(n) / RATE
    fade = max(1, int(RATE * 0.008))
    envelope = np.ones(n)
    envelope[:fade] = np.linspace(0, 1, fade)
    envelope[-fade:] = np.linspace(1, 0, fade)
    amplitude = 0.6 * (max(0, min(100, volume)) / 100) ** 2  # squared: the slider feels even to the ear
    samples = (np.sin(2 * np.pi * freq * t) * envelope * amplitude * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.tobytes())


class SoundFeedback:
    def __init__(self):
        self.enabled = False
        self.on_perfect = False
        self._volume = None
        self._files: dict[str, Path] = {}

    def configure(self, enabled: bool, volume: int, on_perfect: bool) -> None:
        self.enabled, self.on_perfect = enabled, on_perfect
        if enabled and volume != self._volume:
            try:
                for cls, (freq, seconds) in TONES.items():
                    path = sound_dir() / f"{cls}.wav"
                    write_tone(path, freq, seconds, volume)
                    self._files[cls] = path
                self._volume = volume
            except OSError:
                log.exception("Could not write the sound files; sound cues are off")
                self.enabled = False

    def play(self, cls: str) -> None:
        if not self.enabled or cls not in self._files or (cls == PERFECT and not self.on_perfect):
            return
        if sys.platform != "win32":
            return
        try:  # pragma: no cover - Windows only
            import winsound
            winsound.PlaySound(str(self._files[cls]),
                               winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except Exception:
            log.exception("Playing a sound cue failed; sound cues are off")
            self.enabled = False
