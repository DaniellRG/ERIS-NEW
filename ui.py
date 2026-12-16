"""
ERIS UI v7.0 — Gold Glassmorphism
JARVIS-IA inspired: WebGL orb, bento-grid dashboard, gold/amber glassmorphism.
"""
from __future__ import annotations
import platform as _plat
_IS_WIN = _plat.system() == "Windows"
if not _IS_WIN:
    class _Noop:
        def __call__(self, *a, **kw): return 0
        def __getitem__(self, k): return _Noop()
        def __getattr__(self, n): return _Noop()
    _WIN32 = _Noop()
    _KERNEL32 = _Noop()
    _SHELL32 = _Noop()
    _WINMM = _Noop()
else:
    import ctypes as _ctypes
    _WIN32 = _ctypes.windll.user32
    _KERNEL32 = _ctypes.windll.kernel32
    _SHELL32 = _ctypes.windll.shell32
    _WINMM = _ctypes.windll.winmm

import json
import math
import os
import random
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import psutil

os.environ.setdefault("QT_OPENGL", "desktop")

from PyQt6.QtCore import (
    Qt, QEvent, QTimer, pyqtSignal, pyqtSlot, QRect, QRectF, QUrl, QObject, QPointF,
)
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtGui import (
    QAction, QBrush, QColor, QConicalGradient, QDragEnterEvent, QDropEvent,
    QFont, QIcon, QImage, QKeySequence, QLinearGradient, QPainter,
    QPainterPath, QPalette, QPen, QPixmap, QPolygonF, QRadialGradient, QRegion,
    QTransform, QWheelEvent, QWindow, QCursor, QFontDatabase,
)
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog,
    QFormLayout, QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QPushButton, QScrollArea, QSplashScreen, QSystemTrayIcon,
    QTextEdit, QVBoxLayout, QWidget, QMenu, QTabWidget, QSlider,
    QSplitter, QSizePolicy, QRadioButton, QProgressBar,
)
from PyQt6.QtGui import QShortcut, QKeySequence
# Nota: QtWebEngine (Chromium) se importa SOLO dentro de WebGLOrb.__init__
# (lazy). Importarlo al top cargaba Chromium en cada proceso y causaba
# crashes 0x80000003 en Qt6WebEngineCore aunque nunca se usara.
from face_design import FaceWidget
from core.ui_panels import TerminalOverlay, CommandDeckWidget, FloatingPermiso, apply_theme_from_ui

try:
    from zoneinfo import ZoneInfo
    _BA_TZ = ZoneInfo("America/Argentina/Buenos_Aires")
except Exception:
    from datetime import timezone, timedelta
    _BA_TZ = timezone(timedelta(hours=-3))


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).parent
        internal = base / "_internal"
        if internal.exists():
            return internal
        return base
    return Path(__file__).resolve().parent


def _user_cfg_dir() -> Path:
    """User-writable config directory (%APPDATA%/ERIS)."""
    p = Path(os.environ.get("APPDATA", Path.home())) / "ERIS"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _ui_config_path() -> Path:
    """Path to the config file shared with the rest of the app."""
    try:
        from core.logging_setup import API_CONFIG_PATH
        return Path(API_CONFIG_PATH)
    except Exception:
        return _base_dir() / "config" / "api_keys.json"


def _read_ui_config() -> dict:
    """Read config/api_keys.json. Returns {} when missing or unreadable."""
    try:
        path = _ui_config_path()
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _patch_ui_config(patch: dict) -> bool:
    """Merge keys into config/api_keys.json atomically (UTF-8, no BOM).

    Returns False (and writes nothing) when the current file exists but
    cannot be parsed, so a transient read failure can never clobber the
    user's configuration.
    """
    path = _ui_config_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return False
        if not isinstance(data, dict):
            return False
    else:
        data = {}
    data.update(patch)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def _default_window_geometry(avail: QRect) -> QRect:
    """Window rect sized for the given screen: 80% (90% wide if portrait)."""
    aw, ah = avail.width(), avail.height()
    portrait = ah > aw
    tw = int(aw * (0.90 if portrait else 0.80))
    th = int(ah * 0.80)
    tw = max(min(480, aw), min(tw, aw))
    th = max(min(360, ah), min(th, ah))
    x = avail.x() + (aw - tw) // 2
    y = avail.y() + (ah - th) // 2
    return QRect(x, y, tw, th)


def _clamp_window_geometry(rect: QRect, avail: QRect) -> QRect:
    """Shrink/move a window rect so it fits inside the usable screen area."""
    w = min(rect.width(), avail.width())
    h = min(rect.height(), avail.height())
    x = min(max(rect.x(), avail.x()), avail.right() - w + 1)
    y = min(max(rect.y(), avail.y()), avail.bottom() - h + 1)
    return QRect(x, y, w, h)


def _snap_target_for_rect(rect: QRect, avail: QRect, threshold: int = 24):
    """Aero-Snap-like tiling target for a dragged window, or None.

    Pushing the window against the top edge maximizes it to the usable area,
    the left/right edges tile it to half of the screen, and the two top
    corners tile it to a quarter. Nothing happens near the bottom edge.
    """
    if avail.width() <= 0 or avail.height() <= 0:
        return None
    near_left = rect.left() <= avail.left() + threshold
    near_right = rect.right() >= avail.right() - threshold
    near_top = rect.top() <= avail.top() + threshold
    both_sides = near_left and near_right
    half_w = avail.width() // 2
    half_h = avail.height() // 2
    left = avail.left()
    top = avail.top()
    if near_top and near_left and not both_sides:
        return QRect(left, top, half_w, half_h)
    if near_top and near_right and not both_sides:
        return QRect(left + half_w, top, avail.width() - half_w, half_h)
    if near_top or both_sides:
        return QRect(left, top, avail.width(), avail.height())
    if near_left:
        return QRect(left, top, half_w, avail.height())
    if near_right:
        return QRect(left + half_w, top, avail.width() - half_w, avail.height())
    return None


# ── Theme System (6 themes, gold default) ──────────────────────────────────────
THEMES = {
    "gold": {
        "BG": "#0f0a02", "BG2": "#1a1308", "BG3": "#2a1f0a",
        "SURFACE": "#1f180d", "SURFACE2": "#2f2612",
        "PRI": "#f59e0b", "PRI_LIGHT": "#fbbf24", "PRI_DIM": "#b8830a",
        "TEXT": "#fde68a", "TEXT_DIM": "#a08858", "TEXT_BRIGHT": "#fffbeb",
        "BORDER": "rgba(245,158,11,0.45)",
        "GLOW": "rgba(245,158,11,0.25)", "GLOW2": "rgba(251,191,36,0.15)",
        "SUCCESS": "#10b981", "ERROR": "#ef4444", "WARNING": "#f59e0b",
    },
    "cyan": {
        "BG": "#0a0a1a", "BG2": "#12122a", "BG3": "#1a1a3a",
        "SURFACE": "#1e1e3e", "SURFACE2": "#2a2a5e",
        "PRI": "#00f0ff", "PRI_LIGHT": "#66f0ff", "PRI_DIM": "#0090aa",
        "TEXT": "#c8c8d4", "TEXT_DIM": "#6a6a8a", "TEXT_BRIGHT": "#f0f0ff",
        "BORDER": "rgba(0,240,255,0.4)",
        "GLOW": "rgba(0,240,255,0.25)", "GLOW2": "rgba(102,240,255,0.15)",
        "SUCCESS": "#00ff88", "ERROR": "#ff3355", "WARNING": "#ffcc00",
    },
    "green": {
        "BG": "#0a0f0a", "BG2": "#0f1a0f", "BG3": "#1a2a1a",
        "SURFACE": "#122012", "SURFACE2": "#1a301a",
        "PRI": "#00ff88", "PRI_LIGHT": "#66ffaa", "PRI_DIM": "#00aa55",
        "TEXT": "#c8e8d4", "TEXT_DIM": "#6a8a7a", "TEXT_BRIGHT": "#f0fff5",
        "BORDER": "rgba(0,255,136,0.4)",
        "GLOW": "rgba(0,255,136,0.25)", "GLOW2": "rgba(102,255,170,0.15)",
        "SUCCESS": "#00ff88", "ERROR": "#ff3355", "WARNING": "#ffcc00",
    },
    "red": {
        "BG": "#0f0a0a", "BG2": "#1a0f0f", "BG3": "#2a1a1a",
        "SURFACE": "#201212", "SURFACE2": "#301a1a",
        "PRI": "#ff3355", "PRI_LIGHT": "#ff6688", "PRI_DIM": "#aa2244",
        "TEXT": "#e4c8c8", "TEXT_DIM": "#8a6a6a", "TEXT_BRIGHT": "#fff0f0",
        "BORDER": "rgba(255,51,85,0.4)",
        "GLOW": "rgba(255,51,85,0.25)", "GLOW2": "rgba(255,102,136,0.15)",
        "SUCCESS": "#00ff88", "ERROR": "#ff3355", "WARNING": "#ffcc00",
    },
    "purple": {
        "BG": "#0a0a12", "BG2": "#12121a", "BG3": "#1a1a2a",
        "SURFACE": "#1e1e2e", "SURFACE2": "#2a2a3e",
        "PRI": "#7b2d8e", "PRI_LIGHT": "#aa55cc", "PRI_DIM": "#5a1e6a",
        "TEXT": "#c8c8d4", "TEXT_DIM": "#6a6a7a", "TEXT_BRIGHT": "#f0f0ff",
        "BORDER": "rgba(123,45,142,0.45)",
        "GLOW": "rgba(123,45,142,0.25)", "GLOW2": "rgba(170,85,204,0.15)",
        "SUCCESS": "#00ff88", "ERROR": "#ff3355", "WARNING": "#ffcc00",
    },
    "white": {
        "BG": "#0a0a0a", "BG2": "#141414", "BG3": "#1e1e1e",
        "SURFACE": "#181818", "SURFACE2": "#282828",
        "PRI": "#cccccc", "PRI_LIGHT": "#eeeeee", "PRI_DIM": "#888888",
        "TEXT": "#cccccc", "TEXT_DIM": "#888888", "TEXT_BRIGHT": "#ffffff",
        "BORDER": "rgba(200,200,200,0.3)",
        "GLOW": "rgba(200,200,200,0.2)", "GLOW2": "rgba(255,255,255,0.1)",
        "SUCCESS": "#00ff88", "ERROR": "#ff3355", "WARNING": "#ffcc00",
    },
}

THEME_LIST = list(THEMES.keys())


class C:
    """Theme-aware color constants. Use C.COLOR_NAME anywhere in UI code."""
    _current = "gold"

    @classmethod
    def set_theme(cls, name: str):
        if name in THEMES:
            cls._current = name
            for k, v in THEMES[name].items():
                setattr(cls, k, v)

    @classmethod
    def get_theme(cls) -> str:
        return cls._current


def _load_saved_theme():
    try:
        from core.logging_setup import API_CONFIG_PATH
        if API_CONFIG_PATH.exists():
            cfg = json.loads(API_CONFIG_PATH.read_text("utf-8"))
        else:
            cfg = json.loads((_base_dir() / "config" / "api_keys.json").read_text("utf-8"))
        theme = cfg.get("eris_theme", "gold")
        if theme in THEMES:
            C.set_theme(theme)
    except Exception:
        pass


C.set_theme("gold")


# ── WebGL Orb (QWebEngineView + QWebChannel) ────────────────────────────────────
class _OrbBridge(QObject):
    """Bridge for JS→Python communication from the WebGL orb."""
    def __init__(self, orb):
        super().__init__()
        self.orb = orb

    @pyqtSlot()
    def request_theme(self):
        self.orb.sync_theme()

    @pyqtSlot(str)
    def wheel_action(self, action: str):
        """Called from JS when user clicks a wheel slot."""
        win = self.orb.window()
        if hasattr(win, "_handle_wheel_action"):
            win._handle_wheel_action(action)


class WebGLOrb(QWidget):
    """Neural particle sphere via Canvas 2D. Communicates via QWebChannel."""
    states = ("IDLE", "LISTENING", "THINKING", "SPEAKING", "INITIATING", "MUTED", "ERROR")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(200, 200)
        self._state = "IDLE"
        from PyQt6.QtWebEngineWidgets import QWebEngineView
        self._view = QWebEngineView(self)
        self._view.setStyleSheet("background: transparent; border: none;")
        # mouse events enabled so JS canvas receives clicks

        # QWebChannel bridge
        self._channel = QWebChannel()
        self._bridge = _OrbBridge(self)
        self._channel.registerObject("pyBridge", self._bridge)
        self._view.page().setWebChannel(self._channel)

        from PyQt6.QtWebEngineCore import QWebEngineSettings
        s = self._view.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)

        self._loaded = False
        self._pending_state = None
        self._view.loadFinished.connect(self._on_load_finished)

        html_path = _base_dir() / "assets" / "sphere.html"
        if html_path.exists():
            self._view.setUrl(QUrl.fromLocalFile(str(html_path.resolve())))
        else:
            self._view.setHtml("<html><body style='background:transparent;color:gold;font:bold 20px monospace;display:flex;align-items:center;justify-content:center'>ERIS</body></html>")
        self._view.show()

    def _on_load_finished(self, ok: bool):
        if ok:
            self._loaded = True
            self.sync_theme()
            if self._pending_state:
                self.set_state(self._pending_state)
                self._pending_state = None

    def set_state(self, state: str):
        if state in self.states:
            self._state = state
            if not self._loaded:
                self._pending_state = state
                return
            self._view.page().runJavaScript(f"window.updateState('{state}')")

    def set_audio_level(self, level: float):
        if not self._loaded:
            return
        self._view.page().runJavaScript(f"window.updateVolume({level})")

    def sync_theme(self):
        if not self._loaded:
            return
        colors = {'PRI': C.PRI, 'PRI_DIM': C.PRI_DIM, 'TEXT': C.TEXT, 'BG': C.BG}
        js = f"window.setThemeColors({json.dumps(colors)})"
        self._view.page().runJavaScript(js)

    def mousePressEvent(self, e):
        # Forward to the web view so JS receives the click
        from PyQt6.QtCore import QPointF
        from PyQt6.QtGui import QMouseEvent
        mapped = self._view.mapFromParent(e.pos())
        fake = QMouseEvent(e.type(), QPointF(mapped), e.globalPosition(),
                           e.button(), e.buttons(), e.modifiers())
        from PyQt6.QtWidgets import QApplication
        QApplication.sendEvent(self._view, fake)

    def mouseReleaseEvent(self, e):
        from PyQt6.QtCore import QPointF
        from PyQt6.QtGui import QMouseEvent
        mapped = self._view.mapFromParent(e.pos())
        fake = QMouseEvent(e.type(), QPointF(mapped), e.globalPosition(),
                           e.button(), e.buttons(), e.modifiers())
        from PyQt6.QtWidgets import QApplication
        QApplication.sendEvent(self._view, fake)

    def mouseMoveEvent(self, e):
        from PyQt6.QtCore import QPointF
        from PyQt6.QtGui import QMouseEvent
        mapped = self._view.mapFromParent(e.pos())
        fake = QMouseEvent(e.type(), QPointF(mapped), e.globalPosition(),
                           e.button(), e.buttons(), e.modifiers())
        from PyQt6.QtWidgets import QApplication
        QApplication.sendEvent(self._view, fake)

    def resizeEvent(self, e):
        self._view.setGeometry(0, 0, self.width(), self.height())
        super().resizeEvent(e)


# ── Particle System (fallback / legacy) ─────────────────────────────────────────
class Particle:
    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.vx = random.uniform(-0.5, 0.5)
        self.vy = random.uniform(-0.5, 0.5)
        self.size = random.uniform(1, 3)
        self.life = random.uniform(0.5, 1.0)
        self.max_life = self.life
        self.trail = deque(maxlen=4)
        self.hue = random.uniform(0.08, 0.12)  # gold range

    def update(self, cx=0, cy=0, attract=False):
        self.trail.append((self.x, self.y))
        if attract:
            dx = cx - self.x
            dy = cy - self.y
            d = math.hypot(dx, dy) + 0.1
            self.vx += dx / d * 0.02
            self.vy += dy / d * 0.02
        self.vx *= 0.98
        self.vy *= 0.98
        self.x += self.vx
        self.y += self.vy
        self.life -= 0.003


# Micro-acentos del orbe según el sentimiento dominante
_ORB_ACCENTS = {
    "amor": "hearts", "gratitud": "hearts",
    "asombro": "sparkles", "alegria": "sparkles", "orgullo": "sparkles",
    "tristeza": "tears", "soledad": "tears",
}


