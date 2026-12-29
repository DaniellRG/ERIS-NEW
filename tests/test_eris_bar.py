"""Eris as a bar on the edge of the screen (gui/widgets/eris_bar.py)."""
import os
import time
from datetime import date, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PyQt6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PyQt6.QtGui import QDragEnterEvent, QDropEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

import ui  # noqa: F401  (Qt setup used by the other GUI tests)
from core import bar_desk, bar_keep, voice_meter
from core.now_playing import Track
from gui.widgets import bar_pages, bar_parts, eris_bar as eb, quick_menu

SONG = Track("Nightcall", "Kavinsky", "Spotify", True, 10, 200, "spotify", "music")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Desk:
    def __init__(self):
        self.open, self.running, self.orders = False, False, []
        self.page, self.month, self.wanted = "home", None, []

    def start(self): self.running = True
    def stop(self): self.running = False
    def look_now(self): pass
    def do(self, work, *args): self.orders.append((work.__name__, *args))
    do_last = do
    def bring(self, name, look): self.orders.append(("bring", name))
    def set_brightness(self, level): pass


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
    bar_parts.wear("black")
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
    assert bar.mask().boundingRect().height() > eb.HEAD + eb.FOOT + eb.PAGES["home"][2] - 2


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
    assert asked == [("send", "¿qué hora es?")] and bar.page == "chat" and bar.line.text() == ""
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
    bar.turn_to("timer")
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


def of_page(page):
    """What the desk brings for each page."""
    volume = {"level": 26, "muted": False, "name": "Parlantes"}
    return {"music": {"volume": volume, "words": {"timed": [(0, "Una línea " * 12), (8, "Otra"), (30, "")], "plain": []}},
            "calendar": {"agenda": [entry("event", "", "Cumple"), entry("reminder", "15:00", "Dentista")]},
            "controls": {"volume": volume, "light": 60, "programs": [{"name": "Discord", "level": 80, "muted": False}],
                         "load": {"cpu": 5, "memory": 95, "disk": 40, "battery": {"level": 12, "charging": False}}},
            "apps": {"apps": [{"id": "z", "name": "Zoom", "favourite": True}], "pictures": {}},
            "timer": {"notes": "hola"}, "home": {"notes": "hola"}}.get(page, {})


def entry(source, hour, title, day=None):
    return {"source": source, "id": title, "title": title, "hour": hour, "day": (day or date.today()).isoformat()}


@pytest.mark.parametrize("look", bar_desk.STYLES)
@pytest.mark.parametrize("page", list(eb.PAGES))
def test_every_page_is_drawn_with_and_without_things(bar, page, look, tmp_path):
    bar.open_up()
    bar.dress(look)
    bar.turn_to(page)
    empty = bar.grab().toImage()
    file = tmp_path / "foto.png"
    file.write_bytes(b"no es una foto")
    bar_keep.add_files([str(file), str(tmp_path)])
    for text in ("#7a1fa2", "hola", "https://eris.dev", "x = {1};"):
        bar_keep.clips().add_text(text)
    bar.clips.fresh()
    bar._put(facts(**of_page(page), files=bar_keep.files(), track=SONG, tasks=[{"id": "t-1", "title": "Pan " * 40, "done": False}], clip=True,
                   reminder={"text": "x" * 200, "when": "Hoy 21:30", "more": 2},
                   weather={"now": -3, "high": 1, "low": -9, "words": "Nieve", "sky": "snow", "city": "Ushuaia"}))
    bar.said(True, "Hola <b>vos</b>\n" + "palabra " * 80)
    settle(bar, lambda: True)
    assert not empty.isNull() and bar.grab().toImage() != empty


# ── the pages ──

def test_each_page_has_its_height_and_the_line_to_ask_stays_at_the_bottom(bar):
    bar.open_up()
    for page, (_, _, tall) in eb.PAGES.items():
        bar.turn_to(page)
        settle(bar, lambda tall=tall: bar._tall == eb.HEAD + tall + eb.FOOT)
        assert bar._tall == eb.HEAD + tall + eb.FOOT <= bar.height() and bar.desk.page == page
        assert bar._ask.geometry().bottom() < bar._tall and bar._ask.y() >= eb.HEAD + tall
        assert [n for n, sheet in bar._pages.items() if sheet.isVisibleTo(bar._inside)] == [page]


