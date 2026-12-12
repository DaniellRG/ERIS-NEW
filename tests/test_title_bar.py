"""Modern title bar + subtitles of the main window (S3/S4 of odd/tasks/eris-ui-memory.md)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication, QWidget


@pytest.fixture(scope="module")
def app():
    import ui  # noqa: F401  (imports QtWebEngine, which must precede QApplication)
    return QApplication.instance() or QApplication([])


class _Host(QWidget):
    def __init__(self):
        super().__init__()
        self.calls = []

    def showMinimized(self):
        self.calls.append("min")

    def _quit_app(self):
        self.calls.append("quit")

    def _open_settings(self):
        self.calls.append("settings")

    def _toggle_mute(self):
        self.calls.append("mute")

    def _toggle_fullscreen(self):
        self.calls.append("fullscreen")


@pytest.fixture
def bar(app):
    from ui import _WindowTitleBar
    host = _Host()
    return _WindowTitleBar(host), host


def test_buttons_call_host_actions(bar):
    tb, host = bar
    tb._btn_settings.click()
    tb._btn_mute.click()
    tb._btn_full.click()
    tb._btn_min.click()
    tb._btn_close.click()
    assert host.calls == ["settings", "mute", "fullscreen", "min", "quit"]


def test_buttons_have_spanish_tooltips(bar):
    tb, _ = bar
    assert tb._btn_settings.toolTip() == "Configuración"
    assert tb._btn_mute.toolTip().startswith("Silenciar")


@pytest.mark.parametrize("state,label", [
    ("IDLE", "En espera"), ("LISTENING", "Escuchando"), ("THINKING", "Pensando"),
    ("SPEAKING", "Hablando"), ("MUTED", "Silenciada"), ("ERROR", "Error"),
])
def test_status_pill_follows_state(bar, state, label):
    tb, _ = bar
    tb.set_status(state)
    assert tb._status_text.text() == label


def test_unknown_state_keeps_a_label(bar):
    tb, _ = bar
    tb.set_status("SOMETHING_NEW")
    assert tb._status_text.text() == "En espera"


def test_mute_button_reflects_muted_state(bar):
    tb, _ = bar
    tb.set_status("MUTED")
    assert tb._btn_mute.isChecked() is True
    assert tb._btn_mute.toolTip().startswith("Activar")
    tb.set_status("LISTENING")
    assert tb._btn_mute.isChecked() is False


def test_subtitle_shows_tail_and_clears(app):
    from ui import _SubtitleLabel
    sub = _SubtitleLabel()
    sub.show_text("hola " * 100)
    assert sub.isHidden() is False
    assert len(sub.text()) <= _SubtitleLabel.MAX_CHARS + 1
    assert sub.text().rstrip().endswith("hola")
    sub.clear_text()
    assert sub.isHidden() is True and sub.text() == ""


def test_subtitle_fades_after_idle(app):
    from ui import _SubtitleLabel
    sub = _SubtitleLabel()
    sub.show_text("listo")
    assert sub._hide_timer.isActive()
    sub._hide_timer.timeout.emit()
    assert sub.isHidden() is True


def test_write_log_does_not_leak_system_lines_into_subtitle(app):
    """write_log feeds the hidden transcript/terminal panel, never the visible subtitle."""
    import ui
    win = ui.MainWindow.__new__(ui.MainWindow)
    win._caption = ui._SubtitleLabel()
    logged = []
    win._append_transcript = lambda html: logged.append(html)
    win._term_panel = type("P", (), {"log_error": lambda s, m: logged.append(("err", m)),
                                     "log_info": lambda s, m: logged.append(("info", m))})()
    win.write_log("SYS: Conectado.")
    assert win._caption.text() == "" and win._caption.isHidden()
    assert logged
