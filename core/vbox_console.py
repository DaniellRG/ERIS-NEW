"""Mouse, keyboard and screen of a lab VM through VirtualBox's COM API.

Nothing here touches the host's mouse or screen: input goes to the guest
(IMouse.PutMouseEventAbsolute, IKeyboard.PutScancodes) and the picture comes
from the VM's display. Coordinates are absolute guest pixels (0-based); the
COM call itself is 1-based, which is handled here.

Limitation: key combos use PC scancodes (layout independent for the physical
key, so "ctrl+s" works in any layout). Free text goes through
`VBoxManage controlvm keyboardputstring`, which types Unicode.
"""
from __future__ import annotations

import math
import random
import sys
import time
from contextlib import contextmanager

_LOCK_SHARED = 1
_PNG = 0x20474E50  # BitmapFormat_PNG
_BUTTONS = {"left": 1, "right": 2, "middle": 4}
_PATH_STEPS = 24
_PATH_SECONDS = 0.4
_POS: dict[str, tuple[int, int]] = {}  # last known pointer position per VM name


class VBoxConsoleError(RuntimeError):
    """The VM could not be driven (clear, user-facing message)."""


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _vbox(*args, timeout: int = 60):
    from actions.vm_lab import _vbox as run
    return run(*args, timeout=timeout)


def _dispatch():
    """The VirtualBoxClient COM object (pywin32, Windows only)."""
    if sys.platform != "win32":
        raise VBoxConsoleError("El control de la VM por COM solo existe en Windows.")
    try:
        from win32com.client import Dispatch
    except Exception as e:
        raise VBoxConsoleError(f"Falta pywin32 para controlar VirtualBox ({type(e).__name__}).") from e
    try:
        return Dispatch("VirtualBox.VirtualBoxClient")
    except Exception as e:
        raise VBoxConsoleError(f"No pude abrir VirtualBox por COM ({e}).") from e


def _vm_name(vm: str | None) -> str:
    from actions.vm_lab import _target, _unknown_vm
    target = _target({"vm": vm})
    if target is None:
        raise VBoxConsoleError(_unknown_vm({"vm": vm}))
    return target["name"]


@contextmanager
def session(vm: str | None = "windows"):
    """Console of the VM under a shared lock that is always released."""
    name = _vm_name(vm)
    client = _dispatch()
    sess = client.Session
    try:
        machine = client.VirtualBox.FindMachine(name)
        machine.LockMachine(sess, _LOCK_SHARED)
    except Exception as e:
        raise VBoxConsoleError(f"No pude abrir la VM '{name}': {e}") from e
    try:
        yield sess.Console
    finally:
        try:
            sess.UnlockMachine()
        except Exception:
            pass


def _size(console) -> tuple[int, int]:
    res = console.Display.GetScreenResolution(0)
    return int(res[0]), int(res[1])


def screen_size(vm: str | None = "windows") -> tuple[int, int]:
    with session(vm) as console:
        return _size(console)


def screenshot(vm: str | None = "windows") -> tuple[bytes, int, int]:
    """(png_bytes, width, height) of the guest screen."""
    with session(vm) as console:
        w, h = _size(console)
        try:
            data = bytes(console.Display.TakeScreenShotToArray(0, w, h, _PNG))
            if data:
                return data, w, h
        except Exception:
            pass
    return _screenshot_via_vboxmanage(vm, w, h)


def _screenshot_via_vboxmanage(vm, w: int, h: int) -> tuple[bytes, int, int]:
    from pathlib import Path
    from actions.vm_lab import vm_screenshot
    result = vm_screenshot({"vm": vm})
    path = Path(str(result.get("path") or ""))
    if not result.get("ok") or not path.is_file():
        raise VBoxConsoleError("No pude capturar la pantalla de la VM.")
    return path.read_bytes(), w, h


# ── mouse ────────────────────────────────────────────────────────────────────

def _clamp(value: float, size: int) -> int:
    return max(0, min(int(round(value)), size - 1))


