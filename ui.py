"""Compatibility facade for ERIS UI imports."""

from PyQt6.QtGui import QCursor

from gui.styles import C, THEMES, _base_dir, _load_saved_theme, _user_cfg_dir
from gui.widgets.chrome import _FloatingTerminal, _QuickMessage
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
