"""A program's window, read from Windows itself and used without the mouse.

UI Automation brings a whole window in one request (about 0.1 s for 900 elements), so ERIS
sees a program as a numbered list of controls: no screenshot, no mouse, also behind the
owner's windows. The method (read, act, look again) comes from CLI-Anything (HKUDS); no
code was copied. See odd/tasks/eris-programs.md.

COM: every call runs in a short thread of the multithreaded apartment, which one parked
thread keeps alive, so no caller's own COM mode matters and a frozen program only costs
its time limit.
"""
from __future__ import annotations

import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field

READ_LIMIT, PRESS_LIMIT = 8.0, 3.0  # seconds a program may take to answer
SETTLE = 0.25                       # between two looks while a window changes
_READ_TEXT = 4000                   # characters of a document worth reading
VALUE_SHOWN = 300                   # characters of a field kept in the list

_ROLES = {50000: "Button", 50002: "CheckBox", 50003: "ComboBox", 50004: "Edit", 50005: "Hyperlink", 50006: "Image",
          50007: "ListItem", 50008: "List", 50009: "Menu", 50010: "MenuBar", 50011: "MenuItem", 50012: "ProgressBar",
          50013: "RadioButton", 50014: "ScrollBar", 50015: "Slider", 50016: "Spinner", 50017: "StatusBar",
          50018: "Tab", 50019: "TabItem", 50020: "Text", 50021: "ToolBar", 50022: "ToolTip", 50023: "Tree",
          50024: "TreeItem", 50025: "Custom", 50026: "Group", 50027: "Thumb", 50028: "DataGrid", 50029: "DataItem",
          50030: "Document", 50031: "SplitButton", 50032: "Window", 50033: "Pane", 50034: "Header",
          50035: "HeaderItem", 50036: "Table", 50037: "TitleBar", 50038: "Separator"}
_SAID = {"Button": "botón", "SplitButton": "botón", "MenuItem": "menú", "CheckBox": "casilla", "RadioButton": "opción",
         "TabItem": "pestaña", "Edit": "campo", "Document": "texto", "ComboBox": "lista desplegable",
         "ListItem": "elemento", "TreeItem": "rama", "Hyperlink": "enlace", "Slider": "deslizador",
         "Spinner": "número", "DataItem": "fila", "HeaderItem": "columna"}
_FIELDS = ("Edit", "Document", "ComboBox", "Spinner", "Slider")
_AREAS = ("Group", "ToolBar", "Pane", "Menu", "MenuBar", "Tab", "List", "Tree", "DataGrid", "Table", "Window", "Custom",
          "StatusBar", "Document")
_LISTS = ("ListItem", "TreeItem", "DataItem", "Hyperlink")
_PER_LIST = 25  # rows of one long list worth showing
_BROWSERS = ("firefox", "chrome", "msedge", "opera", "brave", "vivaldi")
_TERMINALS = ("CASCADIA_HOSTING_WINDOW_CLASS", "ConsoleWindowClass", "mintty", "PuTTY")
# What each ability is called in UI Automation, and the ability each kind of control prefers.
_WAYS = {"press": ("Invoke", "Invoke"), "toggle": ("Toggle", "Toggle"), "select": ("SelectionItem", "Select"),
         "expand": ("ExpandCollapse", "Expand"), "default": ("LegacyIAccessible", "DoDefaultAction")}
_KEY_WORDS = {"control": "ctrl", "mayus": "shift", "mayusculas": "shift", "supr": "delete", "del": "delete", "inicio": "home",
              "fin": "end", "intro": "enter", "entrar": "enter", "return": "enter", "espacio": "space", "escape": "esc",
              "retroceso": "backspace", "windows": "win"}
_OWN_WAY = {"CheckBox": "toggle", "TabItem": "select", "RadioButton": "select", "ListItem": "select",
            "TreeItem": "select", "DataItem": "select", "MenuItem": "expand", "ComboBox": "expand"}


class ProgramError(Exception):
    """The program could not be read or used; the text is for the owner."""


