"""The resize cursor of the frameless main window must not stick (S6 of odd/tasks/eris-ui-memory.md)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QApplication, QMainWindow, QWidget


@pytest.fixture(scope="module")
def app():
    import ui  # noqa: F401  (imports QtWebEngine, which must precede QApplication)
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app):
    import ui

    class _Win(QMainWindow):
        _RESIZE_MARGIN = ui.MainWindow._RESIZE_MARGIN
        _edges_at = ui.MainWindow._edges_at
        _update_edge_cursor = ui.MainWindow._update_edge_cursor
        _poll_edge_cursor = ui.MainWindow._poll_edge_cursor

    w = _Win()
    w.setCentralWidget(QWidget())
    w.resize(400, 300)
    w.move(0, 0)
    w.show()
    app.processEvents()
    yield w
    w.close()


def _at(win, x, y):
    return win.mapToGlobal(QPoint(x, y))


def test_edge_shows_resize_cursor(win):
    win._update_edge_cursor(_at(win, 200, 2))
    assert win.centralWidget().cursor().shape() == Qt.CursorShape.SizeVerCursor


def test_interior_restores_arrow(win):
    win._update_edge_cursor(_at(win, 200, 2))
    win._update_edge_cursor(_at(win, 200, 150))
    assert win.centralWidget().cursor().shape() == Qt.CursorShape.ArrowCursor


def test_cursor_is_released_when_pointer_moves_inside_without_events(win, monkeypatch):
    """Moving from the edge onto a child widget sends no MouseMove to the
    central widget; the poll must still restore the arrow."""
    win._update_edge_cursor(_at(win, 200, 2))
    import ui
    monkeypatch.setattr(ui.QCursor, "pos", staticmethod(lambda: _at(win, 200, 150)))
    win._poll_edge_cursor()
    assert win.centralWidget().cursor().shape() == Qt.CursorShape.ArrowCursor


def test_poll_stops_once_cursor_is_normal(win, monkeypatch):
    win._update_edge_cursor(_at(win, 200, 2))
    assert win._edge_cursor_timer.isActive()
    import ui
    monkeypatch.setattr(ui.QCursor, "pos", staticmethod(lambda: _at(win, 200, 150)))
    win._poll_edge_cursor()
    assert not win._edge_cursor_timer.isActive()


def test_pointer_outside_window_is_not_an_edge(win):
    win._update_edge_cursor(_at(win, -50, 150))
    assert win.centralWidget().cursor().shape() == Qt.CursorShape.ArrowCursor
