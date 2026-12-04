"""
gui/main_window.py — Punto de entrada público para MainWindow.

Durante la transición, re-exporta MainWindow desde ui.py.
Una vez completado el refactor, esta será la ubicación definitiva de la clase.

Uso:
    from gui.main_window import MainWindow   # nuevo camino
    from ui import MainWindow                # camino legacy (sigue funcionando)
"""
from ui import MainWindow  # noqa: F401 — re-export

__all__ = ["MainWindow"]
