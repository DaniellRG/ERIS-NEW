"""Copy the text of a part of the screen: he marks it with the mouse and it is on the clipboard.

``start`` freezes each screen under a veil (so what moves can be marked too), he drags over what he wants,
and ``core/screen_text.py`` reads it on this PC. Esc or the right button leave without copying. The picture
lives only in memory. A small pill next to the mark says how it went, whatever look Eris has. Everything here
runs on the thread of the windows; only the reading goes to another one.
"""
from __future__ import annotations

import os
import threading

from PyQt6.QtCore import QBuffer, QByteArray, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QFontMetrics, QGuiApplication, QImage, QPainter, QPen, QPixmap, QRegion
from PyQt6.QtWidgets import QWidget

from core import screen_text
from gui.widgets import bar_parts as parts
from gui.widgets.quick_menu import _foreground, _restore_foreground

HINT = "Marcá el texto que querés copiar"
LEAVE = "Esc para salir"
PATIENCE_MS = 60_000   # nobody marks anything: the screen is his again
SAID_MS = 2600
SMALLEST = 6           # less than this is a press, not a mark
HOTKEY_ID = 0xE219
_FLAGS = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool


def _picture(screen) -> QPixmap:
    return screen.grabWindow(0)


def _to_front(window) -> None:
    """Asked for by voice, Windows leaves the keyboard where it was."""
    window.activateWindow()
    if QGuiApplication.platformName() == "windows":
        from core.background_input import bring_to_front
        bring_to_front(int(window.winId()), wait=0)


def _esc_is_down() -> bool:
    if os.name != "nt":
        return False
    import ctypes
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)


def _png(picture: QImage) -> bytes:
    kept = QByteArray()
    buffer = QBuffer(kept)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    picture.save(buffer, "PNG", 80)  # quick rather than small
    return bytes(kept)


class Veil(QWidget):
    """One screen, still and a little dark, to be marked."""

    marked = pyqtSignal(object, QRect)  # what was marked (in real points) and where it is on the desktop
    left = pyqtSignal()

    def __init__(self, screen):
        super().__init__(None, _FLAGS)
        self.setWindowTitle("Eris - copiar texto")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.picture = _picture(screen)
        self.setGeometry(screen.geometry())
        self._from: QPoint | None = None
        self._to = QPoint()

    def box(self) -> QRect:
        if self._from is None:
            return QRect()
        x, y = sorted((self._from.x(), self._to.x())), sorted((self._from.y(), self._to.y()))
        return QRect(x[0], y[0], x[1] - x[0], y[1] - y[0]).intersected(self.rect())

    def mousePressEvent(self, event):  # noqa: N802 (Qt names)
        if event.button() == Qt.MouseButton.RightButton:
            self.left.emit()
        elif event.button() == Qt.MouseButton.LeftButton:
            self._from = self._to = event.position().toPoint()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._from is not None:
            self._to = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._from is None:
            return
        self._to = event.position().toPoint()
        box, self._from = self.box(), None
        if box.width() < SMALLEST or box.height() < SMALLEST:
            self.update()
            return
        across, down = self.picture.width() / self.width(), self.picture.height() / self.height()
        real = QRect(round(box.x() * across), round(box.y() * down), round(box.width() * across), round(box.height() * down))
        self.marked.emit(self.picture.toImage().copy(real), box.translated(self.pos()))

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.left.emit()

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.drawPixmap(self.rect(), self.picture)
        box = self.box()
        p.setClipRegion(QRegion(self.rect()).subtracted(QRegion(box)))
        p.fillRect(self.rect(), QColor(0, 0, 0, 105))
        p.setClipping(False)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if box.isValid():
            p.setPen(QPen(parts.accent(), 2))
            p.drawRoundedRect(QRectF(box).adjusted(-1, -1, 1, 1), 3, 3)
        else:
            self._hint(p)
        p.end()

    def _hint(self, p: QPainter) -> None:
        ruler = QFontMetrics(parts.font(14, True)), QFontMetrics(parts.font(13))
        first, second = (r.horizontalAdvance(words) + 2 for r, words in zip(ruler, (HINT, LEAVE)))
        wide = 20 + 20 + 10 + first + 14 + second + 20
        pill = QRectF((self.width() - wide) / 2, 64, wide, 44)
        _plate(p, pill)
        parts.icon(p, "scan", QRectF(pill.x() + 18, pill.y() + 12, 20, 20), parts.accent())
        parts.write(p, HINT, QRectF(pill.x() + 48, pill.y(), first, 44), 14, parts.TEXT, True)
        parts.write(p, LEAVE, QRectF(pill.x() + 48 + first + 14, pill.y(), second, 44), 13, parts.DIM)


def _plate(p: QPainter, box: QRectF) -> None:
    """The pill of the bar, never see-through: here there is no blur behind it."""
    from gui.widgets.form_parts import panel
    p.setPen(QPen(parts.EDGE, 1))
    p.setBrush(panel())
    p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), box.height() / 2, box.height() / 2)


