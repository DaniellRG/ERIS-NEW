"""The window where the owner plays against her: tic-tac-toe, connect four, hands and chess.

It draws ``core.mini_games.table()``, the same table her voice plays on; a change from any
thread reaches it through a queued signal. Mouse, or arrows and Enter. Her move is thought in
its own thread, so the window never stops.
"""
from __future__ import annotations

import threading
import time
from functools import lru_cache

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)

from core import mini_games as mg
from gui.widgets.memories_window import _CLOSE, _alive, _button, _label, _sheet
from gui.widgets.settings import P

PAUSE_S = 0.5                       # so her move is seen as a move
HERS, HIS = QColor("#ff4fa3"), QColor("#4dd0e1")
_LIGHT, _DARK = QColor("#cbbfd6"), QColor("#7a5f8f")
_HANDS = (("piedra", "✊"), ("papel", "✋"), ("tijera", "✌"))
_PIECES = " ♟♞♝♜♛♚"
_SIZE = {"tateti": (3, 3), "cuatro": (7, 6), "piedra": (3, 1), "ajedrez": (8, 8)}


def _sheet_of_games() -> str:
    return _sheet() + f"""
        #talk {{ color: {P.TEXT_BRIGHT}; font-size: 14px; }}
        #game {{ background: transparent; color: {P.TEXT}; border: 1px solid {P.EDGE}; border-radius: 8px; padding: 7px 12px; font-size: 12px; }}
        #game:hover {{ background: {P.HOVER}; }}
        #game:checked {{ background: {P.HOVER}; color: {P.TEXT}; border-color: {HERS.name()}; }}
        #button:disabled {{ color: {P.FAINT}; }}
    """


def _field() -> QColor:
    """The colour of a square, in the look the bar wears."""
    return QColor(P.SURFACE2)


def _edge() -> QColor:
    return QColor(P.BG3)


@lru_cache(maxsize=32)
def _outline(size: int, drawing: str) -> QPainterPath:
    """A chess piece around (0, 0), without the holes the font leaves for its lines."""
    font = QFont("Segoe UI Symbol")
    font.setPixelSize(size)
    path, whole = QPainterPath(), QPainterPath()
    path.addText(0, 0, font, drawing)
    width = path.boundingRect().width()
    for polygon in path.toSubpathPolygons():
        if polygon.boundingRect().width() > width * 0.3:
            part = QPainterPath()
            part.addPolygon(polygon)
            whole = whole.united(part)
    whole.translate(-whole.boundingRect().center())
    return whole


