"""ERIS's face lives inside the main window and looks cute (no debug text)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    import ui  # noqa: F401  (imports QtWebEngine, which must precede QApplication)
    return QApplication.instance() or QApplication([])


class _FakeOrb:
    """Stands in for the WebGL orb, which cannot start without a GPU."""

    def __new__(cls, *a, **k):
        from PyQt6.QtWidgets import QWidget

        class Orb(QWidget):
            _state = "IDLE"
            wheel_callback = None

            def set_state(self, state):
                self._state = state

            def __getattr__(self, name):
                return lambda *a, **k: None

        return Orb()


@pytest.fixture
def window(app, monkeypatch):
    from gui.widgets import main_window
    monkeypatch.setattr(main_window, "WebGLOrb", _FakeOrb)
    w = main_window.MainWindow()
    yield w
    w.hide()
    w.deleteLater()


def test_the_face_is_part_of_the_main_window(window):
    assert window._face.isWindow() is False
    assert window._face.parent() is not None


def test_choosing_the_face_shows_it_in_place_of_the_orb(window):
    window.show()
    window._apply_central_visual("face")
    assert window._face.isVisible() and not window._face.isWindow()
    assert not window._orb.isVisible()
    window._apply_central_visual("orb")
    assert window._orb.isVisible() and not window._face.isVisible()


def _render(expr, size=200):
    from face_design import FaceWidget
    face = FaceWidget(expr, autostart=False)
    face.resize(size, size)
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(QColor("#000000"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    face.render_to(p, QRectF(0, 0, size, size))
    p.end()
    return img


def _pixels(img, pred):
    return sum(1 for x in range(0, img.width(), 2) for y in range(0, img.height(), 2)
               if pred(img.pixelColor(x, y)))


def test_she_is_a_white_helmet_with_dark_eyes_a_mouth_and_pink_cheeks(app):
    img = _render("neutral", 400)
    assert _pixels(img, lambda c: c.value() > 225 and c.saturation() < 40) > 4000
    assert _pixels(img, lambda c: c.value() < 95 and c.blue() > c.red()) > 200
    assert _pixels(img, lambda c: c.red() > 225 and c.red() > c.green() + 50) > 60


def test_the_background_stays_free_around_her(app):
    img = _render("neutral", 400)
    assert all(img.pixelColor(x, y).value() == 0 for x, y in ((2, 2), (397, 2), (2, 397), (397, 397)))


def test_the_face_is_centered(app):
    img = _render("neutral", 400)
    lit = [x for x in range(400) for y in range(120, 300, 3) if img.pixelColor(x, y).value() > 120]
    assert abs((min(lit) + max(lit)) / 2 - 200) <= 8


def test_the_window_gives_her_its_states_and_a_fresh_feeling_stays(window, monkeypatch):
    window._apply_central_visual("face")
    face = window._face
    monkeypatch.setattr(face, "isVisible", lambda: True)
    window._apply_state("LISTENING")
    assert face.expr == "listening"
    window._apply_state("SPEAKING")
    assert face.expr == "talking"
    window.express_emotion("jajaja qué risa")
    assert face.expr == "happy" and face.life.reaction == "laugh"
    window._apply_state("SPEAKING")
    assert face.expr == "happy"                   # she goes on talking with that face


def test_a_sign_says_what_she_was_asked_to_say(app):
    from face_design import FaceWidget
    face = FaceWidget("neutral", autostart=False)
    face.show_expression("happy", "¡LO LOGRAMOS!")
    assert face.expr == "happy" and face.life.sign.text == "¡LO LOGRAMOS!"


def test_her_lips_follow_the_sound_that_is_heard(app, monkeypatch):
    from core import voice_meter
    from face_design import FaceWidget
    face = FaceWidget("neutral", autostart=False)
    monkeypatch.setattr(voice_meter, "level", lambda at=None: 0.8)
    for _ in range(20):
        face._last = 0.0
        face._tick()
    assert face.life.lips > 0.5
    monkeypatch.setattr(voice_meter, "level", lambda at=None: 0.0)
    for _ in range(40):
        face._last = 0.0
        face._tick()
    assert face.life.lips < 0.02


def test_a_tool_shows_its_sign_and_a_greeting_its_face(app):
    from core import face_cues
    from face_design import FaceWidget
    face_cues.take()
    face = FaceWidget("neutral", autostart=False)
    face_cues.tool_started("web_search")
    face._tick()
    assert face.life.sign.text == "BUSCANDO..."
    face_cues.heard("¡Hola Eris!")
    face._tick()
    assert face.expr == "smiling" and face.life.sign.text == "¡HOLA!"


# ── orb, face or body: "Así se ve Eris" ──

def _shown(window):
    return [name for name in ("_orb", "_face", "_body_view", "_sound_bars") if getattr(window, name).isVisible()]


def test_only_the_chosen_one_of_the_three_is_shown(window, monkeypatch):
    from core import eris_body
    monkeypatch.setattr(eris_body, "installed", lambda: True)
    window.show()
    for mode, name in (("body", "_body_view"), ("face", "_face"), ("bar", "_sound_bars"), ("orb", "_orb"), ("body", "_body_view")):
        window._apply_central_visual(mode)
        assert _shown(window) == [name] and window.visual_mode() == mode


def test_the_body_choice_shows_the_orb_on_a_pc_without_the_body(window, monkeypatch):
    from core import eris_body
    monkeypatch.setattr(eris_body, "installed", lambda: False)
    window.show()
    window._apply_central_visual("body")
    assert _shown(window) == ["_orb"]


def test_the_saved_choice_is_there_when_eris_opens(app, monkeypatch):
    from gui.widgets import main_window
    monkeypatch.setattr(main_window, "WebGLOrb", _FakeOrb)
    monkeypatch.setattr(main_window.MainWindow, "_central_visual_cfg",
                        lambda self, key="central_visual", default="orb": "face" if key == "central_visual" else default)
    w = main_window.MainWindow()
    try:
        assert _shown(w) == ["_face"]
    finally:
        w.hide()
        w.deleteLater()


@pytest.mark.parametrize("saved", ["orb", "face", "body"])
def test_settings_offers_every_look_and_keeps_the_saved_one(app, monkeypatch, saved):
    from core import eris_body
    from gui.widgets.settings import SettingsDialog, looks_offered
    monkeypatch.setattr(eris_body, "installed", lambda: True)
    monkeypatch.setattr(SettingsDialog, "_load_config", lambda self: {"central_visual": saved})
    assert sorted(looks_offered()) == ["bar", "body", "face", "orb"]
    dialog = SettingsDialog()
    assert sorted(dialog._central_visual.names()) == ["bar", "body", "face", "orb"] and dialog._central_visual.value() == saved
    monkeypatch.setattr(eris_body, "installed", lambda: False)
    assert "body" not in looks_offered()
    dialog.deleteLater()


def test_the_live_copy_keeps_her_proportions_on_the_floor():
    from gui.widgets.body_view import fit
    assert fit((400, 580), (0, 30, 1000, 580)) == (300, 30, 700, 610)
    left, top, right, bottom = fit((400, 580), (10, 0, 200, 900))
    assert (right - left, bottom - top) == (200, 290) and bottom == 900
