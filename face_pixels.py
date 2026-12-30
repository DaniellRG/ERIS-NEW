"""The pixels of her face: eyes, lashes, brows, mouth and cheeks on the glass of a helmet.

Nothing here is a picture of an expression. Every feature is a shape worked out
from a few numbers (how open an eye is, how much a mouth smiles), so any face can
turn into any other one passing through all the faces in between, and the mouth
can follow her voice. The helmet itself is one still picture (`assets/face/shell.png`).

Sizes are in cells: the big pixels of the drawing. The helmet takes 166 x 139 of
them, inside a canvas with room around it for hearts, sparkles and signs.
"""
from __future__ import annotations

import math

import numpy as np

CANVAS_W, CANVAS_H = 212, 180
HEAD_X, HEAD_Y, HEAD_W, HEAD_H = 23, 34, 166, 139
MIDDLE_X = HEAD_X + 82.5
EYE_Y = HEAD_Y + 69.5
EYE_APART = 26.0
MOUTH_Y = HEAD_Y + 96.5
CHEEK_Y = HEAD_Y + 88
CHEEK_APART = 36.5

INK = (45, 51, 79)
DEEP = (47, 64, 90)
WATER = (87, 149, 180)
WATER_TOP = (68, 116, 147)
PLUM = (112, 44, 64)
TONGUE = (232, 98, 112)
TONGUE_LIGHT = (250, 142, 148)
TEETH = (250, 252, 255)
BLUSH = (254, 132, 142)
PINK = (255, 92, 138)
PINK_DARK = (196, 44, 96)
PINK_DEEP = (232, 62, 114)
GOLD = (255, 205, 74)
GOLD_DARK = (190, 116, 28)
GOLD_DEEP = (246, 168, 44)
TEAR = (122, 200, 244)
TEAR_DARK = (62, 138, 200)
WHITE = (255, 255, 255)

# A face at rest. Whatever an expression does not name keeps these numbers.
REST = {
    # eyes: 0 closed, 1 open; bend 1 is the ^ of a laugh, -1 the ‿ of a nap
    "open": 1.0, "bend": 0.0, "size": 1.0, "slant": 0.0, "lid": 0.0, "low": 0.0,
    "open_r": 0.0, "bend_r": 0.0,          # added to her other eye only (a wink)
    "gaze_x": 0.0, "gaze_y": 0.0, "shine": 1.0, "wet": 0.0, "special": 0.0,
    "brow": 0.0, "brow_slant": 0.0, "brow_y": 0.0, "brow_r": 0.0,
    # mouth: half its width, how much it smiles, how open, 1 round .. 0 a laugh
    "wide": 11.5, "smile": 4.0, "mouth": 0.0, "round": 0.0, "tongue": 0.0,
    "teeth": 0.0, "skew": 0.0, "wave": 0.0, "lick": 0.0, "pink": 0.0,
    "mouth_x": 0.0, "mouth_y": 0.0,
    "blush": 0.8, "cry": 0.0, "gloom": 0.0, "heat": 0.0, "green": 0.0,
}

_LASH = np.array([[c == "#" for c in row] for row in (
    "....##.....",
    "....##.....",
    ".....###...",
    "......#####",
    ".#.....####",
    ".##....####",
    ".#########.",
    "...######..",
    "....#####..",
    "....####...",
    "......##...",
    "......#....",
    "......#....",
)], dtype=np.float32)

_MONEY = np.array([[c == "#" for c in row] for row in (
    "......##......",
    "......##......",
    "..##########..",
    ".############.",
    "###...##...##.",
    "###...##......",
    "###...##......",
    ".###########..",
    "..###########.",
    "......##..###.",
    "......##...###",
    "##....##...###",
    "###...##..###.",
    ".############.",
    "..#########...",
    "......##......",
    "......##......",
)], dtype=np.float32)


