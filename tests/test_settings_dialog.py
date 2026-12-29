"""Settings, dressed like her bar (S5 of odd/tasks/eris-ui-memory.md, S9 of odd/tasks/eris-bar.md)."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLabel, QLineEdit


@pytest.fixture(scope="module")
def app():
    import ui  # noqa: F401  (imports QtWebEngine, which must precede QApplication)
    return QApplication.instance() or QApplication([])


@pytest.fixture
def opened(app, monkeypatch, tmp_path):
    """Open Settings over a file of this test: ``opened(tts_backend="edge")``."""
    from core import bar_desk, eris_autostart, eris_body, logging_setup, ollama_autostart
    from gui.styles import C
    from gui.widgets import bar_parts
    from gui.widgets.settings import SettingsDialog
    path = tmp_path / "api_keys.json"
    monkeypatch.setattr(logging_setup, "API_CONFIG_PATH", path)
    monkeypatch.setattr(ollama_autostart, "apply_autostart", lambda on: None)
    monkeypatch.setattr(eris_autostart, "apply", lambda on: None)
    monkeypatch.setattr(eris_body, "installed", lambda: True)
    monkeypatch.setattr(bar_desk, "config", lambda: json.loads(path.read_text("utf-8")))
    theme, made = C.get_theme(), []

    def open_it(**saved):
        path.write_text(json.dumps(saved), encoding="utf-8")
        made.append(SettingsDialog())
        made[-1].path = path
        return made[-1]
    yield open_it
    for dialog in made:
        dialog.deleteLater()
    bar_parts.wear("black")
    C.set_theme(theme)


@pytest.fixture
def dlg(opened):
    return opened()


def kept(dialog) -> dict:
    return json.loads(dialog.path.read_text("utf-8"))


# ── the window ──

def test_bar_notice_preferences_are_opt_in_and_only_store_choices(opened, monkeypatch):
    from gui.widgets import settings
    monkeypatch.setattr(settings, "_IS_WIN", True)
    dialog = opened()
    group = dialog._notices
    assert group.values() == dict(bar_notices=False, bar_notice_names_only=True, bar_notice_apps={})
    group.enabled.setChecked(True)
    assert not group.values()["bar_notices"]
    from PyQt6.QtWidgets import QListWidget
    group._fill([("Chat", "chat.id"), ("Correo", "mail.id")])
    listing = group.findChild(QListWidget)
    listing.item(0).setCheckState(Qt.CheckState.Checked)
    group.findChild(QLineEdit).setText("correo")
    assert listing.item(0).isHidden() and not listing.item(1).isHidden()
    dialog._save_impl()
    cfg = kept(dialog)
    assert cfg["bar_notices"] and cfg["bar_notice_names_only"]
    assert cfg["bar_notice_apps"] == {"chat.id": "Chat"}
    monkeypatch.setattr(settings, "_IS_WIN", False)
    assert opened()._notices is None


def test_live_dialog_is_the_gui_widgets_one(app):
    import ui
    from gui.widgets.settings import SettingsDialog
    assert ui.SettingsDialog is SettingsDialog


def test_dialog_is_frameless_with_its_own_header(dlg):
    assert dlg.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert dlg._title_label.text() == "Configuración"


def test_dialog_fits_the_screen_it_opens_on(dlg):
    avail = dlg.screen().availableGeometry()
    assert dlg.width() <= avail.width()
    assert dlg.height() <= avail.height()


def test_footer_buttons_are_spanish(dlg):
    assert dlg._save_btn.text() == "Guardar cambios"
    assert dlg._cancel_btn.text() == "Cancelar"


def test_sidebar_lists_every_section_in_spanish(dlg):
    assert [b.text() for b in dlg._side_btns] == [
        "Apariencia", "Voz", "Oído", "Comportamiento", "Cerebro", "Servicios", "Memoria", "Esta PC", "Sistema"]


def test_switching_section_updates_view_and_subtitle(dlg):
    dlg._switch_section(1)
    assert dlg._section_widgets[1].isVisibleTo(dlg)
    assert not dlg._section_widgets[0].isVisibleTo(dlg)
    assert dlg._side_btns[1].isChecked()
    assert dlg._name_label.text() == "Voz" and dlg._subtitle_label.text() == dlg.SECTIONS[1][2]


def test_status_messages_drop_the_old_diamond_markers(dlg):
    dlg._status_bar.setText("◆  VOICE TEST: synthesizing sample...  ◆")
    assert dlg._status_bar.text() == "VOICE TEST: synthesizing sample..."
    assert isinstance(dlg._status_bar, QLabel)


def test_keys_are_masked_until_the_eye_is_pressed(dlg):
    for field in (dlg._api_key, dlg._groq_key, dlg._openrouter_key, dlg._cerebras_key, dlg._weather_key, dlg._spotify_secret):
        assert field.entry.echoMode() == QLineEdit.EchoMode.Password
    dlg._api_key.findChild(type(dlg._close_btn)).click()
    assert dlg._api_key.entry.echoMode() == QLineEdit.EchoMode.Normal


# ── the look of the bar ──

@pytest.mark.parametrize("look", ["black", "glass", "light"])
def test_it_wears_the_look_of_the_bar(opened, look):
    from gui.widgets import bar_parts
    from gui.widgets.form_parts import P
    dialog = opened(bar_style=look)
    assert bar_parts.worn == look and dialog._bar_style.value() == look
    assert P.TEXT in dialog.styleSheet()


def test_trying_colours_and_leaving_puts_the_old_ones_back(opened):
    from gui.styles import C
    from gui.widgets import bar_parts
    before = C.get_theme()
    dialog = opened(bar_style="black")
    dialog._bar_style.buttons["light"].click()
    dialog._themes.buttons["cyan" if before != "cyan" else "red"].click()
    assert bar_parts.worn == "light" and C.get_theme() != before
    dialog.reject()
    assert bar_parts.worn == "black" and C.get_theme() == before
    assert kept(dialog) == {"bar_style": "black"}


def test_picking_the_bar_hides_what_floats_and_leaving_it_brings_an_orb_back(opened):
    dialog = opened(central_visual="orb", floating_visual="orb")
    assert not dialog._floating_row.isHidden()
    dialog._central_visual.buttons["bar"].click()
    assert dialog._floating_visual.value() == "bar" and dialog._floating_row.isHidden()
    dialog._central_visual.buttons["face"].click()
    assert dialog._floating_visual.value() == "orb" and not dialog._floating_row.isHidden()


# ── the size and the pages of the bar ──

@pytest.fixture
def on_screen(monkeypatch):
    """A bar on the screen that only notes how it was asked to look."""
    from gui.widgets import eris_bar
    asked = []
    bar = type("Bar", (), {"redress": lambda self, **how: asked.append(how)})()
    monkeypatch.setattr(eris_bar, "current", lambda: bar)
    return asked


def test_the_size_and_the_pages_open_as_saved(opened):
    dialog = opened(bar_size="large", bar_pages=["home", "camera", "music"], bar_pages_off=["apps"])
    assert dialog._bar_size.value() == "large"
    names = dialog._bar_pages.names()
    assert names[:2] == ["home", "camera"] and dialog._bar_pages.off() == ["apps"]
    assert not dialog._bar_pages.rows["apps"].seen.isChecked() and dialog._bar_pages.rows["camera"].seen.isChecked()


def test_trying_a_size_shows_on_the_bar_and_leaving_puts_it_back(opened, on_screen):
    dialog = opened(bar_size="normal")
    dialog._bar_size.buttons["small"].click()
    assert on_screen == [{"size": "small"}]
    dialog.reject()
    assert on_screen[1:] == [{}]  # as the settings say
    assert kept(dialog) == {"bar_size": "normal"}


def test_leaving_without_trying_anything_does_not_touch_the_bar(opened, on_screen):
    opened().reject()
    assert on_screen == []


def test_hiding_and_moving_a_page_shows_on_the_bar_and_is_kept(opened, on_screen):
    from core import bar_desk
    dialog = opened()
    pages = dialog._bar_pages
    pages.rows["files"].seen.click()
    pages.rows["music"].down.click()
    order, off = on_screen[-1]["pages"]
    assert order[:3] == ["home", "calendar", "music"] and off == ["files"]
    dialog._save_impl()
    assert bar_desk.shown()[:3] == ["home", "calendar", "music"] and "files" not in bar_desk.shown()


def test_the_first_page_and_hers_have_no_switch(opened):
    from core import bar_desk
    rows = opened()._bar_pages.rows
    assert set(rows) == set(bar_desk.PAGES)
    assert [name for name in rows if rows[name].seen is None] == list(bar_desk.FIXED)


def test_the_arrows_stop_at_the_ends(opened):
    pages = opened()._bar_pages
    first, last = pages.rows[pages.names()[0]], pages.rows[pages.names()[-1]]
    assert not first.up.isEnabled() and first.down.isEnabled()
    assert last.up.isEnabled() and not last.down.isEnabled()
    first.down.click()
    assert first.up.isEnabled() and not pages.rows[pages.names()[0]].up.isEnabled()


def test_a_page_is_carried_with_the_mouse(opened, on_screen):
    dialog = opened()
    pages = dialog._bar_pages
    pages.resize(500, pages.height())
    row = pages.rows["camera"]
    tall, middle = row.height(), QPointF(80, row.height() / 2).toPoint()
    QTest.mousePress(row, Qt.MouseButton.LeftButton, pos=middle)
    for _ in range(9):  # the row follows the mouse, so each step is counted from where it is now
        at = QPointF(middle) - QPointF(0, tall)
        QApplication.sendEvent(row, QMouseEvent(QMouseEvent.Type.MouseMove, at, row.mapToGlobal(at), Qt.MouseButton.NoButton,
                                                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    assert on_screen == []  # nothing changes on the bar until it is let go
    QTest.mouseRelease(row, Qt.MouseButton.LeftButton, pos=middle)
    assert pages.names()[0] == "camera"
    assert [pages.rows[name].y() for name in pages.names()] == [at * tall for at in range(len(pages.names()))]
    assert len(on_screen) == 1 and on_screen[0]["pages"][0][0] == "camera"


def test_pressing_a_page_without_moving_it_changes_nothing(opened, on_screen):
    pages = opened()._bar_pages
    before = pages.names()
    QTest.mouseClick(pages.rows["apps"], Qt.MouseButton.LeftButton, pos=QPointF(80, 10).toPoint())
    assert pages.names() == before and on_screen == []


def test_what_the_bar_changed_meanwhile_is_not_undone(opened):
    dialog = opened(bar_size="normal", bar_pages_off=[])
    dialog.path.write_text(json.dumps({"bar_size": "large", "bar_pages_off": ["apps"]}), encoding="utf-8")
    dialog._switches["voice_owner_only"].click()
    dialog._save_impl()
    assert kept(dialog)["bar_size"] == "large" and kept(dialog)["bar_pages_off"] == ["apps"]


# ── what is saved ──

def test_every_switch_starts_as_saved_or_as_usual_and_is_kept(opened):
    from gui.widgets.settings import SWITCHES
    key = "voice_owner_only"
    dialog = opened(**{key: not SWITCHES[key]})
    assert set(dialog._switches) == set(SWITCHES)
    assert {k: s.isChecked() for k, s in dialog._switches.items()} == {**SWITCHES, key: not SWITCHES[key]}
    for made in dialog._switches.values():
        made.click()
    dialog._save_impl()
    found = kept(dialog)
    assert {k: found[k] for k in SWITCHES} == {**{k: not v for k, v in SWITCHES.items()}, key: SWITCHES[key]}


def test_pressing_the_words_of_a_row_turns_its_switch(opened):
    dialog = opened()
    dialog._switch_section(3)
    made = dialog._switches["game_mode_enabled"]
    row, was = made.parentWidget(), made.isChecked()
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=QPointF(8, row.height() / 2).toPoint())
    assert made.isChecked() is not was


def test_what_the_window_does_not_show_is_kept_as_it_was(opened):
    old = {"thinking_sound": False, "tmdb_api_key": "t", "camera_enabled": True, "discord_bot_token": "d", "glow_intensity": 7}
    dialog = opened(**old)
    dialog._save_impl()
    found = kept(dialog)
    assert {key: found[key] for key in old} == old


def test_a_change_made_elsewhere_meanwhile_is_not_undone(opened):
    dialog = opened(wake_word_mode=True, bar_style="black", timezone="UTC")
    dialog.path.write_text(json.dumps({"wake_word_mode": False, "bar_style": "black", "timezone": "UTC"}), encoding="utf-8")
    dialog._switches["voice_owner_only"].click()
    dialog._save_impl()
    found = kept(dialog)
    assert found["wake_word_mode"] is False and found["voice_owner_only"] is False


def test_nothing_is_written_when_the_settings_cannot_be_read(opened):
    dialog = opened(gemini_api_key="g")
    dialog.path.write_text("{ half", encoding="utf-8")
    dialog._cfg = {}
    dialog._save()
    assert dialog.path.read_text("utf-8") == "{ half" and "No pude guardar" in dialog._status_bar.text()


def test_an_edge_voice_of_another_time_is_not_changed_by_looking(opened):
    dialog = opened(tts_backend="qwen_clone", tts_voice="default")
    dialog._save_impl()
    assert kept(dialog)["tts_voice"] == "default"


def test_the_microphone_is_found_by_its_name_when_its_number_moved(opened, monkeypatch):
    from core import audio_config
    monkeypatch.setattr(audio_config, "audio_device_options",
                        lambda kind: [("3", "[3] Otro (48000Hz)"), ("9", "[9] El mío (48000Hz)")])
    monkeypatch.setattr(audio_config, "get_device_name", lambda n: {3: "Otro", 9: "El mío"}[n])
    dialog = opened(mic_device=3, mic_device_name="El mío")
    assert dialog._mic_cb.currentText() == "El mío"
    assert dialog.values()["mic_device"] == 9


# ── only what the chosen voice needs ──

@pytest.mark.parametrize("engine,panel", [("elevenlabs", True), ("qwen_clone", False), ("gemini", False), ("edge", False)])
def test_the_page_of_the_voice_shows_only_its_engine(opened, engine, panel):
    dialog = opened(tts_backend=engine)
    dialog._switch_section(1)
    assert dialog._eleven.isVisibleTo(dialog) is panel
    assert dialog._voice.isVisibleTo(dialog) is (engine == "edge")
    assert dialog._eris_voice.isVisibleTo(dialog) is (engine == "gemini")
    assert dialog._idle.isVisibleTo(dialog) is (engine == "qwen_clone")


# ── what the main window does ──

def test_its_buttons_ask_the_main_window(opened):
    from PyQt6.QtWidgets import QPushButton
    dialog, asked = opened(), []
    dialog.asked.connect(asked.append)
    for made in dialog._section_widgets[8].findChildren(QPushButton):
        if made is not dialog._check_btn:
            made.click()
    assert asked == ["updates", "upload", "restart", "quit"]


def test_the_whole_check_is_written_in_the_window(opened, monkeypatch):
    from core import self_check
    monkeypatch.setattr(self_check, "run", lambda: ["r"])
    monkeypatch.setattr(self_check, "report", lambda found: f"todo bien {found}")
    monkeypatch.setattr("gui.widgets.settings.SettingsDialog._aside", lambda self, name, make: self._fill(name, make()))
    dialog = opened()
    dialog._check_btn.click()
    assert dialog._checked.text() == "todo bien ['r']" and not dialog._checked_box.isHidden() and dialog._check_btn.isEnabled()
