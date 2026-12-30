"""'Marcame el botón de inicio': she finds a thing on the screen and draws a ring around it."""
import json
import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from core import screen_grounding as sg  # noqa: E402
from core import screen_mark as sm  # noqa: E402


# ── finding it ──

def test_locate_turns_the_answer_into_screen_pixels(monkeypatch):
    seen = {}

    def ask(parts):
        seen["prompt"] = parts[0]["text"]
        return json.dumps({"found": True, "point": [950, 20], "box": [930, 0, 970, 40],
                           "label": "Inicio"}), None
    monkeypatch.setattr(sg, "_ask", ask)
    hit = sg.locate("el botón de inicio", b"png", 1920, 1080)
    assert hit == {"found": True, "point": (38, 1026), "box": (0, 1004, 77, 1048),
                   "label": "Inicio"}
    assert "el botón de inicio" in seen["prompt"]


def test_locate_says_when_it_is_not_on_the_screen(monkeypatch):
    monkeypatch.setattr(sg, "_ask", lambda parts: ('{"found": false, "why": "no hay ningún Excel"}', None))
    hit = sg.locate("la ventana de Excel", b"png", 1920, 1080)
    assert hit["found"] is False and "Excel" in hit["why"]


def test_locate_without_a_box_still_gives_the_point(monkeypatch):
    monkeypatch.setattr(sg, "_ask", lambda parts: ('{"found": true, "point": [500, 500]}', None))
    hit = sg.locate("el centro", b"png", 1000, 1000)
    assert hit["point"] == (500, 500) and hit["box"] is None


def test_a_broken_answer_is_an_error_never_a_guess(monkeypatch):
    monkeypatch.setattr(sg, "_ask", lambda parts: ('{"found": true, "point": "arriba"}', None))
    with pytest.raises(sg.GroundingError):
        sg.locate("algo", b"png", 1000, 1000)


def test_the_local_model_box_order_is_swapped_back():
    # Qwen3-VL answers [x1, y1, x2, y2]; Gemini's order is [ymin, xmin, ymax, xmax]
    out = json.loads(sg._yx_answer('{"found": true, "point": [20, 950], "box": [0, 930, 40, 970]}'))
    assert out["point"] == [950, 20] and out["box"] == [930, 0, 970, 40]
    text = sg._xy_parts([{"text": "box [ymin, xmin, ymax, xmax] point [y, x]"}])[0]["text"]
    assert "[xmin, ymin, xmax, ymax]" in text and "[x, y]" in text


# ── the tool ──

@pytest.fixture
def fakes(monkeypatch):
    shown = []
    monkeypatch.setattr(sg, "refine_point", lambda target, png, w, h, point: point)
    monkeypatch.setattr(sm, "_screenshot", lambda: (b"png", 1920, 1080))
    monkeypatch.setattr(sm, "_show", lambda marks, size, seconds: shown.append((marks, size, seconds)) or True)
    monkeypatch.setattr(sm, "_clear", lambda: shown.append("clear") or True)
    return shown


def test_mark_draws_a_ring_around_what_it_found(fakes, monkeypatch):
    monkeypatch.setattr(sg, "locate", lambda target, png, w, h: {
        "found": True, "point": (38, 1026), "box": (0, 1004, 77, 1048), "label": "Inicio"})
    out = sm.screen_mark({"target": "el botón de inicio"})
    [(marks, size, seconds)] = fakes
    assert size == (1920, 1080) and seconds == sm.DEFAULT_SECONDS
    assert marks[0]["box"] == (0, 1004, 77, 1048) and marks[0]["label"] == "Inicio"
    assert "Inicio" in out or "inicio" in out


def test_a_second_zoomed_look_moves_the_ring_onto_it(fakes, monkeypatch):
    monkeypatch.setattr(sg, "locate", lambda *a: {
        "found": True, "point": (680, 1050), "box": (670, 1040, 690, 1060), "label": "Inicio"})
    monkeypatch.setattr(sg, "refine_point", lambda target, png, w, h, point: (660, 1052))
    sm.screen_mark({"target": "el botón de inicio"})
    mark = fakes[0][0][0]
    assert mark["point"] == (660, 1052)
    assert mark["box"] == (650, 1042, 670, 1062)  # same size, moved with the point