class Layer:
    """A small picture of big pixels, see-through where nothing was put."""

    def __init__(self, width: int = CANVAS_W, height: int = CANVAS_H):
        self.width, self.height = width, height
        self.px = np.zeros((height, width, 4), dtype=np.float32)   # colour times alpha
        self.used: tuple | None = None                             # x0, y0, x1, y1 with something

    def clear(self) -> None:
        if self.used:
            x0, y0, x1, y1 = self.used
            self.px[y0:y1, x0:x1] = 0.0
        self.used = None

    def put(self, x: int, y: int, mask, color, alpha: float = 1.0) -> None:
        """`mask` (rows of 0..1) with its corner at x, y; `color` one or one per cell."""
        high, wide = mask.shape
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.width, x + wide), min(self.height, y + high)
        if x0 >= x1 or y0 >= y1 or alpha <= 0.0:
            return
        u = self.used or (x0, y0, x1, y1)
        self.used = (min(u[0], x0), min(u[1], y0), max(u[2], x1), max(u[3], y1))
        cut = (slice(y0 - y, y1 - y), slice(x0 - x, x1 - x))
        cover = (mask[cut].astype(np.float32) * alpha)[..., None]
        paint = np.asarray(color, dtype=np.float32) / 255.0
        if paint.ndim == 3:
            paint = paint[cut]
        here = self.px[y0:y1, x0:x1]
        here *= 1.0 - cover
        here[..., :3] += paint * cover
        here[..., 3:] += cover

    def image(self):
        """Only the part that has something: (x, y, QImage), or None when it is empty."""
        from PyQt6.QtGui import QImage

        if self.used is None:
            return None
        x0, y0, x1, y1 = self.used
        x0, y0 = max(0, x0 - 1), max(0, y0 - 1)            # a free cell around: soft edges need it
        x1, y1 = min(self.width, x1 + 1), min(self.height, y1 + 1)
        part = self.px[y0:y1, x0:x1] * 255.0
        part += 0.5
        np.clip(part, 0.0, 255.0, out=part)
        out = np.ascontiguousarray(part.astype(np.uint8)[..., (2, 1, 0, 3)])
        return x0, y0, QImage(out.data, x1 - x0, y1 - y0, (x1 - x0) * 4,
                              QImage.Format.Format_ARGB32_Premultiplied).copy()


def _grid(half_w: int, half_h: int):
    ys, xs = np.mgrid[-half_h:half_h + 1, -half_w:half_w + 1].astype(np.float32)
    return xs, ys


_EYE_X, _EYE_Y = _grid(15, 21)
_MOUTH_X, _MOUTH_Y = _grid(22, 24)
_CHEEK_X, _CHEEK_Y = _grid(16, 12)
_GLOW = np.exp(-((_CHEEK_X / 9.5) ** 2 + (_CHEEK_Y / 6.5) ** 2)) * 0.62


_GLASS_Y, _GLASS_X = np.mgrid[0:92, 0:112].astype(np.float32)
_GLASS = ((np.abs(_GLASS_X - 55.5) / 54.0) ** 5 + (np.abs(_GLASS_Y - 45.5) / 45.0) ** 5 <= 1.0
          ).astype(np.float32)


def _mix(one, two, k):
    k = np.clip(k, 0.0, 1.0)[..., None]
    return np.asarray(one, np.float32) * (1 - k) + np.asarray(two, np.float32) * k


# ── eyes ──────────────────────────────────────────────────────────────────

