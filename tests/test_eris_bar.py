"""Eris as a bar on the edge of the screen (gui/widgets/eris_bar.py)."""
import os
import time
from dataclasses import replace
from datetime import date, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PyQt6.QtCore import QBuffer, QEvent, QMimeData, QPoint, QPointF, QRectF, Qt, QUrl
from PyQt6.QtGui import QContextMenuEvent, QDragEnterEvent, QDropEvent, QMouseEvent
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
    do_last = answer = do
    def bring(self, name, look): self.orders.append(("bring", name))
    def set_brightness(self, level): pass


@pytest.fixture
def asked(monkeypatch):
    said = []
    host = {"muted": False}
    monkeypatch.setattr(quick_menu, "_actions", {
        **quick_menu._DEFAULTS, "send": lambda text: said.append(("send", text)), "is_muted": lambda: host["muted"],
        "toggle_mute": lambda: host.update(muted=not host["muted"]), "stop_speaking": lambda: said.append(("hush",)),
        "toggle_clip": lambda: said.append(("clip",)), "grab_text": lambda: said.append(("text",))})
    return said


@pytest.fixture
def bar(app, asked, monkeypatch, tmp_path):
    monkeypatch.setattr(eb, "PLACE", tmp_path / "bar.json")
    monkeypatch.setattr(bar_desk, "config", lambda: {})  # its usual size, look and pages, whatever this PC has chosen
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


def test_app_notices_are_private_transient_and_never_queued(bar, monkeypatch):
    from core import focus_mode
    from gui.widgets import bar_notices

    feed = bar.app_notices
    assert feed.process is None
    monkeypatch.setattr(bar_notices, "WINDOWS", True)
    monkeypatch.setattr(feed, "_start", lambda: None)
    monkeypatch.setattr(focus_mode, "quiet", lambda: False)
    cfg = {"bar_notices": True, "bar_notice_apps": {"chat.id": "Chat"}}
    feed.apply(cfg)
    event = {"id": "chat.id", "text": "Hola\nsecreto"}
    feed.receive(dict(event, id="other.id"))
    assert bar._notice is None
    feed.receive(event)
    assert bar._notice == ("bell", "Chat") and not bar._notices
    feed.apply(dict(cfg, bar_notice_names_only=False))
    assert bar._notice is None
    protected = []
    monkeypatch.setattr(feed, "_protect", lambda on: protected.append(on) or True)
    feed.receive(event)
    assert bar._notice == ("bell", "Chat · Hola secreto")
    monkeypatch.setattr(focus_mode, "quiet", lambda: True)
    bar._each_moment()
    assert protected == [True, False] and bar._notice is None
    feed.poll()
    feed.receive(event)
    assert bar._notice is None and not bar._notices
    monkeypatch.setattr(focus_mode, "quiet", lambda: False)
    feed.poll()
    monkeypatch.setattr(feed, "_protect", lambda on: False)
    feed.receive(event)
    assert bar._notice == ("bell", "Chat")
    bar.tell("note", "música")
    feed.apply({})
    feed.receive(event)
    assert bar._notice == ("note", "música") and not bar._notices


