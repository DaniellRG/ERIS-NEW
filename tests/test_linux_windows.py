"""Eris's floating looks on Linux: through XWayland when she can, else carried by the desktop itself."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QMouseEvent, QRegion
from PyQt6.QtWidgets import QApplication

from core import gpu_config
from gui.widgets import float_place, look_menu
from gui.widgets.floating_face import FloatingFace

_WAYLAND = {"WAYLAND_DISPLAY": "wayland-1", "DISPLAY": ":0"}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(gpu_config, "_can_load", lambda name: name == "libxcb-cursor.so.0")


def test_a_wayland_session_goes_through_xwayland(linux):
    env = dict(_WAYLAND)
    assert gpu_config.configure_windows(env) and env["QT_QPA_PLATFORM"] == "xcb"


@pytest.mark.parametrize("env", [
    {**_WAYLAND, "QT_QPA_PLATFORM": "wayland"},  # chosen by hand
    {"WAYLAND_DISPLAY": "wayland-1"},            # no XWayland
    {"DISPLAY": ":0"},                           # already X11
    {},
])
def test_any_other_session_is_left_alone(linux, env):
    before = dict(env)
    assert not gpu_config.configure_windows(env) and env == before


def test_without_the_library_qt_needs_nothing_changes(linux, monkeypatch, capsys):
    monkeypatch.setattr(gpu_config, "_can_load", lambda name: False)
    env = dict(_WAYLAND)
    assert not gpu_config.configure_windows(env) and env == _WAYLAND
    assert "xcb-util-cursor" in capsys.readouterr().out


def test_windows_is_left_alone(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    env = dict(_WAYLAND)
    assert not gpu_config.configure_windows(env) and env == _WAYLAND


def _mouse(face, kind, at):
    button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
    held = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else Qt.MouseButton.LeftButton
    return QMouseEvent(kind, QPointF(at), QPointF(face.pos() + at), button, held, Qt.KeyboardModifier.NoModifier)


@pytest.mark.parametrize("taken", [True, False])
def test_the_desktop_carries_her_only_when_she_cannot_move_herself(app, monkeypatch, tmp_path, taken):
    monkeypatch.setattr(float_place, "PLACES", tmp_path / "places.json")
    asked = []
    monkeypatch.setattr(float_place, "system_carries", lambda widget: asked.append(widget) or taken)
    face = FloatingFace()
    face.move(200, 200)
    start = QPoint(60, 60)
    face.mousePressEvent(_mouse(face, QEvent.Type.MouseButtonPress, start))
    face.mouseMoveEvent(_mouse(face, QEvent.Type.MouseMove, start + QPoint(50, 30)))
    face.mouseReleaseEvent(_mouse(face, QEvent.Type.MouseButtonRelease, start))
    assert asked == [face]
    assert face.pos() == (QPoint(200, 200) if taken else QPoint(250, 230))
    assert (tmp_path / "places.json").exists() is not taken


def test_a_desktop_that_lets_her_move_is_not_asked(app):
    assert QApplication.platformName() != "wayland"
    face = FloatingFace()
    face.winId()
    assert float_place.system_carries(face) is False


@pytest.mark.parametrize("system,tray,offered", [("posix", False, False), ("posix", True, True), ("nt", False, True)])
def test_she_is_not_hidden_where_nothing_would_bring_her_back(app, monkeypatch, system, tray, offered):
    class Window:
        _muted, _float_face, on_quiet_command = False, None, None

        def visual_mode(self):
            return "orb"

        def __getattr__(self, name):
            return lambda *a: None
    monkeypatch.setattr(look_menu, "_ON_WINDOWS", system == "nt")
    monkeypatch.setattr(look_menu.QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: tray))
    menu = look_menu.build(Window())
    words = [a.text() for a in menu.actions()]
    assert ("Esconder a Eris" in words) is offered and "Salir" in words


def test_what_is_outside_of_a_new_shape_is_cleaned_where_it_would_stay_in_sight(app, monkeypatch):
    done = []
    face = FloatingFace()
    monkeypatch.setattr(face, "isVisible", lambda: True)
    monkeypatch.setattr(face, "repaint", lambda: done.append(face.mask().isEmpty()))
    shapes = [QRegion(0, 0, 50, 50), QRegion(0, 0, 20, 20)]
    float_place.cut(face, shapes[0])
    assert face.mask() == shapes[0] and done == []  # here nothing stays
    monkeypatch.setattr(float_place, "leaves_traces", lambda: True)
    float_place.cut(face, shapes[1])
    assert face.mask() == shapes[1] and done == [True]  # painted whole, without a mask
    float_place.cut(face, shapes[1])
    assert done == [True]


def test_the_bar_keeps_its_edge_when_the_desktop_carries_it(app, monkeypatch):
    from gui.widgets.eris_bar import ErisBar
    bar = SimpleNamespace(_to=None, _dragged=False, opened=False, unit=1.0, _grip=(QPointF(0, 0), QPointF(5, 5)),
                          close_up=lambda: None, _carry=lambda *a: pytest.fail("it moved itself"))
    monkeypatch.setattr(float_place, "system_carries", lambda widget: True)
    ErisBar.mouseMoveEvent(bar, SimpleNamespace(globalPosition=lambda: QPointF(90, 0)))
    assert bar._grip is None and not bar._dragged