def _eye(layer: Layer, side: int, p: dict, now: float) -> None:
    """One eye; `side` is -1 for the one on the left of the picture."""
    opened = p["open"] + (p["open_r"] if side > 0 else 0.0)
    bend = p["bend"] + (p["bend_r"] if side > 0 else 0.0)
    opened = max(0.0, min(1.35, opened)) * (1.0 - p["special"])
    if p["special"] > 0.85:
        return
    closed = 1.0 - min(1.0, opened)
    half_w = 7.5 * (0.6 + 0.4 * p["size"]) + 3.0 * closed * abs(bend)
    half_h = 13.5 * opened * p["size"]
    gaze_x, gaze_y = round(p["gaze_x"]), round(p["gaze_y"])
    xs, ys = _EYE_X, _EYE_Y

    u = np.abs(xs) / half_w
    inside = np.clip(1.0 - u ** 3.4, 0.0, 1.0)
    half = np.maximum(half_h * inside ** 0.4, 1.8)
    curve = (-bend * closed * (9.5 * np.clip(1.0 - u ** 2.6, 0, 1) ** 0.8 - 4.6)
             + 4.5 * closed * (1.0 - 0.7 * abs(bend)))
    low = ys - curve
    mask = (np.abs(low) <= half) & (u <= 1.0)
    inner = xs * -side / half_w                      # 1 at the side of her nose
    lid = p["lid"] * 2.0 * half_h
    if p["slant"] > 0:
        lid = lid + p["slant"] * 5.0 * (1.0 + inner) * min(1.0, opened)
    elif p["slant"] < 0:
        lid = lid - p["slant"] * 4.5 * (1.0 - inner) * min(1.0, opened)
    if half_h > 3.0:
        mask &= low >= -half_h + lid
        if p["low"] > 0.01:
            mask &= low <= half_h - p["low"] * (2.0 * half_h * 0.6 + 9.0 * (1.0 - u * u))
    if not mask.any():
        return

    color = np.broadcast_to(np.asarray(INK, np.float32), (*mask.shape, 3)).copy()
    if half_h > 3.0:
        down = low / half_h
        color = _mix(INK, DEEP, (down + 0.1) * 1.6)
        color = np.where((down > 0.55)[..., None], _mix(DEEP, WATER_TOP, (down - 0.55) * 0.5), color)
        bowl = ((xs / (half_w - 1.6)) ** 2 + ((low - half_h * 0.28) / (half_h * 0.56)) ** 2) <= 1.0
        bite = ((xs / (half_w - 2.6)) ** 2 + ((low - half_h * 0.05) / (half_h * 0.50)) ** 2) <= 1.0
        color = np.where((bowl & ~bite & (down > 0.25))[..., None],
                         _mix(WATER_TOP, WATER, (down - 0.3) * 2.2), color)
    left = int(round(MIDDLE_X + side * EYE_APART - 0.5)) + gaze_x
    top = int(round(EYE_Y - 0.5)) + gaze_y
    layer.put(left - 15, top - 21, mask, color)

    if half_h > 4.5 and p["shine"] > 0.05:
        wob = math.sin(now * 5.0 + side) * p["wet"]
        big = (2.6 + 0.9 * p["wet"]) * p["shine"]
        hx, hy = -3.0 - gaze_x * 0.12 + wob * 0.5, -half_h * 0.43 + wob * 0.5
        dot = (np.abs(xs - hx) <= big) & (np.abs(low - hy) <= big + 0.6)
        dot &= (np.abs(xs - hx) + np.abs(low - hy)) <= big * 2.0 + 0.2
        layer.put(left - 15, top - 21, dot & mask, WHITE)
        if p["wet"] > 0.45:                          # tears held along the lower lid
            pool = (low > half_h * 0.62 + wob * 0.6) & (u <= 1.0) & (low <= half_h + 1.4)
            pool &= np.abs(xs) <= half_w * 0.95
            layer.put(left - 15, top - 21, pool, TEAR, 0.75)
            layer.put(left - 15, top - 21, pool & (np.round(xs * 0.5 + now * 2) % 4 == 0), WHITE, 0.8)
        if p["wet"] > 0.2 or p["size"] > 1.12:
            small = (np.abs(xs - 3.2 - wob * 0.6) <= 1.6) & (np.abs(low - half_h * 0.35) <= 1.6)
            layer.put(left - 15, top - 21, small & mask, WHITE, 0.95)

    # A lid that is down or tilted has a line of its own.
    heavy = min(1.0, max(p["lid"] * 4.0, abs(p["slant"]) * 1.6 - 0.2))
    if half_h > 3.0 and heavy > 0.15:
        rim = np.abs(low - (-half_h + lid)) <= 0.4 + 1.1 * heavy
        layer.put(left - 15, top - 21, rim & (np.abs(xs) <= half_w + 2.0 * heavy), INK)

    # The lash grows from the outer corner, wherever the lid is now.
    edge = int(round(half_w)) - 1
    column = mask[:, 15 + side * edge]
    if not column.any():
        return
    corner = int(np.argmax(column)) - 21
    lash = _LASH if side < 0 else _LASH[:, ::-1]
    droop = closed > 0.55 and bend < 0.35
    if droop:
        lash = lash[::-1]
        corner = int(len(column) - 1 - np.argmax(column[::-1])) - 21
    x = left - edge - 11 if side < 0 else left + edge + 1
    layer.put(x, top + corner - (8 if droop else 4), lash, INK)


