"""Compatibility facade for ERIS UI imports."""

from PyQt6.QtGui import QCursor

from gui.styles import C, THEMES, _base_dir, _load_saved_theme, _user_cfg_dir
from gui.window_geometry import (
    _clamp_window_geometry,
    _default_window_geometry,
    _patch_ui_config,
    _read_ui_config,
    _snap_target_for_rect,
    _ui_config_path,
)
from gui.widgets.chrome import (
    _FloatingTerminal,
    _QuickMessage,
    _SnapHint,
    _SubtitleLabel,
    _WindowTitleBar,
)
from gui.widgets.main_window import MainWindow, _MarshalBridge, _NullWindow
from gui.widgets.eris_ui import ErisUI
from gui.widgets.orb import _ORB_ACCENTS, _OrbBridge, Particle, ParticleOrb, WebGLOrb
from gui.widgets.glass import (
    GlassWidget,
    NotesWidget,
    SpotifyWidget,
    SystemWidget,
    TodoWidget,
    WeatherWidget,
)
from gui.widgets.sidebar import _NeonField, _SidebarBtn
from gui.widgets.chat import FileDropZone, _ChatInput
from gui.widgets.settings import SettingsDialog
from gui.widgets.transcript import TranscriptArea
from gui.widgets.floating import FloatingOrb
from gui.widgets.vrm import _VrmBridge, VrmAnimStudio, VrmAvatar
from gui.widgets.options import _OptionCard, OptionDialog