def test_the_reader_of_notices_starts_again_by_itself(bar, monkeypatch):
    from core import focus_mode
    from gui.widgets import bar_notices
    feed, started = bar.app_notices, []
    clock = [1000.0]
    monkeypatch.setattr(bar_notices, "WINDOWS", True)
    monkeypatch.setattr(bar_notices.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(focus_mode, "quiet", lambda: False)
    monkeypatch.setattr(feed, "_start", lambda: started.append(clock[0]))
    feed.apply({"bar_notices": True, "bar_notice_apps": {"chat.id": "Chat"}})
    feed.pending = clock[0]
    clock[0] += 13  # it hung, or the PC slept
    feed.poll()
    assert bar._notice is None and feed.pending is None and feed.timer.isActive()
    feed.poll()
    assert len(started) == 1
    clock[0] += bar_notices.AGAIN_S
    feed.poll()
    assert len(started) == 2
    feed._unavailable()  # twice in a row: he is told, once
    assert bar._notice[0] == "bell" and "minuto" in bar._notice[1]
    bar._notice = None
    feed._unavailable()
    assert bar._notice is None and feed.timer.isActive()


def test_notices_that_windows_refuses_are_not_tried_again(bar, monkeypatch):
    from core import focus_mode
    from gui.widgets import bar_notices
    monkeypatch.setattr(bar_notices, "WINDOWS", True)
    monkeypatch.setattr(focus_mode, "quiet", lambda: False)
    monkeypatch.setattr(bar.app_notices, "_start", lambda: None)
    bar.app_notices.apply({"bar_notices": True, "bar_notice_apps": {"chat.id": "Chat"}})
    bar.app_notices._unavailable(refused=True)
    assert "Windows" in bar._notice[1] and not bar.app_notices.timer.isActive()


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell only")
def test_notice_process_reads_a_live_pipe_and_stops_with_the_bar(bar, monkeypatch):
    from core import bar_notices, focus_mode

    # Exercise WinRT type loading and the actual pipe, never call GetNotificationsAsync.
    monkeypatch.setattr(focus_mode, "quiet", lambda: False)
    monkeypatch.setattr(bar_notices, "READER", bar_notices.READER.split("function Read-Toasts")[0] + """
    $listener = [pscustomobject]@{}
    $listener | Add-Member ScriptMethod GetAccessStatus { 'Allowed' }
    function Read-Toasts {
        [pscustomobject]@{ AppInfo = @{ AppUserModelId='test.id' }
                           CreationTime = [DateTimeOffset]::FromUnixTimeMilliseconds($request.until) }
    }
    """)
    feed = bar.app_notices
    feed.apply({"bar_notices": True, "bar_notice_apps": {"test.id": "Música"}})
    proc = feed.process
    feed.timer.stop()
    for wait in (2500, 200):  # the reader is already waiting: through a pipe of Qt it never woke up
        QTest.qWait(wait)
        bar._notice = None
        feed.poll()
        for _ in range(160):
            QTest.qWait(50)
            if bar._notice:
                break
        assert bar._notice == ("bell", "Música")
    bar.hide_bar()
    assert feed.process is None and not feed.timer.isActive() and bar._notice is None
    proc.wait(5)


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell only")
def test_a_reader_that_ends_is_noticed_and_an_old_one_is_not_heard(bar, monkeypatch):
    from core import bar_notices, focus_mode
    monkeypatch.setattr(focus_mode, "quiet", lambda: False)
    monkeypatch.setattr(bar_notices, "READER", "exit 3\n")
    feed = bar.app_notices
    feed.apply({"bar_notices": True, "bar_notice_apps": {"test.id": "Música"}})
    feed.timer.stop()
    for _ in range(160):
        QTest.qWait(50)
        if feed.failed:
            break
    assert feed.failed == 1 and feed.process is None and feed.again
    feed._hear(object(), b'{"error":"access"}')
    assert feed.failed == 1 and feed.apps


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
    assert len(bar.talk.said) == bar.talk.KEEP and bar.talk._rows.count() == bar.talk.KEEP + 2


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
    assert bar._mic.name == "bars_off" and bar._muted
    bar._mic.click()
    assert bar._mic.name == "bars" and not bar._muted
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


def test_a_radio_is_turned_off_with_a_second_press_and_on_with_one(bar):
    bar.open_up()
    bar.turn_to("controls")
    wifi, blue = bar.controls.radios["wifi"], bar.controls.radios["bluetooth"]
    assert wifi.isHidden() and blue.isHidden()
    bar._put(facts(radios={"wifi": True, "bluetooth": False}))
    assert not wifi.isHidden() and not blue.isHidden()
    spots = [tile.geometry() for tile in (*bar.controls.tiles.values(), wifi, blue)]
    assert all(bar.controls.rect().toRect().contains(a) and not any(a.intersects(b) for b in spots if b is not a) for a in spots)
    wifi.click()
    assert wifi.text() == "¿Seguro?" and not bar.desk.orders
    bar._put(facts(radios={"wifi": True, "bluetooth": False}))
    assert wifi.text() == "¿Seguro?"  # a look at the PC does not take the question away
    blue.click()  # another one: the question about the first is over
    assert bar.desk.orders == [("turn", "bluetooth", True)] and wifi.text() == "Wi-Fi" and blue.text() == "Prendiendo"
    bar._put(facts(radios={"wifi": True, "bluetooth": True}))
    assert blue.text() == "Bluetooth"
    wifi.click()
    wifi.click()
    assert bar.desk.orders[-1] == ("turn", "wifi", False) and wifi.text() == "Apagando"
    bar._put({"answered": "No pude apagar el Wi-Fi."})
    assert wifi.text() == "Wi-Fi" and "No pude" in bar._notice[1]
    bar._put(facts(radios={"bluetooth": True}))  # the adapter was taken out
    assert wifi.isHidden() and not blue.isHidden()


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
    assert bar.desk.orders[-1] == ("wear", "light") and bar.page == "controls" and bar.line.text() == "a medias"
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
    floating.choose("orb")
    central.buttons["face"].click()
    assert floating.value() == "orb"
    central.buttons["bar"].click()
    assert floating.value() == "bar"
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
    monkeypatch.setattr(bar_desk, "config", lambda: {"floating_visual": floating, "central_visual": central})
    assert MainWindow.only_bar(SimpleNamespace()) is only


# ── what they say, written under the closed bar ──

@pytest.fixture
def captioned(monkeypatch):
    from core import captions
    cfg = {}
    monkeypatch.setattr(eb.bar_desk, "config", lambda: cfg)
    monkeypatch.setattr(captions, "_pace", captions.PACE)
    return cfg


REPLY = "Tenés dos tareas para hoy: terminar la presentación y llamar al taller. Después te recuerdo la ropa."


def test_what_he_said_and_what_she_answers_are_written_under_it(bar, captioned):
    eb.heard("Tú: ¿Qué tengo hoy?")
    assert bar._caption == ("¿Qué tengo hoy?", True)
    settle(bar, lambda: bar._drop == 1)
    bar.set_state("THINKING")
    eb.heard(f"ERIS: {REPLY}")
    assert bar._caption[1]  # nothing of hers before her voice is heard
    bar.set_state("SPEAKING")
    assert REPLY.startswith(bar._caption[0]) and not bar._caption[1]
    voice_meter.voice(b"\x00\x40" * 24000 * 20)  # she sounds
    bar._ticked -= 0.5
    for _ in range(12):
        bar._ticked -= 0.5
        bar._follow_voice()
    assert not REPLY.startswith(bar._caption[0]) and bar._caption[0] in REPLY
    bar.set_state("LISTENING")
    assert bar._caption == ("", False)
    settle(bar, lambda: bar._drop == 0)
    assert bar._height() == eb.TALL


def test_the_words_wait_while_she_makes_no_sound(bar, captioned):
    eb.heard(f"ERIS: {REPLY}")
    bar.set_state("SPEAKING")
    first = bar._caption
    for _ in range(12):
        bar._ticked -= 0.5
        bar._follow_voice()
    assert bar._caption == first


def test_a_line_she_starts_by_herself_is_written_too_and_an_old_one_is_not(bar, captioned):
    bar._to_say = [("algo viejo que nunca dijo", time.monotonic() - eb.STALE - 1)]
    eb.saying("Che, ¿tomaste agua?")
    bar.set_state("SPEAKING")
    assert bar._caption[0] == "Che, ¿tomaste agua?" and not bar._to_say


def test_muted_her_answer_is_read_and_goes_away(bar, captioned):
    bar._muted = True
    eb.heard("ERIS: Son las nueve.")
    assert bar._caption[0] == "Son las nueve."
    for _ in range(12):
        bar._ticked -= 0.5
        bar._follow_voice()
    bar._his_until = 0
    bar._follow_voice()
    assert bar._caption[0] == ""


def test_a_notice_goes_over_the_words_and_gives_the_row_back(bar, captioned):
    eb.heard("Tú: hola")
    bar.tell("bell", "Son las tres")
    assert bar._notice == ("bell", "Son las tres")
    bar._told_for.stop()
    bar._next_notice()
    assert bar._notice is None and bar._caption[0] == "hola"
    assert bar._fall.endValue() == 1.0


def test_captions_can_be_turned_off(bar, captioned):
    captioned["bar_captions"] = False
    eb.heard("Tú: hola")
    eb.heard("ERIS: hola")
    bar.set_state("SPEAKING")
    assert bar._caption[0] == "" and len(bar.talk.said) == 2


# ── what he may be naming ──

def written(bar, text):
    bar.open_up()
    bar._put({"known": [{"id": "spot", "name": "Spotify", "favourite": False}, {"id": "calc", "name": "Calculator", "favourite": False}]})
    bar.line.setText(text)


def test_offers_take_the_place_of_the_page_and_enter_is_still_for_her(bar, asked):
    written(bar, "spot")
    assert not bar.finds.isHidden() and bar._pages["home"].isHidden()
    bar.line.returnPressed.emit()
    assert asked == [("send", "spot")] and bar.finds.isHidden() and not bar._pages["chat"].isHidden()


def test_an_offer_is_taken_with_the_arrows_or_a_press(bar, asked):
    written(bar, "spot")
    QTest.keyClick(bar, Qt.Key.Key_Down)
    bar.line.returnPressed.emit()
    assert ("launch", "spot") in bar.desk.orders and not asked and bar.line.text() == ""
    written(bar, "calendario")
    QTest.mouseClick(bar.finds, Qt.MouseButton.LeftButton, pos=bar.finds.box(1).center().toPoint())
    assert bar.page == "calendar" and bar.finds.isHidden() and not bar._pages["calendar"].isHidden()


def test_a_long_text_and_no_text_leave_the_page_alone(bar):
    written(bar, "spot")
    bar.line.setText("spotify poné algo tranquilo para estudiar")
    assert bar.finds.isHidden() and not bar._pages["home"].isHidden()
    bar.line.setText("spot")
    QTest.keyClick(bar, Qt.Key.Key_Escape)
    assert bar.line.text() == "" and bar.opened and not bar._pages["home"].isHidden()
    bar.line.setText("spot")
    bar.close_up()
    assert bar.finds.isHidden() and not bar._pages["home"].isHidden()


def test_a_sum_is_copied(bar):
    written(bar, "23*7")
    assert [offer.what for offer in bar.finds.offers] == ["161"]
    bar.finds.move_by(1)
    bar.finds.take()
    assert QApplication.clipboard().text() == "161"


def test_every_offer_that_does_something_is_known(bar, asked):
    from core import bar_find
    for kind, what, words, drawing, _ in bar_find._KNOWN:
        assert drawing in bar_parts._LINES
        if (kind, what) != ("do", "check"):  # it tries every part of hers for real
            bar._pick(bar_find.Offer(kind, what, words))
    settle(bar, lambda: ("text",) in asked)
    done = [order[1] for order in bar.desk.orders if order[0] == "press"]
    assert done == ["capture", "desktop", "files", "lock"] and ("clip",) in asked and ("text",) in asked


def test_the_text_of_the_screen_is_marked_once_the_bar_is_closed(bar, asked):
    quick_menu._actions["grab_text"] = lambda: asked.append(("text", bar.opened))
    bar.open_up()
    bar.turn_to("clipboard")
    assert bar.clips.grab_text.isHidden() is not bar_pages.screen_text.WINDOWS
    bar.clips.grab_text.click()
    assert not bar.opened and asked == []
    settle(bar, lambda: asked)
    assert asked == [("text", False)]


def test_there_is_no_text_button_without_windows(bar, monkeypatch):
    monkeypatch.setattr(bar_pages.screen_text, "WINDOWS", False)
    found = bar_pages.ClipboardPage()
    assert found.grab_text.isHidden()
    found.deleteLater()


def test_the_buttons_over_what_was_copied_do_not_touch(bar):
    bar.open_up()
    bar.turn_to("clipboard")
    page = bar.clips
    row = [page.grab_text, page.line, page._clear]
    for one, next_ in zip(row, row[1:]):
        assert one.geometry().right() < next_.geometry().left()


# ── the wheel, the keys and the names ──

def turn_wheel(bar, y, turns):
    from PyQt6.QtCore import QPoint, QPointF
    from PyQt6.QtGui import QWheelEvent
    bar.wheelEvent(QWheelEvent(QPointF(bar.width() / 2, y), QPointF(0, 0), QPoint(), QPoint(0, 120 * turns), Qt.MouseButton.NoButton,
                               Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))


def test_the_wheel_turns_the_volume_when_closed_and_the_pages_when_open(bar):
    turned = []
    bar.desk.turn_volume = turned.append
    turn_wheel(bar, 10, 2)
    assert turned == [4]
    bar._put({"turned": 44})
    bar._put({"turned": 46})
    assert bar._notice == ("volume", "Volumen 46 %") and not bar._notices
    bar.open_up()
    turn_wheel(bar, 20, -1)
    assert bar.page == "music"
    turn_wheel(bar, 200, -1)
    assert bar.page == "music" and turned == [4]


def test_the_keyboard_goes_through_the_pages(bar):
    bar.open_up()
    QTest.keyClick(bar, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
    assert bar.page == "music"
    QTest.keyClick(bar, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
    assert bar.page == "eris"
    QTest.keyClick(bar, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)
    assert bar.page == "calendar"


def test_the_name_of_a_page_shows_at_once_under_the_mouse(bar):
    from PyQt6.QtCore import QEvent
    tab = bar._tabs["timer"]
    bar.eventFilter(tab, QEvent(QEvent.Type.Enter))
    assert bar._named == "Concentración" and tab.accessibleName() == "Concentración"
    bar.eventFilter(tab, QEvent(QEvent.Type.Leave))
    assert bar._named == ""


def test_the_talk_shows_that_she_is_thinking(bar):
    bar.set_state("THINKING")
    assert not bar.talk._dots.isHidden()
    bar.said(True, "Listo")
    assert bar.talk._rows.itemAt(bar.talk._rows.count() - 1).widget() is bar.talk._dots
    bar.set_state("LISTENING")
    assert bar.talk._dots.isHidden()


def test_quick_turns_of_the_wheel_are_added_up(monkeypatch):
    from core import bar_desk
    level, told = [50], []
    monkeypatch.setattr(bar_desk.bar_pc, "turn_volume", lambda by: level.__setitem__(0, level[0] + by) or level[0])
    desk, waiting = bar_desk.Desk(told.append), []
    monkeypatch.setattr(desk, "do", lambda work, *args: waiting.append(work))
    for _ in range(3):
        desk.turn_volume(2)
    for work in waiting:
        work()
    assert level == [56] and told == [{"turned": 56}]



# ── its place: stuck to an edge, or loose ──

VIDEO = Track("Un documental", "Canal", "Firefox", True, 300, 2700, "firefox", "", ("play", "pause", "seek"))


def on_screen(bar, box):
    return box.translated(QPointF(bar.pos()))


def drag(bar, *points, leave=True):
    """Take it by its middle and carry it along those points of the screen."""
    start = on_screen(bar, bar._row()).center()

    def send(kind, at, button, held):
        QApplication.sendEvent(bar, QMouseEvent(kind, at - QPointF(bar.pos()), at, button, held, Qt.KeyboardModifier.NoModifier))
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    send(QEvent.Type.MouseButtonPress, start, left, left)
    for at in points:
        send(QEvent.Type.MouseMove, QPointF(*at), none, left)
    if leave:
        send(QEvent.Type.MouseButtonRelease, QPointF(*points[-1]), left, none)


@pytest.fixture
def area(bar):
    return QRectF(bar._area)


@pytest.mark.parametrize("edge", eb.EDGES)
def test_it_sticks_to_every_edge_and_opens_towards_the_inside(bar, area, edge):
    bar.put_on(edge)
    closed = on_screen(bar, bar._closed_box())
    touches = {"top": closed.top() == area.top(), "bottom": closed.bottom() == area.bottom(), "left": closed.left() == area.left(),
               "right": closed.right() == area.right(), "free": closed.top() > area.top() + 20}
    assert touches[edge] and (closed.height() > closed.width()) is (edge in ("left", "right"))
    for page in ("home", "calendar"):
        bar.turn_to(page)
        bar.open_up()
        settle(bar, lambda: bar._part == 1)
        opened = on_screen(bar, bar._shape())
        assert opened.height() == bar._tall and opened.top() >= area.top() and opened.bottom() <= area.bottom()
        assert opened.contains(closed.center()) and bar._inside.geometry().toRectF().center() == bar._shape().center()
        assert QRectF(bar.rect()).contains(bar._shape())
        bar.grab()
        bar.close_up()
        settle(bar, lambda: bar._part == 0)


@pytest.mark.parametrize("edge", eb.EDGES)
def test_where_he_left_it_is_where_it_comes_back(bar, edge):
    bar.put_on(edge)
    again = eb.ErisBar(desk=Desk())
    assert again.edge == edge and (again._at - bar._at).manhattanLength() < 1 and again.pos() == bar.pos()
    again.deleteLater()


def test_a_place_kept_before_it_could_be_moved_is_still_the_top(bar):
    eb.PLACE.write_text('{"screen": "otra", "part": 0.3}', encoding="utf-8")
    bar._place()
    assert bar.edge == "top" and bar.y() == bar._area.top()
    eb.PLACE.write_text('[]', encoding="utf-8")
    bar._place()
    assert bar.edge == "top"


def test_he_carries_it_away_and_to_every_edge(bar, area):
    middle = area.center()
    drag(bar, (middle.x(), 20), (middle.x(), 38))  # along its edge it stays stuck
    assert bar.edge == "top"
    drag(bar, (middle.x(), 60), (300, 300))
    assert bar.edge == "free" and abs(on_screen(bar, bar._row()).center().x() - 300) < 2
    drag(bar, (100, 300), (8, 320))
    assert bar.edge == "left" and on_screen(bar, bar._row()).contains(QPointF(8, 320))
    drag(bar, (300, 400), (area.right() - 5, 420))
    assert bar.edge == "right"
    drag(bar, (300, 400), (300, area.bottom() + 20))  # over the taskbar is the bottom too
    assert bar.edge == "bottom"
    drag(bar, (300, 300), (300, 6))
    assert bar.edge == "top" and '"edge": "top"' in eb.PLACE.read_text(encoding="utf-8")


def test_round_a_corner_it_stays_on_the_edge_it_slides_along(bar):
    drag(bar, (100, 10), (20, 30))
    assert bar.edge == "top"


def test_carried_open_it_goes_closed_and_opens_where_he_leaves_it(bar):
    bar.open_up()
    settle(bar, lambda: bar._part == 1)
    drag(bar, (300, 100), (300, 300), leave=False)
    assert not bar.opened and bar.edge == "free"
    drag(bar, (300, 302))
    bar.open_up()
    settle(bar, lambda: bar._part == 1)
    drag(bar, (300, 100), (300, 300))
    assert bar.opened


def test_a_press_without_moving_opens_it_wherever_it_is(bar):
    for edge in ("bottom", "left", "free"):
        bar.put_on(edge)
        QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=bar._row().center().toPoint())
        assert bar.opened
        bar.close_up()


@pytest.mark.parametrize("edge", eb.EDGES)
def test_what_is_said_is_written_next_to_it(bar, area, edge):
    bar.put_on(edge)
    bar.tell("bell", "Dentista en media hora")
    settle(bar, lambda: bar._drop == 1)
    place = on_screen(bar, bar._bubble() if bar._upright() else bar._closed_box())
    assert area.contains(place) and bar.mask().contains((place.center() - QPointF(bar.pos())).toPoint())
    if edge in ("top", "bottom"):
        row = on_screen(bar, bar._row())
        assert (row.top() == area.top()) if edge == "top" else (row.bottom() == area.bottom())  # the bar itself does not move
    bar.grab()


def test_another_resolution_puts_it_back_on_its_edge(bar, monkeypatch):
    bar.put_on("right")
    smaller = bar._area.adjusted(0, 0, -100, -100)
    monkeypatch.setattr(eb.ErisBar, "_area_of", staticmethod(lambda screen: smaller))
    bar._each_moment()
    assert on_screen(bar, bar._closed_box()).right() == smaller.right() + 1


# ── what plays, at hand ──

def there(bar):
    return [name for name, button in bar._minis.items() if button.isVisibleTo(bar)]


@pytest.mark.parametrize("look", ("black", "glass", "light"))
def test_floating_with_a_video_it_is_a_small_player(bar, look):
    bar.redress(look)
    bar.put_on("free")
    assert there(bar) == [] and bar._height() == eb.LOOSE
    bar._put(facts(track=VIDEO, listening={"microphone": ["Zoom"], "webcam": []}))
    settle(bar, lambda: bar._wide == eb.PLAYER)
    assert there(bar) == ["back", "play", "ahead"] and bar._height() == eb.PLAYER_TALL and not bar._bars.isVisible()
    bar.grab()
    bar.set_state("SPEAKING")  # her voice is always seen
    assert bar._bars.isVisible() and there(bar) == ["back", "play", "ahead"]
    bar._put(facts(track=SONG, clip=True))
    assert there(bar) == ["previous", "play", "next"]
    bar.grab()
    bar._put(facts())
    settle(bar, lambda: bar._wide < eb.PLAYER)
    assert there(bar) == [] and bar._height() == eb.LOOSE


@pytest.mark.parametrize("edge", ("top", "bottom", "left", "right"))
def test_on_an_edge_the_buttons_come_under_the_mouse(bar, edge):
    bar.put_on(edge)
    bar._put(facts(track=VIDEO))
    assert there(bar) == [] and bar._bars.isVisible()
    bar.enterEvent(None)
    settle(bar, lambda: bar._wide == bar._swell.endValue())
    assert there(bar) == ["back", "play", "ahead"] and not bar._bars.isVisible()
    row = bar._row()
    assert all(row.contains(QRectF(bar._minis[name].geometry())) for name in there(bar))
    bar.grab()
    QTest.mouseClick(bar._minis["play"], Qt.MouseButton.LeftButton)
    assert bar.desk.orders[-1] == ("press", "pause", "firefox") and not bar.opened
    bar.leaveEvent(None)
    assert there(bar) == []


def test_a_button_shows_at_once_what_it_was_pressed_for(bar):
    bar._put(facts(track=VIDEO))
    bar.open_up()
    QTest.mouseClick(bar.music._buttons["play"], Qt.MouseButton.LeftButton)
    assert bar.desk.orders[-1] == ("press", "pause", "firefox")
    assert bar.music._buttons["play"].name == "play" and bar.song._buttons["play"].name == "play"
    bar._put(facts(track=VIDEO))  # a look from before the order arrived
    assert bar.music._buttons["play"].name == "play"
    bar._put(facts(track=replace(VIDEO, playing=False)))
    assert bar.music.track.playing is False and bar._hoped is None
    QTest.mouseClick(bar.music._buttons["play"], Qt.MouseButton.LeftButton)
    assert bar.desk.orders[-1] == ("press", "play", "firefox") and bar.music._buttons["play"].name == "pause"


def test_what_did_not_work_is_said_and_shown_as_it_is(bar):
    bar._put(facts(track=VIDEO))
    bar._play_or_pause("pause", "firefox")
    bar._put({"answered": "Firefox no me dejó pausarlo"})
    assert bar._notice == ("note", "Firefox no me dejó pausarlo")
    bar._put(facts(track=VIDEO))
    assert bar.music.track.playing
    bar._put({"answered": ""})
    assert bar._notice[1] == "Firefox no me dejó pausarlo"


def test_ten_seconds_back_and_forth_and_never_past_its_ends(bar):
    bar._put(facts(track=replace(VIDEO, playing=False)))
    for name, to in (("ahead", 310), ("ahead", 320), ("back", 310)):
        bar.music._press(name)
        assert bar.desk.orders[-1] == ("seek", pytest.approx(to, abs=0.5), "firefox")
    bar._put(facts(track=replace(VIDEO, playing=False, position=4, title="Otro")))
    bar.music._press("back")
    assert bar.desk.orders[-1][1] == 0


@pytest.mark.parametrize("track, all_, few", [
    (VIDEO, ("previous", "back", "play", "ahead", "next"), ("back", "play", "ahead")),
    (SONG, ("previous", "play", "next"), ("previous", "play", "next")),
    (replace(SONG, length=3600), ("previous", "back", "play", "ahead", "next"), ("previous", "play", "next")),
    (replace(VIDEO, length=0), ("previous", "play", "next"), ("previous", "play", "next"))])
def test_the_buttons_are_the_ones_that_do_something(track, all_, few):
    assert bar_parts.music_buttons(track) == all_ and bar_parts.music_buttons(track, few=True) == few


def test_the_line_is_dragged_and_moves_once_when_he_lets_go(bar):
    bar._put(facts(track=VIDEO))
    bar.open_up()
    line, card = bar.song.bar(), bar.song
    before = len(bar.desk.orders)
    at = lambda part: QPoint(round(line.left() + line.width() * part), round(line.center().y()))
    QTest.mousePress(card, Qt.MouseButton.LeftButton, pos=at(0.2))
    QTest.mouseMove(card, at(0.5))
    assert card._to == pytest.approx(1350, rel=0.02) and len(bar.desk.orders) == before
    card.grab()
    QTest.mouseRelease(card, Qt.MouseButton.LeftButton, pos=at(0.5))
    assert bar.desk.orders[before:] == [("seek", pytest.approx(1350, rel=0.02), "firefox")] and card.position() == pytest.approx(1350, rel=0.02)


def test_what_was_paused_long_ago_leaves_the_closed_bar_but_not_the_page(bar, monkeypatch):
    bar.put_on("free")
    bar._put(facts(track=VIDEO))
    bar._put(facts(track=replace(VIDEO, playing=False)))
    assert bar._playing_out()
    bar._played -= eb.PLAYED_FOR + 1
    bar._put(facts(track=replace(VIDEO, playing=False)))
    assert not bar._playing_out() and bar.music.track is not None


# ── alive while something plays ──

def picture(color):
    from PyQt6.QtGui import QColor, QImage
    image, kept = QImage(48, 48, QImage.Format.Format_RGB32), QBuffer()
    image.fill(QColor(color))
    image.save(kept, "PNG")
    return bytes(kept.data())


def dance(bars, louds):
    bars._meter.level = iter(louds).__next__
    for at in range(len(louds)):
        bars.step(at * 0.04)


def test_what_plays_moves_the_bars_in_the_colour_of_its_cover(bar, monkeypatch):
    monkeypatch.setattr(bar_parts.bar_pc, "WINDOWS", True)  # only Windows tells how loud the PC sounds
    bars = bar._bars
    bar.set_state("LISTENING")
    bar._put(facts(track=SONG, picture=picture("#1030c0")))
    dance(bars, [0.5, 0.1] * 20)
    assert max(bars.heights) > 0.3
    assert bars.color().blue() > bars.color().red() + 40 and bars.color().lightnessF() > 0.55  # its colour, bright enough to be seen
    dance(bars, [0.0] * 40)  # it plays, but nothing sounds
    assert max(bars.heights) == 0
    bar._put(facts(track=replace(SONG, playing=False)))
    assert bars.song is None


def test_where_the_sound_cannot_be_measured_they_wave_while_it_plays(bar, monkeypatch):
    monkeypatch.setattr(bar_parts.bar_pc, "WINDOWS", False)
    bar._put(facts(track=SONG))
    dance(bar._bars, [0.0] * 20)
    assert 0.1 < max(bar._bars.heights) < 0.7
    bar._put(facts(track=replace(SONG, playing=False)))
    dance(bar._bars, [0.0] * 40)
    assert max(bar._bars.heights) == 0


def test_soft_and_flat_music_dances_as_much_as_a_loud_one():
    for loud in (0.04, 0.9):
        beat = bar_parts.Beat()
        for _ in range(200):
            low, high = beat.feel(loud * 0.7), beat.feel(loud)
        assert high > 0.8 and low < 0.45 and beat.feel(0.0) == 0


def test_her_voice_and_his_go_over_the_music(bar, monkeypatch):
    bar._put(facts(track=SONG))
    bar.set_state("SPEAKING")
    assert bar._bars.color() == bar_parts.accent()
    bar.set_state("LISTENING")
    monkeypatch.setattr(bar_parts, "_his_voice", lambda: 0.8)
    dance(bar._bars, [0.0] * 6)
    assert max(bar._bars.heights) > 0.4 and bar._bars.color() == bar_parts.TEXT


@pytest.mark.parametrize("look", ("black", "glass", "light"))
@pytest.mark.parametrize("cover", ("#000000", "#ffffff", "#808080", "#0a0a30", "#ffef40"))
def test_the_colour_of_any_cover_can_be_read(app, look, cover):
    bar_parts.wear(look)
    try:
        found = bar_parts.lively(bar_parts.squared(picture(cover), 24, 1.0))
        assert found.lightnessF() < 0.5 if look == "light" else found.lightnessF() > 0.55
    finally:
        bar_parts.wear("black")


@pytest.mark.parametrize("edge", eb.EDGES)
def test_how_far_it_goes_is_drawn_only_in_the_small_player(bar, edge, monkeypatch):
    """Stuck to an edge the owner did not like that line (2026-12-28)."""
    monkeypatch.setattr(eb.time, "strftime", lambda _: "22:39")
    bar.put_on(edge)
    bar._put(facts(track=VIDEO))
    at = lambda position: (bar._put(facts(track=replace(VIDEO, playing=False, position=position))), bar.grab().toImage())[1]
    assert (at(100) != at(2000)) is (edge == "free")


def test_words_next_to_a_standing_bar_are_on_its_own_colour(bar):
    bar.put_on("left")
    bar._put(facts(track=SONG, picture=picture("#ff2010")))
    bar.tell("bell", "Dentista")
    settle(bar, lambda: bar._drop == 1)
    place = bar._bubble()
    assert bar.grab().toImage().pixelColor(round(place.right() - 30), round(place.center().y())) == bar_parts.PANEL


def test_the_name_of_what_plays_comes_when_the_mouse_stays(bar):
    bar._put(facts(track=SONG))
    bar.enterEvent(None)
    assert bar._wonder.isActive() and bar._notice is None  # passing by says nothing
    bar._wonder.timeout.emit()
    assert bar._notice == ("note", "Nightcall de Kavinsky")
    bar.leaveEvent(None)
    assert not bar._wonder.isActive()
    settle(bar, lambda: bar._drop == 0)
    assert bar._notice is None
    bar.tell("bell", "Dentista")
    bar.enterEvent(None)
    bar._wonder.timeout.emit()
    assert bar._notice == ("bell", "Dentista")  # what matters is not covered


# ── the small player ──

def on_line(bar, part):
    line = bar._line()
    return QPoint(round(line.left() + line.width() * part), round(line.center().y()))


def test_the_line_of_the_small_player_is_dragged(bar):
    bar.put_on("free")
    bar._put(facts(track=VIDEO))
    settle(bar, lambda: bar._wide == eb.PLAYER)
    before, place = len(bar.desk.orders), QPointF(bar._at)
    QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=on_line(bar, 0.2))
    QTest.mouseMove(bar, on_line(bar, 0.5))
    bar.grab()
    assert len(bar.desk.orders) == before
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=on_line(bar, 0.5))
    assert bar.desk.orders[before:] == [("seek", pytest.approx(1350, rel=0.02), "firefox")]
    assert bar._at == place and not bar.opened and bar._to is None


