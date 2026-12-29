"""The pages of Eris's bar: music, calendar, files, copied things, notes, controls and programs.

They only draw what `core/bar_desk.py` brings (``put``) and say what the owner pressed (signals);
`gui/widgets/eris_bar.py` joins both. The small pieces are in `gui/widgets/bar_parts.py`.
"""
from __future__ import annotations

import os
import time
from collections import deque
from datetime import date

from PyQt6.QtCore import QFileInfo, QMimeData, QRect, QRectF, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDrag, QFontMetrics, QImageReader, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QAbstractButton, QApplication, QFileIconProvider, QGridLayout, QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget,
)

from core import bar_jobs, bar_keep, bar_pc, lyrics, radios, screen_text
from gui.widgets import bar_parts as parts
from gui.widgets.bar_parts import (
    CARD, DIM, EDGE, FAINT, GROOVE, HOVER, INK, RAISED, SOFT, SURE_FOR, TEXT, Card, IconButton, Line, MusicCard, Scroll, Sized, WordButton,
    accent, css, draw_cover, font, icon, letters_for, scroll_style, write, write_two,
)

MONTHS = ("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre")
DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_MIDDLE, _RIGHT = Qt.AlignmentFlag.AlignHCenter, Qt.AlignmentFlag.AlignRight


class Slider(Sized, QWidget):
    """A thick groove that is dragged, pressed or rolled over. ``moved`` while it moves."""

    moved = pyqtSignal(int)

    def __init__(self, words: str, parent=None, thick: int = 6):
        super().__init__(parent)
        self.value, self._thick, self._held, self._mine_until = 0, thick, False, 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(words)
        self.setToolTip(words)

    def put(self, value) -> None:
        """What the PC says, unless he is moving it: the answer comes a moment later."""
        if value is not None and not self._held and time.monotonic() > self._mine_until and value != self.value:
            self.value = int(value)
            self.update()

    def _to(self, value: float) -> None:
        value = max(0, min(100, round(value)))
        self._mine_until = time.monotonic() + 1.5
        if value != self.value:
            self.value = value
            self.update()
            self.moved.emit(value)

    def _at(self, event) -> float:
        room = self.width() - 12
        return (self.spot(event).x() - 6) * 100 / max(1, room)

    def mousePressEvent(self, event):  # noqa: N802 (Qt name)
        self._held = True
        self._to(self._at(event))

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._held:
            self._to(self._at(event))

    def mouseReleaseEvent(self, _event):  # noqa: N802
        self._held = False
        self.update()

    def wheelEvent(self, event):  # noqa: N802
        self._to(self.value + (4 if event.angleDelta().y() > 0 else -4))
        event.accept()

    def enterEvent(self, _event):  # noqa: N802
        self.update()

    leaveEvent = enterEvent

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        room, middle, half = self.width() - 12, self.height() / 2, self._thick / 2
        p.setBrush(GROOVE)
        p.drawRoundedRect(QRectF(6, middle - half, room, self._thick), half, half)
        p.setBrush(TEXT)
        long = room * self.value / 100
        if long > 0:
            p.drawRoundedRect(QRectF(6, middle - half, max(self._thick, long), self._thick), half, half)
        side = 7 if self._held or self.underMouse() else 5.5
        p.drawEllipse(QRectF(6 + long - side, middle - side, 2 * side, 2 * side))
        p.end()


class Roll(Scroll):
    """A row or a column of things that is moved with the wheel. ``fill`` builds it again only when it changed."""

    def __init__(self, parent=None, across: bool = False, gap: int = 0):
        super().__init__(parent)
        self._across, self._gap, self._key = across, gap, None
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff if across else Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def fill(self, key, make) -> bool:
        """``make(inside)`` gives the widgets, which live ``inside``. True when it was built again."""
        if key == self._key:
            return False
        self._key = key
        bar = self.horizontalScrollBar() if self._across else self.verticalScrollBar()
        at = bar.value()
        inside = QWidget(self)
        inside.setStyleSheet("background:transparent;")
        line = QHBoxLayout(inside) if self._across else QVBoxLayout(inside)
        line.setContentsMargins(0, 0, 0 if self._across else self.px(4), 0)
        line.setSpacing(self.px(self._gap))
        for widget in make(inside):
            line.addWidget(widget)
        line.addStretch(1)
        self.setWidget(inside)
        bar.setValue(at)
        return True

    def wheelEvent(self, event):  # noqa: N802
        if not self._across:
            return super().wheelEvent(event)
        bar = self.horizontalScrollBar()
        bar.setValue(bar.value() - event.angleDelta().y())
        event.accept()


def nothing(p: QPainter, box: QRectF, drawing: str, words: str, more: str = "") -> None:
    """An empty place says what goes there."""
    middle = box.center().y()
    icon(p, drawing, QRectF(box.center().x() - 13, middle - 42, 26, 26), DIM)
    write(p, words, QRectF(box.left(), middle - 6, box.width(), 20), 14, TEXT, True, _MIDDLE)
    write(p, more, QRectF(box.left(), middle + 15, box.width(), 18), 12, DIM, align=_MIDDLE)


# ── the first page ───────────────────────────────────────────────────────────

class DayCard(Card):
    """Today, like the leaf of a calendar."""

    def __init__(self, parent=None):
        super().__init__(parent, tip="Abrir el calendario")

    def draw(self, p, shape):
        today = date.today()
        write(p, DAYS[today.weekday()].capitalize(), QRectF(14, 12, self.width() - 28, 18), 12.5, accent(), True)
        write(p, str(today.day), QRectF(14, 29, 60, 36), 31, TEXT)
        write(p, f"{MONTHS[today.month - 1]}", QRectF(14, 63, self.width() - 28, 15), 11.5, DIM)


class NotesCard(Card):
    def __init__(self, parent=None):
        super().__init__(parent, tip="Abrir las notas")
        self.text = ""

    def put(self, text) -> None:
        self.text = text or ""
        self.update()

    def draw(self, p, shape):
        wide, rows = self.width() - 28, [row.strip() for row in self.text.splitlines() if row.strip()]
        icon(p, "words", QRectF(self.width() - 38, 14, 20, 20), DIM if rows else FAINT)
        write(p, "Notas", QRectF(14, 13, wide - 24, 22), 14, TEXT, True)
        for at, row in enumerate(rows[-2:] or ["Anotá lo que quieras"]):
            write(p, row, QRectF(14, 39 + at * 18 + (0 if rows else 13), wide, 17), 12.5, DIM)


class Sheet(Sized, QPlainTextEdit):
    """Where he writes as much as he wants."""


