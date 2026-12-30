"""Global keyboard shortcuts on Windows (RegisterHotKey + its own message loop).

``register`` starts one daemon thread per shortcut: RegisterHotKey and the
GetMessage loop must run on the same thread. The callback runs on that thread,
so GUI work must be handed to the Qt thread (``ErisUI._marshal``).
"""
from __future__ import annotations

import os
import threading

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312


def register(hotkey_id: int, mods: int, vk: int, callback, name: str = "") -> bool:
    """Start listening for the shortcut; False off Windows."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes
    label = name or f"hotkey {hotkey_id}"

    def loop():
        user32 = ctypes.windll.user32
        if not user32.RegisterHotKey(None, hotkey_id, mods, vk):
            print(f"[ERIS] Shortcut {label} is taken by another program.")
            return
        try:
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == hotkey_id:
                    try:
                        callback()
                    except Exception as exc:
                        print(f"[ERIS] Shortcut {label} failed: {exc}")
        finally:
            user32.UnregisterHotKey(None, hotkey_id)

    threading.Thread(target=loop, daemon=True, name=f"eris-hotkey-{hotkey_id}").start()
    return True
