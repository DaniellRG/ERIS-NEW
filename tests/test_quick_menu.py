"""Alt+Q quick menu: a small panel over whatever is in front (games too)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLineEdit, QPushButton

import ui  # noqa: F401  (Qt setup used by the other GUI tests)
from gui.widgets import quick_menu as qm


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Host:
    def __init__(self):
        self.calls = []
        self.muted = False
        self.recording = False
        self.quiet = False

    def actions(self):
        return {
            "send": lambda text: self.calls.append(("send", text)),
            "toggle_clip": lambda: self.calls.append(("clip",)),
            "clip_recording": lambda: self.recording,
            "toggle_mute": lambda: self.calls.append(("mute",)),
            "is_muted": lambda: self.muted,
            "stop_speaking": lambda: self.calls.append(("hush",)),
            "clear_marks": lambda: self.calls.append(("clear",)),
            "show_main": lambda: self.calls.append(("main",)),
            "toggle_quiet": lambda: self.calls.append(("quiet",)),
            "is_quiet": lambda: self.quiet,
            "grab_text": lambda: self.calls.append(("text", qm.current())),
        }


@pytest.fixture
def host(app, monkeypatch):
    monkeypatch.setattr(qm, "_foreground", lambda: None)
    monkeypatch.setattr(qm, "_restore_foreground", lambda hwnd: None)
    h = Host()
    qm.configure(**h.actions())
    yield h
    qm.close()
    qm.configure()


def _button(menu, text):
    for b in menu.findChildren(QPushButton):
        if b.text() == text:
            return b
    raise AssertionError(f"no button {text!r}: {[b.text() for b in menu.findChildren(QPushButton)]}")


def _menu():
    menu = qm.current()
    assert menu is not None and menu.isVisible()
    return menu


def test_alt_q_opens_and_closes_it(host):
    qm.toggle()
    assert _menu().isVisible()
    qm.toggle()
    assert qm.current() is None


def test_it_has_the_quick_actions(host):
    qm.toggle()
    names = {b.text() for b in _menu().findChildren(QPushButton)}
    assert {qm.CLIP_START, qm.MUTE, qm.HUSH, qm.MARK, qm.CLEAR, qm.OPEN} <= names


def test_typing_and_enter_sends_it_to_eris_and_closes(host):
    qm.toggle()
    field = _menu().findChild(QLineEdit)
    QTest.keyClicks(field, "marcame el boton de inicio")
    QTest.keyClick(field, Qt.Key.Key_Return)
    assert host.calls == [("send", "marcame el boton de inicio")]
    assert qm.current() is None


def test_an_empty_line_sends_nothing(host):
    qm.toggle()
    QTest.keyClick(_menu().findChild(QLineEdit), Qt.Key.Key_Return)
    assert host.calls == []
    assert qm.current() is not None


def test_the_clip_button_starts_or_stops_the_clip(host):
    qm.toggle()
    _button(_menu(), qm.CLIP_START).click()
    assert host.calls == [("clip",)]
    assert qm.current() is None
    host.recording = True
    qm.toggle()
    _button(_menu(), qm.CLIP_STOP).click()
    assert host.calls == [("clip",), ("clip",)]


def test_the_mute_button_says_what_it_will_do(host):
    qm.toggle()
    _button(_menu(), qm.MUTE).click()
    assert host.calls == [("mute",)]
    host.muted = True
    qm.toggle()
    _button(_menu(), qm.UNMUTE).click()
    assert host.calls == [("mute",), ("mute",)]


def test_the_quiet_button_says_what_it_will_do(host):
    qm.toggle()
    _button(_menu(), qm.QUIET).click()
    assert host.calls == [("quiet",)] and qm.current() is None
    host.quiet = True
    qm.toggle()
    _button(_menu(), qm.TALK)


def test_the_text_button_waits_until_the_menu_is_gone(host, monkeypatch):
    monkeypatch.setattr(qm.screen_text, "WINDOWS", True)
    qm.toggle()
    _button(_menu(), qm.TEXT).click()
    assert host.calls == [] and qm.current() is None  # it would be in the picture
    for _ in range(300):
        if host.calls:
            break
        QTest.qWait(10)
    assert host.calls == [("text", None)]


def test_the_text_button_is_only_where_it_works(host, monkeypatch):
    monkeypatch.setattr(qm.screen_text, "WINDOWS", False)
    qm.toggle()
    assert qm.TEXT not in {b.text() for b in _menu().findChildren(QPushButton)}
    _button(_menu(), qm.QUIET)


def test_hush_clear_and_open(host):
    for label, call in ((qm.HUSH, "hush"), (qm.CLEAR, "clear"), (qm.OPEN, "main")):
        qm.toggle()
        _button(_menu(), label).click()
        assert host.calls[-1] == (call,)
        assert qm.current() is None


def test_mark_fills_the_line_and_waits_for_what_to_mark(host):
    qm.toggle()
    _button(_menu(), qm.MARK).click()
    menu = _menu()
    assert menu.findChild(QLineEdit).text() == "Marcame "
    assert host.calls == []


def test_escape_closes_it(host):
    qm.toggle()
    QTest.keyClick(_menu(), Qt.Key.Key_Escape)
    assert qm.current() is None


def test_closing_gives_the_focus_back(app, monkeypatch):
    restored = []
    monkeypatch.setattr(qm, "_foreground", lambda: 4242)
    monkeypatch.setattr(qm, "_restore_foreground", restored.append)
    qm.configure(**Host().actions())
    try:
        qm.toggle()
        qm.toggle()
    finally:
        qm.configure()
    assert restored == [4242]


def test_a_failing_action_never_breaks_the_menu(app, monkeypatch):
    monkeypatch.setattr(qm, "_foreground", lambda: None)
    monkeypatch.setattr(qm, "_restore_foreground", lambda hwnd: None)

    def boom():
        raise RuntimeError("x")
    qm.configure(clear_marks=boom)
    try:
        qm.toggle()
        _button(_menu(), qm.CLEAR).click()
        assert qm.current() is None
    finally:
        qm.configure()


def test_the_shortcut_is_alt_q_and_can_be_turned_off(monkeypatch):
    assert qm.HOTKEY_MODS & 0x0001 and not qm.HOTKEY_MODS & 0x0002  # MOD_ALT only
    assert qm.HOTKEY_VK == ord("Q")
    registered = []
    monkeypatch.setattr(qm, "_config", lambda: {"quick_menu_enabled": False})
    monkeypatch.setattr(qm.hotkeys, "register", lambda *a, **k: registered.append(a) or True)
    assert qm.start_hotkey(lambda fn: fn()) is False
    assert registered == []


def test_the_shortcut_hands_the_menu_to_the_gui_thread(monkeypatch):
    seen = {}
    monkeypatch.setattr(qm, "_config", lambda: {})
    monkeypatch.setattr(qm.os, "name", "nt")

    def register(hotkey_id, mods, vk, callback, name=""):
        seen["callback"] = callback
        return True
    monkeypatch.setattr(qm.hotkeys, "register", register)
    marshalled = []
    assert qm.start_hotkey(marshalled.append) is True
    seen["callback"]()
    assert marshalled == [qm.toggle]
