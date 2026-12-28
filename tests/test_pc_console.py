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
    monkeypatch.setattr(pc, "_send_text", lambda text: d.events.append(("text", text)))
    monkeypatch.setattr(pc, "_focused_is_password", lambda: d.password)
    monkeypatch.setattr(pc, "_sleep", lambda s: None)
    monkeypatch.setattr(pc, "_last_pos", None)
    monkeypatch.setattr(pc, "_my_input", None)
    monkeypatch.setattr(pc, "_idle_seconds", lambda: 999.0)
    monkeypatch.setattr(pc, "_notify", None)
    return d


def test_click_glides_to_the_point_on_the_primary_monitor(desk):
    pc.click(10, 20)
    assert desk.cursor == (110, 70)  # monitor offset added
    assert desk.events == [("button", "left", True), ("button", "left", False)]


def test_a_click_can_land_on_another_monitor(desk):
    pc.click(-900, 40, anywhere=True)
    assert desk.cursor == (-900, 40)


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


def test_type_text_sends_the_whole_text(desk):
    pc.type_text("Hola, ñandú")
    assert desk.events == [("text", "Hola, ñandú")]


def test_letters_go_as_the_keys_of_his_keyboard():
    """A slow program mixes up characters sent as Unicode: Windows 11's Notepad wrote "ccche" for "leche"."""
    keyboard = {"l": (0x4C, 38, False), "L": (0x4C, 38, True)}
    events = [e[:3] for e in pc._events("Ll\r\n", keyboard.get)]
    assert events == [(0x10, 42, 0), (0x4C, 38, 0), (0x4C, 38, 2), (0x10, 42, 2), (0x4C, 38, 0), (0x4C, 38, 2),
                      (0x0D, 28, 0), (0x0D, 28, 2)]


def test_what_his_keyboard_lacks_is_sent_alone_with_a_pause_around():
    events = pc._events("lál", {"l": (0x4C, 38, False)}.get)
    assert [e[:3] for e in events] == [(0x4C, 38, 0), (0x4C, 38, 2), (0, 0xE1, 4), (0, 0xE1, 6), (0x4C, 38, 0), (0x4C, 38, 2)]
    pauses = [e[3] for e in events]
    assert pauses[1] >= 0.025 and pauses[3] >= 0.025 and pauses[0] < 0.01 and pauses[5] < 0.01


def test_an_emoji_goes_in_its_two_halves():
    assert [e[1] for e in pc._events("😀", lambda ch: None)][::2] == [0xD83D, 0xDE00]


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

    monkeypatch.setattr(pc, "_send_text", send)
    with pytest.raises(pc.PCConsoleError, match="moviste el mouse"):
        pc.type_text("x" * (pc._TYPE_CHUNK * 3))
    assert len(sent) == 1


# strokes (odd/tasks/eris-real-agent.md S4) -----------------------------------

def test_a_stroke_goes_through_every_point_with_the_button_held(desk, monkeypatch):
    seen = []
    real = pc._set_cursor
    monkeypatch.setattr(pc, "_set_cursor", lambda x, y: (real(x, y), seen.append((x, y, len(desk.events)))))
    pc.stroke([(0, 0), (100, 0), (100, 80)])
    assert desk.events == [("button", "left", True), ("button", "left", False)]
    held = [(x, y) for x, y, n in seen if n == 1]
    assert (200, 50) in held and held[-1] == (200, 130)
    assert max(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(held, held[1:])) <= pc._STROKE_PX


def test_the_owner_moving_the_mouse_stops_a_stroke_and_releases_the_button(desk, monkeypatch):
    real = pc._set_cursor

    def grab(x, y):
        real(x, y)
        if desk.events and x > 300:
            desk.cursor = (900, 900)
    monkeypatch.setattr(pc, "_set_cursor", grab)
    with pytest.raises(pc.PCConsoleError, match="moviste el mouse"):
        pc.stroke([(0, 0), (800, 0)])
    assert desk.events[-1] == ("button", "left", False)


