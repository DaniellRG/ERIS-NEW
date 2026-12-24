"""A see-through window over the primary screen where ERIS draws rings and labels.

Clicks go through it, it never takes focus and it clears itself after a few
seconds. Marks arrive in screenshot pixels (the physical pixels of the primary
monitor) and are scaled to the window, so a ring lands on the thing it marks at
any display scaling. Tools run on worker threads: ``show_marks``/``clear`` hand
the marks to the GUI thread through a queued signal of an object ``install``
created there. Idea: Capri desktop's "circle the start button".
"""
from __future__ import annotations

from PyQt6.QtCore import QObject, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PyQt6.QtWidgets import QWidget

RING = QColor(255, 64, 160)       # her pink
RING_WIDTH = 4
PAD = 8                           # space between the thing and its ring, window pixels
POINT_RADIUS = 28                 # ring around a point without a box


class ScreenMarks(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.marks: list = []
        self._size = (1, 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.clear_marks)

    def cover_primary_screen(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())

    def set_marks(self, marks: list, size: tuple, seconds: float) -> None:
        self.marks = list(marks)
        self._size = (max(1, int(size[0])), max(1, int(size[1])))
        self._timer.start(int(max(0.5, seconds) * 1000))
        self.update()

    def clear_marks(self) -> None:
        self._timer.stop()
        self.marks = []
        self.update()
        if self.isVisible():
            self.hide()

    def _scale(self) -> tuple:
        return self.width() / self._size[0], self.height() / self._size[1]

    def paintEvent(self, event):  # noqa: N802 (Qt name)
        if not self.marks:
            return
        sx, sy = self._scale()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        for mark in self.marks:
            box = mark.get("box")
            if box:
                x1, y1, x2, y2 = box
                rect = QRectF(x1 * sx - PAD, y1 * sy - PAD,
                              (x2 - x1) * sx + 2 * PAD, (y2 - y1) * sy + 2 * PAD)
            else:
                x, y = mark.get("point") or (0, 0)
                rect = QRectF(x * sx - POINT_RADIUS, y * sy - POINT_RADIUS,
                              2 * POINT_RADIUS, 2 * POINT_RADIUS)
            glow = QColor(RING)
            glow.setAlpha(90)
            painter.setPen(QPen(glow, RING_WIDTH + 6))
            painter.drawRoundedRect(rect, 12, 12)
            painter.setPen(QPen(RING, RING_WIDTH))
            painter.drawRoundedRect(rect, 12, 12)
            label = mark.get("label")
            if label:
                tx = max(4.0, rect.left())
                ty = rect.top() - 10 if rect.top() > 30 else rect.bottom() + 24
                painter.setPen(QPen(QColor(0, 0, 0, 200), 1))
                painter.drawText(int(tx) + 1, int(ty) + 1, label)
                painter.setPen(QPen(RING, 1))
                painter.drawText(int(tx), int(ty), label)
        painter.end()


class _Bridge(QObject):
    show = pyqtSignal(list, tuple, float)
    clear = pyqtSignal()


_overlay: ScreenMarks | None = None
_bridge: _Bridge | None = None


def _alive() -> bool:
    """The bridge exists and Qt has not deleted it (a closed QApplication does)."""
    if _bridge is None:
        return False
    try:
        from PyQt6 import sip
        return not sip.isdeleted(_bridge) and not sip.isdeleted(_overlay)
    except Exception:
        return True


def install() -> None:
    """Create the window and its bridge; call it on the GUI thread (main window)."""
    global _overlay, _bridge
    if _alive():
        return
    _overlay = ScreenMarks()
    _bridge = _Bridge()

    def show(marks, size, seconds):
        _overlay.cover_primary_screen()
        _overlay.set_marks(marks, size, seconds)
        _overlay.show()
        _overlay.raise_()

    _bridge.show.connect(show)
    _bridge.clear.connect(_overlay.clear_marks)


def show_marks(marks: list, size: tuple, seconds: float) -> bool:
    """Draw ``marks`` (screenshot pixels of a ``size`` screenshot) for ``seconds``."""
    if not _alive():
        return False
    try:
        _bridge.show.emit(list(marks), tuple(size), float(seconds))
    except RuntimeError:  # deleted between the check and the call
        return False
    return True


def clear() -> bool:
    if not _alive():
        return False
    try:
        _bridge.clear.emit()
    except RuntimeError:
        return False
    return True
