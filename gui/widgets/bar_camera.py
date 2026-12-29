"""The camera page of Eris's bar: he sees himself, takes a photo, and records himself, the screen or a game.

The camera (`core/camera.py`) starts off and only a press turns it on. This page draws the picture that
is in memory and says what was pressed (``asked``: name, value); `gui/widgets/eris_bar.py` does it. It goes
off again when the page is left, unless a clip is using it or he asked Eris to see him while they talk.
"""
from __future__ import annotations

import os
import time

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, QSize, QSizeF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetrics, QImage, QImageReader, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QAbstractButton, QWidget

from core import camera
from gui.widgets.bar_parts import (
    CARD, DIM, FAINT, GROOVE, RAISED, SOFT, TEXT, Card, IconButton, Sized, WordButton, accent, clock, font, icon, letters_for,
    squared, write,
)
from gui.widgets.form_parts import Switch

MODES = (("photo", "Foto"), ("video", "Video"), ("screen", "Pantalla"), ("game", "Juego"))[:4 if os.name == "nt" else 2]
OF_CLIP = {"camera": "video", "screen": "screen", "game": "game"}  # how the recorder calls each one
CHIPS = {"photo": ("timer", "mirror"), "video": ("timer", "mirror", "voice"), "screen": (), "game": ("voice", "corner")}
CHIP_WORDS = {"timer": "3 segundos", "mirror": "Espejo", "voice": "Mi voz", "corner": "Mi cámara en la esquina"}
CHIP_TIPS = {"timer": "Cuenta tres segundos antes", "mirror": "Verte como en un espejo, y guardarlo así",
             "voice": "Tu micrófono también se graba", "corner": "Se te ve chiquito abajo a la derecha del juego"}
COUNT = 3
EVERY = 15        # ms between two looks for a new picture; the same one costs nothing
SAID_FOR = 6.0    # seconds an answer stays in the line of words
_RED, _WHITE, _DARK = QColor(255, 69, 58), QColor(255, 255, 255), QColor(0, 0, 0, 150)
_MIDDLE = Qt.AlignmentFlag.AlignHCenter


def shown(jpeg: bytes, wide: int, tall: int) -> QImage:
    """The picture as small as it will be drawn, covering that room: reading it small costs far less."""
    room = QBuffer()
    room.setData(QByteArray(jpeg))
    room.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(room, b"jpeg")
    size = reader.size()
    if size.isValid():
        reader.setScaledSize(size.scaled(QSize(wide, tall), Qt.AspectRatioMode.KeepAspectRatioByExpanding))
    return reader.read()


class OnPicture(IconButton):
    """A button over the picture: white on a dark disc in every look."""

    def paintEvent(self, _event):  # noqa: N802 (Qt name)
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 205 if self.underMouse() or self.hasFocus() else 150))
        p.drawEllipse(self.rect())
        icon(p, self.name, QRectF(self.width() / 2 - 8, self.height() / 2 - 8, 16, 16), _WHITE)
        p.end()