@dataclass
class Row:
    """One element as Windows gives it, in reading order."""
    role: str
    name: str = ""
    depth: int = 0
    id: str = ""
    value: str = ""
    shortcut: str = ""
    help: str = ""
    on: bool | None = None
    open: bool | None = None
    enabled: bool = True
    hidden: bool = False
    password: bool = False
    readonly: bool = False
    can: frozenset = frozenset()
    box: tuple = ()
    hwnd: int = 0
    el: object = field(default=None, repr=False)


@dataclass
class Control:
    """Something she can press or write in, with the number she uses to name it."""
    n: int
    role: str
    name: str
    id: str = ""
    value: str = ""
    shortcut: str = ""
    on: bool | None = None
    open: bool | None = None
    enabled: bool = True
    hidden: bool = False
    password: bool = False
    can: frozenset = frozenset()
    box: tuple = ()
    where: str = ""
    el: object = field(default=None, repr=False)


@dataclass
class Screen:
    title: str
    controls: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    menus: bool = False  # it has a menu of its own, where its shortcuts are shown

    def get(self, n) -> Control | None:
        return next((c for c in self.controls if c.n == n), None)


# ── from elements to a numbered list ─────────────────────────────────────────

def fold(text: str) -> str:
    norm = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(c for c in norm if not unicodedata.combining(c))


def steady(name: str) -> str:
    """A name without its counters: "Mensajes (12)" and "Mensajes (3)" are the same button."""
    return re.sub(r"\s+", " ", re.sub(r"[\W_]*\d+[\W_]*", " ", fold(name))).strip() or fold(name).strip()


def combo(said: str) -> str:
    """A shortcut in one way of writing: "Ctrl + Mayús + S" is "ctrl+shift+s"."""
    keys = [_KEY_WORDS.get(k, k) for k in (part.strip() for part in fold(said).split("+")) if k]
    held = [m for m in ("ctrl", "alt", "shift", "win") if m in keys]
    return "+".join([*held, *(k for k in keys if k not in held)])


def _stems(text: str) -> set:
    return {w[:5] for w in re.findall(r"[a-z0-9]{3,}", fold(text))}


def _lines(text: str) -> str:
    """The text with its line breaks in sight: two joined lines read as a mistake."""
    return re.sub(r"\r\n|\r|\n", "⏎", str(text or "")).strip("⏎")


def _ends(text: str, most: int) -> str:
    """A long text by its beginning and its end, where what was just added is."""
    head = most // 3
    return text if len(text) <= most else f"{text[:head]} … {text[len(text) - (most - head - 3):]}"


def _active(row: Row, leaf: bool, inside: str) -> bool:
    """Is it something to press or fill? ``inside`` is the name of the control that holds it."""
    if row.readonly and row.role in ("Edit", "Document"):
        return False
    if row.role in _LISTS:
        return bool(set(row.can) - {"value"})  # a bare list row only holds other controls
    if row.role in _SAID:
        return True
    return leaf and bool(set(row.can) & {"press", "toggle", "select"}) and row.name != inside


