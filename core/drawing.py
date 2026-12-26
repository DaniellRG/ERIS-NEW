"""A drawing as data: plan it, look at it in private, and turn it into mouse work.

The text model describes the subject as simple shapes (``ask_plan``); every
shape becomes strokes and paint-bucket clicks on a virtual canvas
(``compile_ops``), so ERIS sees the picture before she touches the mouse and
knows how the real canvas must end up (``similarity``). Coordinates of a plan
go from 0 to 1000 across and 0 to ``1000 * height / width`` down.
"""
from __future__ import annotations

import json
import math
import re

import numpy as np

# Paint's palette in the order it is shown (two rows of ten).
PALETTE = {
    "negro": (0, 0, 0), "gris": (127, 127, 127), "bordo": (136, 0, 21), "rojo": (237, 28, 36),
    "naranja": (255, 127, 39), "amarillo": (255, 242, 0), "verde": (34, 177, 76),
    "turquesa": (0, 162, 232), "indigo": (63, 72, 204), "violeta": (163, 73, 164),
    "blanco": (255, 255, 255), "gris claro": (195, 195, 195), "marron": (185, 122, 87),
    "rosa": (255, 174, 201), "dorado": (255, 201, 14), "crema": (239, 228, 176),
    "lima": (181, 230, 29), "celeste": (153, 217, 234), "azul grisaceo": (112, 146, 190),
    "lavanda": (200, 191, 231),
}
COLORS = list(PALETTE)
_ALIASES = {"azul": "indigo", "morado": "violeta", "purpura": "violeta", "cafe": "marron", "beige": "crema",
            "verde claro": "lima", "azul claro": "celeste", "rosado": "rosa", "rojo oscuro": "bordo",
            "gris oscuro": "gris", "ninguno": None, "none": None, "null": None, "": None}
MAX_SHAPES = 60
MAX_POINTS = 80
PEN = 5          # stroke width in canvas pixels
_MARGIN = 4
_MAX_FILLS = 12  # bucket clicks for one shape

_FORMAT = (
    '{"formas": [{"forma": "poligono|rectangulo|elipse|linea|curva", "puntos": [[x, y], ...], '
    '"color": "negro", "relleno": "rojo"}]}')


class DrawingError(RuntimeError):
    """The model gave no usable drawing."""


def _color(value, default):
    import unicodedata
    text = "".join(c for c in unicodedata.normalize("NFKD", str(value or "").strip().lower())
                   if not unicodedata.combining(c))
    if text in PALETTE:
        return text
    return _ALIASES.get(text, default)


def plan_prompt(subject: str, width: int, height: int, previous: str = "", problem: str = "") -> str:
    tall = round(1000 * height / width)
    lines = [
        "Sos ERIS y vas a dibujar en Paint con el mouse. Diseñá el dibujo con formas simples.",
        f"Pedido del dueño: «{subject}».",
        f"El lienzo va de x=0 a 1000 (izquierda a derecha) y de y=0 a {tall} (arriba a abajo).",
        "Se dibuja en el orden de la lista: primero lo de atrás (cielo, pasto), después lo de adelante, "
        "y al final los detalles.",
        "Formas: poligono (3 o más puntos), rectangulo (2 esquinas opuestas), elipse (centro y [radio x, radio y]), "
        "linea (2 o más puntos, abierta), curva (3 o más puntos por los que pasa, abierta).",
        f"Colores posibles, para color (el trazo) y relleno (null si no lleva): {', '.join(COLORS)}.",
        "Que se reconozca de un vistazo, que el sujeto ocupe buena parte del lienzo, con proporciones reales "
        "y las partes que lo identifican bien unidas. Entre 8 y 40 formas. Sin texto.",
        "Antes de responder revisá las coordenadas: cada parte toca o está dentro de la que la sostiene, nada flota, "
        "y lo que queda detrás va antes en la lista (una chimenea se dibuja antes que el techo, dentro de su ancho, "
        "y el techo le tapa la base). Una casa lleva puerta y ventanas con vidrio de otro color; el fondo no se ve a "
        "través de nada sólido: cada parte lleva su relleno.",
        f"Respondé solo JSON con este formato: {_FORMAT}",
    ]
    if problem:
        lines.append(f"Tu dibujo anterior fue: {previous}\nLo que está mal: {problem}. Corregí eso y mantené lo que está bien.")
    return "\n".join(lines)


def parse_plan(text: str) -> list[dict]:
    """The valid shapes of the model's answer; DrawingError when there are none."""
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    try:
        raw = json.loads(match.group(0))["formas"]
    except (AttributeError, ValueError, KeyError, TypeError) as e:
        raise DrawingError("el modelo no devolvió un dibujo legible") from e
    shapes = []
    for item in raw if isinstance(raw, list) else []:
        shape = _shape(item)
        if shape:
            shapes.append(shape)
    if not shapes:
        raise DrawingError("el dibujo no trae ninguna forma válida")
    return shapes[:MAX_SHAPES]