def test_a_line_that_cannot_be_moved_is_only_part_of_the_bar(bar):
    bar.put_on("free")
    bar._put(facts(track=replace(VIDEO, can=("play", "pause"))))
    settle(bar, lambda: bar._wide == eb.PLAYER)
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=on_line(bar, 0.5))
    assert bar.opened


def test_a_long_title_runs_once_and_a_short_one_stays(bar, monkeypatch):
    monkeypatch.setattr(bar, "_lasts", lambda ms: ms)
    bar.put_on("free")
    bar._put(facts(track=VIDEO))
    assert not bar._runner.isActive()
    bar._put(facts(track=replace(VIDEO, title="Cómo se construye un puente colgante de dos kilómetros sobre el mar")))
    assert bar._runner.isActive()
    bar.grab()
    bar._ran -= 60
    bar._run_title()
    assert not bar._runner.isActive()
    bar.enterEvent(None)  # he wants to read it again
    assert bar._runner.isActive()
    monkeypatch.setattr(bar, "_lasts", lambda ms: 0)  # a PC without animations
    bar._ran -= 60
    bar._run_title()
    bar.enterEvent(None)
    assert not bar._runner.isActive()


# ── how it goes from a place to another, and the right button ──

@pytest.mark.parametrize("edge", eb.EDGES)
@pytest.mark.parametrize("before", eb.EDGES)
def test_it_slides_into_its_new_place_instead_of_jumping(bar, monkeypatch, before, edge):
    bar.put_on(before)
    monkeypatch.setattr(bar, "_lasts", lambda ms: 60_000)
    bar.put_on(edge)
    if edge == before:
        assert bar._slide.state() != bar._slide.State.Running
        return
    first, last, room = bar._shape(), bar._closed_box(), QRectF(bar.rect())
    assert first != last and room.contains(first) and there(bar) == [] and not bar._bars.isVisible()
    touches = {"top": first.top() == last.top(), "bottom": first.bottom() == last.bottom(), "left": first.left() == last.left(),
               "right": first.right() == last.right(), "free": True}
    assert touches[edge]  # it never comes off the edge it is stuck to
    bar.grab()
    bar._slip_by(1.0)
    assert bar._shape() == last and bar._bars.isVisible()