def build(title: str, rows: list) -> Screen:
    """The controls of a window, numbered in reading order, and the texts around them."""
    screen, areas, label, skip, holder = Screen(title=title), [], "", None, (0, "")
    page, seen = None, set()  # the depth of the web page or text we are in; the controls already listed
    for i, row in enumerate(rows):
        if skip is not None:
            if row.depth > skip:
                continue  # inside the title bar or a scroll bar
            skip = None
        while areas and areas[-1][0] >= row.depth:
            areas.pop()
        if page is not None and row.depth <= page:
            page = None
        if page is None and row.role == "Document":
            page = row.depth
        elif page is None and row.role == "MenuItem" and "expand" in row.can:
            screen.menus = True
        if row.role in ("TitleBar", "ScrollBar"):
            skip = row.depth
            continue
        name = " ".join((row.name or "").split())
        if row.role == "Text" or (row.readonly and row.role == "Edit"):
            text = f"{name}: {row.value}" if row.role == "Edit" and row.value and row.value != name else name
            label = name or label
            if text and text not in screen.texts:
                screen.texts.append(text)
            continue
        if row.depth <= holder[0]:
            holder = (0, "")
        if _active(row, i + 1 == len(rows) or rows[i + 1].depth <= row.depth, holder[1]):
            holder = (row.depth, row.name)
            name = name or " ".join((row.help or "").split())
            if not name and row.role in _FIELDS:
                name = label or (areas[-1][1] if areas else "") or row.id
            # an open menu is a window of its own and also hangs from the program's window
            twin = (row.role, row.name, row.id, row.box) if row.box and row.box[2] > row.box[0] else None
            if name and (twin is None or twin not in seen):
                seen.add(twin)
                screen.controls.append(Control(
                    n=len(screen.controls) + 1, role=row.role, name=name[:120], id=row.id,
                    value="" if row.password else _ends(_lines(row.value), VALUE_SHOWN), shortcut=row.shortcut, on=row.on, open=row.open,
                    enabled=row.enabled, hidden=row.hidden, password=row.password, can=frozenset(row.can), box=row.box,
                    where=areas[-1][1] if areas else "", el=row.el))
        if row.role in _AREAS and name and row.depth and name != title:
            areas.append((row.depth, name[:50]))
    taken = {c.name for c in screen.controls}
    screen.texts = [t for t in screen.texts if t not in taken]
    return screen


def _state(c: Control) -> str:
    said = []
    if c.password:
        said.append("campo de contraseña: no lo toques")
    if c.on is not None and c.role in ("CheckBox", "Button", "SplitButton", "MenuItem"):
        said.append("marcada" if c.on else "sin marcar")
    elif c.on:
        said.append("elegida")
    if c.open is not None:
        said.append("abierto" if c.open else "cerrado")
    if not c.enabled:
        said.append("desactivado")
    return ", ".join(said)


def line(c: Control) -> str:
    text = f"{c.n} {_SAID.get(c.role, 'control')} «{c.name[:70]}»"
    if c.value and c.value != c.name and c.role != "Hyperlink":
        text += f" = «{_ends(c.value, 120)}»"
    if c.shortcut:
        text += f" ({c.shortcut})"
    state = _state(c)
    return text + (f" ({state})" if state else "")


def _chosen(controls: list, goal: str, limit: int) -> list:
    """What fits: controls that share a word with the goal first, then what is in sight, in
    reading order; a long list only shows its first rows."""
    wanted, kept, rows = _stems(goal), [], {}
    for c in controls:
        named = bool(wanted & _stems(c.name))
        if c.role in _LISTS and not named:
            rows[c.where, c.role] = rows.get((c.where, c.role), 0) + 1
            if rows[c.where, c.role] > _PER_LIST:
                continue
        kept.append((0 if named else 2 if c.hidden else 1, c))
    best = sorted(kept, key=lambda k: k[0])[:limit]
    return sorted((c for _, c in best), key=lambda c: c.n)


def describe(screen: Screen, goal: str = "", limit: int = 140) -> str:
    """The window in words: numbered controls by area, then the texts in sight."""
    shown, where = _chosen(screen.controls, goal, limit), ""
    lines = [f"VENTANA: {screen.title}"]
    for c in shown:
        if c.where != where:
            where = c.where
            lines.append(f"[{where}]")
        lines.append(line(c))
    left = len(screen.controls) - len(shown)
    if left:
        lines.append(f"(hay {left} más que no entran acá)")
    if screen.texts:
        lines.append("TEXTOS: " + " · ".join(t[:120] for t in screen.texts)[:1500])
    return "\n".join(lines)


def match(screen: Screen, step: dict) -> Control | None:
    """The control a remembered step talks about, although a counter or its id changed."""
    name, ident, best, points = steady(step.get("name") or ""), step.get("id") or "", None, 0
    for c in screen.controls:
        score = 3 * bool(name and steady(c.name) == name) + 3 * bool(ident and c.id == ident)
        if not score or c.role != step.get("role"):
            continue
        score += (c.where == step.get("where")) + c.enabled
        if score > points:
            best, points = c, score
    return best


