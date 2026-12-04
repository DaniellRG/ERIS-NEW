# gui package — interfaz de usuario de ERIS.
#
# Rutas de import disponibles:
#   from gui import MainWindow, ErisUI       ← nuevo camino preferido
#   from gui.main_window import MainWindow   ← explícito
#   from gui.eris_ui import ErisUI          ← explícito
#   from ui import MainWindow, ErisUI        ← legacy (sigue funcionando)
#
# Durante la transición, gui/ re-exporta desde ui.py.
# El refactor completo (mover las clases físicamente) se hace en fases
# para no romper los 60+ imports existentes en main.py y otros módulos.

from gui.main_window import MainWindow  # noqa: F401
from gui.eris_ui import ErisUI          # noqa: F401

__all__ = ["MainWindow", "ErisUI"]
