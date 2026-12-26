"""core.drawing: a plan of shapes becomes strokes and bucket clicks that leave the planned picture."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import drawing as dr

W, H = 1000, 600
HOUSE = [
    {"forma": "rectangulo", "puntos": [[300, 250], [700, 550]], "color": "negro", "relleno": "crema"},
    {"forma": "poligono", "puntos": [[270, 250], [730, 250], [500, 80]], "color": "negro", "relleno": "rojo"},
    {"forma": "rectangulo", "puntos": [[460, 400], [540, 550]], "color": "negro", "relleno": "marrón"},
    {"forma": "elipse", "puntos": [[900, 80], [50, 50]], "color": "naranja", "relleno": "amarillo"},
    {"forma": "linea", "puntos": [[50, 580], [950, 580]], "color": "verde"},
]


def _plan(shapes=HOUSE):
    return dr.parse_plan("```json\n" + json.dumps({"formas": shapes}) + "\n```")


def _at(img, x, y):
    return tuple(int(v) for v in img[y, x])


def test_the_house_ends_up_with_its_parts_and_colors():
    _, img = dr.compile_ops(_plan(), W, H)
    assert _at(img, 380, 350) == dr.PALETTE["crema"]
    assert _at(img, 500, 180) == dr.PALETTE["rojo"]
    assert _at(img, 500, 480) == dr.PALETTE["marron"]
    assert _at(img, 900, 80) == dr.PALETTE["amarillo"]
    assert _at(img, 100, 200) == (255, 255, 255)


def _paint(ops, real=None):
    """What Paint does with the ops."""
    import cv2
    real = np.full((H, W, 3), 255, np.uint8) if real is None else real
    for kind, color, data in ops:
        if kind == "stroke":
            cv2.polylines(real, [np.array(data, np.int32)], False, dr.PALETTE[color], dr.PEN)
        else:
            cv2.floodFill(real, None, data, dr.PALETTE[color])
    return real


SCENE = [
    {"forma": "rectangulo", "puntos": [[0, 0], [1000, 400]], "color": "celeste", "relleno": "celeste"},
    {"forma": "rectangulo", "puntos": [[0, 400], [1000, 600]], "color": "verde", "relleno": "verde"},
    {"forma": "elipse", "puntos": [[800, 100], [90, 40]], "color": "blanco", "relleno": "blanco"},
    {"forma": "rectangulo", "puntos": [[170, 300], [230, 500]], "color": "negro", "relleno": "marrón"},
    {"forma": "elipse", "puntos": [[160, 250], [80, 80]], "color": "negro", "relleno": "verde"},
    {"forma": "elipse", "puntos": [[240, 250], [80, 80]], "color": "negro", "relleno": "verde"},
    {"forma": "rectangulo", "puntos": [[400, 250], [700, 520]], "color": "negro", "relleno": "crema"},
    {"forma": "rectangulo", "puntos": [[520, 380], [580, 520]], "color": "negro", "relleno": "marrón"},
]


@pytest.mark.parametrize("shapes", [HOUSE, SCENE])
def test_ops_replayed_like_paint_leave_the_same_picture(shapes):
    ops, planned = dr.compile_ops(_plan(shapes), W, H)
    real = _paint(ops)
    assert np.array_equal(real, planned)
    assert dr.similarity(real, planned) == 1.0


def test_an_empty_canvas_is_not_the_drawing():
    _, planned = dr.compile_ops(_plan(), W, H)
    assert dr.similarity(np.full((H, W, 3), 255, np.uint8), planned) < 0.05


def test_paint_that_spilled_over_the_canvas_is_not_the_drawing():
    _, planned = dr.compile_ops(_plan(), W, H)
    spilled = planned.copy()
    spilled[np.all(spilled == 255, axis=2)] = dr.PALETTE["rojo"]
    assert dr.similarity(spilled, planned) < 0.2


def test_a_shape_over_several_colors_is_fully_painted():
    shapes = HOUSE + [{"forma": "elipse", "puntos": [[700, 400], [120, 120]], "color": "negro", "relleno": "verde"}]
    _, img = dr.compile_ops(_plan(shapes), W, H)
    assert _at(img, 640, 400) == _at(img, 780, 400) == dr.PALETTE["verde"]


def test_what_is_behind_does_not_show_through():
    _, img = dr.compile_ops(_plan(SCENE), W, H)
    assert _at(img, 550, 300) == dr.PALETTE["crema"] and _at(img, 450, 450) == dr.PALETTE["crema"]
    assert _at(img, 450, 400) == dr.PALETTE["crema"]          # the horizon behind the wall
    assert _at(img, 170, 315) == dr.PALETTE["verde"]          # the trunk's edge inside the crown
    assert _at(img, 800, 100) == (255, 255, 255)              # a white cloud on the sky
    assert _at(img, 600, 60) == dr.PALETTE["celeste"] and _at(img, 850, 560) == dr.PALETTE["verde"]


def test_clicks_paint_lost_are_found_and_repeated():
    ops, planned = dr.compile_ops(_plan(SCENE), W, H)
    fills = [i for i, op in enumerate(ops) if op[0] == "fill" and op[1] == "crema"]
    strokes = [i for i, op in enumerate(ops) if op[0] == "stroke" and op[1] == "negro"]
    real = _paint([op for i, op in enumerate(ops) if i not in (fills[0], strokes[-1])])
    assert not np.array_equal(real, planned)
    for _ in range(3):
        real = _paint(dr.repairs(real, planned, ops), real)
    assert dr.similarity(real, planned) > 0.99


def test_a_finished_drawing_needs_no_repairs():
    ops, planned = dr.compile_ops(_plan(SCENE), W, H)
    assert dr.repairs(planned.copy(), planned, ops) == []


def test_points_outside_stay_on_the_canvas():
    shapes = [{"forma": "rectangulo", "puntos": [[-50, 500], [1200, 900]], "color": "verde", "relleno": "verde"}]
    ops, _ = dr.compile_ops(_plan(shapes), W, H)
    assert all(0 <= x < W and 0 <= y < H for k, _, d in ops for x, y in (d if k == "stroke" else [d]))


@pytest.mark.parametrize("text", ["", "no puedo", '{"formas": []}', '{"formas": [{"forma": "gato"}]}', "[1]"])
def test_an_unusable_answer_is_an_error(text):
    with pytest.raises(dr.DrawingError):
        dr.parse_plan(text)


def test_the_prompt_has_the_request_and_what_was_wrong():
    p = dr.plan_prompt("una casa con jardín", W, H, previous="[]", problem="le falta el techo")
    assert "una casa con jardín" in p and "le falta el techo" in p and "y=0 a 600" in p