class NotesPanel(Card):
    """One sheet that is kept by itself while he writes."""

    written = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.edit = Sheet(self)
        self.edit.setPlaceholderText("Escribí acá. Se guarda solo.")
        self.edit.setAccessibleName("Notas")
        self.edit.setFont(font(self.px(13)))
        self.edit.setStyleSheet(f"QPlainTextEdit{{background:transparent;border:none;color:{css(TEXT)};"
                                f"selection-background-color:{accent().name()};selection-color:{INK.name()};}}"
                                + scroll_style(self.unit).replace("QScrollArea{background:transparent;border:none;}", ""))
        palette = self.edit.palette()
        palette.setColor(palette.ColorRole.PlaceholderText, DIM)
        self.edit.setPalette(palette)
        self._kept = ""
        self._later = QTimer(self)
        self._later.setSingleShot(True)
        self._later.timeout.connect(self.keep)
        self.edit.textChanged.connect(lambda: self._later.start(700))

    def resizeEvent(self, _event):  # noqa: N802
        self.edit.setGeometry(11, 36, self.width() - 18, self.height() - 44)

    def keep(self) -> None:
        text = self.edit.toPlainText()
        if text != self._kept:
            self._kept = text
            self.written.emit(text)

    def put(self, text) -> None:
        """What is kept (Eris may have added a line); never under his fingers."""
        text = text or ""
        if self.edit.hasFocus() or self._later.isActive() or text == self.edit.toPlainText():
            return
        self._kept = text
        self.edit.setPlainText(text)
        self._later.stop()

    def draw(self, p, shape):
        write(p, "Notas", QRectF(16, 12, 100, 22), 15, TEXT, True)


# ── what is being worked on ──────────────────────────────────────────────────

class JobChip(Card):
    """One job: who does it, what it is, since when, and a button to stop it."""

    stop = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job, self.stopping = {}, False
        self.button = IconButton("stop", "Parar", self, 30, 19)
        self.button.clicked.connect(self._stop)

    def _stop(self) -> None:
        self.stopping = True
        self.put(self.job)
        self.stop.emit(self.job["key"])

    def resizeEvent(self, _event):  # noqa: N802
        self.button.move(self.width() - 37, (self.height() - 30) // 2)

    def put(self, job: dict) -> None:
        self.job = job
        self.button.setVisible(job["stop"] and not self.stopping)
        self.button.say(f"Parar: {job['who']}")
        self.setToolTip(job["what"][:300])
        self.update()

    def draw(self, p, shape):
        right = self.width() - (42 if self.job["stop"] else 14)
        icon(p, self.job["drawing"], QRectF(13, self.height() / 2 - 9, 18, 18), accent())
        took = bar_jobs.lasted(self.job["since"])
        write(p, took, QRectF(right - 70, 5, 70, 17), 11, DIM, align=_RIGHT)
        write(p, self.job["who"], QRectF(41, 5, right - 41 - (58 if took else 0), 17), 12.5, TEXT, True)
        write(p, "Parando" if self.stopping else self.job["what"], QRectF(41, 22, right - 41, 16), 11.5, DIM)


class JobsRow(Sized, QWidget):
    """The jobs side by side under the cards of the first page, those he can stop first."""

    stop = pyqtSignal(str)
    MOST, TALL = 3, 44

    def __init__(self, parent=None):
        super().__init__(parent)
        self.jobs, self.chips = [], []

    def put(self, jobs: list) -> None:
        if len(jobs) > self.MOST:
            rest = jobs[self.MOST - 1:]
            jobs = jobs[:self.MOST - 1] + [{"key": "more", "who": f"Y {len(rest)} más", "what": ", ".join(
                f"{j['who']}: {j['what'][:60]}" for j in rest), "drawing": "check", "since": None, "stop": False}]
        same = [(j["key"], j["what"]) for j in jobs] == [(j["key"], j["what"]) for j in self.jobs]
        self.jobs = jobs
        if not same:
            stopping = {chip.job["key"] for chip in self.chips if chip.stopping}
            for chip in self.chips:
                chip.hide()
                chip.deleteLater()
            self.chips = []
            for job in jobs:
                chip = JobChip(self)
                chip.stopping = job["key"] in stopping
                chip.stop.connect(self.stop)
                self.chips.append(chip)
        for chip, job in zip(self.chips, jobs):
            chip.put(job)
            chip.show()
        self._lay()

    def resizeEvent(self, _event):  # noqa: N802
        self._lay()

    def _lay(self) -> None:
        many = len(self.chips)
        for at, chip in enumerate(self.chips):
            wide = (self.width() - 10 * (many - 1)) / many
            left = round(at * (wide + 10))
            chip.setGeometry(left, 0, round(at * (wide + 10) + wide) - left, self.TALL)


# ── music ────────────────────────────────────────────────────────────────────

class BigMusic(MusicCard):
    """The song in large, with the volume of the PC."""

    SIDE, LEFT = 158, 192

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mute = IconButton("volume", "Silenciar la PC", self, 28, 17)
        self.volume = Slider("Volumen", self)
        self.out = IconButton("headphones", "Elegir por dónde suena", self, 28, 17)
        self.muted = False

    def resizeEvent(self, _event):  # noqa: N802
        self._lay()
        y = self.height() - 42
        self.mute.move(self.LEFT - 6, y)
        self.volume.setGeometry(self.LEFT + 24, y, self.width() - 48 - self.LEFT - 24, 28)
        self.out.move(self.width() - 44, y)

    def _middle(self) -> tuple:
        return self.LEFT + (self.width() - 16 - self.LEFT) / 2, 122, 12

    def put_volume(self, facts) -> None:
        for piece in (self.mute, self.volume, self.out):
            piece.setVisible(facts is not None)
        if facts:
            self.muted = facts["muted"]
            self.mute.look("volume_off" if self.muted else "volume", self.muted, "Devolverle el sonido a la PC" if self.muted else "Silenciar la PC")
            self.mute.hot = QColor(255, 99, 88)
            self.volume.put(facts["level"])
            self.out.say(f"Suena por {facts['name']}. Tocá para cambiarlo" if facts["name"] else "Elegir por dónde suena")

    def bar(self) -> QRectF:
        return QRectF(self.LEFT, 76, self.width() - 16 - self.LEFT, 4)

    def draw(self, p, shape):
        if self.track is None:
            side = self.height() - 32
            box = QRectF(16, 16, side, side)
            path = QPainterPath()
            path.addRoundedRect(box, 14, 14)
            p.fillPath(path, RAISED)
            icon(p, "note", QRectF(box.center().x() - 24, box.center().y() - 24, 48, 48), DIM)
            write(p, "No suena nada", QRectF(self.LEFT, 34, self.width() - self.LEFT - 16, 24), 17, TEXT, True)
            write(p, "Tocá para pedirle una canción a Eris", QRectF(self.LEFT, 60, self.width() - self.LEFT - 16, 20), 13, DIM)
            return
        self.tinted(p, shape)
        side = self.height() - 32
        draw_cover(p, self._cover, QRectF(16, 16, side, side), 14)
        wide = self.width() - self.LEFT - 16
        write(p, self.track.title, QRectF(self.LEFT, 15, wide, 26), 17, TEXT, True)
        write(p, self.track.artist or self.track.app, QRectF(self.LEFT, 41, wide, 20), 13, DIM)
        self.draw_line(p, QRectF(self.LEFT, 84, 60, 16), QRectF(self.width() - 76, 84, 60, 16))


class WordsCard(Card):
    """The words of the song, the line that is sung in the middle; without them, how loud it sounds."""

    chosen = pyqtSignal(str)  # the speakers he picked

    def __init__(self, parent=None):
        super().__init__(parent)
        self.track, self.words, self._seen = None, None, 0.0
        self._rolled, self._loud = 0.0, deque([0.0] * 34, maxlen=34)
        self._meter = bar_pc.Meter()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._each_moment)
        self._outs = Roll(self)
        self._outs.hide()
        self._back = IconButton("cross", "Volver a la canción", self, 26, 15)
        self._back.clicked.connect(self.hide_outputs)
        self._back.hide()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self._timer.start(50)

    def hideEvent(self, event):  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

    def resizeEvent(self, _event):  # noqa: N802
        self._outs.setGeometry(10, 42, self.width() - 16, self.height() - 50)
        self._back.move(self.width() - 36, 10)

    # the speakers
    def show_outputs(self, outputs: list, now: str) -> None:
        def make(inside):
            for ident, name in outputs:
                row = Row(name, name == now, inside)
                row.clicked.connect(lambda _=False, i=ident: self._choose(i))
                yield row
        self._outs.fill((tuple(outputs), now), make)
        self._outs.show()
        self._back.show()
        self.update()

    def _choose(self, ident: str) -> None:
        self.hide_outputs()
        self.chosen.emit(ident)

    def hide_outputs(self) -> None:
        self._outs.hide()
        self._back.hide()
        self.update()

    # the song
    def put(self, track, words) -> None:
        if (track and track.title) != (self.track and self.track.title):
            self._rolled = 0.0
        self.track, self.words, self._seen = track, words, time.monotonic()
        self.update()

    def _timed(self) -> list:
        return (self.words or {}).get("timed", []) if self.track and self.track.length else []

    def _each_moment(self) -> None:
        if self._outs.isVisible() or not self.track:
            return
        if not self._timed() and not (self.words or {}).get("plain"):
            self._loud.append(self._meter.level() if self.track.playing else 0.0)
        self.update()

    def wheelEvent(self, event):  # noqa: N802
        self._rolled = max(0.0, self._rolled - event.angleDelta().y() / 3)
        self.update()

    def draw(self, p, shape):
        if self._back.isVisibleTo(self):
            write(p, "¿Por dónde suena?", QRectF(16, 12, self.width() - 60, 22), 15, TEXT, True)
            return
        box = QRectF(18, 14, self.width() - 36, self.height() - 28)
        if self.track is None:
            nothing(p, box, "words", "La letra", "Aparece acá cuando suena algo")
            return
        timed, plain = self._timed(), (self.words or {}).get("plain", [])
        p.setClipRect(box)
        if timed:
            passed = time.monotonic() - self._seen if self.track.playing else 0.0
            self._sing(p, box, [words for _, words in timed], lyrics.line_at(timed, self.track.position + passed))
        elif plain:
            y = box.top() - self._rolled
            for row in plain:
                y += self._line(p, row, QRectF(box.left(), y, box.width(), 0), 13.5, TEXT, False) + 5
            self._rolled = min(self._rolled, max(0.0, y + self._rolled - box.bottom()))
        else:
            self._draw_loud(p, box)
        p.setClipping(False)

    @staticmethod
    def _line(p, text, box, px, color, bold, show: bool = True) -> float:
        """A line that may take two rows; its height."""
        letters, flags = letters_for(p, px, bold), int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft)
        tall = QFontMetrics(letters).boundingRect(QRect(0, 0, int(box.width()), 999), flags, text or " ").height()
        if show:
            p.setFont(letters)
            p.setPen(color)
            p.drawText(QRectF(box.left(), box.top(), box.width(), tall), flags, text)
        return tall

    def _sing(self, p, box, rows: list, now: int) -> None:
        gap, first = 9, max(0, now)
        y = box.center().y() - 26
        for row in range(first, min(len(rows), first + 6)):
            sung, where = row == now, QRectF(box.left(), y, box.width(), 0)
            look = (16 if sung else 13.5, TEXT if sung else DIM, sung)
            if y + self._line(p, rows[row] or "♪", where, *look, show=False) > box.bottom():
                break  # half a line cannot be read
            y += self._line(p, rows[row] or "♪", where, *look) + gap
        y = box.center().y() - 26
        for row in range(first - 1, max(-1, first - 4), -1):
            where = QRectF(box.left(), 0, box.width(), 0)
            y -= self._line(p, rows[row] or "♪", where, 13.5, SOFT, False, show=False) + gap
            self._line(p, rows[row] or "♪", QRectF(box.left(), y, box.width(), 0), 13.5, SOFT, False)

    def _draw_loud(self, p, box) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent())
        pitch, middle = box.width() / len(self._loud), box.center().y() - 12
        for at, loud in enumerate(self._loud):
            tall = 3 + min(1.0, loud) * (box.height() - 60)
            p.drawRoundedRect(QRectF(box.left() + at * pitch, middle - tall / 2, pitch * 0.5, tall), pitch / 4, pitch / 4)
        write(p, "Buscando la letra" if self.words is None else "Esta canción no tiene letra",
              QRectF(box.left(), box.bottom() - 20, box.width(), 18), 12, DIM, align=_MIDDLE)


