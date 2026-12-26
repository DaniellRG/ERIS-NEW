"""Type and click in a window that is not in front (eris-foundations S13).

Tools used to activate the window and then send keystrokes or Ctrl+V to
whatever had focus; when Windows refused the focus change, or the owner clicked
somewhere else, the text landed in another window.

Order of attempts:
1. UI Automation patterns, which need no focus: ``ValuePattern.SetValue`` for
   text (Win11 Notepad's ``RichEditD2DPT`` document accepts it while minimized),
   ``InvokePattern`` / ``TogglePattern`` / ``SelectionItemPattern`` for clicks.
2. Bring the window to the front and check it really is the foreground window;
   only then send keystrokes or a real click.
3. Otherwise refuse: nothing is typed into another window.
"""
from __future__ import annotations

import os
import re
import time
from typing import Optional

_EDIT_TYPES = ("Document", "Edit")


def _log(msg: str) -> None:
    print(msg, flush=True)


# ── Windows foreground ──

def _user32():
    import ctypes
    return ctypes.windll.user32


def foreground_hwnd() -> int:
    if os.name != "nt":
        return 0
    try:
        return int(_user32().GetForegroundWindow() or 0)
    except Exception:
        return 0


def is_foreground(hwnd: int) -> bool:
    return bool(hwnd) and foreground_hwnd() == int(hwnd)


def bring_to_front(hwnd: int, wait: float = 1.0) -> bool:
    """Restore and activate the window; True only when it is really in front."""
    if os.name != "nt" or not hwnd:
        return False
    try:
        import ctypes
        user32 = _user32()
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        fg = user32.GetForegroundWindow()
        kernel = ctypes.windll.kernel32
        here = kernel.GetCurrentThreadId()
        there = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        attached = bool(there and there != here and user32.AttachThreadInput(here, there, True))
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(here, there, False)
    except Exception:
        return False
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if is_foreground(hwnd):
            return True
        time.sleep(0.05)
    return is_foreground(hwnd)


def window_handle(window) -> int:
    for attr in ("handle",):
        try:
            value = getattr(window, attr, None)
            if value:
                return int(value)
        except Exception:
            pass
    try:
        return int(window.element_info.handle or 0)
    except Exception:
        return 0


# ── UI Automation patterns ──

def _pattern(el, name: str):
    try:
        return getattr(el, name)
    except Exception:
        return None


def set_text(el, text: str, append: bool = True) -> Optional[str]:
    """Write through ValuePattern; the value read back, or None if unsupported."""
    vp = _pattern(el, "iface_value")
    if vp is None:
        return None
    try:
        if getattr(vp, "CurrentIsReadOnly", False):
            return None
        current = (vp.CurrentValue or "") if append else ""
        vp.SetValue(current + text)
        return vp.CurrentValue or ""
    except Exception:
        return None


def invoke(el) -> bool:
    """Press a button, toggle a box or select an item without the mouse."""
    for name, method in (("iface_invoke", "Invoke"), ("iface_toggle", "Toggle"),
                         ("iface_selection_item", "Select")):
        pat = _pattern(el, name)
        if pat is None:
            continue
        try:
            getattr(pat, method)()
            return True
        except Exception:
            continue
    return False


def editable_element(elements):
    """First text area (Document/Edit) that accepts ValuePattern."""
    fallback = None
    for el in elements:
        info = getattr(el, "element_info", None)
        ctype = str(getattr(info, "control_type", "") or "")
        if ctype not in _EDIT_TYPES:
            continue
        vp = _pattern(el, "iface_value")
        if vp is not None and not getattr(vp, "CurrentIsReadOnly", False):
            return el
        fallback = fallback or el
    return fallback


def _norm(s: str) -> str:
    return (s or "").replace("\r\n", "\n").replace("\r", "\n")


