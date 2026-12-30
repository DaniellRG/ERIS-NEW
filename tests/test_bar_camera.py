"""The camera page of Eris's bar (gui/widgets/bar_camera.py): off until he presses, and off again when he leaves."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QBuffer, QByteArray, QPoint
from PyQt6.QtGui import QColor, QImage

from core import bar_desk, bar_find, bar_jobs, camera, screen_clip
from gui.widgets import bar_camera, eris_bar as eb
from tests.test_eris_bar import app, asked, bar, facts, job  # noqa: F401  (fixtures)

CAMS = [{"id": "a", "name": "Web Camera", "real": True}, {"id": "b", "name": "OBS Virtual Camera", "real": False}]
OFF = {"on": False, "ready": False, "who": [], "sees": False, "why": "", "cameras": CAMS, "last": "", "local": False, "name": "Web Camera"}
ON = {**OFF, "on": True, "ready": True, "who": ["page"]}
IDLE = {"recording": False}


def picture(wide=640, tall=360, color="#c04020") -> bytes:
    image, raw = QImage(wide, tall, QImage.Format.Format_RGB32), QByteArray()
    image.fill(QColor(color))
    buffer = QBuffer(raw)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "JPEG", 90)
    return bytes(raw)


@pytest.fixture
def page(bar, monkeypatch):
    live = {"frame": (0, b"")}
    monkeypatch.setattr(camera, "frame", lambda: live["frame"])
    bar.open_up()
    bar.turn_to("camera")
    bar.live = live
    tell(bar)
    bar.desk.orders.clear()
    return bar.camera


def tell(bar, state=OFF, record=IDLE, **chosen):
    bar._put(facts(camera=dict(state), chosen={**camera._USUAL, **chosen}, record=record, clip=record["recording"]))


def names(bar) -> list:
    return [order[1] if order[0] == "bring" else order[0] for order in bar.desk.orders]


def test_opening_the_page_turns_nothing_on(bar, page):
    assert names(bar) == []
    assert page.sight.words == "La cámara está apagada" and not page.sight.on.isHidden() and page.sight.off.isHidden()


def test_with_the_camera_off_the_shutter_only_turns_it_on(bar, page):
    page.shutter.click()
    assert names(bar) == ["camera_ready"] and page.busy and page.sight.count == 0
    page.shutter.click()  # it has not ended
    assert names(bar) == ["camera_ready"]
    bar._put({"camera_ready": ""})
    tell(bar, ON)
    assert not page.busy and page.shutter.ready and page.sight.tag == "En vivo"


def test_why_it_did_not_turn_on_is_written_on_the_page(bar, page):
    page.sight.on.click()
    bar._put({"camera_ready": "Otro programa está usando la cámara"})
    assert page._hint("photo") == "Otro programa está usando la cámara" and not page.busy


def test_a_photo_counts_three_and_can_be_cancelled(bar, page):
    tell(bar, ON)
    page.shutter.click()
    assert page.sight.count == 3 and page.waits() and names(bar) == []
    page.shutter.click()
    assert page.sight.count == 0 and not page.waits() and names(bar) == []
    page.shutter.click()
    for _ in range(3):
        page._count_down()
    assert names(bar) == ["photo"] and page.sight.count == 0 and page.sight.flash > 0
    bar._put({"photo": {"status": "saved", "path": "x.jpg"}})
    assert "guardada" in page._hint("photo")


def test_without_the_count_the_photo_is_at_once(bar, page):
    tell(bar, ON, timer=False)
    page.shutter.click()
    assert names(bar) == ["photo"]


def test_the_count_ends_when_he_leaves(bar, page):
    tell(bar, ON)
    page.shutter.click()
    bar.close_up()
    assert page.sight.count == 0 and not page._counting.isActive() and names(bar) == ["let_go"]


@pytest.mark.parametrize("leave", [lambda bar: bar.turn_to("home"), lambda bar: bar.close_up()])
def test_leaving_the_page_lets_the_camera_go(bar, page, leave):
    tell(bar, ON)
    leave(bar)
    assert ("let_go", "page") in bar.desk.orders and page.sight.image.isNull()


@pytest.mark.parametrize("mode, chosen, how", [
    ("video", {"voice": False}, {"mode": "camera", "voice": False}),
    ("screen", {}, {"mode": "screen"}),
    ("game", {"corner": True}, {"mode": "game", "voice": True, "corner": True})])
def test_each_way_of_recording(bar, page, monkeypatch, mode, chosen, how):
    if mode not in page.ways:
        pytest.skip("only on Windows")
    asked_for = []
    page.asked.connect(lambda name, value: asked_for.append((name, value)))
    tell(bar, ON, mode=mode, timer=False, **chosen)
    page.shutter.click()
    assert asked_for == [("record", how)] and "recorded" in names(bar)
    assert bar.opened == (mode == "video")  # it would be in the picture


def test_while_it_records_the_button_stops_it(bar, page):
    tell(bar, {**ON, "who": ["clip", "page"]}, {"recording": True, "seconds": 42, "mode": "camera", "camera": True})
    assert page.shutter.kind == "stop" and page.sight.tag.startswith("Grabando 0:4") and page.sight.off.isHidden()
    assert not any(way.isEnabled() for way in page.ways.values())
    page.shutter.click()
    assert names(bar) == ["recorded"]
    bar._put({"recorded": {"status": "saved", "path": "x.mp4", "seconds": 42}})
    assert "guardado" in page._hint("video")


def test_a_clip_that_could_not_begin_is_told_with_the_bar_closed(bar, page):
    bar.close_up()
    bar._put({"recorded": {"status": "error", "why": "ffmpeg no pudo grabar"}})
    assert bar._notice == ("camera", "Ffmpeg no pudo grabar")


def test_a_way_without_camera_turns_it_off(bar, page):
    if "screen" not in page.ways:
        pytest.skip("only on Windows")
    tell(bar, ON)
    page.ways["screen"].click()
    assert names(bar) == ["prefer", "let_go"] and ("prefer", "mode", "screen") in bar.desk.orders


def test_what_he_prefers_is_kept(bar, page):
    page.chips["mirror"].click()
    assert bar.desk.orders == [("prefer", "mirror", False)] and page.sight.mirror is False


def test_he_lets_her_see_and_takes_it_back(bar, page):
    page.sees.click()
    assert names(bar) == ["camera_ready"] and page.busy
    bar._put({"camera_ready": ""})
    tell(bar, {**ON, "who": ["see"], "sees": True})
    assert page.sees.isChecked()
    page.sight.off.click()
    assert names(bar)[-1] == "turn_off"
    tell(bar)
    assert not page.sees.isChecked()


def test_the_other_camera(bar, page):
    tell(bar, ON)
    chosen = []
    page.asked.connect(lambda name, value: chosen.append((name, value)))
    page.sight.other.click()
    assert chosen == [("switch", "b")]
    page.done()
    tell(bar, {**ON, "cameras": CAMS[:1]})
    assert page.sight.other.isHidden()


def test_without_a_camera_there_is_nothing_to_press(bar, page):
    tell(bar, {**OFF, "cameras": [], "name": ""})
    assert page.sight.words == camera.NONE and page.sight.on.isHidden()
    assert not page.shutter.isEnabled() and not page.sees.isEnabled()


def test_what_the_camera_sees_is_drawn_like_a_mirror(bar, page):
    tell(bar, ON, mirror=True)
    image = QImage(640, 360, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    for x in range(200):
        for y in range(120, 240):
            image.setPixelColor(x, y, QColor("black"))
    raw = QByteArray()
    buffer = QBuffer(raw)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "JPEG", 95)
    bar.live["frame"] = (7, bytes(raw))
    assert page.sight.look() and not page.sight.look()  # the same picture is not read twice
    drawn = page.sight.grab().toImage()
    ratio, middle = drawn.devicePixelRatio(), drawn.height() // 2
    left, right = drawn.pixelColor(round(50 * ratio), middle), drawn.pixelColor(drawn.width() - round(50 * ratio), middle)
    assert left.lightness() > 200 and right.lightness() < 60


def test_a_big_picture_is_read_as_small_as_it_is_drawn(app):
    small = bar_camera.shown(picture(1920, 1080), 423, 238)
    assert small.height() == 238 and 422 <= small.width() <= 424
    assert bar_camera.shown(b"not a picture", 423, 238).isNull()


def test_posing_far_from_the_mouse_does_not_close_it_at_once(bar, page, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(eb.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(eb.QCursor, "pos", lambda: QPoint(5, 5000))
    tell(bar, ON)
    bar._each_moment()
    clock[0] += 5
    bar._each_moment()
    assert bar.opened
    clock[0] += 6
    bar._each_moment()
    assert not bar.opened


def test_the_closed_bar_shows_that_the_camera_is_on(bar, monkeypatch):
    drawn = []
    monkeypatch.setattr(eb, "icon", lambda p, name, box, color, width=1.7: drawn.append(name))
    for edge in eb.EDGES:
        bar.put_on(edge)
        for on in (False, True):
            drawn.clear()
            bar._put(facts(camera={"on": on, "who": ["see"], "sees": on}, jobs=[job()]))
            bar.grab()
            assert ("camera" in drawn) is on, edge


def test_the_menu_turns_it_off(bar):
    words = lambda: [action.text() for action in bar.menu().actions()]
    assert "Apagar la cámara" not in words()
    bar._put(facts(camera={"on": True, "who": ["see"], "sees": True}))
    next(action for action in bar.menu().actions() if action.text() == "Apagar la cámara").trigger()
    assert bar.desk.orders[-1] == ("turn_off",)


def test_whatever_breaks_is_told_and_the_page_goes_on(bar, page):
    def broken():
        raise OSError("disk")
    assert eb._tried(broken) == {"status": "error", "why": "No pude: OSError"}
    assert eb._tried(lambda: "")["why"] == "" and eb._tried(lambda: {"status": "saved"}) == {"status": "saved"}


# ── what the desk brings ──

def test_the_desk_only_looks_at_the_cameras_on_their_page(monkeypatch):
    whole, let = [], []
    monkeypatch.setattr(camera, "state", lambda whole=True: seen.append(whole) or {"on": False, "who": [], "sees": False})
    monkeypatch.setattr(camera, "let_go", let.append)
    seen = whole
    desk = bar_desk.Desk(lambda found: None)
    desk.facts()
    assert whole == [False] and let == ["page"]  # a camera left on by a page nobody sees goes off
    desk.open, desk.page = True, "camera"
    monkeypatch.setattr(desk, "_sky_now", lambda: None)
    found = desk.facts()
    assert whole == [False, True] and let == ["page"] and {"chosen", "record"} <= found.keys()


def test_the_state_of_a_closed_page_does_not_list_cameras(monkeypatch):
    monkeypatch.setattr(camera, "cameras", lambda fresh=False: pytest.fail("not now"))
    assert camera.state(whole=False) == {"on": False, "who": [], "sees": False}


def test_the_job_says_what_is_being_recorded(monkeypatch):
    for mode, words in (("screen", "la pantalla"), ("game", "el juego"), ("camera", "con la cámara")):
        monkeypatch.setattr(screen_clip, "status", lambda mode=mode: {"recording": True, "seconds": 3, "mode": mode, "max_minutes": 10})
        assert bar_jobs._clip()[0]["what"].startswith(words)


def test_he_finds_it_by_its_name():
    assert any(offer.kind == "page" and offer.what == "camera" for offer in bar_find.find("camara", (), ()))
