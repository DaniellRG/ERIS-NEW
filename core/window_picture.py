"""A picture of one window, as Windows draws it: also when it is behind others or unseen."""
from __future__ import annotations

import ctypes
import io


def png(hwnd: int) -> bytes:
    """The window as a PNG, or b"" when it is minimized or Windows cannot draw it."""
    try:
        from ctypes import wintypes

        from PIL import Image
        user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")  # own copies: argtypes stay private
        handle, integer = ctypes.c_void_p, ctypes.c_int
        for call, result, args in (
                (user32.GetDC, handle, [handle]), (user32.ReleaseDC, integer, [handle, handle]),
                (user32.GetClientRect, integer, [handle, handle]), (user32.PrintWindow, integer, [handle, handle, wintypes.UINT]),
                (gdi32.CreateCompatibleDC, handle, [handle]), (gdi32.DeleteDC, integer, [handle]),
                (gdi32.CreateCompatibleBitmap, handle, [handle, integer, integer]),
                (gdi32.SelectObject, handle, [handle, handle]), (gdi32.DeleteObject, integer, [handle]),
                (gdi32.GetDIBits, integer, [handle, handle, wintypes.UINT, wintypes.UINT, handle, handle, wintypes.UINT])):
            call.restype, call.argtypes = result, args
        box = wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(box))
        width, height = box.right, box.bottom
        if width <= 0 or height <= 0:
            return b""
        screen = user32.GetDC(None)
        memory = gdi32.CreateCompatibleDC(screen)
        bitmap = gdi32.CreateCompatibleBitmap(screen, width, height)
        try:
            before = gdi32.SelectObject(memory, bitmap)
            drawn = user32.PrintWindow(hwnd, memory, 3)  # client area, as the compositor has it
            gdi32.SelectObject(memory, before)
            header = (ctypes.c_int32 * 10)(40, width, -height, 1 | 32 << 16)
            pixels = ctypes.create_string_buffer(width * height * 4)
            if not drawn or not gdi32.GetDIBits(memory, bitmap, 0, height, pixels, header, 0):
                return b""
        finally:
            gdi32.DeleteObject(bitmap)
            gdi32.DeleteDC(memory)
            user32.ReleaseDC(None, screen)
        image = Image.frombuffer("RGB", (width, height), pixels, "raw", "BGRX", 0, 1)
        if not image.getbbox():
            return b""  # all black: nothing was drawn
        out = io.BytesIO()
        image.save(out, "PNG")
        return out.getvalue()
    except Exception as exc:
        print(f"[ERIS] Window picture failed: {type(exc).__name__}: {exc}")
        return b""