def write(window, el, text: str, append: bool = True) -> tuple:
    """(ok, how) writing text into ``el`` of ``window``.

    ``how`` is ``"background"`` (ValuePattern, no focus needed), ``"front"``
    (window brought to the front and checked, then keystrokes), or the reason
    nothing was written.
    """
    back = set_text(el, text, append)
    if back is not None and _norm(text).strip() in _norm(back):
        return True, "background"
    hwnd = window_handle(window)
    if not bring_to_front(hwnd):
        return False, ("no pude escribir sin foco y Windows no dejó traer la ventana al "
                       "frente; no escribí nada para no escribir en otra ventana")
    try:
        el.type_keys(text, with_spaces=True, with_newlines=True)
    except TypeError:
        el.type_keys(text, with_spaces=True)
    return True, "front"


def click(window, el) -> tuple:
    """(ok, how) clicking ``el``: a UIA pattern first, a real click only in front."""
    if invoke(el):
        return True, "background"
    hwnd = window_handle(window)
    if not bring_to_front(hwnd):
        return False, ("no pude hacer clic sin foco y Windows no dejó traer la ventana al "
                       "frente; no hice clic para no tocar otra ventana")
    el.click_input()
    return True, "front"


def _is_paint(window) -> bool:
    try:
        return re.search(r"(^|[-–] )Paint$", window.window_text() or "") is not None
    except Exception:
        return False


# Text there is a command the permission gate never judged.
_TERMINALS = ("CASCADIA_HOSTING_WINDOW_CLASS", "ConsoleWindowClass", "mintty", "PuTTY")


def _press_keys(window, title: str, text: str) -> tuple:
    """(ok, how) typing into a program without a text box (Calculator, a game):
    in front, checked, and only when the owner is not using the PC."""
    if getattr(window.element_info, "class_name", "") in _TERMINALS:
        return False, "'{}' es una terminal: los comandos van con la herramienta shell".format(title)
    from core import pc_console
    hwnd, left = window_handle(window), text
    try:
        pc_console.wait_until_free(quiet=2)
        while True:
            if not bring_to_front(hwnd):
                return False, "Windows no dejó traer '{}' al frente; no escribí nada".format(title)
            time.sleep(0.3)
            pc_console.begin()
            if not is_foreground(hwnd):
                return False, "'{}' dejó de estar al frente; no escribí nada".format(title)
            try:
                pc_console.type_text(left)
                break
            except pc_console.OwnerMoved as e:  # he needs the PC: wait, then only what is left
                left = left[e.typed:]
                pc_console.wait_until_free()
    except pc_console.PCConsoleError as e:
        return False, str(e)
    _log("[ERIS] Escribí en '{}' (teclas)".format(title))
    return True, "keys"


def window_says(title: str, limit: int = 300) -> str:
    """What a window shows now, as Windows reads it aloud: proof of what the keys did."""
    from actions.uia_control import _find_window, _get_desktop, _walk
    try:
        time.sleep(0.4)
        window = _find_window(_get_desktop(), title)
        names = [e.element_info.name.strip() for e in _walk(window)
                 if e.element_info.control_type == "Text" and (e.element_info.name or "").strip()]
    except Exception:
        return ""
    return " · ".join(dict.fromkeys(names))[:limit]


def write_to_window(title: str, text: str, append: bool = True) -> tuple:
    """Find a window by (part of) its title and write into its text area."""
    if os.name != "nt":
        return False, "solo funciona en Windows"
    from actions.uia_control import _find_window, _get_desktop, _walk
    window = _find_window(_get_desktop(), title)
    if window is None:
        return False, "no encontré la ventana '{}'".format(title)
    if _is_paint(window):
        # Its only text boxes are toolbar fields: text there draws nothing.
        return False, ("en Paint se dibuja, no se escribe; no dibujé ni escribí nada (no digas que "
                       "dibujaste). Para dibujar ahí de verdad usá draw_picture")
    el = editable_element(_walk(window))
    if el is None:
        return _press_keys(window, title, text)
    ok, how = write(window, el, text, append)
    if ok:
        try:
            how_title = window.window_text()
        except Exception:
            how_title = title
        _log("[ERIS] Escribí en '{}' ({})".format(how_title, how))
    return ok, how