def _shape(item) -> dict | None:
    if not isinstance(item, dict):
        return None
    kind = str(item.get("forma") or "").strip().lower()
    try:
        pts = [(float(p[0]), float(p[1])) for p in item.get("puntos") or []][:MAX_POINTS]
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    need = {"poligono": 3, "rectangulo": 2, "elipse": 2, "linea": 2, "curva": 3}.get(kind)
    if need is None or len(pts) < need or not all(math.isfinite(v) for p in pts for v in p):
        return None
    closed = kind in ("poligono", "rectangulo", "elipse")
    return {"forma": kind, "puntos": pts, "color": _color(item.get("color"), "negro") or "negro",
            "relleno": _color(item.get("relleno"), None) if closed else None}


def outline(shape: dict) -> tuple[list[tuple[float, float]], bool]:
    """(points, closed) of a shape's stroke, in plan coordinates."""
    kind, pts = shape["forma"], shape["puntos"]
    if kind == "rectangulo":
        (x1, y1), (x2, y2) = pts[0], pts[1]
        return [(x1, y1), (x2, y1), (x2, y2), (x1, y2)], True
    if kind == "elipse":
        (cx, cy), (rx, ry) = pts[0], pts[1]
        n = 40
        return [(cx + abs(rx) * math.cos(2 * math.pi * i / n), cy + abs(ry) * math.sin(2 * math.pi * i / n))
                for i in range(n)], True
    if kind == "curva":
        return _smooth(pts), False
    return list(pts), kind == "poligono"


def _smooth(pts: list) -> list:
    """Catmull-Rom curve through every point."""
    out = []
    ext = [pts[0]] + list(pts) + [pts[-1]]
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1:i + 3]
        for step in range(8):
            t = step / 8
            out.append(tuple(0.5 * (2 * p1[k] + (p2[k] - p0[k]) * t
                                    + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t * t
                                    + (3 * p1[k] - p0[k] - 3 * p2[k] + p3[k]) * t ** 3) for k in (0, 1)))
    return out + [tuple(pts[-1])]


def compile_ops(shapes: list[dict], width: int, height: int) -> tuple[list[tuple], np.ndarray]:
    """(ops, picture): ``("stroke", color, points)`` and ``("fill", color, (x, y))`` in canvas
    pixels, and the RGB picture they leave. What a later filled shape covers is not drawn
    (no trunk through the crown). A bucket click that would spill out of its area on the
    virtual canvas is never emitted."""
    import cv2
    img = np.full((height, width, 3), 255, np.uint8)
    scale = width / 1000
    layers = []
    for shape in shapes:
        pts, closed = outline(shape)
        px = [(min(max(round(x * scale), _MARGIN), width - 1 - _MARGIN),
               min(max(round(y * scale), _MARGIN), height - 1 - _MARGIN)) for x, y in pts]
        path = px + px[:2] if closed else px  # past the first corner, so no gap is left
        line, inside = np.zeros((2, height, width), np.uint8)
        cv2.polylines(line, [np.array(path, np.int32)], False, 1, PEN)
        if shape["relleno"]:
            cv2.fillPoly(inside, [np.array(px, np.int32)], 1)
            inside[line == 1] = 0
        layers.append([shape, path, line, inside])
    covered = np.zeros((height, width), bool)  # by the filled shapes in front
    for layer in reversed(layers):
        shape, path, line, inside = layer
        layer[1:] = [_visible(path, covered), (line == 1) & ~covered, (inside == 1) & ~covered]
        covered |= inside == 1
        covered |= (line == 1) & bool(shape["relleno"])
    # White lines hold no paint on a white canvas: those shapes go last, over the rest.
    ops: list[tuple] = []
    late = [n for n, layer in enumerate(layers) if layer[0]["color"] == "blanco"]
    for n, (shape, runs, _line, _inside) in enumerate(layers):
        if n not in late:
            ops += _strokes(img, runs, shape["color"])
    for n, (shape, _runs, _line, inside) in enumerate(layers):
        if n not in late and shape["relleno"]:
            free = np.zeros((height, width), bool)
            for m in late:
                free |= layers[m][2] | layers[m][3]
            ops += _fills(img, inside & ~_over(layers, n), shape["relleno"], free)
    for n in late:
        shape, runs, _line, inside = layers[n]
        ops += _strokes(img, runs, shape["color"])
        if shape["relleno"]:
            ops += _fills(img, inside & ~_over(layers, n), shape["relleno"])
    return ops, img


def _over(layers: list, n: int) -> np.ndarray:
    """Where the lines of the shapes in front of layer ``n`` are."""
    over = np.zeros(layers[n][2].shape, bool)
    for layer in layers[n + 1:]:
        over |= layer[2]
    return over