def test_the_calendar_shows_a_day_adds_to_it_and_takes_away(bar):
    bar.open_up()
    bar.turn_to("calendar")
    today = date.today()
    bar._put(facts(agenda=[entry("reminder", "15:00", "Dentista"), entry("event", "", "Otro día", today + timedelta(days=1))]))
    rows = bar.agenda.rows.widget().findChildren(bar_pages.DayRow)
    assert [r.entry["title"] for r in rows] == ["Dentista"] and today.isoformat() in bar.month.full
    rows[0].cross.click()
    bar.agenda.line.setText("15:00 cena")
    QTest.keyClick(bar.agenda.line, Qt.Key.Key_Return)
    assert bar.desk.orders == [("drop_from_day", "reminder", "Dentista"), ("add_to_day", today.isoformat(), "15:00 cena")]
    box = bar.month.box(bar.month.days().index(today + timedelta(days=1)))
    QTest.mouseClick(bar.month, Qt.MouseButton.LeftButton, pos=box.center().toPoint())
    assert bar.agenda.day == today + timedelta(days=1)
    assert [r.entry["title"] for r in bar.agenda.rows.widget().findChildren(bar_pages.DayRow)] == ["Otro día"]


def test_turning_the_month_asks_for_its_days(bar):
    bar.month.pick(date(2026, 12, 28))
    bar.month._after.click()
    assert (bar.month.year, bar.month.month) == (2027, 1) and bar.desk.month == (date(2026, 12, 28), date(2027, 2, 7))
    bar.month._now.click()
    assert bar.agenda.day == date.today() and bar.desk.month[0] <= date.today() <= bar.desk.month[1]


def test_files_dropped_on_the_closed_bar_stay_at_hand(bar, tmp_path):
    file = tmp_path / "a.pdf"
    file.write_bytes(b"x")
    what = QMimeData()
    what.setUrls([QUrl.fromLocalFile(str(file)), QUrl("https://eris.dev")])
    kind = (Qt.DropAction.CopyAction, what, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    bar.dragEnterEvent(QDragEnterEvent(QPoint(200, 10), *kind))
    assert bar.opened and bar.page == "files" and bar.files.over
    bar.dropEvent(QDropEvent(QPointF(200, 10), *kind))
    name, paths = bar.desk.orders[-1]
    assert name == "add_files" and [os.path.normcase(os.path.normpath(p)) for p in paths] == [os.path.normcase(str(file))] and not bar.files.over


def test_a_file_can_be_opened_given_to_her_sent_or_taken_away(bar, tmp_path, monkeypatch):
    monkeypatch.setattr(bar, "activateWindow", lambda: None)
    file = tmp_path / "a.pdf"
    file.write_bytes(b"x")
    bar_keep.add_files([str(file)])
    bar.open_up()
    bar.turn_to("files")
    bar._put(facts(files=bar_keep.files()))
    tile = bar.files.tiles.widget().findChild(bar_pages.FileTile)
    QTest.mouseClick(tile, Qt.MouseButton.LeftButton, pos=QPoint(60, 30))
    give, phone, gone = tile._buttons
    phone.click(), gone.click(), give.click()
    assert bar.desk.orders == [("open_path", str(file)), ("bring", "sent"), ("drop_file", str(file))]
    assert str(file) in bar.line.text() and bar._tabs["files"]._count == 1


def test_what_is_copied_is_kept_shown_and_copied_again(bar):
    from PyQt6.QtWidgets import QApplication as App
    bar.open_up()
    bar.turn_to("clipboard")
    App.clipboard().setText("uno")
    App.clipboard().setText("https://eris.dev")
    settle(bar, lambda: len(bar.clips.items) == 2)
    assert [i["text"] for i in bar.clips.items] == ["https://eris.dev", "uno"]
    bar.clips._filters[3].click()
    assert [i["kind"] for i in bar.clips.items] == ["link"]
    bar.clips._filters[0].click()
    tile = [t for t in bar.clips.tiles.widget().findChildren(bar_pages.ClipTile) if t.item["text"] == "uno"][0]
    QTest.mouseClick(tile, Qt.MouseButton.LeftButton, pos=QPoint(60, 30))
    assert App.clipboard().text() == "uno" and bar._notice == ("copied", "Copiado")


def test_what_a_password_manager_copies_is_not_kept(bar):
    from PyQt6.QtWidgets import QApplication as App
    secret = QMimeData()
    secret.setText("una clave")
    secret.setData('application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"', b"1")
    App.clipboard().setMimeData(secret)
    settle(bar, lambda: True)
    assert bar_keep.clips().items() == []


def test_notes_are_kept_by_themselves_and_never_changed_under_his_fingers(bar, monkeypatch):
    bar.open_up()
    bar._put(facts(notes="Pan"))
    assert bar.notes.edit.toPlainText() == "Pan" and not bar.desk.orders
    bar.notes.edit.setPlainText("Pan y leche")
    bar._put(facts(notes="Pan"))  # an answer from before
    assert bar.notes.edit.toPlainText() == "Pan y leche"
    bar.close_up()
    assert bar.desk.orders == [("write_notes", "Pan y leche")]


def test_the_controls_obey_and_do_not_jump_back_while_he_moves_them(bar):
    bar.open_up()
    bar.turn_to("controls")
    sound = {"volume": {"level": 20, "muted": False, "name": "A"}, "light": 50, "load": {}, "programs": [{"name": "Discord", "level": 80, "muted": False}]}
    bar._put(facts(**sound))
    slider = bar.controls.sound.volume
    QTest.mouseClick(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.width() - 6, 14))
    bar._put(facts(**sound))
    assert slider.value == 100 and bar.desk.orders == [("set_volume", 100)]
    bar.controls.programs._ours["Discord"].slider._to(30)
    bar.controls.sound.light._to(10)
    bar.controls.sound.mute.click()
    bar.controls.sound.out.click()
    bar.controls.tiles["settings"].click()
    assert bar.desk.orders[1:] == [("set_program", "Discord", 30), ("set_brightness", 10), ("set_mute", True), ("bring", "outputs"), ("press", "settings")]
    bar._put({"outputs": [("id-a", "A"), ("id-b", "B")]})
    rows = bar.controls.programs._outs.widget().findChildren(bar_pages.Row)
    assert [(r.text(), r._on) for r in rows] == [("A", True), ("B", False)]
    rows[1].click()
    assert bar.desk.orders[-1] == ("set_output", "id-b") and not bar.controls.programs._outs.isVisibleTo(bar.controls)