def test_a_stroke_needs_two_points(desk):
    with pytest.raises(pc.PCConsoleError):
        pc.stroke([(1, 1)])
    assert not desk.events


def test_it_waits_until_the_owner_leaves_the_pc_alone(desk, monkeypatch):
    idle = iter([0.1, 1.0, 5.0])
    monkeypatch.setattr(pc, "_idle_seconds", lambda: next(idle))
    pc.wait_until_free(quiet=4)
    assert next(idle, "used") == "used"


def test_passing_by_a_corner_while_he_works_does_not_cancel(desk, monkeypatch):
    desk.cursor = (2019, 50)  # closing a maximized window
    idle = iter([0.1, 0.1, 9.0])

    def seconds():
        now = next(idle)
        if now > 1:
            desk.cursor = (900, 600)
        return now
    monkeypatch.setattr(pc, "_idle_seconds", seconds)
    pc.wait_until_free(quiet=4)


def test_his_keyboard_counts_as_using_the_pc(desk, monkeypatch):
    pc.click(10, 20)
    monkeypatch.setattr(pc, "_my_input", pc.time.monotonic() - 10)
    monkeypatch.setattr(pc, "_idle_seconds", lambda: 1.0)  # a key 1 s ago, not hers
    desk.events.clear()
    with pytest.raises(pc.OwnerMoved):
        pc.press("enter")
    assert desk.events == []


def test_her_own_keys_are_not_his(desk, monkeypatch):
    monkeypatch.setattr(pc, "_my_input", pc.time.monotonic())
    monkeypatch.setattr(pc, "_idle_seconds", lambda: 0.0)
    pc.press("enter")
    assert desk.events


def test_an_interrupted_text_says_how_much_was_typed(desk, monkeypatch):
    text = "a" * pc._TYPE_CHUNK + "b" * 5
    pc.click(10, 20)
    monkeypatch.setattr(pc, "_send_text", lambda t: setattr(desk, "cursor", (900, 900)))
    with pytest.raises(pc.OwnerMoved) as e:
        pc.type_text(text)
    assert text[e.value.typed:] == "bbbbb"


def test_the_time_he_uses_the_pc_is_counted_apart_and_told(desk, monkeypatch):
    clock, said = [0.0], []
    monkeypatch.setattr(pc.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(pc, "_sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    monkeypatch.setattr(pc, "_idle_seconds", lambda: 0.0 if clock[0] < 60 else 9.0)
    monkeypatch.setattr(pc, "_last_told", None)
    pc.set_notifier(said.append)
    before = pc.paused_seconds()
    pc.wait_until_free()
    assert 59 <= pc.paused_seconds() - before <= 62
    assert len(said) == 2 and "sigo" in said[0].lower() and "sigo" in said[1].lower()


def test_a_corner_ends_the_wait_for_good(desk, monkeypatch):
    monkeypatch.setattr(pc, "_idle_seconds", lambda: 9.0)  # he left it there
    desk.cursor = (100, 50)
    with pytest.raises(pc.PCConsoleError, match="esquina") as e:
        pc.wait_until_free()
    assert not isinstance(e.value, pc.OwnerMoved)


def test_saying_stop_ends_the_mouse_work(desk):
    from core import work_stop
    work_stop.request()
    try:
        with pytest.raises(pc.PCConsoleError, match="parara"):
            pc.stroke([(0, 0), (50, 50)])
        assert not [e for e in desk.events if e[2:] == (True,)]
    finally:
        work_stop.clear()


def test_a_cursor_reported_one_step_late_is_not_the_owner(desk, monkeypatch):
    """Windows may still answer the previous position; long glides stopped by themselves."""
    late = [desk.cursor, desk.cursor]

    def set_cursor(x, y):
        late[:] = [late[1], (x, y)]
    monkeypatch.setattr(pc, "_set_cursor", set_cursor)
    monkeypatch.setattr(pc, "_get_cursor", lambda: late[0])
    pc.move(1900, 1000)
    late[0] = late[1]
    pc.stroke([(1900, 1000), (100, 100), (900, 100)])
    assert desk.events[-1] == ("button", "left", False)