def test_without_animations_it_is_at_once_whole_in_its_place(bar):
    for edge in ("left", "bottom", "free", "right", "top"):
        bar.put_on(edge)
        assert bar._shape() == bar._closed_box() and bar._bars.isVisible()


def test_the_right_button_puts_it_anywhere_and_changes_its_look(bar, asked):
    menu = bar.menu()
    words = {action.text(): action for action in menu.actions()}
    assert words["Arriba"].isChecked() and not words["Suelta"].isChecked()
    words["A la izquierda"].trigger()
    assert bar.edge == "left"
    looks = {action.text(): action for action in words["Aspecto"].menu().actions()}
    assert looks["Negro"].isChecked()
    looks["Claro"].trigger()
    assert ("wear", "light") in bar.desk.orders and bar_parts.worn == "light"
    words["Silenciar a Eris"].trigger()
    assert "Activar la voz de Eris" in [action.text() for action in bar.menu().actions()]


def test_while_the_menu_is_open_the_bar_stays(bar, monkeypatch):
    bar.open_up()
    settle(bar, lambda: bar._part == 1)
    monkeypatch.setattr(eb.QCursor, "pos", lambda: QPoint(5, 2000))
    QApplication.sendEvent(bar, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(400, 20), bar.mapToGlobal(QPoint(400, 20))))
    assert bar._menu.isVisible()
    bar._each_moment()
    bar._left_at = 0 if bar._left_at else None
    bar._each_moment()
    assert bar.opened
    bar._menu.close()
    settle(bar, lambda: not bar._held)
    assert not bar._held


