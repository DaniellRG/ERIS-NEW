"""screen_grounding: one vision request per step, normalized [y, x] points turned into pixels."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import core.screen_grounding as sg  # noqa: E402


def png(w=1000, h=500):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "PNG")
    return buf.getvalue()


class Model:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.parts = []

    def __call__(self, parts):
        self.parts.append(parts)
        a = self.answers.pop(0)
        return (a if isinstance(a, str) else json.dumps(a)), None


@pytest.fixture
def model(monkeypatch):
    def install(*answers):
        m = Model(*answers)
        monkeypatch.setattr(sg, "_ask", m)
        return m
    return install


def test_normalized_point_becomes_pixels(model):
    m = model({"thought": "t", "action": "click", "point": [500, 250], "expect": "menu"})
    act = sg.next_action("abrir inicio", png(), 1000, 500, [])
    assert act["action"] == "click"
    assert act["point"] == (250, 250)  # x=250/1000*1000, y=500/1000*500
    assert act["expect"] == "menu"
    texts = [p["text"] for p in m.parts[0] if "text" in p]
    assert "abrir inicio" in " ".join(texts)
    assert any("inline_data" in p for p in m.parts[0])


def test_drag_has_two_points(model):
    model({"action": "drag", "point": [100, 100], "point2": [900, 900]})
    act = sg.next_action("g", png(), 1000, 500, [])
    assert act["point"] == (100, 50) and act["point2"] == (900, 450)


def test_history_and_lessons_reach_the_model(model):
    m = model({"action": "done"})
    sg.next_action("g", png(), 1000, 500, ["paso 1: click -> no se vio el menú"], lessons=["usa Win"])
    sent = " ".join(p["text"] for p in m.parts[0] if "text" in p)
    assert "no se vio el menú" in sent and "usa Win" in sent


@pytest.mark.parametrize("bad", [
    "not json at all",
    {"action": "teleport"},
    {"action": "click"},
    {"action": "click", "point": [5000, 10]},
    {"action": "click", "point": ["a", "b"]},
    {"action": "drag", "point": [1, 1]},
    {"action": "type"},
    {"action": "key"},
])
def test_malformed_output_is_an_error_never_a_guess(model, bad):
    model(bad)
    with pytest.raises(sg.GroundingError):
        sg.next_action("g", png(), 1000, 500, [])


def test_model_failure_is_an_error(monkeypatch):
    monkeypatch.setattr(sg, "_ask", lambda parts: (None, "ningún modelo respondió"))
    with pytest.raises(sg.GroundingError, match="ningún modelo"):
        sg.next_action("g", png(), 1000, 500, [])


def test_non_pointer_actions_need_no_point(model):
    model({"action": "type", "text": "hola"}, {"action": "key", "keys": "ctrl+s"}, {"action": "wait"})
    assert sg.next_action("g", png(), 10, 10, [])["text"] == "hola"
    assert sg.next_action("g", png(), 10, 10, [])["keys"] == "ctrl+s"
    assert sg.next_action("g", png(), 10, 10, [])["action"] == "wait"


def test_refine_maps_the_crop_point_back_to_the_screen(model):
    m = model({"point": [500, 500]})
    # Point (800, 400) on a 1000x500 screen; the zoomed crop is centred on it.
    x, y = sg.refine_point("botón", png(), 1000, 500, (800, 400))
    assert abs(x - 800) <= 2 and abs(y - 400) <= 2
    assert any("inline_data" in p for p in m.parts[0])


def test_refine_error_keeps_nothing_guessed(model):
    model("garbage")
    with pytest.raises(sg.GroundingError):
        sg.refine_point("botón", png(), 1000, 500, (800, 400))


def test_verify_reads_the_verdict(model):
    model({"ok": True, "why": "se ve el menú"}, {"ok": False, "why": "nada cambió"})
    assert sg.verify("menú abierto", png(), png()) == (True, "se ve el menú")
    assert sg.verify("menú abierto", png(), png()) == (False, "nada cambió")


def test_verify_malformed_is_an_error(model):
    model("¿?")
    with pytest.raises(sg.GroundingError):
        sg.verify("x", png(), png())


def test_the_model_is_taught_to_switch_strategy_when_a_path_fails(monkeypatch):
    seen = []
    def ask(parts):
        seen.append(parts[0]["text"])
        return {"thought": "", "action": "wait", "expect": ""}
    monkeypatch.setattr(sg, "_ask_json", ask)
    sg.next_action("abrir Notepad", b"png", 100, 100, [])
    text = seen[0]
    assert "inglés" in text and "Win+R" in text and "estrategia" in text


def test_expect_and_verify_are_about_the_immediate_effect_only(monkeypatch):
    prompts = []

    def ask(parts):
        prompts.append(parts[0]["text"])
        return {"action": "wait", "expect": "x"} if len(prompts) == 1 else {"ok": True, "why": ""}

    monkeypatch.setattr(sg, "_ask_json", ask)
    sg.next_action("g", b"png", 100, 100, [])
    sg.verify("x", b"a", b"b")
    assert "solo esta acción" in prompts[0]
    assert "inmediato" in prompts[1] and "objetivo general" in prompts[1]


# strokes and the final check (odd/tasks/eris-real-agent.md S4, S5) -----------

def test_a_stroke_has_every_point_in_pixels(model):
    model({"action": "stroke", "path": [[0, 0], [500, 500], [1000, 0]]})
    assert sg.next_action("g", png(), 1000, 500, [])["path"] == [(0, 0), (500, 250), (0, 499)]


@pytest.mark.parametrize("path", [None, [], [[1, 1]], "x", [[1, 1], [2000, 1]]])
def test_a_bad_stroke_is_never_drawn(model, path):
    model({"action": "stroke", "path": path})
    with pytest.raises(sg.GroundingError):
        sg.next_action("g", png(), 1000, 500, [])


def test_the_local_models_path_is_swapped_like_its_points():
    assert json.loads(sg._yx_answer('{"action": "stroke", "path": [[1, 2], [3, 4]]}'))["path"] == [[2, 1], [4, 3]]


@pytest.mark.parametrize("ok", [True, False, None])
def test_the_final_check_answers_yes_no_or_cannot_be_seen(model, ok):
    m = model({"ok": ok, "why": "w"})
    assert sg.achieved("dibujar una casa", png(), ["Paso 1"]) == (ok, "w")
    assert "dibujar una casa" in m.parts[0][0]["text"]


@pytest.mark.parametrize("answer", [{}, {"ok": "sí"}])
def test_an_unclear_final_check_is_an_error(model, answer):
    model(answer)
    with pytest.raises(sg.GroundingError):
        sg.achieved("g", png())
