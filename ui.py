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
