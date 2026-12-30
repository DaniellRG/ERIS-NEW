"""The little player on the screen (gui/widgets/music_card.py, eris-pc-music S6)."""
import json
import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QBuffer, QIODevice, QPoint, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

import ui  # noqa: F401  (Qt setup used by the other GUI tests)
from core.now_playing import Track
from gui.widgets import music_card as mc

SONG = Track("Gasolina", "Daddy Yankee", "Firefox", True, 62, 192, "F", "music", ("play", "pause", "next"))


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def card(app, monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(mc, "PLACE", tmp_path / "music_card.json")
    monkeypatch.setattr(mc, "_tell", lambda name: asked.append(name))
    monkeypatch.setattr(mc, "_card", None)
    monkeypatch.setattr(mc, "_bridge", None)
    mc.install()
    mc._card.asked = asked
    yield mc._card
    mc._card.close()


def _picture(color="#aa2244", size=(320, 180)):
    image = QImage(*size, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    held = QBuffer()
    held.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(held, "PNG")
    return bytes(held.data())


def test_it_is_shown_from_the_thread_of_the_watch_without_taking_the_focus(app, card):
    worker = threading.Thread(target=lambda: mc.show(SONG, _picture()))
    worker.start()
    worker.join()
    app.processEvents()
    assert card.isVisible() and card.track == SONG
    flags = card.windowFlags()
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus and flags & Qt.WindowType.WindowStaysOnTopHint
    assert card.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    middle = card.grab().toImage().pixelColor(card.COVER.center().toPoint())
    assert middle.red() > 120 and middle.green() < 80  # its picture is there
    mc.hide()
    app.processEvents()
    assert not card.isVisible()


@pytest.mark.parametrize("bad", [b"", b"not a picture"])
def test_a_song_without_a_picture_is_shown_too(app, card, bad):
    assert mc.show(SONG, bad)
    app.processEvents()
    assert card.isVisible() and not card.grab().isNull()


@pytest.mark.parametrize("button, playing, asked", [
    ("play", True, ["pause"]), ("play", False, ["play"]), ("next", True, ["next"]), ("previous", True, [])])
def test_its_buttons_do_what_they_say_and_a_dead_one_nothing(app, card, button, playing, asked):
    mc.show(Track(**{**SONG.__dict__, "playing": playing}), b"")
    app.processEvents()
    QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=card.BUTTONS[button].center().toPoint())
    assert card.asked == asked


def test_the_cross_closes_it_at_once(app, card):
    mc.show(SONG, b"")
    app.processEvents()
    QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=card.CROSS.center().toPoint())
    assert card.asked == ["close"] and not card.isVisible()


def test_he_moves_it_and_it_stays_there(app, card):
    mc.show(SONG, b"")
    app.processEvents()
    start = card.pos()
    grip = QPoint(150, 20)
    QTest.mousePress(card, Qt.MouseButton.LeftButton, pos=grip)
    card._move_to(start + QPoint(60, -40))
    QTest.mouseRelease(card, Qt.MouseButton.LeftButton, pos=grip)
    assert card.pos() == start + QPoint(60, -40) and card.asked == []
    assert json.loads(mc.PLACE.read_text(encoding="utf-8")) == {"x": card.x(), "y": card.y()}
    assert mc.MusicCard().place() == card.pos()


@pytest.mark.parametrize("saved", ['{"x": 99999, "y": 5}', "broken", '{"x": "a"}'])
def test_a_place_that_is_no_longer_on_a_screen_is_not_used(app, card, saved):
    mc.PLACE.write_text(saved, encoding="utf-8")
    where = mc.MusicCard().place()
    assert app.primaryScreen().availableGeometry().contains(where)


def test_without_the_window_nothing_breaks(monkeypatch):
    monkeypatch.setattr(mc, "_bridge", None)
    monkeypatch.setattr(mc, "_card", None)
    assert mc.show(SONG, b"") is False and mc.hide() is False


def test_what_he_presses_reaches_the_watch(monkeypatch):
    from core import music_watch
    did = []
    monkeypatch.setattr(music_watch, "_watch", type("W", (), {"order": lambda self, name: did.append(name), "close": lambda self: did.append("closed")})())
    for name in ("next", "close"):
        mc._tell(name)
    for thread in threading.enumerate():
        if thread.name == "eris-music-card":
            thread.join(2)
    assert sorted(did) == ["closed", "next"]
