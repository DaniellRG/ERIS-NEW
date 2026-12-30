"""One look at a time, always floating, and no big window (odd/tasks/eris-floating-looks.md)."""
import json
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QPoint, QPointF, QRect, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

import ui  # noqa: F401  (Qt setup used by the other GUI tests)
from core import bar_desk, eris_body, her_look
from gui.widgets import eris_bar, float_place, floating, look_menu
from gui.widgets.floating_face import SIZES, FloatingFace


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def her(monkeypatch, tmp_path):
    """Her settings in a file of this test, on a PC with the body installed but closed."""
    from memory import config_manager
    path = tmp_path / "api_keys.json"
    path.write_text(json.dumps({"central_visual": "face", "floating_visual": "face", "gemini_api_key": "g"}), encoding="utf-8")
    read = lambda: json.loads(path.read_text("utf-8"))  # noqa: E731
    monkeypatch.setattr(config_manager, "CONFIG_FILE", path)
    monkeypatch.setattr(config_manager, "ensure_config_dir", lambda: None)
    monkeypatch.setattr(bar_desk, "config", read)
    monkeypatch.setattr(eris_body, "installed", lambda: True)
    monkeypatch.setattr(eris_body, "float_window", lambda show: None)
    monkeypatch.setattr(float_place, "PLACES", tmp_path / "places.json")

    def keep(**new):
        path.write_text(json.dumps({**read(), **new}), encoding="utf-8")
    return SimpleNamespace(read=read, keep=keep)


# ── which one ──

@pytest.mark.parametrize("central,floats,look", [
    ("face", "orb", "face"), ("orb", "bar", "bar"), ("body", "body", "body"), ("orb", "orb", "orb"),
    (None, "bar", "bar"), ("vrm", "vrm", "orb"), (None, None, "orb"), ("nothing known", "orb", "orb")])
def test_an_older_file_with_two_looks_keeps_the_one_that_was_chosen(central, floats, look):
    assert her_look.picked({"central_visual": central, "floating_visual": floats}) == look


def test_the_two_settings_are_made_the_same_once(her, monkeypatch):
    her.keep(central_visual="face", floating_visual="orb")
    her_look.settle()
    assert her.read() == {"central_visual": "face", "floating_visual": "face", "gemini_api_key": "g"}
    monkeypatch.setattr(her_look, "wear", lambda look: pytest.fail("nothing to change"))
    her_look.settle()


def test_a_body_that_is_not_here_is_seen_as_the_orb_and_the_choice_is_kept(her, monkeypatch):
    her.keep(central_visual="body", floating_visual="body")
    monkeypatch.setattr(eris_body, "installed", lambda: False)
    her_look.settle()
    assert her_look.now() == "orb" and her.read()["central_visual"] == "body" and "body" not in her_look.offered()


# ── where she was left ──

SCREEN = QRect(0, 0, 1000, 800)


@pytest.mark.parametrize("middle,corner", [((500, 400), (440, 340)), ((0, 0), (-10, -10)), ((1000, 800), (890, 690))])
def test_what_is_seen_of_her_is_whole_on_the_screen(middle, corner):
    assert float_place.inside(QPoint(*middle), QRect(10, 10, 100, 100), SCREEN) == QPoint(*corner)


def test_she_comes_back_where_he_left_her(app):
    one, seen = QWidget(), QRect(10, 10, 50, 50)
    one.move(123, 77)
    float_place.keep(one, "orb", seen, unit=2)
    float_place.keep(one, "face", seen)
    one.move(0, 0)
    float_place.put(one, "orb", seen)
    assert (one.pos() - QPoint(123, 77)).manhattanLength() <= 2 and float_place.kept("orb")["unit"] == 2


@pytest.mark.parametrize("wrong", ["{", "[]", '{"face": 3}', '{"face": {"screen": "gone", "x": "a"}}'])
def test_a_place_that_cannot_be_read_is_the_usual_one(app, wrong):
    float_place.PLACES.write_text(wrong, encoding="utf-8")
    face = FloatingFace()
    face.show_float()
    assert face.screen().availableGeometry().contains(face.seen().translated(face.pos()))
    face.hide()


# ── her face on the desktop ──

@pytest.fixture
def face(app):
    made = FloatingFace()
    made.show_float()
    yield made
    made.hide()
    made.deleteLater()


def test_there_is_nothing_around_her_face(face):
    assert face.isWindow() and face.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert face.windowFlags() & Qt.WindowType.FramelessWindowHint and face.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    picture = face.grab().toImage()
    edge = [(x, y) for x in range(picture.width()) for y in (0, picture.height() - 1)]
    assert all(picture.pixelColor(x, y).alpha() == 0 for x, y in edge)
    middle = face.seen().center() * picture.devicePixelRatio()
    assert picture.pixelColor(middle).alpha() == 255