class ParticleOrb(QWidget):
    """Pure PyQt painted particle orb (fallback if WebGL unavailable)."""
    states = ("IDLE", "LISTENING", "THINKING", "SPEAKING", "INITIATING", "MUTED", "ERROR")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(200, 200)
        self._state = "IDLE"
        self._particles = [Particle(
            self.width() / 2 + random.uniform(-100, 100),
            self.height() / 2 + random.uniform(-100, 100),
        ) for _ in range(120)]
        self._audio_level = 0.0
        self._phase = 0.0
        self._fast = False
        self._mouse_pos = None
        self._attract = False
        self._pulse = 0.0
        self._paint_trails = True
        self._sprite_cache = {}
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)
        self.setMouseTracking(True)

    def set_state(self, state: str):
        if state in self.states:
            self._state = state
            self._apply_frame_rate()

    def set_audio_level(self, level: float):
        self._audio_level = level * 0.5
        try:
            self._apply_frame_rate()
        except Exception:
            pass

    def set_emotional_color(self, hex_color: str, strength: float = 0.5, emotion: str = ""):
        """Tiñe el orbe con el sentimiento dominante (blend con el color de estado)
        y activa micro-acentos (corazones, chispas, lágrimas)."""
        try:
            self._emo_hex = hex_color
            self._emo_strength = max(0.0, min(1.0, strength))
            self._emo_name = str(emotion or "").lower()
        except Exception:
            pass

    def _apply_frame_rate(self):
        """FPS adaptativos con histéresis (sin sacudidas por fluctuación del
        nivel): base fluida 30 FPS, 60 FPS al hablar/pensar, respiro al ocultarse.
        Antes IDLE repintaba a 60 FPS continuos → un core al ~85% de CPU; y el
        salto 16ms↔110ms según nivel de audio causaba traba visible del orbe.

        En render POR SOFTWARE (QSG_RHI_BACKEND=software, el modo que evita el
        segfault de WebEngine en Linux) cada repintado cuesta CPU: a 60 FPS
        constantes el orbe se traba. Aquí se baja a 30 FPS de base y solo se
        sube a 60 FPS mientras habla (los bombeos se ven fluidos y el resto del
        tiempo la CPU se libera). Con aceleración (hardware) se mantiene 60 FPS."""
        import platform as _p
        _desktop_os = _p.system().lower() in ("windows", "linux")
        _soft = "soft" in os.environ.get("QSG_RHI_BACKEND", "").lower() or \
                "--disable-gpu" in os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
        if not self.isVisible():
            target = 300
        elif _soft:
            # Software renderer: 60 FPS SIEMPRE (el orbe se ve fluido). Para
            # compensar el costo de CPU, en paintEvent se omite el trail
            # (ahorra ~80% de las elipses) y se usa sprite cache para las
            # partículas individuales.
            self._paint_trails = False
            target = 16
        elif _desktop_os:
            target = 16   # 60 FPS constantes en cualquier SO con GPU
        elif self._state in ("MUTED", "ERROR"):
            target = 33
        elif self._state in ("THINKING", "SPEAKING"):
            target = 16   # 60 FPS reales
        elif self._audio_level > 0.12:
            self._fast = True
            target = 16
        elif self._audio_level < 0.05:
            self._fast = False
            target = 33
        else:
            target = 16 if getattr(self, "_fast", False) else 33
        if self._timer.interval() != target:
            self._timer.start(target)

    def showEvent(self, e):
        super().showEvent(e)
        self._apply_frame_rate()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._apply_frame_rate()

    def _tick(self):
        self._phase += 0.02
        self._pulse = 0.5 + 0.5 * math.sin(self._phase * 2)
        cx, cy = self.width() / 2, self.height() / 2
        attract = self._attract and self._mouse_pos is not None
        mx, my = self._mouse_pos if self._mouse_pos else (cx, cy)

        # Menos partículas con render por software (120→60) para abaratar cada
        # repintado translúcido; en GPU se mantiene la densidad completa.
        target_count = 60 if "soft" in os.environ.get("QSG_RHI_BACKEND", "").lower() else 120
        if len(self._particles) < target_count:
            self._particles.append(Particle(
                cx + random.uniform(-80, 80),
                cy + random.uniform(-80, 80),
            ))

        lvl = self._audio_level
        for p in self._particles:
            d = math.hypot(p.x - cx, p.y - cy) + 1
            angle = math.atan2(p.y - cy, p.x - cx)
            if attract:
                p.update(mx, my, True)
            elif self._state == "SPEAKING":
                # ERIS hablando: bombeo radial fuerte al ritmo de su voz
                pump = 0.05 + 0.9 * lvl
                p.vx += math.cos(angle) * pump * (90.0 / d)
                p.vy += math.sin(angle) * pump * (90.0 / d)
                p.vx += math.cos(angle + math.pi / 2) * 0.04
                p.vy += math.sin(angle + math.pi / 2) * 0.04
                p.update()
            elif self._state == "THINKING":
                # ERIS trabajando: remolino orbital acelerado + respiración
                cur_r = d - 1
                target_r = 45 + 60 * (0.5 + 0.5 * math.sin(self._phase * 2 + p.x))
                pull = (target_r - cur_r) * 0.016
                p.vx += math.cos(angle) * pull
                p.vy += math.sin(angle) * pull
                p.vx += math.cos(angle + math.pi / 2) * 0.22
                p.vy += math.sin(angle + math.pi / 2) * 0.22
                p.update(cx, cy, True)
            elif self._state == "LISTENING":
                # Tú hablando: remolino suave + ondas radiales con tu voz
                p.vx += math.cos(angle + math.pi / 2) * 0.03
                p.vy += math.sin(angle + math.pi / 2) * 0.03
                p.vx += (cx - p.x) / d * 0.01
                p.vy += (cy - p.y) / d * 0.01
                push = 0.45 * lvl * (100.0 / d)
                p.vx += math.cos(angle) * push
                p.vy += math.sin(angle) * push
                p.update()
            else:
                # IDLE: siempre vivo — deriva orbital suave constante
                p.vx += math.cos(angle + math.pi / 2) * (0.03 + 0.06 * lvl)
                p.vy += math.sin(angle + math.pi / 2) * (0.03 + 0.06 * lvl)
                p.update()
            p.size = 1.5 + lvl * 3
            if p.life <= 0:
                angle = random.uniform(0, 2 * math.pi)
                dist = random.uniform(0, 120)
                p.x = cx + math.cos(angle) * dist
                p.y = cy + math.sin(angle) * dist
                p.life = p.max_life
            dx = cx - p.x
            dy = cy - p.y
            d = math.hypot(dx, dy)
            if d > 200:
                p.vx += dx / d * 0.1
                p.vy += dy / d * 0.1
        if self.isVisible():
            self.update()
        self._apply_frame_rate()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._attract = True
            self._mouse_pos = (e.position().x(), e.position().y())
        elif e.button() == Qt.MouseButton.RightButton:
            self._attract = False
            self._mouse_pos = (e.position().x(), e.position().y())

    def mouseMoveEvent(self, e):
        self._mouse_pos = (e.position().x(), e.position().y())

    def mouseReleaseEvent(self, e):
        self._attract = False
        self._mouse_pos = None

    def resizeEvent(self, e):
        cx, cy = self.width() / 2, self.height() / 2
        for p in self._particles:
            p.x = cx + random.uniform(-100, 100)
            p.y = cy + random.uniform(-100, 100)
        super().resizeEvent(e)

    def _get_state_color(self):
        base = {
            "IDLE": QColor(C.PRI),
            "LISTENING": QColor(C.SUCCESS),
            "THINKING": QColor(C.PRI),
            "SPEAKING": QColor(C.PRI_LIGHT),
            "INITIATING": QColor(C.PRI_LIGHT),
            "MUTED": QColor("#666666"),
            "ERROR": QColor(C.ERROR),
        }.get(self._state, QColor(C.PRI))
        emo = getattr(self, "_emo_hex", None)
        strength = getattr(self, "_emo_strength", 0.0)
        # El sentimiento tiñe solo estados "vivos" (no ERROR/MUTED) y respira con el pulso.
        if emo and strength > 0 and self._state not in ("MUTED", "ERROR"):
            try:
                blend = min(1.0, strength * (0.75 + 0.35 * self._pulse))
                ec = QColor(emo)
                r = int(base.red() * (1 - blend) + ec.red() * blend)
                g = int(base.green() * (1 - blend) + ec.green() * blend)
                b = int(base.blue() * (1 - blend) + ec.blue() * blend)
                return QColor(max(0, min(255, r)), max(0, min(255, g)),
                              max(0, min(255, b)))
            except Exception:
                pass
        return base

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2, self.height() / 2
        state_color = self._get_state_color()
        glow_size = 80 + self._pulse * 30 + self._audio_level * 40
        grad = QRadialGradient(cx, cy, glow_size)
        glow = QColor(state_color)
        glow.setAlpha(15)
        grad.setColorAt(0, glow)
        glow.setAlpha(0)
        grad.setColorAt(1, glow)
        p.setBrush(QBrush(grad))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), glow_size, glow_size)
        for pt in self._particles:
            alpha = int(pt.life / pt.max_life * 200)
            clr = QColor(state_color)
            clr.setAlpha(alpha)
            sz = pt.size * (0.8 + 0.4 * math.sin(self._phase + pt.x))
            p.setBrush(QBrush(clr))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(pt.x, pt.y), sz, sz)
            if self._paint_trails:
                for i, (tx, ty) in enumerate(pt.trail):
                    ta = int(alpha * i / len(pt.trail) * 0.3)
                    if ta > 0:
                        tc = QColor(state_color)
                        tc.setAlpha(ta)
                        p.setBrush(QBrush(tc))
                        ts = sz * i / len(pt.trail) * 0.5
                        p.drawEllipse(QPointF(tx, ty), ts, ts)
        ring_color = QColor(state_color)
        ring_color.setAlpha(int(40 + 30 * self._pulse))
        pen = QPen(ring_color, 1)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        r = 30 + 14 * self._pulse
        p.drawEllipse(QPointF(cx, cy), r, r)

        # ── Efectos por estado ──
        lvl = self._audio_level

        def _comet(radius, speed, n_dots=12, spread=6, base_alpha=60, max_alpha=170):
            """Anillo de puntos con un punto brillante que viaja (movimiento asimétrico visible)."""
            for i in range(n_dots):
                ang = (self._phase * speed + i * (math.pi * 2 / n_dots))
                dx, dy = math.cos(ang), math.sin(ang)
                px, py = cx + dx * radius, cy + dy * radius
                br = 0.5 + 0.5 * math.sin(ang - self._phase * speed)
                br = max(0.0, min(1.0, br * (1.0 + spread)))
                rc = QColor(state_color)
                rc.setAlpha(int(base_alpha + (max_alpha - base_alpha) * br))
                rad = 2.5 + 3.0 * br
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(rc))
                p.drawEllipse(QRectF(px - rad, py - rad, rad * 2, rad * 2))

        if self._state == "IDLE":
            # Siempre vivo: cometa lento orbitando + respiración del anillo
            _comet(34, 1.6, n_dots=10, spread=5, base_alpha=40, max_alpha=130)
        elif self._state in ("LISTENING", "SPEAKING"):
            # Anillos expansivos al ritmo de la voz (onda sonora)
            n_rings = 3 if self._state == "LISTENING" else 4
            speed = 1.2 if self._state == "LISTENING" else 1.6
            for i in range(n_rings):
                t = (self._phase * speed + i / n_rings) % 1.0
                rr = 24 + t * (70 + 90 * lvl)
                rc = QColor(state_color)
                rc.setAlpha(int((1.0 - t) * 100))
                pen = QPen(rc, max(1, int(1 + t * 3)))
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(cx, cy), rr, rr)
            # Cometa giratorio marcando actividad
            _comet(52, 2.6 if self._state == "SPEAKING" else 1.8,
                   n_dots=12, spread=6, base_alpha=60, max_alpha=180)
        elif self._state == "THINKING":
            # Cometa giratorio de puntos (anillo doble): señal clara de "estoy trabajando"
            _comet(62, 4.0, n_dots=12, spread=8, base_alpha=40, max_alpha=190)
            _comet(40, -3.0, n_dots=12, spread=8, base_alpha=30, max_alpha=150)
        self._draw_emotion_accent(p, cx, cy, state_color)
        p.end()

    # ── Micro-acentos del sentimiento (corazones, chispas, lágrimas) ──────
    def _draw_emotion_accent(self, p, cx, cy, state_color):
        name = getattr(self, "_emo_name", "")
        kind = _ORB_ACCENTS.get(name)
        strength = getattr(self, "_emo_strength", 0.0)
        if not kind or strength <= 0 or self._state in ("MUTED", "ERROR"):
            return
        alpha = int(50 + 130 * strength * (0.6 + 0.4 * self._pulse))
        clr = QColor(state_color)
        clr.setAlpha(alpha)
        p.setBrush(QBrush(clr))
        p.setPen(Qt.PenStyle.NoPen)
        if kind == "hearts":
            for i in range(3):
                ang = self._phase * 0.9 + i * math.pi * 2 / 3
                rr = 52 + 8 * math.sin(self._phase * 2 + i * 1.7)
                hx = cx + math.cos(ang) * rr
                hy = cy + math.sin(ang) * rr - 7
                s = 3.0 + 2.5 * strength + 1.5 * math.sin(self._phase * 3 + i)
                self._draw_heart(p, hx, hy, s)
        elif kind == "sparkles":
            for i in range(4):
                ang = self._phase * 1.3 + i * math.pi / 2 + math.pi / 4
                rr = 58 + 10 * math.sin(self._phase * 2.5 + i * 1.3)
                sx = cx + math.cos(ang) * rr
                sy = cy + math.sin(ang) * rr
                s = 4.0 + 3.5 * strength + 2.0 * math.sin(self._phase * 4 + i)
                self._draw_sparkle(p, sx, sy, s)
        elif kind == "tears":
            for i in range(2):
                ang = math.pi / 2 + i * 1.1 + self._phase * 0.45
                rr = 46 + 6 * math.sin(self._phase + i * 2.0)
                tx = cx + math.cos(ang) * rr
                ty = cy + math.sin(ang) * rr + 7
                s = 2.5 + 2.0 * strength
                self._draw_tear(p, tx, ty, s)

    @staticmethod
    def _draw_heart(p, x, y, s):
        p.drawEllipse(QPointF(x - s * 0.5, y - s * 0.45), s * 0.55, s * 0.55)
        p.drawEllipse(QPointF(x + s * 0.5, y - s * 0.45), s * 0.55, s * 0.55)
        tri = QPolygonF([QPointF(x - s * 0.9, y - s * 0.15),
                         QPointF(x + s * 0.9, y - s * 0.15),
                         QPointF(x, y + s * 1.15)])
        p.drawPolygon(tri)

    @staticmethod
    def _draw_sparkle(p, x, y, s):
        pts = []
        for k in range(8):
            a = k * math.pi / 4
            rad = s if k % 2 == 0 else s * 0.35
            pts.append(QPointF(x + math.cos(a) * rad, y + math.sin(a) * rad))
        p.drawPolygon(QPolygonF(pts))

    @staticmethod
    def _draw_tear(p, x, y, s):
        p.drawEllipse(QPointF(x, y), s, s * 1.25)
        tri = QPolygonF([QPointF(x - s, y - s * 0.25),
                         QPointF(x + s, y - s * 0.25),
                         QPointF(x, y - s * 1.8)])
        p.drawPolygon(tri)


# ── Glassmorphism Widget Base ───────────────────────────────────────────────────
class GlassWidget(QFrame):
    closed = pyqtSignal(str)

    def __init__(self, title="", parent=None, floating=False):
        super().__init__(parent)
        self._title = title
        self._drag_pos = None
        self._floating = floating
        if floating:
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setFixedSize(320, 260)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

        self._header = QWidget()
        self._header.setFixedHeight(36)
        hl = QHBoxLayout(self._header)
        hl.setContentsMargins(12, 0, 4, 0)
        self._title_label = QLabel(title)
        self._title_label.setStyleSheet(f"color: {C.PRI}; font-size: 11px; font-weight: bold;")
        close_btn = QPushButton("×")
        close_btn.setFixedSize(24, 24)
        close_btn.setStyleSheet(f"""
            QPushButton {{ color: {C.TEXT_DIM}; background: transparent; border: none; font-size: 16px; }}
            QPushButton:hover {{ color: {C.ERROR}; }}
        """)
        close_btn.clicked.connect(lambda: self.closed.emit(self._title))
        hl.addWidget(self._title_label)
        hl.addStretch()
        hl.addWidget(close_btn)

        self._content = QWidget()
        self._content_layout = QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(12, 8, 12, 12)

        self._layout.addWidget(self._header)
        self._layout.addWidget(self._content, 1)

        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet(f"""
            GlassWidget {{
                background: rgba(15,10,2,180);
                border: 1px solid {C.BORDER};
                border-radius: 12px;
            }}
            GlassWidget .QWidget {{
                background: transparent;
            }}
        """)
        self._header.setStyleSheet(f"""
            background: transparent;
            border-bottom: 1px solid {C.BORDER};
            border-top-left-radius: 12px;
            border-top-right-radius: 12px;
        """)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and e.position().y() < 36:
            self._drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            e.accept()

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton and self._drag_pos is not None:
            self.move(e.globalPosition().toPoint() - self._drag_pos)
            e.accept()

    def mouseReleaseEvent(self, e):
        self._drag_pos = None

    def content(self) -> QVBoxLayout:
        return self._content_layout


# ── System Monitor Widget ───────────────────────────────────────────────────────
class SystemWidget(GlassWidget):
    def __init__(self, parent=None, floating=False):
        super().__init__("SYSTEM", parent, floating=floating)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(2000)
        self._cpu_bar = self._make_bar("CPU", C.PRI)
        self._ram_bar = self._make_bar("RAM", C.PRI_LIGHT)
        self._disk_bar = self._make_bar("DISK", C.SUCCESS)
        self._refresh()

    def _make_bar(self, label, color):
        w = QWidget()
        wl = QVBoxLayout(w)
        wl.setContentsMargins(0, 4, 0, 4)
        hl = QHBoxLayout()
        lbl = QLabel(label)
        lbl.setStyleSheet(f"color: {color}; font-size: 10px; font-family: monospace;")
        self_val = QLabel("0%")
        self_val.setStyleSheet(f"color: {C.TEXT}; font-size: 10px; font-family: monospace;")
        hl.addWidget(lbl)
        hl.addStretch()
        hl.addWidget(self_val)
        bar = QProgressBar()
        bar.setFixedHeight(4)
        bar.setTextVisible(False)
        bar.setStyleSheet(f"""
            QProgressBar {{ background: {C.BG3}; border: none; border-radius: 2px; }}
            QProgressBar::chunk {{ background: {color}; border-radius: 2px; }}
        """)
        wl.addLayout(hl)
        wl.addWidget(bar)
        self.content().addWidget(w)
        return (self_val, bar)

    def _refresh(self):
        self._cpu_bar[0].setText(f"{psutil.cpu_percent():.0f}%")
        self._cpu_bar[1].setValue(int(psutil.cpu_percent()))
        self._ram_bar[0].setText(f"{psutil.virtual_memory().percent:.0f}%")
        self._ram_bar[1].setValue(int(psutil.virtual_memory().percent))
        self._disk_bar[0].setText(f"{psutil.disk_usage('/').percent:.0f}%")
        self._disk_bar[1].setValue(int(psutil.disk_usage('/').percent))


# ── Weather Widget ──────────────────────────────────────────────────────────────
class WeatherWidget(GlassWidget):
    def __init__(self, parent=None, floating=False):
        super().__init__("WEATHER", parent, floating=floating)
        self._temp_label = QLabel("--°C")
        self._temp_label.setStyleSheet(f"color: {C.TEXT_BRIGHT}; font-size: 36px; font-weight: bold;")
        self._desc_label = QLabel("--")
        self._desc_label.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 12px;")
        self._city_label = QLabel("--")
        self._city_label.setStyleSheet(f"color: {C.PRI}; font-size: 11px;")
        self._icon_label = QLabel("")
        self._icon_label.setFixedSize(64, 64)
        cl = QHBoxLayout()
        cl.addWidget(self._icon_label)
        cl.addWidget(self._temp_label)
        cl.addStretch()
        self.content().addLayout(cl)
        self.content().addWidget(self._desc_label)
        self.content().addWidget(self._city_label)

    def update_weather(self, city, temp, desc, icon_code=""):
        self._city_label.setText(city)
        self._temp_label.setText(f"{temp}°C")
        self._desc_label.setText(desc.capitalize())


# ── Todo Widget ─────────────────────────────────────────────────────────────────
class TodoWidget(GlassWidget):
    def __init__(self, parent=None, floating=False):
        super().__init__("TODO", parent, floating=floating)
        self._items = []
        self._list = QVBoxLayout()
        self._list.setSpacing(4)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(f"background: transparent; border: none;")
        scroll_w = QWidget()
        scroll_w.setLayout(self._list)
        scroll.setWidget(scroll_w)
        self.content().addWidget(scroll)

        input_row = QHBoxLayout()
        self._input = QLineEdit()
        self._input.setPlaceholderText("New task...")
        self._input.setStyleSheet(f"""
            QLineEdit {{ background: {C.BG3}; color: {C.TEXT}; border: 1px solid {C.BORDER};
            border-radius: 4px; padding: 4px 8px; font-size: 11px; }}
            QLineEdit:focus {{ border-color: {C.PRI}; }}
        """)
        add_btn = QPushButton("+")
        add_btn.setFixedSize(28, 28)
        add_btn.setStyleSheet(f"""
            QPushButton {{ background: {C.PRI}; color: {C.BG}; border: none; border-radius: 4px;
            font-weight: bold; }}
            QPushButton:hover {{ background: {C.PRI_LIGHT}; }}
        """)
        add_btn.clicked.connect(self._add)
        self._input.returnPressed.connect(self._add)
        input_row.addWidget(self._input)
        input_row.addWidget(add_btn)
        self.content().addLayout(input_row)

    def _add(self):
        text = self._input.text().strip()
        if text:
            self.add_todo(text)
            self._input.clear()

    def add_todo(self, text):
        row = QHBoxLayout()
        cb = QCheckBox()
        cb.setStyleSheet(f"color: {C.TEXT};")
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {C.TEXT}; font-size: 11px;")
        lbl.setWordWrap(True)
        row.addWidget(cb)
        row.addWidget(lbl, 1)
        self._list.addLayout(row)
        self._items.append(text)


# ── Spotify Widget ──────────────────────────────────────────────────────────────
class SpotifyWidget(GlassWidget):
    def __init__(self, parent=None, floating=False):
        super().__init__("SPOTIFY", parent, floating=floating)
        self._song = QLabel("--")
        self._song.setStyleSheet(f"color: {C.TEXT_BRIGHT}; font-size: 13px; font-weight: bold;")
        self._artist = QLabel("--")
        self._artist.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 11px;")
        self._progress = QProgressBar()
        self._progress.setFixedHeight(3)
        self._progress.setTextVisible(False)
        self._progress.setStyleSheet(f"""
            QProgressBar {{ background: {C.BG3}; border: none; border-radius: 1px; }}
            QProgressBar::chunk {{ background: {C.PRI}; border-radius: 1px; }}
        """)
        controls = QHBoxLayout()
        for sym, color in [("⏮", C.TEXT_DIM), ("▶", C.PRI), ("⏭", C.TEXT_DIM)]:
            btn = QPushButton(sym)
            btn.setFixedSize(32, 32)
            btn.setStyleSheet(f"""
                QPushButton {{ color: {color}; background: transparent; border: none; font-size: 16px; }}
                QPushButton:hover {{ color: {C.TEXT_BRIGHT}; }}
            """)
            controls.addWidget(btn)
        controls.addStretch()
        self.content().addWidget(self._song)
        self.content().addWidget(self._artist)
        self.content().addWidget(self._progress)
        self.content().addLayout(controls)

    def update_spotify(self, song, artist, album, duration_ms, progress_ms, is_playing):
        self._song.setText(song[:40])
        self._artist.setText(artist[:30])
        if duration_ms > 0:
            self._progress.setValue(int(progress_ms / duration_ms * 100))


# ── Notes Widget ────────────────────────────────────────────────────────────────
class NotesWidget(GlassWidget):
    def __init__(self, parent=None, floating=False):
        super().__init__("NOTES", parent, floating=floating)
        self._text = QTextEdit()
        self._text.setPlaceholderText("Write something...")
        self._text.setStyleSheet(f"""
            QTextEdit {{ background: {C.BG3}; color: {C.TEXT}; border: 1px solid {C.BORDER};
            border-radius: 6px; padding: 8px; font-size: 12px; }}
            QTextEdit:focus {{ border-color: {C.PRI}; }}
        """)
        self.content().addWidget(self._text)


# ── File Drop Zone ──────────────────────────────────────────────────────────────
_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff", ".tif")

_DOC_EXTS = (
    ".pdf", ".docx", ".docm", ".xlsx", ".xlsm", ".xlsb", ".xltx",
    ".pptx", ".pptm", ".potx", ".txt", ".text", ".md", ".markdown",
    ".rst", ".log", ".csv", ".tsv", ".json", ".jsonl", ".xml", ".html",
    ".htm", ".css", ".js", ".jsx", ".ts", ".tsx", ".py", ".pyw", ".java",
    ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs", ".rb", ".php",
    ".sql", ".sh", ".bat", ".cmd", ".ps1", ".ini", ".cfg", ".yaml",
    ".yml", ".toml", ".env", ".gitignore",
)


class _ChatInput(QLineEdit):
    """Chat input with image & document drag & drop support."""
    image_dropped = pyqtSignal(str)
    doc_dropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, e: QDragEnterEvent):
        if e.mimeData().hasUrls():
            for url in e.mimeData().urls():
                low = url.toLocalFile().lower()
                if low.endswith(_IMAGE_EXTS) or low.endswith(_DOC_EXTS):
                    e.acceptProposedAction()
                    return
        e.ignore()

    def dropEvent(self, e: QDropEvent):
        for url in e.mimeData().urls():
            path = url.toLocalFile()
            if not path:
                continue
            low = path.lower()
            if low.endswith(_IMAGE_EXTS):
                self.image_dropped.emit(path)
            elif low.endswith(_DOC_EXTS):
                self.doc_dropped.emit(path)
        e.acceptProposedAction()


class FileDropZone(QWidget):
    file_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMinimumHeight(60)
        self._hover = False

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(C.PRI) if self._hover else QColor(C.TEXT_DIM)
        color.setAlpha(60 if self._hover else 30)
        pen = QPen(QColor(C.PRI) if self._hover else QColor(C.TEXT_DIM), 1, Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(QBrush(color))
        rect = self.rect().adjusted(2, 2, -2, -2)
        p.drawRoundedRect(rect, 8, 8)
        p.setPen(QColor(C.TEXT_DIM))
        p.setFont(QFont("Consolas", 10))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "DROP FILES HERE")
        p.end()

    def dragEnterEvent(self, e: QDragEnterEvent):
        if e.mimeData().hasUrls():
            self._hover = True
            self.update()
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._hover = False
        self.update()

    def dropEvent(self, e: QDropEvent):
        self._hover = False
        for url in e.mimeData().urls():
            path = url.toLocalFile()
            if path:
                self.file_selected.emit(path)
        self.update()