def _labels(screen: Screen) -> dict:
    found = {}
    for c in screen.controls:
        state = _state(c)
        text = c.name + (f" ({state})" if state else "") + (f" = {_ends(c.value, 80)}" if c.value and c.role in _FIELDS else "")
        found.setdefault(steady(text) + ("|" + fold(c.value) if c.role in _FIELDS else ""), text)
    for t in screen.texts:
        found.setdefault(steady(t), t)
    return found


def numbers(before: Screen, after: Screen) -> list:
    """Texts whose figures moved: the result of a calculator, a volume, a clock."""
    old = {t for t in before.texts} | {f"{c.name}: {c.value}" for c in before.controls if c.value}
    new = [t for t in after.texts] + [f"{c.name}: {c.value}" for c in after.controls if c.value]
    return [t for t in new if t not in old and re.search(r"\d", t)][:8]


def changes(before: Screen, after: Screen) -> tuple[list, list]:
    """(what appeared, what went away) between two looks; a moving counter is no change."""
    old, new = _labels(before), _labels(after)
    return ([t for k, t in new.items() if k not in old][:12], [t for k, t in old.items() if k not in new][:12])


# ── Windows ──────────────────────────────────────────────────────────────────

_uia: dict = {}
_uia_lock = threading.Lock()


def _keep_apartment(ready: threading.Event) -> None:
    import comtypes
    import comtypes.client
    try:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        dll = comtypes.client.GetModule("UIAutomationCore.dll")
        uia = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=dll.IUIAutomation)
        try:
            limits = uia.QueryInterface(dll.IUIAutomation2)
            limits.ConnectionTimeout, limits.TransactionTimeout = 2000, int(READ_LIMIT * 1000)
        except Exception:
            pass  # an older Windows keeps its own limits
        _uia["dll"], _uia["uia"] = dll, uia
    except Exception as e:
        _uia["error"] = e
    ready.set()
    threading.Event().wait()  # the apartment lives as long as this thread


def _automation() -> tuple:
    if os.name != "nt":
        raise ProgramError("Leer los botones de un programa solo funciona en Windows.")
    with _uia_lock:
        if "uia" not in _uia:
            import comtypes  # noqa: F401 - imported here: its import picks a COM mode for the importing thread
            _uia.clear()
            ready = threading.Event()
            threading.Thread(target=_keep_apartment, args=(ready,), daemon=True, name="eris-program-com").start()
            ready.wait(20)
    if "uia" not in _uia:
        raise ProgramError(f"Windows no me dejó leer las ventanas ({_uia.get('error')}).")
    return _uia["dll"], _uia["uia"]


def _run(work, limit: float):
    """``work()`` in the shared apartment; TimeoutError when the program does not answer."""
    out: dict = {}

    def body():
        import comtypes
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        try:
            out["value"] = work()
        except Exception as e:
            out["error"] = e
        finally:
            comtypes.CoUninitialize()
    thread = threading.Thread(target=body, daemon=True, name="eris-program-ui")
    thread.start()
    thread.join(limit)
    if thread.is_alive():
        raise TimeoutError
    if "error" in out:
        raise out["error"]
    return out.get("value")


_PROPERTIES = ("Name", "ControlType", "AutomationId", "IsEnabled", "IsOffscreen", "BoundingRectangle", "AcceleratorKey",
               "HelpText", "IsPassword", "NativeWindowHandle", "ToggleToggleState", "SelectionItemIsSelected",
               "ExpandCollapseExpandCollapseState", "ValueValue", "ValueIsReadOnly", "RangeValueValue",
               "LegacyIAccessibleDefaultAction") + tuple(
    f"Is{p}PatternAvailable" for p in ("Invoke", "Toggle", "SelectionItem", "ExpandCollapse", "Value", "RangeValue"))


def _rows(hwnd: int) -> list:
    """Every element of a window, asked for at once."""
    dll, uia = _automation()
    ids = {p: getattr(dll, f"UIA_{p}PropertyId") for p in _PROPERTIES}

    def work():
        request = uia.CreateCacheRequest()
        for pid in ids.values():
            request.AddProperty(pid)
        request.TreeScope = dll.TreeScope_Subtree
        request.TreeFilter = uia.ControlViewCondition
        found, stack = [], [(uia.ElementFromHandleBuildCache(hwnd, request), 0)]
        while stack:
            el, depth = stack.pop()
            found.append(_row(el, depth, ids))
            children = el.GetCachedChildren()
            if children:
                stack.extend((children.GetElement(i), depth + 1) for i in reversed(range(children.Length)))
        return found
    return _run(work, READ_LIMIT + 2)


