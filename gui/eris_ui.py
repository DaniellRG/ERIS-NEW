"""
gui/eris_ui.py — Punto de entrada público para ErisUI.

Durante la transición, re-exporta ErisUI desde ui.py.
Una vez completado el refactor, esta será la ubicación definitiva de la clase.

Uso:
    from gui.eris_ui import ErisUI   # nuevo camino
    from ui import ErisUI            # camino legacy (sigue funcionando)
"""
from ui import ErisUI  # noqa: F401 — re-export

__all__ = ["ErisUI"]
