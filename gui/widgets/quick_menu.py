"""Alt+Q quick menu: a small panel over whatever is in front, games included.

One line to ask ERIS anything (she answers by voice) and buttons for the
quick things: record a clip, mute her, hush her now, mark something on the
screen, clear the marks, open her window, keep her from starting talk. Every action closes the panel and
gives the focus back to the window that had it (the game). The global
shortcut is registered by ``start_hotkey`` (``quick_menu_enabled: false``
turns it off); the panel is always built on the Qt thread.

Borderless and windowed games show it; a game in exclusive full screen
keeps the screen to itself, as with any other overlay.
"""
from __future__ import annotations

import os

from PyQt6.QtCore import QEvent, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core import hotkeys, screen_text

HOTKEY_ID = 0xE216
HOTKEY_MODS = hotkeys.MOD_ALT | hotkeys.MOD_NOREPEAT
HOTKEY_VK = ord("Q")

CLIP_START = "Grabar clip"
CLIP_STOP = "Parar clip"
MUTE = "Silenciar"
UNMUTE = "Activar voz"
HUSH = "Callate"
MARK = "Marcar algo"
CLEAR = "Borrar marcas"
OPEN = "Abrir ERIS"
TEXT = "Copiar texto"
QUIET = "Tranquila: no me hables si no te hablo"
TALK = "Ya podés hablarme cuando quieras"
PLACEHOLDER = "Pedile algo a ERIS y apretá Enter..."

GONE_MS = 200  # the menu has left the screen: it must not be in the picture of the text

_DEFAULTS = {
    "send": lambda text: None,
    "toggle_clip": lambda: None,
    "clip_recording": lambda: False,
    "toggle_mute": lambda: None,
    "is_muted": lambda: False,
    "stop_speaking": lambda: None,
    "clear_marks": lambda: None,
    "show_main": lambda: None,
    "toggle_quiet": lambda: None,
    "grab_text": lambda: None,
    "is_quiet": lambda: False,
    "order": lambda name: None,           # her windows, the updates, start again, quit (MainWindow.order)
    "switched": lambda key, on: None,     # one of her switches was changed from the bar
}
_actions = dict(_DEFAULTS)
_menu = None


def configure(**actions) -> None:
    """Set what the buttons do; anything missing does nothing."""
    global _actions
    _actions = dict(_DEFAULTS)
    _actions.update({k: v for k, v in actions.items() if k in _DEFAULTS and callable(v)})


def _ask(name, *args):
    try:
        return _actions[name](*args)
    except Exception as exc:
        print(f"[ERIS] Quick menu {name} failed: {exc}")
        return None


def _foreground():
    if os.name != "nt":
        return None
    try:
        import ctypes
        return ctypes.windll.user32.GetForegroundWindow() or None
    except Exception:
        return None


def _restore_foreground(hwnd) -> None:
    if not hwnd or os.name != "nt":
        return
    try:
        import ctypes
        user32 = ctypes.windll.user32
        if user32.IsWindow(hwnd):
            user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


_BUTTON = (
    "QPushButton{background:#1b2333;color:#e6ebf5;border:1px solid #2c3850;border-radius:10px;"
    "font-family:'Segoe UI';font-size:13px;padding:8px 10px;}"
    "QPushButton:hover{background:#25406a;border-color:#3b6bb0;}"
    "QPushButton:pressed{background:#184a7a;}"
)


