"""Eris as a bar on the edge of the screen (gui/widgets/eris_bar.py)."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

import ui  # noqa: F401  (Qt setup used by the other GUI tests)
from core import bar_desk, voice_meter
from core.now_playing import Track
from gui.widgets import bar_parts, eris_bar as eb, quick_menu

SONG = Track("Nightcall", "Kavinsky", "Spotify", True, 10, 200, "spotify", "music")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Desk:
    def __init__(self):
        self.open, self.running, self.orders = False, False, []

    def start(self): self.running = True
    def stop(self): self.running = False
    def look_now(self): pass
    def do(self, work, *args): self.orders.append((work.__name__, *args))


@pytest.fixture
def asked(monkeypatch):
    said = []
    host = {"muted": False}
    monkeypatch.setattr(quick_menu, "_actions", {
        **quick_menu._DEFAULTS, "send": lambda text: said.append(("send", text)), "is_muted": lambda: host["muted"],
        "toggle_mute": lambda: host.update(muted=not host["muted"]), "stop_speaking": lambda: said.append(("hush",)),
        "toggle_clip": lambda: said.append(("clip",))})
    return said


@pytest.fixture
def bar(app, asked, monkeypatch, tmp_path):
    monkeypatch.setattr(eb, "PLACE", tmp_path / "bar.json")
    monkeypatch.setattr(bar_parts, "_his_voice", lambda: 0.0)
    voice_meter.hush()
    found = eb.ErisBar(desk=Desk())
    monkeypatch.setattr(eb, "_bar", found)
    monkeypatch.setattr(found, "_lasts", lambda ms: 0)
    found.show_bar()
    yield found
    found.hide_bar()
    found.deleteLater()
    voice_meter.hush()


def facts(**more):
    return {"hidden": False, "track": None, "picture": b"", "focus": {"on": False, "done": 0}, "clip": False, **more}


def settle(bar, still=lambda: False):
    end = time.time() + 2
    while time.time() < end:
        QApplication.processEvents()
        if still():
            return
        time.sleep(0.005)


def test_it_hangs_from_the_middle_of_the_top_edge(bar):
    area = QApplication.primaryScreen().geometry()
    assert bar.y() == area.top() and abs(bar.geometry().center().x() - area.center().x()) <= 1
    assert bar.isVisible() and not bar.opened and bar.desk.running


def test_closed_it_only_takes_the_mouse_where_it_is_drawn(bar):
    box = bar.mask().boundingRect()
    assert box.height() <= eb.TALL + 3 and box.width() < 260
    bar.open_up()
    settle(bar, lambda: bar._part == 1)
    assert bar.mask().boundingRect().height() > eb.OPEN_H - 2


def test_a_press_opens_it_and_esc_closes_it(bar):
    middle = QPoint(bar.width() // 2, 14)
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=middle)
    assert bar.opened and bar.desk.open and not bar._keyboard  # his program keeps the keyboard
    QTest.keyClick(bar, Qt.Key.Key_Escape)
    assert not bar.opened and not bar.desk.open


def test_it_closes_when_the_mouse_leaves_but_not_when_pinned_or_written_in(bar, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(eb.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(eb.QCursor, "pos", lambda: QPoint(5, 2000))
    bar.open_up()
    settle(bar, lambda: bar._part == 1)
    for held in ("pinned", "_keyboard"):
        setattr(bar, held, True)
        bar._each_moment()
        clock[0] += 5
        bar._each_moment()
        assert bar.opened
        setattr(bar, held, False)
    bar._each_moment()
    clock[0] += 0.5
    bar._each_moment()
    assert bar.opened
    clock[0] += 1
    bar._each_moment()
    assert not bar.opened


def test_dragging_moves_it_along_the_edge_and_it_stays_there(bar):
    start, y = bar.x(), bar.y()
    middle = QPoint(bar.width() // 2, 14)
    QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=middle)
    QTest.mouseMove(bar, middle + QPoint(-40, 30))
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=QPoint(bar.width() // 2, 14))
    assert not bar.opened and bar.y() == y
    if bar.x() != start:  # a narrow test screen may leave no room
        again = eb.ErisBar(desk=Desk())
        assert abs(again.x() - bar.x()) <= 1
        again.deleteLater()


def test_her_bars_move_with_her_voice_and_rest_after_it(bar):
    sound = (np.sin(np.arange(24000 * 2) / 24000 * 2700) * 12000).astype(np.int16).tobytes()
    bars = bar._bars
    bar.set_state("SPEAKING")
    now = 1000.0  # a fixed moment: the unevenness of the bars depends on it
    voice_meter.voice(sound, 24000, now=now)
    for step in range(8):
        bars.step(now + 0.5 + step * 0.033)
    around, ends = bars.heights[8:15], bars.heights[:4] + bars.heights[-4:]
    assert max(around) > 0.6 and sum(around) / 7 > sum(ends) / 8 > 0.05
    assert bars.color() == bar_parts.accent()
    voice_meter.hush()
    bar.set_state("LISTENING")
    for _ in range(30):
        bars.step(now + 1)
    assert max(bars.heights) == 0 and bars.color() == bar_parts.TEXT


def test_his_voice_moves_them_too_so_he_sees_that_she_hears(bar, monkeypatch):
    bar.set_state("LISTENING")
    monkeypatch.setattr(bar_parts, "_his_voice", lambda: 0.8)
    for step in range(6):
        bar._bars.step(step * 0.03)
    assert max(bar._bars.heights) > 0.4
    bar.set_state("MUTED")
    for step in range(40):
        bar._bars.step(1 + step * 0.03)
    assert max(bar._bars.heights) == 0


def test_a_line_goes_to_her_and_shows_the_talk(bar, asked):
    bar.open_up()
    bar.line.setText("  ¿qué hora es?  ")
    QTest.keyClick(bar.line, Qt.Key.Key_Return)
    assert asked == [("send", "¿qué hora es?")] and bar.page == 2 and bar.line.text() == ""
    QTest.keyClick(bar.line, Qt.Key.Key_Return)
    assert len(asked) == 1
    eb.heard("Tú: ¿qué hora es?")
    eb.heard("ERIS: Las ocho: hora de cenar.")
    eb.heard("SYS: algo del sistema")
    eb.heard("[AVISO] algo")
    assert bar.talk.said == [(False, "¿qué hora es?"), (True, "Las ocho: hora de cenar.")]


def test_the_talk_keeps_only_the_last_lines(bar):
    for n in range(bar.talk.KEEP + 5):
        bar.said(True, f"línea {n}")
    assert len(bar.talk.said) == bar.talk.KEEP and bar.talk._rows.count() == bar.talk.KEEP + 1


def test_while_she_speaks_the_send_button_hushes_her(bar, asked):
    bar.open_up()
    bar.set_state("SPEAKING")
    assert bar._send.name == "stop"
    bar._send.click()
    assert asked == [("hush",)]
    bar.set_state("LISTENING")
    assert bar._send.name == "send"


def test_the_buttons_say_how_things_are(bar, asked):
    bar.open_up()
    bar._mic.click()
    assert bar._mic.name == "mic_off" and bar._muted
    bar._mic.click()
    assert bar._mic.name == "mic" and not bar._muted
    bar._clip.click()
    assert asked == [("clip",)]
    bar._put(facts(clip=True))
    assert bar._clip.name == "stop"


def test_the_music_buttons_order_the_program_that_plays(bar):
    bar.open_up()
    bar._put(facts(track=SONG))
    card = bar.music
    card._buttons["play"].click()
    card._buttons["next"].click()
    line = card.bar()
    QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=QPoint(round(line.center().x()), round(line.center().y())))
    assert bar.desk.orders[:2] == [("press", "pause", "spotify"), ("press", "next", "spotify")]
    name, seconds, source = bar.desk.orders[2]
    assert (name, source) == ("seek", "spotify") and 95 < seconds < 105


def test_with_nothing_playing_the_card_begins_the_order(bar, monkeypatch):
    monkeypatch.setattr(bar, "activateWindow", lambda: None)
    bar.open_up()
    bar._put(facts())
    QTest.mouseClick(bar.music, Qt.MouseButton.LeftButton)
    assert bar.line.text() == "Poné " and bar._keyboard


def test_tasks_and_focus_do_what_they_say(bar):
    tasks = [{"id": "t-1", "title": "Pan", "done": False}, {"id": "t-2", "title": "Luz", "done": True}]
    bar.open_up()
    bar.turn_to(1)
    bar._put(facts(tasks=tasks, reminder=None, weather=None))
    rows = bar.list.findChildren(bar_parts.TaskRow)
    assert [(r.text(), r.isChecked()) for r in rows] == [("Pan", False), ("Luz", True)]
    rows[0].click()
    bar.list.line.setText("Agua")
    QTest.keyClick(bar.list.line, Qt.Key.Key_Return)
    bar.list._clear.click()
    bar.round._lengths[2].click()
    bar.round._go.click()
    bar._put(facts(focus={"on": True, "phase": "work", "left": 60, "until": time.time() + 60, "whole": 1500, "round": 1, "rounds": 4,
                          "topic": "", "done": 0}))
    assert bar.round._go.text() == "Terminar" and bar._hour() in ("1:00", "0:59")
    bar.round._go.click()
    assert bar.desk.orders == [("mark_task", "t-1", True), ("add_task", "Agua"), ("clear_done",), ("start", 50), ("stop",)]


def test_a_full_screen_program_hides_it_until_it_ends(bar):
    bar._put(facts(hidden=True))
    assert not bar.isVisible()
    bar._put(facts())
    assert bar.isVisible()
    bar.hide_bar()
    bar._put(facts())  # an answer that was on its way
    assert not bar.isVisible()


def test_alt_q_opens_the_bar_only_while_eris_is_the_bar(bar, monkeypatch):
    monkeypatch.setattr(bar, "activateWindow", lambda: None)
    monkeypatch.setattr(quick_menu, "_menu", None)
    quick_menu.toggle()
    assert bar.opened and bar._keyboard and quick_menu.current() is None
    quick_menu.toggle()
    assert not bar.opened
    bar.hide_bar()
    quick_menu.toggle()
    assert quick_menu.current() is not None
    quick_menu.close()


@pytest.mark.parametrize("page", range(len(eb.PAGES)))
def test_every_page_is_drawn_with_and_without_things(bar, page):
    bar.open_up()
    bar.turn_to(page)
    empty = bar.grab().toImage()
    bar._put(facts(track=SONG, tasks=[{"id": "t-1", "title": "Pan " * 40, "done": False}], clip=True,
                   reminder={"text": "x" * 200, "when": "Hoy 21:30", "more": 2},
                   weather={"now": -3, "high": 1, "low": -9, "words": "Nieve", "sky": "snow", "city": "Ushuaia"}))
    bar.said(True, "Hola <b>vos</b>\n" + "palabra " * 80)
    settle(bar, lambda: True)
    assert not empty.isNull() and bar.grab().toImage() != empty


@pytest.mark.parametrize("name", list(bar_parts._LINES))
def test_every_icon_is_a_drawing(app, name):
    from PyQt6.QtCore import QRectF
    from PyQt6.QtGui import QColor, QImage, QPainter
    image = QImage(24, 24, QImage.Format.Format_ARGB32)
    image.fill(0)
    p = QPainter(image)
    bar_parts.icon(p, name, QRectF(0, 0, 24, 24), QColor("white"))
    p.end()
    drawn = [(x, y) for x in range(24) for y in range(24) if image.pixelColor(x, y).alpha() > 100]
    assert len(drawn) > 12
    assert not any(x in (0, 23) or y in (0, 23) for x, y in drawn)


# ── one more look, next to the orb, the face and the body ──

def test_settings_offers_the_bar_and_the_floating_one_follows(app):
    from gui.widgets.settings import SettingsDialog
    dialog = SettingsDialog()
    central, floating = dialog._central_visual, dialog._floating_visual
    assert {floating.itemData(i) for i in range(floating.count())} == {"orb", "body", "vrm", "bar"}
    floating.setCurrentIndex(floating.findData("orb"))
    central.setCurrentIndex(central.findData("face"))
    central.activated.emit(central.currentIndex())
    assert floating.currentData() == "orb"
    central.setCurrentIndex(central.findData("bar"))
    central.activated.emit(central.currentIndex())
    assert floating.currentData() == "bar"
    dialog.deleteLater()


def test_the_bar_takes_the_place_of_the_floating_orb(bar, monkeypatch):
    from types import SimpleNamespace
    from core import eris_body
    from gui.widgets.main_window import MainWindow
    bar.hide_bar()
    monkeypatch.setattr(eris_body, "floating", lambda: False)
    monkeypatch.setattr(eris_body, "float_window", lambda on: None)
    calls = []
    window = SimpleNamespace(
        _float_orb=SimpleNamespace(show_float=lambda: calls.append("orb"), hide_float=lambda: calls.append("no orb")),
        _orb=None, _vrm_avatar=None, isVisible=lambda: False, isMinimized=lambda: False)
    MainWindow._sync_small_orb(window)
    assert calls == ["orb"] and eb.current() is None
    monkeypatch.setattr(bar_desk, "config", lambda: {"floating_visual": "bar"})
    MainWindow._sync_small_orb(window)
    assert calls == ["orb", "no orb"] and eb.current() is bar and bar.isVisible()
    monkeypatch.setattr(bar_desk, "config", lambda: {"floating_visual": "orb"})
    MainWindow._sync_small_orb(window)
    assert calls[-1] == "orb" and eb.current() is None and not bar.isVisible()


@pytest.mark.parametrize("central,floating,only", [("bar", "bar", True), ("orb", "bar", False), ("bar", "orb", False)])
def test_the_main_window_stays_in_the_tray_only_when_eris_is_just_the_bar(monkeypatch, central, floating, only):
    from types import SimpleNamespace

    from gui.widgets.main_window import MainWindow
    monkeypatch.setattr(bar_desk, "config", lambda: {"floating_visual": floating})
    assert MainWindow.only_bar(SimpleNamespace(_visual_mode=central)) is only