def test_a_click_touches_her_and_carrying_her_does_not(face):
    face.move(200, 200)
    grip = face.seen().center()
    QTest.mousePress(face, Qt.MouseButton.LeftButton, pos=grip)
    face.mouseMoveEvent(SimpleNamespace(buttons=lambda: Qt.MouseButton.LeftButton,
                                        globalPosition=lambda: QPointF(QPoint(200, 200) + grip + QPoint(60, -40))))
    assert face.pos() == QPoint(260, 160)
    QTest.mouseRelease(face, Qt.MouseButton.LeftButton, pos=grip)
    assert not face.life.feeling and float_place.kept("face")["screen"] == face.screen().name()
    QTest.mouseClick(face, Qt.MouseButton.LeftButton, pos=grip)
    assert face.life.feeling and face.pos() == QPoint(260, 160)


def test_two_clicks_write_to_her(face):
    wrote = []
    face.write_callback = lambda: wrote.append(1)
    QTest.mouseDClick(face, Qt.MouseButton.LeftButton, pos=face.seen().center())
    assert wrote == [1]


def test_the_wheel_changes_her_size_around_her_middle_and_it_is_kept(face):
    face.move(200, 200)
    before, middle = face.width(), face.pos() + face.seen().center()

    def turn(steps):
        at = QPointF(face.rect().center())
        face.wheelEvent(QWheelEvent(at, at, QPoint(), QPoint(0, 120 * steps), Qt.MouseButton.NoButton,
                                    Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
    turn(2)
    assert face.width() > before and (face.pos() + face.seen().center() - middle).manhattanLength() <= 3
    face.hide_float()  # before the moment of keeping it has come
    again = FloatingFace()
    assert again.width() == face.width()
    turn(200)
    assert face.unit == 4.0
    turn(-400)
    assert face.unit == 0.4


# ── the hidden window ──

class _Orb(QWidget):
    def __init__(self, *_a, **_k):
        super().__init__()
        self._state = "IDLE"

    def set_state(self, state): self._state = state
    def set_paused(self, paused): pass
    def set_audio_level(self, level): pass
    def set_emotional_color(self, *_): pass
    def set_wheel(self, *_): pass
    def sync_theme(self): pass


@pytest.fixture
def window(app, monkeypatch, her):
    from gui.widgets.main_window import MainWindow
    monkeypatch.setattr(floating, "WebGLOrb", _Orb)
    monkeypatch.setattr(eris_bar, "sync", lambda wanted, *_: None)
    monkeypatch.setattr(eris_body, "online", lambda: False)
    orb = floating.FloatingOrb(asleep=True)
    made = MainWindow(float_orb=orb)
    made._sync_look()
    yield made
    for one in (orb, made._float_face, getattr(made, "_quick_msg", None)):
        if one is not None:
            one.hide()
            one.deleteLater()
    made._tray.hide()
    made.deleteLater()


def _seen(window) -> list:
    return [name for name, one in (("window", window), ("orb", window._float_orb), ("face", window._float_face)) if one and one.isVisible()]


def test_the_big_window_never_appears_whatever_the_look(window):
    changed = []
    window.on_look_changed = lambda: changed.append(window.visual_mode())
    assert _seen(window) == ["face"]
    for look, seen in (("orb", ["orb"]), ("body", ["orb"]), ("face", ["face"]), ("bar", [])):  # her body is still opening
        window.wear_look(look)
        assert _seen(window) == seen and window.visual_mode() == look
        window.show_main()
        assert "window" not in _seen(window)
    assert len(changed) == 4


def test_saving_settings_shows_the_look_that_was_saved(window, her):
    her.keep(central_visual="orb", floating_visual="orb")
    window._on_config_saved(her.read())
    assert _seen(window) == ["orb"]


def test_out_of_sight_until_she_is_called(window):
    window.put_away()
    assert _seen(window) == []
    window._apply_state("SPEAKING")
    window._sync_look()  # her body answered, a setting changed...
    assert _seen(window) == []
    window.show_main()
    assert _seen(window) == ["face"] and window._float_face.expr == "talking"


def test_the_tray_hides_her_and_brings_her_back(window):
    menu = window._tray.contextMenu()
    first = menu.actions()[0]
    for words, seen in (("Esconder a Eris", []), ("Mostrar a Eris", ["face"])):
        menu.aboutToShow.emit()
        assert first.text() == words
        first.trigger()
        assert _seen(window) == seen


def test_her_expressions_go_to_the_face_and_nowhere_else(window):
    assert window.show_expression("happy") == "cara" and window._float_face.expr == "happy"
    window.wear_look("orb")
    assert window.show_expression("happy") == "orbe"


def _words(menu) -> list:
    return [a.text() for a in menu.actions() if not a.isSeparator()]


def test_her_menu_changes_the_look_and_the_size(window, monkeypatch):
    monkeypatch.setattr(her_look, "offered", lambda: ["bar", "orb", "face"])
    menu = look_menu.build(window)
    subs = {a.text(): a.menu() for a in menu.actions() if a.menu()}
    assert _words(subs["Apariencia"]) == ["Barra", "Orbe", "Cara"]
    assert [a.text() for a in subs["Apariencia"].actions() if a.isChecked()] == ["Cara"]
    assert [a.text() for a in subs["Tamaño"].actions() if a.isChecked()] == ["Normal"]
    subs["Tamaño"].actions()[2].trigger()
    assert window._float_face.unit == SIZES["large"]
    subs["Apariencia"].actions()[1].trigger()
    assert _seen(window) == ["orb"]
    assert "Tamaño" not in _words(look_menu.build(window))


def test_her_menu_silences_and_hides_her(window, monkeypatch):
    monkeypatch.setattr(look_menu, "_ON_WINDOWS", True)
    def press(words):
        menu = look_menu.build(window)
        next(a for a in menu.actions() if a.text() == words).trigger()
    press("Silenciar a Eris")
    assert window._muted
    press("Activar la voz de Eris")
    assert not window._muted
    press("Esconder a Eris")
    assert _seen(window) == []


def test_writing_to_her_opens_next_to_her_face(window):
    window._float_face.move(300, 250)
    window._wheel_chat()
    helmet = window._float_face.seen().translated(300, 250)
    assert abs(window._quick_msg.geometry().center().x() - helmet.center().x()) <= 2


def test_a_look_chosen_in_a_menu_is_not_undone_by_settings(window, monkeypatch):
    told = []
    window._settings_open = SimpleNamespace(wears=told.append, set_state=lambda state: None)
    window.wear_look("orb")
    window._settings_open = None
    assert told == ["orb"]


def test_a_look_that_cannot_be_kept_changes_nothing(window, monkeypatch):
    def busy(**_):
        raise OSError("busy")
    monkeypatch.setattr(bar_desk, "save", busy)
    window.wear_look("orb")
    assert _seen(window) == ["face"]


# ── asked aloud ──

def _ask(window, **parameters):
    from actions.eris_ui_control import eris_ui_control
    return eris_ui_control(parameters, SimpleNamespace(_win=window, _marshal=lambda do, *args: do(*args)))


def test_he_asks_her_for_another_look(window, monkeypatch):
    monkeypatch.setattr(her_look, "offered", lambda: ["bar", "orb", "face"])
    assert "orbe" in _ask(window, action="look", look="Orbe") and _seen(window) == ["orb"]
    assert "Ahora me ve como orbe" in _ask(window, action="look")
    assert _ask(window, action="look", look="cuerpo").startswith("Error") and _seen(window) == ["orb"]
    _ask(window, action="look", look="face")
    assert _seen(window) == ["face"]


@pytest.mark.parametrize("away,back", [("hide", "show"), ("minimize", "restore"), ("hide", "focus")])
def test_he_asks_her_to_hide_and_to_come_back(window, away, back):
    assert "escond" in _ask(window, action=away) and _seen(window) == []
    assert "vista" in _ask(window, action=back) and _seen(window) == ["face"]


@pytest.mark.parametrize("parameters", [{"action": "hide"}, {"action": "show"}, {"action": "look", "look": "orb"}])
def test_what_he_asks_is_done_in_the_thread_of_the_windows(window, parameters):
    from actions.eris_ui_control import eris_ui_control
    handed = []
    eris_ui_control(parameters, SimpleNamespace(_win=window, _marshal=lambda do, *args: handed.append(do)))
    assert len(handed) == 1 and _seen(window) == ["face"]


def test_from_a_phone_she_does_not_touch_the_screen_of_the_pc():
    from actions.eris_ui_control import eris_ui_control
    assert eris_ui_control({"action": "hide"}, SimpleNamespace()).startswith("Error")


@pytest.mark.parametrize("said", ["ponete la cara de robot", "Eris, escondete un rato", "cambiá tu apariencia al orbe", "volvé a mostrarte"])
def test_the_tool_is_offered_when_he_speaks_of_how_she_looks(said):
    from core.gemini_text_chat import _rank_tools
    assert "eris_ui_control" in [tool["name"] for tool in _rank_tools(said)[:15]]
