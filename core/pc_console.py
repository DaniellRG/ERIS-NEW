"""The owner's real screen, mouse and keyboard for computer_use (Windows only).

Same calls as core.vbox_console (screenshot, move, click, drag, scroll,
press, type_text; a ``vm`` keyword is accepted and ignored), with three
safety stops the VM does not need:

* the owner moves the mouse to a corner of any monitor -> stop;
* the owner moves the mouse while ERIS drives it -> stop, the owner keeps it;
* the focused field is a password field (or cannot be checked) -> no typing.

Points are pixels of the primary monitor, the one ``screenshot`` captures.
"""
from __future__ import annotations

import io
import math
import time

_CORNER_PX = 8          # this close to a screen corner means "stop"
_TAKEOVER_PX = 30       # the cursor moved this far from where ERIS left it
_GLIDE_STEPS = 24
_GLIDE_PAUSE = 0.008
_TYPE_CHUNK = 20        # characters typed between two safety checks
# Keys that never put text into a field. Anything else (characters, space, numpad,
# AltGr = ctrl+alt combos, pastes, redo/undo) counts as writing in a password field.
_SAFE_KEYS = ({"enter", "tab", "esc", "up", "down", "left", "right", "home", "end", "pageup", "pagedown",
               "backspace", "delete", "capslock", "numlock", "printscreen", "shift", "shiftleft", "shiftright",
               "ctrl", "ctrlleft", "ctrlright", "alt", "altleft", "altright", "winleft", "winright", "apps"}
              | {f"f{i}" for i in range(1, 25)})
_CTRL = {"ctrl", "ctrlleft", "ctrlright"}
_ALT = {"alt", "altleft", "altright"}
_CTRL_WRITES = {"v", "y", "z"}  # paste, redo, undo can put text back
_NO_TYPING = "No escribo ahí: es un campo de contraseña o no pude comprobar que no lo sea."
_KEY_ALIASES = {"win": "winleft", "windows": "winleft", "super": "winleft", "control": "ctrl",
                "return": "enter", "escape": "esc", "del": "delete", "pgup": "pageup",
                "pgdn": "pagedown", "ins": "insert", "spacebar": "space"}
_BUTTONS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}
_WHEEL, _WHEEL_DELTA = 0x0800, 120

_last_pos: tuple[int, int] | None = None  # where ERIS last left the cursor


class PCConsoleError(Exception):
    """The PC could not be driven, or the owner stopped it."""


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


# ── platform seams (replaced in tests) ───────────────────────────────────────

def _dpi_aware() -> None:
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _monitors() -> list[dict]:
    import mss
    _dpi_aware()
    with mss.mss() as sct:
        return list(sct.monitors)


def _monitor() -> tuple[int, int, int, int]:
    """(left, top, width, height) of the primary monitor."""
    m = _monitors()[1]
    return m["left"], m["top"], m["width"], m["height"]


def _screens() -> list[tuple[int, int, int, int]]:
    """(left, top, width, height) of every monitor."""
    return [(m["left"], m["top"], m["width"], m["height"]) for m in _monitors()[1:]]


def _grab(mon: tuple[int, int, int, int]):
    import mss
    from PIL import Image
    _dpi_aware()
    left, top, width, height = mon
    with mss.mss() as sct:
        shot = sct.grab({"left": left, "top": top, "width": width, "height": height})
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def _get_cursor() -> tuple[int, int]:
    import ctypes
    from ctypes import wintypes
    pt = wintypes.POINT()
    if not ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
        raise PCConsoleError("No pude leer la posición del mouse.")
    return pt.x, pt.y


def _set_cursor(x: int, y: int) -> None:
    import ctypes
    ctypes.windll.user32.SetCursorPos(int(x), int(y))


def _button(button: str, down: bool) -> None:
    import ctypes
    ctypes.windll.user32.mouse_event(_BUTTONS[button][0 if down else 1], 0, 0, 0, 0)


def _wheel(notches: int) -> None:
    """Positive notches scroll up (Windows convention)."""
    import ctypes
    ctypes.windll.user32.mouse_event(_WHEEL, 0, 0, ctypes.c_uint32(notches * _WHEEL_DELTA & 0xFFFFFFFF).value, 0)


def _key(name: str, down: bool) -> None:
    import pyautogui
    try:
        (pyautogui.keyDown if down else pyautogui.keyUp)(name, _pause=False)
    except Exception as e:  # pyautogui's own fail-safe included
        raise PCConsoleError(f"No pude apretar {name}: {e}") from e


def _send_unicode(text: str) -> None:
    """Type text as Unicode key events (accents and ñ included)."""
    import ctypes
    from ctypes import wintypes

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    unicode_flag, keyup, return_vk = 0x0004, 0x0002, 0x0D
    events = []
    for ch in text.replace("\r\n", "\n"):
        if ch == "\n":
            events += [(return_vk, 0, 0), (return_vk, 0, keyup)]
            continue
        data = ch.encode("utf-16-le")
        for i in range(0, len(data), 2):
            unit = int.from_bytes(data[i:i + 2], "little")
            events += [(0, unit, unicode_flag), (0, unit, unicode_flag | keyup)]
    for vk, scan, flags in events:
        inp = INPUT(type=1, u=_U(ki=KEYBDINPUT(vk, scan, flags, 0, 0)))
        ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        time.sleep(0.004)


def _focused_is_password() -> bool | None:
    """True/False from UI Automation; None when it cannot tell."""
    try:
        import comtypes
        try:
            comtypes.CoInitialize()
        except OSError:
            pass
        from pywinauto.uia_defines import IUIA
        element = IUIA().iuia.GetFocusedElement()
        return bool(element.CurrentIsPassword)
    except Exception:
        return None


