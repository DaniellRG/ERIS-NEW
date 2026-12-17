# gui.widgets package — canonical widgets for the ERIS interface.
# ui.py re-exports these modules for legacy imports.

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

# MainWindow and ErisUI are also available from this package.
from gui.widgets.main_window import MainWindow  # noqa: F401
from gui.widgets.eris_ui import ErisUI          # noqa: F401