def _row(el, depth: int, ids: dict) -> Row:
    def get(name, default=None):
        value = el.GetCachedPropertyValue(ids[name])
        return default if value is None else value
    can = {ability for ability, p in (("press", "Invoke"), ("toggle", "Toggle"), ("select", "SelectionItem"),
                                      ("expand", "ExpandCollapse"), ("value", "Value"), ("range", "RangeValue"))
           if get(f"Is{p}PatternAvailable") is True}
    if str(get("LegacyIAccessibleDefaultAction") or ""):
        can.add("default")
    opened = get("ExpandCollapseExpandCollapseState") if "expand" in can else None
    if opened == 3:  # a leaf: nothing to open
        can.discard("expand")
    password = get("IsPassword") is True
    value = "" if password else str(get("ValueValue") or "") if "value" in can else ""
    if not value and "range" in can:
        value = f"{float(get('RangeValueValue') or 0):g}"
    r = el.CachedBoundingRectangle
    on = {0: False, 1: True}.get(get("ToggleToggleState")) if "toggle" in can else (
        bool(get("SelectionItemIsSelected")) if "select" in can else None)
    return Row(role=_ROLES.get(get("ControlType"), "Custom"), name=str(get("Name") or ""), depth=depth,
               id=str(get("AutomationId") or ""), value=value, shortcut=str(get("AcceleratorKey") or ""),
               help=str(get("HelpText") or ""), on=on, open={0: False, 1: True, 2: True}.get(opened),
               enabled=get("IsEnabled") is not False, hidden=get("IsOffscreen") is True, password=password,
               readonly="value" in can and get("ValueIsReadOnly") is True, can=frozenset(can),
               box=(r.left, r.top, r.right, r.bottom), hwnd=int(get("NativeWindowHandle") or 0), el=el)


def _call(el, pattern: str, method: str, *args) -> bool:
    """One UI Automation action. A call that does not come back opened a dialog and waits
    for it, so the control was pressed."""
    dll, _ = _automation()

    def work():
        found = el.GetCurrentPattern(getattr(dll, f"UIA_{pattern}PatternId"))
        if not found:
            return False
        getattr(found.QueryInterface(getattr(dll, f"IUIAutomation{pattern}Pattern")), method)(*args)
        return True
    try:
        return bool(_run(work, PRESS_LIMIT))
    except TimeoutError:
        return True
    except Exception:
        return False


def _value(el) -> str:
    """What a field holds now."""
    dll, _ = _automation()

    def work():
        for pattern, read in (("Value", lambda p: p.CurrentValue), ("Text", lambda p: p.DocumentRange.GetText(_READ_TEXT))):
            found = el.GetCurrentPattern(getattr(dll, f"UIA_{pattern}PatternId"))
            if found:
                text = read(found.QueryInterface(getattr(dll, f"IUIAutomation{pattern}Pattern")))
                if text:
                    return text
        return ""
    try:
        return _run(work, PRESS_LIMIT) or ""
    except Exception:
        return ""


def _select_all(el) -> bool:
    """Select everything in a field without a shortcut: Ctrl+A is "open" in a Spanish Notepad."""
    dll, _ = _automation()

    def work():
        found = el.GetCurrentPattern(dll.UIA_TextPatternId)
        if not found:
            return False
        found.QueryInterface(dll.IUIAutomationTextPattern).DocumentRange.Select()
        return True
    try:
        return bool(_run(work, PRESS_LIMIT))
    except Exception:
        return False


def _user32():
    import ctypes
    return ctypes.windll.user32


def _minimized(hwnd: int) -> bool:
    return bool(_user32().IsIconic(hwnd))


def _class_name(hwnd: int) -> str:
    if os.name != "nt":
        return ""
    import ctypes
    buf = ctypes.create_unicode_buffer(256)
    _user32().GetClassNameW(hwnd, buf, 256)
    return buf.value


