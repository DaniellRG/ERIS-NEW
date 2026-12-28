"""The owner's real screen, mouse and keyboard for computer_use (Windows only).

Same calls as core.vbox_console (screenshot, move, click, drag, scroll,
press, type_text, stroke; a ``vm`` keyword is accepted and ignored), with the
safety stops the VM does not need:

* the owner moves the mouse to a corner of any monitor -> stop;
* the owner moves the mouse while ERIS drives it -> ``OwnerMoved``: he keeps it, and the
  caller goes on where it was after ``wait_until_free`` (his keyboard counts too);
* the owner says "pará" (``core.work_stop``) -> stop;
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
_STROKE_PX = 24          # longest jump inside a stroke
_STROKE_PAUSE = 0.006
_TYPE_CHUNK = 20        # characters typed between two safety checks
_KEY_PAUSE, _UNICODE_PAUSE = 0.004, 0.03  # after each key; around a character his keyboard lacks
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
_my_input: float | None = None  # when ERIS last touched mouse or keyboard
_QUIET = 4.0             # he stopped using the PC when nothing moved for this long
_PATIENCE = 1800.0       # longest wait for him in one pause
_paused, _pause_from = 0.0, None  # seconds spent waiting for him (total, and the pause going on)
_notify = None           # tells him she is waiting / going on
_last_told: float | None = None


class PCConsoleError(Exception):
    """The PC could not be driven, or the owner stopped it."""


class OwnerMoved(PCConsoleError):
    """The owner is using the PC: ``wait_until_free`` and go on where it was.

    ``typed`` is how many characters of an interrupted text were already written."""

    typed = 0

    def __init__(self):
        super().__init__("Paré: moviste el mouse, así que te dejo el control.")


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


def _mine() -> None:
    """The last input Windows saw is hers, not the owner's."""
    global _my_input
    _my_input = time.monotonic()


def _get_cursor() -> tuple[int, int]:
    import ctypes
    from ctypes import wintypes
    pt = wintypes.POINT()
    if not ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
        raise PCConsoleError("No pude leer la posición del mouse.")
    return pt.x, pt.y


def _set_cursor(x: int, y: int) -> None:
    """A real mouse movement: programs such as Paint never see SetCursorPos."""
    import ctypes
    user32 = ctypes.windll.user32
    left, top, width, height = (user32.GetSystemMetrics(n) for n in (76, 77, 78, 79))  # all monitors
    nx = int((int(x) - left + 0.5) * 65536 / max(1, width))
    ny = int((int(y) - top + 0.5) * 65536 / max(1, height))
    user32.mouse_event(0x0001 | 0x8000 | 0x4000, nx, ny, 0, 0)  # move, absolute, whole desktop
    _mine()


def _idle_seconds() -> float:
    """Seconds since the owner last touched the mouse or keyboard."""
    import ctypes
    from ctypes import wintypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


def _button(button: str, down: bool) -> None:
    import ctypes
    ctypes.windll.user32.mouse_event(_BUTTONS[button][0 if down else 1], 0, 0, 0, 0)
    _mine()


def _wheel(notches: int) -> None:
    """Positive notches scroll up (Windows convention)."""
    import ctypes
    ctypes.windll.user32.mouse_event(_WHEEL, 0, 0, ctypes.c_uint32(notches * _WHEEL_DELTA & 0xFFFFFFFF).value, 0)
    _mine()


def _key(name: str, down: bool) -> None:
    import pyautogui
    try:
        (pyautogui.keyDown if down else pyautogui.keyUp)(name, _pause=False)
    except Exception as e:  # pyautogui's own fail-safe included
        raise PCConsoleError(f"No pude apretar {name}: {e}") from e
    _mine()


def _events(text: str, key_of) -> list:
    """(virtual key, scan code, flags, pause after it) of every key event that types ``text``.

    ``key_of(character)`` is (virtual key, scan code, with Shift) on his keyboard, or None. A program that is
    slow to read mixes up the characters sent as Unicode (Windows 11's Notepad wrote "ccche" for "leche"), so
    only what his keyboard lacks goes that way, alone between two pauses."""
    unicode_flag, keyup, events = 0x0004, 0x0002, []
    for ch in text.replace("\r\n", "\n"):
        key = (0x0D, 28, False) if ch in "\r\n" else key_of(ch)
        if key:
            vk, scan, shift = key
            strokes = [(vk, scan, 0), (vk, scan, keyup)]
            if shift:
                strokes = [(0x10, 42, 0), *strokes, (0x10, 42, keyup)]
            events += [(*s, _KEY_PAUSE) for s in strokes]
            continue
        if events:
            events[-1] = (*events[-1][:3], _UNICODE_PAUSE)
        data = ch.encode("utf-16-le")
        for i in range(0, len(data), 2):
            unit = int.from_bytes(data[i:i + 2], "little")
            events += [(0, unit, unicode_flag, _KEY_PAUSE), (0, unit, unicode_flag | keyup, _UNICODE_PAUSE)]
    return events