class Pill(QWidget):
    """Says how it went, over everything, without taking the mouse or the keyboard."""

    def __init__(self):
        super().__init__(None, _FLAGS | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.words, self._drawing = "", "scan"
        self._gone = QTimer(self, singleShot=True)
        self._gone.timeout.connect(self.hide)

    def say(self, words: str, box: QRect, drawing: str, stay: bool) -> None:
        self.words, self._drawing = words, drawing
        screen = QGuiApplication.screenAt(box.center()) or QGuiApplication.primaryScreen()
        area = screen.geometry()
        wide = min(18 + 18 + 9 + QFontMetrics(parts.font(13.5)).horizontalAdvance(words) + 4 + 20, area.width() - 24)
        x = min(max(box.center().x() - wide // 2, area.left() + 12), area.right() - wide - 11)
        y = box.bottom() + 12 if box.bottom() + 12 + 40 < area.bottom() - 8 else box.top() - 52
        if y < area.top() + 8:  # the whole screen was marked
            y = area.bottom() - 110
        self.setGeometry(x, y, wide, 40)
        self._gone.stop()
        if not stay:
            self._gone.start(SAID_MS)
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        _plate(p, QRectF(self.rect()))
        parts.icon(p, self._drawing, QRectF(16, 11, 18, 18), parts.accent())
        parts.write(p, self.words, QRectF(43, 0, self.width() - 57, self.height()), 13.5, parts.TEXT)
        p.end()


class _Grab(QObject):
    """One time: from the veils to what is on the clipboard."""

    done = pyqtSignal(str, str)  # the text, and why there is none

    def __init__(self, reader):
        super().__init__()
        self.reader, self.where, self.previous = reader, QRect(), _foreground()
        self.veils = [Veil(screen) for screen in QGuiApplication.screens()]
        for veil in self.veils:
            veil.marked.connect(self._read)
            veil.left.connect(self.leave)
            veil.show()
            veil.raise_()
        here = QGuiApplication.screenAt(QCursor.pos())
        _to_front(next((v for v in self.veils if here and v.geometry() == here.geometry()), self.veils[0]))
        self.done.connect(self._told)
        self._free = not _esc_is_down()
        self._look = QTimer(self, interval=40)
        self._look.timeout.connect(self._watch)
        self._look.start()
        self._enough = QTimer(self, singleShot=True, interval=PATIENCE_MS)
        self._enough.timeout.connect(self.leave)
        self._enough.start()

    def _watch(self) -> None:
        """Esc leaves also when another program kept the keyboard."""
        down = _esc_is_down()
        if down and self._free:
            self.leave()
        self._free = not down

    def _away(self) -> None:
        self._look.stop()
        self._enough.stop()
        veils, self.veils = self.veils, []
        for veil in veils:
            veil.hide()
            veil.deleteLater()
        _restore_foreground(self.previous)

    def leave(self) -> None:
        if not self.veils:
            return
        self._away()
        self.reader.close()
        self._over()

    def _over(self) -> None:
        global _now
        _now = None
        QTimer.singleShot(0, lambda: self.objectName())  # kept until the signal that is ending it has returned

    def _read(self, picture: QImage, where: QRect) -> None:
        self.where = where
        self._away()
        _tell("Leyendo…", where, stay=True)
        threading.Thread(target=self._work, args=(picture,), daemon=True, name="eris-text").start()

    def _work(self, picture: QImage) -> None:
        text, why = "", ""
        try:
            text = self.reader.read(_png(picture))
        except screen_text.CannotRead as exc:
            why = str(exc)
        except Exception as exc:
            print(f"[ERIS] Copy text failed: {type(exc).__name__}")
            why = "No pude leerlo"
        self.done.emit(text, why)

    def _told(self, text: str, why: str) -> None:
        self._over()
        if not text:
            _tell(why or "No encontré texto ahí", self.where, "cross")
            return
        board = QGuiApplication.clipboard()
        board.setText(text)
        if board.text() != text:  # another program holds it
            _tell("No pude copiarlo: otro programa está usando el portapapeles", self.where, "cross")
            return
        first, *more = " ".join(text.split("\t")).split("\n")
        short = first if len(first) <= 46 else first[:45].rstrip() + "…"
        _tell(f"Copiado: {short}" + ("…" if more and not short.endswith("…") else ""), self.where, "check")


_now: _Grab | None = None
_pill: Pill | None = None


def _tell(words: str, where: QRect, drawing: str = "scan", stay: bool = False) -> None:
    global _pill
    if _pill is None:
        _pill = Pill()
    _pill.say(words, where, drawing, stay)


def veils() -> list:
    return _now.veils if _now else []


def start() -> bool:
    """Let him mark; False when it cannot be done here. On the thread of the windows."""
    global _now
    if _now is not None:
        return True
    if not screen_text.available():
        return False
    try:
        reader = screen_text.Reader()  # it gets ready while he marks
    except screen_text.CannotRead as exc:
        _tell(str(exc), QRect(QCursor.pos(), QSize(1, 1)), "cross")
        return False
    _now = _Grab(reader)
    return True


def start_hotkey(marshal) -> bool:
    """Ctrl+Alt+T from anywhere; ``marshal(fn)`` runs fn on the thread of the windows. ``text_hotkey_enabled: false`` turns it off."""
    from core.bar_desk import config
    if not screen_text.available() or config().get("text_hotkey_enabled", True) is False:
        return False
    from core import hotkeys
    return hotkeys.register(HOTKEY_ID, hotkeys.MOD_CONTROL | hotkeys.MOD_ALT | hotkeys.MOD_NOREPEAT, ord("T"),
                            lambda: marshal(start), name="Ctrl+Alt+T")


def cancel() -> None:
    if _now is not None:
        _now.leave()
