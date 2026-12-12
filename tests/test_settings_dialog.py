"""Modern settings dialog (S5 of odd/tasks/eris-ui-memory.md)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QGroupBox, QLabel


@pytest.fixture(scope="module")
def app():
    import ui  # noqa: F401  (imports QtWebEngine, which must precede QApplication)
    return QApplication.instance() or QApplication([])


@pytest.fixture
def dlg(app):
    from ui import SettingsDialog
    d = SettingsDialog()
    yield d
    d.deleteLater()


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


def test_surfaces_use_the_neutral_black_palette_not_the_gold_theme(dlg):
    from gui.styles import C
    root = dlg.findChild(type(dlg._content_stack), "settingsRoot")
    css = root.styleSheet()
    assert "#0b0b0f" in css
    assert C.BG2 not in css


def test_footer_buttons_are_spanish(dlg):
    assert dlg._save_btn.text() == "Guardar cambios"
    assert dlg._cancel_btn.text() == "Cancelar"


def test_sidebar_lists_every_section_in_spanish(dlg):
    names = [b.text() for b in dlg._side_btns]
    assert names == ["Claves de API", "Voz y audio", "Apariencia", "General",
                     "Fábrica", "Mundo", "Sistema"]


def test_group_titles_have_no_leading_emoji(dlg):
    titles = [g.title() for g in dlg.findChildren(QGroupBox)]
    assert titles
    for t in titles:
        assert t[:1].isalnum(), t


def test_switching_section_updates_view_and_subtitle(dlg):
    dlg._switch_section(1)
    assert dlg._section_widgets[1].isVisibleTo(dlg)
    assert not dlg._section_widgets[0].isVisibleTo(dlg)
    assert dlg._side_btns[1].isChecked()
    assert dlg._subtitle_label.text() == dlg.SECTIONS[1][2]


def test_status_messages_drop_the_old_diamond_markers(dlg):
    dlg._status_bar.setText("◆  VOICE TEST: synthesizing sample...  ◆")
    assert dlg._status_bar.text() == "VOICE TEST: synthesizing sample..."
    assert isinstance(dlg._status_bar, QLabel)


def test_api_key_fields_still_mask_their_value(dlg):
    from PyQt6.QtWidgets import QLineEdit
    assert dlg._api_key.entry.echoMode() == QLineEdit.EchoMode.Password
