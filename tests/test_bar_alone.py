"""Eris only as the bar: no window, and everything of hers reached from it (S10-S11 of odd/tasks/eris-bar.md)."""
import json
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

import ui  # noqa: F401  (Qt setup used by the other GUI tests)
from core import bar_desk
from gui.widgets import bar_parts, bar_self, eris_bar as eb, quick_menu
from gui.widgets.orb import NoOrb


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Desk:
    def __init__(self, *_):
        self.open, self.orders = False, []
        self.page, self.month, self.wanted = "home", None, []

    def start(self): pass
    def stop(self): pass
    def look_now(self): pass
    def do(self, work, *args): self.orders.append((work.__name__, *args))
    do_last = do
    def bring(self, name, look): self.orders.append(("bring", name))
    def set_brightness(self, level): pass


class Orb(QWidget):
    """The big orb without its browser."""
    made = []

    def __init__(self, *_a, **_k):
        super().__init__()
        self._state, self.wheel_callback = "IDLE", None
        Orb.made.append(self)

    def set_state(self, state): self._state = state
    def set_paused(self, paused): pass
    def set_audio_level(self, level): pass


@pytest.fixture
def her(app, monkeypatch, tmp_path):
    """Her settings, in a file of this test, and what the bar asked for."""
    from core import eris_body
    from gui.widgets import main_window
    from memory import config_manager
    path = tmp_path / "api_keys.json"
    path.write_text(json.dumps({"floating_visual": "bar", "central_visual": "bar", "gemini_api_key": "g"}), encoding="utf-8")
    read = lambda: json.loads(path.read_text("utf-8"))  # noqa: E731
    monkeypatch.setattr(config_manager, "CONFIG_FILE", path)
    monkeypatch.setattr(config_manager, "ensure_config_dir", lambda: None)
    monkeypatch.setattr(bar_desk, "config", read)
    monkeypatch.setattr(bar_desk, "Desk", type("OneDesk", (Desk,), {"_safe": staticmethod(bar_desk.Desk._safe)}))
    monkeypatch.setattr(main_window.MainWindow, "_central_visual_cfg", lambda self, key="central_visual", default="orb": read().get(key, default))
    monkeypatch.setattr(main_window, "WebGLOrb", Orb)
    monkeypatch.setattr(eris_body, "floating", lambda: False)
    monkeypatch.setattr(eris_body, "float_window", lambda on: None)
    monkeypatch.setattr(eb, "PLACE", tmp_path / "bar.json")
    monkeypatch.setattr(eb, "_bar", None)
    monkeypatch.setattr(eb.ErisBar, "_lasts", lambda self, ms: 0)
    monkeypatch.setattr(quick_menu, "_actions", dict(quick_menu._DEFAULTS))
    Orb.made = []

    def keep(**new):
        path.write_text(json.dumps({**read(), **new}), encoding="utf-8")
        return read()
    yield SimpleNamespace(read=read, keep=keep, path=path)
    if eb._bar is not None:
        eb._bar.hide_bar()
        eb._bar.deleteLater()
    bar_parts.wear("black")


@pytest.fixture
def window(her):
    from gui.widgets.floating import FloatingOrb
    from gui.widgets.main_window import MainWindow
    orb = FloatingOrb(asleep=True)
    made = MainWindow(float_orb=orb)
    made._sync_small_orb()
    yield made
    if made._settings_open is not None:
        made._settings_open.reject()
    made._float_orb = None  # nothing comes to take the place of the window
    made.hide()
    made._tray.hide()
    made.deleteLater()
    orb.hide()
    orb.deleteLater()


@pytest.mark.parametrize("central,floating,alone", [("bar", "bar", True), ("orb", "bar", False), ("bar", "orb", False), (None, None, False)])
def test_she_is_alone_only_when_both_places_are_the_bar(monkeypatch, central, floating, alone):
    monkeypatch.setattr(bar_desk, "config", lambda: {"central_visual": central, "floating_visual": floating})
    assert bar_desk.alone() is alone


# ── no window ──