def _put(console, x: int, y: int, buttons: int = 0, dz: int = 0) -> None:
    console.Mouse.PutMouseEventAbsolute(x + 1, y + 1, dz, 0, buttons)


def _eased_path(x1: float, y1: float, x2: float, y2: float, steps: int = _PATH_STEPS) -> list[tuple[int, int]]:
    """Curved, ease-in-out path from (x1,y1) to (x2,y2); the last point is exactly the target."""
    dx, dy = x2 - x1, y2 - y1
    dist = math.hypot(dx, dy)
    bend = random.uniform(-0.08, 0.08) * dist
    nx, ny = (-dy / dist, dx / dist) if dist else (0.0, 0.0)
    path = []
    for i in range(1, steps + 1):
        t = i / steps
        e = t * t * (3 - 2 * t)
        arc = math.sin(math.pi * e) * bend
        path.append((round(x1 + dx * e + nx * arc), round(y1 + dy * e + ny * arc)))
    path[-1] = (round(x2), round(y2))
    return path


def _glide(console, vm_name: str, size: tuple[int, int], x: float, y: float, buttons: int = 0) -> tuple[int, int]:
    w, h = size
    tx, ty = _clamp(x, w), _clamp(y, h)
    sx, sy = _POS.get(vm_name, (w // 2, h // 2))
    pause = _PATH_SECONDS / _PATH_STEPS
    for px, py in _eased_path(sx, sy, tx, ty):
        _put(console, _clamp(px, w), _clamp(py, h), buttons)
        _sleep(pause)
    _POS[vm_name] = (tx, ty)
    return tx, ty


def move(x: float, y: float, vm: str | None = "windows") -> tuple[int, int]:
    name = _vm_name(vm)
    with session(vm) as console:
        return _glide(console, name, _size(console), x, y)


def click(x: float, y: float, button: str = "left", double: bool = False, vm: str | None = "windows") -> None:
    mask = _BUTTONS.get(str(button).lower())
    if mask is None:
        raise VBoxConsoleError(f"Botón desconocido: {button}")
    name = _vm_name(vm)
    with session(vm) as console:
        tx, ty = _glide(console, name, _size(console), x, y)
        for _ in range(2 if double else 1):
            _put(console, tx, ty, mask)
            _sleep(0.05)
            _put(console, tx, ty, 0)
            _sleep(0.08)


def drag(x1: float, y1: float, x2: float, y2: float, vm: str | None = "windows") -> None:
    name = _vm_name(vm)
    with session(vm) as console:
        size = _size(console)
        sx, sy = _glide(console, name, size, x1, y1)
        _put(console, sx, sy, 1)
        _sleep(0.1)
        ex, ey = _glide(console, name, size, x2, y2, buttons=1)
        _sleep(0.1)
        _put(console, ex, ey, 0)


def stroke(points, vm: str | None = "windows") -> None:
    """Draw through ``points`` in one movement, with the button held all the way."""
    points = list(points)
    if len(points) < 2:
        raise VBoxConsoleError("Un trazo necesita al menos dos puntos.")
    name = _vm_name(vm)
    with session(vm) as console:
        size = _size(console)
        x, y = _glide(console, name, size, *points[0])
        _put(console, x, y, 1)
        try:
            _sleep(0.1)
            for px, py in points[1:]:
                x, y = _glide(console, name, size, px, py, buttons=1)
            _sleep(0.1)
        finally:
            _put(console, x, y, 0)


def scroll(x: float, y: float, amount: int, vm: str | None = "windows") -> None:
    """Wheel notches at (x, y); positive scrolls down, negative up."""
    name = _vm_name(vm)
    with session(vm) as console:
        tx, ty = _glide(console, name, _size(console), x, y)
        step = 1 if amount > 0 else -1
        for _ in range(abs(int(amount))):
            _put(console, tx, ty, 0, dz=step)
            _sleep(0.05)


# ── keyboard ─────────────────────────────────────────────────────────────────

_KEYS: dict[str, tuple[int, ...]] = {}  # name -> make code bytes (e0 prefix included)


def _fill_keys() -> None:
    letters = "qwertyuiop"
    for i, ch in enumerate(letters):
        _KEYS[ch] = (0x10 + i,)
    for i, ch in enumerate("asdfghjkl"):
        _KEYS[ch] = (0x1E + i,)
    for i, ch in enumerate("zxcvbnm"):
        _KEYS[ch] = (0x2C + i,)
    for i, ch in enumerate("1234567890"):
        _KEYS[ch] = (0x02 + i,)
    for i in range(10):
        _KEYS[f"f{i + 1}"] = (0x3B + i,)
    _KEYS.update({
        "f11": (0x57,), "f12": (0x58,), "escape": (0x01,), "backspace": (0x0E,), "tab": (0x0F,),
        "enter": (0x1C,), "ctrl": (0x1D,), "shift": (0x2A,), "alt": (0x38,), "space": (0x39,),
        "capslock": (0x3A,), "minus": (0x0C,), "equal": (0x0D,), "lbracket": (0x1A,),
        "rbracket": (0x1B,), "semicolon": (0x27,), "quote": (0x28,), "backtick": (0x29,),
        "backslash": (0x2B,), "comma": (0x33,), "period": (0x34,), "slash": (0x35,),
        "rshift": (0x36,), "win": (0xE0, 0x5B), "rwin": (0xE0, 0x5C), "menu": (0xE0, 0x5D),
        "up": (0xE0, 0x48), "down": (0xE0, 0x50), "left": (0xE0, 0x4B), "right": (0xE0, 0x4D),
        "home": (0xE0, 0x47), "end": (0xE0, 0x4F), "pageup": (0xE0, 0x49), "pagedown": (0xE0, 0x51),
        "insert": (0xE0, 0x52), "delete": (0xE0, 0x53), "rctrl": (0xE0, 0x1D), "ralt": (0xE0, 0x38),
    })


_fill_keys()
_ALIASES = {
    "control": "ctrl", "return": "enter", "esc": "escape", "del": "delete", "windows": "win",
    "super": "win", "meta": "win", "cmd": "win", "option": "alt", "pgup": "pageup", "pgdn": "pagedown",
    "ins": "insert", "-": "minus", "=": "equal", "[": "lbracket", "]": "rbracket", ";": "semicolon",
    "'": "quote", "`": "backtick", "\\": "backslash", ",": "comma", ".": "period", "/": "slash",
    "plus": "shift+equal", "back": "backspace", " ": "space",
}


def _parse_combo(keys: str) -> list[tuple[int, ...]]:
    names = [n.strip().lower() for n in str(keys).replace("++", "+plus").split("+") if n.strip()]
    codes = []
    for name in names:
        name = _ALIASES.get(name, name)
        for part in name.split("+"):
            if part not in _KEYS:
                raise VBoxConsoleError(f"Tecla desconocida: {part}")
            codes.append(_KEYS[part])
    if not codes:
        raise VBoxConsoleError("Falta la tecla a presionar.")
    return codes


def _release(code: tuple[int, ...]) -> list[int]:
    return list(code[:-1]) + [code[-1] | 0x80]


def press(keys: str, vm: str | None = "windows") -> None:
    """Press a key or combo ("enter", "ctrl+s", "alt+f4"): modifiers first, released in reverse."""
    codes = _parse_combo(keys)
    with session(vm) as console:
        kb = console.Keyboard
        for code in codes:
            kb.PutScancodes(list(code))
            _sleep(0.03)
        for code in reversed(codes):
            kb.PutScancodes(_release(code))
            _sleep(0.03)


def type_text(text: str, vm: str | None = "windows") -> None:
    """Type free text (Unicode) into the guest."""
    name = _vm_name(vm)
    r = _vbox("controlvm", name, "keyboardputstring", str(text))
    if r.returncode != 0:
        raise VBoxConsoleError(f"No pude escribir en la VM: {(r.stderr or '').strip()[:200]}")
