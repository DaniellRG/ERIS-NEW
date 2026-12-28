"""The window with everything she knows about her owner (gui/widgets/memories_window.py, eris-remembers S5, S8)."""
import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

import ui  # noqa: F401  (Qt setup used by the other GUI tests)
from core import owner_facts, owner_notes
from gui.widgets import memories_window as mw


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Name:
    text = "Se llama Ana"

    def read(self):
        return [("nombre", "quien", self.text, "")]

    def write(self, key, text):
        type(self).text = text
        return key


@pytest.fixture
def window(app, monkeypatch, tmp_path):
    monkeypatch.setattr(owner_facts, "PATH", tmp_path / "about_owner.json")
    monkeypatch.setattr(owner_facts, "_OLD", {"trato": Name()})
    monkeypatch.setattr(Name, "text", "Se llama Ana")
    monkeypatch.setattr(owner_notes, "_config", dict)
    monkeypatch.setattr(mw, "_window", None)
    monkeypatch.setattr(mw, "_bridge", None)
    owner_facts.add("Le gusta el sushi", "gusto", said="me encanta el sushi", now=1_800_000_000)
    owner_facts.add("Le gusta el café", "gusto")
    owner_facts.add("Su hermana se llama Laura", "persona")
    shown = mw.MemoriesWindow()
    shown.show()
    app.processEvents()
    yield shown
    shown.close()
    shown.deleteLater()


def _rows(window):
    return [row.fact.text for row in window.rows]


def _row(window, text):
    return next(row for row in window.rows if row.fact.text == text)


def test_it_shows_everything_by_groups_the_newest_first(window):
    assert _rows(window) == ["Se llama Ana", "Su hermana se llama Laura", "Le gusta el café", "Le gusta el sushi"]
    assert window.groups == ["Quién sos", "Tu gente", "Lo que te gusta"]
    assert "4" in window.subtitle.text() and "esta PC" in window.subtitle.text()
    assert "15/01/2027" in _row(window, "Le gusta el sushi").when.text() and "me encanta el sushi" in _row(window, "Le gusta el sushi").when.text()


def test_no_part_of_a_row_is_ever_a_window_of_its_own(app, window, monkeypatch):
    """A part shown before it is inside its row is a real window for a moment: 150 facts took 8 s."""
    from PyQt6.QtCore import QEvent, QObject

    class Watch(QObject):
        alone = 0

        def eventFilter(self, thing, event):
            if event.type() == QEvent.Type.Show and thing.isWidgetType() and thing.isWindow():
                Watch.alone += 1
            return False
    watch = Watch()
    app.installEventFilter(watch)
    window.reload()
    app.removeEventFilter(watch)
    assert Watch.alone == 0


def test_searching_needs_no_accents(app, window):
    window.search.setText("CAFE gusta")
    app.processEvents()
    assert _rows(window) == ["Le gusta el café"]
    window.search.setText("moto")
    app.processEvents()
    assert _rows(window) == [] and "Nada" in window.empty.text() and window.empty.isVisible()


def test_a_fact_is_corrected_in_its_place(app, window):
    row = _row(window, "Su hermana se llama Laura")
    QTest.mouseClick(row.label, Qt.MouseButton.LeftButton)
    assert row.edit.isVisible() and row.edit.text() == "Su hermana se llama Laura" and not row.label.isVisible()
    row.edit.setText("Su hermana se llama Lorena")
    QTest.keyClick(row.edit, Qt.Key.Key_Return)
    app.processEvents()
    assert "Su hermana se llama Lorena" in _rows(window) and "Su hermana se llama Lorena" in [f.text for f in owner_facts.everything()]


def test_a_row_is_alive_until_its_own_key_or_click_ends(app, window):
    """The list was drawn again inside the key of one of its rows, which was deleted under it (Linux: crash)."""
    from PyQt6 import sip
    row = _row(window, "Su hermana se llama Laura")
    row.pencil.click()
    row.edit.setText("Su hermana se llama Lorena")
    QTest.keyClick(row.edit, Qt.Key.Key_Return)
    assert "Su hermana se llama Lorena" in _rows(window) and not sip.isdeleted(row.edit)
    other = _row(window, "Le gusta el café")
    QTest.mouseClick(other.trash, Qt.MouseButton.LeftButton)
    assert "Le gusta el café" not in _rows(window) and not sip.isdeleted(other.trash)
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert sip.isdeleted(row) and sip.isdeleted(other)