class Row(Sized, QAbstractButton):
    """One choice in a list; the one in use has a tick."""

    def __init__(self, words: str, on: bool, parent=None):
        super().__init__(parent)
        self.setText(words)
        self.setToolTip(words)
        self._on = on
        self.setFixedHeight(30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, _event):  # noqa: N802
        self.update()

    leaveEvent = enterEvent

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if self.underMouse() or self.hasFocus():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(RAISED)
            p.drawRoundedRect(self.rect(), 9, 9)
        write(p, self.text(), QRectF(8, 0, self.width() - 38, 30), 13, TEXT if self._on else DIM, self._on)
        if self._on:
            icon(p, "check", QRectF(self.width() - 25, 7, 16, 16), accent(), 2.4)
        p.end()


# ── calendar ─────────────────────────────────────────────────────────────────

class MonthCard(Card):
    """A month in six rows; the days that hold something have a dot."""

    picked = pyqtSignal(object)
    turned = pyqtSignal()
    TOP, TALL = 62, 27.5

    def __init__(self, parent=None):
        super().__init__(parent)
        self.day = date.today()
        self.year, self.month = self.day.year, self.day.month
        self.full: set = set()
        self._over = None
        self.setMouseTracking(True)
        self._now = WordButton("Hoy", self)
        self._before = IconButton("left", "Mes anterior", self, 26, 16)
        self._after = IconButton("right", "Mes siguiente", self, 26, 16)
        self._now.clicked.connect(lambda: self.pick(date.today()))
        self._before.clicked.connect(lambda: self.turn(-1))
        self._after.clicked.connect(lambda: self.turn(1))

    def resizeEvent(self, _event):  # noqa: N802
        self._now.setGeometry(self.width() - 124, 10, 52, 26)
        self._before.move(self.width() - 68, 10)
        self._after.move(self.width() - 40, 10)

    def days(self) -> list:
        return bar_keep.month_days(self.year, self.month)

    def turn(self, months: int) -> None:
        at = self.year * 12 + self.month - 1 + months
        if 12 <= at < 9998 * 12:
            self.year, self.month = at // 12, at % 12 + 1
            self.turned.emit()
            self.update()

    def pick(self, day: date) -> None:
        self.day = day
        if (day.year, day.month) != (self.year, self.month):
            self.year, self.month = day.year, day.month
            self.turned.emit()
        self.picked.emit(day)
        self.update()

    def box(self, at: int) -> QRectF:
        wide = (self.width() - 24) / 7
        return QRectF(12 + at % 7 * wide, self.TOP + at // 7 * self.TALL, wide, self.TALL)

    def _under(self, event):
        where = self.spot(event)
        return next((at for at in range(42) if self.box(at).contains(where)), None)

    def mouseMoveEvent(self, event):  # noqa: N802
        over = self._under(event)
        if over != self._over:
            self._over = over
            self.setCursor(Qt.CursorShape.ArrowCursor if over is None else Qt.CursorShape.PointingHandCursor)
            self.update()

    def leaveEvent(self, _event):  # noqa: N802
        self._over = None
        self.update()

    def mouseReleaseEvent(self, event):  # noqa: N802
        at = self._under(event)
        if at is not None:
            self.pick(self.days()[at])

    def wheelEvent(self, event):  # noqa: N802
        self.turn(-1 if event.angleDelta().y() > 0 else 1)
        event.accept()

    def draw(self, p, shape):
        write(p, f"{MONTHS[self.month - 1]} de {self.year}", QRectF(18, 11, self.width() - 150, 24), 15, TEXT, True)
        for at, letter in enumerate("LMMJVSD"):
            write(p, letter, QRectF(self.box(at).left(), 42, self.box(at).width(), 18), 11, SOFT, align=_MIDDLE)
        today = date.today()
        for at, day in enumerate(self.days()):
            box = self.box(at)
            disc = QRectF(box.center().x() - 12.5, box.center().y() - 12.5, 25, 25)
            chosen = day == self.day
            if chosen or at == self._over:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush((accent() if day == today else TEXT) if chosen else RAISED)
                p.drawEllipse(disc)
            ink = INK if chosen else accent() if day == today else TEXT if day.month == self.month else FAINT
            write(p, str(day.day), box, 13, ink, chosen or day == today, _MIDDLE)
            if day.isoformat() in self.full and not chosen:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(accent())
                p.drawEllipse(QRectF(box.center().x() - 1.8, box.bottom() - 4.4, 3.6, 3.6))


class DayRow(Sized, QWidget):
    gone = pyqtSignal()
    _DRAWING = {"reminder": "bell", "event": "calendar", "task": "check"}

    def __init__(self, entry: dict, parent=None):
        super().__init__(parent)
        self.entry = entry
        self.setFixedHeight(32)
        self.setToolTip(entry["title"])
        self.cross = IconButton("cross", "Quitarlo", self, 24, 13)
        self.cross.clicked.connect(self.gone)

    def resizeEvent(self, _event):  # noqa: N802
        self.cross.move(self.width() - 26, 4)

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        icon(p, self._DRAWING[self.entry["source"]], QRectF(4, 8, 16, 16), accent())
        write(p, self.entry["hour"] or "Todo el día", QRectF(30, 0, 78, 32), 12.5, DIM)
        write(p, self.entry["title"], QRectF(110, 0, self.width() - 142, 32), 13.5, TEXT)
        p.end()


class AgendaCard(Card):
    """What the chosen day holds, and a line to add something to it."""

    added = pyqtSignal(str, str)        # day, words
    removed = pyqtSignal(str, object)   # where it is kept, which one

    def __init__(self, parent=None):
        super().__init__(parent)
        self.day, self.entries = date.today(), []
        self.rows = Roll(self)
        self.line = Line("Agregar: 15:00 dentista", self)
        self.line.returnPressed.connect(self._add)

    def resizeEvent(self, _event):  # noqa: N802
        self.rows.setGeometry(14, 44, self.width() - 22, self.height() - 44 - 44)
        self.line.setGeometry(40, self.height() - 38, self.width() - 54, 28)

    def _add(self) -> None:
        words = self.line.text().strip()
        if words:
            self.line.clear()
            self.added.emit(self.day.isoformat(), words)

    def show_day(self, day: date) -> None:
        self.day = day
        self.put(self.entries)

    def put(self, entries) -> None:
        self.entries = entries or []
        ours = [e for e in self.entries if e["day"] == self.day.isoformat()]

        def make(inside):
            for entry in ours:
                row = DayRow(entry, inside)
                row.gone.connect(lambda e=entry: self.removed.emit(e["source"], e["id"]))
                yield row
        self.rows.fill([self.day, ours], make)
        self.rows.setVisible(bool(ours))
        self.update()

    def draw(self, p, shape):
        away = (self.day - date.today()).days
        near = {0: "Hoy", 1: "Mañana", -1: "Ayer"}.get(away, "")
        words = f"{DAYS[self.day.weekday()]} {self.day.day} de {MONTHS[self.day.month - 1].lower()}"
        write(p, f"{near}, {words}" if near else words.capitalize(), QRectF(18, 11, self.width() - 36, 24), 15, TEXT, True)
        if not self.rows.isVisibleTo(self):
            nothing(p, QRectF(0, 40, self.width(), self.height() - 80), "calendar", "Nada anotado",
                    "Con una hora, Eris te avisa. Sin hora, queda anotado.")
        y = round(self.height() - 24)
        p.setPen(QPen(DIM, 1.6, cap=Qt.PenCapStyle.RoundCap))
        p.drawLine(20, y, 30, y)
        p.drawLine(25, y - 5, 25, y + 5)


# ── files ────────────────────────────────────────────────────────────────────

_PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")


def file_picture(path: str, side: int, ratio: float) -> QPixmap:
    """A small copy of an image, or the icon the PC gives to that kind of file."""
    real = round(side * ratio)
    if path.lower().endswith(_PICTURES):
        reader = QImageReader(path)
        size = reader.size()
        if size.isValid() and size.width() * size.height() < 60_000_000:
            reader.setScaledSize(size.scaled(QSize(real, real), Qt.AspectRatioMode.KeepAspectRatioByExpanding))
            image = reader.read()
            if not image.isNull():
                cut = QPixmap.fromImage(image.copy((image.width() - real) // 2, (image.height() - real) // 2, real, real))
                cut.setDevicePixelRatio(ratio)
                return cut
    return QFileIconProvider().icon(QFileInfo(path)).pixmap(QSize(side, side), ratio)


class FileTile(Card):
    """A file at hand: a press opens it, dragging takes it to another program."""

    phone, give, gone = pyqtSignal(), pyqtSignal(), pyqtSignal()

    def __init__(self, file: dict, parent=None):
        super().__init__(parent, tip=file["path"])
        self.file = file
        self.setFixedSize(124, 134)
        self._picture = file_picture(file["path"], 44, self.sharp())
        self._image = file["path"].lower().endswith(_PICTURES)
        self._held = None
        self._buttons = []
        for at, (name, words, signal) in enumerate((("chat", "Dárselo a Eris", self.give), ("phone", "Mandarlo a tu teléfono por Telegram", self.phone),
                                                    ("cross", "Quitarlo de acá (el archivo no se borra)", self.gone))):
            button = IconButton(name, words, self, 28, 15)
            button.move(16 + at * 32, 100)
            button.clicked.connect(signal)
            button.setVisible(False)
            self._buttons.append(button)

    def enterEvent(self, _event):  # noqa: N802
        for button in self._buttons:
            button.setVisible(button is not self._buttons[1] or not self.file["folder"])
        self.update()

    def leaveEvent(self, _event):  # noqa: N802
        for button in self._buttons:
            button.setVisible(False)
        self.update()

    def mousePressEvent(self, event):  # noqa: N802
        self._held = event.position().toPoint()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._held is None or (event.position().toPoint() - self._held).manhattanLength() < QApplication.startDragDistance():
            return
        self._held = None
        drag, what = QDrag(self), QMimeData()
        what.setUrls([QUrl.fromLocalFile(self.file["path"])])
        drag.setMimeData(what)
        drag.setPixmap(self._picture)
        drag.exec(Qt.DropAction.CopyAction)  # never a move: the program would take the file away

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self._held is not None:
            self._held = None
            super().mouseReleaseEvent(event)

    def draw(self, p, shape):
        box = QRectF(self.width() / 2 - 22, 14, 44, 44)
        if self._image:
            draw_cover(p, self._picture, box, 9)
        else:
            p.drawPixmap(box, self._picture, QRectF(self._picture.rect()))
        write(p, self.file["name"], QRectF(10, 64, self.width() - 20, 18), 12.5, TEXT, align=_MIDDLE,
              cut=Qt.TextElideMode.ElideMiddle)
        if not self.underMouse():
            kind = "Carpeta" if self.file["folder"] else f"{os.path.splitext(self.file['name'])[1][1:5].upper() or 'Archivo'}, {bar_keep.size_said(self.file['size'])}"
            write(p, kind, QRectF(8, 84, self.width() - 16, 16), 11.5, DIM, align=_MIDDLE)


class FilesPage(Sized, QWidget):
    chosen, cleared = pyqtSignal(), pyqtSignal()
    opened, phone, give, gone = pyqtSignal(str), pyqtSignal(str), pyqtSignal(str), pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.files, self.over = None, False
        self.tiles = Roll(self, across=True, gap=10)
        self._pick = WordButton("Elegir archivos", self)
        self._pick.setCheckable(True)
        self._pick.setChecked(True)  # it looks filled, as a button of the page
        self._pick.clicked.connect(lambda: (self._pick.setChecked(True), self.chosen.emit()))
        self._clear = WordButton("Vaciar", self, plain=True)
        self._clear.clicked.connect(self.cleared)
        self.put([])

    def resizeEvent(self, _event):  # noqa: N802
        self.tiles.setGeometry(0, 0, self.width(), 136)
        self._pick.setGeometry(0, self.height() - 30, self._pick.wants().width(), 28)
        self._clear.setGeometry(self.width() - 60, self.height() - 30, 56, 28)

    def put(self, files) -> None:
        self.files = files or []

        def make(inside):
            for file in self.files:
                tile = FileTile(file, inside)
                for signal, to in ((tile.pressed, self.opened), (tile.phone, self.phone), (tile.give, self.give), (tile.gone, self.gone)):
                    signal.connect(lambda path=file["path"], to=to: to.emit(path))
                yield tile
        self.tiles.fill(self.files, make)
        self.tiles.setVisible(bool(self.files))
        self._clear.setVisible(bool(self.files))
        self.update()

    def light_up(self, on: bool) -> None:
        self.over = on
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        box = QRectF(1, 1, self.width() - 2, 134)
        if not self.files or self.over:
            p.setPen(QPen(accent() if self.over else FAINT, 1.4, Qt.PenStyle.DashLine))
            p.setBrush(HOVER if self.over else Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(box, 16, 16)
        if not self.files:
            nothing(p, box, "folder", "Soltá archivos acá", "Quedan a mano para arrastrarlos a otro lado, dárselos a Eris o mandarlos al teléfono")
        else:
            words = "1 archivo" if len(self.files) == 1 else f"{len(self.files)} archivos"
            write(p, words, QRectF(self._pick.width() + 16, self.height() - 30, 200, 28), 12.5, DIM)
        p.end()


# ── what was copied ──────────────────────────────────────────────────────────

class ClipTile(Card):
    """One copied thing: a press copies it again."""

    pin, gone, opened = pyqtSignal(), pyqtSignal(), pyqtSignal()
    _SAID = {"text": "Texto", "link": "Enlace", "code": "Código", "color": "Color", "image": "Imagen"}

    def __init__(self, item: dict, parent=None):
        super().__init__(parent, tip=item["text"][:600] or "Imagen")
        self.item = item
        self.setFixedSize(168, 138)
        self._picture = QPixmap()
        if item["picture"]:
            self._picture.loadFromData(item["picture"])
        self._star = IconButton("star", "Dejar de fijarlo" if item["pinned"] else "Fijarlo", self, 26, 14)
        self._star.lit = item["pinned"]
        self._open = IconButton("out", "Abrir el enlace", self, 26, 14)
        self._cross = IconButton("cross", "Quitarlo", self, 26, 14)
        for button, x, signal in ((self._star, 110, self.pin), (self._open, 82, self.opened), (self._cross, 136, self.gone)):
            button.move(x, 106)
            button.clicked.connect(signal)
        self._show(False)

    def _show(self, over: bool) -> None:
        self._star.setVisible(over or self.item["pinned"])
        self._cross.setVisible(over)
        self._open.setVisible(over and self.item["kind"] == "link")

    def enterEvent(self, _event):  # noqa: N802
        self._show(True)
        self.update()

    def leaveEvent(self, _event):  # noqa: N802
        self._show(False)
        self.update()

    def draw(self, p, shape):
        kind, box = self.item["kind"], QRectF(14, 12, self.width() - 28, 88)
        if kind == "image":
            seen = self._picture.size().scaled(box.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
            draw_cover(p, self._picture, QRectF(box.left(), box.top(), seen.width(), seen.height()), 7)
        elif kind == "color":
            path = QPainterPath()
            path.addRoundedRect(QRectF(14, 14, self.width() - 28, 54), 10, 10)
            p.fillPath(path, QColor(self.item["text"].strip()))
            p.strokePath(path, QPen(EDGE, 1))
            write(p, self.item["text"].strip().upper(), QRectF(14, 76, box.width(), 20), 14, TEXT, True)
        else:
            p.setFont(letters_for(p, 12.5))
            p.setPen(accent() if kind == "link" else TEXT)
            p.save()
            p.setClipRect(box)
            p.drawText(box, int(Qt.TextFlag.TextWrapAnywhere if kind != "text" else Qt.TextFlag.TextWordWrap), self.item["text"].strip()[:400])
            p.restore()
        write(p, bar_keep.ago(time.time() - self.item["at"]) if self.underMouse() else self._SAID[kind], QRectF(14, 108, 90, 20), 11.5, DIM)


class ClipboardPage(Sized, QWidget):
    copied = pyqtSignal(int)
    link = pyqtSignal(str)
    KINDS = (("", "Todo"), ("pinned", "Fijado"), ("text", "Texto"), ("link", "Enlaces"), ("image", "Imágenes"), ("color", "Colores"), ("code", "Código"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.kind, self._filters = "", []
        x = 0
        for kind, words in self.KINDS:
            button = WordButton(words, self)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setChecked(not kind)
            wide = button.wants().width() - 4
            button.setGeometry(x, 0, wide, 28)
            button.clicked.connect(lambda _=False, k=kind: self._show_kind(k))
            self._filters.append(button)
            x += wide + 2
        self.grab_text = IconButton("scan", "Copiar el texto de una parte de la pantalla (Ctrl+Alt+T)", self)
        self.grab_text.setVisible(screen_text.available())
        self.line = Line("Buscar", self)
        self.line.textChanged.connect(lambda _: self.fresh())
        self._clear = WordButton("Vaciar", self, plain=True)
        self._clear.clicked.connect(lambda: (bar_keep.clips().clear(), self.fresh()))
        self.tiles = Roll(self, across=True, gap=10)
        self.items: list = []

    def resizeEvent(self, _event):  # noqa: N802
        self._clear.setGeometry(self.width() - 50, 0, 48, 28)
        self.line.setGeometry(self.width() - 192, 0, 132, 28)
        self.grab_text.setGeometry(self.width() - 252, -1, 30, 30)
        self.tiles.setGeometry(0, 38, self.width(), 140)

    def _show_kind(self, kind: str) -> None:
        self.kind = kind
        self.fresh()

    def fresh(self) -> None:
        """Look again at what was copied."""
        clips = bar_keep.clips()
        self.items = clips.items(self.kind, self.line.text())

        def then(work, ident):
            work(ident)
            QTimer.singleShot(0, self.fresh)  # the tile that was pressed goes away with it

        def make(inside):
            for item in self.items:
                tile = ClipTile(item, inside)
                tile.pressed.connect(lambda i=item["id"]: self.copied.emit(i))
                tile.pin.connect(lambda i=item["id"]: then(clips.pin, i))
                tile.gone.connect(lambda i=item["id"]: then(clips.drop, i))
                tile.opened.connect(lambda t=item["text"]: self.link.emit(t.strip()))
                yield tile
        self.tiles.fill([(i["id"], i["pinned"]) for i in self.items], make)
        self.tiles.setVisible(bool(self.items))
        self._clear.setVisible(bool(self.items))
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        icon(p, "search", QRectF(self.width() - 214, 6, 16, 16), DIM)
        if not self.items:
            looked = bool(self.kind or self.line.text())
            nothing(p, QRectF(0, 38, self.width(), 136), "copied", "Nada por acá" if looked else "Lo que copies aparece acá",
                    "" if looked else "Vive en la memoria de esta PC. Las contraseñas no se guardan.")
        p.end()


# ── controls ─────────────────────────────────────────────────────────────────

class SoundCard(Card):
    """Volume, light of the screen and how the bar is dressed."""

    worn = pyqtSignal(str)
    LOOKS = (("black", "Negro"), ("glass", "Cristal"), ("light", "Claro"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mute = IconButton("volume", "Silenciar la PC", self, 28, 17)
        self.volume, self.light = Slider("Volumen", self), Slider("Brillo de la pantalla", self)
        self.out = IconButton("headphones", "Elegir por dónde suena", self, 28, 17)
        self.muted, self.has_light, self.has_sound = False, True, True
        self._looks = []
        for name, words in self.LOOKS:
            button = WordButton(words, self)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setChecked(name == parts.worn)
            button.clicked.connect(lambda _=False, n=name: self.worn.emit(n))
            self._looks.append(button)

    def resizeEvent(self, _event):  # noqa: N802
        wide = self.width()
        self.mute.move(10, 34)
        self.volume.setGeometry(40, 34, wide - 40 - 44, 28)
        self.out.move(wide - 40, 34)
        self.light.setGeometry(40, 94, wide - 40 - 44, 28)
        x = 10
        for button in self._looks:
            button.setGeometry(x, self.height() - 38, (wide - 24) // 3, 28)
            x += (wide - 20) // 3

    def put(self, volume, light) -> None:
        self.has_sound, self.has_light = volume is not None, light is not None
        for piece in (self.mute, self.volume, self.out):
            piece.setVisible(self.has_sound)
        self.light.setVisible(self.has_light)
        if volume:
            self.muted = volume["muted"]
            self.mute.hot = QColor(255, 99, 88)
            self.mute.look("volume_off" if self.muted else "volume", self.muted, "Devolverle el sonido a la PC" if self.muted else "Silenciar la PC")
            self.volume.put(volume["level"])
        self.light.put(light)
        self.update()

    def draw(self, p, shape):
        wide = self.width() - 32
        for words, y, slider, there in (("Volumen", 14, self.volume, self.has_sound), ("Brillo", 74, self.light, self.has_light)):
            write(p, words, QRectF(16, y, wide, 18), 12.5, DIM)
            write(p, f"{slider.value} %" if there else "No disponible", QRectF(16, y, wide, 18), 12.5, TEXT if there else SOFT, align=_RIGHT)
        if self.has_light:
            icon(p, "sun", QRectF(15, 99, 18, 18), DIM)
        write(p, "Aspecto de la barra", QRectF(16, self.height() - 62, wide, 18), 12.5, DIM)


class ProgramRow(Sized, QWidget):
    moved = pyqtSignal(int)

    def __init__(self, program: dict, parent=None):
        super().__init__(parent)
        self.name = program["name"]
        self.setFixedHeight(30)
        self.slider = Slider(f"Volumen de {self.name}", self, thick=4)
        self.slider.moved.connect(self.moved)
        self.put(program)

    def put(self, program: dict) -> None:
        self.slider.put(0 if program["muted"] else program["level"])

    def resizeEvent(self, _event):  # noqa: N802
        self.slider.setGeometry(96, 1, self.width() - 98, 28)

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        write(p, self.name, QRectF(4, 0, 88, 30), 13, TEXT)
        p.end()


class ProgramsCard(Card):
    """The volume of each program; or the list of speakers while he chooses one."""

    moved = pyqtSignal(str, int)
    chosen = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows, self._outs, self._ours = Roll(self), Roll(self), {}
        self._outs.hide()
        self._back = IconButton("cross", "Volver", self, 26, 15)
        self._back.clicked.connect(self.hide_outputs)
        self._back.hide()
        self.programs: list = []

    def resizeEvent(self, _event):  # noqa: N802
        for roll in (self._rows, self._outs):
            roll.setGeometry(12, 40, self.width() - 18, self.height() - 48)
        self._back.move(self.width() - 36, 10)

    def put(self, programs) -> None:
        self.programs = programs or []

        def make(inside):
            self._ours = {}
            for program in self.programs:
                row = ProgramRow(program, inside)
                row.moved.connect(lambda level, n=program["name"]: self.moved.emit(n, level))
                self._ours[program["name"]] = row
                yield row
        if not self._rows.fill([p["name"] for p in self.programs], make):
            for program in self.programs:
                self._ours[program["name"]].put(program)
        self.update()

    def show_outputs(self, outputs: list, now: str) -> None:
        def make(inside):
            for ident, name in outputs:
                row = Row(name, name == now, inside)
                row.clicked.connect(lambda _=False, i=ident: (self.hide_outputs(), self.chosen.emit(i)))
                yield row
        self._outs.fill((tuple(outputs), now), make)
        self._rows.hide()
        self._outs.show()
        self._back.show()
        self.update()

    def hide_outputs(self) -> None:
        self._outs.hide()
        self._back.hide()
        self._rows.show()
        self.update()

    def draw(self, p, shape):
        choosing = self._back.isVisibleTo(self)
        write(p, "¿Por dónde suena?" if choosing else "Volumen por programa", QRectF(16, 12, self.width() - 56, 20), 14, TEXT, True)
        if not self.programs and not choosing:
            write(p, "Ningún programa está sonando", QRectF(16, 46, self.width() - 32, 18), 12.5, DIM)


class Tile(Sized, QAbstractButton):
    """A quick button: a drawing with its name under it."""

    def __init__(self, drawing: str, words: str, parent=None):
        super().__init__(parent)
        self.drawing, self.lit, self.ink = drawing, False, None
        self.setText(words)
        self.setAccessibleName(words)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def look(self, drawing: str, words: str, lit: bool, ink: QColor | None = None) -> None:
        self.drawing, self.lit, self.ink = drawing, lit, ink
        self.setText(words)
        self.update()

    def enterEvent(self, _event):  # noqa: N802
        self.update()

    leaveEvent = enterEvent

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(self.rect(), 13, 13)
        p.fillPath(path, RAISED if self.underMouse() or self.hasFocus() else CARD)
        middle = self.width() / 2
        icon(p, self.drawing, QRectF(middle - 10, self.height() / 2 - 20, 20, 20), QColor(255, 99, 88) if self.lit else self.ink or TEXT)
        write(p, self.text(), QRectF(3, self.height() / 2 + 5, self.width() - 6, 16), 11.5, DIM, align=_MIDDLE)
        p.end()


def mic_look(mic) -> tuple:
    """(drawing, lit, words) of the button of the microphone: silenced nobody hears him, Eris neither."""
    silent = bool(mic and mic["muted"])
    return ("mic_off", True, "Activar el micrófono: ahora nadie te oye, Eris tampoco") if silent else (
        "mic", False, "Silenciar el micrófono para todos, también para Eris")


class LoadCard(Card):
    """How loaded the PC is, and who has the microphone or the camera."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.load, self.listening, self.mic = {}, {}, None
        self.button = IconButton("mic", "Silenciar el micrófono", self, 28, 17)
        self.button.hot = QColor(255, 99, 88)

    def resizeEvent(self, _event):  # noqa: N802
        self.button.move(self.width() - 38, self.height() - 33)

    def put(self, load, listening, mic=None) -> None:
        self.load, self.listening, self.mic = load or {}, listening or {}, mic
        self.button.setVisible(mic is not None)
        self.button.look(*mic_look(mic))
        self.update()

    def draw(self, p, shape):
        shown = [("CPU", self.load.get("cpu")), ("Memoria", self.load.get("memory")), ("Disco", self.load.get("disk"))]
        battery = self.load.get("battery")
        if battery:
            shown.append(("Cargando" if battery["charging"] else "Batería", battery["level"]))
        wide = (self.width() - 24) / len(shown)
        for at, (words, value) in enumerate(shown):
            x = 12 + at * wide
            box = QRectF(x + 5, 13, 30, 30)
            part, bad = (value or 0) / 100, value is not None and (value < 20 if words == "Batería" else value > 90)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(RAISED, 3.4))
            p.drawEllipse(box)
            if part:
                p.setPen(QPen(QColor(255, 99, 88) if bad else accent(), 3.4, cap=Qt.PenCapStyle.RoundCap))
                p.drawArc(box, 90 * 16, -round(360 * 16 * part))
            write(p, "" if value is None else f"{value} %", QRectF(x + 41, 12, wide - 42, 17), 12.5, TEXT, True)
            write(p, words, QRectF(x + 41, 28, wide - 42, 16), 10.5, DIM)
        who = [(name, drawing) for drawing, what in (("mic", "microphone"), ("camera", "webcam")) for name in self.listening.get(what, [])]
        silent = bool(self.mic and self.mic["muted"])
        words = "Micrófono silenciado, nadie te oye" if silent else "Nadie usa tu micrófono ni tu cámara" if not who else ", ".join(
            f"{name} usa tu {'micrófono' if drawing == 'mic' else 'cámara'}" for name, drawing in who)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 99, 88) if silent else QColor(255, 159, 10) if who else FAINT)
        p.drawEllipse(QRectF(18, 58, 7, 7))
        write(p, words, QRectF(33, 52, self.width() - 46 - 30 * (self.mic is not None), 19), 12, TEXT if who or silent else DIM)


class ControlsPage(Sized, QWidget):
    pressed = pyqtSignal(str)
    turned = pyqtSignal(str, bool)
    TIPS = {"wifi": "Si lo apagás y no hay cable de red, la PC queda sin internet y Eris también",
            "bluetooth": "Si lo apagás se desconectan los auriculares, el mouse o el control que lo usen"}
    TILES = (("capture", "camera", "Captura"), ("clip", "clip", "Grabar"), ("desktop", "screen", "Escritorio"),
             ("files", "folder", "Explorador"), ("lock", "lock", "Bloquear"), ("settings", "sliders", "Windows" if os.name == "nt" else "Sistema"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sound, self.programs, self.load = SoundCard(self), ProgramsCard(self), LoadCard(self)
        self.tiles = {}
        for name, drawing, words in self.TILES:
            self.tiles[name] = tile = Tile(drawing, words, self)
            tile.clicked.connect(lambda _=False, n=name: self.pressed.emit(n))
        self.load.button.clicked.connect(lambda: self.pressed.emit("mic"))
        self.radios, self._on, self._going, self._asked = {}, {}, {}, ""
        for name, words in radios.NAMES.items():
            self.radios[name] = tile = Tile(name, words, self)
            tile.setToolTip(self.TIPS[name])
            tile.hide()
            tile.clicked.connect(lambda _=False, n=name: self._press(n))
        self._doubt = QTimer(self)
        self._doubt.setSingleShot(True)
        self._doubt.timeout.connect(self._forget)

    def _press(self, name: str) -> None:
        """On with one press; off with two, because it may leave him without internet or headphones."""
        if self._on.get(name) and self._asked != name:
            self._asked = name
            self._doubt.start(SURE_FOR)
            self._draw_radios()
            return
        want = not self._on.get(name)
        self._going[name] = (want, time.monotonic() + 12)
        self._forget()
        self.turned.emit(name, want)

    def _forget(self) -> None:
        self._doubt.stop()
        self._asked = ""
        self._draw_radios()

    def refused(self) -> None:
        """The order did not work: each button tells again how it is."""
        self._going.clear()
        self._draw_radios()

    def _draw_radios(self) -> None:
        for name, on in self._on.items():
            want, until = self._going.get(name, (on, 0.0))
            if want is on or time.monotonic() >= until:
                self._going.pop(name, None)
            words = ("¿Seguro?" if name == self._asked else ("Prendiendo" if want else "Apagando") if name in self._going
                     else radios.NAMES[name])
            self.radios[name].look(name if on else name + "_off", words, name == self._asked, accent() if on else FAINT)
            self.radios[name].setAccessibleName(f"{radios.NAMES[name]}: {'prendido' if on else 'apagado'}")

    def _put_radios(self, now: dict) -> None:
        there = now.keys() != self._on.keys()
        self._on = now
        if self._asked and not now.get(self._asked):
            self._forget()
        if there:
            for name, tile in self.radios.items():
                tile.setVisible(name in now)
            self._place()
        self._draw_radios()

    def resizeEvent(self, _event):  # noqa: N802
        self._place()

    def _place(self) -> None:
        self.sound.setGeometry(0, 0, 240, self.height())
        self.programs.setGeometry(250, 0, 244, self.height())
        self.load.setGeometry(504, 0, self.width() - 504, 80)
        shown = [*(self.radios[name] for name in self._on), *self.tiles.values()]
        across = (len(shown) + 1) // 2
        gap = 8 if across < 4 else 6
        wide, tall = (self.width() - 504 - gap * (across - 1)) // across, (self.height() - 80 - 10 - 8) // 2
        for at, tile in enumerate(shown):
            tile.setGeometry(504 + at % across * (wide + gap), 90 + at // across * (tall + 8), wide, tall)

    def put(self, facts: dict) -> None:
        clip = bool(facts.get("clip"))
        self.tiles["clip"].look("stop" if clip else "clip", "Parar" if clip else "Grabar", clip)
        self.load.put(facts.get("load"), facts.get("listening"), facts.get("mic"))
        if "radios" in facts:
            self._put_radios({name: facts["radios"][name] for name in radios.NAMES if name in (facts["radios"] or {})})
        if "programs" in facts:
            self.sound.put(facts.get("volume"), facts.get("light"))
            self.programs.put(facts["programs"])


# ── programs ─────────────────────────────────────────────────────────────────

class AppTile(Sized, QAbstractButton):
    star = pyqtSignal()

    def __init__(self, app: dict, parent=None):
        super().__init__(parent)
        self.app, self.picture = app, None
        self.setText(app["name"])
        self.setToolTip(app["name"])
        self.setFixedSize(90, 88)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._star = IconButton("star", "Sacarlo de los primeros" if app["favourite"] else "Ponerlo entre los primeros", self, 24, 14)
        self._star.lit = app["favourite"]
        self._star.move(64, 2)
        self._star.clicked.connect(self.star)
        self._star.hide()

    def enterEvent(self, _event):  # noqa: N802
        self._star.show()
        self.update()

    def leaveEvent(self, _event):  # noqa: N802
        self._star.hide()
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if self.underMouse() or self.hasFocus():
            path = QPainterPath()
            path.addRoundedRect(self.rect(), 14, 14)
            p.fillPath(path, RAISED)
        box = QRectF(27, 9, 36, 36)
        if self.picture is not None:
            p.drawImage(box, self.picture, QRectF(self.picture.rect()))
        else:
            path = QPainterPath()
            path.addRoundedRect(box, 10, 10)
            p.fillPath(path, CARD)
            write(p, self.text()[:1].upper(), box, 17, DIM, True, _MIDDLE)
        write_two(p, self.text(), QRectF(3, 51, 84, 32), 11.5, TEXT if self.underMouse() else DIM)
        p.end()


class AppsPage(Sized, QWidget):
    """Every program of the PC: the ones he uses first, the rest by writing its name."""

    opened, star = pyqtSignal(str), pyqtSignal(str)
    wanted = pyqtSignal(list)  # whose picture is missing
    ACROSS, MOST = 8, 48

    def __init__(self, parent=None):
        super().__init__(parent)
        self.apps, self.pictures, self._tiles, self._key = None, {}, [], None
        self._box = Card(self)
        SearchMark(self._box).move(14, 9)
        self.line = Line("Buscar un programa", self, 13.5)
        self.line.textChanged.connect(lambda _: self._lay())
        self.line.returnPressed.connect(self._first)
        self._area = Scroll(self)

    def resizeEvent(self, _event):  # noqa: N802
        self._box.setGeometry(0, 0, self.width(), 36)
        self.line.setGeometry(42, 3, self.width() - 56, 30)
        self._area.setGeometry(0, 46, self.width(), self.height() - 46)

    def shown(self) -> list:
        words = self.line.text().lower().split()
        return [a for a in self.apps or [] if all(w in a["name"].lower() for w in words)][:self.MOST]

    def _first(self) -> None:
        found = self.shown()
        if found and self.line.text().strip():
            self.line.clear()
            self.opened.emit(found[0]["id"])

    def put(self, apps, pictures) -> None:
        self.apps, self.pictures = apps if apps is not None else self.apps, pictures or self.pictures
        self._lay()

    def _lay(self) -> None:
        found = self.shown()
        key = [(a["id"], a["favourite"]) for a in found]
        if key != self._key:
            self._key = key
            inside = QWidget(self._area)
            inside.setStyleSheet("background:transparent;")
            grid = QGridLayout(inside)
            grid.setContentsMargins(0, 0, self.px(4), 0)
            grid.setSpacing(self.px(6))
            self._tiles = []
            for at, app in enumerate(found):
                tile = AppTile(app, inside)
                tile.clicked.connect(lambda _=False, i=app["id"]: self.opened.emit(i))
                tile.star.connect(lambda i=app["id"]: self.star.emit(i))
                grid.addWidget(tile, at // self.ACROSS, at % self.ACROSS)
                self._tiles.append(tile)
            grid.setRowStretch(len(found) // self.ACROSS + 1, 1)
            grid.setColumnStretch(self.ACROSS, 1)
            self._area.setWidget(inside)
            self.wanted.emit([a["id"] for a in found])
        for tile in self._tiles:
            picture = self.pictures.get(tile.app["id"])
            if picture is not tile.picture:
                tile.picture = picture
                tile.update()
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if not self._tiles:
            words = "Buscando tus programas" if self.apps is None else "No hay ninguno con ese nombre"
            write(p, words, QRectF(0, 60, self.width(), 60), 13.5, DIM, align=_MIDDLE)
        p.end()


class SearchMark(Sized, QWidget):
    """The little lens before a line."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedSize(18, 18)

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        icon(p, "search", QRectF(0, 0, 18, 18), DIM)
        p.end()
