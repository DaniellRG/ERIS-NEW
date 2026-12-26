"""Widgets that tools touch are built on the GUI thread.

Tools run on worker threads; `desktop_companion action=draw` built its overlay
there, which Qt forbids (it can abort the whole process), and the overlay had
no owner, so Python could collect it as soon as the tool returned.
"""
from __future__ import annotations

import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication

from core import gui_thread


@pytest.fixture(scope="module")
def app():
    import ui  # noqa: F401  (imports QtWebEngine, which must precede QApplication)
    return QApplication.instance() or QApplication([])


def _from_worker(app, fn, wait=5.0):
    """Run ``fn`` on a worker thread while this (GUI) thread handles events."""
    box: dict = {}

    def work():
        try:
            box["value"] = fn()
        except BaseException as e:  # noqa: BLE001
            box["error"] = e

    t = threading.Thread(target=work)
    t.start()
    end = time.time() + wait
    while t.is_alive() and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    t.join(1)
    return box


def test_a_call_from_a_worker_runs_on_the_gui_thread(app):
    box = _from_worker(app, lambda: gui_thread.run_on_gui(threading.current_thread))
    assert box["value"] is threading.main_thread()


def test_an_error_on_the_gui_thread_reaches_the_caller(app):
    def boom():
        raise ValueError("no")
    box = _from_worker(app, lambda: gui_thread.run_on_gui(boom))
    assert isinstance(box["error"], ValueError)


def test_a_gui_thread_that_never_answers_times_out(app):
    box: dict = {}

    def work():
        try:
            gui_thread.run_on_gui(lambda: 1, timeout=0.2)
        except TimeoutError as e:
            box["error"] = e

    t = threading.Thread(target=work)
    t.start()
    t.join(2)  # this thread handles no events meanwhile
    assert isinstance(box.get("error"), TimeoutError)
    app.processEvents()  # the late job runs now and must not break anything


def test_draw_builds_its_overlay_on_the_gui_thread_and_keeps_it(app):
    from actions import desktop_companion as dc
    box = _from_worker(app, lambda: dc.draw_on_screen("hola", 10, 10, "red"))
    assert "hola" in box["value"]
    overlay = dc._overlays[-1]
    assert overlay.thread() == app.thread()
    assert overlay.isVisible()
    dc._close(overlay)  # what the 5 s timer does
    assert not overlay.isVisible()
    assert overlay not in dc._overlays
