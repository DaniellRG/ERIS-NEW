# gui package — interfaz de usuario de ERIS.
#
# Rutas de import disponibles:
#   from gui import MainWindow, ErisUI       ← nuevo camino preferido
#   from gui.main_window import MainWindow   ← explícito
#   from gui.eris_ui import ErisUI          ← explícito
#   from ui import MainWindow, ErisUI        ← legacy (sigue funcionando)
#
# Las clases viven en gui/widgets/; ui.py las re-exporta por compatibilidad.

from gui.main_window import MainWindow  # noqa: F401
from gui.eris_ui import ErisUI          # noqa: F401

__all__ = ["MainWindow", "ErisUI"]