def job(key="image", who="Imagen", what="un gato con sombrero", stop=True):
    return {"key": key, "who": who, "what": what, "drawing": "image", "since": time.time() - 130, "stop": stop}


def test_the_jobs_make_room_on_the_first_page_and_only_there(bar):
    bar.open_up()
    plain = eb.HEAD + eb.FOOT + eb.PAGES["home"][2]
    assert bar._tall == plain
    bar._put(facts(jobs=[job(), job("ai", "Claude Code", "ERIS", False)]))
    assert bar._tall == plain + 54 <= eb.TALLEST
    assert [chip.button.isHidden() for chip in bar.jobs.chips] == [False, True]
    bar.turn_to("files")
    assert bar._tall == eb.HEAD + eb.FOOT + eb.PAGES["files"][2]
    bar.turn_to("home")
    assert bar._tall == plain + 54
    bar._put(facts(jobs=[]))
    assert bar._tall == plain and not bar.jobs.chips


def test_a_job_is_stopped_once_from_its_button(bar):
    bar.open_up()
    bar._put(facts(jobs=[job()]))
    chip = bar.jobs.chips[0]
    QTest.mouseClick(chip.button, Qt.MouseButton.LeftButton)
    assert ("bring", "stopped") in bar.desk.orders and chip.stopping and chip.button.isHidden()
    bar._put(facts(jobs=[job()]))  # still ending
    assert bar.jobs.chips[0].stopping and bar.jobs.chips[0].button.isHidden()
    bar._put(facts(jobs=[job(), job("clip", "Clip", "Grabando la pantalla")]))
    assert [c.stopping for c in bar.jobs.chips] == [True, False]
    bar._put({"stopped": "Paré la imagen."})
    assert bar._notice[-1] == "Paré la imagen."


