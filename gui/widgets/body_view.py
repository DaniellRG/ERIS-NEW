"""Her pixel-art body shown live inside the main window.

The body is another program's window (core/eris_body.py). Windows itself can draw a
live copy of a window inside another one (a DWM thumbnail): no captures, no extra
work for this process, and it goes on while the original is covered.
"""
import ctypes
import os

from PyQt6.QtCore import QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QWidget

from core import eris_body

_CHECK_MS = 700  # to notice that the body opened, closed or changed its window
_CLOSED = "Mi cuerpo está cerrado.\nHacé clic para abrirlo."


class _Rect(ctypes.Structure):
    _fields_ = [(n, ctypes.c_long) for n in ("left", "top", "right", "bottom")]


class _Size(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class _Props(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("flags", ctypes.c_uint32), ("dest", _Rect), ("source", _Rect),
                ("opacity", ctypes.c_ubyte), ("visible", ctypes.c_int), ("client_only", ctypes.c_int)]


def fit(source: tuple, box: tuple) -> tuple:
    """``source`` (w, h) as big as it fits in ``box`` (x, y, w, h), centred on the floor of it."""
    sw, sh = source
    x, y, w, h = box
    if min(sw, sh, w, h) <= 0:
        return (x, y, x, y)
    scale = min(w / sw, h / sh)
    dw, dh = round(sw * scale), round(sh * scale)
    left = x + (w - dw) // 2
    return (left, y + h - dh, left + dw, y + h)


class _Thumbnail:
    """One live copy of window ``source`` drawn by Windows over window ``target``."""

    def __init__(self, target: int, source: int):
        self.pair = (target, source)
        self._dwm = ctypes.WinDLL("dwmapi")
        handle = ctypes.c_void_p()
        result = self._dwm.DwmRegisterThumbnail(ctypes.c_void_p(target), ctypes.c_void_p(source),
                                                ctypes.byref(handle))
        if result != 0:
            raise OSError(f"DwmRegisterThumbnail 0x{result & 0xFFFFFFFF:08X}")
        self._handle = handle

    def size(self) -> tuple:
        size = _Size()
        self._dwm.DwmQueryThumbnailSourceSize(self._handle, ctypes.byref(size))
        return size.cx, size.cy

    def place(self, box: tuple) -> bool:
        props = _Props(flags=0x1 | 0x4 | 0x8, dest=_Rect(*fit(self.size(), box)), opacity=255, visible=1)
        return self._dwm.DwmUpdateThumbnailProperties(self._handle, ctypes.byref(props)) == 0

    def close(self) -> None:
        self._dwm.DwmUnregisterThumbnail(self._handle)


class BodyView(QWidget):
    live_changed = pyqtSignal()  # she appeared in this window, or left it

    def __init__(self, parent=None):
        super().__init__(parent)
        self._copy = None
        self._timer = QTimer(self)
        self._timer.setInterval(_CHECK_MS)
        self._timer.timeout.connect(self.refresh)

    @property
    def live(self) -> bool:
        return self._copy is not None

    def refresh(self) -> None:
        """Keep the live copy in place; drop it when there is no body to copy."""
        was_live = self.live
        source = eris_body.window() if self.isVisible() and os.name == "nt" else 0
        target = int(self.window().winId()) if source else 0
        if self._copy is not None and self._copy.pair != (target, source):
            self._drop()
        if source and self._copy is None:
            try:
                self._copy = _Thumbnail(target, source)
            except OSError as exc:
                print(f"[ERIS] Body view: {exc}")
        if self._copy is not None and not self._copy.place(self._box()):
            self._drop()
        if self.live != was_live:
            self.live_changed.emit()
        else:
            eris_body.keep_float()
        self.update()

    def _box(self) -> tuple:
        """This widget inside its window, in real screen pixels."""
        ratio = self.devicePixelRatioF()
        corner = self.mapTo(self.window(), QPoint(0, 0))
        return tuple(round(v * ratio) for v in (corner.x(), corner.y(), self.width(), self.height()))

    def _drop(self) -> None:
        if self._copy is not None:
            self._copy.close()
            self._copy = None

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start()
        QTimer.singleShot(0, self.refresh)

    def hideEvent(self, event):
        self._timer.stop()
        was_live = self.live
        self._drop()
        super().hideEvent(event)
        if was_live:
            self.live_changed.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._copy is not None:
            self._copy.place(self._box())

    def mousePressEvent(self, event):
        """A click on the copy is a click on her, at the same point."""
        if not self.live:
            eris_body.launch()
            return
        box, ratio = self._box(), self.devicePixelRatioF()
        left, top, right, bottom = fit(self._copy.size(), box)
        if right <= left or bottom <= top:
            return
        x = (box[0] + event.position().x() * ratio - left) / (right - left)
        y = (box[1] + event.position().y() * ratio - top) / (bottom - top)
        if 0 <= x < 1 and 0 <= y < 1:
            eris_body.click(x, y)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#000000"))
        if not self.live:
            painter.setPen(QColor("#8a8a8a"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, _CLOSED)