class Shutter(Sized, QAbstractButton):
    """The round button: white for a photo, red to record, a square to stop."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.kind, self.ready = "photo", False
        self.setFixedSize(62, 62)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def look(self, kind: str, ready: bool, tip: str) -> None:
        self.kind, self.ready = kind, ready
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.update()

    def enterEvent(self, _event):  # noqa: N802
        self.update()

    leaveEvent = enterEvent

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        whole = self.rect()
        p.setOpacity(1.0 if self.isEnabled() and self.ready else 0.45)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(accent() if self.hasFocus() else TEXT, 3))
        p.drawEllipse(whole.adjusted(2, 2, -2, -2))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(TEXT if self.kind == "photo" else _RED)
        side = 40 if self.isDown() else 46 if self.underMouse() else 44
        if self.kind == "stop":
            p.drawRoundedRect(QRectF(whole.center().x() - 11, whole.center().y() - 11, 22, 22), 5, 5)
        else:
            p.drawEllipse(whole.center(), side / 2, side / 2)
        p.end()


class Chip(Sized, QAbstractButton):
    """Something that is on or off: on, it has a check."""

    def __init__(self, words: str, tip: str, parent=None):
        super().__init__(parent)
        self.setText(words)
        self.setToolTip(tip)
        self.setAccessibleName(words)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedSize(QFontMetrics(font(12)).horizontalAdvance(words) + 40, 27)

    def enterEvent(self, _event):  # noqa: N802
        self.update()

    leaveEvent = enterEvent

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        on, over = self.isChecked(), self.isEnabled() and (self.underMouse() or self.hasFocus())
        p.setPen(QPen(accent() if self.hasFocus() else RAISED if on else GROOVE, 1.2))
        p.setBrush(RAISED if on or over else CARD)
        p.drawRoundedRect(self.rect().adjusted(0.6, 0.6, -0.6, -0.6), 13, 13)
        spot = QRectF(9, self.height() / 2 - 7, 14, 14)
        if on:
            icon(p, "check", spot, accent(), 2.4)
        else:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(SOFT, 1.3))
            p.drawEllipse(spot.adjusted(2.5, 2.5, -2.5, -2.5))
        write(p, self.text(), QRectF(28, 0, self.width() - 32, self.height()), 12, TEXT if on or over else DIM)
        p.end()


class LastShot(Sized, QAbstractButton):
    """The last photo or clip: a press opens it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.path, self._picture = "", QPixmap()
        self.setFixedSize(52, 52)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.hide()

    def put(self, path: str) -> None:
        if path == self.path:
            return
        self.path, self._picture = path, QPixmap()
        if path.lower().endswith(".jpg"):
            try:
                with open(path, "rb") as kept:
                    self._picture = squared(kept.read(), 52, self.sharp())
            except OSError:
                pass
        words = f"Abrir {os.path.basename(path)}"
        self.setToolTip(words)
        self.setAccessibleName(words)
        self.setVisible(bool(path))
        self.update()

    def enterEvent(self, _event):  # noqa: N802
        self.update()

    leaveEvent = enterEvent

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        shape = QPainterPath()
        shape.addRoundedRect(self.rect().adjusted(1, 1, -1, -1), 13, 13)
        p.fillPath(shape, RAISED)
        if self._picture.isNull():
            icon(p, "play", QRectF(15, 15, 22, 22), TEXT)
        else:
            p.setClipPath(shape)
            p.drawPixmap(0, 0, self._picture)
            p.setClipping(False)
        if self.underMouse() or self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(accent(), 2))
            p.drawPath(shape)
        p.end()


