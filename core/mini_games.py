"""Games she plays with the owner: tic-tac-toe, connect four, rock-paper-scissors and chess.

One ``Table`` holds the game in progress; the window (``gui/widgets/games_window.py``) and the
tool ``mini_games`` play on the same one, so a game started with the mouse goes on by voice.
Her moves are code of this file and ``core/chess_rules.py``: no model decides them and nothing
goes out of the PC. In rock-paper-scissors her hand is chosen when the round begins. The score
is in ``data/mini_games.json``. Idea: Capri desktop.
"""
from __future__ import annotations

import copy
import random
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

from core.chess_rules import Chess
from core.program_ui import fold

SCORES = Path(__file__).resolve().parent.parent / "data" / "mini_games.json"
GAMES = {"tateti": "ta-te-ti", "cuatro": "cuatro en línea", "piedra": "piedra, papel o tijera", "ajedrez": "ajedrez"}
LEVELS = {"facil": "fácil", "normal": "normal", "dificil": "difícil"}
NOTE_S = 900.0          # her chats know about a game this long after its last move
_WHO = ("vos", "yo", "empate")
_NUMBERS = {word: n for n, words in enumerate((
    "uno una primer primera primero", "dos segunda", "tres tercer tercera", "cuatro cuarta", "cinco quinta", "seis sexta",
    "siete septima", "ocho octava", "nueve novena"), 1) for word in words.split()}

_LINES = {
    "start": ("Dale, a ver qué tenés.", "Va, pero no llores después.", "Me gusta. Tomate tu tiempo, eh.", "Dale, me concentro."),
    "yo": ("¡Gané! ¿Revancha?", "¡Tomá! Esta fue mía.", "Gané yo. Igual me hiciste pensar.", "¡Bien ahí yo! ¿Otra?"),
    "vos": ("Bueno, me ganaste. Quiero la revancha.", "Uf, esa no la vi venir. Bien jugado.", "Ganaste… por ahora.", "Me ganaste, no le cuentes a nadie."),
    "empate": ("Empate. Nadie se va a dormir contento.", "Empatamos. ¿Desempate?", "Tablas. Estamos parejos."),
}


def _number(text: str) -> int | None:
    found = re.search(r"\d+", text)
    if found:
        return int(found[0])
    return next((_NUMBERS[word] for word in re.findall(r"\w+", text) if word in _NUMBERS), None)