def _pid(hwnd: int) -> int:
    import ctypes
    from ctypes import wintypes
    pid = wintypes.DWORD()
    _user32().GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return pid.value


def _mine(hwnd: int) -> bool:
    """ERIS's own window, or her body on the desktop."""
    if _pid(hwnd) == os.getpid():
        return True
    try:
        from core import eris_body
        return hwnd == eris_body.window()
    except Exception:
        return False


def _is_site(title: str, words: set) -> bool:
    """A page of that site, not one that talks about it: a site writes its name alone between dashes."""
    from actions.open_app import _norm
    for part in re.split(r"\s[-–—|·]\s", title):
        said = set(_norm(re.sub(r"\s(and|y) \d+ .*$", "", part)).split())
        if words <= said and len(said) <= len(words) + 1:
            return True
    return False


def find_window(program: str) -> int:
    """The window of a program the owner names, or 0. The program that owns the window counts
    more than its title: a page about OBS in the browser is not OBS. What is not installed may
    be a site open in the browser (YouTube)."""
    from actions import open_app as apps
    entry = apps._find_start_app(program, apps._start_apps())
    names, exe = [program], ""
    if entry:
        names.append(entry[0])
        if entry[1].lower().endswith(".exe"):
            exe = os.path.splitext(entry[1].replace("\\", "/").rsplit("/", 1)[-1])[0].lower()
    words = apps._name_words(*names) or set(apps._norm(program).split())
    best, points = 0, 0
    for hwnd, title in apps._top_windows().items():  # the one in front comes first
        own = apps._window_program(hwnd)
        if exe and own == exe:
            score = 8
        elif any(w in apps._norm(own) for w in words):
            score = 6
        elif own not in _BROWSERS and words & set(apps._norm(title).split()):
            score = 4 if words <= set(apps._norm(re.split(r" [-–—] |: ", title)[-1]).split()) else 2
        elif own in _BROWSERS and not entry and _is_site(title, words):
            score = 2
        else:
            continue
        if _mine(hwnd):
            continue
        score -= _minimized(hwnd)
        if score > points:
            best, points = hwnd, score
    return best


def _family(hwnd: int) -> list:
    """The dialogs and open menus of a window's program, front first."""
    import ctypes
    from ctypes import wintypes
    user32, pid, found = _user32(), _pid(hwnd), []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(h, _):
        if h != hwnd and user32.IsWindowVisible(h) and _pid(h) == pid:
            box = wintypes.RECT()
            user32.GetWindowRect(wintypes.HWND(h), ctypes.byref(box))
            if (user32.GetWindow(h, 4) or _class_name(h) == "#32768") and box.right - box.left > 20 and box.bottom > box.top:
                found.append(h)
        return True
    user32.EnumWindows(look, 0)
    return found


