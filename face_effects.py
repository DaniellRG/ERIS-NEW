"""What floats around her face: hearts, sparkles, notes, and little signs with a word.

All of it is drawn in the same big pixels as her face (`face_pixels.Layer`), in the
room the canvas leaves around the helmet, so nothing ever covers her eyes.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

import numpy as np

from face_pixels import CANVAS_W, HEAD_H, HEAD_W, HEAD_X, HEAD_Y, Layer

INK = (43, 45, 74)

# ── little drawings ───────────────────────────────────────────────────────

_COLORS = {
    "#": INK, "p": (255, 92, 138), "P": (214, 48, 104), "w": (255, 255, 255),
    "y": (255, 224, 130), "Y": (244, 170, 52), "c": (255, 246, 214),
    "b": (120, 206, 250), "B": (58, 140, 210), "v": (190, 150, 250), "V": (124, 84, 204),
    "r": (240, 72, 72), "g": (110, 214, 150), "s": (226, 240, 252), "o": (255, 150, 70),
}

_ART = {
    "heart": [
        ["p.p", "ppp", ".p."],
        [".p.p.", "pwppp", "ppppP", ".ppP.", "..P.."],
        [".##.##.", "#pp#pp#", "#wppppP", "#ppppP#", ".#ppP#.", "..#P#..", "...#..."],
        ["..##.##..", ".#pp#pp#.", "#pwpppPp#", "#ppppppP#", "#pppppPP#", ".#pppPP#.",
         "..#pPP#..", "...#P#...", "....#...."],
        ["..###...###..", ".#ppp#.#ppp#.", "#pwwppppppPp#", "#pwpppppppPp#", "#ppppppppPPp#", "#pppppppppPP#",
         ".#pppppppPP#.", "..#pppppPP#..", "...#pppPP#...", "....#pPP#....", ".....#P#.....", "......#......"],
    ],
    "sparkle": [
        ["c"],
        [".c.", "ccc", ".c."],
        ["..c..", "..c..", "ccwcc", "..c..", "..c.."],
        ["...c...", "...c...", "..cwc..", "ccwwwcc", "..cwc..", "...c...", "...c..."],
        [".....c.....", ".....c.....", ".....c.....", "....cwc....", "...cwwwc...", "cccwwwwwccc",
         "...cwwwc...", "....cwc....", ".....c.....", ".....c.....", ".....c....."],
    ],
    "gold": [
        ["y"],
        [".y.", "ycy", ".y."],
        ["..y..", ".ycy.", "ycwcy", ".ycy.", "..Y.."],
        ["...y...", "..yyy..", ".yycyy.", "yycwcyy", ".yycyY.", "..yyY..", "...Y..."],
        [".....#.....", "....#y#....", "....#y#....", "...#yyy#...", "####ycy####", "#yyycwcyyY#",
         ".##yycyYY#.", "..#yyyyY#..", "..#yYYYY#..", ".#YY###YY#.", ".##.....##."],
    ],
    "note": [
        ["..vv.", "..v.v", "..v..", ".vv..", "vv..."],
        ["...vv...", "...vvv..", "...v.vv.", "...v..v.", "...v..v.", "...v....", ".vvv....", "vwvv....", "vvvV....", ".VV....."],
    ],
    "notes": [
        ["..bbbbbbbbb", "..bbbbbbbbb", "..b.......b", "..b.......b", "..b.......b", "..b.......b",
         ".bb......bb", "bwb.....bwb", "bbB.....bbB", ".B.......B."],
    ],
    "z": [
        ["bbb", ".b.", "bbb"],
        ["#####", "#bbb#", "##b##", "#bbb#", "#####"],
        ["#######", "#bbbbb#", "####bb#", ".##bb#.", "##bb##.", "#bb####", "#bbbbb#", "#######"],
    ],
    "sweat": [
        ["...#...", "..#b#..", ".#bb#..", ".#bbb#.", "#bwbbb#", "#bwbbB#", "#bbbBB#", ".#bBB#.", "..###.."],
    ],
    "drop": [["..#..", ".#b#.", "#bwb#", "#bbB#", ".###."]],
    "exclaim": [
        ["#####", "#rrr#", "#rrr#", "#rrr#", "#rrr#", "##r##", "#####", "#rrr#", "#####"],
    ],
    "question": [
        [".#####.", "#yyyyy#", "#y###y#", "###.#y#", "..##yy#", "..#y##.", "..###..", "..#y#..", "..###.."],
    ],
    "anger": [
        ["...#..#...", "..#r..r#..", ".#rr..rr#.", "#rr#..#rr#", "..........", "..........",
         "#rr#..#rr#", ".#rr..rr#.", "..#r..r#..", "...#..#..."],
    ],
    "bulb": [
        ["...###...", ".##yyy##.", "#yycyyYy#", "#ycwyyYy#", "#yyyyyYy#", ".#yyyYy#.", "..#yYy#..",
         "..#####..", "..#sss#..", "...###..."],
    ],
    "snow": [["s.s.s", ".sws.", "swwws", ".sws.", "s.s.s"], [".s.", "sws", ".s."]],
    "steam": [[".ww.", "wwww", ".ww."], ["..www..", ".wwwww.", "wwwwwww", ".wwww.."]],
    "flame": [["..o..", ".oo..", ".oyo.", "oyyyo", "oycyo", ".ooo."]],
    "coin": [[".####.", "#yyyY#", "#yccY#", "#yccY#", "#yccY#", "#yyYY#", ".####."]],
}
_CONFETTI = ("p", "y", "b", "g", "v", "o")


def _sprite(rows: list) -> tuple:
    wide = max(len(r) for r in rows)
    mask = np.zeros((len(rows), wide), np.float32)
    color = np.zeros((len(rows), wide, 3), np.float32)
    for y, row in enumerate(rows):
        for x, letter in enumerate(row):
            if letter != ".":
                mask[y, x] = 1.0
                color[y, x] = _COLORS[letter]
    return mask, color


SPRITES = {name: [_sprite(rows) for rows in frames] for name, frames in _ART.items()}
for _letter in _CONFETTI:
    SPRITES[f"confetti_{_letter}"] = [_sprite([_letter * 3, _letter * 3]), _sprite([_letter * 2] * 3)]


@dataclass
class Bit:
    kind: str
    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0
    fall: float = 0.0
    life: float = 1.6
    sway: float = 0.0
    twinkle: bool = False
    age: float = 0.0
    phase: float = 0.0


# How each thing moves. Where: "sides" (both shoulders of the helmet), "top",
# "crown" (its upper right, where a thought comes out), "all" (falls over the canvas).
_WAYS = {
    "heart": dict(where="sides", up=(16, 26), life=(1.6, 2.4), sway=3.0),
    "sparkle": dict(where="around", up=(0, 0), life=(0.6, 1.1), twinkle=True),
    "gold": dict(where="around", up=(0, 0), life=(0.6, 1.1), twinkle=True),
    "note": dict(where="sides", up=(12, 20), life=(1.8, 2.6), sway=4.0),
    "notes": dict(where="sides", up=(12, 18), life=(1.8, 2.6), sway=4.0),
    "z": dict(where="crown", up=(8, 11), life=(2.4, 3.0), sway=2.5, side=7),
    "sweat": dict(where="temple", up=(-9, -6), life=(1.3, 1.7)),
    "drop": dict(where="sides", up=(20, 34), life=(0.7, 1.0), fall=90.0, side=18),
    "exclaim": dict(where="crown", up=(0, 1), life=(1.4, 1.6)),
    "question": dict(where="crown", up=(1, 3), life=(1.8, 2.2), sway=1.0),
    "anger": dict(where="temple", up=(0, 0), life=(1.4, 1.8)),
    "bulb": dict(where="crown", up=(1, 2), life=(1.8, 2.2)),
    "snow": dict(where="all", up=(-22, -13), life=(5.0, 7.0), sway=4.0),
    "steam": dict(where="sides", up=(14, 22), life=(0.9, 1.3), side=12),
    "flame": dict(where="sides", up=(18, 28), life=(0.8, 1.2), sway=2.0),
    "coin": dict(where="all", up=(-52, -34), life=(2.6, 3.4)),
    "confetti": dict(where="burst", up=(48, 84), life=(1.8, 2.6), fall=74.0, side=46, sway=2.0),
}
MOST = 44


class Effects:
    """Everything that floats now. `steady` keeps coming while an expression lasts."""

    def __init__(self, dice: random.Random | None = None):
        self.dice = dice or random.Random()
        self.bits: list[Bit] = []
        self.steady: dict[str, float] = {}
        self._owed: dict[str, float] = {}
        self._side = 1

    def keep(self, steady: dict | None) -> None:
        """What keeps coming, as how many a second of each kind."""
        self.steady = dict(steady or {})
        self._owed = {k: v for k, v in self._owed.items() if k in self.steady}

    def burst(self, kind: str, count: int = 1) -> None:
        for _ in range(count):
            self._add(kind)

    def clear(self) -> None:
        self.bits.clear()
        self.keep(None)

    def _add(self, kind: str) -> None:
        way = _WAYS.get(kind)
        if way is None or len(self.bits) >= MOST:
            return
        dice, self._side = self.dice, -self._side
        left, right = HEAD_X, HEAD_X + HEAD_W
        where = way["where"]
        x, y = HEAD_X + HEAD_W / 2, HEAD_Y
        if where == "sides":
            x = left + dice.uniform(-12, 6) if self._side < 0 else right + dice.uniform(-6, 10)
            y = HEAD_Y + dice.uniform(28, 92)
        elif where == "around":
            turn = dice.uniform(0, 2 * math.pi)
            x = left + HEAD_W / 2 + math.cos(turn) * (HEAD_W / 2 + dice.uniform(0, 9))
            y = HEAD_Y + HEAD_H / 2 + math.sin(turn) * (HEAD_H / 2 + dice.uniform(0, 7))
        elif where == "crown":
            x, y = left + 128 + dice.uniform(-3, 3), HEAD_Y - 2
        elif where == "temple":
            x, y = left + 141 + dice.uniform(-3, 2), HEAD_Y + 24
        elif where == "all":
            x, y = dice.uniform(6, CANVAS_W - 6), dice.uniform(-6, 4)
        elif where == "burst":
            x, y = left + HEAD_W / 2 + dice.uniform(-46, 46), HEAD_Y + dice.uniform(6, 22)
        side = way.get("side", 3)
        push = dice.uniform(-side, side) if where != "crown" else dice.uniform(0.4, 1.0) * side
        name = f"confetti_{dice.choice(_CONFETTI)}" if kind == "confetti" else kind
        self.bits.append(Bit(name, x, y, push, -dice.uniform(*way["up"]), way.get("fall", 0.0),
                             dice.uniform(*way["life"]), way.get("sway", 0.0),
                             way.get("twinkle", False), 0.0, dice.uniform(0, 6.28)))

    def step(self, dt: float) -> None:
        for kind, each in self.steady.items():
            owed = self._owed.get(kind, 0.8) + each * dt
            while owed >= 1.0:
                self._add(kind)
                owed -= 1.0
            self._owed[kind] = owed
        for bit in self.bits:
            bit.age += dt
            bit.vy += bit.fall * dt
            bit.x += bit.vx * dt
            bit.y += bit.vy * dt
        self.bits = [b for b in self.bits if b.age < b.life]

    def draw(self, layer: Layer) -> None:
        for bit in self.bits:
            frames = SPRITES[bit.kind]
            k = bit.age / bit.life
            last = len(frames) - 1
            if bit.twinkle:
                frame = round(last * math.sin(math.pi * k))
            elif bit.kind.startswith("confetti"):
                frame = int(bit.age * 7 + bit.phase) % (last + 1)
            else:                                    # it pops in, small first
                frame = min(last, int(bit.age / 0.07))
            mask, color = frames[frame]
            alpha = 1.0 if k < 0.72 or bit.twinkle else max(0.0, (1.0 - k) / 0.28)
            x = bit.x + math.sin(bit.age * 3.4 + bit.phase) * bit.sway
            layer.put(int(round(x - mask.shape[1] / 2)), int(round(bit.y - mask.shape[0] / 2)),
                      mask, color, alpha)


# ── signs ─────────────────────────────────────────────────────────────────

_FONT = {
    "A": ".###.#...##...#######...##...##...#", "B": "####.#...##...#####.#...##...#####.",
    "C": ".###.#...##....#....#....#...#.###.", "D": "####.#...##...##...##...##...#####.",
    "E": "######....#....####.#....#....#####", "F": "######....#....####.#....#....#....",
    "G": ".###.#...##....#.####...##...#.###.", "H": "#...##...##...#######...##...##...#",
    "I": "###.#..#..#..#..#.###", "J": "..###...#....#....#....##...#.###..",
    "K": "#...##..#.#.#..##...#.#..#..#.#...#", "L": "#....#....#....#....#....#....#####",
    "M": "#...###.###.#.##.#.##...##...##...#", "N": "#...###..##.#.##..###...##...##...#",
    "O": ".###.#...##...##...##...##...#.###.", "P": "####.#...##...#####.#....#....#....",
    "Q": ".###.#...##...##...##.#.##..#..##.#", "R": "####.#...##...#####.#.#..#..#.#...#",
    "S": ".#####....#.....###.....#....#####.", "T": "#####..#....#....#....#....#....#..",
    "U": "#...##...##...##...##...##...#.###.", "V": "#...##...##...##...##...#.#.#...#..",
    "W": "#...##...##...##.#.##.#.###.###...#", "X": "#...##...#.#.#...#...#.#.#...##...#",
    "Y": "#...##...#.#.#...#....#....#....#..", "Z": "#####....#...#...#...#...#....#####",
    "0": ".###.#...##..###.#.###..##...#.###.", "1": "..#...##....#....#....#....#...###.",
    "2": ".###.#...#....#...#...#...#...#####", "3": "####.....#....#.###.....#....#####.",
    "4": "#...##...##...######....#....#....#", "5": "######....####.....#....##...#.###.",
    "6": ".###.#....#....####.#...##...#.###.", "7": "#####....#...#...#...#....#....#...",
    "8": ".###.#...##...#.###.#...##...#.###.", "9": ".###.#...##...#.####....#....#.###.",
    "!": "#####.#", "¡": "#.#####", "?": ".###.#...#....#...#...#.........#..",
    "¿": "..#.........#...#...#....#...#.###.", ".": "......#", ",": ".....##", ":": "..#..#.",
    "-": ".........###.........", "'": "##.....", "+": "..........#....#..#####..#....#....",
    "(": "..#.#.#..#..#...#...#", ")": "#...#...#..#..#.#.#..",
    "%": "##..###..#...#...#...#...#..###..##", "/": "....#....#...#...#...#...#....#....",
    "♥": "......#.#.#############.###...#....",
    "~": "...........#...#.#.#...#...........",
}


def _glyph(letter: str) -> np.ndarray:
    drawn = _FONT[letter]
    wide = len(drawn) // 7
    return np.array([c == "#" for c in drawn[:wide * 7]], np.float32).reshape(7, wide)


def _letter(letter: str) -> np.ndarray | None:
    """Nine rows: two for the accent, seven for the letter."""
    base, mark = {"Á": ("A", "´"), "É": ("E", "´"), "Í": ("I", "´"), "Ó": ("O", "´"),
                  "Ú": ("U", "´"), "Ñ": ("N", "~"), "Ü": ("U", "¨")}.get(letter, (letter, ""))
    if base not in _FONT:
        return None
    body = _glyph(base)
    out = np.zeros((9, body.shape[1]), np.float32)
    out[2:] = body
    middle = body.shape[1] // 2
    if mark == "´":
        out[0, middle:middle + 2] = 1.0
    elif mark == "~":
        out[0, 1:4] = 1.0
    elif mark == "¨":
        out[0, [1, 3]] = 1.0
    return out


def write(text: str) -> np.ndarray:
    """A line of text as rows of pixels; a letter she has no drawing for is a space."""
    parts = []
    for letter in text.upper().replace("…", "...").replace("“", "'").replace('"', "'"):
        drawn = _letter(letter)
        parts.append(np.zeros((9, 3), np.float32) if drawn is None else drawn)
        parts.append(np.zeros((9, 1), np.float32))
    return np.concatenate(parts[:-1], axis=1) if parts else np.zeros((9, 1), np.float32)


LINE = 21               # letters in a line of a sign


def lines_of(text: str) -> list[str]:
    """At most two lines, cut between words."""
    rows, words = [""], str(text or "").split()
    for index, word in enumerate(words):
        word = word[:LINE]
        if len(rows[-1]) + len(word) + 1 <= LINE or not rows[-1]:
            rows[-1] = f"{rows[-1]} {word}".strip()
        elif len(rows) == 1:
            rows.append(word)
        else:
            rows[-1] = rows[-1][:LINE - 3].rstrip(" ,.") + "..."
            break
    return [r for r in rows if r]


STYLES = {              # paper, its shadow, border and letters
    "pink": ((255, 168, 200), (240, 124, 168), (70, 32, 66)),
    "blue": ((176, 222, 255), (124, 184, 240), (34, 48, 92)),
    "yellow": ((255, 230, 144), (246, 196, 90), (84, 54, 24)),
    "violet": ((214, 190, 255), (174, 144, 240), (54, 36, 98)),
    "white": ((250, 252, 255), (208, 218, 234), INK),
    "red": ((255, 164, 152), (238, 112, 106), (92, 24, 36)),
    "green": ((186, 242, 200), (128, 212, 154), (24, 70, 54)),
}


@dataclass
class Sign:
    """A bubble with a word (and a little drawing) that pops over her helmet."""

    text: str
    icon: str = ""
    style: str = "pink"
    seconds: float = 2.6
    age: float = 0.0
    _drawn: tuple = field(default=(), repr=False)

    @property
    def over(self) -> bool:
        return self.age >= self.seconds

    def _make(self) -> tuple:
        rows = [write(line) for line in lines_of(self.text)]
        icon = SPRITES.get(self.icon, [None])[-1]
        gap = icon[0].shape[1] + 3 if icon else 0
        wide = gap + max([r.shape[1] for r in rows] or [0]) + 8
        high = max(len(rows) * 10 + 7, (icon[0].shape[0] + 8) if icon else 0)
        paper, shade, ink = STYLES.get(self.style, STYLES["pink"])
        mask = np.ones((high, wide), np.float32)
        for y, x in ((0, 0), (0, 1), (1, 0)):
            for yy in (y, high - 1 - y):
                for xx in (x, wide - 1 - x):
                    mask[yy, xx] = 0.0
        color = np.empty((high, wide, 3), np.float32)
        color[:] = paper
        color[high - 4:] = shade
        color[1, 3:wide - 3] = np.minimum(255, np.asarray(paper, np.float32) + 40)
        color[[0, high - 1]] = ink
        color[:, [0, wide - 1]] = ink
        for yy in (1, high - 2):
            color[yy, [1, wide - 2]] = ink
        board = Layer(wide, high + 5)
        board.put(0, 0, mask, color)
        middle = wide // 2
        for step, half in enumerate((4, 3, 2, 1, 0)):          # its tail
            y = high - 1 + step
            board.put(middle - half, y, np.ones((1, half * 2 + 1), np.float32), shade)
            board.put(middle - half - 1, y, np.ones((1, 1), np.float32), ink)
            board.put(middle + half + 1, y, np.ones((1, 1), np.float32), ink)
        board.put(middle, high + 4, np.ones((1, 1), np.float32), ink)
        if icon:
            board.put(4, (high - icon[0].shape[0]) // 2, icon[0], icon[1])
        for index, row in enumerate(rows):
            board.put(4 + gap, (high - len(rows) * 10) // 2 + index * 10 - 1, row, ink)
        return (board.px,)

    def draw(self, layer: Layer) -> None:
        if not self._drawn:
            self._drawn = self._make()
        px = self._drawn[0]
        # It springs open, waits moving a little, and folds.
        grow = min(1.0, self.age / 0.16)
        if grow < 1.0:
            size = 0.35 + 0.75 * grow
        elif self.age < 0.26:
            size = 1.1 - 0.1 * (self.age - 0.16) / 0.10
        else:
            size = min(1.0, max(0.0, (self.seconds - self.age) / 0.14))
        if size < 0.12:
            return
        high, wide = px.shape[:2]
        if abs(size - 1.0) > 0.02:
            new_h, new_w = max(2, int(high * size)), max(2, int(wide * size))
            ys = (np.arange(new_h) * high / new_h).astype(int)
            xs = (np.arange(new_w) * wide / new_w).astype(int)
            px = px[ys][:, xs]
        foot = HEAD_Y + 3 + round(math.sin(self.age * 4.0) * 0.9)
        x = int(HEAD_X + 74 - px.shape[1] / 2)
        x = max(1, min(x, CANVAS_W - px.shape[1] - 1))
        alpha = px[..., 3]
        color = np.where(alpha[..., None] > 0, px[..., :3] / np.maximum(alpha[..., None], 1e-6), 0) * 255
        layer.put(x, foot - px.shape[0], alpha, color)
