"""The menu of the right button on her floating looks: the same one on the orb, the face and the 3D model.

The bar has its own (`eris_bar.ErisBar.menu`), and her body belongs to another program.
"""
from __future__ import annotations

import os

from PyQt6.QtWidgets import QMenu, QSystemTrayIcon

from core import focus_mode, her_look
from gui.widgets import bar_parts
from gui.widgets.floating_face import SIZES

_ON_WINDOWS = os.name == "nt"
_SIZE_WORDS = {"small": "Chica", "normal": "Normal", "large": "Grande"}


def _add(menu: QMenu, words: str, do, checked=None) -> None:
    action = menu.addAction(words)
    action.setCheckable(checked is not None)
    action.setChecked(bool(checked))
    action.triggered.connect(lambda _=False: do())


def add_looks(menu: QMenu, win) -> None:
    """Every look this PC can show, with a mark on the one of now."""
    for look in her_look.offered():
        _add(menu, her_look.LOOKS[look], lambda chosen=look: win.wear_look(chosen), win.visual_mode() == look)


def build(win, parent=None) -> QMenu:
    """``win``: the hidden MainWindow, which knows how to do everything here."""
    menu = QMenu(parent)
    menu.setStyleSheet(bar_parts.menu_style())
    _add(menu, "Escribirle a Eris", win._wheel_chat)
    _add(menu, "Mandarle un archivo", win._wheel_files)
    menu.addSeparator()
    _add(menu, "Activar la voz de Eris" if win._muted else "Silenciar a Eris", win.toggle_mute_quiet)
    _add(menu, "Que no me hable si no le hablo", lambda: win.on_quiet_command and win.on_quiet_command(), focus_mode.hushed() is not None)
    menu.addSeparator()
    looks = menu.addMenu("Apariencia")
    looks.setStyleSheet(menu.styleSheet())
    add_looks(looks, win)
    look = win.visual_mode()
    if look == "face":
        face, sizes = win._float_face, menu.addMenu("Tamaño")
        sizes.setStyleSheet(menu.styleSheet())
        for name, unit in SIZES.items():
            _add(sizes, _SIZE_WORDS[name], lambda u=unit: face.grow_to(u), face.size_name() == name)
    menu.addSeparator()
    if _ON_WINDOWS or QSystemTrayIcon.isSystemTrayAvailable():  # else nothing would bring her back
        _add(menu, "Esconder a Eris", win.put_away)
    _add(menu, "Configuración", win._open_settings)
    _add(menu, "Salir", win._quit_app)
    return menu