def _valid_keys() -> set[str]:
    try:
        import pyautogui
        return set(pyautogui.KEYBOARD_KEYS)
    except Exception:  # pragma: no cover - headless import failure
        return set()


# ── safety ───────────────────────────────────────────────────────────────────

def _guard() -> tuple[int, int]:
    """Stop if the owner put the mouse in a corner or took it over; return the cursor."""
    x, y = _get_cursor()
    if _last_pos is not None and math.dist((x, y), _last_pos) <= _TAKEOVER_PX:
        return x, y  # still where ERIS left it, even if that is a corner
    for left, top, width, height in _screens():
        inside = left <= x < left + width and top <= y < top + height
        near_x = x <= left + _CORNER_PX or x >= left + width - 1 - _CORNER_PX
        near_y = y <= top + _CORNER_PX or y >= top + height - 1 - _CORNER_PX
        if inside and near_x and near_y:
            break
    else:
        left = None
    if left is not None:
        raise PCConsoleError("Paré: llevaste el mouse a una esquina de la pantalla.")
    if _last_pos is not None and math.dist((x, y), _last_pos) > _TAKEOVER_PX:
        raise PCConsoleError("Paré: moviste el mouse, así que te dejo el control.")
    return x, y


def _absolute(x: float, y: float) -> tuple[int, int]:
    left, top, width, height = _monitor()
    return left + max(0, min(int(round(x)), width - 1)), top + max(0, min(int(round(y)), height - 1))


def _glide(x: float, y: float) -> None:
    """Move the real cursor to (x, y) along a human-looking curve."""
    global _last_pos
    from actions.human_mouse import _human_bezier_path
    start = _guard()
    tx, ty = _absolute(x, y)
    expected = start
    for px, py in _human_bezier_path(float(start[0]), float(start[1]), float(tx), float(ty), steps=_GLIDE_STEPS):
        now = _get_cursor()
        if math.dist(now, expected) > _TAKEOVER_PX:
            _last_pos = None
            raise PCConsoleError("Paré: moviste el mouse, así que te dejo el control.")
        expected = (int(round(px)), int(round(py)))
        _set_cursor(*expected)
        _sleep(_GLIDE_PAUSE)
    _set_cursor(tx, ty)
    _last_pos = (tx, ty)


# ── public calls (same shape as core.vbox_console) ───────────────────────────

def begin() -> None:
    """Start a run: wherever the owner left the cursor is fine until ERIS moves it."""
    global _last_pos
    _last_pos = None


def screenshot(vm=None) -> tuple[bytes, int, int]:
    """(png_bytes, width, height) of the primary monitor, at full size."""
    mon = _monitor()
    img = _grab(mon)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), img.size[0], img.size[1]


def move(x: float, y: float, vm=None) -> None:
    _glide(x, y)


def click(x: float, y: float, button: str = "left", double: bool = False, vm=None) -> None:
    if button not in _BUTTONS:
        raise PCConsoleError(f"Botón desconocido: {button}")
    _glide(x, y)
    for _ in range(2 if double else 1):
        _button(button, True)
        _button(button, False)
        _sleep(0.06)


def drag(x1: float, y1: float, x2: float, y2: float, vm=None) -> None:
    _glide(x1, y1)
    _button("left", True)
    try:
        _glide(x2, y2)
    finally:
        _button("left", False)


def scroll(x: float, y: float, amount: int, vm=None) -> None:
    """Wheel notches at (x, y); positive scrolls down, negative up."""
    _glide(x, y)
    _wheel(-int(amount))


def press(keys: str, vm=None) -> None:
    """A key or combination like ``ctrl+shift+esc``: modifiers first, released in reverse."""
    names = [_KEY_ALIASES.get(k.strip().lower(), k.strip().lower()) for k in str(keys).split("+") if k.strip()]
    valid = _valid_keys()
    bad = [n for n in names if valid and n not in valid]
    if not names or bad:
        raise PCConsoleError(f"Tecla desconocida: {', '.join(bad) or keys}")
    _guard()
    if _writes(names) and _focused_is_password() is not False:
        raise PCConsoleError(_NO_TYPING)
    pressed, error = [], None
    try:
        for name in names:
            _key(name, True)
            pressed.append(name)
    except PCConsoleError as e:
        error = e
    for name in reversed(pressed):  # release everything, even if one release fails
        try:
            _key(name, False)
        except PCConsoleError as e:
            error = error or e
    if error:
        raise error


def _writes(names: list[str]) -> bool:
    """Could this key combination put text into the focused field? Unsure counts as yes."""
    keys = set(names)
    if keys <= _SAFE_KEYS:
        return False
    rest = keys - _SAFE_KEYS
    if keys & {"winleft", "winright"}:
        return bool(rest & {"v", ".", ";"})  # clipboard history and emoji panel can insert text
    if keys & _CTRL and not keys & _ALT and all(len(k) == 1 and k.isalpha() for k in rest):
        return bool(rest & _CTRL_WRITES)  # ctrl+letter is a command, except paste/redo/undo
    return True


def type_text(text: str, vm=None) -> None:
    """Type text into the focused field; never into a password field."""
    text = str(text)
    _guard()
    if _focused_is_password() is not False:
        raise PCConsoleError(_NO_TYPING)
    for i in range(0, len(text), _TYPE_CHUNK):
        if i:
            _guard()  # the owner may grab the mouse while a long text is typed
        _send_unicode(text[i:i + _TYPE_CHUNK])
