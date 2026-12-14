"""vbox_console: mouse, keyboard and screen of a lab VM through a (fake) VirtualBox COM API."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import core.vbox_console as vc  # noqa: E402


class FakeMouse:
    def __init__(self):
        self.events = []

    def PutMouseEventAbsolute(self, x, y, dz, dw, buttons):
        self.events.append((x, y, dz, dw, buttons))


class FakeKeyboard:
    def __init__(self):
        self.sent = []

    def PutScancodes(self, codes):
        self.sent.append(list(codes))


class FakeDisplay:
    def GetScreenResolution(self, screen):
        return (1024, 768, 32, 0, 0, 1)

    def TakeScreenShotToArray(self, screen, w, h, fmt):
        return b"\x89PNGfake"


class FakeConsole:
    def __init__(self):
        self.Mouse = FakeMouse()
        self.Keyboard = FakeKeyboard()
        self.Display = FakeDisplay()


class FakeSession:
    def __init__(self, console):
        self.Console = console
        self.unlocked = 0

    def UnlockMachine(self):
        self.unlocked += 1


class FakeMachine:
    def __init__(self, log):
        self.log = log

    def LockMachine(self, session, lock_type):
        self.log.append(("lock", lock_type))


class FakeClient:
    def __init__(self):
        self.console = FakeConsole()
        self.Session = FakeSession(self.console)
        self.log = []
        self.names = []
        client = self

        class VB:
            def FindMachine(self, name):
                client.names.append(name)
                return FakeMachine(client.log)

        self.VirtualBox = VB()


@pytest.fixture
def client(monkeypatch):
    c = FakeClient()
    monkeypatch.setattr(vc, "_dispatch", lambda: c)
    monkeypatch.setattr(vc, "_sleep", lambda s: None)
    vc._POS.clear()
    return c


def moves(client):
    return client.console.Mouse.events


def test_session_locks_shared_by_vm_name_and_unlocks(client):
    with vc.session("kali"):
        pass
    assert client.names == ["kalilinux12"]
    assert client.log == [("lock", 1)]
    assert client.Session.unlocked == 1


def test_session_unlocks_when_the_body_raises(client):
    with pytest.raises(RuntimeError):
        with vc.session("windows"):
            raise RuntimeError("boom")
    assert client.Session.unlocked == 1


def test_unknown_vm_is_a_clear_error(client):
    with pytest.raises(vc.VBoxConsoleError):
        with vc.session("nope"):
            pass
    assert client.Session.unlocked == 0


def test_missing_pywin32_is_a_clean_error(monkeypatch):
    monkeypatch.setattr(vc, "_dispatch", vc._dispatch)
    monkeypatch.setitem(sys.modules, "win32com", None)
    monkeypatch.setitem(sys.modules, "win32com.client", None)
    with pytest.raises(vc.VBoxConsoleError):
        vc._dispatch()


def test_screen_size(client):
    assert vc.screen_size("windows") == (1024, 768)


def test_screenshot_returns_png_and_size(client):
    png, w, h = vc.screenshot("windows")
    assert (png, w, h) == (b"\x89PNGfake", 1024, 768)


def test_move_is_fluid_and_ends_exactly_on_target(client):
    vc._POS["WINDOWS 11"] = (10, 10)
    vc.move(500, 300, vm="windows")
    ev = moves(client)
    assert 15 <= len(ev) <= 40
    assert ev[-1][:2] == (501, 301)  # absolute events are 1-based
    assert all(e[4] == 0 for e in ev)
    xs = [e[0] for e in ev]
    assert xs == sorted(xs) or max(abs(a - b) for a, b in zip(xs, xs[1:])) < 200
    assert vc._POS["WINDOWS 11"] == (500, 300)


def test_click_presses_and_releases_at_target(client):
    vc.click(200, 100, vm="windows")
    ev = moves(client)
    assert ev[-3][:2] == ev[-2][:2] == ev[-1][:2] == (201, 101)
    assert ev[-2][4] == 1 and ev[-1][4] == 0


@pytest.mark.parametrize("button,mask", [("right", 2), ("middle", 4)])
def test_click_buttons(client, button, mask):
    vc.click(50, 50, button=button, vm="windows")
    assert moves(client)[-2][4] == mask


def test_double_click_presses_twice(client):
    vc.click(50, 50, double=True, vm="windows")
    presses = [e for e in moves(client) if e[4] == 1]
    assert len(presses) == 2


def test_coordinates_are_clamped_to_the_screen(client):
    vc.click(5000, -20, vm="windows")
    assert moves(client)[-1][:2] == (1024, 1)


def test_drag_holds_the_button_along_the_path(client):
    vc.drag(100, 100, 400, 300, vm="windows")
    ev = moves(client)
    pressed = [i for i, e in enumerate(ev) if e[4] == 1]
    assert len(pressed) >= 10
    first, last = pressed[0], pressed[-1]
    assert ev[first][:2] == (101, 101)
    assert all(e[4] == 1 for e in ev[first:last + 1])
    assert ev[last][:2] == (401, 301)
    assert ev[-1][4] == 0 and ev[-1][:2] == (401, 301)


def test_scroll_sends_wheel_at_the_point(client):
    vc.scroll(300, 200, 3, vm="windows")
    ev = moves(client)
    assert ev[-1][:2] == (301, 201)
    assert sum(e[2] for e in ev) == 3


def test_key_combo_presses_modifiers_first_and_releases_in_reverse(client):
    vc.press("ctrl+shift+s", vm="windows")
    sent = client.console.Keyboard.sent
    assert sent == [[0x1D], [0x2A], [0x1F], [0x9F], [0xAA], [0x9D]]


def test_extended_keys_use_e0_prefix(client):
    vc.press("win", vm="windows")
    assert client.console.Keyboard.sent == [[0xE0, 0x5B], [0xE0, 0xDB]]


def test_unknown_key_sends_nothing(client):
    with pytest.raises(vc.VBoxConsoleError):
        vc.press("ctrl+blah", vm="windows")
    assert client.console.Keyboard.sent == []


def test_type_text_uses_keyboardputstring_for_unicode(client, monkeypatch):
    calls = []

    class R:
        returncode = 0
        stderr = ""

    monkeypatch.setattr(vc, "_vbox", lambda *a, **k: calls.append(a) or R())
    vc.type_text("Hola ñandú", vm="windows")
    assert calls == [("controlvm", "WINDOWS 11", "keyboardputstring", "Hola ñandú")]


def test_type_text_failure_is_an_error(monkeypatch):
    class R:
        returncode = 1
        stderr = "bad"

    monkeypatch.setattr(vc, "_vbox", lambda *a, **k: R())
    with pytest.raises(vc.VBoxConsoleError):
        vc.type_text("x", vm="windows")
