# -*- coding: utf-8 -*-
"""
gui/widgets/settings.py — Diálogo de configuración de ERIS (ERIS NEXUS).

Extraído de ui.py durante el refactor T4.
Contiene:
  - SettingsDialog: matriz de configuración (API keys, voz, apariencia, general,
    fábrica, mundo, sistema) con persistencia en config/api_keys.json.

Importaciones pesadas (core.audio_config, pyttsx3, etc.) se hacen de
forma lazy dentro de los métodos que las necesitan.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QVBoxLayout,
    QWidget,
)

from gui.styles import C, THEMES, THEME_LIST, _base_dir, _user_cfg_dir
from gui.widgets.sidebar import _SidebarBtn, _NeonField

_IS_WIN = os.name == "nt"
_ICON_FONT = "'Segoe Fluent Icons', 'Segoe MDL2 Assets'" if _IS_WIN else "'Segoe UI'"


class _SettingsPalette:
    """Neutral black palette shared with the main window title bar.

    Surfaces and text are fixed; only the accent (PRI, PRI_DIM, GLOW...)
    follows the active theme, so the theme still tints focus and buttons.
    """
    BG = "#000000"
    BG2 = "#0b0b0f"
    BG3 = "#111116"
    SURFACE = "#0e0e12"
    SURFACE2 = "#16161c"
    BORDER = "#22222b"
    TEXT = "#e4e4e7"
    TEXT_DIM = "#a1a1aa"
    TEXT_BRIGHT = "#fafafa"
    PRI_LIGHT = "#f4f4f5"
    SUCCESS = "#4ade80"
    WARNING = "#fbbf24"
    ERROR = "#f87171"

    def __getattr__(self, name):
        return getattr(C, name)


P = _SettingsPalette()


class _NavButton(QPushButton):
    """Sidebar entry: icon + label, rounded highlight, accent bar when active."""

    def __init__(self, glyph: str, text: str, parent=None):
        super().__init__(text, parent)
        self._glyph = glyph
        self._active = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(38)
        self.setCheckable(True)

    def set_active(self, active: bool):
        self._active = active
        self.setChecked(active)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(8, 2, -8, -2)
        if self._active or self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#1d1d24" if self._active else "#141419"))
            p.drawRoundedRect(r, 8, 8)
        if self._active:
            p.setBrush(QColor(P.PRI))
            p.drawRoundedRect(r.left(), r.top() + 9, 3, r.height() - 18, 1.5, 1.5)
        color = QColor(P.TEXT_BRIGHT if self._active else P.TEXT_DIM)
        p.setPen(color)
        icon_font = QFont(_ICON_FONT.split(",")[0].strip("' "), 11)
        p.setFont(icon_font)
        p.drawText(r.adjusted(14, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self._glyph)
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold if self._active else QFont.Weight.Normal))
        p.drawText(r.adjusted(42, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.text())


class _Field(_NeonField):
    """Labelled input with a rounded, bordered box (replaces the neon underline)."""

    def __init__(self, label: str, placeholder: str = "", password: bool = False, default: str = ""):
        super().__init__(label, placeholder, password, default)
        lbl = self.findChild(QLabel)
        if lbl is not None:
            lbl.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 11px; font-weight: 600;")
        self.layout().setSpacing(6)
        self.entry.setStyleSheet("")  # styled by the dialog sheet (incl. focus)


class _StatusLabel(QLabel):
    """Footer status line; drops the decorative diamonds older messages carry."""

    def setText(self, text: str):
        super().setText(str(text).replace("◆", "").strip())


_CHEVRON = (_base_dir() / "assets" / "ui" / "chevron_down.svg").as_posix()


def dialog_sheet() -> str:
    """The controls of ERIS's black dialogs (Settings, what she knows about her owner)."""
    return f"""
    QDialog {{ background: transparent; }}
    QWidget {{ font-family: 'Segoe UI', sans-serif; }}
    QLabel {{ background: transparent; }}
    QScrollArea {{ background: transparent; border: none; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QScrollBar:vertical {{ width: 8px; background: transparent; margin: 4px 2px; }}
    QScrollBar::handle:vertical {{ background: #27272a; border-radius: 3px; min-height: 30px; }}
    QScrollBar::handle:vertical:hover {{ background: #3f3f46; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QComboBox {{
        background: {P.BG3}; color: {P.TEXT}; border: 1px solid #27272a;
        border-radius: 8px; padding: 6px 28px 6px 10px; font-size: 12px; min-width: 140px;
    }}
    QComboBox:hover {{ border-color: #3f3f46; }}
    QComboBox:focus {{ border-color: {P.PRI}; }}
    QComboBox::drop-down {{ border: none; width: 24px; }}
    QComboBox::down-arrow {{ image: url({_CHEVRON}); width: 12px; height: 12px; margin-right: 8px; }}
    QComboBox QAbstractItemView {{
        background: {P.BG3}; color: {P.TEXT}; border: 1px solid #27272a;
        selection-background-color: #27272a; selection-color: {P.TEXT_BRIGHT};
        outline: none; padding: 4px;
    }}
    QCheckBox {{ color: {P.TEXT}; font-size: 12px; spacing: 10px; background: transparent; }}
    QCheckBox::indicator {{
        width: 16px; height: 16px; border-radius: 4px;
        border: 1px solid #3f3f46; background: {P.BG3};
    }}
    QCheckBox::indicator:hover {{ border-color: #52525b; }}
    QCheckBox::indicator:checked {{ background: {P.PRI}; border-color: {P.PRI}; }}
    QGroupBox {{
        background: {P.SURFACE2}; border: 1px solid #1f1f27;
        border-radius: 12px; margin-top: 26px; padding: 16px 16px 14px 16px;
        font-size: 11px; color: {P.TEXT_DIM}; font-weight: 700; letter-spacing: 1px;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin; subcontrol-position: top left; left: 4px; padding: 0 0 8px 0;
    }}
    QLineEdit {{
        background: {P.BG3}; color: {P.PRI_LIGHT}; border: 1px solid #27272a;
        border-radius: 8px; padding: 7px 10px; font-size: 12px;
        selection-background-color: #3f3f46; selection-color: #ffffff;
    }}
    QLineEdit:hover {{ border-color: #3f3f46; }}
    QLineEdit:focus {{ border-color: {P.PRI}; }}
    QTextEdit, QPlainTextEdit, QListWidget {{
        background: {P.BG3}; color: {P.TEXT}; border: 1px solid #27272a; border-radius: 8px;
    }}
    QToolTip {{ background: #18181b; color: #f4f4f5; border: 1px solid #27272a; padding: 4px 8px; }}
    """


