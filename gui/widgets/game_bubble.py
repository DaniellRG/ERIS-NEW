"""Her line over a full-screen game: a small bubble that takes neither clicks nor focus.

``install`` creates it on the GUI thread; ``show`` reaches it from any thread through a
queued signal, because Qt ends a program that builds a window in a worker thread.
"""
from __future__ import annotations

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QWidget

WIDTH = 380
MARGIN = 28


class GameBubble(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.label = QLabel()
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        self.label.setStyleSheet(
            "background: rgba(17, 14, 22, 225); color: #ffffff; border: 2px solid #ff40a0; border-radius: 16px;"
            "padding: 12px 16px; font-family: 'Segoe UI'; font-size: 17px; font-weight: 600;")
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.label)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def say(self, text: str, seconds: float) -> None:
        self.label.setText(text)
        self.label.ensurePolished()     # its font comes from the style: measure with that one
        one_line = self.label.fontMetrics().horizontalAdvance(text) + 58
        self.label.setFixedWidth(min(WIDTH, one_line))
        self.label.setMinimumHeight(0)  # the height of the line before counts when measuring this one
        self.label.setFixedHeight(self.label.heightForWidth(self.label.width()))
        self.adjustSize()
        screen = QGuiApplication.primaryScreen()
        if screen is not None:      # left, above the middle: the corners belong to the game's own signs
            area = screen.geometry()
            self.move(area.left() + MARGIN, area.top() + area.height() // 4)
        self._timer.start(int(seconds * 1000))
        self.show()
        self.raise_()


class _Bridge(QObject):
    say = pyqtSignal(str, float)


_bubble: GameBubble | None = None
_bridge: _Bridge | None = None


def _alive() -> bool:
    if _bridge is None:
        return False
    from PyQt6 import sip
    return not sip.isdeleted(_bridge) and not sip.isdeleted(_bubble)


def install() -> None:
    """Create the bubble; call it on the GUI thread (main window)."""
    global _bubble, _bridge
    if _alive():
        return
    _bubble, _bridge = GameBubble(), _Bridge()
    _bridge.say.connect(_bubble.say)


def show(text: str, seconds: float = 0) -> bool:
    """Show ``text`` for ``seconds`` (by default, what it takes to read it)."""
    if not text or not _alive():
        return False
    try:
        _bridge.say.emit(text, float(seconds or min(12.0, 4.0 + len(text) / 14)))
    except RuntimeError:            # deleted between the check and the call
        return False
    return True
