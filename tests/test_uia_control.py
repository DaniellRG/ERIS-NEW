"""Tests for actions.uia_control (Windows UI Automation via pywinauto).

Hermetic: fakes the Desktop/UIA layer so no real windows are required and the
module can be imported/used on any platform.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import actions.uia_control as uia
from core import background_input as bi


class _Rect:
    def __init__(self, l, t, r, b):
        self.left, self.top, self.right, self.bottom = l, t, r, b


class _Info:
    def __init__(self, name, control_type, rect, automation_id="aid"):
        self.name = name
        self.control_type = control_type
        self.rectangle = rect
        self.automation_id = automation_id


class _Child:
    def __init__(self, name, control_type, rect, children=None):
        self.element_info = _Info(name, control_type, rect, name.lower().replace(" ", "_"))
        self._children = children or []
        self.clicked = 0
        self.typed = []

    def children(self, **_kw):
        return list(self._children)

    def click_input(self):
        self.clicked += 1

    def type_keys(self, text, with_spaces=False):
        self.typed.append((text, with_spaces))


class _Window:
    def __init__(self, title, children):
        self.window_text = lambda: title
        self._children = children

    def children(self, **_kw):
        return list(self._children)


class _Desktop:
    def __init__(self, windows):
        self._windows = windows

    def windows(self):
        return list(self._windows)


def _sample_desktop():
    btn = _Child("Guardar", "Button", _Rect(10, 20, 90, 50))
    edit = _Child("Nombre", "Edit", _Rect(10, 60, 200, 90))
    win = _Window("Bloc de notas", [btn, edit])
    return _Desktop([win]), win, btn, edit


def test_uia_list_windows(monkeypatch):
    desktop, _win, _btn, _edit = _sample_desktop()
    monkeypatch.setattr(uia, "_get_desktop", lambda: desktop)
    monkeypatch.setattr(uia, "_IS_WINDOWS", True)

    out = uia.uia_control({"action": "list_windows"})

    assert "Bloc de notas" in out


def test_uia_inspect_finds_elements_with_bounds(monkeypatch):
    desktop, _win, _btn, _edit = _sample_desktop()
    monkeypatch.setattr(uia, "_get_desktop", lambda: desktop)
    monkeypatch.setattr(uia, "_IS_WINDOWS", True)

    out = uia.uia_control({"action": "inspect", "window": "Bloc"})

    assert "Guardar" in out
    assert "Button" in out
    assert "Nombre" in out
    assert "Edit" in out
    # bounds rendered
    assert "10" in out and "90" in out


def test_uia_click_invokes_element(monkeypatch):
    desktop, _win, btn, _edit = _sample_desktop()
    monkeypatch.setattr(uia, "_get_desktop", lambda: desktop)
    monkeypatch.setattr(uia, "_IS_WINDOWS", True)
    # These fakes expose no UIA pattern: the window is brought to the front first.
    monkeypatch.setattr(bi, "bring_to_front", lambda hwnd, wait=1.0: True)

    out = uia.uia_control({"action": "click", "window": "Bloc", "name": "Guardar"})

    assert btn.clicked == 1
    low = out.lower()
    assert "guardar" in low or "clic" in low or "click" in low


def test_uia_type_writes_into_element(monkeypatch):
    desktop, _win, _btn, edit = _sample_desktop()
    monkeypatch.setattr(uia, "_get_desktop", lambda: desktop)
    monkeypatch.setattr(uia, "_IS_WINDOWS", True)
    # These fakes expose no UIA pattern: the window is brought to the front first.
    monkeypatch.setattr(bi, "bring_to_front", lambda hwnd, wait=1.0: True)

    out = uia.uia_control({"action": "type", "window": "Bloc", "name": "Nombre", "text": "hola"})

    assert ("hola", True) in edit.typed
    assert "hola" in out.lower() or "escrib" in out.lower() or "ok" in out.lower()


def test_ocr_action_returns_screen_text(monkeypatch):
    monkeypatch.setattr(uia, "_IS_WINDOWS", True)
    monkeypatch.setattr(uia, "_get_desktop", lambda: _Desktop([]))  # pywinauto exists only on Windows
    monkeypatch.setattr(uia, "_ocr_screen", lambda: "Texto leido de la pantalla")
    out = uia.uia_control({"action": "ocr"})
    assert "fallback ocr" in out.lower()
    assert "Texto leido de la pantalla" in out


def test_inspect_falls_back_to_ocr_when_no_uia_elements(monkeypatch):
    desktop = _Desktop([_Window("Ventana sin UIA", [])])
    monkeypatch.setattr(uia, "_get_desktop", lambda: desktop)
    monkeypatch.setattr(uia, "_IS_WINDOWS", True)
    monkeypatch.setattr(uia, "_ocr_screen", lambda: "Contenido por OCR")

    out = uia.uia_control({"action": "inspect", "window": "Ventana"})

    assert "fallback ocr" in out.lower()
    assert "Contenido por OCR" in out


def test_find_falls_back_to_ocr_when_no_match(monkeypatch):
    desktop, _win, _btn, _edit = _sample_desktop()
    monkeypatch.setattr(uia, "_get_desktop", lambda: desktop)
    monkeypatch.setattr(uia, "_IS_WINDOWS", True)
    monkeypatch.setattr(uia, "_ocr_screen", lambda: "sin coincidencia UIA, texto OCR")

    out = uia.uia_control({"action": "find", "window": "Bloc", "name": "Inexistente"})

    assert "fallback ocr" in out.lower()
    assert "texto OCR" in out


def test_ocr_degrades_cleanly_on_failure(monkeypatch):
    def boom():
        raise RuntimeError("no screenshot")

    monkeypatch.setattr(uia, "_IS_WINDOWS", True)
    monkeypatch.setattr(uia, "_get_desktop", lambda: _Desktop([]))  # pywinauto exists only on Windows
    monkeypatch.setattr(uia, "_ocr_screen", boom)
    out = uia.uia_control({"action": "ocr"})
    low = out.lower()
    assert "ocr" in low and ("no" in low or "error" in low)


def test_uia_graceful_on_linux(monkeypatch):
    monkeypatch.setattr(uia, "_IS_WINDOWS", False)

    out = uia.uia_control({"action": "list_windows"})

    low = out.lower()
    assert "windows" in low or "uia" in low
    assert "no" in low or "solo" in low or "dispon" in low


def _nested_desktop():
    # Like Windows 11 Notepad: the text area sits inside unnamed panes.
    doc = _Child("Text editor", "Document", _Rect(14, 97, 770, 702))
    inner = _Child("", "Pane", _Rect(14, 97, 770, 702), [doc])
    menu = _Child("File", "MenuItem", _Rect(14, 64, 60, 97))
    bar = _Child("", "Pane", _Rect(14, 64, 770, 97), [menu])
    win = _Window("nota.txt - Notepad", [_Child("", "Pane", _Rect(0, 0, 1, 1), [inner]), bar])
    return _Desktop([win]), doc, menu


def test_uia_type_reaches_a_nested_text_area_by_role(monkeypatch):
    desktop, doc, _menu = _nested_desktop()
    monkeypatch.setattr(uia, "_get_desktop", lambda: desktop)
    monkeypatch.setattr(uia, "_IS_WINDOWS", True)
    # These fakes expose no UIA pattern: the window is brought to the front first.
    monkeypatch.setattr(bi, "bring_to_front", lambda hwnd, wait=1.0: True)
    out = uia.uia_control({"action": "type", "window": "nota", "control_type": "Document", "text": "hola"})
    assert doc.typed == [("hola", True)]
    assert out == "Escribí 'hola' en 'Text editor'."


def test_uia_inspect_lists_nested_elements(monkeypatch):
    desktop, _doc, _menu = _nested_desktop()
    monkeypatch.setattr(uia, "_get_desktop", lambda: desktop)
    monkeypatch.setattr(uia, "_IS_WINDOWS", True)
    out = uia.uia_control({"action": "inspect", "window": "nota"})
    assert "Text editor | Document" in out and "File | MenuItem" in out
