# -*- coding: utf-8 -*-
"""
gui/widgets/main_window.py — MainWindow de ERIS.

Contiene la ventana principal de ERIS (QMainWindow).

Importa todos los widgets desde gui/widgets/ y gui.styles.
"""
from __future__ import annotations

import json
import math
import os
import platform as _plat
import random
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import psutil

from PyQt6.QtCore import Qt, QEvent, QTimer, pyqtSignal, pyqtSlot, QRect, QRectF, QUrl, QObject, QPointF
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtGui import (
    QAction, QBrush, QColor, QConicalGradient, QDragEnterEvent, QDropEvent,
    QFont, QIcon, QImage, QKeySequence, QLinearGradient, QPainter,
    QPainterPath, QPalette, QPen, QPixmap, QPolygonF, QRadialGradient, QRegion,
    QTransform, QWheelEvent, QWindow, QCursor, QFontDatabase, QShortcut,
)
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog,
    QFormLayout, QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QPushButton, QScrollArea, QSplashScreen, QSystemTrayIcon,
    QTextEdit, QVBoxLayout, QWidget, QMenu, QTabWidget, QSlider,
    QSplitter, QSizePolicy, QRadioButton,
)

from core import focus_mode, voice_meter
from core.platform import _SHELL32, _WIN32
from gui.styles import THEMES, C, _base_dir, _load_saved_theme
from gui.widgets.orb import NoOrb, WebGLOrb, ParticleOrb, _OrbBridge
from gui.widgets.glass import GlassWidget, SystemWidget, WeatherWidget, TodoWidget, SpotifyWidget, NotesWidget
from gui.widgets.sidebar import _SidebarBtn, _NeonField
from gui.widgets.chat import _ChatInput, FileDropZone
from gui.widgets.settings import SettingsDialog
from gui.widgets.transcript import TranscriptArea
from gui.widgets.floating import FloatingOrb
from gui.widgets.vrm import _VrmBridge, VrmAvatar, VrmAnimStudio
from gui.widgets.options import _OptionCard, OptionDialog
from core.ui_panels import TerminalOverlay, CommandDeckWidget, FloatingPermiso, apply_theme_from_ui
from gui.window_geometry import (
    _clamp_window_geometry,
    _default_window_geometry,
    _patch_ui_config,
    _read_ui_config,
    _snap_target_for_rect,
)
from gui.widgets.chrome import (
    _FloatingTerminal,
    _QuickMessage,
    _SnapHint,
    _SubtitleLabel,
    _WindowTitleBar,
)

try:
    from face_design import FaceWidget
except ImportError:
    FaceWidget = None