# ── Futuristic Settings Dialog ─────────────────────────────────────────────────
class _SidebarBtn(QPushButton):
    """Animated sidebar button with neon glow."""
    def __init__(self, icon, text, parent=None):
        super().__init__(text, parent)
        self._icon = icon
        self._active = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(48)
        self.setCheckable(True)

    def set_active(self, active: bool):
        self._active = active
        self.setChecked(active)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect()
        if self._active:
            glow = QColor(C.PRI)
            glow.setAlpha(30)
            p.fillRect(r, glow)
            p.setPen(QPen(QColor(C.PRI), 2))
            p.drawLine(r.left(), r.top() + 4, r.left(), r.bottom() - 4)
        elif self.underMouse():
            glow = QColor(C.PRI)
            glow.setAlpha(15)
            p.fillRect(r, glow)
        p.setPen(QColor(C.PRI_LIGHT if self._active else C.TEXT_DIM))
        font = QFont("Segoe UI", 10, QFont.Weight.Bold if self._active else QFont.Weight.Normal)
        p.setFont(font)
        p.drawText(r.adjusted(16, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, f"{self._icon}  {self.text()}")


class _NeonField(QWidget):
    """Futuristic input field with neon underline."""
    def __init__(self, label: str, placeholder: str = "", password: bool = False, default: str = ""):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        lbl = QLabel(label)
        lbl.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 9px; letter-spacing: 1px; font-weight: bold;")
        self.entry = QLineEdit()
        self.entry.setText(str(default))
        self.entry.setPlaceholderText(placeholder)
        if password:
            self.entry.setEchoMode(QLineEdit.EchoMode.Password)
        self.entry.setStyleSheet(f"""
            QLineEdit {{
                background: {C.BG3}; color: {C.PRI_LIGHT}; border: none;
                border-bottom: 1px solid {C.BORDER}; border-radius: 0;
                padding: 6px 4px; font-size: 12px; font-family: 'Consolas', monospace;
            }}
            QLineEdit:focus {{ border-bottom: 2px solid {C.PRI}; }}
        """)
        layout.addWidget(lbl)
        layout.addWidget(self.entry)


class SettingsDialog(QDialog):
    saved = pyqtSignal(dict)
    _voice_test_finished = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ERIS NEXUS — Configuration Matrix")
        self.setFixedSize(900, 620)
        self._cfg = self._load_config()
        self._current_section = 0
        self._build_ui()
        self._apply_styles()
        self._switch_section(0)
        self._voice_test_finished.connect(self._on_voice_test_finished)

    def _on_voice_test_finished(self, message: str):
        self._status_bar.setText(message)
        self._voice_test_btn.setEnabled(True)

    def _test_voice(self):
        """Synthesize and play a real sample through the system's default sink."""
        backend = self._tts.currentText().strip().lower()
        voice = self._voice.currentData() or self._voice.currentText()
        self._voice_test_btn.setEnabled(False)
        self._status_bar.setText("◆  VOICE TEST: synthesizing sample...  ◆")

        def worker():
            try:
                import asyncio
                import subprocess
                from core.tts_engine import synthesize

                if backend == "gemini":
                    raise RuntimeError("Gemini Live speaks during a conversation; choose Edge to test TTS here.")
                pcm = asyncio.run(asyncio.wait_for(
                    synthesize("Hola, soy Eris. Esta es una prueba de mi voz.",
                               backend=backend, voice=str(voice)),
                    timeout=25.0,
                ))
                if not pcm or len(pcm) < 100:
                    raise RuntimeError("El motor no generó audio. Revisa la conexión y el backend elegido.")

                proc = subprocess.run(
                    ["pacat", "--rate=24000", "--format=S16LE", "--channels=1"],
                    input=pcm, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    timeout=20.0, check=False,
                )
                if proc.returncode:
                    detail = proc.stderr.decode("utf-8", errors="replace").strip()[:180]
                    raise RuntimeError(f"pacat terminó con código {proc.returncode}: {detail}")
                result = "◆  VOICE TEST: sample played through default audio output  ◆"
            except Exception as exc:
                result = f"◆  VOICE TEST ERROR: {type(exc).__name__}: {str(exc)[:180]}  ◆"
            self._voice_test_finished.emit(result)

        threading.Thread(target=worker, name="eris-voice-test", daemon=True).start()

    # ── UI Sections ─────────────────────────────────────────────────────────
    SECTIONS = [
        ("⬡", "API KEYS", "Google Gemini · Groq · OpenRouter · Cerebras · Ollama · TMDB · OpenWeather"),
        ("🎙", "VOICE & AUDIO", "TTS Engine · Voice Model · Mic/Speaker · Thinking Sound"),
        ("🎨", "APPEARANCE", "Theme · Colors · Glassmorphism · Orb Style"),
        ("⚙", "GENERAL", "Language · Timezone · Paths · Camera · Region"),
        ("🏭", "FÁBRICA", "Tus creaciones · Librerías · Tools · Skills · Procedimientos · Auto-fábrica"),
        ("🌍", "MUNDO", "Modelo del mundo · RAG Memoria Total · A/B prompts · Auto-mejora · Sesiones"),
        ("📊", "SYSTEM", "Stats · About · Self-Heal · Emotional State · Version"),
    ]

    def _build_ui(self):
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        outer = QWidget()
        outer.setObjectName("settingsRoot")
        outer.setStyleSheet(f"""
            #settingsRoot {{
                background: {C.BG2}; border: 1px solid {C.BORDER};
                border-radius: 16px;
            }}
        """)
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(outer)

        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        # ── Header ──
        header = QWidget()
        header.setFixedHeight(56)
        header.setStyleSheet(f"background: {C.BG3}; border-radius: 16px 16px 0 0;")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 0, 16, 0)
        title = QLabel("⬡  NEXUS CONFIGURATION MATRIX")
        title.setStyleSheet(f"color: {C.PRI}; font-size: 14px; font-weight: bold; letter-spacing: 3px;")
        hl.addWidget(title)
        hl.addStretch()
        self._status_bar = QLabel("◆ SYSTEM ONLINE ◆")
        self._status_bar.setStyleSheet(f"color: {C.SUCCESS}; font-size: 9px; letter-spacing: 2px;")
        hl.addWidget(self._status_bar)
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(32, 32)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{ background: rgba(255,51,85,0.15); color: {C.ERROR}; border: 1px solid rgba(255,51,85,0.3);
            border-radius: 6px; font-size: 14px; }}
            QPushButton:hover {{ background: rgba(255,51,85,0.3); }}
        """)
        close_btn.clicked.connect(self.reject)
        hl.addWidget(close_btn)
        outer_layout.addWidget(header)

        # ── Body: Sidebar + Content ──
        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        # Sidebar
        side = QWidget()
        side.setFixedWidth(200)
        side.setStyleSheet(f"background: {C.BG3};")
        self._side_layout = QVBoxLayout(side)
        self._side_layout.setContentsMargins(0, 8, 0, 8)
        self._side_layout.setSpacing(2)

        self._side_btns = []
        for i, (icon, name, desc) in enumerate(self.SECTIONS):
            btn = _SidebarBtn(icon, name)
            btn.clicked.connect(lambda checked, idx=i: self._switch_section(idx))
            self._side_layout.addWidget(btn)
            self._side_btns.append(btn)

        self._side_layout.addStretch()

        # Theme preview mini
        theme_box = QWidget()
        theme_box.setStyleSheet(f"background: {C.SURFACE}; border-radius: 8px;")
        tb_layout = QVBoxLayout(theme_box)
        tb_layout.setContentsMargins(12, 10, 12, 10)
        preview_lbl = QLabel("THEME PREVIEW")
        preview_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 8px; letter-spacing: 2px;")
        tb_layout.addWidget(preview_lbl)
        self._preview_bar = QWidget()
        self._preview_bar.setFixedHeight(8)
        self._preview_bar.setStyleSheet(f"background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {C.PRI}, stop:0.5 {C.PRI_LIGHT}, stop:1 {C.GLOW}); border-radius: 4px;")
        tb_layout.addWidget(self._preview_bar)
        self._preview_label = QLabel(C.get_theme().upper())
        self._preview_label.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 9px; letter-spacing: 1px;")
        tb_layout.addWidget(self._preview_label)
        self._side_layout.addWidget(theme_box)

        body_layout.addWidget(side)

        # Content area
        self._content_stack = QWidget()
        self._content_layout = QVBoxLayout(self._content_stack)
        self._content_layout.setContentsMargins(0, 0, 0, 0)

        # Build section widgets
        self._section_widgets = [
            self._build_api_section(),
            self._build_voice_section(),
            self._build_appearance_section(),
            self._build_general_section(),
            self._build_fabrica_section(),
            self._build_mundo_section(),
            self._build_system_section(),
        ]
        for sw in self._section_widgets:
            sw.setVisible(False)
            self._content_layout.addWidget(sw)

        body_layout.addWidget(self._content_stack, 1)
        outer_layout.addWidget(body, 1)

        # ── Footer ──
        footer = QWidget()
        footer.setFixedHeight(48)
        footer.setStyleSheet(f"background: {C.BG3}; border-radius: 0 0 16px 16px;")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(16, 0, 16, 0)

        self._save_btn = QPushButton("⟳  COMMIT CONFIGURATION")
        self._save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save_btn.setStyleSheet(f"""
            QPushButton {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {C.PRI}, stop:1 {C.PRI_DIM});
                color: {C.BG}; border: none; border-radius: 6px; padding: 8px 24px;
                font-weight: bold; font-size: 10px; letter-spacing: 1px;
            }}
            QPushButton:hover {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {C.PRI_LIGHT}, stop:1 {C.PRI});
            }}
        """)
        self._save_btn.clicked.connect(self._save)

        cancel_btn = QPushButton("CANCEL")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {C.TEXT_DIM}; border: 1px solid {C.BORDER};
                border-radius: 6px; padding: 8px 20px; font-size: 10px; letter-spacing: 1px;
            }}
            QPushButton:hover {{ color: {C.TEXT}; border-color: {C.TEXT_DIM}; }}
        """)
        cancel_btn.clicked.connect(self.reject)

        fl.addWidget(cancel_btn)
        fl.addStretch()
        fl.addWidget(self._save_btn)
        outer_layout.addWidget(footer)

    def _apply_styles(self):
        self.setStyleSheet(f"""
            QDialog {{ background: transparent; }}
            QScrollArea {{ background: transparent; border: none; }}
            QScrollArea > QWidget > QWidget {{ background: transparent; }}
            QScrollBar:vertical {{ width: 3px; background: transparent; }}
            QScrollBar::handle:vertical {{ background: {C.BORDER}; border-radius: 2px; min-height: 30px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QComboBox {{
                background: {C.BG3}; color: {C.TEXT}; border: none;
                border-bottom: 1px solid {C.BORDER}; border-radius: 0;
                padding: 4px 20px 4px 4px; font-size: 11px; min-width: 120px;
            }}
            QComboBox:focus {{ border-bottom: 2px solid {C.PRI}; }}
            QComboBox::drop-down {{ border: none; width: 20px; }}
            QComboBox::down-arrow {{ image: none; border-left: 5px solid {C.PRI}; border-top: 4px solid transparent; border-bottom: 4px solid transparent; margin-right: 4px; }}
            QComboBox QAbstractItemView {{
                background: {C.BG3}; color: {C.TEXT}; border: 1px solid {C.BORDER};
                selection-background-color: {C.PRI}; selection-color: {C.BG};
                outline: none;
            }}
            QCheckBox {{ color: {C.TEXT}; font-size: 11px; spacing: 8px; }}
            QCheckBox::indicator {{
                width: 18px; height: 18px; border-radius: 4px;
                border: 1px solid {C.BORDER}; background: {C.BG3};
            }}
            QCheckBox::indicator:checked {{
                background: {C.PRI}; border-color: {C.PRI};
            }}
            QGroupBox {{
                background: {C.SURFACE}; border: 1px solid {C.BORDER};
                border-radius: 10px; margin-top: 14px; padding: 14px; font-size: 10px;
                color: {C.PRI}; font-weight: bold; letter-spacing: 1px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin; left: 14px; padding: 0 6px;
            }}
            QLineEdit {{
                background: {C.BG3}; color: {C.PRI_LIGHT}; border: none;
                border-bottom: 1px solid {C.BORDER}; border-radius: 0;
                padding: 6px 4px; font-size: 12px; font-family: 'Consolas', monospace;
            }}
            QLineEdit:focus {{ border-bottom: 2px solid {C.PRI}; }}
        """)

    def _load_config(self) -> dict:
        from core.logging_setup import API_CONFIG_PATH
        if API_CONFIG_PATH.exists():
            try:
                return json.loads(API_CONFIG_PATH.read_text("utf-8"))
            except Exception:
                pass
        user_path = _user_cfg_dir() / "config" / "api_keys.json"
        if user_path.exists():
            try:
                return json.loads(user_path.read_text("utf-8"))
            except Exception:
                pass
        return {}

    def _switch_section(self, idx: int):
        self._current_section = idx
        for i, btn in enumerate(self._side_btns):
            btn.set_active(i == idx)
        for i, w in enumerate(self._section_widgets):
            w.setVisible(i == idx)
        self._status_bar.setText(f"◆  {self.SECTIONS[idx][1]}  ◆")

    # ── Section: API Keys ───────────────────────────────────────────────────
    def _build_api_section(self):
        w = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        form_w = QWidget()
        form = QVBoxLayout(form_w)
        form.setContentsMargins(24, 16, 24, 16)
        form.setSpacing(4)

        # Gemini
        gb = QGroupBox("🔮  GOOGLE GEMINI")
        gb_layout = QVBoxLayout(gb)
        gb_layout.setSpacing(6)
        self._api_key = _NeonField("API KEY", "Enter your Gemini API key...", password=True, default=self._cfg.get("gemini_api_key", ""))
        gb_layout.addWidget(self._api_key)

        hl = QHBoxLayout()
        lbl_conv = QLabel("Conversation Model:")
        lbl_conv.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px;")
        hl.addWidget(lbl_conv)
        self._model_conv = QComboBox()
        self._model_conv.addItems(["gemini-flash-latest", "gemini-3.1-flash-lite", "gemini-pro-latest", "ollama"])
        self._model_conv.setCurrentText(self._cfg.get("model_for_conversation", "gemini-3.1-flash-lite"))
        hl.addWidget(self._model_conv)
        hl.addStretch()
        gb_layout.addLayout(hl)
        form.addWidget(gb)

        # Backup providers: Groq, OpenRouter, Cerebras
        gb_backup = QGroupBox("⚡  BACKUP PROVIDERS")
        gb_backup_layout = QVBoxLayout(gb_backup)
        gb_backup_layout.setSpacing(6)
        self._groq_key = _NeonField("GROQ API KEY", "gsk_... (https://console.groq.com/keys)", password=True, default=self._cfg.get("groq_api_key", ""))
        gb_backup_layout.addWidget(self._groq_key)
        self._openrouter_key = _NeonField("OPENROUTER API KEY", "sk-or-... (https://openrouter.ai/keys)", password=True, default=self._cfg.get("openrouter_api_key", ""))
        gb_backup_layout.addWidget(self._openrouter_key)
        self._cerebras_key = _NeonField("CEREBRAS API KEY", "API key (https://cloud.cerebras.ai)", password=True, default=self._cfg.get("cerebras_api_key", ""))
        gb_backup_layout.addWidget(self._cerebras_key)
        form.addWidget(gb_backup)

        # Ollama
        gb2 = QGroupBox("🦙  OLLAMA (LOCAL)")
        gb2_layout = QVBoxLayout(gb2)
        gb2_layout.setSpacing(6)
        self._ollama_enabled = QCheckBox("Enable Ollama (local inference)")
        self._ollama_enabled.setChecked(self._cfg.get("ollama_enabled", False))
        gb2_layout.addWidget(self._ollama_enabled)
        self._ollama_autostart = QCheckBox("\U0001F501  Auto-start Ollama on Windows boot (cerebro local de respaldo)")
        try:
            from core.ollama_autostart import is_autostart_enabled
            _auto_default = self._cfg.get("ollama_autostart", is_autostart_enabled())
        except Exception:
            _auto_default = self._cfg.get("ollama_autostart", False)
        self._ollama_autostart.setChecked(bool(_auto_default))
        gb2_layout.addWidget(self._ollama_autostart)
        self._ollama_url = _NeonField("BASE URL", "http://localhost:11434", default=self._cfg.get("ollama_base_url", "http://localhost:11434"))
        gb2_layout.addWidget(self._ollama_url)
        self._ollama_model = _NeonField("MODEL", "llama3.2", default=self._cfg.get("ollama_model", "llama3.2"))
        gb2_layout.addWidget(self._ollama_model)
        self._ollama_vision = _NeonField("VISION MODEL", "minicpm-v", default=self._cfg.get("ollama_vision_model", "minicpm-v"))
        gb2_layout.addWidget(self._ollama_vision)
        form.addWidget(gb2)

        # Spotify
        gb3 = QGroupBox("🎵  SPOTIFY")
        gb3_layout = QVBoxLayout(gb3)
        gb3_layout.setSpacing(6)
        self._spotify_id = _NeonField("CLIENT ID", "Spotify Client ID", default=self._cfg.get("spotify_client_id", ""))
        gb3_layout.addWidget(self._spotify_id)
        self._spotify_secret = _NeonField("CLIENT SECRET", "Spotify Client Secret", password=True, default=self._cfg.get("spotify_client_secret", ""))
        gb3_layout.addWidget(self._spotify_secret)
        form.addWidget(gb3)

        # TMDB & OpenWeather
        gb4 = QGroupBox("🌐  ADDITIONAL SERVICES")
        gb4_layout = QVBoxLayout(gb4)
        gb4_layout.setSpacing(6)
        self._tmdb_key = _NeonField("TMDB API KEY", "The Movie Database API key", password=True, default=self._cfg.get("tmdb_api_key", ""))
        gb4_layout.addWidget(self._tmdb_key)
        self._weather_key = _NeonField("OPENWEATHER API KEY", "OpenWeatherMap API key", password=True, default=self._cfg.get("openweather_api_key", ""))
        gb4_layout.addWidget(self._weather_key)
        form.addWidget(gb4)

        form.addStretch()
        scroll.setWidget(form_w)
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)
        return w

    # ── Section: Voice & Audio ──────────────────────────────────────────────
    def _build_voice_section(self):
        w = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        form_w = QWidget()
        form = QVBoxLayout(form_w)
        form.setContentsMargins(24, 16, 24, 16)
        form.setSpacing(4)

        gb = QGroupBox("🗣  TEXT-TO-SPEECH")
        gb_layout = QVBoxLayout(gb)
        gb_layout.setSpacing(6)

        hl = QHBoxLayout()
        lbl_eng = QLabel("Engine:")
        lbl_eng.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px;")
        hl.addWidget(lbl_eng)
        self._tts = QComboBox()
        self._tts.addItems(["gemini", "qwen_clone", "fish", "edge", "system", "kokoro", "pykokoro", "piper", "gtts"])
        self._tts.setCurrentText(self._cfg.get("tts_backend", "edge"))
        hl.addWidget(self._tts)
        hl.addStretch()
        gb_layout.addLayout(hl)

        hl0 = QHBoxLayout()
        lbl_vm = QLabel("Voice Mode:")
        lbl_vm.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px;")
        hl0.addWidget(lbl_vm)
        self._voice_mode = QComboBox()
        self._voice_mode.addItems(["cloud (Gemini Live)", "local (TTS Engine)"])
        _vm = self._cfg.get("voice_mode", "cloud")
        self._voice_mode.setCurrentIndex(0 if _vm == "cloud" else 1)
        hl0.addWidget(self._voice_mode)
        hl0.addStretch()
        gb_layout.addLayout(hl0)

        hl2 = QHBoxLayout()
        lbl_voice = QLabel("Voice Model:")
        lbl_voice.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px;")
        hl2.addWidget(lbl_voice)
        self._voice = QComboBox()
        self._populate_voices_for_engine(self._tts.currentText())
        hl2.addWidget(self._voice)
        hl2.addStretch()
        gb_layout.addLayout(hl2)

        # Update voices when engine changes
        self._tts.currentTextChanged.connect(self._on_engine_changed)

        # Fish Audio fields
        hl_fish1 = QHBoxLayout()
        lbl_fish = QLabel("Fish Audio API Key:")
        lbl_fish.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px;")
        hl_fish1.addWidget(lbl_fish)
        self._fish_api_key = _NeonField("FISH AUDIO API KEY", "sk-fish-...", password=True, default=self._cfg.get("fish_api_key", ""))
        hl_fish1.addWidget(self._fish_api_key.entry)
        hl_fish1.addStretch()
        gb_layout.addLayout(hl_fish1)

        hl_fish2 = QHBoxLayout()
        lbl_fishv = QLabel("Fish Audio Voice ID:")
        lbl_fishv.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px;")
        hl_fish2.addWidget(lbl_fishv)
        self._fish_voice_id = _NeonField("FISH VOICE ID", "d942b64244ef4c47b0d4a34d5301c796", default=self._cfg.get("fish_voice_id", ""))
        hl_fish2.addWidget(self._fish_voice_id.entry)
        hl_fish2.addStretch()
        gb_layout.addLayout(hl_fish2)

        # TTS test button
        self._voice_test_btn = QPushButton("▶  TEST VOICE")
        self._voice_test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._voice_test_btn.setStyleSheet(f"""
            QPushButton {{ background: {C.SUCCESS}; color: {C.BG}; border: none;
            border-radius: 4px; padding: 6px 14px; font-size: 9px; font-weight: bold; }}
            QPushButton:hover {{ background: {C.SUCCESS}; opacity: 0.8; }}
        """)
        self._voice_test_btn.clicked.connect(self._test_voice)
        gb_layout.addWidget(self._voice_test_btn)
        form.addWidget(gb)

        gb2 = QGroupBox("🎧  AUDIO DEVICES — ENTRADA Y SALIDA")
        gb2_layout = QVBoxLayout(gb2)
        gb2_layout.setSpacing(6)

        self._audio_status = QLabel("◆  Presiona 'DETECTAR' para ver y elegir tus dispositivos  ◆")
        self._audio_status.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 9px;")
        self._audio_status.setWordWrap(True)
        gb2_layout.addWidget(self._audio_status)

        hl_mic = QHBoxLayout()
        lbl_mic = QLabel("🎤  MICRÓFONO (entrada de voz):")
        lbl_mic.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px;")
        hl_mic.addWidget(lbl_mic)
        self._mic_cb = QComboBox()
        self._mic_cb.setStyleSheet(f"QComboBox {{ background: {C.BG3}; color: {C.PRI_LIGHT}; "
                                   f"border: 1px solid {C.BORDER}; border-radius: 4px; padding: 4px 6px; }}")
        hl_mic.addWidget(self._mic_cb, 1)
        gb2_layout.addLayout(hl_mic)

        hl_spk = QHBoxLayout()
        lbl_spk = QLabel("🔊  AUDÍFONOS/ALTAVOCES (salida):")
        lbl_spk.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px;")
        hl_spk.addWidget(lbl_spk)
        self._spk_cb = QComboBox()
        self._spk_cb.setStyleSheet(f"QComboBox {{ background: {C.BG3}; color: {C.PRI_LIGHT}; "
                                   f"border: 1px solid {C.BORDER}; border-radius: 4px; padding: 4px 6px; }}")
        hl_spk.addWidget(self._spk_cb, 1)
        gb2_layout.addLayout(hl_spk)

        detect_btn = QPushButton("⟳  DETECTAR DISPOSITIVOS AUTOMÁTICAMENTE")
        detect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        detect_btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.PRI}; border: 1px solid {C.BORDER};
            border-radius: 4px; padding: 6px 14px; font-size: 9px; }}
            QPushButton:hover {{ background: rgba(245,158,11,0.1); }}
        """)
        detect_btn.clicked.connect(self._detect_audio_devices)
        gb2_layout.addWidget(detect_btn)

        self._populate_audio_combos()
        form.addWidget(gb2)

        gb3 = QGroupBox("🎭  ERIS VOICE STYLE")
        gb3_layout = QVBoxLayout(gb3)
        gb3_layout.setSpacing(6)
        hl5 = QHBoxLayout()
        lbl_pv = QLabel("Personality Voice:")
        lbl_pv.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px;")
        hl5.addWidget(lbl_pv)
        self._eris_voice = QComboBox()
        from core.audio_config import ERIS_VOICES as _av
        for _vk, (_vg, _vd) in _av.items():
            self._eris_voice.addItem(f"{_vk} ({_vg})", _vk)
        self._eris_voice.setCurrentIndex(
            max(0, self._eris_voice.findData(self._cfg.get("eris_voice", "Aoede")))
        )
        hl5.addWidget(self._eris_voice)
        hl5.addStretch()
        gb3_layout.addLayout(hl5)

        self._thinking_sound = QCheckBox("🔊  Play thinking sound while processing")
        self._thinking_sound.setChecked(self._cfg.get("thinking_sound", True))
        gb3_layout.addWidget(self._thinking_sound)

        self._wake_sound = QCheckBox("🔊  Play wake-up sound on activation")
        self._wake_sound.setChecked(self._cfg.get("wake_sound", True))
        gb3_layout.addWidget(self._wake_sound)

        self._wake_mode_cb = QCheckBox("🎯  Activación por nombre: responder solo cuando digas \"Eris, ...\"")
        self._wake_mode_cb.setChecked(self._cfg.get("wake_word_mode", True))
        gb3_layout.addWidget(self._wake_mode_cb)
        form.addWidget(gb3)

        form.addStretch()
        scroll.setWidget(form_w)
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)
        return w

    def _populate_audio_combos(self):
        """Llena los combos de micro y altavoz con los dispositivos detectados."""
        from core.audio_config import audio_device_options
        cur_mic = str(self._cfg.get("mic_device", ""))
        cur_spk = str(self._cfg.get("speaker_device", self._cfg.get("spk_device", "")))

        self._mic_cb.blockSignals(True)
        self._mic_cb.clear()
        self._mic_cb.addItem("🔄  AUTO — detectar el mejor micrófono", "")
        for idx, label in audio_device_options("input"):
            self._mic_cb.addItem(label, idx)
        i = self._mic_cb.findData(cur_mic)
        self._mic_cb.setCurrentIndex(i if i >= 0 else 0)
        self._mic_cb.blockSignals(False)

        self._spk_cb.blockSignals(True)
        self._spk_cb.clear()
        self._spk_cb.addItem("🔄  AUTO — detectar el mejor altavoz", "")
        for idx, label in audio_device_options("output"):
            self._spk_cb.addItem(label, idx)
        i = self._spk_cb.findData(cur_spk)
        self._spk_cb.setCurrentIndex(i if i >= 0 else 0)
        self._spk_cb.blockSignals(False)

    def _populate_voices_for_engine(self, engine: str):
        """Populate voice combo based on selected TTS engine."""
        self._voice.blockSignals(True)
        self._voice.clear()
        current_voice = self._cfg.get("tts_voice", "")
        if engine == "edge":
            voices = [
                ("es-AR-TomasNeural", "ES-AR Tomas (Masc)"),
                ("es-AR-ElenaNeural", "ES-AR Elena (Fem)"),
                ("es-ES-ElviraNeural", "ES-ES Elvira (Fem)"),
                ("es-ES-AlvaroNeural", "ES-ES Alvaro (Masc)"),
                ("es-MX-DaliaNeural", "ES-MX Dalia (Fem)"),
                ("es-MX-JorgeNeural", "ES-MX Jorge (Masc)"),
                ("es-CO-GonzaloNeural", "ES-CO Gonzalo (Masc)"),
                ("es-CO-SalomeNeural", "ES-CO Salome (Fem)"),
                ("es-US-PalomaNeural", "ES-US Paloma (Fem)"),
                ("es-US-AlonsoNeural", "ES-US Alonso (Masc)"),
                ("es-VE-PaolaNeural", "ES-VE Paola (Fem)"),
                ("es-VE-SebastianNeural", "ES-VE Sebastian (Masc)"),
                ("es-CL-CatalinaNeural", "ES-CL Catalina (Fem)"),
                ("es-CL-LorenzoNeural", "ES-CL Lorenzo (Masc)"),
                ("es-PE-AlexNeural", "ES-PE Alex (Masc)"),
                ("es-PE-CamilaNeural", "ES-PE Camila (Fem)"),
                ("es-UY-MateoNeural", "ES-UY Mateo (Masc)"),
                ("es-UY-ValentinaNeural", "ES-UY Valentina (Fem)"),
                ("es-BO-MarceloNeural", "ES-BO Marcelo (Masc)"),
                ("es-BO-SofiaNeural", "ES-BO Sofia (Fem)"),
                ("es-CR-JuanNeural", "ES-CR Juan (Masc)"),
                ("es-CR-MariaNeural", "ES-CR Maria (Fem)"),
                ("es-DO-EmilioNeural", "ES-DO Emilio (Masc)"),
                ("es-DO-RamonaNeural", "ES-DO Ramona (Fem)"),
                ("es-EC-AndreaNeural", "ES-EC Andrea (Fem)"),
                ("es-EC-LuisNeural", "ES-EC Luis (Masc)"),
                ("es-GT-AndresNeural", "ES-GT Andres (Masc)"),
                ("es-GT-MartaNeural", "ES-GT Marta (Fem)"),
                ("es-HN-CarlosNeural", "ES-HN Carlos (Masc)"),
                ("es-HN-KarlaNeural", "ES-HN Karla (Fem)"),
                ("es-PR-KarinaNeural", "ES-PR Karina (Fem)"),
                ("es-PR-VictorNeural", "ES-PR Victor (Masc)"),
            ]
            for v_id, v_label in voices:
                self._voice.addItem(v_label, v_id)
        elif engine == "system":
            try:
                import pyttsx3
                e = pyttsx3.init()
                for v in e.getProperty("voices"):
                    self._voice.addItem(v.name, v.id)
            except Exception:
                self._voice.addItem("Default", "default")
        elif engine in ("pykokoro", "kokoro"):
            try:
                _voices = [
                    ("af_heart", "Heart (Fem EN)"),
                    ("af_bella", "Bella (Fem EN)"),
                    ("am_adam", "Adam (Masc EN)"),
                    ("ef_dora", "Dora (Fem ES)"),
                ]
                for v_id, v_label in _voices:
                    self._voice.addItem(v_label, v_id)
            except ImportError:
                self._voice.addItem("Kokoro no cargado", "")
        elif engine == "piper":
            import glob as _glob
            _voices = []
            for vf in _glob.glob(str(__import__("pathlib").Path(__file__).parent / "voices" / "*.onnx")):
                vname = __import__("os").path.basename(vf).replace(".onnx", "")
                _voices.append((vf, vname))
            if _voices:
                for v_id, v_label in _voices:
                    self._voice.addItem(v_label, v_id)
            else:
                self._voice.addItem("No hay voces Piper", "")
        elif engine == "gtts":
            self._voice.addItem("Google TTS español", "es")
        elif engine == "gemini":
            from core.audio_config import ERIS_VOICES as _av
            for _vk, (_vg, _vd) in _av.items():
                self._voice.addItem(f"{_vk} ({_vg})", _vk)
        elif engine == "fish":
            fish_voices = [
                ("d942b64244ef4c47b0d4a34d5301c796", "Mi Voz Personalizada (Fem ES)"),
                ("9affd80294e9426d864d07f7bcb33d52", "Crumbs Sugar Cookie (Fem ES)"),
                ("b252e3f24d4c41e4ad0892c582e4a03a", "Tempezt Shadow (Fem ES Latino)"),
                ("a7ff580f68ae44c1baa1d77c93544495", "Malvatti (Fem ES Animada)"),
                ("a672af99a1354a71a5ab7054c98c26be", "Mark Espanol (Masc Profesional)"),
                ("6cdd04c077d245fe8c55827568e870b7", "Remastered Espanol (Masc Inspirador)"),
                ("10c8d9574c4648ff862343d0f3f589e8", "Voz Espanol (Masc Calmado)"),
            ]
            for v_id, v_label in fish_voices:
                self._voice.addItem(v_label, v_id)
        else:
            self._voice.addItem("Default", "default")
        # Restore selection
        idx = self._voice.findData(current_voice)
        if idx >= 0:
            self._voice.setCurrentIndex(idx)
        self._voice.blockSignals(False)

    def _on_engine_changed(self, engine: str):
        """Update voice list when engine dropdown changes."""
        self._populate_voices_for_engine(engine)

    def _detect_audio_devices(self):
        """Detecta el micro y el altavoz en uso y los selecciona en los combos."""
        try:
            from core.audio_config import resolve_mic, resolve_speaker, get_device_name
            self._status_bar.setText("◆  DETECTANDO dispositivos de audio...  ◆")
            self._audio_status.setText("◆  Probando micros y altavoces...  ◆")
            m = resolve_mic()
            s = resolve_speaker()
            self._populate_audio_combos()
            i = self._mic_cb.findData(str(m) if m is not None else "")
            self._mic_cb.setCurrentIndex(i if i >= 0 else 0)
            i = self._spk_cb.findData(str(s) if s is not None else "")
            self._spk_cb.setCurrentIndex(i if i >= 0 else 0)
            _mic_name = get_device_name(m) or "(default de Windows)"
            _spk_name = get_device_name(s) or "(default de Windows)"
            self._audio_status.setText(
                f"✔  DETECTADO — Entrada: [{m}] {_mic_name}   ·   Salida: [{s}] {_spk_name}"
            )
            self._status_bar.setText("◆  DISPOSITIVOS detectados — pulsa COMMIT para guardar  ◆")
        except Exception as e:
            self._audio_status.setText(f"⚠  Error detectando audio: {e}")
            self._status_bar.setText("◆  ERROR detectando audio  ◆")
            print(f"[Settings] Audio detect error: {e}")

    # ── Section: Appearance ─────────────────────────────────────────────────
    def _build_appearance_section(self):
        w = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        form_w = QWidget()
        form = QVBoxLayout(form_w)
        form.setContentsMargins(24, 16, 24, 16)
        form.setSpacing(4)

        gb = QGroupBox("🎨  THEME SELECTOR")
        gb_layout = QVBoxLayout(gb)
        gb_layout.setSpacing(12)
        hl = QHBoxLayout()
        hl.setSpacing(10)

        self._theme_btns = {}
        for tname in THEME_LIST:
            theme = THEMES[tname]
            btn = QPushButton()
            btn.setFixedSize(64, 64)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tname.upper())
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                        stop:0 {theme['BG2']}, stop:1 {theme['SURFACE']});
                    border: 2px solid {theme['PRI']};
                    border-radius: 10px;
                }}
                QPushButton:hover {{
                    border: 2px solid {theme['PRI_LIGHT']};
                }}
            """)
            # Color dot
            color_dot = QWidget(btn)
            color_dot.setFixedSize(20, 20)
            color_dot.setStyleSheet(f"""
                background: qradialgradient(cx:0.4,cy:0.4,rx:0.5,ry:0.5,
                    stop:0 {theme['PRI_LIGHT']}, stop:1 {theme['PRI']});
                border-radius: 10px;
            """)
            color_dot.move(22, 12)
            name_lbl = QLabel(tname.upper(), btn)
            name_lbl.setStyleSheet(f"color: {theme['TEXT_DIM']}; font-size: 8px; font-weight: bold; letter-spacing: 1px;")
            name_lbl.move(8, 40)
            name_lbl.resize(48, 16)
            name_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

            tname_copy = tname
            btn.clicked.connect(lambda checked, tn=tname_copy: self._select_theme(tn))
            hl.addWidget(btn)
            self._theme_btns[tname] = btn

        hl.addStretch()
        gb_layout.addLayout(hl)

        # Current theme indicator
        theme_info = QWidget()
        theme_info.setStyleSheet(f"background: {C.BG3}; border-radius: 8px;")
        ti_layout = QHBoxLayout(theme_info)
        ti_layout.setContentsMargins(12, 8, 12, 8)
        self._current_theme_lbl = QLabel(f"Active: {C.get_theme().upper()}")
        self._current_theme_lbl.setStyleSheet(f"color: {C.PRI}; font-size: 11px; font-weight: bold; letter-spacing: 1px;")
        ti_layout.addWidget(self._current_theme_lbl)
        ti_layout.addStretch()

        self._theme_preview = QWidget()
        self._theme_preview.setFixedSize(80, 16)
        self._theme_preview.setStyleSheet(f"background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {C.PRI}, stop:0.5 {C.PRI_LIGHT}, stop:1 {C.GLOW}); border-radius: 8px;")
        ti_layout.addWidget(self._theme_preview)

        gb_layout.addWidget(theme_info)
        form.addWidget(gb)

        gb2 = QGroupBox("🔲  INTERFACE STYLE")
        gb2_layout = QVBoxLayout(gb2)
        gb2_layout.setSpacing(6)

        self._glass_opacity = _NeonField("GLASS OPACITY", "100-255", default=str(self._cfg.get("glass_opacity", 180)))
        gb2_layout.addWidget(self._glass_opacity)

        self._glow_intensity = _NeonField("GLOW INTENSITY", "0.0 - 1.0", default=str(self._cfg.get("glow_intensity", 0.5)))
        gb2_layout.addWidget(self._glow_intensity)

        hl_orb = QHBoxLayout()
        lbl_orb = QLabel("Orb Renderer:")
        lbl_orb.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px;")
        hl_orb.addWidget(lbl_orb)
        self._orb_renderer = QComboBox()
        self._orb_renderer.addItems(["WebGL (3D)", "Particles (2D)"])
        self._orb_renderer.setCurrentText("WebGL (3D)" if self._cfg.get("webgl_orb", True) else "Particles (2D)")
        hl_orb.addWidget(self._orb_renderer)
        hl_orb.addStretch()
        gb2_layout.addLayout(hl_orb)

        hl_visual = QHBoxLayout()
        lbl_visual = QLabel("Eris muestra:")
        lbl_visual.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px;")
        hl_visual.addWidget(lbl_visual)
        self._central_visual = QComboBox()
        self._central_visual.addItems(["Cara de ERIS", "Orbe (partículas)"])
        self._central_visual.setCurrentText("Cara de ERIS" if self._cfg.get("central_visual", "face") == "face" else "Orbe (partículas)")
        hl_visual.addWidget(self._central_visual)
        hl_visual.addStretch()
        gb2_layout.addLayout(hl_visual)

        hl_float = QHBoxLayout()
        lbl_float = QLabel("Flotante:")
        lbl_float.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px;")
        hl_float.addWidget(lbl_float)
        self._floating_visual = QComboBox()
        self._floating_visual.addItems(["Orbe (partículas)", "Modelo 3D (VRM)"])
        self._floating_visual.setCurrentText(
            "Modelo 3D (VRM)" if self._cfg.get("floating_visual", "orb") == "vrm" else "Orbe (partículas)"
        )
        hl_float.addWidget(self._floating_visual)
        hl_float.addStretch()
        gb2_layout.addLayout(hl_float)

        form.addWidget(gb2)

        form.addStretch()
        scroll.setWidget(form_w)
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)
        return w

    def _select_theme(self, name: str):
        C.set_theme(name)
        self._current_theme_lbl.setText(f"Active: {name.upper()}")
        self._current_theme_lbl.setStyleSheet(f"color: {C.PRI}; font-size: 11px; font-weight: bold; letter-spacing: 1px;")
        self._theme_preview.setStyleSheet(f"background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {C.PRI}, stop:0.5 {C.PRI_LIGHT}, stop:1 {C.GLOW}); border-radius: 8px;")
        self._preview_bar.setStyleSheet(f"background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {C.PRI}, stop:0.5 {C.PRI_LIGHT}, stop:1 {C.GLOW}); border-radius: 4px;")
        self._preview_label.setText(name.upper())
        self._preview_label.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 9px; letter-spacing: 1px;")
        self._status_bar.setText(f"◆  THEME: {name.upper()} loaded  ◆")
        self._apply_styles()
        for btn in self._theme_btns.values():
            t = btn.toolTip().lower()
            th = THEMES[t]
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                        stop:0 {th['BG2']}, stop:1 {th['SURFACE']});
                    border: 2px solid {C.PRI if t == name else th['PRI']};
                    border-radius: 10px;
                }}
                QPushButton:hover {{
                    border: 2px solid {th['PRI_LIGHT']};
                }}
            """)

    # ── Section: General ────────────────────────────────────────────────────
    def _build_general_section(self):
        w = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        form_w = QWidget()
        form = QVBoxLayout(form_w)
        form.setContentsMargins(24, 16, 24, 16)
        form.setSpacing(4)

        gb = QGroupBox("🌍  LANGUAGE & REGION")
        gb_layout = QVBoxLayout(gb)
        gb_layout.setSpacing(6)
        hl = QHBoxLayout()
        lbl_lang = QLabel("Language:")
        lbl_lang.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px;")
        hl.addWidget(lbl_lang)
        self._lang = QComboBox()
        self._lang.addItems(["es-ES", "en-US", "pt-BR", "fr-FR", "de-DE", "it-IT", "ja-JP"])
        self._lang.setCurrentText(self._cfg.get("language", "es-ES"))
        hl.addWidget(self._lang)
        hl.addStretch()
        gb_layout.addLayout(hl)
        self._tz = _NeonField("TIMEZONE (IANA)", "America/Argentina/Buenos_Aires", default=self._cfg.get("timezone", "America/Argentina/Buenos_Aires"))
        gb_layout.addWidget(self._tz)
        form.addWidget(gb)

        gb2 = QGroupBox("🖥  SYSTEM PATHS")
        gb2_layout = QVBoxLayout(gb2)
        gb2_layout.setSpacing(6)
        self._chrome_profile = _NeonField("CHROME USER PROFILE", "Default", default=self._cfg.get("chrome_google_profile", "Default"))
        gb2_layout.addWidget(self._chrome_profile)
        self._chrome_path = _NeonField("CHROME EXECUTABLE PATH", "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe", default=self._cfg.get("chrome_exe_path", ""))
        gb2_layout.addWidget(self._chrome_path)
        form.addWidget(gb2)

        gb3 = QGroupBox("📷  HARDWARE")
        gb3_layout = QVBoxLayout(gb3)
        gb3_layout.setSpacing(6)
        self._cam_toggle = QCheckBox()
        _cam_icon = QLabel()
        _cam_icon_path = "/usr/share/icons/AdwaitaLegacy/22x22/legacy/camera-web.png"
        if os.path.exists(_cam_icon_path):
            _cam_icon.setPixmap(QPixmap(_cam_icon_path).scaled(22, 22, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            _cam_icon.setText("📷")
            _cam_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            _cam_icon.setStyleSheet("font-size: 18px;")
        _cam_label = QLabel("Activar cámara (vision)")
        _cam_label.setStyleSheet("color: #ccc; font-size: 13px;")
        _cam_row = QHBoxLayout()
        _cam_row.setSpacing(8)
        _cam_row.addWidget(_cam_icon, 0, Qt.AlignmentFlag.AlignCenter)
        _cam_row.addWidget(_cam_label, 0, Qt.AlignmentFlag.AlignLeft)
        _cam_row.addStretch()
        _cam_row.addWidget(self._cam_toggle, 0, Qt.AlignmentFlag.AlignRight)
        gb3_layout.addLayout(_cam_row)
        self._cam_toggle.setChecked(self._cfg.get("camera_enabled", True))
        self._gpu_accel = QCheckBox("GPU Acceleration (requires restart)")
        self._gpu_accel.setChecked(self._cfg.get("gpu_acceleration", True))
        gb3_layout.addWidget(self._gpu_accel)
        form.addWidget(gb3)

        form.addStretch()
        scroll.setWidget(form_w)
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)
        return w

    # ── Section: Fábrica (tus creaciones) ───────────────────────────────────
    def _build_fabrica_section(self):
        w = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        form_w = QWidget()
        form = QVBoxLayout(form_w)
        form.setContentsMargins(24, 16, 24, 16)
        form.setSpacing(10)

        gb = QGroupBox("🏭  TUS CREACIONES (FÁBRICA)")
        gb_layout = QVBoxLayout(gb)
        gb_layout.setSpacing(8)

        refresh = QPushButton("⟳  REFRESCAR")
        refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh.setStyleSheet(f"background: {C.BG3}; color: {C.TEXT}; border: none; "
                              f"border-radius: 8px; padding: 6px 12px;")
        gb_layout.addWidget(refresh, 0, Qt.AlignmentFlag.AlignRight)

        self._fabrica_list = QLabel("Cargando tus creaciones…")
        self._fabrica_list.setWordWrap(True)
        self._fabrica_list.setStyleSheet(f"background: {C.BG3}; color: {C.TEXT}; "
                                         f"border-radius: 8px; padding: 12px;")
        self._fabrica_list.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        gb_layout.addWidget(self._fabrica_list)

        def _refresh_fabrica():
            try:
                from core.eris_fabrica import listar, _load_state
                items = _load_state().get("items", [])
                from core.procedimientos import listar_procedimientos
                procs = listar_procedimientos()
                from core.auto_fabrica import estado
                af = estado()
            except Exception as e:
                self._fabrica_list.setText(f"No pude cargar tus creaciones: {e}")
                return
            if not items and not procs:
                self._fabrica_list.setText(
                    "Todavía no creaste nada propia. Pedime que cree algo con la fábrica "
                    "(ej.: 'creá una librería para...') o esperá a que la auto-fábrica detecte tus patrones.")
                return
            lines = [f"<b style='color:{C.PRI}'>Librerías y herramientas ({len(items)})</b>"]
            for it in items[:40]:
                icon = {"libreria": "📚", "tool": "🛠", "skill": "🎓"}.get(it.get("type"), "📦")
                lines.append(f"&nbsp;&nbsp;{icon} <b>{it['name']}</b> <span style='color:#888'>({it.get('type')})</span>"
                             f" — {it.get('purpose') or it.get('description') or it.get('created','')[:10]}")
            if procs:
                lines.append(f"<br><b style='color:{C.PRI}'>Procedimientos aprendidos ({len(procs)})</b>")
                for p in procs[:20]:
                    lines.append(f"&nbsp;&nbsp;🧠 <b>{p['nombre']}</b> — {p['descripcion']} "
                                 f"<span style='color:#888'>({p['pasos']} pasos, usado {p['veces_usado']}x)</span>")
            lines.append(f"<br><b style='color:{C.PRI}'>Auto-fábrica</b>: {af.get('totales', 0)} tool(s) creadas sola"
                         f" — hoy {af.get('creadas_hoy', 0)}/{af.get('tope_diario', 2)}, "
                         f"umbral {af.get('umbral_repeticiones', 3)} repeticiones.")
            self._fabrica_list.setText("<br>".join(lines))

        refresh.clicked.connect(_refresh_fabrica)
        _refresh_fabrica()
        form.addWidget(gb)

        form_w.setStyleSheet(f"QWidget {{ background: transparent; }}")
        form.addStretch()
        scroll.setWidget(form_w)
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)
        return w

    # ── Section: MUNDO ──────────────────────────────────────────────────────
    def _build_mundo_section(self):
        w = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        form_w = QWidget()
        form = QVBoxLayout(form_w)
        form.setContentsMargins(24, 16, 24, 16)
        form.setSpacing(10)

        gb = QGroupBox("🌍  TU MUNDO Y TU MEMORIA")
        gb_layout = QVBoxLayout(gb)
        gb_layout.setSpacing(8)

        refresh = QPushButton("⟳  REFRESCAR")
        refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh.setStyleSheet(f"background: {C.BG3}; color: {C.TEXT}; border: none; "
                              f"border-radius: 8px; padding: 6px 12px;")
        gb_layout.addWidget(refresh, 0, Qt.AlignmentFlag.AlignRight)

        self._mundo_list = QLabel("Cargando tu mundo…")
        self._mundo_list.setWordWrap(True)
        self._mundo_list.setStyleSheet(f"background: {C.BG3}; color: {C.TEXT}; "
                                       f"border-radius: 8px; padding: 12px;")
        self._mundo_list.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        gb_layout.addWidget(self._mundo_list)

        def _refresh_mundo():
            datos = {}
            try:
                from core.world_model import get_world_model
                import json as _json
                try:
                    wm = _json.loads(get_world_model() or "{}")
                except Exception:
                    wm = {}
                datos["world"] = wm
                from core.rag_engine import rag_engine
                datos["rag"] = rag_engine({"action": "status"})
                datos["rag_stats"] = rag_engine({"action": "stats"})
                from core.ab_automated import ab_automated
                datos["ab"] = ab_automated({"action": "status"})
                from core.self_improvement import get_self_improvement
                datos["auto"] = get_self_improvement().get_improvement_report()[:1200]
                from core.session_summaries import _load_index
                datos["sesiones"] = _load_index()
            except Exception as e:
                self._mundo_list.setText(f"No pude cargar tu mundo: {e}")
                return
            lines = []
            wm = datos.get("world") or {}
            narrativa = wm.get("resumen_narrativo") or wm.get("narrativa") or "Sin narrativa aún."
            lines.append(f"<b style='color:{C.PRI}'>🧠 Modelo del mundo</b><br>"
                         f"&nbsp;&nbsp;{narrativa[:220]}")
            caps = wm.get("dominios_de_capacidad") or []
            limite = wm.get("limites") or []
            if caps:
                lines.append(f"&nbsp;&nbsp;<span style='color:#888'>Dominios: {len(caps)} · Límites: {len(limite) if isinstance(limite,list) else limite}</span>")
            lines.append(f"<br><b style='color:{C.PRI}'>🗂 RAG Memoria Total</b><br>"
                         f"&nbsp;&nbsp;{datos.get('rag','—')}<br>{datos.get('rag_stats','')}")
            lines.append(f"<br><b style='color:{C.PRI}'>🧪 A/B automático de prompts</b><br>"
                         f"&nbsp;&nbsp;{datos.get('ab','—').replace(chr(10),'<br>&nbsp;&nbsp;')}")
            lines.append(f"<br><b style='color:{C.PRI}'>🔁 Auto-mejora</b><br>"
                         f"&nbsp;&nbsp;{datos.get('auto','—').replace(chr(10),'<br>&nbsp;&nbsp;')}")
            ind = datos.get("sesiones")
            n_ses = len(ind) if isinstance(ind, (list, dict)) else 0
            lines.append(f"<br><b style='color:{C.PRI}'>💬 Sesiones guardadas</b>: {n_ses}")
            self._mundo_list.setText("<br>".join(lines))

        refresh.clicked.connect(_refresh_mundo)
        _refresh_mundo()
        form.addWidget(gb)

        form_w.setStyleSheet(f"QWidget {{ background: transparent; }}")
        form.addStretch()
        scroll.setWidget(form_w)
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)
        return w

    # ── Section: System ─────────────────────────────────────────────────────
    def _build_system_section(self):
        w = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        form_w = QWidget()
        form = QVBoxLayout(form_w)
        form.setContentsMargins(24, 16, 24, 16)
        form.setSpacing(4)

        gb = QGroupBox("⬡  ERIS NEXUS")
        gb_layout = QVBoxLayout(gb)
        gb_layout.setSpacing(8)

        # System stats grid
        stats = QWidget()
        stats.setStyleSheet(f"background: {C.BG3}; border-radius: 8px;")
        stats_layout = QVBoxLayout(stats)
        stats_layout.setContentsMargins(16, 12, 16, 12)
        stats_layout.setSpacing(6)

        try:
            from core.version import ERIS_VERSION, ERIS_STAGE
            ver_lbl = QLabel(f"ERIS v{ERIS_VERSION}  —  {ERIS_STAGE}")
        except Exception:
            ver_lbl = QLabel(f"ERIS v4.0.0  —  Constellation Prime")
        ver_lbl.setStyleSheet(f"color: {C.PRI}; font-size: 16px; font-weight: bold; letter-spacing: 2px;")
        stats_layout.addWidget(ver_lbl)

        try:
            import psutil
            cpu = psutil.cpu_percent(interval=0)
            ram = psutil.virtual_memory()
            disk = psutil.disk_usage("/")
            stats_text = (
                f"CPU: {cpu}%  |  RAM: {ram.percent}% ({ram.used//(1024**3)}GB/{ram.total//(1024**3)}GB)"
                f"  |  DISK: {disk.percent}% ({disk.used//(1024**3)}GB/{disk.total//(1024**3)}GB)"
            )
        except Exception:
            stats_text = "System stats unavailable"

        sys_lbl = QLabel(stats_text)
        sys_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px; font-family: 'Consolas', monospace;")
        stats_layout.addWidget(sys_lbl)

        # Uptime
        uptime_lbl = QLabel(f"Session: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        uptime_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 9px;")
        stats_layout.addWidget(uptime_lbl)

        gb_layout.addWidget(stats)
        form.addWidget(gb)

        gb2 = QGroupBox("🛠  MAINTENANCE")
        gb2_layout = QVBoxLayout(gb2)
        gb2_layout.setSpacing(6)

        self_heal_btn = QPushButton("⚡  RUN SELF-HEAL SCAN")
        self_heal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self_heal_btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.PRI}; border: 1px solid {C.PRI};
            border-radius: 6px; padding: 8px 16px; font-size: 10px; letter-spacing: 1px; }}
            QPushButton:hover {{ background: rgba(245,158,11,0.1); }}
        """)
        self_heal_btn.clicked.connect(lambda: self._status_bar.setText("◆  SELF-HEAL: Scanning system...  ◆"))
        gb2_layout.addWidget(self_heal_btn)

        clear_btn = QPushButton("🗑  CLEAR TEMP CACHE")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.WARNING}; border: 1px solid {C.WARNING};
            border-radius: 6px; padding: 8px 16px; font-size: 10px; letter-spacing: 1px; }}
            QPushButton:hover {{ background: rgba(245,158,11,0.1); }}
        """)
        clear_btn.clicked.connect(lambda: self._status_bar.setText("◆  CACHE cleared  ◆"))
        gb2_layout.addWidget(clear_btn)

        reset_btn = QPushButton("⚠  FACTORY RESET")
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.ERROR}; border: 1px solid {C.ERROR};
            border-radius: 6px; padding: 8px 16px; font-size: 10px; letter-spacing: 1px; }}
            QPushButton:hover {{ background: rgba(255,51,85,0.1); }}
        """)
        reset_btn.clicked.connect(lambda: self._status_bar.setText("◆  FACTORY RESET requires confirmation  ◆"))
        gb2_layout.addWidget(reset_btn)

        form.addWidget(gb2)

        # Emotional state summary
        gb3 = QGroupBox("💖  EMOTIONAL STATE")
        gb3_layout = QVBoxLayout(gb3)
        gb3_layout.setSpacing(6)
        emo_text = QLabel("Relationship:  —  |  Mood:  —  |  Interactions:  —")
        emo_text.setStyleSheet(f"color: {C.TEXT_DIM}; font-size: 10px; font-family: 'Consolas', monospace;")
        gb3_layout.addWidget(emo_text)

        # Try to load emotional state
        try:
            emo_path = _base_dir() / "memory" / "emotional_growth.json"
            if emo_path.exists():
                emo_data = json.loads(emo_path.read_text("utf-8"))
                stage = emo_data.get("relationship_stage", "?")
                interactions = emo_data.get("total_interactions", 0)
                baselines = emo_data.get("emotional_baselines", {})
                mood = "Positive" if baselines.get("happiness", 0.5) > 0.5 else "Neutral"
                emo_text.setText(f"Relationship: {stage.upper()}  |  Mood: {mood}  |  Interactions: {interactions}")
        except Exception:
            pass

        # Sentimiento dominante del núcleo emocional sentiente
        try:
            from core.emotional_core import get_sentience
            _s = get_sentience()
            if _s.get("emotion") != "tranquilidad":
                emo_text.setText(
                    f"{emo_text.text()}\nSabés que estoy {_s['label']} ({_s['intensity']:.0%}) — {_s['cause']}")
        except Exception:
            pass

        form.addWidget(gb3)

        form.addStretch()
        scroll.setWidget(form_w)
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scroll)
        return w

    # ── Save ────────────────────────────────────────────────────────────────
    def _save(self):
        """Guarda la configuración. Todo error se muestra y se loguea (antes
        una excepción al recolectar campos quedaba MUDO: botón sin efecto)."""
        self._status_bar.setText("◆  COMMITTING configuration...  ◆")
        try:
            self._save_impl()
        except Exception as e:
            import traceback
            traceback.print_exc()
            self._status_bar.setText(f"◆  ERROR GUARDANDO: {e}  ◆")
            print(f"[Settings] Error saving: {e}")
            try:
                from PyQt6.QtWidgets import QMessageBox
                QMessageBox.warning(self, "Error al guardar",
                                    f"No se pudo guardar la configuración:\n{e}")
            except Exception:
                pass

    def _save_impl(self):
        self._status_bar.setText("◆  COMMITTING configuration...  ◆")

        def _safe_int(val, default=None):
            try:
                return int(val) if val.strip() else default
            except (ValueError, AttributeError):
                return default

        def _safe_float(val, default=None):
            try:
                return float(val) if val.strip() else default
            except (ValueError, AttributeError):
                return default

        def _combo_idx(cb):
            data = cb.currentData()
            try:
                return int(data) if data not in (None, "") else None
            except (ValueError, TypeError):
                return None

        def _combo_dev_name(cb):
            data = cb.currentData()
            if data in (None, ""):
                return ""
            from core.audio_config import get_device_name
            return get_device_name(int(data))

        cfg = dict(self._cfg)
        cfg.update({
            "gemini_api_key": self._api_key.entry.text(),
            "model_for_conversation": self._model_conv.currentText(),
            "model_for_agents": self._cfg.get("model_for_agents", "gemini"),
            "model_for_search": self._cfg.get("model_for_search", "gemini"),
            "groq_api_key": self._groq_key.entry.text(),
            "openrouter_api_key": self._openrouter_key.entry.text(),
            "cerebras_api_key": self._cerebras_key.entry.text(),
            "ollama_enabled": self._ollama_enabled.isChecked(),
            "ollama_autostart": self._ollama_autostart.isChecked(),
            "ollama_base_url": self._ollama_url.entry.text(),
            "ollama_model": self._ollama_model.entry.text(),
            "ollama_vision_model": self._ollama_vision.entry.text(),
            "spotify_client_id": self._spotify_id.entry.text(),
            "spotify_client_secret": self._spotify_secret.entry.text(),
            "spotify_redirect_uri": self._cfg.get("spotify_redirect_uri", "http://127.0.0.1:8888/callback"),
            "tmdb_api_key": self._tmdb_key.entry.text(),
            "openweather_api_key": self._weather_key.entry.text(),
            "fish_api_key": self._fish_api_key.entry.text(),
            "fish_voice_id": self._fish_voice_id.entry.text(),
            "tts_backend": self._tts.currentText(),
            "voice_mode": "cloud" if self._voice_mode.currentIndex() == 0 else "local",
            "tts_voice": self._voice.currentData() or self._voice.currentText(),
            "mic_device": _combo_idx(self._mic_cb),
            "mic_device_name": _combo_dev_name(self._mic_cb),
            "speaker_device": _combo_idx(self._spk_cb),
            "speaker_device_name": _combo_dev_name(self._spk_cb),
            "spk_device": _combo_idx(self._spk_cb),
            "eris_voice": self._eris_voice.currentData(),
            "eris_theme": C.get_theme(),
            "thinking_sound": self._thinking_sound.isChecked(),
            "wake_sound": self._wake_sound.isChecked(),
            "wake_word_mode": self._wake_mode_cb.isChecked(),
            "language": self._lang.currentText(),
            "timezone": self._tz.entry.text(),
            "chrome_google_profile": self._chrome_profile.entry.text(),
            "chrome_exe_path": self._chrome_path.entry.text(),
            "camera_enabled": self._cam_toggle.isChecked(),
            "gpu_acceleration": self._gpu_accel.isChecked(),
            "glass_opacity": _safe_int(self._glass_opacity.entry.text(), 180),
            "glow_intensity": _safe_float(self._glow_intensity.entry.text(), 0.5),
            "webgl_orb": self._orb_renderer.currentText() == "WebGL (3D)",
            "central_visual": "face" if self._central_visual.currentText().startswith("Cara") else "orb",
            "floating_visual": "vrm" if self._floating_visual.currentText().startswith("Modelo") else "orb",
            "os_system": self._cfg.get("os_system", "windows"),
        })
        # Si se eligió un micro concreto, guardar su tasa nativa (Linux/ALSA:
        # muchos mics solo abren a su tasa; sin esto el stream abriría a 16k).
        try:
            _mic_sel = _combo_idx(self._mic_cb)
            if _mic_sel is not None:
                from core.audio_config import _mic_rate_for
                _r = _mic_rate_for(_mic_sel)
                cfg["mic_device_rate"] = _r if _r else None
        except Exception:
            pass
        try:
            from core.logging_setup import API_CONFIG_PATH
            path = API_CONFIG_PATH
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(cfg, indent=4), encoding="utf-8")
            # Aplicar autostart de Ollama segun el toggle (crear/quitar lanzador en Startup)
            try:
                from core.ollama_autostart import apply_autostart
                apply_autostart(bool(cfg.get("ollama_autostart", False)))
            except Exception as _e:
                print(f"[Settings] ollama autostart apply skipped: {_e}")
            self._status_bar.setText("◆  CONFIGURATION COMMITTED  ◆")
            print(f"[Settings] COMMITTED: {len(cfg)} claves | tts={cfg.get('tts_backend')} model={cfg.get('model_for_conversation')} mic={cfg.get('mic_device')} rate={cfg.get('mic_device_rate')}")
            self.saved.emit(cfg)
            QTimer.singleShot(300, self.accept)
        except Exception as e:
            self._status_bar.setText(f"◆  ERROR: {e}  ◆")
            print(f"[Settings] Error saving: {e}")


