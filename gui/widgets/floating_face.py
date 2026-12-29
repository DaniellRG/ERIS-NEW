"""Her face on the desktop: the pixel robot of `face_design.py` in its own window, with nothing around it.

He carries it with the mouse, the wheel makes it bigger or smaller, a click is a touch, two clicks
write to her and the right button opens her menu (`look_menu.py`). Where it was left and how big it
is are kept (`float_place.py`).
"""
from __future__ import annotations

from PyQt6.QtCore import QRect, Qt, QTimer
from PyQt6.QtWidgets import QApplication

import face_pixels as px
from face_design import FaceWidget
from gui.widgets import float_place

SIZES = {"small": 0.55, "normal": 0.8, "large": 1.3}  # pixels of the screen for one of hers
_LEAST, _MOST = 0.4, 4.0
_STEP = 1.08
_KEPT_AFTER = 600  # ms after the last turn of the wheel


class FloatingFace(FaceWidget):
    def __init__(self):
        super().__init__("neutral", autostart=False)
        self.setWindowTitle("Eris")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.write_callback = self.menu_callback = None
        self._grip = self._from = None  # the mouse in the window, and where it was pressed
        self._carried = False
        self._size_kept = QTimer(self, singleShot=True, interval=_KEPT_AFTER)
        self._size_kept.timeout.connect(self._keep)
        app = QApplication.instance()
        app.screenRemoved.connect(self._screens_changed)
        app.primaryScreenChanged.connect(self._screens_changed)
        self.unit = SIZES["normal"]
        self._measure(float_place.kept("face").get("unit"))

    # ── how big, and where ──

    def _measure(self, unit) -> None:
        try:
            self.unit = min(_MOST, max(_LEAST, float(unit)))
        except (TypeError, ValueError):
            pass
        self.setFixedSize(round(px.CANVAS_W * self.unit), round(px.CANVAS_H * self.unit))

    def seen(self) -> QRect:
        """Her helmet; around it there is only air for what floats and for her signs."""
        return QRect(*(round(n * self.unit) for n in (px.HEAD_X, px.HEAD_Y, px.HEAD_W, px.HEAD_H)))

    def grow_to(self, unit: float) -> None:
        middle = self.pos() + self.seen().center()
        self._measure(unit)
        self.move(float_place.inside(middle, self.seen(), self.screen().availableGeometry()))
        self._size_kept.start()

    def size_name(self) -> str:
        return next((name for name, unit in SIZES.items() if abs(unit - self.unit) < 0.01), "")

    def _keep(self) -> None:
        self._size_kept.stop()
        float_place.keep(self, "face", self.seen(), unit=round(self.unit, 3))

    def _screens_changed(self, *_) -> None:
        if self.isVisible():
            QTimer.singleShot(0, lambda: float_place.put(self, "face", self.seen()))

    def show_float(self) -> None:
        if not self.isVisible():
            float_place.put(self, "face", self.seen())
            self.show()
        self.raise_()

    def hide_float(self) -> None:
        if self._size_kept.isActive():
            self._keep()
        self.hide()

    # ── the mouse ──

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._grip, self._from = e.position().toPoint(), e.globalPosition().toPoint()
            self._carried = False

    def mouseMoveEvent(self, e):  # noqa: N802
        if self._grip is None or not e.buttons() & Qt.MouseButton.LeftButton:
            return
        at = e.globalPosition().toPoint()
        if not self._carried and (at - self._from).manhattanLength() >= QApplication.startDragDistance():
            if float_place.system_carries(self):
                self._grip = None
                return
            self._carried = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        if self._carried:
            self.move(at - self._grip)

    def mouseReleaseEvent(self, e):  # noqa: N802
        if e.button() != Qt.MouseButton.LeftButton or self._grip is None:
            return
        self._grip = None
        if self._carried:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self._keep()
        else:
            self.touch()

    def mouseDoubleClickEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton and self.write_callback:
            self.write_callback()

    def contextMenuEvent(self, e):  # noqa: N802
        if self.menu_callback:
            self.menu_callback(e.globalPos())

    def wheelEvent(self, e):  # noqa: N802
        turned = e.angleDelta().y()
        if turned:
            self.grow_to(self.unit * _STEP ** (turned / 120))
        e.accept()