class Sight(Card):
    """What the camera shows now, or how to turn it on."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.image, self._number = QImage(), 0
        self.mirror, self.count, self.flash = True, 0, 0.0
        self.words, self.more, self.drawing, self.name = "", "", "camera", ""
        self.tag, self.recording = "", False
        self.on = WordButton("Prender la cámara", self, strong=True)
        self.off = OnPicture("power", "Apagar la cámara", self, 30)
        self.other = OnPicture("refresh", "Usar otra cámara", self, 30)

    def resizeEvent(self, _event):  # noqa: N802
        size = self.on.wants()
        self.on.setGeometry((self.width() - size.width()) // 2, self.height() // 2 + 40, size.width(), 30)
        self.off.move(self.width() - 40, 10)
        self.other.move(self.width() - 76, 10)

    def look(self) -> bool:
        """Take the newest picture, if there is another one."""
        number, jpeg = camera.frame()
        if number == self._number:
            return False
        ratio, self._number = self.sharp(), number
        self.image = shown(jpeg, round(self.width() * ratio), round(self.height() * ratio)) if jpeg else QImage()
        self.update()
        return True

    def blind(self) -> None:
        self._number = 0
        if not self.image.isNull():
            self.image = QImage()
        self.update()

    def draw(self, p: QPainter, shape: QPainterPath) -> None:
        middle, wide = self.height() / 2 + 20 * self.on.isHidden(), self.width()
        if self.image.isNull():
            icon(p, self.drawing, QRectF(wide / 2 - 17, middle - 64, 34, 34), DIM, 1.4)
            write(p, self.words, QRectF(20, middle - 22, wide - 40, 22), 14.5, TEXT, True, _MIDDLE)
            write(p, self.more, QRectF(20, middle + 2, wide - 40, 20), 12, DIM, align=_MIDDLE)
        else:
            p.setClipPath(shape)
            p.save()
            if self.mirror:
                p.translate(wide, 0)
                p.scale(-1, 1)
            size = QSizeF(self.image.size()).scaled(self.rect().size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            p.drawImage(QRectF((wide - size.width()) / 2, (self.height() - size.height()) / 2, size.width(), size.height()), self.image)
            p.restore()
            if self.name:
                self._label(p, 12, self.height() - 34, self.name)
        if self.tag:
            self._label(p, 12, 12, self.tag, _RED if self.recording else QColor(48, 209, 88))
        if self.count:
            p.fillPath(shape, QColor(0, 0, 0, 70))
            p.setFont(font(110, True))
            p.setPen(_WHITE)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, str(self.count))
        if self.flash > 0:
            p.fillPath(shape, QColor(255, 255, 255, round(230 * self.flash)))

    @staticmethod
    def _label(p: QPainter, x: float, y: float, words: str, dot: QColor | None = None) -> None:
        long = min(230, QFontMetrics(letters_for(p, 11.5, True)).horizontalAdvance(words) + 2)
        box = QRectF(x, y, long + (32 if dot else 20), 22)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_DARK)
        p.drawRoundedRect(box, 11, 11)
        if dot:
            p.setBrush(dot)
            p.drawEllipse(QRectF(x + 9, y + 7.5, 7, 7))
        write(p, words, QRectF(x + (22 if dot else 10), y, long + 2, 22), 11.5, _WHITE, True)


class CameraPage(Sized, QWidget):
    asked = pyqtSignal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.facts, self.chosen, self.record = {"on": False, "who": [], "sees": False}, dict(camera._USUAL), {"recording": False}
        self.busy = ""                 # what it is waiting for, in words
        self._came, self._said, self._said_until = 0.0, "", 0.0
        self.sight, self.side = Sight(self), Card(self)
        self.ways = {}
        for name, words in MODES:
            self.ways[name] = way = WordButton(words, self.side)
            way.setCheckable(True)
            way.clicked.connect(lambda _=False, n=name: self._to_mode(n))
        self.shutter, self.last = Shutter(self.side), LastShot(self.side)
        self.chips = {}
        for name, words in CHIP_WORDS.items():
            self.chips[name] = chip = Chip(words, CHIP_TIPS[name], self.side)
            chip.clicked.connect(lambda on, n=name: self._prefer(n, on))
        self.sees = Switch(False, self.side)
        self.sees.setAccessibleName("Que Eris te vea mientras hablan")
        self.side.draw = self._draw_side
        self.sight.on.clicked.connect(self._turn_on)
        self.sight.off.clicked.connect(lambda: self._ask("off"))
        self.sight.other.clicked.connect(self._next_camera)
        self.shutter.clicked.connect(self.shoot)
        self.last.clicked.connect(lambda: self.asked.emit("open", self.last.path))
        self.sees.clicked.connect(self._let_her_see)
        self._film = QTimer(self)
        self._film.setInterval(EVERY)
        self._film.timeout.connect(self._each)
        self._counting = QTimer(self)
        self._counting.setInterval(1000)
        self._counting.timeout.connect(self._count_down)
        self._refresh()

    # ── what he presses ──

    def _ask(self, name: str, value=None, busy: str = "") -> None:
        self.busy = busy
        self.asked.emit(name, value)
        self._refresh()

    def _turn_on(self) -> None:
        self._ask("on", busy="Prendiendo la cámara")

    def _to_mode(self, mode: str) -> None:
        self._stop_count()
        self._prefer("mode", mode)
        if self.facts["on"] and not self._wants_camera():
            self._ask("leave")

    def _prefer(self, name: str, value) -> None:
        self.chosen[name] = value
        self.asked.emit("prefer", (name, value))
        self._refresh()

    def _next_camera(self) -> None:
        there = self.facts.get("cameras") or []
        at = next((n for n, one in enumerate(there) if one["name"] == self.facts.get("name")), -1)
        if there:
            self._ask("switch", there[(at + 1) % len(there)]["id"], "Cambiando de cámara")

    def _let_her_see(self, on: bool) -> None:
        self._ask("see", on, "Prendiendo la cámara" if on and not self.facts["on"] else "")

    def shoot(self) -> None:
        """The round button: it never takes a photo with a camera that he has not seen working."""
        if self.busy:
            return
        if self._recording():
            self._ask("stop", busy="Guardando")
        elif self.sight.count:
            self._stop_count()
        elif self._mode() in ("photo", "video") and not self.facts["on"]:
            self._turn_on()
        elif self._mode() in ("photo", "video") and self.chosen["timer"]:
            self.sight.count = COUNT
            self._counting.start()
            self._refresh()
        else:
            self._fire()

    def _count_down(self) -> None:
        self.sight.count -= 1
        if self.sight.count <= 0:
            self._stop_count()
            self._fire()
        self._refresh()

    def _stop_count(self) -> None:
        self._counting.stop()
        self.sight.count = 0

    def _fire(self) -> None:
        mode = self._mode()
        if mode == "photo":
            self.sight.flash = 1.0
            self._ask("photo")
        else:
            how = {"mode": "camera" if mode == "video" else mode}
            if mode != "screen":
                how["voice"] = self.chosen["voice"]
            if mode == "game":
                how["corner"] = self.chosen["corner"]
            self._ask("record", how, "Empezando")

    def waits(self) -> bool:
        """He pressed something that has not ended: the bar does not close by itself."""
        return bool(self.sight.count or self.busy)

    def leave(self) -> None:
        """The page is not seen any more."""
        self._stop_count()
        self.busy = ""
        self._film.stop()
        self.sight.blind()

    # ── what it is told ──

    def _recording(self) -> bool:
        return bool(self.record.get("recording"))

    def _mode(self) -> str:
        mode = OF_CLIP.get(self.record.get("mode"), "video") if self._recording() else self.chosen["mode"]
        return mode if mode in self.ways else "photo"

    def _wants_camera(self) -> bool:
        return self._mode() in ("photo", "video") or self._mode() == "game" and self.chosen["corner"]

    def put(self, facts: dict | None, chosen: dict | None = None, record: dict | None = None) -> None:
        """``core.camera.state``, what he prefers and ``core.screen_clip.status``."""
        self.facts = {**self.facts, **(facts or {})}
        if chosen and not self._counting.isActive():
            self.chosen = {**self.chosen, **chosen}
        if record is not None:
            self.record, self._came = record, time.monotonic()
        self.last.put(self.facts.get("last") or "")
        self._refresh()

    def done(self, words: str = "", seconds: float = SAID_FOR) -> None:
        """What he pressed ended; ``words`` when there is something to say about it."""
        self.busy = ""
        self._said, self._said_until = words, time.monotonic() + seconds
        self._refresh()

    def showEvent(self, _event):  # noqa: N802
        self._refresh()

    def hideEvent(self, _event):  # noqa: N802
        self._film.stop()

    def _each(self) -> None:
        self.sight.look()
        if self.sight.flash > 0:
            self.sight.flash = max(0.0, self.sight.flash - 0.12)
            self.sight.update()
        if self._recording() and self.sight.tag != self._tag():
            self.sight.tag = self._tag()
            self.sight.update()

    def _tag(self) -> str:
        if self._recording():
            return f"Grabando {clock(int(self.record.get('seconds', 0) + time.monotonic() - self._came))}"
        return "En vivo" if self.facts["on"] and self.facts.get("ready", True) else ""

    def _refresh(self) -> None:
        mode, recording, on = self._mode(), self._recording(), self.facts["on"]
        there, sight = self.facts.get("cameras"), self.sight
        used = "clip" in (self.facts.get("who") or ())
        for name, way in self.ways.items():
            way.setChecked(name == mode)
            way.setEnabled(not recording and not self.busy)
        self._lay_chips(CHIPS[mode], recording)
        sight.mirror, sight.recording, sight.tag = self.chosen["mirror"], recording, self._tag()
        sight.name = (self.facts.get("name") or "") if len(there or ()) > 1 else ""
        sight.off.setVisible(on and not used)
        sight.other.setVisible(on and not used and len(there or ()) > 1)
        sight.on.setVisible(not on and not self.busy and there != [] and self._wants_camera())
        if on and self.isVisible() or recording or sight.flash:
            if self.isVisible() and not self._film.isActive():
                self._film.start()
        elif self._film.isActive():
            self._film.stop()
        if not on:
            sight.blind()
        sight.drawing, sight.words, sight.more = self._sign(mode, there)
        ready = not self.busy and (recording or on or mode in ("screen", "game"))
        tip = "Parar y guardar" if recording else "Cancelar" if sight.count else "Prender la cámara" if not ready else (
            "Sacar la foto" if mode == "photo" else "Empezar a grabar")
        self.shutter.look("stop" if recording or sight.count else "photo" if mode == "photo" else "video", ready, tip)
        self.shutter.setEnabled(not self.busy and (ready or there != []))
        if self.sees.isChecked() != bool(self.facts["sees"]) and not self.busy:
            self.sees.setChecked(bool(self.facts["sees"]))
        self.sees.setEnabled(there != [])
        sight.update()
        self.side.update()

    def _sign(self, mode: str, there) -> tuple:
        """(drawing, words, more) of the big card while there is no picture."""
        if self.busy:
            return "camera" if self._wants_camera() else "clip", self.busy, ""
        if self._recording() and not self.record.get("camera"):
            return ("game" if mode == "game" else "screen"), "Grabando el juego" if mode == "game" else "Grabando la pantalla", "Ctrl+Alt+R también la para"
        if mode == "screen":
            return "screen", "Se graba la pantalla principal", "Con el sonido de la PC"
        if mode == "game" and not self.chosen["corner"]:
            return "game", "60 cuadros por segundo, con el sonido del juego", "Tu voz queda en una pista aparte" if self.chosen["voice"] else ""
        if there == []:
            return "camera", camera.NONE, "Conectala y aparece sola"
        if self.facts["on"]:
            return "camera", "Prendiendo la cámara", self.facts.get("name", "")
        return "camera", self.facts.get("why") or "La cámara está apagada", self.facts.get("name", "")

    def _hint(self, mode: str) -> str:
        if self._said and time.monotonic() < self._said_until:
            return self._said
        if self.busy:
            return f"{self.busy}…"
        if self._recording():
            return "Apretá el botón para parar y guardar"
        if self.facts.get("deaf") and self.chosen["voice"] and mode in ("video", "game"):
            return "Tu micrófono está silenciado: no se va a oír tu voz"
        return {"photo": "Se guarda en Imágenes, ERIS", "video": "Se guarda en Videos, ERIS Clips"}.get(
            mode, "Ctrl+Alt+R empieza y para, también en un juego")

    # ── its places ──

    def resizeEvent(self, _event):  # noqa: N802
        tall = self.height()
        wide = round(tall * 16 / 9)
        self.sight.setGeometry(0, 0, wide, tall)
        self.side.setGeometry(wide + 10, 0, self.width() - wide - 10, tall)
        room = self.side.width()
        each = (room - 24) // len(self.ways)
        for at, way in enumerate(self.ways.values()):
            way.setGeometry(12 + at * each, 11, each, 28)
        self.shutter.move((room - self.shutter.width()) // 2, 51)
        self.last.move(24, 56)
        self.sees.move(room - 14 - self.sees.width(), tall - 34)
        self._refresh()

    def _lay_chips(self, names: tuple, recording: bool) -> None:
        long = sum(self.chips[name].width() for name in names) + 7 * (len(names) - 1)
        x = (self.side.width() - long) // 2
        for name, chip in self.chips.items():
            chip.setVisible(name in names)
            chip.setEnabled(not recording)
            if name in names:
                chip.setChecked(bool(self.chosen[name]))
                chip.move(x, 125)
                x += chip.width() + 7

    def _draw_side(self, p: QPainter, _shape) -> None:
        wide, tall = self.side.width(), self.side.height()
        write(p, self._hint(self._mode()), QRectF(14, 159, wide - 28, 18), 11.5, DIM, align=_MIDDLE)
        p.setPen(QPen(GROOVE, 1))
        p.drawLine(14, round(tall - 52), round(wide - 14), round(tall - 52))
        off = self.facts.get("cameras") == []
        write(p, "Que Eris me vea", QRectF(16, tall - 45, wide - 80, 19), 13, FAINT if off else TEXT)
        where = "sin salir de esta PC" if self.facts.get("local") else "la mira Gemini"
        write(p, f"Una imagen cada vez que le hablás, {where}", QRectF(16, tall - 26, wide - 78, 16), 11, SOFT)