def test_only_the_bar_appears_and_no_orb_is_made(window):
    assert not window.isVisible() and eb.current().isVisible()
    assert Orb.made == [] and isinstance(window._orb, NoOrb) and isinstance(window._float_orb._orb, NoOrb)


def test_what_used_to_open_the_window_opens_the_bar(window):
    from PyQt6.QtWidgets import QSystemTrayIcon
    bar = eb.current()
    for ask in (window.show_main, window._toggle_mute, lambda: window._on_tray_activated(QSystemTrayIcon.ActivationReason.Trigger)):
        ask()
        assert bar.opened and not window.isVisible()
        window.put_away()
        assert not bar.opened and not window.isMinimized()


def test_the_tray_says_what_it_opens(window, her):
    menu = window._tray.contextMenu()
    menu.aboutToShow.emit()
    assert menu.actions()[0].text() == "Abrir la barra"
    her.keep(central_visual="orb", floating_visual="orb")
    menu.aboutToShow.emit()
    assert menu.actions()[0].text() == "Mostrar ERIS"


def test_choosing_another_look_brings_the_window_and_the_bar_sends_it_away(window, her):
    window._on_config_saved(her.keep(central_visual="orb", floating_visual="orb"))
    assert window.isVisible() and eb.current() is None
    assert Orb.made == [window._orb] and window._orb.isVisibleTo(window) and window._orb.wheel_callback == window.handle_orb_petal
    window._on_config_saved(her.keep(central_visual="bar", floating_visual="bar"))
    assert not window.isVisible() and eb.current().isVisible()


def test_the_orb_that_comes_later_knows_how_she_is(window, her):
    window._apply_state("THINKING")
    window._on_config_saved(her.keep(central_visual="orb", floating_visual="orb"))
    assert window._orb._state == "THINKING"


def test_the_small_orb_is_made_the_first_time_it_is_seen(app, monkeypatch):
    from gui.widgets import floating
    made = []

    class Sphere(NoOrb):
        def __init__(self, parent):
            super().__init__(parent)
            made.append(self)
    monkeypatch.setattr(floating.FloatingOrb, "_make_orb", lambda self: Sphere(self))
    orb = floating.FloatingOrb(asleep=True)
    orb.set_state("SPEAKING")
    assert made == []
    monkeypatch.setattr(floating, "NoOrb", type("Kept", (), {}))  # the kept place is only taken once
    orb._wake()
    assert made == [orb._orb] and orb._orb._state == "SPEAKING" and orb._orb.width() == orb.width()
    orb.deleteLater()


def test_the_3d_model_is_made_only_when_it_is_asked_for(window):
    assert window._vrm() is None
    avatar = SimpleNamespace(isVisible=lambda: False)
    window.make_vrm = lambda: avatar
    assert window._vrm() is avatar and window._vrm() is avatar
    window._vrm_avatar = None


# ── Settings, next to the bar ──

def test_settings_is_one_window_that_does_not_stop_the_rest(window, her, monkeypatch):
    from core import logging_setup
    monkeypatch.setattr(logging_setup, "API_CONFIG_PATH", her.path)
    window._open_settings()
    dialog = window._settings_open
    window._open_settings()
    assert window._settings_open is dialog and dialog.isVisible() and not dialog.isModal() and dialog.parent() is None
    window._apply_state("SPEAKING")
    assert dialog._bars.state == "SPEAKING"
    dialog.reject()
    assert window._settings_open is None


def test_the_bar_wears_what_settings_saved(window, her):
    bar = eb.current()
    bar.said(True, "Hola")
    window._on_config_saved(her.keep(bar_style="light"))
    assert bar_parts.worn == "light" and [words for _, words in bar.talk.said] == ["Hola"]


@pytest.mark.parametrize("name,method", [("settings", "_open_settings"), ("memories", "_open_memories"), ("bond", "_open_bond"),
                                         ("games", "_open_games"), ("updates", "_check_updates"), ("upload", "_prepare_upload"),
                                         ("quit", "_quit_app")])