def _strip_leading_symbols(title: str) -> str:
    i = 0
    while i < len(title) and not title[i].isalnum():
        i += 1
    return title[i:]


def central_visual_combo(saved: str) -> QComboBox:
    """What the main window shows: her orb, her face, (on a PC that has it) her body, or only her sound bars."""
    from core import eris_body
    combo = QComboBox()
    combo.addItem("Orbe (partículas)", "orb")
    combo.addItem("Cara de ERIS", "face")
    if eris_body.installed():
        combo.addItem("Cuerpo de ERIS", "body")
    combo.addItem("Barra de ERIS", "bar")
    combo.setCurrentIndex(max(0, combo.findData(saved)))
    return combo


class SettingsDialog(QDialog):
    """Public API: diálogo de configuración. Emite `saved(dict)` al aceptar."""
    saved = pyqtSignal(dict)
    _voice_test_finished = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ERIS — Configuración")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self._drag_pos = None
        self._cfg = self._load_config()
        self._current_section = 0
        self._build_ui()
        self._apply_styles()
        for gb in self.findChildren(QGroupBox):
            gb.setTitle(_strip_leading_symbols(gb.title()))
        self._fit_to_screen()
        self._switch_section(0)
        self._voice_test_finished.connect(self._on_voice_test_finished)

    def _bar_everywhere(self, _index: int = 0) -> None:
        """Who picks the bar wants only the bar: the floating Eris follows (he can still change it)."""
        if self._central_visual.currentData() == "bar":
            self._floating_visual.setCurrentIndex(self._floating_visual.findData("bar"))

    def _on_voice_test_finished(self, message: str):
        self._status_bar.setText(message)
        self._voice_test_btn.setEnabled(True)

    def _test_voice(self):
        """Say a phrase out loud with the engine chosen in the list, saved or not."""
        backend = self._tts.currentText().strip().lower()
        voice = self._voice.currentData() or self._voice.currentText()
        if backend == "elevenlabs":
            self._eleven.try_voice()
            return
        if backend == "gemini":
            self._status_bar.setText("La voz de Gemini solo suena conversando: acá se prueban las otras.")
            return
        self._voice_test_btn.setEnabled(False)
        self._status_bar.setText("Preparando la voz…")

        def worker():
            from core import voice_clone_client
            text = "Hola. Esta es una prueba de mi voz."
            try:
                if backend == "qwen_clone":
                    pcm = b"".join(voice_clone_client.stream_cloned(text))
                else:
                    import asyncio
                    from core.tts_engine import synthesize
                    pcm = asyncio.run(asyncio.wait_for(synthesize(text, backend=backend, voice=str(voice)),
                                                       timeout=25.0))
                if not pcm or len(pcm) < 100:
                    raise RuntimeError("la voz elegida no generó sonido. Puede ser internet.")
                voice_clone_client.play_sample(pcm)
                result = "Así suena."
            except voice_clone_client.VoiceCloneUnavailable:
                result = "La voz clonada no está cargada: guardá los cambios y tarda unos 35 segundos."
            except Exception as exc:
                result = f"No pude probar la voz: {str(exc)[:180] or type(exc).__name__}"
            try:
                self._voice_test_finished.emit(result)
            except RuntimeError:  # Settings was closed meanwhile
                pass

        threading.Thread(target=worker, name="eris-voice-test", daemon=True).start()

    # ── UI Sections ─────────────────────────────────────────────────────────
    # (glyph, sidebar label, subtitle). Glyphs are Segoe Fluent/MDL2 codepoints.
    SECTIONS = [
        ("\uE8D7" if _IS_WIN else "*", "Claves de API", "Google Gemini · Groq · OpenRouter · Cerebras · Ollama · TMDB · OpenWeather"),
        ("\uE720" if _IS_WIN else "*", "Voz y audio", "Motor de voz · Modelo · Micrófono y parlantes · Estilo"),
        ("\uE790" if _IS_WIN else "*", "Apariencia", "Tema · Colores · Orbe · Ventana flotante"),
        ("\uE713" if _IS_WIN else "*", "General", "Idioma · Zona horaria · Rutas · Cámara · Región"),
        ("\uE7B8" if _IS_WIN else "*", "Fábrica", "Tus creaciones · Librerías · Tools · Skills · Procedimientos · Auto-fábrica"),
        ("\uE774" if _IS_WIN else "*", "Mundo", "Modelo del mundo · RAG Memoria Total · A/B prompts · Auto-mejora · Sesiones"),
        ("\uE9D9" if _IS_WIN else "*", "Sistema", "Estado · Versión · Auto-reparación · Estado emocional"),
    ]

    def _build_ui(self):
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        outer = QWidget()
        outer.setObjectName("settingsRoot")
        outer.setStyleSheet(f"""
            #settingsRoot {{
                background: {P.BG2}; border: 1px solid #1c1c24; border-radius: 12px;
            }}
            #settingsHeader, #settingsFooter {{ background: transparent; }}
            #settingsHeader {{ border-bottom: 1px solid #1c1c24; }}
            #settingsFooter {{ border-top: 1px solid #1c1c24; }}
            #settingsSide {{ background: transparent; border-right: 1px solid #1c1c24; }}
        """)
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(outer)

        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        # ── Header (also the drag handle of this frameless dialog) ──
        header = QWidget()
        header.setObjectName("settingsHeader")
        header.setFixedHeight(64)
        self._header = header
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 0, 12, 0)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self._title_label = QLabel("Configuración")
        self._title_label.setStyleSheet(
            f"color: {P.TEXT_BRIGHT}; font-size: 16px; font-weight: 700; background: transparent;")
        self._subtitle_label = QLabel("")
        self._subtitle_label.setStyleSheet(
            f"color: {P.TEXT_DIM}; font-size: 11px; background: transparent;")
        titles.addWidget(self._title_label)
        titles.addWidget(self._subtitle_label)
        hl.addLayout(titles)
        hl.addStretch()
        close_btn = QPushButton("\uE8BB" if _IS_WIN else "✕")
        close_btn.setFixedSize(36, 32)
        close_btn.setToolTip("Cerrar (Esc)")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {P.TEXT_DIM}; border: none;
            border-radius: 8px; font-family: {_ICON_FONT}; font-size: 11px; }}
            QPushButton:hover {{ background: #c42b1c; color: #ffffff; }}
        """)
        close_btn.clicked.connect(self.reject)
        hl.addWidget(close_btn)
        outer_layout.addWidget(header)

        # ── Body: Sidebar + Content ──
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        side = QWidget()
        side.setObjectName("settingsSide")
        side.setFixedWidth(184)
        self._side_layout = QVBoxLayout(side)
        self._side_layout.setContentsMargins(0, 12, 0, 12)
        self._side_layout.setSpacing(2)

        self._side_btns = []
        for i, (icon, name, desc) in enumerate(self.SECTIONS):
            btn = _NavButton(icon, name)
            btn.clicked.connect(lambda checked, idx=i: self._switch_section(idx))
            self._side_layout.addWidget(btn)
            self._side_btns.append(btn)
        self._side_layout.addStretch()
        body_layout.addWidget(side)

        self._content_stack = QWidget()
        self._content_layout = QVBoxLayout(self._content_stack)
        self._content_layout.setContentsMargins(0, 0, 0, 0)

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
        footer.setObjectName("settingsFooter")
        footer.setFixedHeight(60)
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(20, 0, 16, 0)
        fl.setSpacing(8)

        self._status_bar = _StatusLabel("")
        self._status_bar.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 11px; background: transparent;")
        fl.addWidget(self._status_bar, 1)

        self._cancel_btn = QPushButton("Cancelar")
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {P.TEXT}; border: 1px solid #27272a;
                border-radius: 8px; padding: 8px 18px; font-size: 12px; font-weight: 600;
            }}
            QPushButton:hover {{ background: #18181b; border-color: #3f3f46; }}
        """)
        self._cancel_btn.clicked.connect(self.reject)

        self._save_btn = QPushButton("Guardar cambios")
        self._save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save_btn.setDefault(True)
        self._save_btn.setStyleSheet(f"""
            QPushButton {{
                background: #f4f4f5; color: #09090b; border: none;
                border-radius: 8px; padding: 8px 20px; font-size: 12px; font-weight: 700;
            }}
            QPushButton:hover {{ background: #ffffff; }}
            QPushButton:pressed {{ background: #d4d4d8; }}
        """)
        self._save_btn.clicked.connect(self._save)

        fl.addWidget(self._cancel_btn)
        fl.addWidget(self._save_btn)
        outer_layout.addWidget(footer)

    def _fit_to_screen(self):
        """Size to 880x620 but never larger than the screen it opens on."""
        parent = self.parentWidget()
        screen = (parent.screen() if parent is not None else None) or self.screen() \
            or QApplication.primaryScreen()
        avail = screen.availableGeometry()
        w = min(880, avail.width() - 24)
        h = min(620, avail.height() - 24)
        self.setMinimumSize(min(560, w), min(420, h))
        self.resize(w, h)
        self.move(avail.x() + (avail.width() - w) // 2, avail.y() + (avail.height() - h) // 2)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._header.geometry().contains(
                self._header.parentWidget().mapFrom(self, e.position().toPoint())):
            self._drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag_pos is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag_pos)
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._drag_pos = None
        super().mouseReleaseEvent(e)

    def _apply_styles(self):
        self.setStyleSheet(dialog_sheet())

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
        self._subtitle_label.setText(self.SECTIONS[idx][2])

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
        self._api_key = _Field("API KEY", "Enter your Gemini API key...", password=True, default=self._cfg.get("gemini_api_key", ""))
        gb_layout.addWidget(self._api_key)

        hl = QHBoxLayout()
        lbl_conv = QLabel("Conversation Model:")
        lbl_conv.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 10px;")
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
        self._groq_key = _Field("GROQ API KEY", "gsk_... (https://console.groq.com/keys)", password=True, default=self._cfg.get("groq_api_key", ""))
        gb_backup_layout.addWidget(self._groq_key)
        self._openrouter_key = _Field("OPENROUTER API KEY", "sk-or-... (https://openrouter.ai/keys)", password=True, default=self._cfg.get("openrouter_api_key", ""))
        gb_backup_layout.addWidget(self._openrouter_key)
        self._cerebras_key = _Field("CEREBRAS API KEY", "API key (https://cloud.cerebras.ai)", password=True, default=self._cfg.get("cerebras_api_key", ""))
        gb_backup_layout.addWidget(self._cerebras_key)
        eleven_hint = QLabel("La clave de ElevenLabs va en «Voz y audio», junto con la voz.")
        eleven_hint.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 11px; font-weight: 400; letter-spacing: 0px;")
        gb_backup_layout.addWidget(eleven_hint)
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
        self._eris_autostart = QCheckBox("\U0001F680  Iniciar ERIS con Windows (minimizada en la bandeja)")
        self._eris_autostart.setChecked(bool(self._cfg.get("start_with_windows", True)))
        gb2_layout.addWidget(self._eris_autostart)
        self._ollama_url = _Field("BASE URL", "http://localhost:11434", default=self._cfg.get("ollama_base_url", "http://localhost:11434"))
        gb2_layout.addWidget(self._ollama_url)
        self._ollama_model = _Field("MODEL", "llama3.2", default=self._cfg.get("ollama_model", "llama3.2"))
        gb2_layout.addWidget(self._ollama_model)
        self._ollama_vision = _Field("VISION MODEL", "minicpm-v", default=self._cfg.get("ollama_vision_model", "minicpm-v"))
        gb2_layout.addWidget(self._ollama_vision)
        form.addWidget(gb2)

        # Spotify
        gb3 = QGroupBox("🎵  SPOTIFY")
        gb3_layout = QVBoxLayout(gb3)
        gb3_layout.setSpacing(6)
        self._spotify_id = _Field("CLIENT ID", "Spotify Client ID", default=self._cfg.get("spotify_client_id", ""))
        gb3_layout.addWidget(self._spotify_id)
        self._spotify_secret = _Field("CLIENT SECRET", "Spotify Client Secret", password=True, default=self._cfg.get("spotify_client_secret", ""))
        gb3_layout.addWidget(self._spotify_secret)
        form.addWidget(gb3)

        # TMDB & OpenWeather
        gb4 = QGroupBox("🌐  ADDITIONAL SERVICES")
        gb4_layout = QVBoxLayout(gb4)
        gb4_layout.setSpacing(6)
        self._tmdb_key = _Field("TMDB API KEY", "The Movie Database API key", password=True, default=self._cfg.get("tmdb_api_key", ""))
        gb4_layout.addWidget(self._tmdb_key)
        self._weather_key = _Field("OPENWEATHER API KEY", "OpenWeatherMap API key", password=True, default=self._cfg.get("openweather_api_key", ""))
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

        from gui.widgets.eleven_panel import ElevenPanel
        self._eleven = ElevenPanel(self._cfg)
        self._eleven.connected.connect(lambda: self._tts.setCurrentText("elevenlabs"))
        self._eleven.said.connect(lambda text: self._status_bar.setText(text))
        form.addWidget(self._eleven)

        gb = QGroupBox("🗣  TEXT-TO-SPEECH")
        gb_layout = QVBoxLayout(gb)
        gb_layout.setSpacing(6)

        hl = QHBoxLayout()
        lbl_eng = QLabel("Engine:")
        lbl_eng.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 10px;")
        hl.addWidget(lbl_eng)
        self._tts = QComboBox()
        self._tts.addItems(["gemini", "qwen_clone", "elevenlabs", "edge"])
        self._tts.setCurrentText(self._cfg.get("tts_backend", "gemini"))
        hl.addWidget(self._tts)
        hl.addStretch()
        gb_layout.addLayout(hl)

        hl0 = QHBoxLayout()
        lbl_vm = QLabel("Voice Mode:")
        lbl_vm.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 10px;")
        hl0.addWidget(lbl_vm)
        self._voice_mode = QComboBox()
        self._voice_mode.addItems(["cloud (Gemini Live)", "local (TTS Engine)"])
        _vm = self._cfg.get("voice_mode", "cloud")
        self._voice_mode.setCurrentIndex(0 if _vm == "cloud" else 1)
        hl0.addWidget(self._voice_mode)
        hl0.addStretch()
        gb_layout.addLayout(hl0)

        # Update voices when engine changes
        self._tts.currentTextChanged.connect(self._on_engine_changed)

        hl2 = QHBoxLayout()
        lbl_voice = QLabel("Voice Model:")
        lbl_voice.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 10px;")
        hl2.addWidget(lbl_voice)
        self._voice = QComboBox()
        self._populate_voices_for_engine(self._tts.currentText())
        hl2.addWidget(self._voice)
        hl2.addStretch()
        gb_layout.addLayout(hl2)

        # TTS test button
        self._voice_test_btn = QPushButton("▶  TEST VOICE")
        self._voice_test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._voice_test_btn.setStyleSheet(f"""
            QPushButton {{ background: {P.SUCCESS}; color: {P.BG}; border: none;
            border-radius: 4px; padding: 6px 14px; font-size: 9px; font-weight: bold; }}
            QPushButton:hover {{ background: {P.SUCCESS}; opacity: 0.8; }}
        """)
        self._voice_test_btn.clicked.connect(self._test_voice)
        gb_layout.addWidget(self._voice_test_btn)
        form.addWidget(gb)

        gb2 = QGroupBox("🎧  AUDIO DEVICES — ENTRADA Y SALIDA")
        gb2_layout = QVBoxLayout(gb2)
        gb2_layout.setSpacing(6)

        self._audio_status = QLabel("◆  Presiona 'DETECTAR' para ver y elegir tus dispositivos  ◆")
        self._audio_status.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 9px;")
        self._audio_status.setWordWrap(True)
        gb2_layout.addWidget(self._audio_status)

        hl_mic = QHBoxLayout()
        lbl_mic = QLabel("🎤  MICRÓFONO (entrada de voz):")
        lbl_mic.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 10px;")
        hl_mic.addWidget(lbl_mic)
        self._mic_cb = QComboBox()
        self._mic_cb.setStyleSheet(f"QComboBox {{ background: {P.BG3}; color: {P.PRI_LIGHT}; "
                                   f"border: 1px solid {P.BORDER}; border-radius: 4px; padding: 4px 6px; }}")
        hl_mic.addWidget(self._mic_cb, 1)
        gb2_layout.addLayout(hl_mic)

        hl_spk = QHBoxLayout()
        lbl_spk = QLabel("🔊  AUDÍFONOS/ALTAVOCES (salida):")
        lbl_spk.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 10px;")
        hl_spk.addWidget(lbl_spk)
        self._spk_cb = QComboBox()
        self._spk_cb.setStyleSheet(f"QComboBox {{ background: {P.BG3}; color: {P.PRI_LIGHT}; "
                                   f"border: 1px solid {P.BORDER}; border-radius: 4px; padding: 4px 6px; }}")
        hl_spk.addWidget(self._spk_cb, 1)
        gb2_layout.addLayout(hl_spk)

        detect_btn = QPushButton("⟳  DETECTAR DISPOSITIVOS AUTOMÁTICAMENTE")
        detect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        detect_btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {P.PRI}; border: 1px solid {P.BORDER};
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
        lbl_pv.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 10px;")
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
            ]
            for v_id, v_label in voices:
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
        theme_info.setStyleSheet(f"background: {P.BG3}; border-radius: 8px;")
        ti_layout = QHBoxLayout(theme_info)
        ti_layout.setContentsMargins(12, 8, 12, 8)
        self._current_theme_lbl = QLabel(f"Active: {C.get_theme().upper()}")
        self._current_theme_lbl.setStyleSheet(f"color: {P.PRI}; font-size: 11px; font-weight: bold; letter-spacing: 1px;")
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

        self._glass_opacity = _Field("GLASS OPACITY", "100-255", default=str(self._cfg.get("glass_opacity", 180)))
        gb2_layout.addWidget(self._glass_opacity)

        self._glow_intensity = _Field("GLOW INTENSITY", "0.0 - 1.0", default=str(self._cfg.get("glow_intensity", 0.5)))
        gb2_layout.addWidget(self._glow_intensity)

        hl_orb = QHBoxLayout()
        lbl_orb = QLabel("Orb Renderer:")
        lbl_orb.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 10px;")
        hl_orb.addWidget(lbl_orb)
        self._orb_renderer = QComboBox()
        self._orb_renderer.addItems(["WebGL (3D)", "Particles (2D)"])
        self._orb_renderer.setCurrentText("WebGL (3D)" if self._cfg.get("webgl_orb", True) else "Particles (2D)")
        hl_orb.addWidget(self._orb_renderer)
        hl_orb.addStretch()
        gb2_layout.addLayout(hl_orb)

        hl_visual = QHBoxLayout()
        lbl_visual = QLabel("Eris muestra:")
        lbl_visual.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 10px;")
        hl_visual.addWidget(lbl_visual)
        self._central_visual = central_visual_combo(self._cfg.get("central_visual", "orb"))
        hl_visual.addWidget(self._central_visual)
        hl_visual.addStretch()
        gb2_layout.addLayout(hl_visual)

        hl_float = QHBoxLayout()
        lbl_float = QLabel("Flotante:")
        lbl_float.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 10px;")
        hl_float.addWidget(lbl_float)
        self._floating_visual = QComboBox()
        for label, value in (("Orbe (partículas)", "orb"), ("Cuerpo de ERIS", "body"),
                             ("Modelo 3D (VRM)", "vrm"), ("Barra de ERIS", "bar")):
            self._floating_visual.addItem(label, value)
        self._floating_visual.setCurrentIndex(
            max(0, self._floating_visual.findData(self._cfg.get("floating_visual", "orb"))))
        hl_float.addWidget(self._floating_visual)
        self._central_visual.activated.connect(self._bar_everywhere)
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
        self._current_theme_lbl.setStyleSheet(f"color: {P.PRI}; font-size: 11px; font-weight: bold; letter-spacing: 1px;")
        self._theme_preview.setStyleSheet(f"background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {C.PRI}, stop:0.5 {C.PRI_LIGHT}, stop:1 {C.GLOW}); border-radius: 8px;")
        self._status_bar.setText(f"◆  THEME: {name.upper()} loaded  ◆")
        self._apply_styles()
        for btn in self._theme_btns.values():
            t = btn.toolTip().lower()
            th = THEMES[t]
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                        stop:0 {th['BG2']}, stop:1 {th['SURFACE']});
                    border: 2px solid {P.PRI if t == name else th['PRI']};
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
        lbl_lang.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 10px;")
        hl.addWidget(lbl_lang)
        self._lang = QComboBox()
        self._lang.addItems(["es-ES", "en-US", "pt-BR", "fr-FR", "de-DE", "it-IT", "ja-JP"])
        self._lang.setCurrentText(self._cfg.get("language", "es-ES"))
        hl.addWidget(self._lang)
        hl.addStretch()
        gb_layout.addLayout(hl)
        self._tz = _Field("TIMEZONE (IANA)", "America/Argentina/Buenos_Aires", default=self._cfg.get("timezone", "America/Argentina/Buenos_Aires"))
        gb_layout.addWidget(self._tz)
        form.addWidget(gb)

        gb_mem = QGroupBox("🧠  LO QUE SABE DE VOS")
        mem_row = QHBoxLayout(gb_mem)
        mem_says = QLabel("Lo que fue anotando de tus charlas: verlo, corregirlo o borrarlo.")
        mem_says.setWordWrap(True)
        mem_says.setStyleSheet(f"color: {P.TEXT}; font-size: 12px; font-weight: 400; letter-spacing: 0;")
        self._memories_btn = QPushButton("Ver y corregir")
        self._memories_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._memories_btn.setAutoDefault(False)
        self._memories_btn.setStyleSheet(f"background: {P.BG3}; color: {P.TEXT}; border: 1px solid #27272a; border-radius: 8px; padding: 7px 16px; font-size: 12px;")
        self._memories_btn.clicked.connect(self._open_memories)
        mem_row.addWidget(mem_says, 1)
        mem_row.addWidget(self._memories_btn)
        form.addWidget(gb_mem)

        gb2 = QGroupBox("🖥  SYSTEM PATHS")
        gb2_layout = QVBoxLayout(gb2)
        gb2_layout.setSpacing(6)
        self._chrome_profile = _Field("CHROME USER PROFILE", "Default", default=self._cfg.get("chrome_google_profile", "Default"))
        gb2_layout.addWidget(self._chrome_profile)
        self._chrome_path = _Field("CHROME EXECUTABLE PATH", "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe", default=self._cfg.get("chrome_exe_path", ""))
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

    def _open_memories(self):
        from gui.widgets.memories_window import MemoriesWindow
        MemoriesWindow(self).exec()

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
        refresh.setStyleSheet(f"background: {P.BG3}; color: {P.TEXT}; border: none; "
                              f"border-radius: 8px; padding: 6px 12px;")
        gb_layout.addWidget(refresh, 0, Qt.AlignmentFlag.AlignRight)

        self._fabrica_list = QLabel("Cargando tus creaciones…")
        self._fabrica_list.setWordWrap(True)
        self._fabrica_list.setStyleSheet(f"background: {P.BG3}; color: {P.TEXT}; "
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
            lines = [f"<b style='color:{P.PRI}'>Librerías y herramientas ({len(items)})</b>"]
            for it in items[:40]:
                icon = {"libreria": "📚", "tool": "🛠", "skill": "🎓"}.get(it.get("type"), "📦")
                lines.append(f"&nbsp;&nbsp;{icon} <b>{it['name']}</b> <span style='color:#888'>({it.get('type')})</span>"
                             f" — {it.get('purpose') or it.get('description') or it.get('created','')[:10]}")
            if procs:
                lines.append(f"<br><b style='color:{P.PRI}'>Procedimientos aprendidos ({len(procs)})</b>")
                for p in procs[:20]:
                    lines.append(f"&nbsp;&nbsp;🧠 <b>{p['nombre']}</b> — {p['descripcion']} "
                                 f"<span style='color:#888'>({p['pasos']} pasos, usado {p['veces_usado']}x)</span>")
            lines.append(f"<br><b style='color:{P.PRI}'>Auto-fábrica</b>: {af.get('totales', 0)} tool(s) creadas sola"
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
        refresh.setStyleSheet(f"background: {P.BG3}; color: {P.TEXT}; border: none; "
                              f"border-radius: 8px; padding: 6px 12px;")
        gb_layout.addWidget(refresh, 0, Qt.AlignmentFlag.AlignRight)

        self._mundo_list = QLabel("Cargando tu mundo…")
        self._mundo_list.setWordWrap(True)
        self._mundo_list.setStyleSheet(f"background: {P.BG3}; color: {P.TEXT}; "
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
            lines.append(f"<b style='color:{P.PRI}'>🧠 Modelo del mundo</b><br>"
                         f"&nbsp;&nbsp;{narrativa[:220]}")
            caps = wm.get("dominios_de_capacidad") or []
            limite = wm.get("limites") or []
            if caps:
                lines.append(f"&nbsp;&nbsp;<span style='color:#888'>Dominios: {len(caps)} · Límites: {len(limite) if isinstance(limite,list) else limite}</span>")
            lines.append(f"<br><b style='color:{P.PRI}'>🗂 RAG Memoria Total</b><br>"
                         f"&nbsp;&nbsp;{datos.get('rag','—')}<br>{datos.get('rag_stats','')}")
            lines.append(f"<br><b style='color:{P.PRI}'>🧪 A/B automático de prompts</b><br>"
                         f"&nbsp;&nbsp;{datos.get('ab','—').replace(chr(10),'<br>&nbsp;&nbsp;')}")
            lines.append(f"<br><b style='color:{P.PRI}'>🔁 Auto-mejora</b><br>"
                         f"&nbsp;&nbsp;{datos.get('auto','—').replace(chr(10),'<br>&nbsp;&nbsp;')}")
            ind = datos.get("sesiones")
            n_ses = len(ind) if isinstance(ind, (list, dict)) else 0
            lines.append(f"<br><b style='color:{P.PRI}'>💬 Sesiones guardadas</b>: {n_ses}")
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
        stats.setStyleSheet(f"background: {P.BG3}; border-radius: 8px;")
        stats_layout = QVBoxLayout(stats)
        stats_layout.setContentsMargins(16, 12, 16, 12)
        stats_layout.setSpacing(6)

        try:
            from core.version import ERIS_VERSION, ERIS_STAGE
            ver_lbl = QLabel(f"ERIS v{ERIS_VERSION}  —  {ERIS_STAGE}")
        except Exception:
            ver_lbl = QLabel(f"ERIS v4.0.0  —  Constellation Prime")
        ver_lbl.setStyleSheet(f"color: {P.PRI}; font-size: 16px; font-weight: bold; letter-spacing: 2px;")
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
        sys_lbl.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 10px; font-family: 'Consolas', monospace;")
        stats_layout.addWidget(sys_lbl)

        # Uptime
        uptime_lbl = QLabel(f"Session: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        uptime_lbl.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 9px;")
        stats_layout.addWidget(uptime_lbl)

        gb_layout.addWidget(stats)
        form.addWidget(gb)

        gb2 = QGroupBox("🛠  MAINTENANCE")
        gb2_layout = QVBoxLayout(gb2)
        gb2_layout.setSpacing(6)

        self_heal_btn = QPushButton("⚡  RUN SELF-HEAL SCAN")
        self_heal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self_heal_btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {P.TEXT}; border: 1px solid #27272a;
            border-radius: 8px; padding: 8px 16px; font-size: 11px; letter-spacing: 1px; }}
            QPushButton:hover {{ background: #18181b; border-color: #3f3f46; }}
            QPushButton:hover {{ background: rgba(245,158,11,0.1); }}
        """)
        self_heal_btn.clicked.connect(lambda: self._status_bar.setText("◆  SELF-HEAL: Scanning system...  ◆"))
        gb2_layout.addWidget(self_heal_btn)

        clear_btn = QPushButton("🗑  CLEAR TEMP CACHE")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {P.TEXT}; border: 1px solid #27272a;
            border-radius: 8px; padding: 8px 16px; font-size: 11px; letter-spacing: 1px; }}
            QPushButton:hover {{ background: #18181b; border-color: #3f3f46; }}
            QPushButton:hover {{ background: rgba(245,158,11,0.1); }}
        """)
        clear_btn.clicked.connect(lambda: self._status_bar.setText("◆  CACHE cleared  ◆"))
        gb2_layout.addWidget(clear_btn)

        reset_btn = QPushButton("⚠  FACTORY RESET")
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {P.ERROR}; border: 1px solid {P.ERROR};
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
        emo_text.setStyleSheet(f"color: {P.TEXT_DIM}; font-size: 10px; font-family: 'Consolas', monospace;")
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
        if self._eleven.unseen():
            self._switch_section(1)  # «Voz y audio»: a voice may have to be chosen there
            self._eleven.connect_account(then=self._save)
            return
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

    def _now_saved(self) -> dict:
        """The settings of this moment: what she changed while this was open stays changed."""
        return {**self._cfg, **self._load_config()}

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

        cfg = self._now_saved()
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
            "start_with_windows": self._eris_autostart.isChecked(),
            "ollama_base_url": self._ollama_url.entry.text(),
            "ollama_model": self._ollama_model.entry.text(),
            "ollama_vision_model": self._ollama_vision.entry.text(),
            "spotify_client_id": self._spotify_id.entry.text(),
            "spotify_client_secret": self._spotify_secret.entry.text(),
            "spotify_redirect_uri": self._cfg.get("spotify_redirect_uri", "http://127.0.0.1:8888/callback"),
            "tmdb_api_key": self._tmdb_key.entry.text(),
            "openweather_api_key": self._weather_key.entry.text(),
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
            "central_visual": self._central_visual.currentData() or "orb",
            "floating_visual": self._floating_visual.currentData() or "orb",
            **self._eleven.values(),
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
            try:
                from core import eris_autostart
                eris_autostart.apply(bool(cfg.get("start_with_windows", True)))
            except Exception as _e:
                print(f"[Settings] ERIS autostart apply skipped: {_e}")
            self._status_bar.setText("◆  CONFIGURATION COMMITTED  ◆")
            print(f"[Settings] COMMITTED: {len(cfg)} claves | tts={cfg.get('tts_backend')} model={cfg.get('model_for_conversation')} mic={cfg.get('mic_device')} rate={cfg.get('mic_device_rate')}")
            self.saved.emit(cfg)
            QTimer.singleShot(300, self.accept)
        except Exception as e:
            self._status_bar.setText(f"◆  ERROR: {e}  ◆")
            print(f"[Settings] Error saving: {e}")