class MainWindow(QMainWindow):
    _log_sig = pyqtSignal(str)
    _state_sig = pyqtSignal(str)
    _chunk_sig = pyqtSignal(str)
    _shutdown_sig = pyqtSignal()
    _update_sig = pyqtSignal(dict)
    _upload_sig = pyqtSignal(dict)

    def __init__(self, float_orb=None, vrm_avatar=None):
        super().__init__()
        self.on_text_command = None
        self.on_stop_command = None
        self.on_config_saved = None
        self.on_mute_command = None
        self.on_quiet_command = None
        self._muted = False
        self._float_orb = float_orb
        self._vrm_avatar = vrm_avatar
        self.make_vrm = None         # how to make her 3D model, the first time it is needed (ErisUI)
        self._settings_open = None
        self._theme_worn = C.get_theme()
        self._eris_accum = ""
        self._floating_permiso = FloatingPermiso()
        self._drag_pos = None

        self._setup_window()
        self._setup_ui()
        self._setup_tray()
        self._setup_signals()
        self._setup_shortcuts()
        try:  # the see-through window where she rings things on the screen (screen_mark)
            from gui.widgets import screen_marks
            screen_marks.install()
        except Exception as _sm_e:
            print(f"[ERIS] Screen marks: {_sm_e}")
        try:  # the little player (core/music_watch.py says what it shows)
            from gui.widgets import game_bubble, music_card
            music_card.install()
            game_bubble.install()
        except Exception as _mc_e:
            print(f"[ERIS] Music card: {_mc_e}")
        try:  # everything she knows about her owner (core/owner_facts.py)
            from gui.widgets import bond_window, games_window, memories_window
            bond_window.install()
            memories_window.install()
            games_window.install()
        except Exception as _mw_e:
            print(f"[ERIS] Memories window: {_mw_e}")
        self._was_alone = self.only_bar()
        if not self._was_alone:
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
        kept = getattr(getattr(self, "_orb", None), "_state", "IDLE")  # after a change of colours
        self._orb = NoOrb()  # the real one comes when it is her look (_apply_central_visual)
        self._orb.set_state(kept)
        layout.addWidget(self._orb, 1)

        # ERIS's face takes the orb's place when chosen in Settings. It must
        # live in the layout: a parentless widget shows as a loose window.
        self._face = FaceWidget("neutral")
        self._face.setStyleSheet("background: #000000;")
        layout.addWidget(self._face, 1)
        self._face.hide()

        # Her pixel-art body, live (another program's window: core/eris_body.py)
        from gui.widgets.body_view import BodyView
        self._body_view = BodyView()
        self._body_view.live_changed.connect(self._sync_small_orb)
        layout.addWidget(self._body_view, 1)
        self._body_view.hide()

        # Only her sound bars, for who chose Eris as a bar (gui/widgets/eris_bar.py)
        from gui.widgets.bar_parts import SoundBars
        self._sound_bars = SoundBars(count=41, thick=6, gap=7)
        layout.addWidget(self._sound_bars, 1)
        self._sound_bars.hide()
        self._apply_central_visual()  # the saved choice, also after a theme change

        # Subtitles with ERIS's latest words (fade when idle)
        self._caption = _SubtitleLabel()
        layout.addWidget(self._caption)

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
        if floating and self._vrm() is not None:
            self._vrm_avatar.show_float()
        self.hide()
        self._sync_small_orb()

    def _vrm(self):
        """Her 3D model, made the first time it is asked for: it opens a browser of its own."""
        if self._vrm_avatar is None and self.make_vrm is not None:
            self._vrm_avatar = self.make_vrm()
        return self._vrm_avatar

    def _open_anim_studio(self):
        """Abre el estudio de animación 3D (Ctrl+Alt+A)."""
        if self._vrm() is None:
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
        show_a.triggered.connect(self.show_main)
        menu.aboutToShow.connect(lambda: show_a.setText("Abrir la barra" if self.only_bar() else "Mostrar ERIS"))
        settings_a = menu.addAction("Configuración")
        settings_a.triggered.connect(self._open_settings)
        memories_a = menu.addAction("Lo que sabe de vos")
        memories_a.triggered.connect(self._open_memories)
        bond_a = menu.addAction("Eris y vos")
        bond_a.triggered.connect(self._open_bond)
        games_a = menu.addAction("Jugar con Eris")
        games_a.triggered.connect(self._open_games)
        quiet_a = menu.addAction("Tranquila (no me hables si no te hablo)")
        quiet_a.setCheckable(True)
        quiet_a.triggered.connect(lambda: self.on_quiet_command and self.on_quiet_command())
        menu.aboutToShow.connect(lambda: quiet_a.setChecked(focus_mode.hushed() is not None))
        update_a = menu.addAction("Buscar actualizaciones")
        update_a.triggered.connect(self._check_updates)
        upload_a = menu.addAction("Subir mis cambios")
        upload_a.triggered.connect(self._prepare_upload)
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
        self._update_sig.connect(self.show_update_card)
        self._upload_sig.connect(self.show_upload_card)

    # ── Code from the owner's other PC (core/code_sync.py) ────────────────
    def _check_updates(self):
        """Tray "Buscar actualizaciones": ask GitHub off the Qt thread, then show the card."""
        def work():
            from core import code_sync
            self._update_sig.emit(code_sync.check())
        threading.Thread(target=work, name="eris-code-check", daemon=True).start()

    def show_update_card(self, info: dict):
        from gui.widgets.update_card import UpdateCard
        old = getattr(self, "_update_card", None)
        if old is not None:
            old.close()
        self._update_card = UpdateCard(info, quit_app=lambda: self._quit_app(coming_back=True))
        self._update_card.place()
        self._update_card.show()

    def _prepare_upload(self):
        """Tray "Subir mis cambios": see what would go (asks GitHub), then show the card."""
        def work():
            from core import code_sync
            self._upload_sig.emit(code_sync.preview_upload())
        threading.Thread(target=work, name="eris-code-preview", daemon=True).start()

    def show_upload_card(self, preview: dict):
        from gui.widgets.update_card import UploadCard
        old = getattr(self, "_upload_card", None)
        if old is not None:
            old.close()
        self._upload_card = UploadCard(preview)
        self._upload_card.place()
        self._upload_card.show()

    def _open_bond(self):
        from gui.widgets import bond_window
        bond_window.show()

    def _open_games(self):
        from gui.widgets import games_window
        games_window.show()

    def _open_memories(self):
        from gui.widgets import memories_window
        memories_window.show()

    def _open_settings(self):
        """One window of Settings, next to whatever else is open: the bar and the talk go on meanwhile."""
        if self._settings_open is None:
            dialog = self._settings_open = SettingsDialog(self if self.isVisible() else None)
            dialog.setWindowIcon(self._tray.icon())
            dialog.saved.connect(self._on_config_saved)
            dialog.asked.connect(self.order)
            dialog.finished.connect(self._settings_closed)
            dialog.set_state(self._orb._state)
        self._settings_open.show()
        self._settings_open.raise_()
        self._settings_open.activateWindow()

    def _settings_closed(self, _result: int = 0):
        dialog, self._settings_open = self._settings_open, None
        if dialog is not None:
            dialog.deleteLater()

    def order(self, name: str) -> None:
        """What Settings and the bar ask for by its name."""
        what = {"settings": self._open_settings, "memories": self._open_memories, "bond": self._open_bond, "games": self._open_games,
                "updates": self._check_updates, "upload": self._prepare_upload, "restart": self._restart_app, "quit": self._quit_app}
        if name in what:
            what[name]()

    def _restart_app(self):
        from core import code_sync
        if code_sync.restart():
            self._quit_app(coming_back=True)

    def _apply_theme(self, theme: str):
        seen = self.isVisible()  # setting the window up again hides it
        C.set_theme(theme)
        apply_theme_from_ui(THEMES.get(theme, THEMES["gold"]))
        self._setup_window()
        self._setup_ui()
        self._apply_state(self._orb._state)
        self._theme_worn = theme
        if hasattr(self, '_term_panel') and self._term_panel:
            self._term_panel.refresh_theme()
        if seen:
            self.show()

    def _central_visual_cfg(self, key: str = "central_visual", default: str = "orb") -> str:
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
        from core import eris_body
        if mode not in ("face", "body", "bar") or (mode == "body" and not eris_body.installed()):
            mode = "orb"
        if mode == "orb" and isinstance(self._orb, NoOrb):
            self._wake_orb()
        self._orb.setVisible(mode == "orb")
        self._face.setVisible(mode == "face")
        self._body_view.setVisible(mode == "body")
        self._sound_bars.setVisible(mode == "bar")
        self._visual_mode = mode
        if mode == "face":
            self._apply_state(getattr(self._orb, "_state", "IDLE"))

    def _wake_orb(self):
        """The big orb takes the place that was kept for it."""
        kept, self._orb = self._orb, WebGLOrb()
        self._orb.setStyleSheet("background: #000000;")
        self._orb.wheel_callback = self.handle_orb_petal  # petals of the big orb
        self.centralWidget().layout().replaceWidget(kept, self._orb)
        self._orb.set_state(kept._state)
        kept.deleteLater()

    def only_bar(self) -> bool:
        """Eris is only the bar: this window never opens, and what used to open it opens the bar."""
        from core import bar_desk
        return bar_desk.alone()

    def _on_config_saved(self, cfg: dict):
        if C.get_theme() != self._theme_worn:
            self._apply_theme(C.get_theme())
        self._apply_central_visual(cfg.get("central_visual", "orb"))
        if self.on_config_saved:
            self.on_config_saved(cfg)
        alone, before = self.only_bar(), self._was_alone
        self._was_alone = alone
        if alone:
            self.hide()
        elif before:  # first the window: without it the small orb would appear for a moment
            self.show_main()
        self._sync_small_orb()
        from gui.widgets import eris_bar
        if eris_bar.current():
            eris_bar.current().redress()  # its look and its colour may be others now

    def _toggle_mute(self):
        self.toggle_mute_quiet()
        self.show_main()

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
        """One ERIS at a time: the small orb shows only while this window is
        hidden or minimized (two particle spheres would double the work), and
        her body is in this window or on the desktop, never in both."""
        orb = getattr(self, "_float_orb", None)
        if orb is None:
            return
        big_shown = self.isVisible() and not self.isMinimized()
        big_orb = getattr(self, "_orb", None)
        if big_orb is not None and hasattr(big_orb, "set_paused"):
            big_orb.set_paused(not big_shown)  # never draw an orb nobody sees
        from core import bar_desk, eris_body
        from gui.widgets import eris_bar
        as_bar = bar_desk.chosen()  # Eris is the bar on the edge of the screen: no orb, whatever this window does
        eris_bar.sync(as_bar, getattr(self, "_open_settings", None), getattr(big_orb, "_state", "IDLE"))
        on_desktop = eris_body.floating()
        in_window = big_shown and getattr(self, "_visual_mode", "") == "body" and self._body_view.live
        eris_body.float_window(on_desktop and not in_window)
        if as_bar or big_shown or (on_desktop and eris_body.online()):  # her body takes the small orb's place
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
        """Bring her to the front: her bar when she is only that, this window otherwise."""
        if self.only_bar():
            from gui.widgets import eris_bar
            self._sync_small_orb()
            bar = eris_bar.current()
            if bar is not None:
                bar.open_up()
                bar.stay(6)
            return
        # Showing the window hides the small orb (see _sync_small_orb).
        if self._vrm_avatar:
            self._vrm_avatar.hide_float()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def put_away(self):
        """Out of the way, as he asked her: the open bar closes, the window is minimized."""
        if self.only_bar():
            from gui.widgets import eris_bar
            if eris_bar.current():
                eris_bar.current().close_up()
            return
        self.showMinimized()

    def _apply_state(self, state: str):
        self._orb.set_state(state)
        if getattr(self, "_settings_open", None) is not None:
            self._settings_open.set_state(state)
        bar = getattr(self, "_title_bar", None)
        if bar is not None:
            bar.set_status(state)
        from gui.widgets import eris_bar
        eris_bar.set_state(state)
        if getattr(self, "_sound_bars", None) is not None:
            self._sound_bars.set_state(state)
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

    def _quit_app(self, _checked=False, coming_back=False):
        """Close Eris; ``coming_back`` when she starts again at once."""
        if not coming_back:  # nobody is left to say that his microphone is silenced
            from core import mic_mute
            mic_mute.release()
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
        from gui.widgets import eris_bar
        eris_bar.heard(text)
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
        voice_meter.nudge(level)  # for a voice that does not go through the cascade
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
    def put_away(self): pass
    def order(self, *a): pass
    def show_update_card(self, *a, **kw): pass
    def stream_eris_chunk(self, *a, **kw): pass
    def clear_eris_response(self): pass
    def _toggle_terminal(self): pass
    def raise_(self): pass


