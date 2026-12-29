"""Marking a part of the screen to copy its text (S22 of odd/tasks/eris-bar.md)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QBuffer, QByteArray, QPoint, QRect, Qt
from PyQt6.QtGui import QColor, QImage, QPixmap
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

import ui  # noqa: F401  (Qt setup used by the other GUI tests)
from core import screen_text
from gui.widgets import text_grab as tg

LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Reader:
    made: list = []
    says = "Hola a todos\nnos vemos"

    def __init__(self):
        self.pictures, self.closed = [], False
        Reader.made.append(self)

    def read(self, picture):
        self.pictures.append(picture)
        if isinstance(self.says, Exception):
            raise self.says
        return self.says

    def close(self):
        self.closed = True


@pytest.fixture
def grab(app, monkeypatch):
    """The screens, with a picture where each point has its own colour."""
    Reader.made = []
    monkeypatch.setattr(Reader, "says", Reader.says)
    front = []
    monkeypatch.setattr(screen_text, "available", lambda: True)
    monkeypatch.setattr(screen_text, "Reader", Reader)
    monkeypatch.setattr(tg, "_foreground", lambda: 77)
    monkeypatch.setattr(tg, "_restore_foreground", front.append)
    monkeypatch.setattr(tg, "_to_front", lambda window: None)
    monkeypatch.setattr(tg, "_esc_is_down", lambda: False)

    def picture(screen):
        area = screen.geometry()
        made = QImage(area.width() * 2, area.height() * 2, QImage.Format.Format_RGB32)  # a screen at 200 %
        made.fill(QColor("white"))
        for x in range(200, 240):
            for y in range(100, 120):
                made.setPixelColor(x, y, QColor("red"))
        found = QPixmap.fromImage(made)
        found.setDevicePixelRatio(2)
        return found
    monkeypatch.setattr(tg, "_picture", picture)
    app.clipboard().setText("lo de antes")
    yield front
    tg.cancel()
    assert wait_for(lambda: tg._now is None)  # what was being read has been told
    if tg._pill is not None:
        tg._pill.close()


def wait_for(what):
    for _ in range(400):
        QApplication.processEvents()
        if what():
            return True
        QTest.qWait(5)
    return False


def mark(veil, start, end):
    QTest.mousePress(veil, LEFT, pos=QPoint(*start))
    QTest.mouseMove(veil, QPoint(*end))
    QTest.mouseRelease(veil, LEFT, pos=QPoint(*end))


def test_what_is_marked_is_read_and_copied(app, grab):
    assert tg.start()
    veil = tg.veils()[0]
    assert veil.isVisible() and veil.geometry() == app.primaryScreen().geometry()
    mark(veil, (100, 50), (120, 60))
    assert not tg.veils() and grab == [77]  # his program is in front again before it is read
    assert wait_for(lambda: app.clipboard().text() == "Hola a todos\nnos vemos")
    seen = QImage()
    seen.loadFromData(Reader.made[0].pictures[0])
    assert (seen.width(), seen.height()) == (40, 20) and QColor(seen.pixel(20, 10)) == QColor("red")  # real points, not the dimmed veil
    assert tg._pill.words == "Copiado: Hola a todos…"


def test_it_can_be_marked_from_any_corner(app, grab):
    tg.start()
    mark(tg.veils()[0], (120, 60), (100, 50))
    assert wait_for(lambda: Reader.made[0].pictures)
    assert QImage.fromData(Reader.made[0].pictures[0]).size().width() == 40


@pytest.mark.parametrize("how", ["esc", "right", "polled"])
def test_it_can_be_left_without_copying(app, grab, monkeypatch, how):
    tg.start()
    veil = tg.veils()[0]
    if how == "esc":
        QTest.keyClick(veil, Qt.Key.Key_Escape)
    elif how == "right":
        QTest.mouseClick(veil, RIGHT, pos=QPoint(50, 50))
    else:  # another program has the keyboard
        monkeypatch.setattr(tg, "_esc_is_down", lambda: True)
        assert wait_for(lambda: not tg.veils())
    assert not tg.veils() and grab == [77] and Reader.made[0].closed and not Reader.made[0].pictures
    assert app.clipboard().text() == "lo de antes"


def test_esc_while_marking_leaves_too(app, grab):
    tg.start()
    veil = tg.veils()[0]
    QTest.mousePress(veil, LEFT, pos=QPoint(100, 50))
    QTest.mouseMove(veil, QPoint(200, 90))
    QTest.keyClick(veil, Qt.Key.Key_Escape)
    assert not tg.veils() and Reader.made[0].closed


def test_a_press_without_moving_keeps_waiting(app, grab):
    tg.start()
    QTest.mouseClick(tg.veils()[0], LEFT, pos=QPoint(50, 50))
    assert tg.veils() and not Reader.made[0].pictures


def test_nobody_marks_anything(app, grab, monkeypatch):
    monkeypatch.setattr(tg, "PATIENCE_MS", 30)
    tg.start()
    assert wait_for(lambda: not tg.veils()) and Reader.made[0].closed


def test_asking_twice_opens_it_once(app, grab):
    assert tg.start() and tg.start()
    assert len(tg.veils()) == len(app.screens()) and len(Reader.made) == 1


@pytest.mark.parametrize("says, words", [("", "No encontré texto ahí"), (screen_text.CannotRead("Windows tardó demasiado en leerlo."), "Windows tardó demasiado en leerlo."),
                                         (ValueError("x"), "No pude leerlo")])
def test_without_text_what_was_copied_stays(app, grab, monkeypatch, says, words):
    monkeypatch.setattr(Reader, "says", says)
    tg.start()
    mark(tg.veils()[0], (100, 50), (160, 90))
    assert wait_for(lambda: tg._pill is not None and tg._pill.words == words)
    assert app.clipboard().text() == "lo de antes"


def test_the_pill_says_it_next_to_the_mark_and_goes_away(app, grab, monkeypatch):
    monkeypatch.setattr(tg, "SAID_MS", 40)
    area = app.primaryScreen().geometry()
    for box in (QRect(0, 0, 30, 30), QRect(area.right() - 40, area.bottom() - 40, 40, 40), area):
        tg._tell("Copiado: hola", box)
        assert area.contains(tg._pill.geometry()) and not tg._pill.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        assert tg._pill.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert wait_for(lambda: not tg._pill.isVisible())


def test_it_is_not_there_where_windows_is_not(app, grab, monkeypatch):
    monkeypatch.setattr(screen_text, "available", lambda: False)
    assert not tg.start() and not tg.veils() and not Reader.made


def test_a_reader_that_does_not_open_says_why(app, grab, monkeypatch):
    def broken():
        raise screen_text.CannotRead("No pude abrir el lector de Windows.")
    monkeypatch.setattr(screen_text, "Reader", broken)
    assert not tg.start() and not tg.veils() and tg._pill.words == "No pude abrir el lector de Windows."


def test_the_veil_shows_the_part_clear_and_the_rest_dark(app, grab):
    tg.start()
    veil = tg.veils()[0]
    QTest.mousePress(veil, LEFT, pos=QPoint(90, 40))
    QTest.mouseMove(veil, QPoint(300, 200))
    seen = veil.grab().toImage()
    scale = seen.width() / veil.width()
    def at(x, y): return QColor(seen.pixel(int(x * scale), int(y * scale)))
    assert at(105, 55) == QColor("red") and at(200, 150) == QColor("white") and at(500, 400).lightness() < 170


def test_the_pictures_do_not_touch_the_disk(app, grab):
    kept = QByteArray()
    buffer = QBuffer(kept)
    assert buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    assert tg._png(QImage(3, 3, QImage.Format.Format_RGB32))[:4] == b"\x89PNG"


def test_the_shortcut_opens_it_on_the_thread_of_the_windows(monkeypatch):
    from core import bar_desk, hotkeys
    seen, handed = [], []
    monkeypatch.setattr(tg.screen_text, "WINDOWS", True)
    monkeypatch.setattr(bar_desk, "config", lambda: {})
    monkeypatch.setattr(hotkeys, "register", lambda *a, **k: seen.append((a, k)) or True)
    assert tg.start_hotkey(handed.append) is True
    (number, keys, letter, press), more = seen[0]
    assert number == 0xE219 and letter == ord("T") and more == {"name": "Ctrl+Alt+T"}
    assert keys & hotkeys.MOD_CONTROL and keys & hotkeys.MOD_ALT
    press()
    assert handed == [tg.start]


def test_the_shortcut_can_be_turned_off_and_is_only_for_windows(monkeypatch):
    from core import bar_desk, hotkeys
    monkeypatch.setattr(hotkeys, "register", lambda *a, **k: pytest.fail("registered"))
    monkeypatch.setattr(tg.screen_text, "WINDOWS", True)
    monkeypatch.setattr(bar_desk, "config", lambda: {"text_hotkey_enabled": False})
    assert tg.start_hotkey(lambda fn: fn()) is False
    monkeypatch.setattr(tg.screen_text, "WINDOWS", False)
    monkeypatch.setattr(bar_desk, "config", lambda: {})
    assert tg.start_hotkey(lambda fn: fn()) is False
