"""Keyboard + Mouse1 capture process (Windows Raw Input, background listener).

Runs in its OWN process so that nothing else (interface, database, charts) can
delay the moment a key or click event is timestamped. It only LISTENS: Raw Input
with RIDEV_INPUTSINK receives a copy of each event. It is not a hook, it is not
in the input path, and it cannot delay or change what CS2 receives.

Only W, A, S, D (by physical key position), F24 (used by the timing self-test),
and the left mouse button (Mouse1, used only for the estimated early-shot
signal — see monitoring/early_shot.py) are forwarded. No mouse movement and no
other button is read or sent anywhere; every other key is dropped here and
never leaves this process.

Messages sent to the parent over the pipe:
    ("ready", pid, qpc_frequency, t_us)   capture is running
    ("key", code, is_down, t_us)          t_us = QueryPerformanceCounter in microseconds
                                           code is "W"/"A"/"S"/"D"/"F24"/"MOUSE1"
    ("error", text)
"""
from __future__ import annotations

import sys

# Scan codes (set 1) = physical key positions, so this works on any layout.
SCAN_TO_CODE = {0x11: "W", 0x1E: "A", 0x1F: "S", 0x20: "D"}
VK_F24 = 0x87


def run(conn, stop_event) -> None:  # pragma: no cover - Windows only, exercised on the user's PC
    """Process entry point."""
    try:
        _run(conn, stop_event)
    except Exception as e:  # report instead of dying silently
        try:
            conn.send(("error", f"{type(e).__name__}: {e}"))
        except Exception:
            pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _run(conn, stop_event) -> None:  # pragma: no cover
    if sys.platform != "win32":
        conn.send(("error", "Keyboard capture needs Windows"))
        return

    import ctypes
    import multiprocessing
    import os
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HANDLE),
                    ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HANDLE),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

    class RAWINPUTDEVICE(ctypes.Structure):
        _fields_ = [("usUsagePage", wintypes.USHORT), ("usUsage", wintypes.USHORT),
                    ("dwFlags", wintypes.DWORD), ("hwndTarget", wintypes.HWND)]

    class RAWINPUTHEADER(ctypes.Structure):
        _fields_ = [("dwType", wintypes.DWORD), ("dwSize", wintypes.DWORD),
                    ("hDevice", wintypes.HANDLE), ("wParam", wintypes.WPARAM)]

    class RAWKEYBOARD(ctypes.Structure):
        _fields_ = [("MakeCode", wintypes.USHORT), ("Flags", wintypes.USHORT), ("Reserved", wintypes.USHORT),
                    ("VKey", wintypes.USHORT), ("Message", wintypes.UINT), ("ExtraInformation", wintypes.ULONG)]

    class RAWINPUT_KEYBOARD(ctypes.Structure):
        _fields_ = [("header", RAWINPUTHEADER), ("keyboard", RAWKEYBOARD)]

    # RAWMOUSE's usButtonFlags/usButtonData overlay a ULONG (ulButtons) in the real struct; the
    # explicit 2-byte pad below reproduces that layout without needing a ctypes union. Only the
    # button flags are read — no movement field here is used for anything.
    class RAWMOUSE(ctypes.Structure):
        _fields_ = [("usFlags", wintypes.USHORT), ("_pad", wintypes.USHORT),
                    ("usButtonFlags", wintypes.USHORT), ("usButtonData", wintypes.USHORT),
                    ("ulRawButtons", wintypes.ULONG), ("lLastX", wintypes.LONG), ("lLastY", wintypes.LONG),
                    ("ulExtraInformation", wintypes.ULONG)]

    class RAWINPUT_MOUSE(ctypes.Structure):
        _fields_ = [("header", RAWINPUTHEADER), ("mouse", RAWMOUSE)]

    WM_INPUT, WM_TIMER = 0x00FF, 0x0113
    RIDEV_INPUTSINK, RID_INPUT = 0x00000100, 0x10000003
    RIM_TYPEMOUSE, RIM_TYPEKEYBOARD = 0, 1
    RI_KEY_BREAK, RI_KEY_E0, RI_KEY_E1 = 1, 2, 4
    RI_MOUSE_LEFT_BUTTON_DOWN, RI_MOUSE_LEFT_BUTTON_UP = 0x0001, 0x0002
    HWND_MESSAGE = wintypes.HWND(-3)
    ABOVE_NORMAL_PRIORITY_CLASS, THREAD_PRIORITY_HIGHEST = 0x00008000, 2

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.RegisterClassW.restype = wintypes.ATOM
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                       wintypes.HANDLE, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wintypes.UINT, wintypes.UINT]
    user32.RegisterRawInputDevices.restype = wintypes.BOOL
    user32.GetRawInputData.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPVOID,
                                       ctypes.POINTER(wintypes.UINT), wintypes.UINT]
    user32.GetRawInputData.restype = wintypes.UINT
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = ctypes.c_int
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = LRESULT
    user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, wintypes.LPVOID]
    user32.SetTimer.restype = ctypes.c_size_t
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    kernel32.QueryPerformanceCounter.argtypes = [ctypes.POINTER(ctypes.c_int64)]
    kernel32.QueryPerformanceFrequency.argtypes = [ctypes.POINTER(ctypes.c_int64)]
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.GetCurrentThread.restype = wintypes.HANDLE
    kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.SetThreadPriority.argtypes = [wintypes.HANDLE, ctypes.c_int]

    # Slightly raised priority: this process sleeps until a key event arrives and then
    # does a few microseconds of work, so it does not compete with the game.
    kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), ABOVE_NORMAL_PRIORITY_CLASS)
    kernel32.SetThreadPriority(kernel32.GetCurrentThread(), THREAD_PRIORITY_HIGHEST)

    freq = ctypes.c_int64()
    kernel32.QueryPerformanceFrequency(ctypes.byref(freq))
    freq = freq.value
    qpc = ctypes.c_int64()

    def now_us() -> int:
        kernel32.QueryPerformanceCounter(ctypes.byref(qpc))
        return qpc.value * 1_000_000 // freq

    wndproc = WNDPROC(lambda hwnd, msg, wp, lp: user32.DefWindowProcW(hwnd, msg, wp, lp))
    hinst = kernel32.GetModuleHandleW(None)
    cls = WNDCLASSW()
    cls.lpfnWndProc = wndproc
    cls.hInstance = hinst
    cls.lpszClassName = f"CS2LabCapture{os.getpid()}"
    if not user32.RegisterClassW(ctypes.byref(cls)):
        raise ctypes.WinError(ctypes.get_last_error())
    hwnd = user32.CreateWindowExW(0, cls.lpszClassName, "CS2 Performance Lab capture", 0, 0, 0, 0, 0,
                                  HWND_MESSAGE, None, hinst, None)
    if not hwnd:
        raise ctypes.WinError(ctypes.get_last_error())

    rid = (RAWINPUTDEVICE * 2)(
        RAWINPUTDEVICE(0x01, 0x06, RIDEV_INPUTSINK, hwnd),  # generic desktop / keyboard
        RAWINPUTDEVICE(0x01, 0x02, RIDEV_INPUTSINK, hwnd),  # generic desktop / mouse (Mouse1 only, used)
    )
    if not user32.RegisterRawInputDevices(rid, 2, ctypes.sizeof(RAWINPUTDEVICE)):
        raise ctypes.WinError(ctypes.get_last_error())

    user32.SetTimer(hwnd, 1, 250, None)  # wake 4×/s to check whether we should stop
    parent = multiprocessing.parent_process()

    buf = ctypes.create_string_buffer(256)
    header_size = ctypes.sizeof(RAWINPUTHEADER)
    min_size = min(ctypes.sizeof(RAWINPUT_KEYBOARD), ctypes.sizeof(RAWINPUT_MOUSE))
    size = wintypes.UINT()
    msg = wintypes.MSG()
    conn.send(("ready", os.getpid(), freq, now_us()))

    while True:
        r = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
        if r == 0 or r == -1:
            break
        if msg.message == WM_INPUT:
            t_us = now_us()  # timestamp first, before any other work
            size.value = ctypes.sizeof(buf)
            n = user32.GetRawInputData(wintypes.HANDLE(msg.lParam), RID_INPUT, buf, ctypes.byref(size), header_size)
            if n != 0xFFFFFFFF and n >= min_size:
                dwType = RAWINPUTHEADER.from_buffer(buf).dwType
                if dwType == RIM_TYPEKEYBOARD and n >= ctypes.sizeof(RAWINPUT_KEYBOARD):
                    kb = RAWINPUT_KEYBOARD.from_buffer(buf).keyboard
                    code = None
                    if kb.VKey == VK_F24:
                        code = "F24"
                    elif not kb.Flags & (RI_KEY_E0 | RI_KEY_E1):
                        code = SCAN_TO_CODE.get(kb.MakeCode)
                    if code is not None:
                        conn.send(("key", code, not kb.Flags & RI_KEY_BREAK, t_us))
                elif dwType == RIM_TYPEMOUSE and n >= ctypes.sizeof(RAWINPUT_MOUSE):
                    bf = RAWINPUT_MOUSE.from_buffer(buf).mouse.usButtonFlags
                    if bf & RI_MOUSE_LEFT_BUTTON_DOWN:
                        conn.send(("key", "MOUSE1", True, t_us))
                    elif bf & RI_MOUSE_LEFT_BUTTON_UP:
                        conn.send(("key", "MOUSE1", False, t_us))
        elif msg.message == WM_TIMER:
            if stop_event.is_set() or (parent is not None and not parent.is_alive()):
                break
        user32.DispatchMessageW(ctypes.byref(msg))

    user32.DestroyWindow(hwnd)