def test_each_order_has_its_window(name, method):
    from gui.widgets.main_window import MainWindow
    done = []
    names = ("_open_settings", "_open_memories", "_open_bond", "_open_games", "_check_updates", "_prepare_upload", "_restart_app", "_quit_app")
    MainWindow.order(SimpleNamespace(**{n: lambda n=n: done.append(n) for n in names}), name)
    assert done == [method]


@pytest.mark.parametrize("starts", [True, False])
def test_restart_closes_her_only_when_someone_will_open_her_again(monkeypatch, starts):
    from core import code_sync
    from gui.widgets.main_window import MainWindow
    monkeypatch.setattr(code_sync, "restart", lambda: starts)
    done = []
    MainWindow._restart_app(SimpleNamespace(_quit_app=lambda coming_back: done.append(coming_back)))
    assert done == ([True] if starts else [])


@pytest.mark.parametrize("coming_back", [True, False])
def test_closing_eris_gives_his_microphone_back_but_a_restart_leaves_it_as_it_is(monkeypatch, coming_back):
    from core import mic_mute
    from gui.widgets import main_window
    done = []
    monkeypatch.setattr(mic_mute, "release", lambda: done.append("released"))
    monkeypatch.setattr(main_window.QApplication, "quit", lambda: done.append("quit"))
    window = SimpleNamespace(_save_geometry=lambda force: None, _shutdown_sig=SimpleNamespace(emit=lambda: None))
    main_window.MainWindow._quit_app(window, coming_back=coming_back)
    assert done == (["quit"] if coming_back else ["released", "quit"])


# ── her own page in the bar ──

@pytest.fixture
def page(window, monkeypatch):
    asked = []
    quick_menu._actions.update(order=lambda name: asked.append(name), switched=lambda key, on: asked.append((key, on)))
    bar = eb.current()
    bar.open_up()
    bar.turn_to("eris")
    return SimpleNamespace(bar=bar, asked=asked, tiles=bar.herself.tiles, ways=bar.herself.ways)


def test_the_page_is_the_last_tab_and_draws_what_the_desk_brings(page):
    assert list(eb.PAGES) == list(bar_desk.PAGES) and list(eb.PAGES)[-1] == "eris"
    page.bar._put({**page.bar.facts, "herself": {"feeling": "Contenta", "voice": "Eris", "brain": "Gemini Flash",
                                                 "switches": {"wake_word_mode": False, "voice_owner_only": True}}})
    assert not page.ways.switches["wake_word_mode"].isChecked() and page.ways.switches["voice_owner_only"].isChecked()
    page.bar.set_state("SPEAKING")
    assert page.bar.herself.her.state == "SPEAKING" and not page.bar.grab().isNull()


@pytest.mark.parametrize("name", ["settings", "memories", "bond", "games", "updates", "upload"])
def test_a_tile_opens_its_window_and_the_bar_makes_room(page, name):
    page.tiles[name].click()
    assert page.asked == [name] and not page.bar.opened


@pytest.mark.parametrize("name", ["restart", "quit"])
def test_what_closes_her_asks_for_a_second_press(page, name):
    page.tiles[name].click()
    assert page.asked == [] and page.tiles[name].text() == "¿Seguro?"
    page.bar.herself._forget()  # he thought better of it
    assert page.tiles[name].text() != "¿Seguro?"
    page.tiles[name].click()
    page.tiles[name].click()
    assert page.asked == [name]


def test_a_switch_is_saved_and_followed_at_once(page):
    page.ways.put({"wake_word_mode": True})
    page.ways.switches["wake_word_mode"].click()
    assert page.asked == [("wake_word_mode", False)] and ("set_switch", "wake_word_mode", False) in page.bar.desk.orders
    page.ways.put({"wake_word_mode": True})  # looked at before it was saved
    assert not page.ways.switches["wake_word_mode"].isChecked()


def test_the_whole_row_is_the_switch(page):
    was = page.ways.switches["cascade_barge_in"].isChecked()
    QTest.mouseClick(page.ways, Qt.MouseButton.LeftButton, pos=QPoint(20, 15 + 2 * 48))
    assert page.ways.switches["cascade_barge_in"].isChecked() is not was


