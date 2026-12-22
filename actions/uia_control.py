# -*- coding: utf-8 -*-
"""UIA control — read and act on Windows UI by element, not coordinates.

Uses pywinauto's ``uia`` backend (Windows UI Automation). Falls back to a
clear "unavailable" message on Linux or when pywinauto is missing; it never
raises into the dispatcher.

Actions:
  list_windows — list top-level window titles.
  inspect      — dump name / role / bounds for a window's immediate children.
  click        — click an element by name (and optional control_type).
  type         — type text into an element by name.
  find         — locate elements by name substring and return their bounds.
"""
from __future__ import annotations

import sys

_IS_WINDOWS = sys.platform == "win32"
_backend = None


def _ocr_screen() -> str:
    """Fallback: capture the screen and read it with ERIS' existing OCR tool.

    Reuses ``actions.ocr_reader`` (Windows native OCR via PowerShell, no new
    deps). Returns the recognized text, or raises into the caller's guard.
    """
    import os
    import tempfile

    from actions.ocr_reader import _ocr_image

    path = os.path.join(tempfile.gettempdir(), "eris_uia_fallback.png")
    if _IS_WINDOWS:
        import pyautogui

        pyautogui.screenshot().save(path)
    else:
        from PIL import ImageGrab

        ImageGrab.grab().save(path)
    try:
        data = _ocr_image(path)
        return str(data.get("text", "") or "")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _ocr_fallback(reason: str) -> str:
    """Return a consistent fallback message for inspect/find/ocr."""
    try:
        text = _ocr_screen().strip()
    except Exception as e:
        return "fallback OCR no disponible ({}): {}.".format(reason, str(e)[:160])
    if not text:
        return "fallback OCR: no se detectó texto en pantalla ({}).".format(reason)
    return "fallback OCR ({}):\n{}".format(reason, text[:2000])


def _get_desktop():
    """Lazily build a pywinauto UIA Desktop. Raises if unavailable on Linux."""
    global _backend
    if not _IS_WINDOWS:
        raise RuntimeError("UIA requiere Windows (backend uia de pywinauto).")
    if _backend is None:
        from pywinauto import Desktop  # imported lazily: only on Windows

        _backend = Desktop(backend="uia")
    return _backend


def _find_window(desktop, title: str):
    title = (title or "").strip().lower()
    for w in desktop.windows():
        try:
            text = w.window_text() or ""
        except Exception:
            continue
        if not title or title in text.lower():
            return w
    return None


_MAX_DEPTH = 8
_MAX_NODES = 600


def _walk(window):
    """Every element inside the window, breadth first (apps nest their controls
    in unnamed panes, e.g. Notepad's text area), bounded in depth and count."""
    level, seen = list(window.children()), 0
    for _depth in range(_MAX_DEPTH):
        nxt = []
        for el in level:
            seen += 1
            if seen > _MAX_NODES:
                return
            yield el
            try:
                nxt.extend(el.children())
            except Exception:
                continue
        if not nxt:
            return
        level = nxt


def _find_element(window, name: str, control_type: str = ""):
    name = (name or "").strip().lower()
    if not name and not control_type:
        return None
    for child in _walk(window):
        info = getattr(child, "element_info", None)
        if info is None:
            continue
        cname = str(getattr(info, "name", "") or "")
        ctype = str(getattr(info, "control_type", "") or "")
        if name and name not in cname.lower():
            continue
        if control_type and control_type.lower() not in ctype.lower():
            continue
        return child
    return None


def _rect_text(el) -> str:
    info = getattr(el, "element_info", None)
    rect = getattr(info, "rectangle", None)
    if rect is None:
        return ""
    try:
        return "({}, {}, {}, {})".format(rect.left, rect.top, rect.right, rect.bottom)
    except Exception:
        return ""


def _list_windows(desktop) -> str:
    lines = []
    for w in desktop.windows():
        try:
            t = (w.window_text() or "").strip()
        except Exception:
            continue
        if t:
            lines.append("- " + t[:120])
    if not lines:
        return "No hay ventanas visibles."
    return "Ventanas:\n" + "\n".join(lines[:30])


