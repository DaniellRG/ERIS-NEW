"""«Eris y vos»: how close she feels, with what they really did together (core.bond).

A heart that fills, the days, talks and things done together, how she feels now and
the year so far. Nothing to click, nothing to lose: the level never goes down.
`show` opens it from any thread (tray, "mostrame cuánto nos conocemos").
"""
from __future__ import annotations

from datetime import date

from PyQt6.QtCore import QObject, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QDialog, QFrame, QHBoxLayout, QVBoxLayout, QWidget

from core import bond
from gui.widgets.memories_window import _CLOSE, _alive, _button, _label
from gui.widgets.settings import _ICON_FONT, P, dialog_sheet

_ROSE = "#fb7185"


def _sheet() -> str:
    return dialog_sheet() + f"""
        #bond {{ background: {P.BG2}; border: 1px solid {P.EDGE}; border-radius: 12px; }}
        #title {{ color: {P.TEXT_BRIGHT}; font-size: 16px; font-weight: 700; }}
        #stage {{ color: {P.TEXT_BRIGHT}; font-size: 20px; font-weight: 700; }}
        #feeling, #year {{ color: {P.TEXT}; font-size: 13px; }}
        #small {{ color: {P.TEXT_DIM}; font-size: 11px; }}
        #group {{ color: {P.TEXT_DIM}; font-size: 11px; font-weight: 700; }}
        #tile {{ background: {P.SURFACE2}; border: 1px solid {P.SURFACE2}; border-radius: 10px; }}
        #number {{ color: {P.TEXT_BRIGHT}; font-size: 22px; font-weight: 700; }}
        #close {{ background: transparent; color: {P.TEXT_DIM}; border: none; border-radius: 7px; font-family: {_ICON_FONT}; font-size: 13px; }}
        #close:hover, #close:focus {{ background: #c42b1c; color: #ffffff; }}
    """


class Heart(QWidget):
    """Filled from the point up, as far as the level."""

    def __init__(self, level: int):
        super().__init__()
        self.level = max(0, min(100, level))
        self.setFixedSize(112, 104)
        self.setAccessibleName(f"{self.level} de 100")

    def paintEvent(self, _event):
        w, h = self.width(), self.height()
        shape = QPainterPath()
        shape.moveTo(w * .5, h * .95)
        shape.cubicTo(w * .10, h * .66, w * .02, h * .44, w * .04, h * .30)
        shape.cubicTo(w * .07, h * .02, w * .41, h * -.02, w * .5, h * .24)
        shape.cubicTo(w * .59, h * -.02, w * .93, h * .02, w * .96, h * .30)
        shape.cubicTo(w * .98, h * .44, w * .90, h * .66, w * .5, h * .95)
        box = shape.boundingRect()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillPath(shape, QColor(P.SURFACE2))
        p.save()
        p.setClipPath(shape)
        top = box.bottom() - box.height() * self.level / 100
        p.fillRect(QRectF(box.left(), top, box.width(), box.bottom() - top), QColor(_ROSE))
        p.restore()
        p.setPen(QPen(QColor(_ROSE), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(shape)
        p.setPen(QColor(P.TEXT_BRIGHT))
        font = p.font()
        font.setPixelSize(22)
        font.setBold(True)
        p.setFont(font)
        p.drawText(QRectF(0, 0, w, h * .88), Qt.AlignmentFlag.AlignCenter, str(self.level))


def _feeling() -> str:
    try:
        from core.emotional_core import get_sentience
        label = str(get_sentience().get("label") or "").strip()
        return f"Ahora mismo se siente {label}." if label else ""
    except Exception as exc:
        print(f"[ERIS] Bond window, feeling: {type(exc).__name__}")
        return ""


def _tile(number: int, one: str, many: str) -> QFrame:
    tile = QFrame()
    tile.setObjectName("tile")
    box = QVBoxLayout(tile)
    box.setContentsMargins(12, 10, 12, 10)
    box.setSpacing(0)
    for name, text in (("number", f"{number:,}".replace(",", ".")), ("small", one if number == 1 else many)):
        label = _label(name, text)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(label)
    return tile


class BondWindow(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ERIS — Eris y vos")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._drag = None
        self._build(bond.count(), bond.year_told(date.today().year))
        self.setStyleSheet(_sheet())
        self.setFixedWidth(440)
        self.adjustSize()

    def _build(self, found: dict, year: str) -> None:
        root = QWidget()
        root.setObjectName("bond")
        around = QVBoxLayout(self)
        around.setContentsMargins(0, 0, 0, 0)
        around.addWidget(root)
        box = QVBoxLayout(root)
        box.setContentsMargins(20, 14, 14, 18)
        box.setSpacing(14)

        close = _button(_CLOSE, "close", "Cerrar")
        close.clicked.connect(self.close)
        top = QHBoxLayout()
        top.addWidget(_label("title", "Eris y vos"), 1)
        top.addWidget(close)
        box.addLayout(top)

        self.heart = Heart(found["level"])
        self.stage = _label("stage", found["stage"])
        self.feeling = _label("feeling", _feeling())
        self.feeling.setWordWrap(True)
        words = QVBoxLayout()
        words.setSpacing(4)
        words.addStretch(1)
        words.addWidget(self.stage)
        words.addWidget(self.feeling)
        words.addStretch(1)
        middle = QHBoxLayout()
        middle.setSpacing(18)
        middle.addWidget(self.heart)
        middle.addLayout(words, 1)
        box.addLayout(middle)

        tiles = QHBoxLayout()
        tiles.setSpacing(8)
        for number, one, many in ((found["days"], "día juntos", "días juntos"),
                                  (found["talks"], "charla", "charlas"),
                                  (sum(found["together"].values()), "cosa hecha", "cosas hechas")):
            tiles.addWidget(_tile(number, one, many), 1)
        box.addLayout(tiles)

        self.year = _label("year", year or "Todavía no hay nada anotado de este año.")
        self.year.setWordWrap(True)
        box.addWidget(_label("group", "ESTE AÑO"))
        box.addWidget(self.year)
        note = _label("small", "Crece con lo que hacen juntos y nunca baja, aunque pasen días sin hablar.")
        note.setWordWrap(True)
        box.addWidget(note)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _event):
        self._drag = None


class _Bridge(QObject):
    open = pyqtSignal()


_window: BondWindow | None = None
_bridge: _Bridge | None = None


def install() -> None:
    """Let `show` open it from any thread; call it on the GUI thread (main window)."""
    global _bridge
    if not _alive(_bridge):
        _bridge = _Bridge()
        _bridge.open.connect(_open)


def _open() -> None:
    global _window
    if _alive(_window):
        _window.close()
        _window.deleteLater()
    _window = BondWindow()               # a new one: the numbers and the theme may have changed
    _window.show()
    _window.raise_()
    _window.activateWindow()


def show() -> bool:
    """Open the window; False when ERIS's own window is not there."""
    if not _alive(_bridge):
        return False
    _bridge.open.emit()
    return True