# ── Transcript Area ─────────────────────────────────────────────────────────────
class TranscriptArea(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._lines = deque(maxlen=50)
        self._current_line = ""
        self._dirty = False
        self.setMinimumHeight(80)

    def append_text(self, text: str):
        if text == "__clear__":
            self._lines.clear()
            self._current_line = ""
        elif text == "\n":
            if self._current_line:
                self._lines.append(self._current_line)
                self._current_line = ""
        else:
            self._current_line += text
        self._dirty = True
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        y = self.height() - 16
        p.setFont(QFont("Consolas", 10))
        if self._current_line:
            p.setPen(QColor(C.PRI))
            p.drawText(12, y, self._current_line)
            y -= 18
        for line in reversed(list(self._lines)[-10:]):
            if y < 0:
                break
            p.setPen(QColor(C.TEXT_DIM))
            p.drawText(12, y, line[:120])
            y -= 18
        p.end()


# ── Floating Orb (Always on Top) ────────────────────────────────────────────────
class FloatingOrb(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(260, 260)

        self._orb = ParticleOrb(self)
        # orb receives mouse events
        self._orb.setGeometry(0, 0, 260, 260)

        self._drag_pos = None
        self._drag_start = None
        self._visible = False
        self._state = "IDLE"
        self.show_main_callback = None

    def _on_click(self, e):
        if self.show_main_callback:
            self.show_main_callback()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._drag_start = e.globalPosition().toPoint()
        if e.button() == Qt.MouseButton.RightButton:
            self._on_click(e)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton and self._drag_pos is not None:
            self.move(e.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._drag_start is not None:
            dist = (e.globalPosition().toPoint() - self._drag_start).manhattanLength()
            if dist < 10:
                self._on_click(e)
        self._drag_pos = None
        self._drag_start = None

    def set_state(self, state: str):
        self._state = state
        self._orb.set_state(state)

    def set_audio_level(self, level: float):
        self._orb.set_audio_level(level)

    def set_emotional_color(self, hex_color: str, strength: float = 0.5, emotion: str = ""):
        self._orb.set_emotional_color(hex_color, strength, emotion)

    def show_float(self):
        self._visible = True
        screen = QApplication.primaryScreen().geometry()
        self.move(screen.width() - self.width() - 20, screen.height() // 3)
        self.show()
        self.raise_()
        self.activateWindow()

    def hide_float(self):
        self._visible = False
        self.hide()


# ── VRM 3D Avatar (Modelo 3D de Eris, Always on Top) ────────────────────────────
class _VrmBridge(QObject):
    """Bridge JS→Python for the VRM viewer (model loaded / errores)."""
    def __init__(self, avatar):
        super().__init__()
        self.avatar = avatar

    @pyqtSlot(str)
    def log(self, msg):
        pass

    @pyqtSlot(str)
    def error(self, msg):
        pass

    @pyqtSlot()
    def model_loaded(self):
        self.avatar._on_model_loaded()


class VrmAvatar(QWidget):
    """Ventana flotante que renderiza el modelo 3D Eris.vrm (three-vrm).

    Usa un QWebEngineView transparente que carga viewer.html servido por un
    mini HTTP server local (los ES modules no cargan desde file://). Se
    comunica con Python vía QWebEngineView.runJavaScript (Python→JS) y
    QWebChannel (JS→Python, mínimos).
    """
    states = ("IDLE", "LISTENING", "THINKING", "SPEAKING", "INITIATING", "MUTED", "ERROR")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(340, 480)

        from PyQt6.QtWebEngineWidgets import QWebEngineView
        from PyQt6.QtWebEngineCore import QWebEngineSettings

        self._view = QWebEngineView(self)
        self._view.setStyleSheet("background: transparent; border: none;")
        self._view.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._view.setGeometry(0, 0, 340, 480)
        self._view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        try:
            self._view.page().setBackgroundColor(Qt.GlobalColor.transparent)
        except Exception:
            pass

        self._channel = QWebChannel()
        self._bridge = _VrmBridge(self)
        self._channel.registerObject("pyBridge", self._bridge)
        self._view.page().setWebChannel(self._channel)

        s = self._view.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.ScreenCaptureEnabled, True)

        self._loaded = False
        self._pending_state = None
        self._view.loadFinished.connect(self._on_load_finished)

        # Parámetros de animación (espejo de window.ANIM en viewer.html)
        self._anim_cfg = {
            "abertura_brazos": 0.12, "swing_brazos": 0.015, "flex_codos": 0.55,
            "flex_munecas": 0.05, "curva_dedos": 0.15, "respiracion": 0.015,
            "balanceo_caderas": 0.005, "giro_cuerpo": 0.06, "peso_giro": 0.025,
            "contragiro_tronco": 0.35, "compensa_cabeza": 0.8,
            "mirada_cabeza": 0.035, "peso_piernas": 0.008, "flote": 0.004,
        }
        self.load_anim_config()

        try:
            from core.vrm_server import vrm_server_url
            self._view.setUrl(QUrl(vrm_server_url()))
        except Exception:
            self._view.setHtml(
                "<html><body style='background:transparent;color:white;font:12px sans-serif'>"
                "<div style='display:flex;align-items:center;justify-content:center;height:100%'>"
                "Eris — VRM no disponible</div></body></html>"
            )
        self._view.show()

        self._drag_pos = None
        self._drag_start = None
        self._visible = False
        self._state = "IDLE"
        self.show_main_callback = None

    def _on_load_finished(self, ok: bool):
        self._loaded = ok
        if ok:
            self.apply_anim_config()
            if self._pending_state:
                self.set_state(self._pending_state)
                self._pending_state = None

    def _on_model_loaded(self):
        if self._pending_state:
            self.set_state(self._pending_state)
            self._pending_state = None

    def _js(self, script: str):
        if not self._loaded:
            return
        # runJavaScript DEBE correr en el hilo principal de Qt.
        # QTimer.singleShot(0) encola en el event loop principal desde cualquier hilo.
        from PyQt6.QtCore import QTimer
        page = self._view.page()
        QTimer.singleShot(0, lambda: page.runJavaScript(script))

    # ── API pública (misma firma que FloatingOrb/WebGLOrb) ──
    def set_state(self, state: str):
        self._state = state
        if not self._loaded:
            self._pending_state = state
            return
        self._js(f"window.updateState && window.updateState({json.dumps(state)});")

    def set_audio_level(self, level: float):
        self._js(f"window.updateVolume && window.updateVolume({float(max(0.0, min(1.0, level)))});")

    def set_expression(self, emotion: str):
        self._js(f"window.setExpression && window.setExpression({json.dumps(emotion)});")

    def set_emotional_color(self, hex_color: str, strength: float = 0.5, emotion: str = ""):
        if emotion:
            self.set_expression(emotion)

    def show_float(self):
        self._visible = True
        screen = QApplication.primaryScreen().geometry()
        self.move(screen.width() - self.width() - 20, screen.height() // 3 - 40)
        self.show()
        self.raise_()
        self.activateWindow()
        self._js("window.updateState && window.updateState('IDLE');")

    def hide_float(self):
        self._visible = False
        self.hide()

    # ── drag & click (mismo patrón que FloatingOrb) ──
    def _on_click(self, e):
        if self.show_main_callback:
            self.show_main_callback()

    # ── Config de animación (persistente en config/api_keys.json → "vrm_anim") ──
    @staticmethod
    def _anim_cfg_path():
        from core.logging_setup import API_CONFIG_PATH
        return API_CONFIG_PATH

    def load_anim_config(self):
        try:
            p = self._anim_cfg_path()
            if p and p.exists():
                cfg = json.loads(p.read_text("utf-8"))
                anim = cfg.get("vrm_anim", {})
                if anim:
                    self._anim_cfg = dict(anim)
        except Exception:
            pass
        return dict(self._anim_cfg)

    def save_anim_config(self):
        try:
            p = self._anim_cfg_path()
            if p and p.exists():
                cfg = json.loads(p.read_text("utf-8"))
            else:
                cfg = {}
            cfg["vrm_anim"] = dict(self._anim_cfg)
            p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), "utf-8")
        except Exception:
            pass

    def set_anim_param(self, name: str, value: float):
        self._anim_cfg[name] = float(value)
        self._js(f"window.setAnimParam && window.setAnimParam({json.dumps(name)}, {float(value)});")

    def apply_anim_config(self):
        cfg = dict(self._anim_cfg)
        self._js(f"window.applyAnimConfig && window.applyAnimConfig({json.dumps(cfg)});")

    def set_config_key(self, key: str, value):
        try:
            p = self._anim_cfg_path()
            if p and p.exists():
                cfg = json.loads(p.read_text("utf-8"))
            else:
                cfg = {}
            cfg[key] = value
            p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), "utf-8")
        except Exception:
            pass

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._drag_start = e.globalPosition().toPoint()
        if e.button() == Qt.MouseButton.RightButton:
            self._on_click(e)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton and self._drag_pos is not None:
            self.move(e.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._drag_start is not None:
            dist = (e.globalPosition().toPoint() - self._drag_start).manhattanLength()
            if dist < 10:
                self._on_click(e)
        self._drag_pos = None
        self._drag_start = None

class VrmAnimStudio(QDialog):
    """Entorno de moldeado del avatar 3D: sliders por grupo (brazos, caderas,
    manos, dedos, peso de giro, respiración, cabeza) aplicados EN VIVO al
    VrmAvatar. Al guardar persiste en config/api_keys.json ("vrm_anim")."""

    def __init__(self, avatar, parent=None):
        super().__init__(parent)
        self._avatar = avatar
        self.setWindowTitle("ERIS — Studio de animación 3D")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)

        hint = QLabel("Ajustá los movimientos en vivo. El modelo se actualiza mientras movés cada barra.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: %s; font-size: 11px;" % C.TEXT)
        layout.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        body = QWidget()
        form = QVBoxLayout(body)
        form.setContentsMargins(4, 4, 4, 4)
        form.setSpacing(10)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        self._sliders = {}
        for key, (label, lo, hi, step, default) in self._rows().items():
            row = QHBoxLayout()
            v = self._avatar._anim_cfg.get(key, default)
            lbl = QLabel(label)
            lbl.setFixedWidth(150)
            lbl.setStyleSheet("color: %s; font-size: 11px;" % C.TEXT)
            row.addWidget(lbl)
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(int(lo / step), int(hi / step))
            sl.setValue(int(v / step))
            sl.setStyleSheet("QSlider::groove:horizontal { height: 4px; background: #444; border-radius: 2px; }"
                             "QSlider::handle:horizontal { width: 14px; background: %s; border-radius: 7px; margin: -5px 0; }" % C.PRI)
            val = QLabel("%.3f" % v)
            val.setFixedWidth(52)
            val.setStyleSheet("color: %s; font-size: 11px;" % C.ACC)
            row.addWidget(sl)
            row.addWidget(val)
            form.addLayout(row)
            self._sliders[key] = (sl, val, step)

            def _on_change(key=key, sl=sl, val=val, step=step):
                nv = sl.value() * step
                val.setText("%.3f" % nv)
                self._avatar.set_anim_param(key, nv)

            sl.valueChanged.connect(_on_change)

        btns = QHBoxLayout()
        btns.addStretch(1)
        reset = QPushButton("⏮ Restablecer")
        save = QPushButton("✔ Guardar")
        close = QPushButton("Cerrar")
        for b in (reset, save, close):
            b.setStyleSheet(
                "QPushButton { background: %s; color: %s; border: none; border-radius: 18px;"
                "padding: 8px 18px; font-size: 12px; font-weight: 600; }"
                "QPushButton:hover { background: %s; }" % (C.PRI, C.BG, C.ACC))
        reset.clicked.connect(self._reset_defaults)
        save.clicked.connect(self._save)
        close.clicked.connect(self.accept)
        btns.addWidget(reset)
        btns.addWidget(save)
        btns.addWidget(close)
        layout.addLayout(btns)

    @staticmethod
    def _rows():
        return {
            "abertura_brazos": ("Brazos: apertura A", 0.0, 0.4, 0.005, 0.12),
            "swing_brazos": ("Brazos: vaivén", 0.0, 0.08, 0.001, 0.015),
            "flex_codos": ("Codos: flexión", 0.0, 1.2, 0.01, 0.55),
            "flex_munecas": ("Muñecas: relajación", 0.0, 0.4, 0.005, 0.05),
            "curva_dedos": ("Manos: curva dedos", 0.0, 0.5, 0.005, 0.15),
            "respiracion": ("Pecho: respiración", 0.0, 0.08, 0.001, 0.015),
            "balanceo_caderas": ("Caderas: sway", 0.0, 0.04, 0.001, 0.005),
            "giro_cuerpo": ("Cuerpo: giro lento", 0.0, 0.25, 0.005, 0.06),
            "peso_giro": ("Peso en el giro", 0.0, 0.12, 0.001, 0.025),
            "contragiro_tronco": ("Torso contra-giro", 0.0, 1.0, 0.01, 0.35),
            "compensa_cabeza": ("Cabeza compensa", 0.0, 1.5, 0.01, 0.8),
            "mirada_cabeza": ("Cabeza: mirada", 0.0, 0.12, 0.001, 0.035),
            "peso_piernas": ("Piernas: peso", 0.0, 0.05, 0.001, 0.008),
            "flote": ("Flote vertical", 0.0, 0.02, 0.0005, 0.004),
        }

    def _reset_defaults(self):
        for key, (label, lo, hi, step, default) in self._rows().items():
            sl, val, st = self._sliders[key]
            sl.setValue(int(default / step))
            self._avatar.set_anim_param(key, default)
        self._avatar.save_anim_config()

    def _save(self):
        self._avatar.save_anim_config()