def test_more_jobs_than_fit_are_told_together(bar):
    bar.jobs.put([job(str(n), f"Trabajo {n}") for n in range(5)])
    assert [c.job["who"] for c in bar.jobs.chips] == ["Trabajo 0", "Trabajo 1", "Y 3 más"]
    assert not bar.jobs.chips[2].job["stop"] and "Trabajo 4" in bar.jobs.chips[2].toolTip()
    edges = [(c.x(), c.geometry().right()) for c in bar.jobs.chips]
    assert edges[0][0] == 0 and edges[2][1] == eb.INNER - 1 and all(a[1] < b[0] for a, b in zip(edges, edges[1:]))


def test_the_closed_bar_tells_the_job_when_the_mouse_rests_on_it(bar):
    bar._over = True
    bar._put(facts(jobs=[job()]))
    bar._name_song()
    assert bar._notice[-1] == "Imagen: un gato con sombrero"
    bar._notice = ()
    bar._put(facts(jobs=[job(), job("gpt", "GPT", "una página")]))
    bar._name_song()
    assert bar._notice[-1] == "2 trabajos en curso"


@pytest.mark.parametrize("edge", ["top", "left", "free"])
def test_a_silenced_microphone_and_a_job_are_seen_on_the_closed_bar(bar, edge):
    bar.put_on(edge)
    for song in (None, SONG):
        bar._put(facts(track=song, mic={"muted": False}, jobs=[]))
        before = bar.grab().toImage()
        bar._put(facts(track=song, mic={"muted": True}, jobs=[]))
        silent = bar.grab().toImage()
        bar._put(facts(track=song, mic={"muted": False}, jobs=[job()]))
        assert before != silent and before != bar.grab().toImage()


