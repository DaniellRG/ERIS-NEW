"""Chess: the rules, moves as people say them, and how ERIS plays.

Written here because the usual library is GPL. ``tests/test_chess_rules.py`` checks the rules
with the published move counts. A move is ``(from, to, promotion)``: squares go from 0 (a1)
to 63 (h8), and the promotion is a piece or 0.
"""
from __future__ import annotations

import random
import re
import time
import unicodedata

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING = 1, 2, 3, 4, 5, 6
NAMES = {PAWN: "peón", KNIGHT: "caballo", BISHOP: "alfil", ROOK: "torre", QUEEN: "dama", KING: "rey"}
VALUE = {PAWN: 100, KNIGHT: 320, BISHOP: 330, ROOK: 500, QUEEN: 900, KING: 20000}
_FEN = {"p": PAWN, "n": KNIGHT, "b": BISHOP, "r": ROOK, "q": QUEEN, "k": KING}
_STRAIGHT, _DIAGONAL = ((1, 0), (-1, 0), (0, 1), (0, -1)), ((1, 1), (1, -1), (-1, 1), (-1, -1))
_JUMPS = ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2))


def square(name: str) -> int:
    return (int(name[1]) - 1) * 8 + "abcdefgh".index(name[0])


def name_of(sq: int) -> str:
    return "abcdefgh"[sq % 8] + str(sq // 8 + 1)


def _rays(steps, far: bool) -> list:
    out = []
    for sq in range(64):
        rays = []
        for df, dr in steps:
            f, r, ray = sq % 8 + df, sq // 8 + dr, []
            while 0 <= f < 8 and 0 <= r < 8:
                ray.append(r * 8 + f)
                if not far:
                    break
                f, r = f + df, r + dr
            if ray:
                rays.append(tuple(ray))
        out.append(tuple(rays))
    return out


_ROOK_RAYS, _BISHOP_RAYS = _rays(_STRAIGHT, True), _rays(_DIAGONAL, True)
_QUEEN_RAYS = [a + b for a, b in zip(_ROOK_RAYS, _BISHOP_RAYS)]
_KING_STEPS, _KNIGHT_STEPS = _rays(_STRAIGHT + _DIAGONAL, False), _rays(_JUMPS, False)
_MOVES = {KNIGHT: _KNIGHT_STEPS, BISHOP: _BISHOP_RAYS, ROOK: _ROOK_RAYS, QUEEN: _QUEEN_RAYS, KING: _KING_STEPS}
# What a move from or to a corner or a king's square takes away from castling.
_LOSES = {0: "Q", 7: "K", 4: "KQ", 56: "q", 63: "k", 60: "kq"}


def _place_value() -> dict:
    """How much each piece likes each square, seen from white."""
    table = {}
    for piece in NAMES:
        row = []
        for sq in range(64):
            f, r = sq % 8, sq // 8
            middle = 7 - (abs(2 * f - 7) + abs(2 * r - 7)) // 2         # 0 in a corner, 6 in the centre
            row.append({PAWN: (r - 1) * 6 + (14 if f in (3, 4) and r in (3, 4) else 0) - (10 if f in (3, 4) and r == 1 else 0),
                        KNIGHT: middle * 7 - 25, BISHOP: middle * 4 - 10 - (8 if r == 0 else 0),
                        ROOK: 12 if r == 6 else 4 if f in (3, 4) else 0, QUEEN: middle * 2 - 5,
                        KING: (18 if f in (1, 2, 6) else 0) - r * 12 - (8 if f in (3, 4) else 0)}[piece] + VALUE[piece])
        table[piece] = row
        table[-piece] = [-row[(7 - sq // 8) * 8 + sq % 8] for sq in range(64)]
    return table


_WORTH = _place_value()


class _OutOfTime(Exception):
    pass


class Chess:
    def __init__(self, fen: str = START):
        rows, side, castle, passing, half, full = fen.split()
        self.board = [0] * 64
        for r, row in enumerate(rows.split("/")):
            f = 0
            for ch in row:
                if ch.isdigit():
                    f += int(ch)
                else:
                    self.board[(7 - r) * 8 + f] = _FEN[ch.lower()] * (1 if ch.isupper() else -1)
                    f += 1
        self.side = 1 if side == "w" else -1
        self.castle = "" if castle == "-" else castle
        self.passing = -1 if passing == "-" else square(passing)
        self.half, self.full = int(half), int(full)
        self.score = sum(_WORTH[p][sq] for sq, p in enumerate(self.board) if p)
        self._past: list = []
        self._keys = [self._key()]

    def fen(self) -> str:
        rows = []
        for r in range(7, -1, -1):
            row = "".join("." if not p else ("pnbrqk"[abs(p) - 1].upper() if p > 0 else "pnbrqk"[abs(p) - 1])
                          for p in self.board[r * 8:r * 8 + 8])
            rows.append(re.sub(r"\.+", lambda dots: str(len(dots[0])), row))
        return " ".join(("/".join(rows), "w" if self.side > 0 else "b", self.castle or "-",
                         name_of(self.passing) if self.passing >= 0 else "-", str(self.half), str(self.full)))

    def _key(self) -> tuple:
        return tuple(self.board), self.side, self.castle, self.passing

    # ── the rules ──

    def attacked(self, sq: int, by: int) -> bool:
        board = self.board
        f, r = sq % 8, sq // 8 - by
        if 0 <= r < 8 and ((f and board[r * 8 + f - 1] == by * PAWN) or (f < 7 and board[r * 8 + f + 1] == by * PAWN)):
            return True
        for piece, steps in ((KNIGHT, _KNIGHT_STEPS), (KING, _KING_STEPS)):
            if any(board[ray[0]] == by * piece for ray in steps[sq]):
                return True
        for rays, piece in ((_ROOK_RAYS, ROOK), (_BISHOP_RAYS, BISHOP)):
            for ray in rays[sq]:
                for at in ray:
                    found = board[at]
                    if found:
                        if found in (by * piece, by * QUEEN):
                            return True
                        break
        return False

    def in_check(self, side: int = 0) -> bool:
        side = side or self.side
        return KING * side in self.board and self.attacked(self.board.index(KING * side), -side)

    def _candidates(self, takes_only: bool = False) -> list:
        """Moves by how the pieces go, before looking at one's own king."""
        board, side, out = self.board, self.side, []
        for sq, p in enumerate(board):
            if p * side <= 0:
                continue
            piece = abs(p)
            if piece == PAWN:
                f, r = sq % 8, sq // 8
                ahead, last = sq + 8 * side, r + side in (0, 7)
                goes = [ahead + d for d in (-1, 1) if 0 <= f + d < 8
                        and (board[ahead + d] * side < 0 or ahead + d == self.passing)]
                if not board[ahead] and (last or not takes_only):
                    goes.append(ahead)
                    if r == (1 if side > 0 else 6) and not board[ahead + 8 * side]:
                        goes.append(ahead + 8 * side)
                for to in goes:
                    out.extend((sq, to, up) for up in ((QUEEN, ROOK, BISHOP, KNIGHT) if last else (0,)))
                continue
            for ray in _MOVES[piece][sq]:
                for to in ray:
                    there = board[to]
                    if there * side <= 0 and (there or not takes_only):
                        out.append((sq, to, 0))
                    if there:
                        break
            if piece == KING and not takes_only and self.castle and sq in (4, 60):
                for mark, between, path in (("K", (1, 2), (0, 1, 2)), ("Q", (-1, -2, -3), (0, -1, -2))):
                    if ((mark if side > 0 else mark.lower()) in self.castle and not any(board[sq + d] for d in between)
                            and not any(self.attacked(sq + d, -side) for d in path)):
                        out.append((sq, sq + path[-1], 0))
        return out

    def push(self, move: tuple) -> None:
        frm, to, up = move
        board, side = self.board, self.side
        piece, taken, at = board[frm], board[to], to
        if abs(piece) == PAWN and to == self.passing:
            at = to - 8 * side
            taken = board[at]
        self._past.append((move, taken, at, self.castle, self.passing, self.half, self.score))
        if taken:
            self.score -= _WORTH[taken][at]
            board[at] = 0
        board[frm], board[to] = 0, up * side or piece
        self.score += _WORTH[board[to]][to] - _WORTH[piece][frm]
        if abs(piece) == KING and abs(to - frm) == 2:
            corner, beside = (frm + 3, frm + 1) if to > frm else (frm - 4, frm - 1)
            board[beside], board[corner] = board[corner], 0
            self.score += _WORTH[ROOK * side][beside] - _WORTH[ROOK * side][corner]
        for sq in (frm, to):
            if self.castle and sq in _LOSES:
                self.castle = "".join(mark for mark in self.castle if mark not in _LOSES[sq])
        self.passing = -1
        if abs(piece) == PAWN and abs(to - frm) == 16:      # only when a pawn could really take it
            beside = [to + d for d in (-1, 1) if 0 <= to % 8 + d < 8]
            if any(board[sq] == -side * PAWN for sq in beside):
                self.passing = (frm + to) // 2
        self.half = 0 if taken or abs(piece) == PAWN else self.half + 1
        self.full += side < 0
        self.side = -side

    def pop(self) -> None:
        move, taken, at, self.castle, self.passing, self.half, self.score = self._past.pop()
        frm, to, up = move
        board = self.board
        self.side = side = -self.side
        self.full -= side < 0
        board[frm], board[to] = side * PAWN if up else board[to], 0
        if taken:
            board[at] = taken
        if abs(board[frm]) == KING and abs(to - frm) == 2:
            corner, beside = (frm + 3, frm + 1) if to > frm else (frm - 4, frm - 1)
            board[corner], board[beside] = board[beside], 0

    def moves(self) -> list:
        out = []
        for move in self._candidates():
            self.push(move)
            if not self.in_check(-self.side):
                out.append(move)
            self.pop()
        return out

    def play(self, move: tuple) -> None:
        """A move of the real game: it also counts for repetition."""
        self.push(move)
        self._keys.append(self._key())

    def result(self) -> tuple | None:
        """(why it ended, who won: 1 white, -1 black, 0 nobody), or None while it goes on."""
        if not self.moves():
            return ("mate", -self.side) if self.in_check() else ("ahogado", 0)
        left = [abs(p) for p in self.board if p and abs(p) != KING]
        if not left or (len(left) == 1 and left[0] in (KNIGHT, BISHOP)):
            return "material", 0
        if self.half >= 100:
            return "cincuenta", 0
        if self._times() >= 3:
            return "repetición", 0
        return None

    def _times(self) -> int:
        """How many times this very position has been on the board."""
        if len(self._keys) != len(self._past) + 1:      # moves made with push: count them going back
            made, keys = [past[0] for past in self._past], [self._key()]
            for _ in made:
                self.pop()
                keys.append(self._key())
            for move in made:
                self.push(move)
            return keys.count(keys[0])
        return self._keys.count(self._keys[-1])

    # ── in words ──

    def tell(self, move: tuple) -> str:
        frm, to, up = move
        piece, taken = abs(self.board[frm]), abs(self.board[to])
        if piece == KING and abs(to - frm) == 2:
            return "enroque corto" if to > frm else "enroque largo"
        if piece == PAWN and to == self.passing:
            taken = PAWN
        text = f"{NAMES[piece]} toma {NAMES[taken]} en {name_of(to)}" if taken else f"{NAMES[piece]} a {name_of(to)}"
        return text + (f" y corona {NAMES[up]}" if up else "")

    def read(self, text: str) -> tuple:
        """(move, "") for what the owner said or wrote, or (None, why it cannot be)."""
        pawn = re.search(r"\b([a-h])x([a-h][1-8])", str(text or ""))       # cxd5: the pawn of c; Cxd5: a knight
        text, legal = _spell(text), self.moves()
        if re.search(r"enro[qc]|\bo-?o\b|\b0-?0\b", text):
            long = bool(re.search(r"larg|dama|o-?o-?o|0-?0-?0", text))
            for move in legal:
                if abs(self.board[move[0]]) == KING and move[1] - move[0] == (-2 if long else 2):
                    return move, ""
            return None, "Ahora no se puede hacer ese enroque."
        up = QUEEN
        crown = re.search(r"(?:coron\w*|promo\w*|promuev\w*|=)\s*(?:a|en|con|por|una?|el|la)?\s*(caballo|alfil|torre|dama|reina|[cntadqb]\b)", text)
        if crown:
            up = _PIECES.get(crown[1]) or _LETTERS[crown[1]][0]
            text = text.replace(crown[0], " ")
        squares = [square(name) for name in re.findall(r"[a-h][1-8]", text)]
        if not squares:
            return None, "No entendí la jugada. Decime la pieza y la casilla: «caballo f3», o «e2 e4»."
        to, start = squares[-1], squares[0] if len(squares) > 1 else None
        fits = [m for m in legal if m[1] == to and (start is None or m[0] == start) and m[2] in (0, up)]
        kinds = self._kinds(text)
        if pawn:
            taking = [m for m in fits if abs(self.board[m[0]]) == PAWN and name_of(m[0])[0] == pawn[1]]
            if taking:
                return taking[0], ""
        if start is None:
            for kind in kinds or (PAWN,):
                chosen = [m for m in fits if abs(self.board[m[0]]) == kind]
                if chosen:
                    fits = chosen
                    break
            else:
                fits = [] if kinds else fits
            beside = re.search(r"\b[ctardnqkb]([a-h]|[1-8])x?[a-h][1-8]", text)
            if beside and len(fits) > 1:
                fits = [m for m in fits if beside[1] in name_of(m[0])] or fits
        if len(fits) == 1:
            return fits[0], ""
        if fits:
            places = " o ".join(name_of(m[0]) for m in fits)
            return None, f"Hay más de una pieza que puede ir a {name_of(to)}: la de {places}. ¿Cuál?"
        blocked = [m for m in self._candidates() if m[1] == to and (start is None or m[0] == start)
                   and (start is not None or abs(self.board[m[0]]) in (kinds or (PAWN,)))]
        if blocked:
            return None, "Esa jugada no se puede: tu rey quedaría en jaque."
        what = name_of(start) if start is not None else NAMES[kinds[0]] if kinds else "ninguna pieza tuya"
        return None, f"Esa jugada no se puede: {what} no llega a {name_of(to)}."

    @staticmethod
    def _kinds(text: str) -> tuple:
        for word, piece in _PIECES.items():
            if re.search(rf"\b{word}\b", text):
                return (piece,)
        letter = re.search(r"\b([ctardnqkb])(?:[a-h1-8]?x?)[a-h][1-8]", text)
        return _LETTERS[letter[1]] if letter else ()

    # ── how she plays ──

    def think(self, level: str = "normal", rng: random.Random | None = None) -> tuple:
        """Her move: a quick careless look (facil), a short one, or up to two seconds of search."""
        rng = rng or random.Random()
        deepest, doubt, seconds = {"facil": (1, 130, 1.0), "dificil": (6, 4, 2.0)}.get(level, (2, 25, 1.5))
        mine = Chess(self.fen())
        moves = mine.moves()
        rng.shuffle(moves)
        moves.sort(key=mine._promise, reverse=True)
        best, mine._until, mine._nodes = moves[0], time.perf_counter() + seconds, 0
        for depth in range(1, deepest + 1):
            scored, floor = [], -10 ** 6
            try:
                for move in moves:
                    mine.push(move)
                    try:
                        found = -mine._search(depth - 1, -10 ** 6, -floor + 2 * doubt)
                    finally:
                        mine.pop()
                    if (*self._keys,).count(self._after(move)) >= 2:
                        found = 0               # it would be a draw by repetition
                    floor = max(floor, found)
                    scored.append((found + rng.uniform(-doubt, doubt), move))
            except _OutOfTime:
                if len(scored) > 1 and depth > 1 and max(scored)[1] != moves[0]:
                    best = max(scored)[1]       # better than the best of the look before, which goes first
                break
            scored.sort(key=lambda pair: -pair[0])
            moves, best = [move for _, move in scored], scored[0][1]
            if scored[0][0] > 15000:
                break
        return best

    def _after(self, move: tuple) -> tuple:
        self.push(move)
        key = self._key()
        self.pop()
        return key

    def _promise(self, move: tuple) -> int:
        taken = abs(self.board[move[1]])
        return (10 * VALUE[taken] - VALUE[abs(self.board[move[0]])] if taken else 0) + move[2] * 100

    def _search(self, depth: int, low: int, high: int) -> int:
        """How good the position is for whoever plays now (negamax with alpha-beta)."""
        self._nodes += 1
        if not self._nodes % 256:
            time.sleep(0)                       # her voice and the window live in this process too
            if time.perf_counter() > self._until:
                raise _OutOfTime
        checked = self.in_check()
        if depth <= 0 and not checked:          # only captures from here, or stop
            calm = self.score * self.side
            if calm >= high or depth < -6:
                return calm
            low, moves = max(low, calm), self._candidates(takes_only=True)
        else:
            moves, calm = self._candidates(), None
        moves.sort(key=self._promise, reverse=True)
        best, played = -10 ** 6 if calm is None else calm, False
        for move in moves:
            self.push(move)
            try:
                if self.in_check(-self.side):
                    continue
                played = True
                found = -self._search(depth - 1, -high, -low)
            finally:
                self.pop()
            best, low = max(best, found), max(low, found)
            if low >= high:
                break
        if not played and calm is None:
            return -20000 - depth if checked else 0
        return best


_PIECES = {"peon": PAWN, "caballo": KNIGHT, "alfil": BISHOP, "torre": ROOK, "dama": QUEEN, "reina": QUEEN, "rey": KING,
           "knight": KNIGHT, "bishop": BISHOP, "rook": ROOK, "queen": QUEEN, "king": KING, "pawn": PAWN}
# One letter, in Spanish first and then in English: R is the king, or the rook when only that fits.
_LETTERS = {"c": (KNIGHT,), "n": (KNIGHT,), "a": (BISHOP,), "b": (BISHOP,), "t": (ROOK,), "r": (KING, ROOK),
            "d": (QUEEN,), "q": (QUEEN,), "k": (KING,)}
_FILES = {"a": "a", "be": "b", "b": "b", "ce": "c", "c": "c", "de": "d", "d": "d", "e": "e", "efe": "f", "f": "f",
          "ge": "g", "g": "g", "hache": "h", "h": "h"}
_RANKS = {"uno": "1", "dos": "2", "tres": "3", "cuatro": "4", "cinco": "5", "seis": "6", "siete": "7", "ocho": "8",
          **{n: n for n in "12345678"}}


def _spell(text: str) -> str:
    """Lower case without accents, and "efe tres" written as f3."""
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(rf"\b({'|'.join(_FILES)})\s+({'|'.join(_RANKS)})\b", lambda m: _FILES[m[1]] + _RANKS[m[2]], text)