def _visible(path: list, covered: np.ndarray) -> list[list]:
    """The pieces of ``path`` that no shape in front covers."""
    dense, corner = [path[0]], [True]
    for (x1, y1), (x2, y2) in zip(path, path[1:], strict=False):
        n = max(abs(x2 - x1), abs(y2 - y1), 1)
        dense += [(round(x1 + (x2 - x1) * k / n), round(y1 + (y2 - y1) * k / n)) for k in range(1, n + 1)]
        corner += [False] * (n - 1) + [True]
    seen = [not covered[y, x] for x, y in dense]
    if all(seen):
        return [path]
    runs, k = [], 0
    while k < len(dense):
        if not seen[k]:
            k += 1
            continue
        end = k
        while end + 1 < len(dense) and seen[end + 1]:
            end += 1
        # one step into the cover on each side, so the line reaches the edge in front
        a, z = max(k - 1, 0), min(end + 1, len(dense) - 1)
        run = [dense[m] for m in range(a, z + 1) if corner[m] or m in (a, z)]
        if len(run) > 1:
            runs.append(run)
        k = end + 1
    return runs


def _strokes(img: np.ndarray, runs: list, color: str) -> list[tuple]:
    import cv2
    for run in runs:
        cv2.polylines(img, [np.array(run, np.int32)], False, PALETTE[color], PEN)
    return [("stroke", color, run) for run in runs]


def _fills(img: np.ndarray, area: np.ndarray, color: str, free: np.ndarray | None = None) -> list[tuple]:
    """Bucket clicks that turn ``area`` into ``color`` (``img`` is updated). Paint may also
    land on ``free``: what is painted over it later."""
    import cv2
    rgb = PALETTE[color]
    area = area.copy()
    ops = []
    for _ in range(_MAX_FILLS):
        spot = _roomiest(img, area & np.any(img != rgb, axis=2))
        if spot is None:
            break
        trial = img.copy()
        cv2.floodFill(trial, None, spot, rgb)
        changed = np.any(trial != img, axis=2)
        spilled = changed & ~area
        if free is not None:
            spilled &= ~free
        if np.count_nonzero(spilled) > 0.02 * max(1, np.count_nonzero(changed)):
            area[changed] = False  # it would spill: leave this part alone
            continue
        img[:] = trial
        ops.append(("fill", color, spot))
    return ops


def repairs(real: np.ndarray, planned: np.ndarray, ops: list[tuple], close: int = 70) -> list[tuple]:
    """The ops to repeat because the program lost them: lines that are not there, then
    areas with another colour. Judged on the real canvas, never spilling."""
    import cv2
    now = real.copy()
    wrong = np.abs(now.astype(np.int16) - planned.astype(np.int16)).sum(axis=2) >= close
    todo = []
    for kind, color, data in ops:
        if kind != "stroke":
            continue
        line = np.zeros(wrong.shape, np.uint8)
        cv2.polylines(line, [np.array(data, np.int32)], False, 1, PEN)
        mine = (line == 1) & np.all(planned == PALETTE[color], axis=2)
        if mine.any() and wrong[mine].mean() > 0.3 and wrong[mine].sum() > 4 * PEN:
            todo += _strokes(now, [data], color)
    wrong = np.abs(now.astype(np.int16) - planned.astype(np.int16)).sum(axis=2) >= close
    for color, rgb in PALETTE.items():
        area = np.all(planned == rgb, axis=2)
        if np.count_nonzero(area & wrong) > 60:
            todo += _fills(now, area, color)
    return todo


def _roomiest(img: np.ndarray, todo: np.ndarray):
    """The point farthest from any edge among the one-colour areas still to paint."""
    import cv2
    best, spot = 2.5, None  # narrower than this, a click could miss the area
    if not todo.any():
        return None
    for rgb in np.unique(img[todo].reshape(-1, 3), axis=0):
        area = (todo & np.all(img == rgb, axis=2)).astype(np.uint8)
        dist = cv2.distanceTransform(cv2.copyMakeBorder(area, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0),
                                     cv2.DIST_L2, 3)
        _, far, _, where = cv2.minMaxLoc(dist)
        if far > best:
            best, spot = far, (where[0] - 1, where[1] - 1)
    return spot


def similarity(real: np.ndarray, planned: np.ndarray, reach: int = 3, close: int = 70) -> float:
    """0-1: how much of the planned picture is on the real canvas, paint where there must be
    paint and white where there must be white (whichever is worse)."""
    if real.shape != planned.shape:
        import cv2
        real = cv2.resize(real, (planned.shape[1], planned.shape[0]), interpolation=cv2.INTER_NEAREST)
    painted = np.any(planned < 250, axis=2)
    if not painted.any():
        return 0.0
    goal = planned.astype(np.int16)
    near = np.zeros(painted.shape, bool)
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            moved = np.roll(real, (dy, dx), axis=(0, 1)).astype(np.int16)
            near |= np.abs(moved - goal).sum(axis=2) < close
    blank = ~painted
    clean = float(near[blank].mean()) if blank.any() else 1.0
    return min(float(near[painted].mean()), clean)


def png(img: np.ndarray) -> bytes:
    import io

    from PIL import Image
    out = io.BytesIO()
    Image.fromarray(img).save(out, "PNG")
    return out.getvalue()