def test_escape_leaves_the_text_as_it_was_and_the_window_open(app, window):
    row = _row(window, "Le gusta el café")
    row.pencil.click()
    row.edit.setText("otra cosa")
    QTest.keyClick(row.edit, Qt.Key.Key_Escape)
    assert row.label.isVisible() and not row.edit.isVisible() and window.isVisible() and row.label.text() == "Le gusta el café"
    QTest.keyClick(window, Qt.Key.Key_Escape)
    assert not window.isVisible()


def test_a_key_is_not_kept_and_she_says_why(app, window):
    row = _row(window, "Le gusta el café")
    row.pencil.click()
    row.edit.setText("Su contraseña es perro123")
    row.pencil.click()                      # while it is edited the pencil is "save"
    app.processEvents()
    assert "no las guardo" in window.status.text() and row.edit.isVisible()
    window.new.setText("El PIN del banco es 4321")
    QTest.keyClick(window.new, Qt.Key.Key_Return)
    assert "no las guardo" in window.status.text() and window.new.text() == "El PIN del banco es 4321"
    assert len(owner_facts.everything()) == 4


def test_what_is_deleted_can_be_brought_back(app, window):
    assert not window.undo.isVisible()
    _row(window, "Le gusta el sushi").trash.click()
    app.processEvents()
    assert "Le gusta el sushi" not in _rows(window) and "Le gusta el sushi" in window.status.text() and window.undo.isVisible()
    window.undo.click()
    app.processEvents()
    assert "Le gusta el sushi" in _rows(window) and not window.undo.isVisible()


def test_the_name_is_corrected_but_has_no_trash(app, window):
    row = _row(window, "Se llama Ana")
    assert not row.trash.isVisible()
    row.pencil.click()
    row.edit.setText("Se llama Ana María")
    row.pencil.click()
    app.processEvents()
    assert "Se llama Ana María" in _rows(window)


def test_something_new_is_written_by_hand(app, window):
    window.kind.setCurrentIndex(window.kind.findData("proyecto"))
    window.new.setText("Está armando una página web")
    QTest.keyClick(window.new, Qt.Key.Key_Return)
    app.processEvents()
    assert "Está armando una página web" in _rows(window) and "Tus proyectos" in window.groups and window.new.text() == ""


def test_forgetting_everything_asks_first(app, window):
    window.all.click()
    app.processEvents()
    assert len(_rows(window)) == 4 and window.sure.isVisible() and "no se puede deshacer" in window.status.text().lower()
    window.no.click()
    app.processEvents()
    assert not window.sure.isVisible() and len(owner_facts.everything()) == 4
    window.all.click()
    window.sure.click()
    app.processEvents()
    assert _rows(window) == ["Se llama Ana"] and [f.text for f in owner_facts.everything()] == ["Se llama Ana"] and not window.undo.isVisible()


def test_the_switch_of_noting_by_herself(app, window, monkeypatch):
    turned = []
    monkeypatch.setattr(owner_notes, "turn", turned.append)
    assert window.alone.isChecked()
    window.alone.click()
    window.alone.click()
    assert turned == [False, True]


def test_what_she_notes_meanwhile_appears_but_never_under_an_edit(app, window):
    owner_facts.add("Toca la guitarra", "gusto")
    os.utime(owner_facts.PATH, (1, 1))
    row = _row(window, "Le gusta el café")
    row.pencil.click()
    window.look_again()
    assert row.edit.isVisible() and "Toca la guitarra" not in _rows(window)
    QTest.keyClick(row.edit, Qt.Key.Key_Escape)
    window.look_again()
    assert "Toca la guitarra" in _rows(window)


def test_it_opens_from_any_thread_and_only_with_eris_open(app, window, monkeypatch):
    assert mw.show() is False
    mw.install()
    answers = []
    worker = threading.Thread(target=lambda: answers.append(mw.show()))
    worker.start()
    worker.join()
    app.processEvents()
    assert answers == [True] and mw._window.isVisible() and len(mw._window.rows) == 4
    first = mw._window
    mw.show()
    app.processEvents()
    assert mw._window is first          # one window, brought to the front
    first.close()


def test_settings_opens_it_and_keeps_what_changed_meanwhile(app, window, monkeypatch, tmp_path):
    from gui.widgets import settings
    opened = []
    monkeypatch.setattr(mw.MemoriesWindow, "exec", lambda self: opened.append(self.parent()))
    dialog = settings.SettingsDialog()
    dialog._memories_btn.click()
    assert opened == [dialog]
    monkeypatch.setattr(dialog, "_load_config", lambda: {"owner_notes_enabled": False, "language": "es-ES"})
    monkeypatch.setattr(dialog, "_cfg", {"owner_notes_enabled": True, "language": "es-ES"})
    assert dialog._now_saved()["owner_notes_enabled"] is False
    dialog.deleteLater()