def _special(layer: Layer, side: int, kind: str, p: dict, now: float) -> None:
    """Eyes that are a drawing: hearts, stars, spirals, money, ><."""
    grown = p["special"]
    if grown < 0.12 or not kind:
        return
    beat = 1.0
    if kind == "heart":
        beat = 1.0 + 0.09 * max(0.0, math.sin(now * 7.0)) ** 2
    elif kind == "star":
        beat = 1.0 + 0.07 * math.sin(now * 5.0 + side)
    size = max(0.1, grown * beat)
    left = int(round(MIDDLE_X + side * EYE_APART - 0.5)) + round(p["gaze_x"])
    top = int(round(EYE_Y - 0.5)) + round(p["gaze_y"])
    xs, ys = _EYE_X, _EYE_Y
    at = (left - 15, top - 21)
    if kind == "heart":
        def heart(radius):
            x, y = xs / radius, -(ys - 1.0) / radius
            return (x * x + y * y - 1.0) ** 3 - x * x * y ** 3 <= 0.0
        layer.put(*at, heart(11.2 * size), PINK_DARK)
        body = heart(9.6 * size)
        layer.put(*at, body, _mix(PINK, PINK_DEEP, (ys + 2) / 9.0))
        shine = (np.abs(xs + 5.2 * size) <= 1.7) & (np.abs(ys + 5.4 * size) <= 1.7)
        layer.put(*at, shine & body, WHITE)
        layer.put(*at, (np.abs(xs + 2.0 * size) <= 0.6) & (np.abs(ys + 7.0 * size) <= 0.6) & body, WHITE)
    elif kind == "star":
        turn = np.arctan2(xs, -ys)
        far = np.hypot(xs, ys)
        part = np.abs((turn / (2 * math.pi / 5) + 0.5) % 1.0 - 0.5) * 2.0
        edge = 1.0 / (1.0 + part * 1.05)
        layer.put(*at, far <= 13.6 * size * edge, GOLD_DARK)
        body = far <= 11.4 * size * edge
        layer.put(*at, body, _mix(GOLD, GOLD_DEEP, (ys + 1) / 9.0))
        layer.put(*at, (np.abs(xs + 2.2) <= 1.1) & (np.abs(ys + 2.4) <= 1.6) & body, WHITE)
    elif kind == "spiral":
        far = np.hypot(xs, ys)
        turn = np.arctan2(ys, xs) * side
        ring = ((far / 4.4 - (turn + now * 5.0) / (2 * math.pi)) % 1.0) < 0.48
        layer.put(*at, ring & (far <= 11.5 * size), INK)
    elif kind == "squeeze":
        inward = xs * -side
        arm = np.abs(inward - (6.0 - np.abs(ys) * 1.45)) <= 1.9
        layer.put(*at, arm & (np.abs(ys) <= 8.5 * size) & (np.abs(xs) <= 9), INK)
    elif kind == "money":
        shadow = _MONEY
        layer.put(left - 7, top - 7, shadow, (34, 110, 74), min(1.0, size))
        layer.put(left - 7, top - 8, shadow, (62, 190, 120), min(1.0, size))