class _OptionCard(QWidget):
    """Tarjeta clicable por opción. Single = selección única; Multi = checkbox.

    self.toggled -> signal-esque: main dialog conecta callback al hacer click.
    """
    selected_changed = pyqtSignal(bool)

    def __init__(self, text: str, index: int, recommended: bool = False,
                 multi: bool = False, checked: bool = False, parent=None):
        super().__init__(parent)
        self.index = index
        self._selected = checked
        self._recommended = recommended
        self._multi = multi
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(46)
        self._build(text)
        self._apply(none=False)

    def _build(self, text):
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 6, 14, 6)
        self._rad = QRadioButton() if not self._multi else QCheckBox()
        self._rad.setChecked(self._selected)
        self._rad.setText("")
        self._rad.setFixedWidth(22)
        self._rad.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lay.addWidget(self._rad)
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("background: transparent; border: none; color: %s; font-size: 12px;" % C.TEXT)
        self._lbl = lbl
        lay.addWidget(lbl, 1)
        if self._recommended:
            rec = QLabel("⭐ Recomendado")
            rec.setAlignment(Qt.AlignmentFlag.AlignCenter)
            rec.setStyleSheet(
                "background: %s; color: %s; border-radius: 9px; padding: 2px 8px;"
                "font-size: 9px; font-weight: bold; letter-spacing: 1px;" % (C.PRI, C.BG))
            lay.addWidget(rec)
        self._rad.toggled.connect(self._on_toggled)
        self.mousePressEvent = self._on_click

    def _on_click(self, event):
        if self._multi:
            self._rad.toggle()   # checkbox: toggle sin cambiar
        else:
            self.set_selected(True)   # single: click = elegir
        self._apply()

    def _on_toggled(self, checked):
        self._selected = checked
        self._apply()

    def set_selected(self, selected: bool):
        self._selected = selected
        if hasattr(self, "_rad"):
            self._rad.setChecked(selected)
            self._apply()

    def is_selected(self) -> bool:
        return self._selected

    def _apply(self, none=True):
        if not hasattr(self, "_rad"):
            return
        sel = self._selected
        border = C.PRI if sel else C.BORDER
        bg = C.BG2 if not sel else C.BG3
        glow = C.PRI if sel else "transparent"
        self.setStyleSheet(
            f"QWidget {{ background: {bg}; border: 1px solid {border}; "
            f"border-radius: 12px; }}")
        if sel:
            self._lbl.setStyleSheet(
                "background: transparent; border: none; color: %s; font-size: 12px; font-weight: bold;" % C.PRI)


