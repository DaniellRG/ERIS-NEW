"""The bubble over the game: it takes neither clicks nor focus and goes away by itself."""
import threading

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

import ui  # noqa: F401  (Qt setup used by the other GUI tests)
from gui.widgets import game_bubble as gb


@pytest.fixture
def bubble():
    app = QApplication.instance() or QApplication([])
    gb.install()
    gb._bubble.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    yield app, gb._bubble
    gb._bubble.hide()


def _settle(app, until):
    for _ in range(50):
        app.processEvents()
        if until():
            return True
        QTest.qWait(20)
    return False


def test_a_line_from_another_thread_shows_and_goes_away(bubble):
    app, window = bubble
    done = []
    worker = threading.Thread(target=lambda: done.append(gb.show("¡Qué salto!", 0.3)))
    worker.start()
    worker.join()
    assert done == [True]
    assert _settle(app, window.isVisible) and window.label.text() == "¡Qué salto!"
    assert _settle(app, lambda: not window.isVisible())


def test_the_game_keeps_the_mouse_and_the_keyboard(bubble):
    _, window = bubble
    flags = window.windowFlags()
    for flag in (Qt.WindowType.WindowTransparentForInput, Qt.WindowType.WindowDoesNotAcceptFocus,
                 Qt.WindowType.WindowStaysOnTopHint):
        assert flags & flag
    assert window.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def test_a_long_line_stays_inside_the_screen(bubble):
    app, window = bubble
    gb.show("Una frase bastante larga sobre lo que acaba de pasar en la partida, " * 2, 5)
    assert _settle(app, window.isVisible)
    screen = QApplication.primaryScreen().geometry()
    assert screen.contains(window.geometry()) and window.label.wordWrap()
    assert window.label.textFormat() == Qt.TextFormat.PlainText


def test_a_short_line_takes_one_line(bubble):
    app, window = bubble
    window.say("¡Uy, casi!", 5)
    short = window.height()
    window.say("¡Ese guardia te vio desde la otra punta del mapa, corré!", 5)
    assert short < window.height()


def test_a_short_line_after_a_long_one_shrinks_the_bubble(bubble):
    _, window = bubble
    window.say("Una frase bastante larga sobre lo que acaba de pasar en la partida, " * 2, 5)
    tall = window.height()
    window.say("¡Uy, casi!", 5)
    assert window.height() == window.label.height() < tall


def test_without_the_window_nothing_breaks(monkeypatch):
    monkeypatch.setattr(gb, "_bridge", None)
    assert gb.show("hola") is False
