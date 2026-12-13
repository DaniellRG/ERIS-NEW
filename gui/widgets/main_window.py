# -*- coding: utf-8 -*-
"""
gui/widgets/main_window.py — MainWindow de ERIS.

Extraído de ui.py durante el refactor Fase 2.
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

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, pyqtSlot, QRect, QRectF, QUrl, QObject, QPointF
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

from core.platform import _SHELL32, _WIN32
from gui.styles import THEMES, C, _base_dir, _load_saved_theme
from gui.widgets.orb import WebGLOrb, ParticleOrb, _OrbBridge
from gui.widgets.glass import GlassWidget, SystemWidget, WeatherWidget, TodoWidget, SpotifyWidget, NotesWidget
from gui.widgets.sidebar import _SidebarBtn, _NeonField
from gui.widgets.chat import _ChatInput, FileDropZone
from gui.widgets.settings import SettingsDialog
from gui.widgets.transcript import TranscriptArea
from gui.widgets.floating import FloatingOrb
from gui.widgets.vrm import _VrmBridge, VrmAvatar, VrmAnimStudio
from gui.widgets.options import _OptionCard, OptionDialog
from core.ui_panels import TerminalOverlay, CommandDeckWidget, FloatingPermiso, apply_theme_from_ui

try:
    from face_design import FaceWidget
except ImportError:
    FaceWidget = None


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
        # Try acrylic only if frameless was enabled
        try:
            self._try_acrylic()
        except Exception:
            pass

    def _setup_window(self):
        self.setWindowTitle("ERIS-AGENT")
        self.setMinimumSize(500, 400)
        self.resize(1000, 750)
        # Center on screen
        screen = QApplication.primaryScreen().geometry()
        self.move(max(0, (screen.width() - 1000) // 2), max(0, (screen.height() - 750) // 2))
        # Dark background via palette (works with normal window)
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(C.BG))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(C.TEXT))
        palette.setColor(QPalette.ColorRole.Base, QColor(C.BG2))
        palette.setColor(QPalette.ColorRole.Text, QColor(C.TEXT))
        self.setPalette(palette)
        self.setStyleSheet(f"""
            QMainWindow {{ background-color: {C.BG}; }}
            QWidget {{ font-family: 'Segoe UI', sans-serif; }}
        """)
        icon_path = str(_base_dir() / "assets" / "ICOERIS.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        try:
            import ctypes
            _SHELL32.SetCurrentProcessExplicitAppUserModelID("ERIS.Assistant.v2")
        except Exception:
            pass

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
        central = QWidget()
        central.setStyleSheet(f"background: {C.BG};")
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # ── Splitter: main content | terminal panel (toggleable) ──
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setStyleSheet(f"""
            QSplitter::handle {{
                background: {C.BORDER};
                width: 1px;
            }}
            QSplitter::handle:hover {{
                background: {C.PRI_LIGHT};
                width: 2px;
            }}
        """)
        self._splitter.setHandleWidth(1)

        # Left side: main content
        main_widget = QWidget()
        main_widget.setStyleSheet(f"background: {C.BG};")
        layout = QVBoxLayout(main_widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Terminal panel (right side of splitter) ──
        self._term_panel = TerminalOverlay()
        self._term_panel.hide()

        # ── Command Deck panel (cola de intents, toggle Ctrl+D) ──
        self._deck_panel = CommandDeckWidget()
        self._deck_panel.hide()

        self._splitter.addWidget(main_widget)
        self._splitter.addWidget(self._term_panel)
        self._splitter.addWidget(self._deck_panel)
        self._splitter.setSizes([700, 0, 0])
        self._splitter.setStretchFactor(0, 1)
        self._splitter.setStretchFactor(1, 0)
        self._splitter.setStretchFactor(2, 0)

        root_layout.addWidget(self._splitter)

        # Top bar with settings gear
        top_bar = QWidget()
        top_bar.setStyleSheet("background: transparent;")
        top_bar.setFixedHeight(40)
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(6, 4, 16, 0)

        self._settings_btn = QPushButton("⚙")
        self._settings_btn.setToolTip("Settings (Ctrl+,)")
        self._settings_btn.setFixedSize(32, 32)
        self._settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._settings_btn.setStyleSheet(f"""
            QPushButton {{
                background: rgba(255,255,255,0.05); color: {C.TEXT_DIM};
                border: 1px solid {C.BORDER}; border-radius: 6px;
                font-size: 16px;
            }}
            QPushButton:hover {{
                background: rgba(255,255,255,0.12); color: {C.PRI};
            }}
        """)
        self._settings_btn.clicked.connect(self._open_settings)
        top_layout.addStretch()
        top_layout.addWidget(self._settings_btn)

        layout.addWidget(top_bar)

        self._orb = ParticleOrb()
        self._orb.set_state("IDLE")
        layout.addWidget(self._orb, 1)

        self._face = FaceWidget("neutral")
        layout.addWidget(self._face, 1)
        self._apply_central_visual()

        # Chat area (transcript + input)
        chat_container = QWidget()
        chat_container.setStyleSheet(f"background: rgba(10,7,3,160); border-top: 1px solid {C.BORDER};")
        chat_layout = QVBoxLayout(chat_container)
        chat_layout.setContentsMargins(20, 8, 20, 12)
        chat_layout.setSpacing(6)

        # Transcript scroll
        self._transcript = QTextEdit()
        self._transcript.setReadOnly(True)
        self._transcript.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._transcript.setFixedHeight(90)
        self._transcript.setStyleSheet(f"""
            QTextEdit {{
                background: transparent; color: {C.TEXT_DIM};
                border: none; font-size: 12px; font-family: 'Consolas', monospace;
                selection-background-color: {C.PRI}; selection-color: {C.BG};
            }}
        """)

        # Input row
        input_row = QHBoxLayout()
        input_row.setSpacing(8)

        self._img_btn = QPushButton("🖼")
        self._img_btn.setFixedSize(34, 34)
        self._img_btn.setToolTip("Subir imagen (también puedes arrastrarla aquí)")
        self._img_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._img_btn.setStyleSheet(f"""
            QPushButton {{
                background: rgba(255,255,255,0.05); color: {C.PRI};
                border: 1px solid {C.BORDER}; border-radius: 8px; font-size: 15px;
            }}
            QPushButton:hover {{ background: rgba(255,255,255,0.12); color: {C.PRI_LIGHT}; }}
        """)
        self._img_btn.clicked.connect(self._pick_image)

        self._doc_btn = QPushButton("📄")
        self._doc_btn.setFixedSize(34, 34)
        self._doc_btn.setToolTip("Subir documento (PDF, Word, Excel, PowerPoint, txt, código… también puedes arrastrarlo aquí)")
        self._doc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._doc_btn.setStyleSheet(f"""
            QPushButton {{
                background: rgba(255,255,255,0.05); color: {C.PRI};
                border: 1px solid {C.BORDER}; border-radius: 8px; font-size: 15px;
            }}
            QPushButton:hover {{ background: rgba(255,255,255,0.12); color: {C.PRI_LIGHT}; }}
        """)
        self._doc_btn.clicked.connect(self._pick_document)

        self._chat_input = _ChatInput()
        self._chat_input.setPlaceholderText("Escribele a ERIS...")
        self._chat_input.image_dropped.connect(self._send_image)
        self._chat_input.doc_dropped.connect(self._send_document)
        self._chat_input.setStyleSheet(f"""
            QLineEdit {{
                background: {C.BG3}; color: {C.TEXT};
                border: 1px solid {C.BORDER}; border-radius: 8px;
                padding: 8px 14px; font-size: 14px; font-family: 'Segoe UI', sans-serif;
            }}
            QLineEdit:focus {{ border-color: {C.PRI}; }}
        """)
        self._chat_input.returnPressed.connect(self._send_chat)
        self._chat_input.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)

        self._send_btn = QPushButton("Enviar")
        self._send_btn.setFixedSize(80, 34)
        self._send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._send_btn.setStyleSheet(f"""
            QPushButton {{
                background: {C.PRI}; color: {C.BG}; font-weight: bold;
                border: none; border-radius: 8px; font-size: 13px;
            }}
            QPushButton:hover {{ background: {C.PRI_LIGHT}; }}
            QPushButton:pressed {{ background: {C.PRI_DIM}; }}
        """)
        self._send_btn.clicked.connect(self._send_chat)

        input_row.addWidget(self._img_btn)
        input_row.addWidget(self._doc_btn)
        input_row.addWidget(self._chat_input)
        input_row.addWidget(self._send_btn)

        chat_layout.addWidget(self._transcript)
        chat_layout.addLayout(input_row)

        layout.addWidget(chat_container)

        # Minimal caption overlay (kept for backward compat, hidden by default)
        self._caption = QLabel("")
        self._caption.setStyleSheet(f"""
            QLabel {{
                color: {C.TEXT_DIM}; background: transparent;
                font-size: 14px; font-family: 'Segoe UI', sans-serif;
                padding: 0px 40px 30px 40px;
            }}
        """)
        self._caption.setAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignBottom)
        self._caption.setWordWrap(True)
        self._caption.hide()

    def _setup_shortcuts(self):
        QShortcut(QKeySequence("Ctrl+M"), self).activated.connect(self._toggle_mute)
        QShortcut(QKeySequence("Ctrl+,"), self).activated.connect(self._open_settings)
        QShortcut(QKeySequence("Ctrl+T"), self).activated.connect(self._toggle_terminal)
        QShortcut(QKeySequence("Ctrl+D"), self).activated.connect(self._toggle_deck)
        QShortcut(QKeySequence("Escape"), self).activated.connect(self._go_to_orb)
        QShortcut(QKeySequence("Ctrl+Alt+A"), self).activated.connect(self._open_anim_studio)
        QShortcut(QKeySequence("Ctrl+Q"), self).activated.connect(self._quit_app)

    def _go_to_orb(self):
        """Oculta la ventana principal, muestra orbe flotante o avatar 3D."""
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
        show_a = menu.addAction("Show")
        show_a.triggered.connect(lambda: (self.show(), self.raise_(), self.activateWindow()))
        quit_a = menu.addAction("Quit")
        quit_a.triggered.connect(self._quit_app)
        self._tray.setContextMenu(menu)
        self._tray.show()
        self._tray.activated.connect(lambda r: (self.show(), self.raise_(), self.activateWindow()) if r == QSystemTrayIcon.ActivationReason.DoubleClick else None)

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
        self._muted = not self._muted
        self.set_state("MUTED" if self._muted else "IDLE")
        if self.on_mute_command:
            self.on_mute_command(self._muted)
        self.show()
        self.raise_()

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

    def show_main(self):
        if self._float_orb:
            self._float_orb.hide_float()
        if self._vrm_avatar:
            self._vrm_avatar.hide_float()
        self.show()
        self.raise_()
        self.activateWindow()

    def _apply_state(self, state: str):
        self._orb.set_state(state)
        face = getattr(self, "_face", None)
        if face is not None and face.isVisible():
            expr = {
                "IDLE": "neutral", "LISTENING": "smiling", "THINKING": "thinking",
                "SPEAKING": "happy", "INITIATING": "neutral", "MUTED": "neutral",
                "ERROR": "crying",
            }.get(state, "neutral")
            if face.music <= 0 and face.expr != expr:
                face.set_expr(expr)
            face.set_mood(state in ("IDLE", "LISTENING", "MUTED"))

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
            self._caption.setText("")
            self._transcript.clear()
            self._eris_accum = ""
            return
        text = self._caption.text() + chunk
        if len(text) > 200:
            text = text[-200:]
        self._caption.setText(text)
        # Accumulate and show in transcript
        self._eris_accum = self._eris_accum + chunk
        self._update_eris_line(self._eris_accum)

    def _quit_app(self):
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
        if clean != text:
            clean = "\n" + clean
        current = self._caption.text()
        if len(current) + len(clean) > 300:
            current = current[-200:]
        self._caption.setText(current + clean)
        # Also show in transcript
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