class OptionDialog(QDialog):
    """Menú interactivo de Eris: pregunta con opciones, recomendada, single/multi,
    respuesta custom y 'skip'. Estilo glassmorphism como el resto de la app."""

    def __init__(self, question: str, options, multi: bool = False,
                 recommended=None, allow_custom: bool = False,
                 default: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Eris te pregunta…")
        self.setWindowFlags(Qt.WindowType.Dialog
                            | Qt.WindowType.WindowStaysOnTopHint)
        self._multi = multi
        self._custom_text = ""
        self._result = [] if multi else None
        self._allow_custom = allow_custom

        # Recomendada: acepta índice (int) o texto (str) o "" nada
        rec = None
        if isinstance(recommended, int):
            rec = recommended
        elif isinstance(recommended, str):
            for i, o in enumerate(options):
                if str(o).strip().lower() == recommended.strip().lower():
                    rec = i
                    break
                if recommended.lower() in str(o).lower():
                    rec = i
                    break

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        outer = QWidget()
        outer.setObjectName("optRoot")
        outer.setStyleSheet(f"""
            #optRoot {{ background: {C.BG2}; border: 1px solid {C.BORDER};
                        border-radius: 16px; }}
        """)

        main = QVBoxLayout(self)
        main.setContentsMargins(0, 0, 0, 0)
        main.addWidget(outer)
        olay = QVBoxLayout(outer)
        olay.setContentsMargins(20, 18, 20, 16)

        # Header
        hdr = QLabel("❓ ERIS PREGUNTA")
        hdr.setStyleSheet(f"color: {C.PRI}; font-size: 10px; font-weight: bold; letter-spacing: 3px;")
        olay.addWidget(hdr)

        qlbl = QLabel(question)
        qlbl.setWordWrap(True)
        qlbl.setStyleSheet(f"color: {C.TEXT}; font-size: 14px; font-weight: bold;")
        olay.addWidget(qlbl)
        olay.addSpacing(8)

        hint = QLabel("Seleccioná una opción" if not multi else "Podés seleccionar varias opciones")
        hint.setStyleSheet(f"color: {C.SUBALT if hasattr(C,'SUBALT') else C.BORDER}; font-size: 10px;")
        olay.addWidget(hint)
        olay.addSpacing(6)

        # Options area (scroll si hay muchas)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background: transparent; border: none;")
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 6, 0)
        bl.setSpacing(8)
        self._cards = []
        for i, opt in enumerate(options):
            card = _OptionCard(str(opt), i, recommended=(i == rec),
                               multi=multi,
                               checked=multi and rec is not None and i == rec)
            card.selected_changed.connect(lambda s, k=i: self._card_toggled(k, s))
            bl.addWidget(card)
            self._cards.append(card)
        bl.addStretch()
        scroll.setWidget(body)
        scroll.setFixedHeight(min(320, 56 + len(options) * 56))
        olay.addWidget(scroll)

        # Custom answer
        self._custom = QLineEdit()
        self._custom.setPlaceholderText("O escribí tu propia respuesta…")
        self._custom.setStyleSheet(f"""
            QLineEdit {{ background: {C.BG3}; color: {C.TEXT};
                border: 1px solid {C.BORDER}; border-radius: 10px;
                padding: 8px 12px; font-size: 12px; }}
            QLineEdit:focus {{ border: 1px solid {C.PRI}; }}
        """)
        if allow_custom:
            self._custom.setVisible(True)
            olay.addWidget(self._custom)
        else:
            self._custom.setVisible(False)
        if default:
            self._custom.setPlaceholderText(default)

        # Buttons
        btns = QHBoxLayout()
        skip = QPushButton("➖ Saltar (skip)")
        skip.setCursor(Qt.CursorShape.PointingHandCursor)
        skip.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.BORDER};
                border: 1px solid {C.BORDER}; border-radius: 10px;
                padding: 8px 16px; font-size: 11px; }}
            QPushButton:hover {{ color: {C.TEXT}; border-color: {C.TEXT}; }}
        """)
        skip.clicked.connect(lambda: self.done(QDialog.DialogCode.Rejected))
        self._ok = QPushButton("✅ Confirmar" if not multi else "✅ Confirmar selección")
        self._ok.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ok.setStyleSheet(f"""
            QPushButton {{ background: {C.PRI}; color: {C.BG};
                border: none; border-radius: 10px; padding: 8px 22px;
                font-size: 12px; font-weight: bold; }}
            QPushButton:hover {{ background: {C.PRI2 if hasattr(C,'PRI2') else C.PRI};
                color: {C.BG}; }}
        """)
        self._ok.clicked.connect(self._confirm)
        btns.addWidget(skip)
        btns.addStretch()
        btns.addWidget(self._ok)
        olay.addLayout(btns)

        # Full width: topmost dialog with fixed size
        self.setFixedWidth(480)

    def _card_toggled(self, index, _s):
        if self._multi:
            return
        # single: al elegir una, se deseleccionan las otras
        for i, card in enumerate(self._cards):
            card.set_selected(i == index)
        self._ok.setEnabled(True)

    def _confirm(self):
        if self._multi:
            self._result = [c.index for c in self._cards if c.is_selected()]
        else:
            sel = [c.index for c in self._cards if c.is_selected()]
            self._result = sel[0] if sel else None
        cust = self._custom.text().strip() if self._allow_custom else ""
        self._custom_text = cust
        self._ok.setEnabled(True)
        self.done(QDialog.DialogCode.Accepted)

    def result_values(self):
        """Devuelve índice(s) o texto custom, según lo elegido."""
        if self._custom_text:
            return self._custom_text
        if self._multi:
            return self._result
        return self._result

class _QuickMessage(QWidget):
    """Small one-line bar to write to ERIS when you cannot talk.

    No chat history: you type, press Enter, and ERIS answers by voice like
    any other turn. Esc or the x closes it; drag it from its edge.
    """

    _W, _H = 440, 54
    SENT_HINT = "Enviado: te contesto por voz"
    PLACEHOLDER = "Escribile a ERIS..."

    def __init__(self, on_command=None, parent=None, anchor=None):
        super().__init__(parent)
        self._on_command = on_command
        self._drag = None
        self.setWindowTitle("Mensaje a ERIS")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(self._W, self._H)
        row = QHBoxLayout(self)
        row.setContentsMargins(20, 9, 9, 9)
        row.setSpacing(8)
        self._inp = QLineEdit()
        self._inp.setPlaceholderText(self.PLACEHOLDER)
        self._inp.setStyleSheet(
            "QLineEdit{background:transparent;border:none;color:#e6ebf5;"
            "font-family:'Segoe UI';font-size:14px;selection-background-color:#2d6fb0;}"
        )
        self._inp.returnPressed.connect(self._send)
        self._inp.installEventFilter(self)
        row.addWidget(self._inp, 1)
        self._btn = QPushButton("\u27a4")
        self._btn.setToolTip("Enviar (Enter)")
        self._btn.setFixedSize(36, 36)
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.setStyleSheet(
            "QPushButton{background:#1f5f9e;color:#fff;border:none;border-radius:18px;font-size:15px;}"
            "QPushButton:hover{background:#2b7cc9;}QPushButton:pressed{background:#184a7a;}"
        )
        self._btn.clicked.connect(self._send)
        row.addWidget(self._btn)
        close = QPushButton("\u00d7")
        close.setToolTip("Cerrar (Esc)")
        close.setFixedSize(24, 24)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setStyleSheet(
            "QPushButton{background:transparent;color:#8792a6;border:none;font-size:17px;}"
            "QPushButton:hover{color:#ffffff;}"
        )
        close.clicked.connect(self.close)
        row.addWidget(close)
        QShortcut(QKeySequence("Escape"), self).activated.connect(self.close)
        self._hint_timer = QTimer(self)
        self._hint_timer.setSingleShot(True)
        self._hint_timer.timeout.connect(lambda: self._inp.setPlaceholderText(self.PLACEHOLDER))
        self._place(anchor)

    def _place(self, anchor):
        """Above the small orb when it is on screen, else bottom centre."""
        from PyQt6.QtWidgets import QApplication as _QA
        area = _QA.primaryScreen().availableGeometry()
        if anchor is not None:
            x = anchor.center().x() - self._W // 2
            y = anchor.top() - self._H + 40
            if y < area.top():
                y = anchor.bottom() - 40
        else:
            x = area.center().x() - self._W // 2
            y = area.bottom() - self._H - 40
        x = max(area.left() + 8, min(x, area.right() - self._W - 8))
        y = max(area.top() + 8, min(y, area.bottom() - self._H - 8))
        self.move(x, y)

    def open(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self._inp.setFocus()

    def _send(self):
        text = self._inp.text().strip()
        if not text:
            return
        self._inp.clear()
        if self._on_command:
            self._on_command(text)
        self._inp.setPlaceholderText(self.SENT_HINT)
        self._hint_timer.start(2500)

    def eventFilter(self, obj, e):
        if obj is self._inp and e.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.update()  # the border lights up while you type
        return super().eventFilter(obj, e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0, QColor(24, 30, 42, 238))
        grad.setColorAt(1, QColor(10, 13, 20, 238))
        p.setBrush(grad)
        focus = self._inp.hasFocus()
        p.setPen(QPen(QColor(110, 170, 235, 170) if focus else QColor(185, 200, 225, 90), 1.2))
        radius = rect.height() / 2
        p.drawRoundedRect(rect, radius, radius)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(110, 170, 235, 220) if focus else QColor(185, 200, 225, 140))
        p.drawEllipse(QPointF(11, rect.center().y()), 2.5, 2.5)
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None


class _FloatingTerminal(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Terminal - ERIS")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint)
        self.setFixedSize(540, 360)
        self.setStyleSheet("background:#050505;color:#00ff88;font-family:'Consolas','Courier New',monospace;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)
        hdr = QLabel("TERMINAL ERIS")
        hdr.setStyleSheet("color:#00cc66;font-weight:bold;font-size:12px;letter-spacing:1px;")
        lay.addWidget(hdr)
        self._out = QTextEdit()
        self._out.setReadOnly(True)
        self._out.setStyleSheet("background:#0a0a0a;border:1px solid #0f4020;border-radius:6px;color:#00ff88;font-size:12px;padding:6px;")
        self._out.append("<span style='color:#00cc66'>[ERIS terminal ready]</span>")
        lay.addWidget(self._out, 1)
        row = QHBoxLayout()
        row.setSpacing(6)
        self._inp = QLineEdit()
        self._inp.setPlaceholderText("$ comando...")
        self._inp.setStyleSheet("background:#0a0a0a;color:#00ff88;border:1px solid #0f4020;border-radius:6px;padding:5px 10px;font-size:12px;")
        self._inp.returnPressed.connect(self._run)
        btn = QPushButton("RUN")
        btn.setFixedSize(44, 30)
        btn.setStyleSheet("background:#0f4020;color:#00ff88;border:none;border-radius:6px;font-size:12px;font-weight:bold;")
        btn.clicked.connect(self._run)
        row.addWidget(self._inp, 1)
        row.addWidget(btn)
        lay.addLayout(row)
        from PyQt6.QtWidgets import QApplication as _QA
        sg = _QA.primaryScreen().geometry()
        self.move((sg.width()-self.width())//2+100, (sg.height()-self.height())//2+60)
    def _run(self):
        cmd = self._inp.text().strip()
        if not cmd: return
        self._inp.clear()
        self._out.append("<span style='color:#88ffcc'>$ " + cmd + "</span>")
        import subprocess as _sp
        try:
            r = _sp.run(cmd, shell=True, capture_output=True, text=True, timeout=15)
            out = (r.stdout or "").strip(); err = (r.stderr or "").strip()
            if out: self._out.append("<span style='color:#00ff88'>" + out + "</span>")
            if err: self._out.append("<span style='color:#ff6666'>" + err + "</span>")
            if not out and not err: self._out.append("<span style='color:#666'>sin salida</span>")
        except Exception as ex:
            self._out.append("<span style='color:#ff4444'>Error: " + str(ex) + "</span>")
        sb = self._out.verticalScrollBar()
        if sb: sb.setValue(sb.maximum())
    def append_log(self, text):
        self._out.append("<span style='color:#88ddff'>" + text + "</span>")
        sb = self._out.verticalScrollBar()
        if sb: sb.setValue(sb.maximum())

class _SnapHint(QWidget):
    """Translucent preview of the snap target shown while dragging.

    It is a frameless, input-transparent, always-on-top overlay so it never
    steals focus or the mouse from the window being dragged.
    """

    def __init__(self):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._fill = QColor(C.PRI_LIGHT)
        self._fill.setAlpha(55)
        self._border = QColor(C.PRI_LIGHT)
        self._border.setAlpha(200)

    def show_at(self, rect: QRect):
        self.setGeometry(rect)
        self.show()
        self.raise_()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(2, 2, -2, -2)
        p.setBrush(QBrush(self._fill))
        pen = QPen(self._border)
        pen.setWidth(2)
        p.setPen(pen)
        p.drawRoundedRect(r, 10, 10)


class _SubtitleLabel(QLabel):
    """Subtle subtitle under the orb with ERIS's latest words; fades when idle."""

    MAX_CHARS = 180
    IDLE_MS = 7000

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("erisSubtitle")
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet(
            "#erisSubtitle { color: #d4d4d8; background: transparent;"
            " font-size: 15px; padding: 4px 48px 18px 48px; }"
        )
        self.setMaximumHeight(90)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(self.IDLE_MS)
        self._hide_timer.timeout.connect(self.clear_text)
        self.hide()

    def show_text(self, text: str):
        text = " ".join(str(text or "").split())
        if not text:
            return
        if len(text) > self.MAX_CHARS:
            text = "…" + text[-self.MAX_CHARS:].lstrip()
        self.setText(text)
        self.show()
        self._hide_timer.start()

    def clear_text(self):
        self._hide_timer.stop()
        self.setText("")
        self.hide()


class _WindowTitleBar(QWidget):
    """Thin drag bar for the frameless main window.

    Drag anywhere on the bar to move the window (snapping to screen edges
    like a normal window), double click to toggle fullscreen, and use the
    two buttons to minimize or quit. It dims out of the way (transparent)
    until the pointer enters it.
    """

    def __init__(self, host):
        super().__init__(host)
        self._host = host
        self._drag_offset = None
        self._drag_moved = False
        self.setObjectName("erisTitleBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(36)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 8, 0)
        lay.setSpacing(6)

        self._title = QLabel("ERIS")
        self._title.setObjectName("erisTitle")
        self._title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self._title)

        # Live status pill: colored dot + state label
        self._status = QWidget()
        self._status.setObjectName("erisStatus")
        self._status.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._status.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        s_lay = QHBoxLayout(self._status)
        s_lay.setContentsMargins(10, 3, 12, 3)
        s_lay.setSpacing(7)
        self._status_dot = QLabel()
        self._status_dot.setFixedSize(8, 8)
        self._status_text = QLabel()
        self._status_text.setObjectName("erisStatusText")
        s_lay.addWidget(self._status_dot)
        s_lay.addWidget(self._status_text)
        lay.addSpacing(6)
        lay.addWidget(self._status)
        lay.addStretch(1)

        self._btn_mute = self._make_button(self._ICONS["mic"], False)
        self._btn_mute.setCheckable(True)
        self._btn_mute.clicked.connect(lambda _=False: host._toggle_mute())
        lay.addWidget(self._btn_mute)

        self._btn_settings = self._make_button(self._ICONS["settings"], False)
        self._btn_settings.setToolTip("Configuraci\u00f3n")
        self._btn_settings.clicked.connect(lambda _=False: host._open_settings())
        lay.addWidget(self._btn_settings)

        self._btn_full = self._make_button(self._ICONS["full"], False)
        self._btn_full.setToolTip("Pantalla completa (F11)")
        self._btn_full.clicked.connect(lambda _=False: host._toggle_fullscreen())
        lay.addWidget(self._btn_full)

        lay.addSpacing(4)
        self._btn_min = self._make_button(self._ICONS["min"], False)
        self._btn_min.setToolTip("Minimizar")
        self._btn_min.clicked.connect(lambda _=False: host.showMinimized())
        lay.addWidget(self._btn_min)

        self._btn_close = self._make_button(self._ICONS["close"], True)
        self._btn_close.setToolTip("Cerrar ERIS")
        self._btn_close.clicked.connect(lambda _=False: host._quit_app())
        lay.addWidget(self._btn_close)

        self.setStyleSheet(
            f"""
            #erisTitleBar {{ background: #000000; border: none; }}
            #erisTitleBar[hovered="true"] {{
                background-color: #0b0b0f;
                border-bottom: 1px solid #1c1c24;
            }}
            #erisTitle {{
                color: #f4f4f5; background: transparent;
                font-size: 12px; font-weight: 700; letter-spacing: 4px;
            }}
            #erisStatus {{
                background: #111116; border: 1px solid #22222b; border-radius: 11px;
            }}
            #erisStatusText {{
                color: #a1a1aa; background: transparent; font-size: 11px; font-weight: 600;
            }}
            QPushButton#erisTbBtn, QPushButton#erisTbClose {{
                color: #a1a1aa; background: transparent; border: none;
                border-radius: 8px; font-family: {self._ICON_FONT}; font-size: 13px;
            }}
            QPushButton#erisTbBtn:hover {{ color: #ffffff; background: #1d1d24; }}
            QPushButton#erisTbBtn:checked {{ color: #f87171; background: #2a1215; }}
            QPushButton#erisTbClose:hover {{ color: #ffffff; background: #c42b1c; }}
            """
        )
        self.set_status("IDLE")

    # Segoe Fluent/MDL2 icon glyphs on Windows; plain symbols elsewhere.
    _WIN_ICONS = {"mic": "\ue720", "settings": "\ue713", "full": "\ue740",
                  "min": "\ue921", "close": "\ue8bb"}
    _TEXT_ICONS = {"mic": "\u25cf", "settings": "\u2699", "full": "\u2922",
                   "min": "\u2013", "close": "\u2715"}
    _ICONS = _WIN_ICONS if os.name == "nt" else _TEXT_ICONS
    _ICON_FONT = "'Segoe Fluent Icons', 'Segoe MDL2 Assets'" if os.name == "nt" else "sans-serif"

    _STATUS = {
        "IDLE": ("En espera", "#71717a"),
        "INITIATING": ("Iniciando", "#a1a1aa"),
        "LISTENING": ("Escuchando", "#4ade80"),
        "THINKING": ("Pensando", "#fbbf24"),
        "SPEAKING": ("Hablando", "#60a5fa"),
        "MUTED": ("Silenciada", "#f87171"),
        "ERROR": ("Error", "#ef4444"),
    }

    def set_status(self, state: str):
        """Update the status pill and the mute button from an ERIS state."""
        key = str(state).upper()
        label, color = self._STATUS.get(key, self._STATUS["IDLE"])
        self._status_text.setText(label)
        self._status_dot.setStyleSheet(f"background: {color}; border-radius: 4px;")
        muted = key == "MUTED"
        self._btn_mute.setChecked(muted)
        self._btn_mute.setToolTip(
            "Activar micr\u00f3fono (Ctrl+M)" if muted else "Silenciar micr\u00f3fono (Ctrl+M)")

    def _make_button(self, text: str, is_close: bool) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("erisTbClose" if is_close else "erisTbBtn")
        btn.setFixedSize(34, 26)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        return btn

    def _repolish(self):
        style = self.style()
        if style is not None:
            style.unpolish(self)
            style.polish(self)

    def enterEvent(self, e):
        self.setProperty("hovered", True)
        self._repolish()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.setProperty("hovered", False)
        self._repolish()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(e)
        self._drag_offset = (
            e.globalPosition().toPoint() - self._host.frameGeometry().topLeft()
        )
        self._drag_moved = False
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        e.accept()

    def mouseMoveEvent(self, e):
        if self._drag_offset is not None and (e.buttons() & Qt.MouseButton.LeftButton):
            self._host.move(e.globalPosition().toPoint() - self._drag_offset)
            self._drag_moved = True
            self._host._update_snap_hint(e.globalPosition().toPoint())
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            moved = self._drag_moved
            self._drag_moved = False
            self._host._hide_snap_hint()
            if moved:
                self._host._maybe_snap(e.globalPosition().toPoint())
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._host._hide_snap_hint()
            self._host._toggle_fullscreen()
            e.accept()
            return
        super().mouseDoubleClickEvent(e)


