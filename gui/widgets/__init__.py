# gui.widgets package — widgets de la interfaz de ERIS.
# Durante la transición T4, ui.py sigue siendo el punto de entrada público
# y re-exporta desde aquí para no romper from ui import X.

from gui.widgets.orb import (  # noqa: F401
    _OrbBridge,
    WebGLOrb,
    Particle,
    ParticleOrb,
    _ORB_ACCENTS,
)
from gui.widgets.glass import (  # noqa: F401
    GlassWidget,
    SystemWidget,
    WeatherWidget,
    TodoWidget,
    SpotifyWidget,
    NotesWidget,
)
from gui.widgets.sidebar import (  # noqa: F401
    _SidebarBtn,
    _NeonField,
)
from gui.widgets.chat import (  # noqa: F401
    _ChatInput,
    FileDropZone,
)
from gui.widgets.settings import (  # noqa: F401
    SettingsDialog,
)
from gui.widgets.transcript import (  # noqa: F401
    TranscriptArea,
)
from gui.widgets.floating import (  # noqa: F401
    FloatingOrb,
)
from gui.widgets.vrm import (  # noqa: F401
    _VrmBridge,
    VrmAvatar,
    VrmAnimStudio,
)
from gui.widgets.options import (  # noqa: F401
    _OptionCard,
    OptionDialog,
)

# Fase 2 del refactor: MainWindow y ErisUI ahora viven en gui/widgets/
# y se re-exportan aquí para que `from gui.widgets import MainWindow` funcione.
# ui.py sigue re-exportándolos para compatibilidad con `from ui import ...`.
from gui.widgets.main_window import MainWindow  # noqa: F401
from gui.widgets.eris_ui import ErisUI          # noqa: F401