def test_a_program_is_found_by_its_name_and_opened(bar):
    bar.open_up()
    bar.turn_to("apps")
    bar._put(facts(apps=[{"id": "z", "name": "Zoom", "favourite": False}, {"id": "s", "name": "Steam", "favourite": False}], pictures={}))
    assert bar.desk.wanted == ["z", "s"]
    bar.apps.line.setText("ste")
    assert [a["id"] for a in bar.apps.shown()] == ["s"]
    bar.apps._tiles[0]._star.click()
    QTest.keyClick(bar.apps.line, Qt.Key.Key_Return)
    assert bar.desk.orders == [("favourite", "s"), ("launch", "s")] and not bar.opened


def test_the_words_follow_the_song(bar):
    words = {"timed": [(0, "uno"), (9, "dos"), (12, "tres")], "plain": []}
    bar._put(facts(track=SONG, words=words, volume=None))
    assert bar.words._timed() == words["timed"] and not bar.song.volume.isVisibleTo(bar.song)
    bar._put(facts(track=None, words=None, volume=None))
    assert bar.words._timed() == []


# ── its look and its notices ──

def test_another_look_keeps_the_talk_and_the_page(bar):
    bar.open_up()
    bar.said(True, "Hola")
    bar.turn_to("controls")
    bar.line.setText("a medias")
    dark = bar.grab().toImage().pixelColor(bar.width() // 2, 60).lightness()
    bar.controls.sound._looks[2].click()
    assert bar.desk.orders == [("wear", "light")] and bar.page == "controls" and bar.line.text() == "a medias"
    assert bar.talk.said == [(True, "Hola")] and bar.controls.sound._looks[2].isChecked()
    assert bar.grab().toImage().pixelColor(bar.width() // 2, 60).lightness() > dark + 150


def test_what_she_announces_drops_as_a_notice_for_a_moment(bar):
    eb.heard("[RECORDATORIO] Son las 15: dentista")
    settle(bar, lambda: bar._drop == 1)
    assert bar._notice == ("bell", "Son las 15: dentista") and bar._height() == eb.TALL + eb.NOTICE_TALL
    eb.heard("[ALGO] interno")
    assert not bar._notices
    bar._told_for.stop()
    bar._next_notice()
    settle(bar, lambda: bar._drop == 0)
    assert bar._notice is None and bar._height() == eb.TALL


def test_a_new_song_and_a_program_that_listens_are_told_once(bar):
    bar._put(facts(track=SONG, listening={"microphone": ["Discord"], "webcam": []}))  # as it was when she opened
    assert bar._notice is None and not bar._notices
    other = Track("Otra", "Alguien", "Spotify", True, 1, 200, "spotify", "music")
    for _ in range(2):
        bar._put(facts(track=other, listening={"microphone": ["Discord"], "webcam": ["Zoom"]}))
    assert [bar._notice] + [n[:2] for n in bar._notices] == [("note", "Otra de Alguien"), ("camera", "Zoom usa tu cámara")]


def test_glass_looks_through_what_was_behind(app):
    from PyQt6.QtGui import QColor, QPixmap
    picture = QPixmap(200, 100)
    picture.fill(QColor("#336699"))
    seen = eb.blurred(picture)
    assert seen.size() == picture.size() and abs(seen.toImage().pixelColor(100, 50).blue() - 0x99) < 4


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
