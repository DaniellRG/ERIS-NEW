"""Paint driven like a person: its own new window, the pencil, the bucket and the palette.

Controls are found through UI Automation by id, type and order, never by their
visible name (Paint may be in English or Spanish). A drawing always goes to a
window opened here, so a picture the owner has open is never touched. Mouse
work goes through ``core.pc_console`` and keeps its safety stops.
"""
from __future__ import annotations

import os
import time

import numpy as np

from core import drawing
from core import pc_console as pc

_WINDOW_CLASS = "MSPaintApp"
_OPEN_SECONDS = 20
_SETTLE = 0.12


class PaintError(RuntimeError):
    """Paint could not be opened or does not look as expected."""


class CanvasChanged(PaintError):
    """The canvas is not where it was planned: draw again in a new window."""


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


# ── platform seams (replaced in tests) ───────────────────────────────────────

def _windows() -> set[int]:
    import ctypes
    from ctypes import wintypes
    user32, found = ctypes.windll.user32, set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, name, 64)
        if name.value == _WINDOW_CLASS and user32.IsWindowVisible(hwnd):
            found.add(int(hwnd))
        return True
    user32.EnumWindows(each, 0)
    return found


def _launch() -> None:
    import shutil
    import subprocess
    exe = shutil.which("mspaint")
    if exe:
        subprocess.Popen([exe])
        return
    explorer = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe")
    subprocess.Popen([explorer, r"shell:AppsFolder\Microsoft.Paint_8wekyb3d8bbwe!App"])


def _show(hwnd: int) -> bool:
    """On the primary monitor, maximized and in front."""
    import ctypes

    from core.background_input import bring_to_front
    left, top, _, _ = pc._monitor()
    user32 = ctypes.windll.user32
    user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, 0, left + 60, top + 40, 1400, 850, 0x0004)
    user32.ShowWindow(hwnd, 3)
    return bring_to_front(hwnd, wait=3.0)


def _in_front(hwnd: int) -> bool:
    from core.background_input import bring_to_front, is_foreground
    return is_foreground(hwnd) or bring_to_front(hwnd)


def _elements(hwnd: int) -> list[dict]:
    """Every control: type, automation id, screen rectangle and the UIA wrapper."""
    try:
        import comtypes
        comtypes.CoInitialize()
    except (ImportError, OSError):
        pass
    from pywinauto import Desktop
    out = []
    for el in Desktop(backend="uia").window(handle=hwnd).descendants():
        info, r = el.element_info, el.rectangle()
        out.append({"type": info.control_type, "id": info.automation_id or "",
                    "rect": (r.left, r.top, r.right, r.bottom), "el": el})
    return out


def _set_range(el, value: float) -> None:
    el.iface_range_value.SetValue(value)


def _grab(rect: tuple[int, int, int, int]) -> np.ndarray:
    left, top, right, bottom = rect
    return np.array(pc._grab((left, top, right - left, bottom - top)))


# ── the window ───────────────────────────────────────────────────────────────