def _inspect(desktop, title: str) -> str:
    w = _find_window(desktop, title)
    if w is None:
        return _ocr_fallback("no encontré la ventana '{}'".format(title))
    lines = []
    for child in _walk(w):
        info = getattr(child, "element_info", None)
        if info is None:
            continue
        name = str(getattr(info, "name", "") or "")[:80]
        role = str(getattr(info, "control_type", "") or "")[:24]
        if not name and role in ("Pane", "Group", "Custom", ""):
            continue  # layout containers: their contents are listed instead
        aid = str(getattr(info, "automation_id", "") or "")[:30]
        lines.append("- {} | {} | {} | {}".format(name, role, aid, _rect_text(child)))
    if not lines:
        return _ocr_fallback("la ventana '{}' no expuso elementos UIA".format(title))
    return "Elementos de '{}':\n{}".format(title, "\n".join(lines[:40]))


def _click(desktop, title: str, name: str, control_type: str = "") -> str:
    w = _find_window(desktop, title)
    if w is None:
        return "No encontré la ventana '{}'.".format(title)
    el = _find_element(w, name, control_type)
    if el is None:
        return "No encontré el elemento '{}'.".format(name)
    from core import background_input
    ok, how = background_input.click(w, el)
    if not ok:
        return "No hice clic en '{}': {}.".format(name, how)
    note = " sin necesitar foco" if how == "background" else ""
    return "Clic en '{}' ({}){}.".format(name, _rect_text(el), note)


def _type(desktop, title: str, name: str, text: str, control_type: str = "",
          append: bool = True) -> str:
    w = _find_window(desktop, title)
    if w is None:
        return "No encontré la ventana '{}'.".format(title)
    from core import background_input
    if name or control_type:
        el = _find_element(w, name, control_type)
    else:  # no element named: the window's text area
        el = background_input.editable_element(_walk(w))
    if el is None:
        return "No encontré el elemento '{}'.".format(name or control_type)
    label = name or str(getattr(el.element_info, "name", "") or "") or control_type
    ok, how = background_input.write(w, el, text, append=append)
    if not ok:
        return "No escribí en '{}': {}.".format(label, how)
    note = " (sin necesitar foco)" if how == "background" else ""
    return "Escribí '{}' en '{}'{}.".format(str(text)[:60], label, note)


def _find(desktop, title: str, name: str) -> str:
    w = _find_window(desktop, title)
    if w is None:
        return "No encontré la ventana '{}'.".format(title)
    hits = []
    for child in _walk(w):
        info = getattr(child, "element_info", None)
        if info is None:
            continue
        cname = str(getattr(info, "name", "") or "")
        if name.lower() in cname.lower():
            hits.append("- {} | {} | {}".format(
                cname[:80], str(getattr(info, "control_type", ""))[:24], _rect_text(child)))
    if not hits:
        return _ocr_fallback("sin coincidencia UIA para '{}'".format(name))
    return "Coincidencias:\n" + "\n".join(hits[:20])


def uia_control(parameters: dict, player=None) -> str:
    """Tool entry point. ``parameters`` may be a dict or a JSON string."""
    if isinstance(parameters, str):
        import json

        try:
            parameters = json.loads(parameters)
        except Exception:
            parameters = {}
    params = parameters or {}
    action = str(params.get("action") or "list_windows").lower()
    if not _IS_WINDOWS:
        return "UIA no disponible: este tool requiere Windows (pywinauto uia)."

    try:
        desktop = _get_desktop()
        if action in ("list_windows", "listar_ventanas", "windows"):
            return _list_windows(desktop)
        if action in ("inspect", "inspeccionar", "tree", "arbol"):
            return _inspect(desktop, str(params.get("window") or params.get("title") or ""))
        if action in ("click", "clic", "invoke", "invocar"):
            return _click(desktop, str(params.get("window") or params.get("title") or ""),
                          str(params.get("name") or ""),
                          str(params.get("control_type") or params.get("role") or ""))
        if action in ("type", "escribir", "set_value"):
            return _type(desktop, str(params.get("window") or params.get("title") or ""),
                         str(params.get("name") or ""), str(params.get("text") or ""),
                         str(params.get("control_type") or params.get("role") or ""),
                         append=str(params.get("mode") or "append").lower() != "replace")
        if action in ("find", "buscar", "locate"):
            return _find(desktop, str(params.get("window") or params.get("title") or ""),
                         str(params.get("name") or ""))
        if action in ("ocr", "screenshot", "capturar", "leer_pantalla"):
            return _ocr_fallback("captura explícita")
        return ("Acción desconocida: {}. Acciones: list_windows, inspect, find, click, type, ocr."
                .format(action))
    except Exception as e:
        return "UIA no disponible: {}.".format(str(e)[:200])


if __name__ == "__main__":
    print(uia_control({"action": "list_windows"}))
