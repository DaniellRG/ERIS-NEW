"""The floating "update available" card (odd/tasks/eris-sync-update.md, T2, S2/S5)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton

from core import code_sync as cs

UPDATE = {"state": "update", "branch": "feature/x", "behind": 2, "ahead": 0, "remote_head": "abc",
          "commits": [{"hash": "a1", "subject": "feat: faster startup", "author": "Dani"},
                      {"hash": "b2", "subject": "fix: orb colors", "author": "Claude"}], "error": ""}
DIVERGED = dict(UPDATE, state="diverged", ahead=1)


@pytest.fixture(scope="module")
def app():
    import ui  # noqa: F401  (imports QtWebEngine, which must precede QApplication)
    return QApplication.instance() or QApplication([])


def test_describe_an_update():
    d = cs.describe(UPDATE)
    assert d["can_update"] is True
    assert d["title"] == "Hay una actualización"
    assert "2 cambios nuevos" in d["text"] and "feat: faster startup" in d["text"] and "Claude" in d["text"]


def test_describe_changes_on_both_pcs():
    d = cs.describe(DIVERGED)
    assert d["can_update"] is False and "las dos PCs" in d["text"]


def test_describe_up_to_date_and_error():
    assert cs.describe({"state": "up_to_date"})["text"] == "Ya está todo al día."
    d = cs.describe({"state": "error", "error": "sin internet"})
    assert d["can_update"] is False and "sin internet" in d["text"]


def _buttons(card):
    return {b.text(): b for b in card.findChildren(QPushButton) if b.isVisibleTo(card) and b.text() != "×"}


def _text(card):
    return " ".join(lbl.text() for lbl in card.findChildren(QLabel))


def _wait(app, cond, timeout=5.0):
    import time
    end = time.time() + timeout
    while time.time() < end and not cond():
        app.processEvents()
        time.sleep(0.01)
    assert cond()


def test_card_offers_the_update(app):
    from gui.widgets.update_card import UpdateCard
    card = UpdateCard(UPDATE, update=lambda: None, restart=lambda: None, quit_app=lambda: None)
    assert set(_buttons(card)) == {"Actualizar", "Más tarde"}
    assert "fix: orb colors" in _text(card)
    card.close()


def test_card_for_both_pcs_has_no_update_button(app):
    from gui.widgets.update_card import UpdateCard
    card = UpdateCard(DIVERGED, update=lambda: None, restart=lambda: None, quit_app=lambda: None)
    assert set(_buttons(card)) == {"Entendido"}
    card.close()


def test_update_button_applies_and_restarts(app):
    from gui.widgets.update_card import UpdateCard
    calls = []
    card = UpdateCard(UPDATE, update=lambda: calls.append("update") or
                      {"ok": True, "message": "Listo: 2 cambios aplicados.", "deps": "sin cambios", "restored": []},
                      restart=lambda: calls.append("restart") or True, quit_app=lambda: calls.append("quit"),
                      restart_delay_ms=10)
    _buttons(card)["Actualizar"].click()
    _wait(app, lambda: "quit" in calls)
    assert calls == ["update", "restart", "quit"]
    assert "Reiniciando" in _text(card)
    card.close()


def test_a_failed_update_is_shown_and_nothing_restarts(app):
    from gui.widgets.update_card import UpdateCard
    calls = []
    card = UpdateCard(UPDATE, update=lambda: {"ok": False, "message": "Hay cambios sin guardar en archivos …",
                                              "deps": "sin cambios", "restored": []},
                      restart=lambda: calls.append("restart"), quit_app=lambda: calls.append("quit"),
                      restart_delay_ms=10)
    _buttons(card)["Actualizar"].click()
    _wait(app, lambda: "sin guardar" in _text(card))
    app.processEvents()
    assert calls == [] and set(_buttons(card)) == {"Cerrar"}
    card.close()


def test_failed_install_is_said_before_restarting(app):
    from gui.widgets.update_card import UpdateCard
    calls = []
    card = UpdateCard(UPDATE, update=lambda: {"ok": True, "message": "Listo: 2 cambios aplicados.",
                                              "deps": "falló la instalación: pip exit 1", "restored": []},
                      restart=lambda: calls.append("restart") or True, quit_app=lambda: calls.append("quit"),
                      restart_delay_ms=10)
    _buttons(card)["Actualizar"].click()
    _wait(app, lambda: "pip exit 1" in _text(card))
    assert "restart" not in calls and set(_buttons(card)) == {"Reiniciar igual", "Cerrar"}
    card.close()


def test_eris_ui_shows_the_card_on_the_qt_thread():
    """The watcher runs on its own thread: ErisUI.show_update goes through
    _marshal to the window's show_update_card."""
    from gui.widgets.eris_ui import ErisUI
    shown, marshalled = [], []

    class Win:
        def show_update_card(self, info):
            shown.append(info)

    class Stub:
        _win = Win()

        def _marshal(self, fn, *args):
            marshalled.append(fn)
            fn(*args)

    ErisUI.show_update(Stub(), UPDATE)
    assert shown == [UPDATE] and len(marshalled) == 1


def test_headless_window_ignores_the_card():
    from gui.widgets.main_window import _NullWindow
    assert _NullWindow().show_update_card(UPDATE) is None


def test_startup_starts_the_watcher_with_the_ui_card(monkeypatch):
    import inspect
    from core.runtime import startup
    src = inspect.getsource(startup)
    assert "code_sync" in src and "Watcher(self.ui.show_update)" in src


PREVIEW = {"branch": "feature/x", "files": ["core/nuevo.py", "main.py"], "skipped": ["Desktop/pagina.html"],
           "ahead": 0, "blocker": ""}


def test_upload_card_lists_what_goes_and_what_stays(app):
    from gui.widgets.update_card import UploadCard
    card = UploadCard(PREVIEW, upload=lambda: None)
    text = _text(card)
    assert "core/nuevo.py" in text and "main.py" in text and "Desktop/pagina.html" in text
    assert set(_buttons(card)) == {"Subir", "Cancelar"}
    card.close()


def test_upload_card_with_a_blocker_only_explains(app):
    from gui.widgets.update_card import UploadCard
    card = UploadCard(dict(PREVIEW, blocker="Estás en main: no subo cambios ahí solo."), upload=lambda: None)
    assert "Estás en main" in _text(card) and set(_buttons(card)) == {"Cerrar"}
    card.close()


def test_upload_button_uploads_and_says_the_result(app):
    from gui.widgets.update_card import UploadCard
    calls = []
    card = UploadCard(PREVIEW, upload=lambda: calls.append("up") or {"ok": True, "message": "Listo: subí 2 archivos."})
    _buttons(card)["Subir"].click()
    _wait(app, lambda: "Listo: subí 2 archivos." in _text(card))
    assert calls == ["up"] and set(_buttons(card)) == {"Cerrar"}
    card.close()
