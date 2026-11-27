"""Timing self-test: MEASURES how accurately the capture system times key events.

Method: this app presses and releases F24 (a key nothing uses) at known
intervals through Windows' SendInput, and compares the interval the capture
process measured with the interval that was actually sent.

What this covers: Windows' input pipeline, the capture process and Python.
What it cannot cover: your keyboard's own scanning and the USB link, which add
their own quantisation (about one polling interval per key event). So the real
uncertainty of a strafe measurement is this result PLUS the keyboard's.

It generates key presses, so the app refuses to run it while CS2 is running.
"""
from __future__ import annotations

import random
import subprocess
import sys
from typing import Callable, Optional, Sequence

import numpy as np

# Disabled on 16 Nov 2026 by the anti-cheat guardrail: the app never injects synthetic input
# (SendInput / keybd_event), even a key nothing uses and even with CS2 closed. Past results stay
# in the database. The physical input check (real key presses) still measures timing.
ENABLED = False
DISABLED_REASON = ("The software timing check is disabled: it works by generating synthetic key presses, "
                   "which the app no longer does under any circumstances. Use the physical input check instead.")

INTERVALS_MS = (1, 2, 3, 5, 8, 12, 20)
VK_F24 = 0x87


def analyse(sent: Sequence[tuple[int, int]], received: Sequence[tuple[bool, int]]) -> dict:
    """sent: [(t_down_us, t_up_us)] as injected. received: [(is_down, t_us)] as captured, in order."""
    pairs, pending = [], None
    for is_down, t in received:
        if is_down:
            pending = t
        elif pending is not None:
            pairs.append((pending, t))
            pending = None
    result = {"n_sent": len(sent), "n_matched": 0, "note": ""}
    if not sent:
        result["note"] = "Nothing was sent."
        return result
    if len(pairs) != len(sent):
        result["n_matched"] = len(pairs)
        result["note"] = (f"Sent {len(sent)} test presses but captured {len(pairs)}. The results can't be "
                          "matched up, so no accuracy figure is reported.")
        return result
    sent_a, got_a = np.asarray(sent, dtype=np.int64), np.asarray(pairs, dtype=np.int64)
    err = (got_a[:, 1] - got_a[:, 0]) - (sent_a[:, 1] - sent_a[:, 0])  # measured interval − sent interval
    latency = got_a - sent_a                                           # capture time − send time, same clock
    result.update(
        n_matched=len(pairs),
        mean_error_us=float(err.mean()),
        sd_error_us=float(err.std(ddof=1)) if len(err) > 1 else 0.0,
        p95_abs_error_us=float(np.percentile(np.abs(err), 95)),
        max_abs_error_us=float(np.abs(err).max()),
        mean_latency_us=float(latency.mean()),
    )
    return result


def describe(result: Optional[dict]) -> str:
    if not result:
        return "Not run yet on this PC."
    if result.get("mean_error_us") is None:
        return result.get("note") or "The self-test did not produce a result."
    return (f"{result['n_matched']} generated presses. Software-only interval error: mean {result['mean_error_us'] / 1000:+.3f} ms, "
            f"spread (SD) {result['sd_error_us'] / 1000:.3f} ms, 95% within ±{result['p95_abs_error_us'] / 1000:.3f} ms, "
            f"worst {result['max_abs_error_us'] / 1000:.3f} ms. "
            f"Mean delay from generated event to timestamp: {result['mean_latency_us'] / 1000:.3f} ms.")


def cs2_is_running() -> bool:  # pragma: no cover - Windows only
    if sys.platform != "win32":
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cs2.exe", "/NH"], capture_output=True, text=True,
                             timeout=5, creationflags=0x08000000).stdout
        return "cs2.exe" in out.lower()
    except Exception:
        return True  # can't tell → assume yes, and don't generate input


def inject(n_pairs: int = 210, should_stop: Callable[[], bool] = lambda: False) -> list[tuple[int, int]]:  # pragma: no cover
    """Press/release F24 n_pairs times. Returns [(t_down_us, t_up_us)] on the same clock the capture uses."""
    if not ENABLED:
        raise RuntimeError(DISABLED_REASON)
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ULONG_PTR = ctypes.c_size_t

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    kernel32.QueryPerformanceCounter.argtypes = [ctypes.POINTER(ctypes.c_int64)]
    kernel32.QueryPerformanceFrequency.argtypes = [ctypes.POINTER(ctypes.c_int64)]
    freq, qpc = ctypes.c_int64(), ctypes.c_int64()
    kernel32.QueryPerformanceFrequency(ctypes.byref(freq))

    def now_us() -> int:
        kernel32.QueryPerformanceCounter(ctypes.byref(qpc))
        return qpc.value * 1_000_000 // freq.value

    def send(key_up: bool) -> int:
        inp = INPUT(type=1)
        inp.u.ki = KEYBDINPUT(VK_F24, 0, 2 if key_up else 0, 0, 0)
        before = now_us()
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        return (before + now_us()) // 2

    def wait_until(t_us: int) -> None:
        while now_us() < t_us:  # busy-wait: sleeping is far too coarse for 1 ms steps
            pass

    rng = random.Random(1234)
    sent = []
    for _ in range(n_pairs):
        if should_stop():
            break
        interval_us = rng.choice(INTERVALS_MS) * 1000
        t_down = send(False)
        wait_until(t_down + interval_us)
        t_up = send(True)
        sent.append((t_down, t_up))
        wait_until(t_up + 12_000)
    return sent
