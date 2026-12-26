"""Run a function on the Qt GUI thread from any thread.

Tools run on worker threads, and Qt only allows widgets to be created and
changed on the GUI thread (the Python main thread in ERIS): a widget built
elsewhere can abort the whole process. `run_on_gui(fn)` hands ``fn`` to the
GUI thread and waits for its result.
"""
from __future__ import annotations

import threading
from typing import Any, Callable

_lock = threading.Lock()
_bridge = None


def _make_bridge(app):
    from PyQt6.QtCore import QObject, Qt, pyqtSignal, pyqtSlot

    class _Bridge(QObject):
        call = pyqtSignal(object)

        @pyqtSlot(object)
        def run(self, job):
            job()

    bridge = _Bridge()
    bridge.moveToThread(app.thread())
    # A bound slot of an object living on the GUI thread runs there.
    bridge.call.connect(bridge.run, Qt.ConnectionType.QueuedConnection)
    return bridge


def _get_bridge(app):
    global _bridge
    with _lock:
        alive = _bridge is not None
        if alive:
            try:
                from PyQt6 import sip
                alive = not sip.isdeleted(_bridge)
            except Exception:
                pass
        if not alive:
            _bridge = _make_bridge(app)
        return _bridge


def run_on_gui(fn: Callable[[], Any], timeout: float = 5.0) -> Any:
    """Run ``fn()`` on the GUI thread and return its result (or raise its error).

    Raises RuntimeError without a Qt application and TimeoutError when the GUI
    thread does not get to it within ``timeout`` seconds.
    """
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        raise RuntimeError("No Qt application running")
    if threading.current_thread() is threading.main_thread():
        return fn()

    box: dict = {}
    done = threading.Event()

    def job():
        try:
            box["value"] = fn()
        except BaseException as e:  # noqa: BLE001 - handed to the caller
            box["error"] = e
        finally:
            done.set()

    _get_bridge(app).call.emit(job)
    if not done.wait(timeout):
        raise TimeoutError("La interfaz no respondió a tiempo.")
    if "error" in box:
        raise box["error"]
    return box.get("value")