def test_the_check_is_read_in_the_talk(page):
    page.tiles["check"].click()
    assert page.bar.page == "chat" and ("bring", "checked") in page.bar.desk.orders
    page.bar._put({"checked": "Todo anda"})
    assert page.bar.talk.said[-1] == (True, "Todo anda")


# ── behind the page ──

def test_what_the_page_says_of_her(her, monkeypatch):
    from core import emotional_core
    monkeypatch.setattr(emotional_core, "get_sentience", lambda: {"emotion": "joy", "label": "contenta", "intensity": 0.5})
    her.keep(tts_backend="elevenlabs", elevenlabs_voice_name="Eris", model_for_conversation="gemini-pro-latest", voice_owner_only=False)
    found = bar_desk.herself()
    assert (found["feeling"], found["voice"], found["brain"]) == ("Contenta", "Eris", "Gemini Pro")
    assert found["switches"] == {"wake_word_mode": True, "voice_owner_only": False, "cascade_barge_in": True, "proactive_voice_enabled": True}


def test_a_switch_changes_only_itself(her):
    bar_desk.set_switch("voice_owner_only", False)
    bar_desk.set_switch("gemini_api_key", True)  # not one of her switches
    assert her.read() == {"floating_visual": "bar", "central_visual": "bar", "gemini_api_key": "g", "voice_owner_only": False}


def test_a_switch_never_writes_over_settings_that_cannot_be_read(her):
    her.path.write_text("{ half", encoding="utf-8")
    with pytest.raises(OSError):
        bar_desk.set_switch("voice_owner_only", False)
    assert her.path.read_text("utf-8") == "{ half"


def test_the_name_switch_reaches_the_ears_at_once():
    from core.runtime.startup import StartupMixin
    host = SimpleNamespace(_wake_mode=True)
    StartupMixin._switched(host, "voice_owner_only", False)
    assert host._wake_mode is True
    StartupMixin._switched(host, "wake_word_mode", False)
    assert host._wake_mode is False


# ── asked by voice ──

@pytest.mark.parametrize("action,done", [("minimize", "away"), ("restore", "main"), ("show", "main"), ("hide", "away"), ("toggle", "away")])
def test_ui_control_goes_through_the_window_thread(action, done):
    from core.tool_dispatcher import ToolDispatcher
    seen = []
    win = SimpleNamespace(show_main=lambda: seen.append("main"), put_away=lambda: seen.append("away"))
    host = SimpleNamespace(ui=SimpleNamespace(_win=win, _marshal=lambda fn, *a: (seen.append("marshal"), fn(*a)), write_log=lambda t: None))
    ToolDispatcher._handle_ui_control(host, {"action": action})
    assert seen == ["marshal", done]


def test_she_opens_her_settings_and_her_page_by_voice(page):
    from actions.eris_bar import eris_bar
    assert "configuración" in eris_bar({"action": "settings"}).lower() and page.asked == ["settings"]
    page.bar.turn_to("home")
    assert "eris" in eris_bar({"action": "show", "page": "eris"}) and page.bar.page == "eris"


def test_every_drawing_of_the_page_exists():
    assert {drawing for _, drawing, _ in bar_self.HerselfPage.TILES} <= set(bar_parts._LINES)
    assert set(bar_self.HerselfPage.TIPS) == {name for name, _, _ in bar_self.HerselfPage.TILES}


# ── the voice chosen for Edge ──

@pytest.mark.parametrize("asked,saved,heard", [("", "es-MX-JorgeNeural", "es-MX-JorgeNeural"), (None, "default", ""),
                                               ("es-ES-ElviraNeural", "es-MX-JorgeNeural", "es-ES-ElviraNeural"), ("bark", "", "")])
def test_edge_speaks_with_the_voice_he_chose(monkeypatch, asked, saved, heard):
    import asyncio

    from core import tts_engine
    used = []

    async def edge(text, voice="", **_):
        used.append(voice)
        return b""
    monkeypatch.setattr(tts_engine, "_synthesize_edge", edge)
    monkeypatch.setattr(tts_engine, "get_config", lambda: {"tts_voice": saved})
    asyncio.run(tts_engine.synthesize("hola", backend="edge", voice=asked))
    assert used == [heard]