class Paint:
    """One new Paint window. ``area`` is the visible canvas, in screen pixels."""

    def __init__(self):
        before = _windows()
        _launch()
        end = time.monotonic() + _OPEN_SECONDS
        new: set[int] = set()
        while not new and time.monotonic() < end:
            _sleep(0.3)
            new = _windows() - before
        if not new:
            raise PaintError("abrí Paint pero no apareció su ventana")
        self.hwnd = max(new)
        if not _show(self.hwnd):
            raise PaintError("no pude traer Paint al frente")
        self._tool = self._color = None
        self._monitor = pc._monitor()
        self._asleep = True
        self._read()

    def _read(self) -> None:
        end = time.monotonic() + _OPEN_SECONDS
        while True:
            _sleep(0.8)
            try:
                self._locate(_elements(self.hwnd))
                return
            except PaintError:
                if time.monotonic() > end:
                    raise

    def _locate(self, elements: list[dict]) -> None:
        by_id = {e["id"]: e for e in elements if e["id"]}
        canvas, pencil = by_id.get("image"), by_id.get("PencilTool")
        if not canvas or not pencil:
            raise PaintError("no encuentro el lienzo o el lápiz de Paint")
        buttons = [e for e in elements if e["type"] == "Button"]
        after = buttons[buttons.index(pencil) + 1:]
        if not after:
            raise PaintError("no encuentro el balde de Paint")
        # the palette is the last row of swatches: ten colors per row
        rows: dict[int, list] = {}
        for e in elements:
            if e["type"] == "ListItem" and e["rect"][0] > pencil["rect"][0]:
                rows.setdefault(e["rect"][1], []).append(e["rect"])
        # shapes are on the left of the palette; a palette row has 10 equal squares
        swatches = []
        for top in sorted(rows):
            row = sorted(rows[top])
            swatches += row[-10:] if len(row) >= 10 else []
        if len(swatches) < 20:
            raise PaintError("no encuentro los colores de Paint")
        self._rects = {"pencil": pencil["rect"], "bucket": after[0]["rect"]}
        self._swatch = dict(zip(drawing.COLORS, swatches[:20]))
        sliders = [e for e in elements if e["type"] == "Slider" and e["id"] != "ZoomSliderControl"]
        self._size = sliders[0]["el"] if sliders else None
        view = by_id.get("scrollViewer", canvas)["rect"]
        left, top, right, bottom = canvas["rect"]
        left, top = max(left, view[0]), max(top, view[1])
        right, bottom = min(right, view[2]), min(bottom, view[3])
        for s in sliders:  # the size and opacity sliders float over the canvas
            if s["rect"][2] > left and s["rect"][0] < left + 200:
                left = s["rect"][2] + 20
        if right - left < 300 or bottom - top < 200:
            raise PaintError("el lienzo de Paint se ve demasiado chico")
        self.area = (left + 2, top + 2, right - 2, bottom - 2)

    @property
    def size(self) -> tuple[int, int]:
        left, top, right, bottom = self.area
        return right - left, bottom - top

    def _click(self, rect: tuple[int, int, int, int]) -> None:
        mon = self._monitor
        pc.click((rect[0] + rect[2]) / 2 - mon[0], (rect[1] + rect[3]) / 2 - mon[1])
        self._asleep = True
        _sleep(_SETTLE)

    def _use(self, tool: str, color: str) -> None:
        if not _in_front(self.hwnd):
            self._lost_front()
        if tool != self._tool:
            self._click(self._rects[tool])
            if tool == "pencil" and self._size is not None:
                try:
                    _set_range(self._size, drawing.PEN)
                except Exception:
                    pass  # another width still draws; the final comparison judges it
            self._tool = tool
        if color != self._color:
            self._click(self._swatch[color])
            self._color = color

    def _point(self, x: float, y: float) -> tuple[float, float]:
        mon = self._monitor
        return self.area[0] + x - mon[0], self.area[1] + y - mon[1]

    def draw(self, ops: list[tuple]) -> None:
        """The strokes and bucket clicks of ``drawing.compile_ops``, one by one."""
        for op in ops:
            self._steady(lambda op=op: self._do(*op))
            _sleep(_SETTLE)

    def repair(self, ops: list[tuple]) -> None:
        """Repeat what is missing, picking tool and colour again (that may be what was lost)."""
        self._tool = self._color = None
        self.draw(ops)

    def _steady(self, step):
        """Do ``step``; when the owner needs the PC, wait for him, find this window again
        however he left it, and repeat only the step that was cut."""
        paused = False
        while True:
            try:
                if paused:
                    self._come_back()
                    paused = False
                return step()
            except pc.OwnerMoved:
                pc.wait_until_free()
                paused = True

    def _come_back(self) -> None:
        if self.hwnd not in _windows():
            raise PaintError("cerraste la ventana de Paint donde estaba dibujando")
        if not _show(self.hwnd):
            self._lost_front()
        self._tool = self._color = None
        area = self.area
        self._click(self._rects["pencil"])  # the canvas is measured with this tool's bars
        self._read()
        if any(abs(a - z) > 3 for a, z in zip(area, self.area, strict=True)):
            raise CanvasChanged("cambiaste el tamaño o el zoom del lienzo")

    def _lost_front(self) -> None:
        """Paint is not in front: a pause when the owner is busy, else a failure."""
        if pc.owner_busy():
            raise pc.OwnerMoved()
        raise PaintError("Paint dejó de estar al frente y no pude volver a traerlo")

    def _do(self, kind: str, color: str, data) -> None:
        self._use("pencil" if kind == "stroke" else "bucket", color)
        path = [self._point(x, y) for x, y in (data if kind == "stroke" else [data])]
        if self._asleep:
            # Paint swallows the first click on the canvas after one on its toolbar:
            # spend a harmless one where the stroke starts (or where the bucket goes).
            pc.click(*path[0])
            self._asleep = False
            _sleep(_SETTLE)
        if kind == "stroke":
            pc.stroke(path)
        else:
            pc.click(*path[0])

    def clear(self) -> None:
        """Empty this window's canvas (it only holds what was drawn here)."""
        self._steady(self._clear)

    def _clear(self) -> None:
        if not _in_front(self.hwnd):
            self._lost_front()
        pc.press("ctrl+a")
        _sleep(0.3)
        pc.press("delete")
        _sleep(0.3)
        self._tool = None  # selecting all leaves the selection tool on

    def picture(self) -> np.ndarray:
        """What the canvas shows now, with the mouse out of the way."""
        return self._steady(self._picture)

    def _picture(self) -> np.ndarray:
        if not _in_front(self.hwnd):
            self._lost_front()
        _sleep(0.4)
        shot = _grab(self.area)
        if not _in_front(self.hwnd):  # he put something over it meanwhile
            self._lost_front()
        return shot