def test_a_failed_second_look_keeps_the_first_answer(fakes, monkeypatch):
    monkeypatch.setattr(sg, "locate", lambda *a: {
        "found": True, "point": (680, 1050), "box": None, "label": ""})

    def boom(*a):
        raise sg.GroundingError("sin respuesta")
    monkeypatch.setattr(sg, "refine_point", boom)
    sm.screen_mark({"target": "x"})
    assert fakes[0][0][0]["point"] == (680, 1050)


def test_nothing_is_drawn_when_it_is_not_there(fakes, monkeypatch):
    monkeypatch.setattr(sg, "locate", lambda *a: {"found": False, "why": "no veo Excel"})
    out = sm.screen_mark({"target": "Excel"})
    assert fakes == []
    assert "No encontré" in out and "no veo Excel" in out


def test_a_vision_failure_is_reported_not_drawn(fakes, monkeypatch):
    def boom(*a):
        raise sg.GroundingError("ningún modelo de visión respondió")
    monkeypatch.setattr(sg, "locate", boom)
    out = sm.screen_mark({"target": "Inicio"})
    assert fakes == [] and "No pude mirar" in out


def test_the_time_on_screen_is_clamped(fakes, monkeypatch):
    monkeypatch.setattr(sg, "locate", lambda *a: {"found": True, "point": (5, 5), "box": None, "label": ""})
    sm.screen_mark({"target": "x", "seconds": 9999})
    assert fakes[0][2] == sm.MAX_SECONDS


def test_clear_and_missing_target(fakes):
    assert "Borré" in sm.screen_mark({"action": "clear"})
    assert fakes == ["clear"]
    assert "Decime qué" in sm.screen_mark({"target": ""})


def test_without_the_window_she_says_she_cannot_draw(monkeypatch):
    monkeypatch.setattr(sm, "_screenshot", lambda: (b"png", 100, 100))
    monkeypatch.setattr(sg, "locate", lambda *a: {"found": True, "point": (5, 5), "box": None, "label": ""})
    monkeypatch.setattr(sm, "_show", lambda *a: False)
    assert "no puedo dibujar" in sm.screen_mark({"target": "x"}).lower()


def test_the_tool_is_registered_declared_and_offered():
    from core import gemini_text_chat
    from core.tool_declarations import TOOL_DECLARATIONS
    from core.tool_registry import get_all_tool_names
    assert "screen_mark" in get_all_tool_names()
    decl = next(d for d in TOOL_DECLARATIONS if d["name"] == "screen_mark")
    assert "marcame" in decl["description"].lower()
    assert "screen_mark" in gemini_text_chat._CORE_TOOLS


# ── the overlay window ──

@pytest.fixture(scope="module")
def app():
    from PyQt6.QtWidgets import QApplication
    import ui  # noqa: F401  (imports QtWebEngine, which must precede QApplication)
    return QApplication.instance() or QApplication([])


def test_the_overlay_draws_the_ring_in_screen_coordinates(app):
    from gui.widgets import screen_marks
    overlay = screen_marks.ScreenMarks()
    overlay.setGeometry(0, 0, 960, 540)  # a 1920x1080 screenshot at 2x scale
    overlay.set_marks([{"box": (100, 100, 300, 200), "point": (200, 150), "label": "Inicio"}],
                      (1920, 1080), seconds=5)
    image = overlay.grab().toImage()
    ring = image.pixelColor(50 - 8, 50 + 25)  # left edge of the scaled box, padded
    inside = image.pixelColor(100, 75)
    assert ring.alpha() > 100
    assert inside.alpha() < 40  # the thing itself stays visible
    overlay.clear_marks()
    assert overlay.grab().toImage().pixelColor(42, 75).alpha() < 40
    overlay.close()


def test_marks_from_another_thread_reach_the_window(app):
    from gui.widgets import screen_marks
    screen_marks.install()
    done = []
    thread = threading.Thread(target=lambda: done.append(
        screen_marks.show_marks([{"box": None, "point": (10, 10), "label": ""}], (100, 100), 3)))
    thread.start()
    thread.join()
    app.processEvents()
    assert done == [True]
    assert screen_marks._overlay is not None and screen_marks._overlay.marks
    screen_marks.clear()
    app.processEvents()
    assert screen_marks._overlay.marks == []
