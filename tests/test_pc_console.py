"""pc_console: the owner's real mouse, keyboard and screen, driven through fakes."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import pc_console as pc  # noqa: E402


class Desk:
    def __init__(self):
        self.cursor = (500, 400)
        self.events = []
        self.password = False


@pytest.fixture
def desk(monkeypatch):
    d = Desk()
    monkeypatch.setattr(pc, "_monitor", lambda: (100, 50, 1920, 1080))
    monkeypatch.setattr(pc, "_screens", lambda: [(100, 50, 1920, 1080), (2020, 0, 768, 1366)])
    monkeypatch.setattr(pc, "_get_cursor", lambda: d.cursor)

    def set_cursor(x, y):
        d.cursor = (x, y)

    monkeypatch.setattr(pc, "_set_cursor", set_cursor)
    monkeypatch.setattr(pc, "_button", lambda button, down: d.events.append(("button", button, down)))
    monkeypatch.setattr(pc, "_wheel", lambda notches: d.events.append(("wheel", notches)))
    monkeypatch.setattr(pc, "_key", lambda name, down: d.events.append(("key", name, down)))
    monkeypatch.setattr(pc, "_send_unicode", lambda text: d.events.append(("text", text)))
    monkeypatch.setattr(pc, "_focused_is_password", lambda: d.password)
    monkeypatch.setattr(pc, "_sleep", lambda s: None)
    monkeypatch.setattr(pc, "_last_pos", None)
    return d


def test_click_glides_to_the_point_on_the_primary_monitor(desk):
    pc.click(10, 20)
    assert desk.cursor == (110, 70)  # monitor offset added
    assert desk.events == [("button", "left", True), ("button", "left", False)]


def test_double_and_right_click(desk):
    pc.click(1, 1, button="right", double=True)
    assert desk.events == [("button", "right", True), ("button", "right", False)] * 2


def test_drag_holds_the_button_along_the_path(desk):
    pc.drag(0, 0, 50, 60)
    assert desk.events == [("button", "left", True), ("button", "left", False)]
    assert desk.cursor == (150, 110)


def test_scroll_positive_goes_down(desk):
    pc.scroll(5, 5, 3)
    assert desk.events == [("wheel", -3)]


def test_key_combo_presses_modifiers_first_and_releases_in_reverse(desk):
    pc.press("ctrl+shift+esc")
    assert desk.events == [("key", "ctrl", True), ("key", "shift", True), ("key", "esc", True),
                           ("key", "esc", False), ("key", "shift", False), ("key", "ctrl", False)]


def test_key_aliases_are_accepted(desk):
    pc.press("win+r")
    assert desk.events[0] == ("key", "winleft", True)


def test_unknown_key_is_refused(desk, monkeypatch):
    # Key names come from pyautogui, which a machine without a display cannot import.
    monkeypatch.setattr(pc, "_valid_keys", lambda: {"ctrl", "shift", "esc", "winleft", "r"})
    with pytest.raises(pc.PCConsoleError):
        pc.press("ctrl+banana")
    assert desk.events == []


def test_type_text_sends_unicode(desk):
    pc.type_text("Hola, ñandú")
    assert desk.events == [("text", "Hola, ñandú")]


def test_never_types_into_a_password_field(desk):
    desk.password = True
    with pytest.raises(pc.PCConsoleError, match="contraseña"):
        pc.type_text("secreto")
    assert desk.events == []


def test_refuses_to_type_when_the_field_cannot_be_checked(desk):
    desk.password = None
    with pytest.raises(pc.PCConsoleError, match="contraseña"):
        pc.type_text("x")
    assert desk.events == []


def test_mouse_in_a_corner_stops_everything(desk):
    desk.cursor = (2025, 1363)  # bottom-left corner of the second monitor
    with pytest.raises(pc.PCConsoleError, match="esquina"):
        pc.click(10, 10)
    assert desk.events == []


def test_owner_moving_the_mouse_takes_over(desk):
    pc.click(10, 20)
    desk.cursor = (900, 900)  # the owner grabbed the mouse
    desk.events.clear()
    with pytest.raises(pc.PCConsoleError, match="moviste el mouse"):
        pc.press("enter")
    assert desk.events == []


def test_small_jitter_is_not_a_takeover(desk):
    pc.click(10, 20)
    desk.cursor = (113, 72)
    pc.press("enter")
    assert ("key", "enter", True) in desk.events


def test_screenshot_reports_the_real_screen_size(monkeypatch):
    from PIL import Image
    monkeypatch.setattr(pc, "_monitor", lambda: (0, 0, 2560, 1440))
    monkeypatch.setattr(pc, "_grab", lambda mon: Image.new("RGB", (2560, 1440), "white"))
    png, w, h = pc.screenshot()
    assert (w, h) == (2560, 1440)
    # full size: refine_point crops the PNG with screen pixel boxes
    assert Image.open(__import__("io").BytesIO(png)).size == (2560, 1440)


def test_corner_of_the_primary_monitor_stops_too(desk):
    desk.cursor = (2019, 1129)  # bottom-right of the primary, inside the virtual screen
    with pytest.raises(pc.PCConsoleError, match="esquina"):
        pc.press("enter")


def test_eris_reaching_a_corner_itself_is_not_a_stop(desk):
    pc.click(0, 0)  # top-left corner of the primary monitor, put there by ERIS
    pc.press("enter")
    assert ("key", "enter", True) in desk.events


def test_a_new_run_forgets_where_the_last_run_left_the_cursor(desk):
    pc.click(10, 20)
    desk.cursor = (900, 900)  # the owner used the mouse between two runs
    pc.begin()
    pc.press("enter")
    assert ("key", "enter", True) in desk.events


def test_press_releases_every_key_even_when_a_release_fails(desk, monkeypatch):
    def key(name, down):
        desk.events.append(("key", name, down))
        if not down and name == "c":
            raise pc.PCConsoleError("fail-safe")
    monkeypatch.setattr(pc, "_key", key)
    with pytest.raises(pc.PCConsoleError):
        pc.press("ctrl+c")
    assert ("key", "ctrl", False) in desk.events


@pytest.mark.parametrize("password", [True, None])
@pytest.mark.parametrize("keys", ["a", "shift+a", "ctrl+v", "shift+insert", "space", "num1", "add", "decimal",
                                  "altright+q", "ctrlright+altright+q", "ctrl+alt+q", "ctrl+shift+v",
                                  "ctrl+y", "ctrl+z", "win+v", "win+."])
def test_keys_that_write_are_refused_in_a_password_field(desk, password, keys):
    desk.password = password
    with pytest.raises(pc.PCConsoleError, match="contraseña"):
        pc.press(keys)
    assert desk.events == []


@pytest.mark.parametrize("keys", ["enter", "tab", "esc", "ctrl+c", "ctrl+a", "win+r", "alt+f4", "alt+tab",
                                  "ctrl+shift+esc", "backspace", "f5", "down"])
def test_keys_that_do_not_write_work_in_any_field(desk, keys):
    desk.password = True
    pc.press(keys)
    assert desk.events


def test_long_text_stops_when_the_owner_takes_over_midway(desk, monkeypatch):
    pc.click(10, 20)
    sent = []

    def send(text):
        sent.append(text)
        desk.cursor = (900, 900)  # the owner grabs the mouse while ERIS types

    monkeypatch.setattr(pc, "_send_unicode", send)
    with pytest.raises(pc.PCConsoleError, match="moviste el mouse"):
        pc.type_text("x" * (pc._TYPE_CHUNK * 3))
    assert len(sent) == 1