def _brow(layer: Layer, side: int, p: dict) -> None:
    show = min(1.0, max(0.0, p["brow"]))
    if show < 0.05:
        return
    left = int(round(MIDDLE_X + side * EYE_APART - 0.5)) + round(p["gaze_x"] * 0.7)
    top = int(round(EYE_Y - 0.5)) - 20 + round(p["gaze_y"] * 0.7 + p["brow_y"]
                                                + (p["brow_r"] if side > 0 else 0.0))
    xs, ys = _grid(12, 10)
    inner = xs * -side / 6.5
    line = ys - p["brow_slant"] * 3.2 * inner + 2.6 * (1.0 - 0.7 * abs(p["brow_slant"])) * (
        1.0 - (xs / 6.5) ** 2)
    layer.put(left - 12, top - 10, (np.abs(line) <= 1.3) & (np.abs(xs) <= 6), INK, show)


# ── mouth ─────────────────────────────────────────────────────────────────

def _mouth(layer: Layer, p: dict, now: float) -> None:
    half_w = max(1.6, p["wide"])
    opened = max(0.0, p["mouth"])
    middle = int(round(MIDDLE_X + p["gaze_x"] * 0.6 + p["mouth_x"]))
    top = int(round(MOUTH_Y + p["gaze_y"] * 0.6 + p["mouth_y"]))
    xs, ys = _MOUTH_X, _MOUTH_Y

    u = np.clip(np.abs(xs) / half_w, 0.0, 1.0)
    line = -p["smile"] * (u ** 2.1 - 0.62) + p["skew"] * xs / half_w * 2.4
    if abs(p["wave"]) > 0.02:
        line = line + p["wave"] * 1.7 * np.sin(xs / half_w * math.pi * 2.0 + now * 6.0 * (p["cry"] > 0.2))
    bow = 2.0 + 0.7 * (1.0 - p["round"])
    profile = np.clip(1.0 - u ** bow, 0.0, 1.0) ** (1.0 / bow)
    rise = opened * (0.12 + 0.55 * p["round"]) * profile
    fall = opened * (1.0 - 0.32 * p["round"]) * profile
    reach = np.abs(xs) <= half_w
    lip = np.maximum(0.0, 1.35 - 0.5 * (u > 0.93))
    outer = (ys >= line - rise - lip) & (ys <= line + fall + lip)
    corner = (np.abs(xs) <= half_w + 1.0) & (np.abs(ys - line) <= 1.0) & (opened > 1.5)
    shape = (outer & reach) | corner
    at = (middle - 22, top - 24)

    if p["lick"] > 0.05:
        # The tip of her tongue, out at one side.
        lx = xs - half_w * 0.35
        ly = ys - (np.interp(half_w * 0.35, xs[0], line[0]) + fall[0, 22] + 1.0)
        tip = (np.abs(lx) <= 3.6) & (ly >= 0) & (ly <= 6.2 * p["lick"] - (np.abs(lx) > 2.6) * 1.6)
        rim = (np.abs(lx) <= 4.6) & (ly >= 0) & (ly <= 7.2 * p["lick"] - (np.abs(lx) > 3.4) * 1.6)
        layer.put(*at, rim, PINK_DARK)
        layer.put(*at, tip, TONGUE)
        layer.put(*at, tip & (np.abs(lx) <= 0.6) & (ly <= 4), TONGUE_LIGHT)

    ink = _mix(INK, PINK_DARK, np.full_like(xs, p["pink"]))
    layer.put(*at, shape, ink)
    if opened < 1.6:
        return
    hole = (ys > line - rise + 0.4) & (ys < line + fall - 0.4) & (np.abs(xs) <= half_w - 0.9)
    layer.put(*at, hole, PLUM)
    if p["tongue"] > 0.05 and opened > 2.6:
        base = line + fall
        lift = opened * 0.62 * p["tongue"]
        wide = half_w * 0.66
        tongue = hole & (ys >= base - lift * np.clip(1.0 - (xs / wide) ** 2, 0, 1) ** 0.5) & (np.abs(xs) <= wide)
        layer.put(*at, tongue, TONGUE)
        light = tongue & (ys <= base - lift + 1.6) & (np.abs(xs) <= wide * 0.45)
        layer.put(*at, light, TONGUE_LIGHT)
    if p["teeth"] > 0.05 and opened > 2.2:
        band = hole & (ys <= line - rise + 0.6 + max(1.6, opened * 0.95 * p["teeth"]))
        layer.put(*at, band, TEETH)
        if p["teeth"] > 0.8:                          # clenched: one line and the gaps
            mid = band & (np.abs(ys - (line + (fall - rise) / 2)) <= 0.6)
            gaps = band & (np.round(xs) % 5 == 0)
            layer.put(*at, mid | gaps, INK, 0.75)


