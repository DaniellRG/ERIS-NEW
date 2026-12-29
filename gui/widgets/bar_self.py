"""The page of Eris's bar about herself: how she is, how she behaves, and her windows.

Who sees her only as the bar has no other window, so what the big one offered is here. The page draws
what `core/bar_desk.herself` brings and says what was pressed; `gui/widgets/eris_bar.py` does it.
"""
from __future__ import annotations

import time

from PyQt6.QtCore import QRectF, QTimer, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QWidget

from gui.widgets.bar_pages import Tile
from gui.widgets.bar_parts import DIM, SOFT, TEXT, Card, Sized, SoundBars, write
from gui.widgets.form_parts import Switch

STATES = {"IDLE": "Acá estoy", "LISTENING": "Te escucho", "THINKING": "Pensando", "SPEAKING": "Hablando",
          "MUTED": "En silencio", "INITIATING": "Despertando", "ERROR": "Algo falló"}
HOLD_S = 3.0      # a switch just pressed stays so while it is saved: what comes meanwhile is older
SURE_FOR = 4000  # ms to press again what cannot be taken back


class HerCard(Card):
    """Her sound bars, large, and how she is now."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state, self.facts = "IDLE", {}
        self.bars = SoundBars(self, count=31, thick=4, gap=4)

    def resizeEvent(self, _event):  # noqa: N802 (Qt name)
        self.bars.setGeometry(18, 16, self.width() - 36, 64)

    def set_state(self, state: str) -> None:
        self.state = state
        self.bars.set_state(state)
        self.update()

    def put(self, facts: dict) -> None:
        self.facts = facts
        self.update()

    def draw(self, p: QPainter, _shape) -> None:
        wide = self.width() - 36
        write(p, STATES.get(self.state, STATES["IDLE"]), QRectF(18, 90, wide, 24), 17, TEXT, True)
        for at, (name, key) in enumerate((("Se siente", "feeling"), ("Voz", "voice"), ("Piensa con", "brain"))):
            top = 122 + at * 24
            write(p, name, QRectF(18, top, 76, 20), 12.5, DIM)
            write(p, self.facts.get(key) or "—", QRectF(96, top, wide - 78, 20), 12.5, TEXT)


class WaysCard(Card):
    """The switches that change how she behaves in a talk."""

    changed = pyqtSignal(str, bool)
    ROWS = (("wake_word_mode", "Solo si la nombrás", "Responde cuando decís «Eris»"),
            ("voice_owner_only", "Solo a tu voz", "Ignora la tele y a los demás"),
            ("cascade_barge_in", "Se la puede cortar", "Se calla si le hablás encima"),
            ("proactive_voice_enabled", "Habla por su cuenta", "Te saluda y comenta sola"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.switches, self._mine = {}, {}
        for key, words, hint in self.ROWS:
            made = self.switches[key] = Switch(False, self)
            made.setAccessibleName(words)
            made.setToolTip(hint)
            made.clicked.connect(lambda on, k=key: self._turn(k, on))

    def resizeEvent(self, _event):  # noqa: N802 (Qt name)
        for at, made in enumerate(self.switches.values()):
            made.move(self.width() - 14 - made.width(), 15 + at * 48)

    def _turn(self, key: str, on: bool) -> None:
        self._mine[key] = time.monotonic() + HOLD_S
        self.changed.emit(key, on)

    def put(self, on: dict) -> None:
        for key, made in self.switches.items():
            if key in on and time.monotonic() >= self._mine.get(key, 0.0) and made.isChecked() != on[key]:
                made.setChecked(on[key])

    def mouseReleaseEvent(self, event):  # noqa: N802 (Qt name)
        """The whole row is the switch."""
        spot = self.spot(event)
        at = int(spot.y() - 5) // 48
        if self.rect().contains(spot) and 0 <= at < len(self.ROWS):
            self.switches[self.ROWS[at][0]].click()

    def draw(self, p: QPainter, _shape) -> None:
        for at, (_, words, hint) in enumerate(self.ROWS):
            top = 8 + at * 48
            write(p, words, QRectF(16, top, self.width() - 80, 20), 13, TEXT)
            write(p, hint, QRectF(16, top + 19, self.width() - 80, 17), 11, SOFT)


class HerselfPage(Sized, QWidget):
    pressed = pyqtSignal(str)
    changed = pyqtSignal(str, bool)
    TILES = (("settings", "gear", "Configurar"), ("memories", "book", "Memoria"), ("bond", "heart", "Eris y vos"),
             ("games", "game", "Jugar"), ("check", "pulse", "Probar todo"), ("updates", "cloud", "Actualizar"),
             ("upload", "upload", "Subir"), ("restart", "refresh", "Reiniciar"), ("quit", "power", "Apagar"))
    TIPS = {"settings": "Toda la configuración de Eris", "memories": "Lo que sabe de vos: verlo, corregirlo o borrarlo",
            "bond": "El tiempo que llevan juntos", "games": "Tateti, cuatro en línea, piedra papel o tijera y ajedrez",
            "check": "Prueba de verdad el micrófono, la voz, el cerebro y lo demás", "updates": "Busca una versión nueva",
            "upload": "Sube a GitHub lo que cambió en esta PC", "restart": "Se cierra y vuelve sola", "quit": "Se apaga hasta que la abras"}
    TWICE = ("restart", "quit")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.her, self.ways = HerCard(self), WaysCard(self)
        self.ways.changed.connect(self.changed)
        self.tiles, self._asked = {}, ""
        for name, drawing, words in self.TILES:
            self.tiles[name] = tile = Tile(drawing, words, self)
            tile.setToolTip(self.TIPS[name])
            tile.clicked.connect(lambda _=False, n=name: self._press(n))
        self._doubt = QTimer(self)
        self._doubt.setSingleShot(True)
        self._doubt.timeout.connect(self._forget)

    def resizeEvent(self, _event):  # noqa: N802 (Qt name)
        self.her.setGeometry(0, 0, 250, self.height())
        self.ways.setGeometry(260, 0, 250, self.height())
        left = 520
        wide, tall = (self.width() - left - 16) // 3, (self.height() - 16) // 3
        for at, tile in enumerate(self.tiles.values()):
            tile.setGeometry(left + at % 3 * (wide + 8), at // 3 * (tall + 8), wide, tall)

    def _press(self, name: str) -> None:
        if name in self.TWICE and self._asked != name:
            self._forget()
            self._asked = name
            self.tiles[name].look(self.tiles[name].drawing, "¿Seguro?", True)
            self._doubt.start(SURE_FOR)
            return
        self._forget()
        self.pressed.emit(name)

    def _forget(self) -> None:
        self._doubt.stop()
        for name, drawing, words in self.TILES:
            if name == self._asked:
                self.tiles[name].look(drawing, words, False)
        self._asked = ""

    def set_state(self, state: str) -> None:
        self.her.set_state(state)

    def put(self, facts: dict) -> None:
        self.her.put(facts)
        self.ways.put(facts.get("switches") or {})
