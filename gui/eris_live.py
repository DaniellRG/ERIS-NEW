"""
gui/eris_live.py — Punto de entrada público para ErisLive.

Durante la transición, re-exporta ErisLive desde main.py.
Una vez completado el refactor, esta será la ubicación definitiva.

Uso:
    from gui.eris_live import ErisLive   # nuevo camino
    from main import ErisLive            # camino legacy (sigue funcionando)
"""
from main import ErisLive  # noqa: F401 — re-export

__all__ = ["ErisLive"]