class Window:
    """One program she works in."""

    def __init__(self, hwnd: int):
        self.hwnd = hwnd
        self._his = 0  # the window he had in front when hers had to take its place

    @property
    def title(self) -> str:
        import ctypes
        buf = ctypes.create_unicode_buffer(512)
        _user32().GetWindowTextW(self.hwnd, buf, 512)
        return buf.value

    def alive(self) -> bool:
        return bool(_user32().IsWindow(self.hwnd))

    def show(self) -> None:
        """Let him see it, without the focus; a minimized window has no controls to read."""
        user32 = _user32()
        if user32.IsIconic(self.hwnd):
            user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
            time.sleep(0.6)

    def read(self) -> Screen:
        """The window now; a dialog that blocks it is what counts then."""
        if not self.alive():
            raise ProgramError("el programa se cerró")
        others = _family(self.hwnd)
        rows, seen = [], set()
        for hwnd in [*others, *([] if others and self.blocked() else [self.hwnd])]:
            if hwnd in seen:
                continue
            try:
                part = _rows(hwnd)
            except TimeoutError:
                raise ProgramError("el programa no responde") from None
            except Exception:
                if hwnd == self.hwnd:
                    raise ProgramError("Windows no me dejó leer esa ventana") from None
                continue  # a menu that closed meanwhile
            seen.update(r.hwnd for r in part if r.hwnd)
            rows += part
        return build(self.title, rows)

    def settled(self, before: Screen | None = None, limit: float = 3.0) -> Screen:
        """The window once it stops changing; after an action (``before``) it waits a little for its effect."""
        end, last = time.monotonic() + limit, self.read()
        patience = time.monotonic() + limit / 2
        while time.monotonic() < end:
            time.sleep(SETTLE)
            now = self.read()
            moved = before is None or any(changes(before, now)) or numbers(before, now) or time.monotonic() > patience
            if now.controls and moved and not any(changes(last, now)):
                return now
            last = now
        return last

    # hands

    def press(self, c: Control) -> None:
        if not c.enabled:
            raise ProgramError(f"«{c.name}» está desactivado ahora")
        own = _OWN_WAY.get(c.role)
        for ability in dict.fromkeys(([own] if own else []) + ["press", "toggle", "select", "expand", "default"]):
            if ability not in c.can:
                continue
            pattern, method = _WAYS[ability]
            if ability == "expand" and c.open:
                method = "Collapse"
            if _call(c.el, pattern, method):
                return
        self._real_click(c)

    def expand(self, c: Control, on: bool = True) -> None:
        """Open or close a menu to read it; it never runs what a control does."""
        _call(c.el, "ExpandCollapse", "Expand" if on else "Collapse")

    def open_item(self, c: Control) -> None:
        """A double click: open the file, the project, the row."""
        if c.role in _LISTS and "press" in c.can and _call(c.el, "Invoke", "Invoke"):
            return
        self._real_click(c, double=True)

    def blocked(self) -> bool:
        """A dialog of the program waits for an answer."""
        return not _user32().IsWindowEnabled(self.hwnd)

    def save(self) -> bool | None:
        """Save from the program's own menu: the shortcut changes with its language. False when it asks for a
        name first, None when it has no such menu."""
        def entry(names):
            return next((c for c in screen.controls if c.role == "MenuItem" and fold(c.name).strip(" .…") in names), None)
        screen = self.settled(limit=1.0)
        menu = entry(("archivo", "file"))
        if menu is None:
            return None
        if not menu.open:
            self.expand(menu)
            screen = self.settled(screen, limit=1.5)
        save = entry(("guardar", "save"))
        if save is None or not save.enabled:  # nothing to save is saved
            self.expand(menu, False)
            return save and True
        self.press(save)
        self.settled(screen, limit=1.5)
        return not self.blocked()

    def holds(self, c: Control) -> str:
        """The text of a field or a page, also when the list cannot show it."""
        return "" if c.password else _lines(_value(c.el))

    def kept(self, c: Control, text: str) -> bool | None:
        """Did what was written stay? None when the field does not show its text."""
        held = "" if c.password else _value(c.el)
        if not held.strip():
            return None
        if _loose(text) in _loose(held):
            return True
        return _finds(c.el, max(re.split(r"[\r\n]+", text), key=len).strip()) if len(held) >= _READ_TEXT else False

    def write(self, c: Control, text: str, add: bool = False) -> None:
        if c.password:
            raise ProgramError(f"«{c.name}» es un campo de contraseña: ahí no escribo")
        self._no_terminal()
        if "range" in c.can and re.fullmatch(r"-?\d+([.,]\d+)?", text.strip()):
            if _call(c.el, "RangeValue", "SetValue", float(text.replace(",", "."))):
                return
        held = _value(c.el)
        if add and len(held) < _READ_TEXT and (held.endswith(("\r", "\n")) or not held and "value" in c.can):
            text = re.sub(r"^(\r\n|\r|\n)", "", text)  # the last line is already empty
        # A document with something written is only changed with the keyboard: setting its whole value
        # would lose the format, whatever did not fit in the reading, and the undo.
        if "value" in c.can and not (held.strip() and (c.role == "Document" or len(held) >= _READ_TEXT)):
            wanted = (held if add else "") + text
            if _call(c.el, "Value", "SetValue", wanted) and _same(_value(c.el), wanted):
                return
        self._type(c, text, add)

    def keys(self, combo: str, c: Control | None = None) -> None:
        """A shortcut: it only reaches the window in front, so hers goes there first, with the
        cursor in ``c`` when the shortcut is about a field."""
        self._no_terminal()
        from core import pc_console
        self._front()
        if c is not None and c.role in ("Edit", "Document") and c.el is not None:
            try:
                _run(lambda: c.el.SetFocus(), PRESS_LIMIT)
            except Exception:
                pass  # the shortcut may not need it
        pc_console.press(combo)

    def scroll(self, down: bool = True) -> None:
        self.keys("pagedown" if down else "pageup")

    def picture(self) -> bytes:
        """The window as a PNG, also behind others; b"" when Windows cannot draw it."""
        from core.window_picture import png
        return png(self.hwnd)

    def give_back(self) -> None:
        """Put his window in front again, as it was before hers needed the keyboard."""
        if self._his and self._his != self.hwnd:
            from core import background_input
            background_input.bring_to_front(self._his)
        self._his = 0

    def _no_terminal(self) -> None:
        if _class_name(self.hwnd) in _TERMINALS:
            raise ProgramError("es una terminal: los comandos van con la herramienta shell")

    def _front(self) -> None:
        from core import background_input, pc_console
        if not background_input.is_foreground(self.hwnd):
            pc_console.wait_until_free(quiet=2)
            self._his = self._his or background_input.foreground_hwnd()
            if not any(background_input.bring_to_front(h) for h in [*_family(self.hwnd)[:1], self.hwnd]):
                raise ProgramError("Windows no dejó poner el programa al frente")
            time.sleep(0.3)
        pc_console.begin()

    def _real_click(self, c: Control, double: bool = False) -> None:
        from core import pc_console
        if not c.box or c.box[2] <= c.box[0] or c.box[3] <= c.box[1]:
            raise ProgramError(f"«{c.name}» no se ve en la ventana")
        self._front()
        x, y = (c.box[0] + c.box[2]) // 2, (c.box[1] + c.box[3]) // 2
        if not self._at(x, y):
            raise ProgramError(f"«{c.name}» está tapado por otra ventana")
        pc_console.click(x, y, double=double, anywhere=True)

    def _at(self, x: int, y: int) -> bool:
        """The point belongs to this program, not to a window over it."""
        from ctypes import wintypes
        user32 = _user32()
        user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
        return _pid(user32.WindowFromPoint(wintypes.POINT(x, y)) or 0) == _pid(self.hwnd)

    def _type(self, c: Control, text: str, add: bool) -> None:
        """Real keys, for a field Windows cannot fill by itself."""
        from core import pc_console
        self._front()

        def focus():
            c.el.SetFocus()
        try:
            _run(focus, PRESS_LIMIT)
        except Exception:
            self._real_click(c)
        time.sleep(0.2)
        if add:
            pc_console.press("ctrl+end")
        elif not _select_all(c.el):
            pc_console.press("ctrl+home")
            pc_console.press("ctrl+shift+end")
        if text:
            pc_console.type_text(text)
        elif not add:
            pc_console.press("delete")


_QUOTES = str.maketrans("“”„‘’", "\"\"\"''")


def _loose(text: str) -> str:
    """A text without what a program changes by itself: capitals, quotes, spaces."""
    return re.sub(r"\s+", " ", str(text).replace("\u200b", "").translate(_QUOTES)).strip().casefold()


def _finds(el, line: str) -> bool | None:
    """Windows' own search in a long text, from its end; None when the field cannot be searched."""
    dll, _ = _automation()

    def work():
        found = el.GetCurrentPattern(dll.UIA_TextPatternId)
        if not found:
            return None
        return bool(found.QueryInterface(dll.IUIAutomationTextPattern).DocumentRange.FindText(line, True, True))
    try:
        return _run(work, READ_LIMIT)
    except Exception:
        return None


def _same(held: str, wanted: str) -> bool:
    def plain(s):
        return re.sub(r"\s+", " ", str(s).replace("\u200b", "")).strip()
    return plain(held) == plain(wanted)