class Board(QWidget):
    """Draws the game and tells which square was chosen. A spot is what the game calls a square."""
    chosen = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.setFixedSize(440, 440)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Tablero. Flechas para moverte, Enter para jugar")
        self.picked, self.cursor_at, self._keys = None, 0, False

    # ── squares ──

    def _grid(self) -> tuple:
        columns, rows = _SIZE[mg.table().game or "tateti"]
        side = min(self.width() / columns, self.height() / rows)
        return columns, rows, side, (self.width() - side * columns) / 2, (self.height() - side * rows) / 2

    def _flipped(self) -> bool:
        return mg.table().game == "ajedrez" and mg.table().me == 1

    def _cell(self, spot) -> tuple:
        """(column, row from the top) of a spot."""
        game = mg.table().game
        if game == "cuatro":
            return spot[0], 5 - spot[1]
        if game == "ajedrez":
            column, row = spot % 8, 7 - spot // 8
            return (7 - column, 7 - row) if self._flipped() else (column, row)
        return spot % 3, spot // 3

    def _spot(self, column: int, row: int):
        game = mg.table().game
        if game == "cuatro":
            return column, 5 - row
        if game == "ajedrez":
            return row * 8 + 7 - column if self._flipped() else (7 - row) * 8 + column
        return row * 3 + column

    def where(self, spot) -> QRectF:
        _, _, side, left, top = self._grid()
        column, row = self._cell(spot)
        return QRectF(left + column * side, top + row * side, side, side)

    def spot_at(self, point):
        columns, rows, side, left, top = self._grid()
        column, row = (point.x() - left) // side, (point.y() - top) // side
        return self._spot(int(column), int(row)) if 0 <= column < columns and 0 <= row < rows else None

    def targets(self) -> set:
        """Where the chess piece he picked can go."""
        if self.picked is None or mg.table().game != "ajedrez":
            return set()
        return {to for frm, to, _ in mg.table().board.moves() if frm == self.picked}

    # ── choosing ──

    def mousePressEvent(self, event):
        self._keys = False
        spot = self.spot_at(event.position())
        if event.button() == Qt.MouseButton.LeftButton and spot is not None:
            self._choose(spot)

    def keyPressEvent(self, event):
        steps = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        columns, rows, *_ = self._grid()
        column, row = self._cell(self.cursor_at)
        if event.key() in steps:
            dx, dy = steps[event.key()]
            self.cursor_at = self._spot(min(max(column + dx, 0), columns - 1), min(max(row + dy, 0), rows - 1))
            self._keys = True
            self.update()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._choose(self.cursor_at)
        elif event.key() == Qt.Key.Key_Escape and self.picked is not None:
            self.picked = None
            self.update()
        else:
            super().keyPressEvent(event)

    def _choose(self, spot) -> None:
        table = mg.table()
        if table.game == "cuatro":
            self.chosen.emit(spot[0])
        elif table.game == "piedra":
            self.chosen.emit(_HANDS[spot][0])
        elif table.game == "tateti":
            self.chosen.emit(spot)
        elif table.turn == "vos":
            if table.board.board[spot] * -table.me > 0:
                self.picked = None if self.picked == spot else spot
            elif spot in self.targets():
                move = next(m for m in table.board.moves() if m[:2] == (self.picked, spot))     # a queen comes first
                self.picked = None
                self.chosen.emit(move)
            else:
                self.picked = None
        self.update()

    def fresh(self) -> None:
        """Another game: the cursor in its middle and nothing picked."""
        self.picked = None
        self.cursor_at = {"cuatro": (3, 5), "ajedrez": 12, "piedra": 1}.get(mg.table().game, 4)
        self.update()

    # ── drawing ──

    def paintEvent(self, _event):
        table = mg.table()
        if table.board is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        {"tateti": self._tateti, "cuatro": self._cuatro, "piedra": self._piedra, "ajedrez": self._ajedrez}[table.game](painter, table)
        if self._keys and self.hasFocus():
            painter.setPen(QPen(QColor(P.TEXT), 2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.where(self.cursor_at).adjusted(3, 3, -3, -3))
        painter.end()

    @staticmethod
    def _colour(side: int, table) -> QColor:
        return HERS if side == table.me else HIS

    def _tateti(self, painter, table) -> None:
        line = table.board.line()
        for spot, side in enumerate(table.board.cells):
            box = self.where(spot).adjusted(5, 5, -5, -5)
            painter.setPen(QPen(self._colour(side, table) if spot in line else _edge(), 2))
            painter.setBrush(_field())
            painter.drawRoundedRect(box, 14, 14)
            if side:
                inside = box.adjusted(34, 34, -34, -34)
                painter.setPen(QPen(self._colour(side, table), 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                if side == 1:
                    painter.drawLine(inside.topLeft(), inside.bottomRight())
                    painter.drawLine(inside.topRight(), inside.bottomLeft())
                else:
                    painter.drawEllipse(inside)

    def _cuatro(self, painter, table) -> None:
        line = table.board.line()
        frame = self.where((0, 5)).united(self.where((6, 0)))
        painter.setPen(QPen(_edge(), 2))
        painter.setBrush(_field())
        painter.drawRoundedRect(frame.adjusted(1, 1, -1, -1), 14, 14)
        for column in range(7):
            for row in range(6):
                side = table.board.at(column, row)
                box = self.where((column, row)).adjusted(6, 6, -6, -6)
                painter.setPen(QPen(QColor(P.TEXT), 4) if (column, row) in line else QPen(_edge(), 1))
                painter.setBrush(self._colour(side, table) if side else QColor(P.BG))
                painter.drawEllipse(box)
        if table.last is not None and not line:
            top = self.where((table.last, table.board.high[table.last] - 1)).center()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 200))
            painter.drawEllipse(QPointF(top), 5, 5)

    def _piedra(self, painter, table) -> None:
        board = table.board
        for spot, (name, drawing) in enumerate(_HANDS):
            box = self.where(spot).adjusted(6, 6, -6, -6)
            painter.setPen(QPen(HIS if board.his == name else _edge(), 2))
            painter.setBrush(_field())
            painter.drawRoundedRect(box, 14, 14)
            painter.setPen(QColor(P.TEXT))
            painter.setFont(QFont("Segoe UI Emoji", 38))
            painter.drawText(box.adjusted(0, 0, 0, -26), Qt.AlignmentFlag.AlignCenter, drawing)
            painter.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
            painter.drawText(box.adjusted(0, 0, 0, -10), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, name.capitalize())
        painter.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
        above = QRectF(0, 20, self.width(), 110)
        if not board.his:
            painter.setPen(QColor(P.TEXT_DIM))
            painter.drawText(above, Qt.AlignmentFlag.AlignCenter, "Ya elegí la mía. ¿Y vos?")
            return
        drawing = dict(_HANDS)
        for who, hand, colour, at in (("Vos", board.his, HIS, 0.0), ("Eris", board.shown, HERS, 0.5)):
            half = QRectF(self.width() * at, 12, self.width() / 2, 118)
            painter.setPen(colour)
            painter.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
            painter.drawText(half, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, who)
            painter.setFont(QFont("Segoe UI Emoji", 42))
            painter.setPen(QColor(P.TEXT))
            painter.drawText(half.adjusted(0, 24, 0, 0), Qt.AlignmentFlag.AlignCenter, drawing[hand])

    def _ajedrez(self, painter, table) -> None:
        board, targets = table.board, self.targets()
        check = board.board.index(6 * board.side) if board.in_check() else None
        side = self._grid()[2]
        font = QFont("Segoe UI Symbol")
        font.setPixelSize(int(side * 0.74))
        small = QFont("Segoe UI", 8, QFont.Weight.Bold)
        for spot in range(64):
            box = self.where(spot)
            dark = (spot % 8 + spot // 8) % 2 == 0
            painter.fillRect(box, _DARK if dark else _LIGHT)
            if table.last and spot in table.last[:2]:
                painter.fillRect(box, QColor(255, 214, 10, 90))
            if spot == self.picked:
                painter.fillRect(box, QColor(77, 208, 225, 150))
            if spot == check:
                painter.fillRect(box, QColor(229, 57, 53, 170))
            column, row = self._cell(spot)
            painter.setFont(small)
            painter.setPen(_LIGHT if dark else _DARK)
            if row == 7:
                painter.drawText(box.adjusted(0, 0, -3, -1), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, "abcdefgh"[spot % 8])
            if column == 0:
                painter.drawText(box.adjusted(3, 1, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, str(spot // 8 + 1))
            piece = board.board[spot]
            if piece:
                self._piece(painter, box, font, _PIECES[abs(piece)], piece > 0)
            if spot in targets:
                painter.setPen(QPen(QColor(20, 20, 28, 170), 4) if piece else Qt.PenStyle.NoPen)
                painter.setBrush(Qt.BrushStyle.NoBrush if piece else QColor(20, 20, 28, 120))
                size = side * (0.44 if piece else 0.14)
                painter.drawEllipse(box.center(), size, size)

    @staticmethod
    def _piece(painter, box, font, drawing: str, white: bool) -> None:
        whole = _outline(font.pixelSize(), drawing).translated(box.center())
        body, edge = (QColor("#ffffff"), QColor("#1b1b22")) if white else (QColor("#1b1b22"), QColor("#e8e8ee"))
        painter.setPen(QPen(edge, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(body)
        painter.drawPath(whole)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(whole)


class _Bridge(QObject):
    open = pyqtSignal()


class GamesWindow(QDialog):
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ERIS — Jugar con Eris")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._drag = None
        self._build()
        self.setStyleSheet(_sheet_of_games())
        self.changed.connect(self._refresh, Qt.ConnectionType.QueuedConnection)
        table = mg.table()
        table.listen(self.changed.emit)
        if table.board is None:
            table.start("tateti")
        self.board.fresh()
        self._shown = (table.game, table.board)
        self._refresh()
        self.board.setFocus()

    def _build(self) -> None:
        root = QWidget()
        root.setObjectName("memories")
        around = QVBoxLayout(self)
        around.setContentsMargins(0, 0, 0, 0)
        around.addWidget(root)
        box = QVBoxLayout(root)
        box.setContentsMargins(20, 14, 20, 16)
        box.setSpacing(12)
        close = _button(_CLOSE, "close", "Cerrar (Esc)")
        close.clicked.connect(self.close)
        self.level = QComboBox()
        self.level.setAccessibleName("Nivel")
        for key, name in mg.LEVELS.items():
            self.level.addItem(f"Nivel {name}", key)
        self.level.setCurrentIndex(self.level.findData(mg.table().level))
        self.level.activated.connect(self._set_level)
        self.level.currentIndexChanged.connect(self._set_level)
        head = QHBoxLayout()
        head.addWidget(_label("title", "Jugar con Eris"), 1)
        head.addWidget(self.level)
        head.addWidget(close)
        box.addLayout(head)
        self.games, group, row = {}, QButtonGroup(self), QHBoxLayout()
        row.setSpacing(6)
        for key, name in (("tateti", "Ta-te-ti"), ("cuatro", "Cuatro en línea"), ("piedra", "Piedra, papel…"), ("ajedrez", "Ajedrez")):
            button = _button(name, "game")
            button.setCheckable(True)
            button.clicked.connect(lambda _on, key=key: self._start(key))
            group.addButton(button)
            row.addWidget(button, 1)
            self.games[key] = button
        box.addLayout(row)
        self.board = Board()
        self.board.chosen.connect(self._play)
        box.addWidget(self.board, 0, Qt.AlignmentFlag.AlignHCenter)
        self.talk = _label("talk")
        self.talk.setWordWrap(True)
        self.talk.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.talk.setFixedSize(440, 44)
        box.addWidget(self.talk, 0, Qt.AlignmentFlag.AlignHCenter)
        self.score = _label("small")
        self.leave = _button("Me rindo")
        self.leave.clicked.connect(self._leave)
        self.again = _button("Jugar de nuevo")
        self.again.clicked.connect(lambda: self._start(mg.table().game))
        foot = QHBoxLayout()
        foot.addWidget(self.score, 1)
        foot.addWidget(self.leave)
        foot.addWidget(self.again)
        box.addLayout(foot)

    # ── playing ──

    def _set_level(self, _index: int) -> None:
        mg.table().level = self.level.currentData()

    def _start(self, key: str) -> None:
        mg.table().start(key, self.level.currentData())
        mg.speak(mg.table().words)
        self._refresh()
        self._her_turn()
        self.board.setFocus()

    def _play(self, move) -> None:
        done, why = mg.table().move(move)
        if done:
            self._refresh()
            self._after_a_move()
            self._her_turn()
        else:
            if mg.table().game == "tateti" and mg.table().turn == "vos":
                why = "Esa casilla ya está ocupada."
            elif mg.table().game == "cuatro" and mg.table().turn == "vos":
                why = "Esa columna está llena."
            self.talk.setText(why)

    @staticmethod
    def _after_a_move() -> None:
        if mg.table().result is not None:
            mg.speak(mg.table().words)

    def _her_turn(self) -> None:
        if mg.table().turn != "yo":
            return

        def think():
            time.sleep(PAUSE_S)
            if mg.table().reply():
                self._after_a_move()
        threading.Thread(target=think, daemon=True, name="eris-mini-games").start()

    def _leave(self) -> None:
        mg.table().resign()
        mg.speak(mg.table().words)
        self._refresh()

    def _refresh(self) -> None:
        table = mg.table()
        if table.game not in self.games:     # a late signal; an error in here would end the program
            return
        if (table.game, table.board) != self._shown if hasattr(self, "_shown") else False:
            self._shown = (table.game, table.board)
            self.board.fresh()
        self.games[table.game].setChecked(True)
        if self.level.currentData() != table.level:
            self.level.setCurrentIndex(self.level.findData(table.level))
        ended = getattr(table.board, "ended", "") if table.result else ""
        turn = " Te toca." if table.turn == "vos" and "Te toca" not in table.words and table.game != "piedra" else " Estoy pensando…" if table.turn == "yo" else ""
        self.talk.setText(f"{ended} {table.words}{turn}".strip())
        self.score.setText(mg.told_score(table, table.game))
        self.leave.setEnabled(table.result is None and table.game != "piedra")
        self.board.update()

    def hideEvent(self, event):
        mg.table().listen(lambda: None)
        super().hideEvent(event)

    # ── moving it by its top ──

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 60:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _event):
        self._drag = None


_window: GamesWindow | None = None
_bridge: _Bridge | None = None


def install() -> None:
    """Let ``show`` open it from any thread; call it on the GUI thread (main window)."""
    global _bridge
    if not _alive(_bridge):
        _bridge = _Bridge()
        _bridge.open.connect(_open)


def _open() -> None:
    global _window
    if not _alive(_window) or not _window.isVisible():
        if _alive(_window):
            _window.deleteLater()
        _window = GamesWindow()
        _window.show()
    _window.raise_()


def show() -> bool:
    """Open the window; False when ERIS's own window is not there."""
    if not _alive(_bridge):
        return False
    _bridge.open.emit()
    return True