def test_the_shortcut_shows_on_the_bar_which_way_it_went(bar):
    eb.heard("[MICRÓFONO] " + eb.mic_mute.SILENCED)
    assert bar._notice == ("mic_off", eb.mic_mute.SILENCED)
    eb.heard("[MICRÓFONO] " + eb.mic_mute.OPEN)
    assert bar._notice[0] == "mic"


def test_the_microphone_is_silenced_from_the_bar_and_it_says_so(bar):
    bar.open_up()
    bar._put(facts(mic=None))
    assert bar._ear.isHidden() and bar.controls.load.button.isHidden()
    bar._put(facts(mic={"muted": False}))
    for button in (bar._ear, bar.controls.load.button):
        bar.desk.orders.clear()
        button.click()
        assert bar.desk.orders == [("bring", "mic_now")]
    bar._put({"mic_now": eb.mic_mute.SILENCED})
    assert bar._notice[-2:] == ("mic_off", "Nadie te oye, Eris tampoco")
    bar._put({"mic_now": eb.mic_mute.OPEN})
    assert bar._notice[-2:] == ("mic", "Ya te oyen")
    said = [a.text() for a in bar.menu().actions()]
    assert "Silenciar el micrófono" in said
    bar._put(facts(mic={"muted": True}))
    assert "Activar el micrófono" in [a.text() for a in bar.menu().actions()] and "Activar" in bar._ear.toolTip()
