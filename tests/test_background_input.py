"""Typing and clicking reach the intended window without focus, or nothing is
typed (eris-foundations S13)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import actions.uia_control as uia  # noqa: E402
from core import background_input as bi  # noqa: E402


class _Info:
    def __init__(self, name, control_type):
        self.name, self.control_type = name, control_type
        self.rectangle = None
        self.automation_id = ""


class _Value:
    def __init__(self, value="", read_only=False):
        self.CurrentValue, self.CurrentIsReadOnly = value, read_only

    def SetValue(self, v):
        self.CurrentValue = v


class _Invoke:
    def __init__(self):
        self.calls = 0

    def Invoke(self):
        self.calls += 1


class _El:
    def __init__(self, name, control_type, value=None, invoke=None):
        self.element_info = _Info(name, control_type)
        self.iface_value = value
        self.iface_invoke = invoke
        self.typed, self.clicked = [], 0

    def children(self, **_kw):
        return []

    def type_keys(self, text, with_spaces=False):
        self.typed.append(text)

    def click_input(self):
        self.clicked += 1


class _Win:
    def __init__(self, title, children):
        self.window_text = lambda: title
        self._children = children
        self.handle = 4242

    def children(self, **_kw):
        return list(self._children)


class _Desk:
    def __init__(self, wins):
        self._wins = wins

    def windows(self):
        return list(self._wins)


def _setup(monkeypatch, *children, front=False):
    win = _Win("nota.txt - Notepad", list(children))
    monkeypatch.setattr(uia, "_get_desktop", lambda: _Desk([win]))
    monkeypatch.setattr(uia, "_IS_WINDOWS", True)
    calls = []
    monkeypatch.setattr(bi, "bring_to_front", lambda hwnd, wait=1.0: calls.append(hwnd) or front)
    return win, calls


def test_text_goes_in_through_the_value_pattern_without_focus(monkeypatch):
    doc = _El("Text editor", "Document", value=_Value("hola"))
    _win, front_calls = _setup(monkeypatch, doc)
    out = uia.uia_control({"action": "type", "window": "nota", "text": " mundo"})
    assert doc.iface_value.CurrentValue == "hola mundo"
    assert doc.typed == [] and front_calls == []
    assert "sin necesitar foco" in out


def test_replace_mode_overwrites_the_text(monkeypatch):
    doc = _El("Text editor", "Document", value=_Value("viejo"))
    _setup(monkeypatch, doc)
    uia.uia_control({"action": "type", "window": "nota", "text": "nuevo", "mode": "replace"})
    assert doc.iface_value.CurrentValue == "nuevo"


def test_without_a_pattern_it_types_only_after_the_window_is_in_front(monkeypatch):
    edit = _El("Nombre", "Edit")
    win, front_calls = _setup(monkeypatch, edit, front=True)
    out = uia.uia_control({"action": "type", "window": "nota", "name": "Nombre", "text": "hola"})
    assert front_calls == [win.handle]
    assert edit.typed == ["hola"]
    assert "sin necesitar foco" not in out


def test_nothing_is_typed_when_the_window_cannot_come_to_the_front(monkeypatch):
    edit = _El("Nombre", "Edit")
    _setup(monkeypatch, edit, front=False)
    out = uia.uia_control({"action": "type", "window": "nota", "name": "Nombre", "text": "hola"})
    assert edit.typed == []
    assert out.startswith("No escribí") and "otra ventana" in out


def test_a_read_only_value_is_not_used(monkeypatch):
    edit = _El("Nombre", "Edit", value=_Value("x", read_only=True))
    _setup(monkeypatch, edit, front=True)
    uia.uia_control({"action": "type", "window": "nota", "name": "Nombre", "text": "hola"})
    assert edit.iface_value.CurrentValue == "x"
    assert edit.typed == ["hola"]


def test_click_uses_the_invoke_pattern_without_the_mouse(monkeypatch):
    btn = _El("Guardar", "Button", invoke=_Invoke())
    _win, front_calls = _setup(monkeypatch, btn)
    out = uia.uia_control({"action": "click", "window": "nota", "name": "Guardar"})
    assert btn.iface_invoke.calls == 1 and btn.clicked == 0 and front_calls == []
    assert "sin necesitar foco" in out


def test_click_is_refused_when_it_would_hit_another_window(monkeypatch):
    btn = _El("Guardar", "Button")
    _setup(monkeypatch, btn, front=False)
    out = uia.uia_control({"action": "click", "window": "nota", "name": "Guardar"})
    assert btn.clicked == 0
    assert out.startswith("No hice clic")


def test_write_to_window_finds_the_text_area(monkeypatch):
    doc = _El("Text editor", "Document", value=_Value(""))
    _setup(monkeypatch, _El("File", "MenuItem"), doc)
    monkeypatch.setattr(bi.os, "name", "nt")
    assert bi.write_to_window("nota", "hola") == (True, "background")
    assert doc.iface_value.CurrentValue == "hola"
    assert bi.write_to_window("no existe", "x")[0] is False


def test_native_ui_types_into_the_named_window(monkeypatch):
    import actions.native_ui as nu
    got = []
    monkeypatch.setattr(bi, "write_to_window", lambda t, x, append=True: got.append((t, x)) or (True, "background"))
    if getattr(nu, "gw", None) is None:
        monkeypatch.setattr(nu, "gw", object(), raising=False)
    out = nu.native_ui({"action": "type_in_window", "window_title": "Notepad", "text": "hola"})
    assert got == [("Notepad", "hola")]
    assert "Notepad" in out


def test_computer_control_type_with_a_window_does_not_use_the_focus(monkeypatch):
    import actions.computer_control as cc
    got = []
    monkeypatch.setattr(bi, "write_to_window", lambda t, x, append=True: got.append((t, x, append)) or (True, "background"))
    monkeypatch.setattr(cc, "_type_text", lambda *a, **k: (_ for _ in ()).throw(AssertionError("typed into focus")))
    if cc.pyautogui is None:
        monkeypatch.setattr(cc, "pyautogui", object())
    out = cc.computer_control({"action": "type", "window": "Notepad", "text": "hola", "clear_first": False})
    assert got == [("Notepad", "hola", True)]
    assert "Notepad" in out


class _Keys:
    """pyautogui, only writing down what it was asked."""

    def __init__(self):
        self.sent = []

    def hotkey(self, *keys):
        self.sent.append("+".join(keys))

    press = hotkey


def test_typing_in_his_window_adds_unless_he_asked_to_replace(monkeypatch):
    """It used to replace by default: his whole note was lost."""
    import actions.computer_control as cc
    got = []
    monkeypatch.setattr(bi, "write_to_window", lambda t, x, append=True: got.append(append) or (True, "background"))
    monkeypatch.setattr(cc, "pyautogui", _Keys())
    cc.computer_control({"action": "type", "window": "Notepad", "text": "hola"})
    cc.computer_control({"action": "type", "window": "Notepad", "text": "hola", "clear_first": True})
    assert got == [True, False]


def test_a_field_is_emptied_without_ctrl_a(monkeypatch):
    """Ctrl+A opens a file in a Spanish Notepad."""
    import actions.computer_control as cc
    keys = _Keys()
    monkeypatch.setattr(cc, "pyautogui", keys)
    monkeypatch.setattr(cc, "pyperclip", type("Clip", (), {"copy": staticmethod(lambda text: None)}))
    cc.computer_control({"action": "type", "text": "hola"})
    assert keys.sent == ["ctrl+v"]
    cc.computer_control({"action": "type", "text": "hola", "clear_first": True})
    cc.computer_control({"action": "clear_field"})
    assert keys.sent[1:] == ["ctrl+home", "ctrl+shift+end", "ctrl+v", "ctrl+home", "ctrl+shift+end", "delete"]


@pytest.mark.parametrize("by_menu, said, keys_sent", [
    (True, "Guardado", []), (False, "nombre", []), (None, "Ctrl+S", ["ctrl+s"])])
def test_saving_uses_the_menu_of_the_program_and_never_claims_more(monkeypatch, by_menu, said, keys_sent):
    import actions.computer_control as cc
    from core import program_ui
    keys = _Keys()
    monkeypatch.setattr(cc, "pyautogui", keys)
    monkeypatch.setattr(bi, "foreground_hwnd", lambda: 7)
    monkeypatch.setattr(program_ui.Window, "save", lambda self: by_menu)
    out = cc.computer_control({"action": "save"})
    assert said in out and keys.sent == keys_sent and (by_menu or "Guardado" not in out)


def test_open_and_type_never_pastes_without_its_window(monkeypatch):
    import actions.computer_control as cc
    src = Path(cc.__file__).read_text(encoding="utf-8")
    body = src[src.index("def _open_app_and_type"):src.index("def _type_into_window")]
    assert "pyautogui.hotkey(\"ctrl\", \"v\")" not in body
    assert "write_to_window" in body
