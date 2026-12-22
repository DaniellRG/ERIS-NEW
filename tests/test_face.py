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


def test_the_face_never_prints_its_expression_name(app):
    from face_design import FaceWidget
    face = FaceWidget("smiling", autostart=False)
    face.resize(300, 300)
    img = QImage(300, 300, QImage.Format.Format_ARGB32)
    img.fill(QColor("#000000"))
    face.render(img)
    grey = _pixels(img, lambda c: c.saturation() < 30 and 120 < c.value() < 225)
    assert grey == 0


def test_her_eyes_shine(app):
    img = _render("neutral")
    assert _pixels(img, lambda c: c.red() > 235 and c.green() > 235 and c.blue() > 235) > 0


def test_she_always_has_a_soft_blush(app):
    img = _render("neutral")
    assert _pixels(img, lambda c: c.red() > 90 and c.red() > c.blue() + 20 and c.red() > c.green() + 30) > 0


def test_the_face_is_centered(app):
    img = _render("neutral", 200)
    lit = [(x, y) for x in range(200) for y in range(200)
           if img.pixelColor(x, y).value() > 120]
    xs = [x for x, _ in lit]
    assert abs((min(xs) + max(xs)) / 2 - 100) <= 4