class QuickMenu(QWidget):
    _W = 470

    def __init__(self):
        super().__init__(None)
        self._previous = _foreground()
        self._was_active = False
        self._closing = False
        self.setWindowTitle("ERIS - menú rápido")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFixedWidth(self._W)

        box = QVBoxLayout(self)
        box.setContentsMargins(18, 14, 18, 16)
        box.setSpacing(10)
        title = QLabel("ERIS  ·  Alt+Q")
        title.setStyleSheet("color:#8fb4e8;font-family:'Segoe UI';font-size:12px;font-weight:600;")
        box.addWidget(title)

        self._line = QLineEdit()
        self._line.setPlaceholderText(PLACEHOLDER)
        self._line.setStyleSheet(
            "QLineEdit{background:#0f1522;border:1px solid #2c3850;border-radius:10px;color:#e6ebf5;"
            "font-family:'Segoe UI';font-size:14px;padding:8px 10px;selection-background-color:#2d6fb0;}"
            "QLineEdit:focus{border-color:#3b6bb0;}")
        self._line.returnPressed.connect(self._send)
        box.addWidget(self._line)

        grid = QGridLayout()
        grid.setSpacing(8)
        recording = bool(_ask("clip_recording"))
        muted = bool(_ask("is_muted"))
        buttons = (
            (CLIP_STOP if recording else CLIP_START, lambda: self._run("toggle_clip")),
            (UNMUTE if muted else MUTE, lambda: self._run("toggle_mute")),
            (HUSH, lambda: self._run("stop_speaking")),
            (MARK, self._mark),
            (CLEAR, lambda: self._run("clear_marks")),
            (OPEN, lambda: self._run("show_main", restore=False)),
        )
        if screen_text.available():
            buttons += ((TEXT, self._grab_text),)
        buttons += ((TALK if _ask("is_quiet") else QUIET, lambda: self._run("toggle_quiet")),)
        for i, (label, fn) in enumerate(buttons):
            b = QPushButton(label)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setStyleSheet(_BUTTON)
            b.clicked.connect(fn)
            grid.addWidget(b, i // 3, i % 3, 1, 3 - i % 3 if i == len(buttons) - 1 else 1)  # the long one takes what is left of its row
        box.addLayout(grid)
        self.adjustSize()
        self._place()

    def _place(self):
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.geometry()  # the whole screen: games hide the taskbar
        self.move(area.center().x() - self.width() // 2, area.top() + 60)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(59, 107, 176, 180), 1.2))
        p.setBrush(QColor(11, 15, 24, 250))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 16, 16)

    def open(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self._line.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.dismiss()
            return
        super().keyPressEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange:
            if self.isActiveWindow():
                self._was_active = True
            elif self._was_active and self.isVisible():
                self.dismiss()  # he clicked somewhere else

    def dismiss(self, restore: bool = True):
        global _menu
        if self._closing:
            return
        self._closing = True
        if _menu is self:
            _menu = None
        self.close()
        if restore:
            _restore_foreground(self._previous)

    def _run(self, name, restore: bool = True):
        self.dismiss(restore=restore)
        _ask(name)

    def _grab_text(self):
        self.dismiss()
        QTimer.singleShot(GONE_MS, lambda: _ask("grab_text"))

    def _send(self):
        text = self._line.text().strip()
        if not text:
            return
        self.dismiss()
        _ask("send", text)

    def _mark(self):
        self._line.setText("Marcame ")
        self._line.setFocus()
        self._line.end(False)


def current():
    """The open panel, or None."""
    menu = _menu
    try:
        return menu if menu is not None and menu.isVisible() else None
    except RuntimeError:  # deleted by Qt
        return None


def toggle() -> None:
    """Open the panel, or close it when it is open (Qt thread only)."""
    global _menu
    from gui.widgets import eris_bar
    if eris_bar.toggle():  # Eris is the bar: everything of this panel is there
        return
    menu = current()
    if menu is not None:
        menu.dismiss()
        return
    _menu = QuickMenu()
    _menu.open()


def close() -> None:
    menu = current()
    if menu is not None:
        menu.dismiss(restore=False)


def _config() -> dict:
    try:
        from memory.config_manager import load_api_keys
        return load_api_keys() or {}
    except Exception:
        return {}


def start_hotkey(marshal) -> bool:
    """Register Alt+Q; ``marshal(fn)`` runs fn on the Qt thread."""
    if os.name != "nt" or _config().get("quick_menu_enabled", True) is False:
        return False
    return hotkeys.register(HOTKEY_ID, HOTKEY_MODS, HOTKEY_VK, lambda: marshal(toggle), name="Alt+Q")