class MainWindow(QMainWindow):
    _log_sig = pyqtSignal(str)
    _state_sig = pyqtSignal(str)
    _chunk_sig = pyqtSignal(str)
    _shutdown_sig = pyqtSignal()

    def __init__(self, float_orb=None, vrm_avatar=None):
        super().__init__()
        self.on_text_command = None
        self.on_stop_command = None
        self.on_config_saved = None
        self.on_mute_command = None
        self._muted = False
        self._float_orb = float_orb
        self._vrm_avatar = vrm_avatar
        self._eris_accum = ""
        self._floating_permiso = FloatingPermiso()
        self._drag_pos = None

        self._setup_window()
        self._setup_ui()
        self._setup_tray()
        self._setup_signals()
        self._setup_shortcuts()
        self.show()
        # _try_acrylic deshabilitado: causa transparencia no deseada

    def _setup_window(self):
        self.setWindowTitle("ERIS-AGENT")
        # Frameless window that can be dragged, resized and adapted to any
        # screen (see _WindowTitleBar and the geometry helpers below).
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setMinimumSize(480, 360)
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor("#000000"))
        self.setPalette(palette)
        self.setStyleSheet("QMainWindow { background-color: #000000; } QWidget { background-color: #000000; }")
        icon_path = str(_base_dir() / "assets" / "ICOERIS.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        try:
            import ctypes
            _SHELL32.SetCurrentProcessExplicitAppUserModelID("ERIS.Assistant.v2")
        except Exception:
            pass
        self._setup_window_tracking()
        self._setup_geometry()

    def _setup_window_tracking(self):
        """Wire screen-change notifications and the geometry save debounce."""
        if getattr(self, "_screen_tracking_ready", False):
            return
        self._screen_tracking_ready = True
        self._watched_screen = None
        if not hasattr(self, "_windowed_geometry"):
            self._windowed_geometry = None
        app = QApplication.instance()
        if app is not None:
            for name in ("primaryScreenChanged", "screenAdded", "screenRemoved"):
                signal = getattr(app, name, None)
                if signal is None:
                    continue
                try:
                    signal.connect(self._on_screen_changed)
                except Exception:
                    pass
        self._geom_timer = QTimer(self)
        self._geom_timer.setSingleShot(True)
        self._geom_timer.setInterval(700)
        self._geom_timer.timeout.connect(self._save_geometry)
        self._bind_current_screen()

    def _setup_geometry(self):
        """Restore the saved window rect (validated) or pick a screen fit."""
        if getattr(self, "_geometry_applied", False):
            return
        self._geometry_applied = True
        screen = QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else QRect(0, 0, 1920, 1080)
        rect = None
        saved = _read_ui_config().get("window_geometry")
        if isinstance(saved, dict):
            try:
                rect = QRect(
                    int(saved["x"]), int(saved["y"]),
                    int(saved["w"]), int(saved["h"]),
                )
            except Exception:
                rect = None
        if rect is None or rect.width() < 480 or rect.height() < 360:
            target = QApplication.screenAt(QCursor.pos()) or screen
            rect = _default_window_geometry(
                target.availableGeometry() if target is not None else avail
            )
        else:
            target = QApplication.screenAt(rect.center()) or screen
            rect = _clamp_window_geometry(
                rect, target.availableGeometry() if target is not None else avail
            )
        self._windowed_geometry = QRect(rect)
        self.setGeometry(rect)

    def _bind_current_screen(self):
        scr = self.screen()
        if scr is None or scr is self._watched_screen:
            return
        old = self._watched_screen
        if old is not None:
            try:
                old.geometryChanged.disconnect(self._on_screen_changed)
            except Exception:
                pass
        try:
            scr.geometryChanged.connect(self._on_screen_changed)
        except Exception:
            pass
        self._watched_screen = scr

    def _on_screen_changed(self, *_):
        self._bind_current_screen()
        # Defer: Qt is still reconfiguring geometry when the signal fires.
        QTimer.singleShot(150, self._ensure_on_screen)

    def _ensure_on_screen(self):
        """Keep the window inside the usable area after a monitor/rotation change."""
        if self.isFullScreen() or self.isMinimized() or not self.isVisible():
            return
        scr = self.screen() or QApplication.primaryScreen()
        if scr is None:
            return
        avail = scr.availableGeometry()
        rect = self.geometry()
        if avail.contains(rect):
            return
        w = min(rect.width(), avail.width())
        h = min(rect.height(), avail.height())
        if not avail.intersects(rect) or rect.width() > avail.width() or rect.height() > avail.height():
            x = avail.x() + (avail.width() - w) // 2
            y = avail.y() + (avail.height() - h) // 2
        else:
            x = min(max(rect.x(), avail.x()), avail.right() - w + 1)
            y = min(max(rect.y(), avail.y()), avail.bottom() - h + 1)
        self.setGeometry(QRect(x, y, w, h))

    def _queue_geometry_save(self):
        timer = getattr(self, "_geom_timer", None)
        if (
            timer is not None
            and getattr(self, "_geometry_applied", False)
            and self.isVisible()
            and not self.isFullScreen()
            and not self.isMinimized()
        ):
            timer.start()

    def _save_geometry(self, force: bool = False):
        if not getattr(self, "_geometry_applied", False):
            return
        if self.isFullScreen() or self.isMinimized():
            return
        if not force and not self.isVisible():
            return
        rect = self.geometry()
        if rect.width() < 200 or rect.height() < 200:
            return
        new_geom = {
            "x": rect.x(), "y": rect.y(),
            "w": rect.width(), "h": rect.height(),
        }
        saved = _read_ui_config().get("window_geometry")
        if isinstance(saved, dict) and all(
            saved.get(k) == v for k, v in new_geom.items()
        ):
            return
        _patch_ui_config({"window_geometry": new_geom})

    def _toggle_fullscreen(self):
        self._hide_snap_hint()
        if self.isFullScreen():
            self.showNormal()
            if self._windowed_geometry is not None:
                self.setGeometry(self._windowed_geometry)
            if getattr(self, "_title_bar", None) is not None:
                self._title_bar.setVisible(True)
            self._queue_geometry_save()
        else:
            self._windowed_geometry = QRect(self.geometry())
            self.showFullScreen()
            if getattr(self, "_title_bar", None) is not None:
                self._title_bar.setVisible(False)

    _SNAP_THRESHOLD = 24

    def _snap_hint_widget(self):
        hint = getattr(self, "_snap_hint", None)
        if hint is None:
            try:
                hint = _SnapHint()
            except Exception:
                hint = None
            self._snap_hint = hint
        return hint

    def _snap_target(self, global_pos):
        """Return the snap QRect for the current window position, or None."""
        if self.isFullScreen() or self.isMinimized():
            return None
        scr = (
            QApplication.screenAt(global_pos)
            or self.screen()
            or QApplication.primaryScreen()
        )
        if scr is None:
            return None
        return _snap_target_for_rect(
            self.geometry(), scr.availableGeometry(), self._SNAP_THRESHOLD
        )

    def _update_snap_hint(self, global_pos):
        """Show/move the translucent snap preview while dragging."""
        try:
            target = self._snap_target(global_pos)
            hint = self._snap_hint_widget()
            if hint is None:
                return
            if target is None:
                if hint.isVisible():
                    hint.hide()
            else:
                hint.show_at(target)
        except Exception:
            self._hide_snap_hint()

    def _hide_snap_hint(self):
        hint = getattr(self, "_snap_hint", None)
        if hint is not None and hint.isVisible():
            hint.hide()

    def _maybe_snap(self, global_pos):
        """Tile the window when it was dropped against a screen edge."""
        try:
            target = self._snap_target(global_pos)
        except Exception:
            target = None
        if target is None:
            return
        self._windowed_geometry = QRect(target)
        self.setGeometry(target)
        self._queue_geometry_save()

    _RESIZE_MARGIN = 6

    def _edges_at(self, pos) -> Qt.Edge:
        edges = Qt.Edge(0)
        if pos.x() <= self._RESIZE_MARGIN:
            edges |= Qt.Edge.LeftEdge
        if pos.x() >= self.width() - self._RESIZE_MARGIN:
            edges |= Qt.Edge.RightEdge
        if pos.y() <= self._RESIZE_MARGIN:
            edges |= Qt.Edge.TopEdge
        if pos.y() >= self.height() - self._RESIZE_MARGIN:
            edges |= Qt.Edge.BottomEdge
        return edges

    def _update_edge_cursor(self, global_pos):
        central = self.centralWidget()
        if central is None:
            return
        local = self.mapFromGlobal(global_pos)
        edges = self._edges_at(local) if self.rect().contains(local) else Qt.Edge(0)
        left = bool(edges & Qt.Edge.LeftEdge)
        right = bool(edges & Qt.Edge.RightEdge)
        top = bool(edges & Qt.Edge.TopEdge)
        bottom = bool(edges & Qt.Edge.BottomEdge)
        if (left and top) or (right and bottom):
            shape = Qt.CursorShape.SizeFDiagCursor
        elif (right and top) or (left and bottom):
            shape = Qt.CursorShape.SizeBDiagCursor
        elif left or right:
            shape = Qt.CursorShape.SizeHorCursor
        elif top or bottom:
            shape = Qt.CursorShape.SizeVerCursor
        else:
            shape = Qt.CursorShape.ArrowCursor
        if central.cursor().shape() != shape:
            if shape == Qt.CursorShape.ArrowCursor:
                central.unsetCursor()
            else:
                central.setCursor(shape)
        # Moving from the edge onto a child widget (orb, title bar, labels)
        # sends no MouseMove to the central widget, and children inherit its
        # cursor: poll while a resize cursor is shown so it never sticks.
        timer = getattr(self, "_edge_cursor_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setInterval(80)
            timer.timeout.connect(self._poll_edge_cursor)
            self._edge_cursor_timer = timer
        if shape == Qt.CursorShape.ArrowCursor:
            timer.stop()
        elif not timer.isActive():
            timer.start()

    def _poll_edge_cursor(self):
        self._update_edge_cursor(QCursor.pos())

    def eventFilter(self, obj, ev):
        try:
            if obj is self.centralWidget() and not self.isFullScreen():
                etype = ev.type()
                if etype == QEvent.Type.MouseMove:
                    self._update_edge_cursor(ev.globalPosition().toPoint())
                elif (
                    etype == QEvent.Type.MouseButtonPress
                    and ev.button() == Qt.MouseButton.LeftButton
                ):
                    edges = self._edges_at(
                        self.mapFromGlobal(ev.globalPosition().toPoint())
                    )
                    if edges:
                        wh = self.windowHandle()
                        if wh is not None and wh.startSystemResize(edges):
                            return True
        except Exception:
            pass
        return super().eventFilter(obj, ev)

    def moveEvent(self, e):
        super().moveEvent(e)
        self._bind_current_screen()
        self._queue_geometry_save()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._queue_geometry_save()

    def hideEvent(self, e):
        try:
            self._hide_snap_hint()
        except Exception:
            pass
        try:
            self._save_geometry(force=True)
        except Exception:
            pass
        super().hideEvent(e)
        self._sync_small_orb()

    def closeEvent(self, e):
        try:
            self._save_geometry(force=True)
        except Exception:
            pass
        super().closeEvent(e)

    def _try_acrylic(self):
        try:
            import ctypes
            from ctypes import wintypes
            class _AP(ctypes.Structure):
                _fields_ = [("AccentState", wintypes.DWORD), ("AccentFlags", wintypes.DWORD), ("GradientColor", wintypes.DWORD), ("AnimationId", wintypes.DWORD)]
            class _WCD(ctypes.Structure):
                _fields_ = [("Attribute", wintypes.DWORD), ("Data", ctypes.POINTER(_AP)), ("SizeOfData", ctypes.c_size_t)]
            hwnd = int(self.winId())
            ap = _AP()
            ap.AccentState = 4  # ACCENT_ENABLE_ACRYLICBLURBEHIND
            bg = C.BG.lstrip("#")
            r, g, b = int(bg[0:2], 16), int(bg[2:4], 16), int(bg[4:6], 16)
            ap.GradientColor = (0xcc << 24) | (b << 16) | (g << 8) | r  # AABBGGRR
            wcd = _WCD()
            wcd.Attribute = 19  # WCA_ACCENT_POLICY
            wcd.SizeOfData = ctypes.sizeof(ap)
            wcd.Data = ctypes.pointer(ap)
            _WIN32.SetWindowCompositionAttribute(hwnd, ctypes.pointer(wcd))
        except Exception:
            pass

    def _setup_ui(self):
        """Nueva interfaz: fondo negro s?lido, solo el orbe WebGL centrado."""
        central = QWidget()
        central.setStyleSheet("background: #000000;")
        central.setMouseTracking(True)
        central.installEventFilter(self)
        self.setCentralWidget(central)

        layout = QVBoxLayout(central)
        # A thin border band lets the frameless window be resized from the
        # edges (the WebGL orb consumes the rest of the mouse events).
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(0)

        # Barra de arrastre (reserva 30px arriba; transparente en reposo)
        self._title_bar = _WindowTitleBar(self)
        self._title_bar.setVisible(not self.isFullScreen())
        layout.addWidget(self._title_bar)

        # Orbe WebGL centrado, ocupa el resto de la ventana
        self._orb = WebGLOrb()
        self._orb.setStyleSheet("background: #000000;")
        self._orb.wheel_callback = self.handle_orb_petal  # petals of the big orb
        layout.addWidget(self._orb, 1)

        # Subtitles with ERIS's latest words (fade when idle)
        self._caption = _SubtitleLabel()
        layout.addWidget(self._caption)

        # Compatibilidad: face widget oculto (el c?digo de ERIS puede llamar a self._face)
        self._face = FaceWidget("neutral")
        self._face.hide()

        # Paneles laterales (compatibilidad, ocultos)
        class _StubPanel(QWidget):
            def __init__(self, *a, **kw):
                super().__init__(*a, **kw)
                self._visible = False
            def log_info(self, *a): pass
            def refresh_theme(self): pass
            def refresh(self): pass
        self._term_panel = _StubPanel()
        self._term_panel.hide()
        self._deck_panel = _StubPanel()
        self._deck_panel.hide()
        self._transcript = QTextEdit()
        self._transcript.hide()
        self._chat_input = QLineEdit()
        self._chat_input.hide()
        self._float_orb_connected = False

    def _setup_shortcuts(self):
        QShortcut(QKeySequence("Ctrl+M"), self).activated.connect(self._toggle_mute)
        QShortcut(QKeySequence("Ctrl+,"), self).activated.connect(self._open_settings)
        QShortcut(QKeySequence("Ctrl+T"), self).activated.connect(self._toggle_terminal)
        QShortcut(QKeySequence("Ctrl+D"), self).activated.connect(self._toggle_deck)
        QShortcut(QKeySequence("Escape"), self).activated.connect(self._go_to_orb)
        QShortcut(QKeySequence("F11"), self).activated.connect(self._toggle_fullscreen)
        QShortcut(QKeySequence("Ctrl+Alt+A"), self).activated.connect(self._open_anim_studio)
        QShortcut(QKeySequence("Ctrl+Q"), self).activated.connect(self._quit_app)

    def _go_to_orb(self):
        """Oculta la ventana principal, muestra orbe flotante o avatar 3D."""
        try:
            self._save_geometry(force=True)
        except Exception:
            pass
        floating = self._central_visual_cfg("floating_visual", "orb") == "vrm"
        use_vrm = floating and self._vrm_avatar is not None
        if use_vrm:
            self._vrm_avatar.show_float()
        elif self._float_orb:
            self._float_orb.show_float()
        self.hide()

    def _open_anim_studio(self):
        """Abre el estudio de animación 3D (Ctrl+Alt+A)."""
        if self._vrm_avatar is None:
            return
        studio = VrmAnimStudio(self._vrm_avatar, self)
        studio.exec()

    def _setup_tray(self):
        icon_path = str(_base_dir() / "assets" / "ICOERIS.ico")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()
        self._tray = QSystemTrayIcon(icon, self)
        self._tray.setToolTip("ERIS-AGENT")
        menu = QMenu()
        show_a = menu.addAction("Mostrar ERIS")
        show_a.triggered.connect(lambda: (self.show(), self.raise_(), self.activateWindow()))
        settings_a = menu.addAction("Configuración")
        settings_a.triggered.connect(self._open_settings)
        menu.addSeparator()
        quit_a = menu.addAction("Salir")
        quit_a.triggered.connect(self._quit_app)
        self._tray.setContextMenu(menu)
        self._tray.show()
        self._tray.activated.connect(self._on_tray_activated)

    def _on_tray_activated(self, reason):
        """One click (or double click) on the tray icon brings ERIS back."""
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_main()

    def _setup_signals(self):
        self._state_sig.connect(self._apply_state)
        self._chunk_sig.connect(self._on_chunk)

    def _open_settings(self):
        current_theme = C.get_theme()
        dlg = SettingsDialog(self)
        dlg.saved.connect(self._on_config_saved)
        if dlg.exec():
            new_theme = C.get_theme()
            if new_theme != current_theme:
                self._apply_theme(new_theme)

    def _apply_theme(self, theme: str):
        C.set_theme(theme)
        apply_theme_from_ui(THEMES.get(theme, THEMES["gold"]))
        self._setup_window()
        self._setup_ui()
        self._apply_state(self._orb._state)
        self._orb.set_state(self._orb._state)
        if hasattr(self, '_term_panel') and self._term_panel:
            self._term_panel.refresh_theme()
        self.show()

    def _central_visual_cfg(self, key: str = "central_visual", default: str = "face") -> str:
        try:
            from core.logging_setup import API_CONFIG_PATH
            if API_CONFIG_PATH.exists():
                return json.loads(API_CONFIG_PATH.read_text("utf-8")).get(key, default)
        except Exception:
            pass
        return default

    def _apply_central_visual(self, mode: str = ""):
        mode = mode or self._central_visual_cfg()
        if not hasattr(self, "_face"):
            return
        face_mode = mode == "face"
        self._face.setVisible(face_mode)
        self._orb.setVisible(not face_mode)
        self._visual_mode = "face" if face_mode else "orb"
        if face_mode:
            self._apply_state(getattr(self._orb, "_state", "IDLE"))

    def _on_config_saved(self, cfg: dict):
        self._apply_central_visual(cfg.get("central_visual", "face"))
        if self.on_config_saved:
            self.on_config_saved(cfg)

    def _toggle_mute(self):
        self.toggle_mute_quiet()
        self.show()
        self.raise_()

    def toggle_mute_quiet(self):
        """Mute or unmute without bringing the main window up (orb petal)."""
        self._muted = not self._muted
        self.set_state("MUTED" if self._muted else "IDLE")
        if self.on_mute_command:
            self.on_mute_command(self._muted)

    def handle_orb_petal(self, name: str):
        """A petal of the floating orb was clicked."""
        if name == "mute":
            MainWindow.toggle_mute_quiet(self)
            return
        action = {"chat": "_wheel_chat", "files": "_wheel_files", "terminal": "_wheel_terminal"}.get(name)
        if action:
            getattr(self, action)()

    def _toggle_terminal(self):
        if hasattr(self, '_term_panel') and self._term_panel:
            deck_vis = self._deck_panel is not None and self._deck_panel._visible
            if self._term_panel._visible:
                self._term_panel.hide()
                self._term_panel._visible = False
                self._splitter.setSizes([1, 0, 1] if deck_vis else [1, 0, 0])
            else:
                self._term_panel.show()
                self._term_panel._visible = True
                self._splitter.setSizes([1, 1, 1] if deck_vis else [1, 1, 0])

    def _toggle_deck(self):
        if hasattr(self, '_deck_panel') and self._deck_panel:
            term_vis = self._term_panel._visible
            if self._deck_panel._visible:
                self._deck_panel.hide()
                self._deck_panel._visible = False
                self._splitter.setSizes([1, 1 if term_vis else 0, 0])
            else:
                self._deck_panel.show()
                self._deck_panel._visible = True
                self._deck_panel.refresh()
                self._splitter.setSizes([1, 1 if term_vis else 0, 1])

    def _sync_small_orb(self):
        """One orb at a time: the small orb shows only while this window is
        hidden or minimized (two particle spheres would double the work)."""
        orb = getattr(self, "_float_orb", None)
        if orb is None:
            return
        big_shown = self.isVisible() and not self.isMinimized()
        big_orb = getattr(self, "_orb", None)
        if big_orb is not None and hasattr(big_orb, "set_paused"):
            big_orb.set_paused(not big_shown)  # never draw an orb nobody sees
        if big_shown:
            orb.hide_float()
        elif not (self._vrm_avatar and self._vrm_avatar.isVisible()):
            orb.show_float()

    def showEvent(self, e):
        super().showEvent(e)
        self._sync_small_orb()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == e.Type.WindowStateChange:
            self._sync_small_orb()

    def show_main(self):
        # Showing the window hides the small orb (see _sync_small_orb).
        if self._vrm_avatar:
            self._vrm_avatar.hide_float()
        self.show()
        self.raise_()
        self.activateWindow()

    def _apply_state(self, state: str):
        self._orb.set_state(state)
        bar = getattr(self, "_title_bar", None)
        if bar is not None:
            bar.set_status(state)
        face = getattr(self, "_face", None)
        if face is not None and getattr(face, "isVisible", lambda: False)() and not face.isHidden():
            expr = {
                "IDLE": "neutral", "LISTENING": "smiling", "THINKING": "thinking",
                "SPEAKING": "happy", "INITIATING": "neutral", "MUTED": "neutral",
                "ERROR": "crying",
            }.get(state, "neutral")
            if face.music <= 0 and face.expr != expr:
                face.set_expr(expr)
            face.set_mood(state in ("IDLE", "LISTENING", "MUTED"))


    def _handle_wheel_action(self, action):
        actions = {"files": self._wheel_files, "chat": self._wheel_chat, "settings": self._wheel_settings, "terminal": self._wheel_terminal}
        fn = actions.get(action)
        if fn: fn()

    def _wheel_files(self):
        from PyQt6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(self, "Enviar archivo a ERIS", "", "Todos los archivos (*.*)")
        if not path: return
        import os as _os
        ext = _os.path.splitext(path)[1].lower()
        img_exts = {".png",".jpg",".jpeg",".gif",".webp",".bmp",".tiff",".tif"}
        cmd = ("[IMAGE_FILE] path=" if ext in img_exts else "[DOC_FILE] path=") + path
        if self.on_text_command: self.on_text_command(cmd)

    def _wheel_chat(self):
        bar = getattr(self, "_quick_msg", None)
        if bar is not None and bar.isVisible():
            bar.open()
            return
        orb = getattr(self, "_float_orb", None)
        anchor = orb.frameGeometry() if orb is not None and orb.isVisible() else None
        self._quick_msg = _QuickMessage(self.on_text_command, parent=None, anchor=anchor)
        self._quick_msg.open()

    def _wheel_settings(self):
        self._open_settings()

    def _wheel_terminal(self):
        if hasattr(self, "_term_float") and self._term_float and self._term_float.isVisible():
            self._term_float.raise_(); return
        self._term_float = _FloatingTerminal(parent=None)
        self._term_float.show()

    def _send_chat(self):
        text = self._chat_input.text().strip()
        if not text:
            return
        self._chat_input.clear()
        # Show in transcript
        self._append_transcript(f"<b style='color:{C.PRI}'>Tú:</b> {text}")
        if self.on_text_command:
            self.on_text_command(text)

    def _pick_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Selecciona una imagen para ERIS", "",
            "Imágenes (*.png *.jpg *.jpeg *.gif *.webp *.bmp *.tiff *.tif);;Todos los archivos (*.*)"
        )
        if path:
            self._send_image(path)

    def _send_image(self, path: str):
        path = path.strip()
        if not path:
            return
        name = os.path.basename(path)
        self._append_transcript(f"<b style='color:{C.PRI}'>Tú:</b> 🖼️ {name}")
        if self.on_text_command:
            self.on_text_command(f"[IMAGE_FILE] path={path}")

    def _pick_document(self):
        doc_filter = (
            "Documentos (*.pdf *.docx *.docm *.xlsx *.xlsm *.pptx *.pptm *.txt "
            "*.md *.csv *.json *.xml *.html *.py *.js *.ts *.java *.c *.cpp *.go "
            "*.rs *.rb *.php *.sql *.sh *.bat *.ps1 *.yaml *.yml *.toml);;"
            "Todos los archivos (*.*)"
        )
        path, _ = QFileDialog.getOpenFileName(
            self, "Selecciona un documento para ERIS", "", doc_filter
        )
        if path:
            self._send_document(path)

    def _send_document(self, path: str):
        path = path.strip()
        if not path:
            return
        name = os.path.basename(path)
        self._append_transcript(f"<b style='color:{C.PRI}'>Tú:</b> 📄 {name}")
        if self.on_text_command:
            self.on_text_command(f"[DOC_FILE] path={path}")

    def _append_transcript(self, html: str):
        self._transcript.append(html)
        sb = self._transcript.verticalScrollBar()
        if sb:
            sb.setValue(sb.maximum())

    def _append_thought(self, text: str):
        """Pensamiento interno de Eris en el transcript (cursiva y tenue)."""
        clean = text.replace("PENSANDO: ", "").replace("💭", "").strip()
        self._append_transcript(
            f"<i style='color:{getattr(C, 'TEXT_DIM', '#8a8a9a')}'>💭 {clean}</i>"
        )

    def _update_eris_line(self, text: str):
        """Replace the last ERIS line in transcript with accumulated text."""
        doc = self._transcript.document()
        block = doc.lastBlock()
        if block.isValid() and block.text().startswith("ERIS:"):
            cursor = self._transcript.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            cursor.movePosition(cursor.MoveOperation.StartOfBlock)
            cursor.movePosition(cursor.MoveOperation.EndOfBlock, cursor.MoveMode.KeepAnchor)
            cursor.insertHtml(f"<span style='color:{C.PRI_LIGHT}'><b>ERIS:</b> {text}</span>")
        else:
            self._append_transcript(f"<span style='color:{C.PRI_LIGHT}'><b>ERIS:</b> {text}</span>")
        sb = self._transcript.verticalScrollBar()
        if sb:
            sb.setValue(sb.maximum())

    def _on_chunk(self, chunk: str):
        if chunk == "__clear__":
            self._caption.clear_text()
            self._transcript.clear()
            self._eris_accum = ""
            return
        self._caption.show_text(self._eris_accum + chunk)
        # Accumulate and show in transcript
        self._eris_accum = self._eris_accum + chunk
        self._update_eris_line(self._eris_accum)

    def _quit_app(self):
        try:
            self._save_geometry(force=True)
        except Exception:
            pass
        self._shutdown_sig.emit()
        QApplication.quit()

    # ── Public API ─────────────────────────────────────────────────────────
    def set_state(self, state: str):
        self._state_sig.emit(state)
        if self._float_orb and self._float_orb.isVisible():
            self._float_orb.set_state(state)
        if self._vrm_avatar and self._vrm_avatar.isVisible():
            self._vrm_avatar.set_state(state)

    def write_log(self, text: str):
        if text == "__hide__":
            return
        if text.startswith("__"):
            return
        clean = text.replace("SYS: ", "").replace("ERIS: ", "").replace("⚡ ", "")
        # The visible subtitle only shows ERIS's spoken words (_on_chunk);
        # system log lines go to the (hidden) transcript and terminal panel.
        parts = text.split(":", 1)
        if len(parts) >= 2:
            label = parts[0].strip()
            msg = parts[1].strip()
            color = C.TEXT_DIM
            if label in ("SYS", "ERIS"):
                color = C.PRI_LIGHT
            elif label == "ERR":
                color = C.ERROR
            self._append_transcript(f"<span style='color:{color}'><b>{label}:</b> {msg}</span>")
        # Also log to terminal panel
        if hasattr(self, '_term_panel') and self._term_panel is not None:
            if "ERR" in text or "error" in text.lower():
                self._term_panel.log_error(clean)
            else:
                self._term_panel.log_info(clean)

    def show_plan(self, steps, statuses=None):
        """Muestra el plan del agente autónomo en el transcript con estados."""
        if not steps:
            return
        statuses = statuses or []
        rows = []
        for i, step in enumerate(steps, 1):
            desc = step if isinstance(step, str) else (step.get("description", "") if isinstance(step, dict) else str(step))
            st = ""
            if i - 1 < len(statuses) and statuses[i - 1]:
                st = f" [{statuses[i - 1].upper()}]"
            rows.append(f"<b>{i}.</b> {desc}{st}")
        html = "<span style='color:#d4a94f'><b>AGENTE — PLAN</b></span><br/>" + "<br/>".join(rows)
        self._append_transcript(html)

    def _ask_dialog(self, question, options=None, multi=False, recommended=None,
                    allow_custom=False, default=""):
        """Diálogo modal interactivo (se ejecuta en el hilo Qt vía ErisUI.ask).
        Menú con opciones tipo tarjetas, opción recomendada, modo single/multi
        y respuesta custom."""
        opts = [str(o) for o in (options or [])]
        if opts:
            dlg = OptionDialog(question, opts, multi=multi,
                               recommended=recommended,
                               allow_custom=allow_custom, default=default)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                val = dlg.result_values()
                if val is None:
                    return "skip"
                return val
            return "skip"
        # Sin opciones → input libre estilo opencode
        from PyQt6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getText(None, "ERIS — Pregunta", question)
        return str(text if ok else "skip")

    def stream_eris_chunk(self, chunk: str):
        self._chunk_sig.emit(chunk)

    def clear_eris_response(self):
        self._chunk_sig.emit("__clear__")

    def set_audio_level(self, level: float):
        face = getattr(self, "_face", None)
        if face is not None:
            face.set_audio(level)
        if self._orb.isVisible():
            self._orb.set_audio_level(level)
        if self._float_orb and self._float_orb.isVisible():
            self._float_orb.set_audio_level(level)
        if self._vrm_avatar and self._vrm_avatar.isVisible():
            self._vrm_avatar.set_audio_level(level)

    def set_face_speaking(self, value: bool):
        face = getattr(self, "_face", None)
        if face is not None:
            face.set_speaking(value)
        if self._vrm_avatar and self._vrm_avatar.isVisible():
            if value:
                self._vrm_avatar.set_state("SPEAKING")
            else:
                self._vrm_avatar.set_state("IDLE")

    def set_orb_audio_level(self, level: float):
        if self._orb.isVisible():
            self._orb.set_audio_level(level)
        if self._float_orb and self._float_orb.isVisible():
            self._float_orb.set_audio_level(level)
        if self._vrm_avatar and self._vrm_avatar.isVisible():
            self._vrm_avatar.set_audio_level(level)

    def set_emotional_color(self, hex_color: str, strength: float = 0.5, emotion: str = ""):
        """Tiñe el/los orbes con el sentimiento dominante de Eris."""
        if self._orb.isVisible():
            self._orb.set_emotional_color(hex_color, strength, emotion)
        if self._float_orb:
            self._float_orb.set_emotional_color(hex_color, strength, emotion)
        if self._vrm_avatar and self._vrm_avatar.isVisible():
            self._vrm_avatar.set_emotional_color(hex_color, strength, emotion)

    def set_music(self, level: float):
        face = getattr(self, "_face", None)
        if face is not None:
            face.set_music(level)

    def express_emotion(self, text: str):
        face = getattr(self, "_face", None)
        if face is not None and face.isVisible():
            face.express_emotion(text)

    def show_expression(self, name: str, text: str = ""):
        face = getattr(self, "_face", None)
        if face is not None and face.isVisible():
            face.show_expression(name, text)
            return "cara"
        return "orbe"

    def visual_mode(self) -> str:
        return getattr(self, "_visual_mode", "face")

        # ── Public API Facade ───────────────────────────────────────────────────────────
class _MarshalBridge(QObject):
    """Vive en el hilo principal de Qt. Su señal es thread-safe: emit desde
    cualquier hilo entrega el callable al event loop del hilo principal."""
    invoke = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.invoke.connect(self._run)

    def _run(self, fn):
        try:
            fn()
        except Exception as e:
            print(f"[MarshalBridge] error: {e}", flush=True)


class _NullWindow:
    """Stub window para server mode: accepta todos los llamados sin error."""
    _muted = False
    on_text_command = None
    on_stop_command = None
    on_config_saved = None
    on_mute_command = None

    def set_state(self, *a, **kw): pass
    def write_log(self, *a, **kw): pass
    def _append_thought(self, *a, **kw): pass
    def show_plan(self, *a, **kw): pass
    def _ask_dialog(self, *a, **kw): return ""
    def set_audio_level(self, *a, **kw): pass
    def set_orb_audio_level(self, *a, **kw): pass
    def set_emotional_color(self, *a, **kw): pass
    def set_face_speaking(self, *a, **kw): pass
    def set_music(self, *a, **kw): pass
    def express_emotion(self, *a, **kw): pass
    def show_expression(self, *a, **kw): pass
    def visual_mode(self): return "orb"
    def show_main(self): pass
    def stream_eris_chunk(self, *a, **kw): pass
    def clear_eris_response(self): pass
    def _toggle_terminal(self): pass
    def raise_(self): pass


class ErisUI:
    """Public API for main.py integration."""

    def __init__(self, face_png: str = "", server_mode: bool = False):
        # QtWebEngineWidgets exige importarse (o setear AA_ShareOpenGLContexts)
        # ANTES de crear la primera QApplication; si no, el import lazy dentro de
        # VrmAvatar lanza ImportError. Solo se carga si existe el modelo 3D.
        # Los flags GRÁFICOS de WebEngine los define core/gpu_config.py al
        # importar main.py (en Linux: QSG_RHI_BACKEND=opengl); aquí solo se
        # garantiza el orden del import sin tocar Chromium/Qt.
        self._vrm_model = _base_dir() / "assets" / "vrm" / "Eris.vrm"
        self._vrm_ok = False
        if self._vrm_model.exists():
            try:
                from PyQt6.QtCore import Qt as _QtC
                if QApplication.instance() is None:
                    QApplication.setAttribute(_QtC.ApplicationAttribute.AA_ShareOpenGLContexts)
                import PyQt6.QtWebEngineWidgets  # noqa: F401
                self._vrm_ok = True
            except Exception:
                self._vrm_ok = False
        self._app = QApplication.instance() or QApplication(sys.argv)
        _load_saved_theme()
        self._app.setStyle("Fusion")
        self._app.setQuitOnLastWindowClosed(False)

        # Puente al hilo principal (creado aquí, en el main thread)
        self._bridge = _MarshalBridge()

        pixmap = QPixmap(400, 300)
        pixmap.fill(QColor(C.BG))
        self._splash = QSplashScreen(pixmap)
        self._splash.show()
        try:
            from core.version import ERIS_VERSION, ERIS_STAGE
            _ver = ERIS_VERSION
            _stage = ERIS_STAGE
        except Exception:
            _ver = "4.0.0"
            _stage = "Constellation Prime"
        self._splash.showMessage(f"ERIS v{_ver} — {_stage}", Qt.AlignmentFlag.AlignCenter, QColor(C.PRI))
        self._app.processEvents()

        self._float_orb = FloatingOrb()
        self._vrm_avatar = VrmAvatar() if self._vrm_ok else None
        self._last_vol = 0.0
        if server_mode:
            # Headless: use null window stub so ErisLive/Eris motor works without GUI
            self._win = _NullWindow()
            print("[ERIS-UI] Server mode: MainWindow omitted (headless)")
        else:
            try:
                self._win = MainWindow(float_orb=self._float_orb, vrm_avatar=self._vrm_avatar)
            except Exception as _mw_err:
                self._splash.close()
                from core.platform import show_messagebox
                show_messagebox(
                    "ERIS — Error de interfaz",
                    f"No se pudo crear la ventana principal.\n\n{_mw_err}\n\nRevisá drivers de video o recursos faltantes.",
                    "error",
                )
                raise
        self._float_orb.show_main_callback = self._orb_clicked
        if not server_mode:
            self._float_orb.petal_callback = self._win.handle_orb_petal
        if self._vrm_avatar:
            self._vrm_avatar.show_main_callback = self._orb_clicked
        self._app.processEvents()
        if not server_mode:
            from core.eris_autostart import start_minimized
            if start_minimized():
                # Started with Windows: stay in the tray, only the orb shows.
                self._splash.close()
            else:
                self._splash.finish(self._win)
                self._win.show()
                self._win.raise_()
                self._win.activateWindow()
            self._win._sync_small_orb()  # the small orb shows only without the window

        class _RootShim:
            def mainloop(self):
                if server_mode:
                    # Headless: process events in a polling loop
                    import time
                    while True:
                        QApplication.instance().processEvents()
                        time.sleep(0.05)
                else:
                    QApplication.instance().exec()
            def protocol(self, *a): pass
        self.root = _RootShim()
        self._ready = False

    def show_and_activate(self):
        """Bring the main window back (used when the wake word is heard)."""
        self._marshal(self._win.show_main)

    @property
    def tray_icon(self):
        return getattr(self._win, "_tray", None)

    @property
    def muted(self) -> bool:
        return self._win._muted

    @muted.setter
    def muted(self, v: bool):
        self._win._muted = v
        self._marshal(self._win.set_state, "MUTED" if v else "IDLE")

    @property
    def current_file(self) -> str:
        return ""

    @property
    def on_text_command(self):
        return self._win.on_text_command

    @on_text_command.setter
    def on_text_command(self, cb):
        self._win.on_text_command = cb

    @property
    def on_stop_command(self):
        return self._win.on_stop_command

    @on_stop_command.setter
    def on_stop_command(self, cb):
        self._win.on_stop_command = cb

    @property
    def on_config_saved(self):
        return self._win.on_config_saved

    @on_config_saved.setter
    def on_config_saved(self, cb):
        self._win.on_config_saved = cb

    @property
    def on_mute_command(self):
        return self._win.on_mute_command

    @on_mute_command.setter
    def on_mute_command(self, cb):
        self._win.on_mute_command = cb

    def _marshal(self, fn, *args, **kwargs):
        """Ejecuta fn en el hilo principal de Qt. El event loop de ERIS corre
        en un hilo separado (asyncio.run en runner thread); llamar a widgets
        Qt desde ahi causa crashes (Qt6Core fail-fast 0xc0000409 / Qt6Gui
        access violation). Uso un puente QObject con una señal (thread-safe):
        QTimer.singleShot(0, ...) desde un thread SIN event loop de Qt NUNCA
        dispara, por eso las actualizaciones de UI se perdian en silencio."""
        if threading.current_thread() is threading.main_thread():
            fn(*args, **kwargs)
        else:
            self._bridge.invoke.emit(lambda: fn(*args, **kwargs))

    def set_state(self, state: str):
        self._marshal(self._win.set_state, state)

    def inject_text(self, text: str):
        """API pública (thread-safe): inyecta texto en la GUI.

        Reusa el bridge de `_marshal` para correr el callback en el hilo de Qt,
        exactamente como si el usuario hubiera escrito en el campo de texto.
        IMPORTANTE: no toca _chat_input directamente para no borrar lo que el
        usuario esté escribiendo. Solo despacha el comando a on_text_command.
        """
        cb = self._win.on_text_command
        if cb:
            self._marshal(cb, text)

    def write_log(self, text: str):
        self._marshal(self._win.write_log, text)

    def show_thought(self, text: str):
        """Pensamiento interno de Eris (pipeline pensar→hablar): línea en
        cursiva/tenue en el transcript, no se habla."""
        self._marshal(self._win._append_thought, text)

    def show_plan(self, steps, statuses=None):
        self._marshal(self._win.show_plan, steps, statuses)

    def ask(self, question, options=None, timeout=90, multi=False,
            recommended=None, allow_custom=False, default=""):
        """Pregunta al usuario con menú interactivo: opciones en tarjetas,
        recomendada (⭐), modo single/multi y respuesta custom. Devuelve
        índice, lista de índices o texto custom. 'skip' si cancela/timeout."""
        box = {}
        done = threading.Event()

        def _show():
            try:
                box["text"] = self._win._ask_dialog(
                    question, options, multi=multi, recommended=recommended,
                    allow_custom=allow_custom, default=default)
            except Exception:
                box["text"] = "skip"
            finally:
                done.set()

        self._marshal(_show)
        if not done.wait(timeout):
            return "skip"
        return box.get("text", "skip")

    def wait_for_api_key(self):
        self._ready = True

    def start_speaking(self):
        self._marshal(self._win.set_state, "SPEAKING")

    def stop_speaking(self):
        self._marshal(self._win.set_state, "LISTENING")

    def set_audio_level(self, level: float):
        # Delegado al win (ParticleOrb actualiza atributo; FloatingOrb usa
        # runJavaScript). Se limita a ~12 Hz para no inundar el event loop
        # de Qt desde el hilo de audio.
        now = time.time()
        if now - self._last_vol > 0.08:
            self._last_vol = now
            self._marshal(self._win.set_audio_level, level)

    def set_orb_audio_level(self, level: float):
        now = time.time()
        if now - self._last_vol > 0.08:
            self._last_vol = now
            self._marshal(self._win.set_orb_audio_level, level)

    def set_orb_emotional_color(self, hex_color: str, strength: float = 0.5, emotion: str = ""):
        self._marshal(self._win.set_emotional_color, hex_color, strength, emotion)

    def set_face_speaking(self, value: bool):
        self._marshal(self._win.set_face_speaking, value)

    def set_music(self, level: float):
        self._marshal(self._win.set_music, level)

    def express_emotion(self, text: str):
        self._marshal(self._win.express_emotion, text)

    def show_expression(self, name: str, text: str = ""):
        self._marshal(self._win.show_expression, name, text)

    def visual_mode(self) -> str:
        return self._win.visual_mode()

    def _orb_clicked(self):
        """Clic en el orbe flotante: abre la interfaz completa de ERIS
        (la ventana principal). Escape (Esc) vuelve al orbe flotante."""
        self._win.show_main()

    def stream_eris_chunk(self, chunk: str):
        self._marshal(self._win.stream_eris_chunk, chunk)

    def clear_eris_response(self):
        self._marshal(self._win.clear_eris_response)

    @property
    def terminal_panel(self):
        return getattr(self._win, '_term_panel', None)


    def toggle_terminal(self):
        self._marshal(self._win._toggle_terminal)

    def log_terminal(self, msg: str, level: str = "info"):
        """Log to terminal panel from any thread."""
        tp = self.terminal_panel
        if tp is None:
            return
        def _log():
            if level == "error":
                tp.log_error(msg)
            elif level == "user":
                tp.log_user(msg)
            elif level == "speak":
                tp.log_speak(msg)
            elif level == "tool_start":
                pass  # handled by tool_dispatcher directly
            else:
                tp.log_info(msg)
        self._marshal(_log)


# ── Retrocompatibilidad: widgets ahora viven en gui/widgets/ ───────────────
# (extraídos durante el refactor Fase 3 T4). Se re-exportan para que
# `from ui import GlassWidget, ParticleOrb, ...` siga funcionando.
from gui.widgets.orb import (  # noqa: E402,F401
    _OrbBridge,
    WebGLOrb,
    Particle,
    ParticleOrb,
    _ORB_ACCENTS,
)
from gui.widgets.glass import (  # noqa: E402,F401
    GlassWidget,
    SystemWidget,
    WeatherWidget,
    TodoWidget,
    SpotifyWidget,
    NotesWidget,
)
from gui.widgets.sidebar import (  # noqa: E402,F401
    _SidebarBtn,
    _NeonField,
)
from gui.widgets.chat import (  # noqa: E402,F401
    _ChatInput,
    FileDropZone,
)
from gui.widgets.settings import (  # noqa: E402,F401
    SettingsDialog,
)
from gui.widgets.transcript import (  # noqa: E402,F401
    TranscriptArea,
)
from gui.widgets.floating import (  # noqa: E402,F401
    FloatingOrb,
)
from gui.widgets.vrm import (  # noqa: E402,F401
    _VrmBridge,
    VrmAvatar,
    VrmAnimStudio,
)
from gui.widgets.options import (  # noqa: E402,F401
    _OptionCard,
    OptionDialog,
)

