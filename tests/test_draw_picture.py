"""draw_picture: a fake Paint that behaves like the real one (it swallows the first canvas
click after a toolbar click) ends up with the drawing, or she says it is not there."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import actions.draw_picture as dp
from core import drawing as dr
from core import paint_app as pa

HOUSE = {"formas": [
    {"forma": "rectangulo", "puntos": [[300, 250], [700, 500]], "color": "negro", "relleno": "crema"},
    {"forma": "poligono", "puntos": [[270, 250], [730, 250], [500, 80]], "color": "negro", "relleno": "rojo"},
    {"forma": "linea", "puntos": [[50, 540], [950, 540]], "color": "verde"}]}
AREA = (100, 300, 1104, 864)  # the canvas control on the screen


class FakePaint:
    """Pencil, bucket, palette and canvas, driven by screen clicks and strokes."""

    def __init__(self, dead=False):
        self.dead = dead  # a canvas that ignores the mouse
        self.canvas = np.full((AREA[3] - AREA[1], AREA[2] - AREA[0], 3), 255, np.uint8)
        self.tool, self.color, self.swallow = "brush", "negro", False
        self.pencil, self.bucket = (246, 72, 278, 104), (286, 72, 318, 104)
        self.swatches = [(800 + 24 * (i % 10), 124 + 24 * (i // 10), 824 + 24 * (i % 10), 148 + 24 * (i // 10))
                         for i in range(20)]
        self.interruptions = 0

    def elements(self, hwnd):
        rows = [("Button", "CropButton", (90, 72, 120, 104)), ("Button", "PencilTool", self.pencil),
                ("Button", "", self.bucket), ("Button", "", (330, 72, 360, 104))]
        rows += [("ListItem", "", (500 + 22 * i, 125, 522 + 22 * i, 147)) for i in range(7)]  # shapes
        rows += [("ListItem", "", r) for r in self.swatches]
        rows += [("Group", "image", AREA), ("Pane", "scrollViewer", (0, 280, 1900, 900)),
                 ("Slider", "ZoomSliderControl", (1600, 900, 1700, 920))]
        return [{"type": t, "id": i, "rect": r, "el": None} for t, i, r in rows]

    def click(self, x, y, **kw):
        if self.interruptions:
            self.interruptions -= 1
            raise dp.pc.OwnerMoved()
        for name, rect in (("pencil", self.pencil), ("bucket", self.bucket)):
            if rect[0] <= x < rect[2] and rect[1] <= y < rect[3]:
                self.tool, self.swallow = name, True
        for i, rect in enumerate(self.swatches):
            if rect[0] <= x < rect[2] and rect[1] <= y < rect[3]:
                self.color, self.swallow = dr.COLORS[i], True
        if y >= AREA[1]:
            if self.swallow or self.dead:
                self.swallow = False
            elif self.tool == "bucket":
                cv2.floodFill(self.canvas, None, (round(x) - AREA[0], round(y) - AREA[1]), dr.PALETTE[self.color])

    def stroke(self, points, **kw):
        if self.swallow or self.dead:
            self.swallow = False
            return
        pts = np.array([(round(x) - AREA[0], round(y) - AREA[1]) for x, y in points], np.int32)
        cv2.polylines(self.canvas, [pts], False, dr.PALETTE[self.color], dr.PEN)

    def press(self, keys, **kw):
        if keys == "delete":
            self.canvas[:] = 255

    def grab(self, rect):
        left, top, right, bottom = rect
        return self.canvas[top - AREA[1]:bottom - AREA[1], left - AREA[0]:right - AREA[0]].copy()


@pytest.fixture
def paint(monkeypatch):
    def build(answers=None, verdicts=None, dead=False):
        fake = FakePaint(dead)
        fake.prompts, fake.judged, fake.waits = [], [], 0
        opened = [{1}, {1, 2}]
        monkeypatch.setattr(pa, "_windows", lambda: opened.pop(0) if len(opened) > 1 else opened[0])
        monkeypatch.setattr(pa, "_launch", lambda: None)
        monkeypatch.setattr(pa, "_show", lambda hwnd: True)
        monkeypatch.setattr(pa, "_in_front", lambda hwnd: True)
        monkeypatch.setattr(pa, "_elements", fake.elements)
        monkeypatch.setattr(pa, "_sleep", lambda s: None)
        monkeypatch.setattr(pa, "_grab", fake.grab)
        monkeypatch.setattr(pa.pc, "_monitor", lambda: (0, 0, 1920, 1080))
        for name in ("click", "stroke", "press"):
            monkeypatch.setattr(pa.pc, name, getattr(fake, name))

        def wait(*a, **k):
            fake.waits += 1
        monkeypatch.setattr(pa.pc, "wait_until_free", wait)
        monkeypatch.setattr(dp, "_on_windows", lambda: True)
        replies = list(answers or [json.dumps(HOUSE)])

        def ask(prompt):
            fake.prompts.append(prompt)
            return replies.pop(0) if len(replies) > 1 else replies[0]
        looks = list(verdicts or [(True, "")])

        def judge(subject, png):
            fake.judged.append(subject)
            return looks.pop(0) if len(looks) > 1 else looks[0]
        monkeypatch.setattr(dp, "_ask", ask)
        monkeypatch.setattr(dp, "_judge", judge)
        return fake
    return build


def test_the_house_is_really_on_the_canvas(paint):
    fake = paint()
    out = dp.draw_picture({"subject": "una casa"})
    assert out.startswith("Hecho y comprobado en la pantalla") and "una casa" in out
    assert tuple(fake.canvas[180, 500]) == dr.PALETTE["rojo"]
    assert tuple(fake.canvas[380, 380]) == dr.PALETTE["crema"]


def test_nothing_on_the_canvas_is_never_reported_as_done(paint):
    paint(dead=True)
    out = dp.draw_picture({"subject": "una casa"})
    assert out.startswith("Error: no terminé el dibujo") and "0%" in out


def test_the_owner_using_the_mouse_only_pauses_the_drawing(paint):
    fake = paint()
    fake.interruptions = 3
    assert dp.draw_picture({"subject": "una casa"}).startswith("Hecho y comprobado")
    assert fake.waits == 3


def test_a_design_that_does_not_look_right_is_fixed_before_drawing(paint):
    fake = paint(verdicts=[(False, "no tiene puerta"), (True, "")])
    assert dp.draw_picture({"subject": "una casa"}).startswith("Hecho")
    assert len(fake.prompts) == 2 and "no tiene puerta" in fake.prompts[1]


def test_an_unreadable_design_is_asked_again(paint):
    fake = paint(answers=["no puedo", json.dumps(HOUSE)])
    assert dp.draw_picture({"subject": "una casa"}).startswith("Hecho")
    assert len(fake.prompts) == 2


def test_no_design_at_all_is_an_error(paint):
    paint(answers=["no puedo"])
    assert dp.draw_picture({"subject": "una casa"}).startswith("Error: no terminé el dibujo")


def test_a_doubt_is_told(paint):
    paint(verdicts=[(False, "parece un galpón")])
    out = dp.draw_picture({"subject": "una casa"})
    assert out.startswith("Hecho") and "parece un galpón" in out


def test_details_are_part_of_the_request(paint):
    fake = paint()
    dp.draw_picture({"subject": "una casa", "details": "con jardín"})
    assert "una casa: con jardín" in fake.prompts[0]


def test_a_subject_is_needed():
    assert dp.draw_picture({}).startswith("Error")


def test_not_on_windows(monkeypatch):
    monkeypatch.setattr(dp, "_on_windows", lambda: False)
    assert "Windows" in dp.draw_picture({"subject": "x"})


def test_a_paint_that_never_opens_is_an_error(paint, monkeypatch):
    paint()
    monkeypatch.setattr(pa, "_windows", lambda: {1})
    monkeypatch.setattr(pa, "_OPEN_SECONDS", 0.05)
    assert "no apareció su ventana" in dp.draw_picture({"subject": "x"})


def test_a_click_paint_lost_is_seen_and_repaired_before_saying_done(paint, monkeypatch):
    fake = paint()
    real, lost = fake.click, []

    def click(x, y, **kw):
        if fake.tool == "bucket" and fake.color == "crema" and y >= AREA[1] and len(lost) < 2:
            lost.append((x, y))  # Paint ate this one
            fake.swallow = False
            return
        real(x, y, **kw)
    monkeypatch.setattr(pa.pc, "click", click)
    out = dp.draw_picture({"subject": "una casa"})
    assert lost and out.startswith("Hecho")
    assert np.all(fake.canvas == dr.PALETTE["crema"], axis=2).sum() > 10_000


def test_after_he_uses_the_mouse_paint_is_brought_back_and_the_house_finished(paint, monkeypatch):
    fake, shown = paint(), []
    monkeypatch.setattr(pa, "_show", lambda hwnd: shown.append(hwnd) or True)
    real, n = fake.stroke, [0]

    def stroke(points, **kw):
        n[0] += 1
        if n[0] == 2:
            fake.tool = "brush"  # he touched things
            raise dp.pc.OwnerMoved()
        real(points, **kw)
    monkeypatch.setattr(pa.pc, "stroke", stroke)
    out = dp.draw_picture({"subject": "una casa"})
    assert out.startswith("Hecho") and fake.waits == 1 and len(shown) == 2


def test_paint_losing_the_front_because_he_is_busy_is_a_pause_not_a_failure(paint, monkeypatch):
    fake, answers = paint(), [True, True, False]
    monkeypatch.setattr(pa, "_in_front", lambda hwnd: answers.pop(0) if answers else True)
    monkeypatch.setattr(pa.pc, "owner_busy", lambda: True)
    assert dp.draw_picture({"subject": "una casa"}).startswith("Hecho") and fake.waits == 1


def test_a_paint_window_he_closed_is_said(paint, monkeypatch):
    fake = paint()
    fake.interruptions = 1

    def wait(*a, **k):
        monkeypatch.setattr(pa, "_windows", lambda: {1})
    monkeypatch.setattr(pa.pc, "wait_until_free", wait)
    out = dp.draw_picture({"subject": "una casa"})
    assert out.startswith("Error") and "cerr" in out
