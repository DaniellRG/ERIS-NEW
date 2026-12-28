"""The little player: what plays, with its picture, its time and three buttons, over the windows.

It never takes the focus. He can drag it, and the place is remembered (`data/music_card.json`);
the cross closes it. `core.music_watch` says what to show from its own thread, so `show` and
`hide` reach the GUI thread through a queued signal. Idea: Capri desktop's mini player.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

from PyQt6.QtCore import QObject, QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import QWidget

from gui.styles import C

PLACE = Path(__file__).resolve().parents[2] / "data" / "music_card.json"
MARGIN = 16
PINK = QColor(255, 64, 160)  # hers
_DRAG = 4                    # pixels the mouse moves before it is a drag


class MusicCard(QWidget):
    WIDTH, HEIGHT = 320, 88
    COVER = QRectF(12, 12, 64, 64)
    BUTTONS = {"previous": QRectF(86, 48, 26, 26), "play": QRectF(116, 48, 26, 26), "next": QRectF(146, 48, 26, 26)}
    CROSS = QRectF(294, 8, 18, 18)
    _TEXT, _RIGHT = 90, 306

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("ERIS - reproductor")
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setMouseTracking(True)
        self.track, self._cover, self._picture = None, QPixmap(), None
        self._over, self._grip, self._moved = "", None, False

    # ── what it shows ──

    def put(self, track, picture: bytes) -> None:
        self.track = track
        if picture != self._picture:
            self._picture, self._cover = picture, self._square(picture)
        if not self.isVisible():
            self.move(self.place())
            self.show()
        self.update()

    def _square(self, picture: bytes) -> QPixmap:
        """The middle of the picture, cut to the square it has."""
        whole = QPixmap()
        if not picture or not whole.loadFromData(picture) or whole.isNull():
            return QPixmap()
        side = round(self.COVER.width() * self.devicePixelRatioF())
        big = whole.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        return big.copy((big.width() - side) // 2, (big.height() - side) // 2, side, side)

    def place(self) -> QPoint:
        """Where he left it, or the bottom left corner of the main screen."""
        try:
            kept = json.loads(PLACE.read_text(encoding="utf-8"))
            where = QPoint(int(kept["x"]), int(kept["y"]))
            if any(s.availableGeometry().contains(where + QPoint(self.WIDTH // 2, self.HEIGHT // 2)) for s in QGuiApplication.screens()):
                return where
        except (OSError, ValueError, KeyError, TypeError):
            pass
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QPoint(MARGIN, MARGIN)
        area = screen.availableGeometry()
        return QPoint(area.left() + MARGIN, area.bottom() - self.HEIGHT - MARGIN)

    # ── the drawing ──

    def paintEvent(self, _event):  # noqa: N802 (Qt name)
        track = self.track
        if track is None:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(QPen(QColor(255, 255, 255, 38), 1))
        p.setBrush(QColor(12, 14, 24, 244))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
        self._draw_cover(p)
        width = self._RIGHT - self._TEXT
        self._write(p, track.title, QRectF(self._TEXT, 9, width - 20, 20), 10, QColor(244, 246, 252), bold=True)
        self._write(p, track.artist or track.app, QRectF(self._TEXT, 28, width - 20, 17), 8, QColor(160, 170, 192))
        for name, box in self.BUTTONS.items():
            self._draw_button(p, name, box)
        self._draw_time(p)
        p.setPen(QPen(QColor(255, 255, 255, 230 if self._over == "close" else 95), 1.6))
        inner = self.CROSS.adjusted(5, 5, -5, -5)
        p.drawLine(inner.topLeft(), inner.bottomRight())
        p.drawLine(inner.topRight(), inner.bottomLeft())
        p.end()

    def _draw_cover(self, p: QPainter) -> None:
        shape = QPainterPath()
        shape.addRoundedRect(self.COVER, 9, 9)
        p.save()
        p.setClipPath(shape)
        if self._cover.isNull():
            back = QLinearGradient(self.COVER.topLeft(), self.COVER.bottomRight())
            back.setColorAt(0, PINK.darker(170))
            back.setColorAt(1, QColor(40, 44, 92))
            p.fillRect(self.COVER, back)
            self._draw_note(p)
        else:
            p.drawPixmap(self.COVER, self._cover, QRectF(self._cover.rect()))
        p.restore()

    def _draw_note(self, p: QPainter) -> None:
        x, y = self.COVER.center().x(), self.COVER.center().y()
        p.setPen(QPen(QColor(255, 255, 255, 220), 3))
        p.drawPolyline(QPolygonF([QPointF(x - 9, y + 11), QPointF(x - 9, y - 12), QPointF(x + 11, y - 16), QPointF(x + 11, y + 7)]))
        p.setBrush(QColor(255, 255, 255, 220))
        p.drawEllipse(QPointF(x - 13, y + 12), 4, 3)
        p.drawEllipse(QPointF(x + 7, y + 8), 4, 3)

    @staticmethod
    def _write(p: QPainter, text: str, box: QRectF, size: int, color: QColor, bold: bool = False, right: bool = False) -> None:
        font = QFont("Segoe UI", size, QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
        p.setFont(font)
        p.setPen(color)
        side = Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft
        p.drawText(box, side | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine,
                   QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideRight, int(box.width())))

    def _can(self, name: str) -> bool:
        return self.track is not None and (name == "play" or name in self.track.can)

    def _draw_button(self, p: QPainter, name: str, box: QRectF) -> None:
        alive, over = self._can(name), self._over == name
        p.setPen(Qt.PenStyle.NoPen)
        if alive and (over or name == "play"):
            p.setBrush(QColor(PINK.red(), PINK.green(), PINK.blue(), 235 if over else 190) if name == "play" else QColor(255, 255, 255, 34))
            p.drawEllipse(box)
        p.setBrush(QColor(255, 255, 255, 235 if alive else 60))
        x, y = box.center().x(), box.center().y()
        if name == "play" and self.track.playing:
            p.drawRoundedRect(QRectF(x - 5, y - 5.5, 3.6, 11), 1, 1)
            p.drawRoundedRect(QRectF(x + 1.4, y - 5.5, 3.6, 11), 1, 1)
        elif name == "play":
            p.drawPolygon(QPolygonF([QPointF(x - 3.6, y - 6), QPointF(x - 3.6, y + 6), QPointF(x + 6, y)]))
        else:
            way = 1 if name == "next" else -1
            p.drawPolygon(QPolygonF([QPointF(x - 5 * way, y - 5.5), QPointF(x - 5 * way, y + 5.5), QPointF(x + 3.5 * way, y)]))
            p.drawRoundedRect(QRectF(min(x + 3.6 * way, x + 5.8 * way), y - 5.5, 2.2, 11), 1, 1)

    def _draw_time(self, p: QPainter) -> None:
        track = self.track
        if not track.length:
            return
        from core.pc_music import _clock
        self._write(p, f"{_clock(track.position)} / {_clock(track.length)}", QRectF(180, 52, self._RIGHT - 180, 18), 8,
                    QColor(160, 170, 192), right=True)
        line = QRectF(self._TEXT, 77, self._RIGHT - self._TEXT, 3)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 34))
        p.drawRoundedRect(line, 1.5, 1.5)
        gone = QRectF(line)
        gone.setWidth(max(3.0, line.width() * min(1.0, track.position / track.length)))
        ink = QLinearGradient(line.topLeft(), line.topRight())
        ink.setColorAt(0, PINK)
        ink.setColorAt(1, QColor(C.PRI) if QColor(C.PRI).isValid() else QColor(90, 170, 255))
        p.setBrush(ink)
        p.drawRoundedRect(gone, 1.5, 1.5)

    # ── the mouse ──

    def _what_is_at(self, where: QPointF) -> str:
        if self.CROSS.adjusted(-4, -4, 4, 4).contains(where):
            return "close"
        return next((name for name, box in self.BUTTONS.items() if box.contains(where) and self._can(name)), "")

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._grip, self._moved = event.globalPosition().toPoint() - self.pos(), False

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._grip is not None and event.buttons() & Qt.MouseButton.LeftButton:
            where = event.globalPosition().toPoint() - self._grip
            if self._moved or (where - self.pos()).manhattanLength() > _DRAG:
                self._move_to(where)
            return
        over = self._what_is_at(event.position())
        if over != self._over:
            self._over = over
            self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.ArrowCursor)
            self.update()

    def _move_to(self, where: QPoint) -> None:
        self._moved = True
        self.move(where)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self._grip is None:
            return
        self._grip = None
        if self._moved:
            self._keep_place()
            return
        name = self._what_is_at(event.position())
        if name == "close":
            self.hide()
        if name:
            _tell("pause" if name == "play" and self.track.playing else name)

    def leaveEvent(self, _event):  # noqa: N802
        self._over = ""
        self.update()

    def _keep_place(self) -> None:
        try:
            PLACE.parent.mkdir(parents=True, exist_ok=True)
            PLACE.write_text(json.dumps({"x": self.x(), "y": self.y()}), encoding="utf-8")
        except OSError as exc:
            print(f"[ERIS] [MÚSICA] No pude guardar dónde va el reproductor: {type(exc).__name__}")


def _tell(name: str) -> None:
    """What he pressed, for the watch: on its own thread, because a program may take seconds to obey."""
    from core import music_watch
    work = music_watch.dismiss if name == "close" else lambda: music_watch.press(name)
    threading.Thread(target=work, daemon=True, name="eris-music-card").start()


# ── from any thread ──────────────────────────────────────────────────────────

class _Bridge(QObject):
    put = pyqtSignal(object, bytes)
    hide = pyqtSignal()


_card: MusicCard | None = None
_bridge: _Bridge | None = None


def install() -> None:
    """Create the window and its bridge; call it on the GUI thread (main window)."""
    global _card, _bridge
    if _alive():
        return
    _card, _bridge = MusicCard(), _Bridge()
    _bridge.put.connect(_card.put)
    _bridge.hide.connect(_card.hide)


def _alive() -> bool:
    """The bridge exists and Qt has not deleted it (a closed QApplication does)."""
    if _bridge is None or _card is None:
        return False
    from PyQt6 import sip
    return not sip.isdeleted(_bridge) and not sip.isdeleted(_card)


def show(track, picture: bytes) -> bool:
    if _alive():
        _bridge.put.emit(track, bytes(picture or b""))
        return True
    return False


def hide() -> bool:
    if _alive():
        _bridge.hide.emit()
        return True
    return False