def _cheek(layer: Layer, side: int, p: dict) -> None:
    if p["blush"] <= 0.02:
        return
    warm = min(1.6, p["blush"])
    left = int(round(MIDDLE_X + side * CHEEK_APART)) + round(p["gaze_x"] * 0.5)
    top = int(round(CHEEK_Y)) + round(p["gaze_y"] * 0.5 - p["low"] * 2.0)
    layer.put(left - 16, top - 12, np.clip(_GLOW * warm, 0, 0.92), BLUSH)
    slope = _CHEEK_X + _CHEEK_Y
    lines = (np.abs(_CHEEK_Y) <= 2) & (
        (np.abs(slope + 4.5) <= 0.8) | (np.abs(slope) <= 0.8) | (np.abs(slope - 4.5) <= 0.8))
    layer.put(left - 16, top - 12, lines, (250, 110, 128), min(1.0, 0.45 + warm * 0.4))


def _mist(layer: Layer, p: dict) -> None:
    """What covers the whole glass: gloom from above, heat, a sick green."""
    ys, glass = _GLASS_Y, _GLASS
    at = (HEAD_X + 27, HEAD_Y + 28)
    if p["gloom"] > 0.02:
        layer.put(*at, glass * np.clip(1.0 - ys / 58.0, 0, 1), (70, 82, 140), 0.55 * p["gloom"])
    if p["heat"] > 0.02:
        layer.put(*at, glass * np.clip(ys / 92.0, 0, 1), (255, 96, 70), 0.55 * p["heat"])
    if p["green"] > 0.02:
        layer.put(*at, glass * np.clip(ys / 80.0, 0.15, 1), (110, 196, 110), 0.5 * p["green"])


def _tears(layer: Layer, side: int, p: dict, now: float) -> None:
    if p["cry"] < 0.05:
        return
    strong = min(1.0, p["cry"])
    left = int(round(MIDDLE_X + side * EYE_APART - 0.5)) + round(p["gaze_x"])
    top = int(round(EYE_Y)) + 9 + round(p["gaze_y"])
    long = int(26 * strong)
    if long < 3:
        return
    ys, xs = np.mgrid[0:long, -5:6].astype(np.float32)
    wide = 3.2 + 0.9 * np.sin(ys * 0.5 - now * 14.0)
    layer.put(left - 5, top, np.abs(xs) <= wide, TEAR_DARK, 0.85)
    layer.put(left - 5, top, np.abs(xs) <= wide - 1.0, TEAR)
    layer.put(left - 5, top, (np.abs(xs + 1) <= 0.6) & (((ys - now * 34.0) % 9) < 5), WHITE, 0.9)


def draw(layer: Layer, p: dict, special: str = "", now: float = 0.0) -> None:
    """The whole face, for the numbers in `p` (every name of `REST`)."""
    _mist(layer, p)
    for side in (-1, 1):
        _cheek(layer, side, p)
    for side in (-1, 1):
        _eye(layer, side, p, now)
        _special(layer, side, special, p, now)
        _brow(layer, side, p)
        _tears(layer, side, p, now)
    _mouth(layer, p, now)
