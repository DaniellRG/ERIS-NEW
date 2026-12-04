"""Windows single-instance mutex helper.

Creates a named Win32 mutex so a second ERIS process can detect that another
instance is already running. On non-Windows platforms this is a no-op.

Usage:
    handle, already_running = acquire_single_instance()
    if already_running:
        sys.exit(0)
    # keep `handle` referenced for the process lifetime so the mutex survives.
"""
from __future__ import annotations

import os

ERROR_ALREADY_EXISTS = 183
MUTEX_NAME = "ERIS_AI_SINGLE_INSTANCE_MUTEX_v2"


def acquire_single_instance(name: str = MUTEX_NAME):
    """Create a named Win32 mutex.

    Returns ``(handle, already_running)``:
      - non-Windows: ``(None, False)`` — no-op.
      - first instance: ``(handle, False)``.
      - later instance: ``(handle, True)`` — caller should exit.

    The returned handle must stay referenced for the process lifetime;
    releasing it drops the mutex and lets another instance start.
    """
    if os.name != "nt":
        return None, False

    import ctypes

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_bool,
        ctypes.c_wchar_p,
    ]
    kernel32.GetLastError.restype = ctypes.c_ulong

    handle = kernel32.CreateMutexW(None, False, name)
    already_running = bool(handle) and kernel32.GetLastError() == ERROR_ALREADY_EXISTS
    return handle, already_running