def _his_keyboard():
    """``key_of`` for the layout of the window in front; None for what needs AltGr or a dead key."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.GetKeyboardLayout.restype = ctypes.c_void_p
    user32.VkKeyScanExW.argtypes, user32.VkKeyScanExW.restype = [wintypes.WCHAR, ctypes.c_void_p], ctypes.c_short
    user32.MapVirtualKeyExW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
    user32.MapVirtualKeyExW.restype = wintypes.UINT
    layout = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(wintypes.HWND(user32.GetForegroundWindow()), None))
    capitals = bool(user32.GetKeyState(0x14) & 1)

    def key_of(ch: str):
        if ord(ch) > 0xFFFF:
            return None
        code = user32.VkKeyScanExW(ch, layout)
        vk, held = code & 0xFF, (code >> 8) & 0xFF
        if code == -1 or held > 1 or user32.MapVirtualKeyExW(vk, 2, layout) & 0x80000000:
            return None
        return vk, user32.MapVirtualKeyExW(vk, 0, layout), bool(held) != (capitals and ch.isalpha())
    return key_of


def _send_text(text: str) -> None:
    """Type text into the focused field with the keys of his keyboard."""
    import ctypes
    from ctypes import wintypes

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    for vk, scan, flags, pause in _events(text, _his_keyboard()):
        inp = INPUT(type=1, u=_U(ki=KEYBDINPUT(vk, scan, flags, 0, 0)))
        ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        time.sleep(pause)
    _mine()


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

def _check_stop() -> None:
    from core import work_stop
    if work_stop.requested():
        raise PCConsoleError("Paré: me pediste que parara.")


def owner_busy() -> bool:
    """The owner touched mouse or keyboard after ERIS did, moments ago."""
    if _my_input is None:
        return False
    idle = _idle_seconds()
    return idle < _QUIET and time.monotonic() - idle > _my_input + 0.25


def _guard() -> tuple[int, int]:
    """Stop if the owner put the mouse in a corner; pause if he is using the PC."""
    _check_stop()
    x, y = _get_cursor()
    if _last_pos is not None and math.dist((x, y), _last_pos) <= _TAKEOVER_PX:
        # still where ERIS left it, even if that is a corner
        if (x, y) == tuple(_last_pos) and owner_busy():
            raise OwnerMoved()  # he is typing or clicking right there
        return x, y
    if _in_corner(x, y):
        raise PCConsoleError("Paré: llevaste el mouse a una esquina de la pantalla.")
    if _last_pos is not None or owner_busy():
        raise OwnerMoved()
    return x, y


def _in_corner(x: float, y: float) -> bool:
    for left, top, width, height in _screens():
        inside = left <= x < left + width and top <= y < top + height
        near_x = x <= left + _CORNER_PX or x >= left + width - 1 - _CORNER_PX
        near_y = y <= top + _CORNER_PX or y >= top + height - 1 - _CORNER_PX
        if inside and near_x and near_y:
            return True
    return False


def _owner_moved(*mine: tuple[int, int]) -> bool:
    """The cursor is far from every place ERIS just put it. Windows may still report
    the previous step, so the last two are given."""
    now = _get_cursor()
    return all(math.dist(now, spot) > _TAKEOVER_PX for spot in mine)


def _absolute(x: float, y: float, monitor=None) -> tuple[int, int]:
    left, top, width, height = monitor or _monitor()
    return left + max(0, min(int(round(x)), width - 1)), top + max(0, min(int(round(y)), height - 1))


def _glide(x: float, y: float, anywhere: bool = False) -> None:
    """Move the real cursor to (x, y) along a human-looking curve. ``anywhere``: a point of
    the whole desktop (any monitor) instead of the primary one."""
    global _last_pos
    from actions.human_mouse import _human_bezier_path
    start = _guard()
    tx, ty = (int(round(x)), int(round(y))) if anywhere else _absolute(x, y)
    expected = before = start
    for px, py in _human_bezier_path(float(start[0]), float(start[1]), float(tx), float(ty), steps=_GLIDE_STEPS):
        if _owner_moved(expected, before):
            _last_pos = None
            raise OwnerMoved()
        before, expected = expected, (int(round(px)), int(round(py)))
        _set_cursor(*expected)
        _sleep(_GLIDE_PAUSE)
    _set_cursor(tx, ty)
    _last_pos = (tx, ty)


# ── public calls (same shape as core.vbox_console) ───────────────────────────

def begin() -> None:
    """Start a run: wherever the owner left the cursor is fine until ERIS moves it."""
    global _last_pos
    _last_pos = None
    _mine()


def set_notifier(fn) -> None:
    """``fn(text)`` tells the owner that she waits for him and that she goes on."""
    global _notify
    _notify = fn


def _tell(text: str) -> None:
    print(f"[ERIS] [MOUSE] {text}")
    if _notify is not None:
        try:
            _notify(text)
        except Exception as e:
            print(f"[ERIS] [MOUSE] No pude avisar: {type(e).__name__}")


def paused_seconds() -> float:
    """Time spent waiting for the owner so far: it never counts against a job."""
    return _paused + (time.monotonic() - _pause_from if _pause_from is not None else 0.0)


def wait_until_free(quiet: float = _QUIET, limit: float = _PATIENCE) -> None:
    """Wait until the owner leaves mouse and keyboard alone for ``quiet`` seconds.

    "Pará" ends the work at once, and so does the mouse left resting in a corner:
    passing by one (closing a window) is just him using his PC."""
    global _paused, _pause_from, _last_told
    start = _pause_from = time.monotonic()
    told = False
    try:
        while True:
            _check_stop()
            if _idle_seconds() >= quiet:
                if _in_corner(*_get_cursor()):
                    raise PCConsoleError("Paré: dejaste el mouse en una esquina de la pantalla.")
                begin()
                break
            now = time.monotonic()
            if now - start >= limit:
                raise PCConsoleError(f"Paré: esperé {limit / 60:.0f} minutos y seguís usando la PC. "
                                     "Quedó a medias, no está terminado.")
            if not told and now - start >= 3 and (_last_told is None or now - _last_told > 300):
                told, _last_told = True, now
                _tell("Usá la PC tranquilo, te espero. Cuando la dejes sigo por donde iba.")
            _sleep(0.5)
    finally:
        _paused += time.monotonic() - _pause_from
        _pause_from = None
    if told and time.monotonic() - start >= 15:
        _tell("Sigo con lo que estaba haciendo.")


def screenshot(vm=None) -> tuple[bytes, int, int]:
    """(png_bytes, width, height) of the primary monitor, at full size."""
    mon = _monitor()
    img = _grab(mon)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), img.size[0], img.size[1]


def move(x: float, y: float, vm=None) -> None:
    _glide(x, y)


def click(x: float, y: float, button: str = "left", double: bool = False, vm=None, anywhere: bool = False) -> None:
    if button not in _BUTTONS:
        raise PCConsoleError(f"Botón desconocido: {button}")
    _glide(x, y, anywhere)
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


def stroke(points, vm=None) -> None:
    """Draw through ``points`` in one movement, with the button held all the way."""
    global _last_pos
    monitor = _monitor()  # asked once: it is slow
    path = [_absolute(x, y, monitor) for x, y in points]
    if len(path) < 2:
        raise PCConsoleError("Un trazo necesita al menos dos puntos.")
    _glide(*points[0])
    _button("left", True)
    try:
        _sleep(_STROKE_PAUSE * 4)  # the program must see the press before it moves
        here = before = path[0]
        for target in path[1:]:
            steps = max(1, math.ceil(math.dist(here, target) / _STROKE_PX))
            _check_stop()
            for i in range(1, steps + 1):
                if _owner_moved(_last_pos, before):
                    _last_pos = None
                    raise OwnerMoved()
                before = _last_pos
                _last_pos = (round(here[0] + (target[0] - here[0]) * i / steps),
                             round(here[1] + (target[1] - here[1]) * i / steps))
                _set_cursor(*_last_pos)
                _sleep(_STROKE_PAUSE)
            here = target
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
            try:
                _guard()  # the owner may grab the mouse while a long text is typed
            except OwnerMoved as e:
                e.typed = i
                raise
        _send_text(text[i:i + _TYPE_CHUNK])