class TicTacToe:
    LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))
    _ROWS, _SIDES = ("arriba", "medio", "abajo"), ("izquierda", "medio", "derecha")

    def __init__(self):
        self.cells, self.side = [0] * 9, 1

    def moves(self) -> list:
        return [n for n, cell in enumerate(self.cells) if not cell]

    def after(self, move: int) -> TicTacToe:
        board = copy.copy(self)
        board.cells = list(self.cells)
        board.play(move)
        return board

    def play(self, move: int) -> None:
        self.cells[move], self.side = self.side, -self.side

    def line(self) -> tuple:
        return next((line for line in self.LINES if abs(sum(self.cells[n] for n in line)) == 3), ())

    def result(self) -> int | None:
        line = self.line()
        return self.cells[line[0]] if line else None if self.moves() else 0

    def tell(self, move: int) -> str:
        row, side = self._ROWS[move // 3], self._SIDES[move % 3]
        return "el centro" if move == 4 else f"{row} al medio" if side == "medio" else f"{row} a la {side}" if row != "medio" else f"el medio a la {side}"

    def read(self, text: str) -> tuple:
        text = fold(text)
        grid = re.search(r"fila\s+(\w+).*columna\s+(\w+)", text)
        if grid:
            row, side = _number(grid[1]), _number(grid[2])
            cell = (row - 1) * 3 + side if row in (1, 2, 3) and side in (1, 2, 3) else None
        elif re.search(r"arriba|abajo|izquierda|derecha|centro|medio", text):
            row = 0 if "arriba" in text else 2 if "abajo" in text else 1
            cell = row * 3 + (0 if "izquierda" in text else 2 if "derecha" in text else 1) + 1
        else:
            cell = _number(text)
        if cell is None or not 1 <= cell <= 9:
            return None, "No entendí la casilla. Decime «centro», «arriba a la izquierda» o un número del 1 al 9."
        return (cell - 1, "") if not self.cells[cell - 1] else (None, "Esa casilla ya está ocupada.")

    def picture(self) -> str:
        marks = [{1: "X", -1: "O", 0: str(n + 1)}[cell] for n, cell in enumerate(self.cells)]
        return " / ".join(" ".join(marks[r:r + 3]) for r in (0, 3, 6))

    def _best(self) -> int:
        """1 when whoever plays now wins, -1 when they lose, 0 a draw."""
        end = self.result()
        if end is not None:
            return end * self.side
        return max(-self.after(move)._best() for move in self.moves())

    def think(self, level: str, rng: random.Random) -> int:
        moves = self.moves()
        if level == "facil" and rng.random() < 0.6:
            return rng.choice(moves)
        if level != "dificil":                          # wins, blocks, and otherwise plays by eye
            for side in (self.side, -self.side):
                for move in moves:
                    board = copy.copy(self)
                    board.cells, board.side = list(self.cells), side
                    if board.after(move).line():
                        return move
            return rng.choice(moves)
        if len(moves) == 9:
            return rng.choice((0, 2, 4, 6, 8))
        worth = {move: -self.after(move)._best() for move in moves}
        return rng.choice([move for move in moves if worth[move] == max(worth.values())])


class ConnectFour:
    """Columns from 0 to 6. Each side is a number with a bit per piece; column c has bits 7c to 7c+5."""
    COLUMNS, ROWS = 7, 6
    _ORDER = (3, 2, 4, 1, 5, 0, 6)
    FOURS = [sum(1 << (7 * (c + dc * k) + r + dr * k) for k in range(4))
             for dc, dr in ((1, 0), (0, 1), (1, 1), (1, -1)) for c in range(7) for r in range(6)
             if c + dc * 3 < 7 and 0 <= r + dr * 3 < 6]

    def __init__(self):
        self.of, self.high, self.side = {1: 0, -1: 0}, [0] * 7, 1

    def moves(self) -> list:
        return [c for c in range(7) if self.high[c] < 6]

    def after(self, move: int) -> ConnectFour:
        board = ConnectFour.__new__(ConnectFour)
        board.of, board.high, board.side = dict(self.of), list(self.high), self.side
        board.play(move)
        return board

    def play(self, move: int) -> None:
        self.of[self.side] |= 1 << (7 * move + self.high[move])
        self.high[move] += 1
        self.side = -self.side

    def at(self, column: int, row: int) -> int:
        """Who is there; row 0 is the bottom."""
        bit = 1 << (7 * column + row)
        return 1 if self.of[1] & bit else -1 if self.of[-1] & bit else 0

    @staticmethod
    def _won(pieces: int) -> bool:
        for step in (1, 7, 6, 8):
            pairs = pieces & (pieces >> step)
            if pairs & (pairs >> 2 * step):
                return True
        return False

    def line(self) -> tuple:
        for four in self.FOURS:
            if any(four & pieces == four for pieces in self.of.values()):
                return tuple((bit // 7, bit % 7) for bit in range(49) if four >> bit & 1)
        return ()

    def result(self) -> int | None:
        for side, pieces in self.of.items():
            if self._won(pieces):
                return side
        return None if self.moves() else 0

    def tell(self, move: int) -> str:
        return f"la columna {move + 1}"

    def read(self, text: str) -> tuple:
        text = fold(text)
        column = (_number(text) or (4 if re.search(r"medio|centro", text) else 7 if re.search(r"ultima|derecha", text)
                                    else 1 if "izquierda" in text else 0))
        if not 1 <= column <= 7:
            return None, "No entendí la columna. Decime un número del 1 al 7."
        return (column - 1, "") if self.high[column - 1] < 6 else (None, "Esa columna está llena.")

    def picture(self) -> str:
        return " / ".join(" ".join({1: "X", -1: "O", 0: "."}[self.at(c, r)] for c in range(7)) for r in range(5, -1, -1))

    def _worth(self) -> int:
        mine, other, total = self.of[self.side], self.of[-self.side], 0
        for four in self.FOURS:
            a, b = (mine & four).bit_count(), (other & four).bit_count()
            if a and not b:
                total += (0, 1, 6, 30)[a]
            elif b and not a:
                total -= (0, 1, 6, 30)[b]
        return total

    def _search(self, depth: int, low: int, high: int) -> int:
        if self._won(self.of[-self.side]):
            return -10000 - depth
        moves = [c for c in self._ORDER if self.high[c] < 6]
        if not moves:
            return 0
        if depth <= 0:
            return self._worth()
        for move in moves:
            low = max(low, -self.after(move)._search(depth - 1, -high, -low))
            if low >= high:
                break
        return low

    def think(self, level: str, rng: random.Random) -> int:
        depth, doubt = {"facil": (0, 14), "dificil": (6, 0.5)}.get(level, (3, 4))
        return max((-self.after(move)._search(depth, -10 ** 6, 10 ** 6) + rng.uniform(-doubt, doubt), move)
                   for move in self.moves())[1]


class Hands:
    """Rock, paper, scissors. Her hand for a round is chosen as soon as the one before ends."""
    BEATS = {"piedra": "tijera", "papel": "piedra", "tijera": "papel"}
    side = 1

    def __init__(self, rng: random.Random):
        self._rng = rng
        self.hers, self.his, self.shown = rng.choice(list(self.BEATS)), "", ""

    def moves(self) -> list:
        return list(self.BEATS)

    def play(self, move: str) -> None:
        self.his, self.shown = move, self.hers
        self.hers = self._rng.choice(list(self.BEATS))

    def line(self) -> tuple:
        return ()

    def result(self) -> int | None:
        if not self.his:
            return None
        return 0 if self.his == self.shown else 1 if self.BEATS[self.his] == self.shown else -1

    def tell(self, move: str) -> str:
        return move

    def read(self, text: str) -> tuple:
        found = re.search(r"piedra|papel|tijera", fold(text))
        return (found[0], "") if found else (None, "Decime piedra, papel o tijera.")

    def picture(self) -> str:
        return f"en la última ronda, {self.his} contra {self.shown}" if self.his else "todavía no se jugó ninguna ronda"


class ChessGame(Chess):
    """`Chess` with the names the table uses."""
    ended = ""

    def result(self) -> int | None:
        end = super().result()
        if end is None:
            return None
        self.ended = {"mate": "Jaque mate.", "ahogado": "El rey quedó ahogado.", "material": "No quedan piezas para dar mate.",
                      "cincuenta": "Van cincuenta jugadas sin comer ni mover un peón.", "repetición": "La posición se repitió tres veces."}[end[0]]
        return end[1]

    def line(self) -> tuple:
        return ()

    def picture(self) -> str:
        return self.fen()


def find_game(text: str) -> str:
    """The game he means, or ""."""
    text = fold(text)
    for key, words in (("tateti", r"ta.?te.?ti|tres en (raya|linea)|\bgato\b|tic.?tac"), ("cuatro", r"cuatro|\b4\b|conecta|connect"),
                       ("piedra", r"piedra|papel|tijera|cachipun"), ("ajedrez", r"ajedrez|chess")):
        if re.search(words, text):
            return key
    return ""


def find_level(text: str) -> str:
    text = fold(text)
    return next((key for key, words in (("facil", r"facil|easy|tranqui|suave"), ("dificil", r"dificil|hard|en serio|mejor"),
                                        ("normal", r"normal|medio|intermedio")) if re.search(words, text)), "")


class Table:
    """The game in progress. Any thread may use it."""

    def __init__(self, rng: random.Random | None = None):
        self._rng = rng or random.Random()
        self._lock = threading.RLock()
        self._listeners: list = []
        self.game, self.board, self.level = "", None, "normal"
        self.me = -1                    # her side: 1 starts
        self.result: str | None = None
        self.last = None                # the last move
        self.words = ""                 # what she says under the board
        self.touched = 0.0
        self._moves = self._number = 0
        self._starts: dict = {}         # who started each game last time

    def listen(self, fn: Callable[[], None]) -> None:
        self._listeners = [fn]

    def _changed(self) -> None:
        self.touched = time.time()
        for fn in self._listeners:
            try:
                fn()
            except Exception as exc:
                print(f"[ERIS] Mini games window: {type(exc).__name__}: {exc}")

    @property
    def turn(self) -> str | None:
        if self.board is None or self.result is not None:
            return None
        return "yo" if self.board.side == self.me else "vos"

    # ── playing ──

    def start(self, game: str = "", level: str = "", first: str = "") -> str:
        with self._lock:
            key = game if game in GAMES else find_game(game) if game else self.game
            if not key:
                return ""
            self.level = find_level(level) or self.level
            starts = first if first in ("vos", "yo") else "yo" if self._starts.get(key) == "vos" else "vos"
            if key == "piedra":
                starts = "vos"
            self._starts[key] = starts
            self.game, self.result, self.last, self._moves = key, None, None, 0
            self._number += 1
            self.me = 1 if starts == "yo" else -1
            self.board = {"tateti": TicTacToe, "cuatro": ConnectFour, "ajedrez": ChessGame}[key]() if key != "piedra" else Hands(self._rng)
            self.words = _line("start")
        self._changed()
        if key == "piedra":
            return f"{self.words} Ya elegí mi mano: decime piedra, papel o tijera."
        colour = f" con las {'blancas' if starts == 'vos' else 'negras'}" if key == "ajedrez" else ""
        return f"{self.words} Jugamos al {GAMES[key]}, nivel {LEVELS[self.level]}. " + (f"Empezás vos{colour}." if starts == "vos" else f"Empiezo yo, vos vas{colour or ' después'}.")

    def move(self, what) -> tuple:
        """The owner's move, as words or as the game's own move. (done, what happened or why not)."""
        with self._lock:
            if self.board is None:
                return False, "No estamos jugando a ningún juego."
            if self.game == "piedra" and self.result is not None:       # the next round
                self.result = None
            if self.result is not None:
                return False, "Ese partido ya terminó. ¿Jugamos otro?"
            if self.turn == "yo":
                return False, "Esperá, me toca a mí."
            if isinstance(what, str):
                move, why = self.board.read(what)
                if move is None:
                    return False, why
            elif what in self.board.moves():
                move = what
            else:
                return False, "Esa jugada no se puede."
            text = f"Jugaste {self.board.tell(move)}."
            self._play(move)
            if self.game == "piedra":
                text = f"Yo saqué {self.board.shown}. {self.words}"
            elif self.result is not None:
                text += f" {self._ending()}"
        self._changed()
        return True, text

    def reply(self) -> str:
        """Her move, when it is her turn. "" when there was nothing to play."""
        with self._lock:
            if self.turn != "yo":
                return ""
            board, at = copy.deepcopy(self.board), (self._number, self._moves)
        move = board.think(self.level, self._rng)
        with self._lock:
            if at != (self._number, self._moves) or self.turn != "yo":   # another game began meanwhile
                return ""
            told = self.board.tell(move)
            self._play(move)
            check = " Jaque." if self.result is None and self.game == "ajedrez" and self.board.in_check() else ""
            if self.result is None:
                self.words = f"Jugué {told}.{check} Te toca."
            text = f"Yo jugué {told}.{check} " + ("Te toca." if self.result is None else self._ending())
        self._changed()
        return text

    def _play(self, move) -> None:
        self.board.play(move)
        self.last, self._moves = move, self._moves + 1
        end = self.board.result()
        if end is not None:
            self._finish("empate" if end == 0 else "yo" if end == self.me else "vos")

    def _ending(self) -> str:
        return f"{getattr(self.board, 'ended', '')} {self.words}".strip()

    def _finish(self, who: str) -> None:
        self.result, self.words = who, _line(who)
        from core import safe_json
        try:
            scores = safe_json.load(SCORES)
            scores[self.game] = {**self.score(self.game), who: self.score(self.game)[who] + 1}
            safe_json.save(SCORES, scores)
        except OSError as exc:
            print(f"[ERIS] The score was not kept: {type(exc).__name__}")
        _react(who)

    def resign(self) -> str:
        with self._lock:
            if self.board is None or self.result is not None:
                return "No hay ningún partido para abandonar."
            if not self._moves:             # nothing was played: nobody won
                self.result, self.words = "empate", "Lo dejamos ahí."
            else:
                self._finish("yo")
            text = f"Te rendiste. {self.words}" if self._moves else self.words
        self._changed()
        return text

    def score(self, game: str) -> dict:
        from core import safe_json
        try:
            kept = safe_json.load(SCORES).get(game)
        except OSError:
            kept = None
        kept = kept if isinstance(kept, dict) else {}
        return {who: kept[who] if isinstance(kept.get(who), int) else 0 for who in _WHO}

    def status(self) -> str:
        if self.board is None:
            return "No estamos jugando a ningún juego."
        turn = {"vos": "Te toca.", "yo": "Me toca a mí.", None: "Ese partido ya terminó."}[self.turn]
        return f"Jugamos al {GAMES[self.game]}, nivel {LEVELS[self.level]}. {turn} {told_score(self, self.game)}"


def told_score(table: Table, game: str) -> str:
    score = table.score(game)
    return f"Vos {score['vos']}, yo {score['yo']}" + (f", empates {score['empate']}" if score["empate"] else "") + "."


def _line(kind: str) -> str:
    from core import variety
    return variety.pick(f"mini_games_{kind}", _LINES[kind])


def _react(who: str) -> None:
    """Her body takes it well, or not so much."""
    try:
        from core import eris_body
        body = eris_body.get()
        if body is not None and who != "empate":
            body.do("orgullo" if who == "yo" else "puchero", own=True)
    except Exception as exc:
        print(f"[ERIS] Mini games body: {type(exc).__name__}: {exc}")


_speaker: Callable[[str], None] | None = None
_spoke = 0.0


def set_speaker(fn: Callable[[str], None] | None) -> None:
    global _speaker
    _speaker = fn


def speak(text: str) -> None:
    """Aloud, for what happens in the window: a game that begins or ends, not every round of hands."""
    global _spoke
    if _speaker is not None and text and time.monotonic() - _spoke > 6.0:
        _spoke = time.monotonic()
        _speaker(text)


_table: Table | None = None


def table() -> Table:
    global _table
    if _table is None:
        _table = Table()
    return _table


def _window() -> bool:
    from gui.widgets import games_window
    return bool(games_window.show())


def note() -> str:
    """For the owner's chats: the board, whose turn it is and the score."""
    game = _table
    if game is None or game.board is None or time.time() - game.touched > NOTE_S:
        return ""
    marks = "" if game.game in ("piedra", "ajedrez") else f" (su marca es {'O' if game.me == 1 else 'X'}, la tuya {'X' if game.me == 1 else 'O'})"
    turn = {"vos": "le toca a tu persona", "yo": "te toca a vos", None: "ese partido terminó"}[game.turn]
    return (f"[JUGÁS CON TU PERSONA] {GAMES[game.game].capitalize()}, nivel {LEVELS[game.level]}; {turn}. Tablero{marks}: {game.board.picture()}. "
            f"{told_score(game, game.game).replace('Vos', 'Tu persona').replace('yo', 'vos')} "
            "Si lo que dice es una jugada («columna cuatro», «centro», «caballo f3», «piedra») usá mini_games action=move con sus palabras; "
            "nunca digas que moviste sin usarla.")
