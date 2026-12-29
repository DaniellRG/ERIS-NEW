"""Eris's Settings: a window dressed like her bar (black, glass or light).

A column with the sections at the left and, at the right, cards with rows: what each thing does and
its control (``gui/widgets/form_parts.py``). Nothing is kept until «Guardar cambios», which writes
``config/api_keys.json`` and emits ``saved``; what is not on this window stays as it was in that file.
The colours are seen at once and go back when the window is cancelled. Every option here does
something: one that no code reads has no place in it.
"""
from __future__ import annotations

import html
import json
import os
import re
import threading

from PyQt6.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget

from gui.styles import C, THEME_LIST, _user_cfg_dir
from gui.widgets import bar_parts as parts
from gui.widgets.bar_parts import IconButton, SoundBars, WordButton
from gui.widgets.form_parts import (
    Choices, Entry, Group, LookCard, NavPill, P, Page, PageList, Pick, Swatch, Switch, button, label, panel, sheet,
)

_IS_WIN = os.name == "nt"
_ICON_FONT = "'Segoe Fluent Icons', 'Segoe MDL2 Assets'" if _IS_WIN else "'Segoe UI'"
dialog_sheet = sheet  # the other windows of hers ask for it here

SIZE = (930, 670)
VISUALS = (("bar", "Barra"), ("orb", "Orbe"), ("face", "Cara"), ("body", "Cuerpo"))
FLOATING = (("Orbe", "orb"), ("Cuerpo", "body"), ("Modelo 3D", "vrm"), ("Barra", "bar"))
SIZES = (("small", "Chica"), ("normal", "Normal"), ("large", "Grande"))
STYLES = (("black", "Negro"), ("glass", "Cristal"), ("light", "Claro"))
THEME_WORDS = {"gold": "Dorado", "cyan": "Celeste", "green": "Verde", "red": "Rojo", "purple": "Violeta", "white": "Blanco"}
ENGINES = (("ElevenLabs, con tu cuenta", "elevenlabs"), ("Voz clonada, en esta PC", "qwen_clone"), ("Gemini", "gemini"),
           ("Edge, sencilla y gratis", "edge"))
EDGE_VOICES = (("Elena, de Argentina", "es-AR-ElenaNeural"), ("Tomás, de Argentina", "es-AR-TomasNeural"),
               ("Elvira, de España", "es-ES-ElviraNeural"), ("Álvaro, de España", "es-ES-AlvaroNeural"),
               ("Dalia, de México", "es-MX-DaliaNeural"), ("Jorge, de México", "es-MX-JorgeNeural"))
MODELS = (("Gemini Flash", "gemini-flash-latest"), ("Gemini Flash Lite", "gemini-3.1-flash-lite"),
          ("Gemini Pro", "gemini-pro-latest"), ("Ollama, en esta PC", "ollama"))
# Her switches: what is saved, and how it is when nobody touched it.
SWITCHES = {"bar_captions": True, "wake_word_mode": True, "voice_owner_only": True, "cascade_barge_in": True, "proactive_voice_enabled": True,
            "small_talk_enabled": True, "game_mode_enabled": True, "game_reactions_enabled": False, "music_card_enabled": True, "camera_local_only": False,
            "ai_notice_enabled": True, "quick_menu_enabled": True, "clip_hotkey_enabled": True, "quiet_hotkey_enabled": True, "mic_hotkey_enabled": True, "text_hotkey_enabled": True,
            "body_mind_enabled": True, "ollama_enabled": False, "ollama_autostart": False, "owner_notes_enabled": True,
            "learning_log_enabled": True, "ai_watch_enabled": True, "start_with_windows": True, "gpu_acceleration": True,
            "sync_enabled": True}


def looks_offered() -> list:
    """The ways to see her this PC can show: her body only where it is installed."""
    from core import eris_body
    return [name for name, _ in VISUALS if name != "body" or eris_body.installed()]


class _StatusLabel(QLabel):
    """The line of the foot; drops the diamonds older messages carry."""

    def setText(self, text: str):  # noqa: N802 (Qt name)
        super().setText(str(text).replace("◆", "").strip())


class SettingsDialog(QDialog):
    saved = pyqtSignal(dict)
    asked = pyqtSignal(str)                 # something the main window does: updates, upload, restart, bond...
    _voice_test_finished = pyqtSignal(str)
    _filled = pyqtSignal(str, str)          # a text that was made in a thread: which one, and its words

    # drawing, name, what is in it
    SECTIONS = [
        ("palette", "Apariencia", "Cómo la ves y de qué color es."),
        ("bars", "Voz", "Con qué voz habla."),
        ("mic", "Oído", "Por dónde te escucha y a quién le responde."),
        ("chat", "Comportamiento", "Qué hace por su cuenta."),
        ("chip", "Cerebro", "Con qué piensa: las claves se guardan solo en esta PC."),
        ("cloud", "Servicios", "Lo que usa de afuera."),
        ("book", "Memoria", "Lo que sabe de vos y lo que aprende."),
        ("screen", "Esta PC", "Cómo arranca y cómo se mantiene al día."),
        ("pulse", "Sistema", "Cómo está, y sus herramientas."),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        from core import bar_desk
        self.setWindowTitle("Configuración de Eris")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._cfg = self._load_config()
        self._theme_before, self._look_before = C.get_theme(), bar_desk.style()
        parts.wear(self._look_before)
        self._drag_pos = None
        self._current_section = 0
        self._switches: dict = {}
        self._loaded: set = set()
        self._voice_test_finished.connect(self._on_voice_test_finished)
        self._filled.connect(self._fill)
        self._build_ui()
        self._apply_styles()
        self._fit_to_screen()
        self._switch_section(0)
        self._shown = self.values()  # as it opened: what he does not touch never undoes a change made elsewhere

    # ── the window ──────────────────────────────────────────────────────────

    def _build_ui(self):
        side = QVBoxLayout()
        side.setContentsMargins(14, 16, 6, 16)
        side.setSpacing(3)
        head = QHBoxLayout()
        head.setContentsMargins(8, 0, 0, 14)
        head.setSpacing(10)
        self._bars = SoundBars(count=7, thick=3, gap=3)
        self._bars.setFixedSize(40, 26)
        self._title_label = label("Configuración", "heading")
        head.addWidget(self._bars)
        head.addWidget(self._title_label, 1)
        side.addLayout(head)
        self._side_btns = []
        for at, (drawing, name, _) in enumerate(self.SECTIONS):
            pill = NavPill(drawing, name)
            pill.setFixedWidth(186)
            pill.clicked.connect(lambda _=False, i=at: self._switch_section(i))
            side.addWidget(pill)
            self._side_btns.append(pill)
        side.addStretch()

        top = QHBoxLayout()
        top.setContentsMargins(32, 20, 16, 12)
        names = QVBoxLayout()
        names.setSpacing(1)
        self._name_label, self._subtitle_label = label("", "title"), label("", "hint")
        names.addWidget(self._name_label)
        names.addWidget(self._subtitle_label)
        self._close_btn = IconButton("cross", "Cerrar (Esc)", None, 32, 17)
        self._close_btn.clicked.connect(self.reject)
        top.addLayout(names, 1)
        top.addWidget(self._close_btn, 0, Qt.AlignmentFlag.AlignTop)

        self._content_stack = QStackedWidget()
        self._section_widgets = [self._looks(), self._voices(), self._ears(), self._ways(), self._mind(), self._services(),
                                 self._memory(), self._this_pc(), self._system()]
        for page in self._section_widgets:
            self._content_stack.addWidget(page)

        foot = QHBoxLayout()
        foot.setContentsMargins(32, 12, 22, 18)
        foot.setSpacing(8)
        self._status_bar = _StatusLabel("")
        self._status_bar.setProperty("role", "hint")
        self._cancel_btn, self._save_btn = button("Cancelar"), button("Guardar cambios", "strong")
        self._cancel_btn.clicked.connect(self.reject)
        self._save_btn.clicked.connect(self._save)
        foot.addWidget(self._status_bar, 1)
        foot.addWidget(self._cancel_btn)
        foot.addWidget(self._save_btn)

        right = QVBoxLayout()
        right.setSpacing(0)
        right.addLayout(top)
        right.addWidget(self._content_stack, 1)
        right.addLayout(foot)
        whole = QHBoxLayout(self)
        whole.setContentsMargins(1, 1, 1, 1)
        whole.setSpacing(0)
        whole.addLayout(side)
        whole.addLayout(right, 1)

    def _apply_styles(self):
        self.setStyleSheet(sheet())
        for piece in self.findChildren(QWidget):
            piece.update()
        self.update()

    def paintEvent(self, _event):  # noqa: N802 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(parts.EDGE, 1))
        p.setBrush(panel())
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 24, 24)
        p.end()

    def _fit_to_screen(self):
        """As big as it was drawn, never bigger than the screen it opens on."""
        parent = self.parentWidget()
        screen = (parent.screen() if parent is not None else None) or self.screen() or QApplication.primaryScreen()
        area = screen.availableGeometry()
        wide, tall = min(SIZE[0], area.width() - 24), min(SIZE[1], area.height() - 24)
        self.resize(wide, tall)
        self.move(area.x() + (area.width() - wide) // 2, area.y() + (area.height() - tall) // 2)

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:  # wherever nothing takes the press, the window is moved
            self._drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):  # noqa: N802
        if self._drag_pos is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, _e):  # noqa: N802
        self._drag_pos = None

    def set_state(self, state: str) -> None:
        self._bars.set_state(state)

    def _load_config(self) -> dict:
        from core.logging_setup import API_CONFIG_PATH
        for path in (API_CONFIG_PATH, _user_cfg_dir() / "config" / "api_keys.json"):
            try:
                if path.exists():
                    return json.loads(path.read_text("utf-8"))
            except Exception:
                pass
        return {}

    def _switch_section(self, idx: int):
        self._current_section = idx
        for i, pill in enumerate(self._side_btns):
            pill.setChecked(i == idx)
        self._content_stack.setCurrentIndex(idx)
        self._name_label.setText(self.SECTIONS[idx][1])
        self._subtitle_label.setText(self.SECTIONS[idx][2])
        if self.SECTIONS[idx][1] in ("Memoria", "Sistema"):
            self._look_inside(self.SECTIONS[idx][1])

    def _switch(self, key: str) -> Switch:
        made = self._switches[key] = Switch(bool(self._cfg.get(key, SWITCHES[key])))
        return made

    # ── the sections ────────────────────────────────────────────────────────

    def _looks(self) -> Page:
        self._central_visual = Choices(gap=12)
        words, offered = dict(VISUALS), looks_offered()
        for name in offered:
            self._central_visual.add(name, LookCard(name, words[name]))
        saved = self._cfg.get("central_visual", "orb")
        self._central_visual.choose(saved if saved in offered else "orb")
        self._floating_visual = Pick(FLOATING, self._cfg.get("floating_visual", "orb"))
        self._bar_style = Choices()
        for name, says in STYLES:
            self._bar_style.add(name, self._pill(says))
        self._bar_style.choose(self._look_before)
        self._themes = Choices(gap=4)
        for name in THEME_LIST:
            self._themes.add(name, Swatch(name, THEME_WORDS.get(name, name)))
        self._themes.choose(self._theme_before)

        seen = Group("Así se ve Eris")
        seen.put(self._central_visual)
        self._floating_row = seen.row("Cuando la ventana está cerrada", "Lo que queda flotando en la pantalla.", self._floating_visual)
        dressed = Group("Colores")
        dressed.row("Aspecto", "El de la barra y el de esta ventana.", self._bar_style)
        dressed.row("Color de Eris", "El de su voz y el de lo que está encendido.", self._themes)
        from core import bar_desk
        from gui.widgets.eris_bar import PAGES
        self._bar_size = Choices()
        for name, says in SIZES:
            self._bar_size.add(name, self._pill(says))
        self._bar_size.choose(bar_desk.size())
        self._bar_pages = PageList([(name, drawing, words) for name, (drawing, words, _) in PAGES.items()],
                                   bar_desk.order(), bar_desk.hidden(), bar_desk.FIXED)
        self._bar_tried = False
        under = Group("La barra")
        under.row("Tamaño", "Cerrada y abierta.", self._bar_size)
        under.row("Subtítulos", "Lo que te escucha y lo que dice, escrito debajo cuando está cerrada.", self._switch("bar_captions"))
        pages = Group("Páginas de la barra")
        pages.row("Las que tienen botón, y en qué orden",
                  "Arrastralas o usá las flechas. Una que ocultás se sigue abriendo si la buscás o se la pedís a Eris.")
        pages.put(self._bar_pages, (0, 4, 0, 4))
        self._bar_size.chosen.connect(lambda name: self._try_on_the_bar(size=name))
        self._bar_pages.changed.connect(lambda: self._try_on_the_bar(pages=(self._bar_pages.names(), self._bar_pages.off())))
        self._central_visual.chosen.connect(self._see_her_as)
        self._bar_style.chosen.connect(self._select_look)
        self._themes.chosen.connect(self._select_theme)
        self._floating_row.setVisible(self._central_visual.value() != "bar")
        self._notices = None
        if _IS_WIN:
            from gui.widgets.bar_notices import NoticeSettings
            self._notices = NoticeSettings(self._cfg)
            return Page(seen, dressed, under, self._notices, pages)
        return Page(seen, dressed, under, pages)

    @staticmethod
    def _pill(words: str) -> WordButton:
        made = WordButton(words)
        made.setFixedSize(made.sizeHint())
        return made

    def _see_her_as(self, look: str) -> None:
        """Who picks the bar wants only the bar; who leaves it gets a floating Eris again."""
        if look == "bar":
            self._floating_visual.choose("bar")
        elif self._floating_visual.value() == "bar":
            self._floating_visual.choose("body" if look == "body" else "orb")
        self._floating_row.setVisible(look != "bar")

    def _try_on_the_bar(self, **how) -> None:
        """The bar that is on the screen shows it at once; closing without saving puts it back."""
        from gui.widgets import eris_bar
        bar = eris_bar.current()
        if bar is not None:
            self._bar_tried = bool(how)
            bar.redress(**how)

    def _select_look(self, name: str) -> None:
        parts.wear(name)
        self._apply_styles()

    def _select_theme(self, name: str) -> None:
        C.set_theme(name)
        self._themes.choose(name)
        self._apply_styles()

    def _voices(self) -> Page:
        from core.audio_config import ERIS_VOICES
        from gui.widgets.eleven_panel import ElevenPanel
        self._tts = Pick(ENGINES, self._cfg.get("tts_backend", "gemini"))
        saved = str(self._cfg.get("tts_voice") or "")
        self._voice = Pick(EDGE_VOICES, saved if "Neural" in saved else EDGE_VOICES[0][1])
        self._eris_voice = Pick([(f"{name} ({kind})", name) for name, (kind, _) in ERIS_VOICES.items()],
                                self._cfg.get("eris_voice", "Aoede"))
        self._voice_mode = Pick((("En la nube, con Gemini", "cloud"), ("En esta PC", "local")), self._cfg.get("voice_mode", "cloud"))
        self._idle = Pick([("Nunca", 0)] + [(f"{n} minutos", n) for n in (10, 20, 40, 60)],
                          self._cfg.get("voice_clone_idle_minutes", 20))
        self._voice_test_btn = button("Probar")
        self._voice_test_btn.clicked.connect(self._test_voice)

        speaks = Group()
        speaks.row("Voz", "Si no puede usarla, habla con Edge y te lo dice.", self._tts)
        self._edge_row = speaks.row("Voz de Edge", "También es la de repuesto.", self._voice)
        self._gemini_row = speaks.row("Voz de Gemini", "", self._eris_voice)
        self._idle_row = speaks.row("Soltar la voz clonada si no habla",
                                    "Libera unos 7 GB de la placa de video; vuelve sola en medio minuto.", self._idle)
        if self._cfg.get("voice_pipeline") != "cascade":
            speaks.row("Conversación por voz", "", self._voice_mode)
        self._try_row = speaks.row("Escucharla", "Dice una frase con la voz elegida, esté guardada o no.", self._voice_test_btn)
        self._eleven = ElevenPanel(self._cfg)
        self._eleven.connected.connect(lambda: self._tts.choose("elevenlabs"))
        self._eleven.said.connect(self._status_bar_says)
        self._tts.currentIndexChanged.connect(self._engine_changed)
        self._engine_changed()
        return Page(speaks, self._eleven)

    def _status_bar_says(self, text: str) -> None:
        if hasattr(self, "_status_bar"):  # the panel speaks while the window is being made
            self._status_bar.setText(text)

    def _engine_changed(self, _index: int = 0) -> None:
        engine = self._tts.value()
        self._edge_row.setVisible(engine == "edge")
        self._gemini_row.setVisible(engine == "gemini")
        self._idle_row.setVisible(engine == "qwen_clone")
        self._try_row.setVisible(engine in ("qwen_clone", "edge"))  # ElevenLabs has its own button, and Gemini only talks
        self._eleven.setVisible(engine == "elevenlabs")

    def _ears(self) -> Page:
        self._mic_cb, self._spk_cb = Pick(wide=300), Pick(wide=300)
        self._detect_btn = button("Detectar")
        self._detect_btn.clicked.connect(self._detect_audio_devices)
        devices = Group("Micrófono y parlantes")
        devices.row("Te escucha por", "", self._mic_cb)
        devices.row("Habla por", "", self._spk_cb)
        self._audio_row = devices.row("Buscarlos", "Prueba cuáles andan ahora y los deja elegidos.", self._detect_btn)
        self._populate_audio_combos()
        talks = Group("Cuándo te responde")
        self._wake_mode_cb = self._switch("wake_word_mode")
        talks.row("Solo si la nombrás", "Empezás con «Eris» y después seguís hablando normal.", self._wake_mode_cb)
        talks.row("Solo a tu voz", "Ignora la tele y a otras personas. Necesita que hayas grabado tu voz.", self._switch("voice_owner_only"))
        talks.row("Podés interrumpirla", "Si le hablás encima, se calla y te escucha.", self._switch("cascade_barge_in"))
        return Page(devices, talks)

    def _ways(self) -> Page:
        from core import eris_body
        minutes = self._cfg.get("small_talk_minutes", 20)
        self._talk_minutes = Pick([(f"{n} minutos", n) for n in (10, 20, 30, 45, 60, 120)], minutes)
        alone = Group("Por su cuenta")
        alone.row("Puede hablar sin que le preguntes", "Saludos, comentarios y cosas que nota.", self._switch("proactive_voice_enabled"))
        alone.row("Saca charla cuando hay silencio", "", self._switch("small_talk_enabled"))
        alone.row("Después de", "Sin que nadie diga nada, y con vos en la PC.", self._talk_minutes)
        alone.row("Avisa cuando otra IA termina", "Claude Code y Codex, cuando acaban un trabajo largo o te esperan.",
                  self._switch("ai_notice_enabled"))
        if eris_body.installed():
            alone.row("Su cuerpo se mueve solo", "Gestos y poses que elige ella.", self._switch("body_mind_enabled"))
        plays = Group("Juegos y música")
        plays.row("Modo juego", "Con un juego en pantalla completa, su voz clonada deja libre la placa de video.",
                  self._switch("game_mode_enabled"))
        plays.row("Comenta tus partidas", "Cada tanto manda imágenes de la pantalla a Google para ver qué pasa.",
                  self._switch("game_reactions_enabled"))
        plays.row("Tarjeta de lo que suena", "Con la barra no aparece: la música ya está en ella.", self._switch("music_card_enabled"))
        sees = Group("Cámara")
        sees.row("Tu imagen no sale de esta PC", "La mira un modelo de acá en vez de Gemini: ve menos y tarda más.", self._switch("camera_local_only"))
        keys = Group("Atajos del teclado")
        keys.row("Alt + Q", "Abre a Eris para escribirle.", self._switch("quick_menu_enabled"))
        keys.row("Ctrl + Alt + R", "Graba la pantalla (o un juego, si es lo que elegiste en la barra), y para de grabar.", self._switch("clip_hotkey_enabled"))
        keys.row("Ctrl + Alt + P", "Que no te hable si no le hablás.", self._switch("quiet_hotkey_enabled"))
        keys.row("Ctrl + Alt + S", "Silencia tu micrófono para todos, y lo activa.", self._switch("mic_hotkey_enabled"))
        keys.row("Ctrl + Alt + T", "Copia el texto de una parte de la pantalla, aunque sea una imagen o un video.", self._switch("text_hotkey_enabled"))
        keys.put(label("Los atajos cambian cuando Eris se reinicia.", "hint"), (18, 10, 18, 12))
        return Page(alone, plays, sees, keys)

    def _mind(self) -> Page:
        cfg = self._cfg
        self._model_conv = Pick(MODELS, cfg.get("model_for_conversation", "gemini-3.1-flash-lite"))
        self._api_key = Entry(cfg.get("gemini_api_key", ""), "Pegá la clave", secret=True)
        self._groq_key = Entry(cfg.get("groq_api_key", ""), "Pegá la clave", secret=True)
        self._openrouter_key = Entry(cfg.get("openrouter_api_key", ""), "Pegá la clave", secret=True)
        self._cerebras_key = Entry(cfg.get("cerebras_api_key", ""), "Pegá la clave", secret=True)
        self._ollama_url = Entry(cfg.get("ollama_base_url", "http://localhost:11434"))
        self._ollama_model = Entry(cfg.get("ollama_model", "qwen3:8b"))
        self._ollama_vision = Entry(cfg.get("ollama_vision_model", "minicpm-v"))
        main = Group("El principal")
        main.row("Conversa con", "", self._model_conv)
        main.row("Clave de Gemini", "Se crea en aistudio.google.com/apikey", self._api_key)
        spare = Group("De repuesto")
        spare.row("OpenRouter", "openrouter.ai/keys", self._openrouter_key)
        spare.row("Groq", "console.groq.com/keys", self._groq_key)
        spare.row("Cerebras", "cloud.cerebras.ai", self._cerebras_key)
        to_voice = button("Ir a Voz")
        to_voice.clicked.connect(lambda: self._switch_section(1))
        spare.row("ElevenLabs", "No piensa, habla: su clave se pone en Voz.", to_voice)
        local = Group("En esta PC, con Ollama")
        local.row("Usar Ollama", "Responde sin internet, más despacio.", self._switch("ollama_enabled"))
        if "ollama_autostart" not in cfg:
            try:
                from core.ollama_autostart import is_autostart_enabled
                cfg = {**cfg, "ollama_autostart": is_autostart_enabled()}
            except Exception:
                pass
        auto = self._switch("ollama_autostart")
        auto.setChecked(bool(cfg.get("ollama_autostart", False)))
        local.row("Abrir Ollama con Windows", "", auto)
        local.row("Modelo para conversar", "", self._ollama_model)
        local.row("Modelo para ver imágenes", "", self._ollama_vision)
        local.row("Dirección", "", self._ollama_url)
        return Page(main, spare, local)

    def _services(self) -> Page:
        cfg = self._cfg
        self._city = Entry(cfg.get("openweather_city") or "", "La de tu conexión")
        self._weather_key = Entry(cfg.get("openweather_api_key", ""), "Pegá la clave", secret=True)
        self._spotify_id = Entry(cfg.get("spotify_client_id", ""), "Client ID")
        self._spotify_secret = Entry(cfg.get("spotify_client_secret", ""), "Client Secret", secret=True)
        weather = Group("Clima")
        weather.row("Tu ciudad", "", self._city)
        weather.row("Clave de OpenWeather", "Opcional: sin ella usa wttr.in.", self._weather_key)
        music = Group("Spotify")
        music.row("Client ID", "developer.spotify.com/dashboard", self._spotify_id)
        music.row("Client Secret", "", self._spotify_secret)
        chats = Group("Chats")
        for name, key, script in (("Telegram", "telegram_bot_token", "telegram_pair.py"), ("Discord", "discord_bot_token", "discord_setup.py")):
            on = bool(cfg.get(key))
            chats.row(name, "" if on else f"Se conecta una sola vez con scripts/{script}.", label("Con su bot" if on else "Sin conectar", "value"))
        return Page(weather, music, chats)

    def _memory(self) -> Page:
        self._memories_btn, bond = button("Ver y corregir"), button("Abrir")
        self._memories_btn.clicked.connect(self._open_memories)
        bond.clicked.connect(lambda: self.asked.emit("bond"))
        you = Group("De vos")
        you.row("Lo que sabe de vos", "Verlo, corregirlo o borrarlo.", self._memories_btn)
        you.row("Eris y vos", "El tiempo que llevan juntos.", bond)
        you.row("Anotar lo que le contás", "Lee sus charlas con vos y guarda lo importante.", self._switch("owner_notes_enabled"))
        learns = Group("Lo que aprende")
        learns.row("Registro de sus respuestas", "Para saber cuáles te sirvieron. Queda en esta PC.", self._switch("learning_log_enabled"))
        learns.row("Aprender de otras IA", "De noche lee lo que hicieron Claude Code y Codex, sin claves ni datos personales. "
                   "Algunas sesiones las resume con la nube.", self._switch("ai_watch_enabled"))
        self._creations, self._world = label("Un momento…", "value", wrap=True), label("Un momento…", "value", wrap=True)
        made, world = Group("Lo que creó"), Group("Su memoria por dentro")
        for text, group in ((self._creations, made), (self._world, world)):
            text.setTextFormat(Qt.TextFormat.RichText)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            group.put(text)
        return Page(you, learns, made, world)

    def _this_pc(self) -> Page:
        self._eris_autostart = self._switch("start_with_windows")
        self._gpu_accel = self._switch("gpu_acceleration")
        self._tz = Entry(self._cfg.get("timezone", "America/Argentina/Buenos_Aires"), "America/Argentina/Buenos_Aires")
        starts = Group("Al encender")
        starts.row("Abrirse con Windows" if _IS_WIN else "Abrirse con la PC", "Queda a mano sin que la abras.", self._eris_autostart)
        starts.row("Usar la placa de video para dibujarla", "Cambia cuando Eris se reinicia.", self._gpu_accel)
        day = Group("Al día")
        day.row("Buscar actualizaciones", "Mira si hay cambios nuevos y te avisa; no instala nada sin preguntarte.", self._switch("sync_enabled"))
        day.row("Zona horaria", "", self._tz)
        return Page(starts, day)

    def _system(self) -> Page:
        try:
            from core.version import ERIS_STAGE, ERIS_VERSION
            version = f"{ERIS_VERSION}, {ERIS_STAGE}"
        except Exception:
            version = "Sin dato"
        self._feeling, self._load = label("", "value"), label("", "value")
        about = Group("Eris")
        about.row("Versión", "", label(version, "value"))
        about.row("Cómo se siente", "", self._feeling)
        about.row("Esta PC ahora", "", self._load)
        self._check_btn = button("Probar")
        self._check_btn.clicked.connect(self._check_everything)
        self._checked = label("", "value", wrap=True)
        tools = Group("Herramientas")
        tools.row("Probar todo", "El micrófono, la voz, el cerebro, internet y lo demás, de verdad. Tarda unos segundos.", self._check_btn)
        self._checked_box = tools.put(self._checked)
        self._checked_box.hide()
        for title, hint, words, name, role in (
                ("Actualizaciones", "Ver si hay una versión nueva.", "Buscar", "updates", "quiet"),
                ("Tus cambios", "Subir a GitHub lo que cambió en esta PC.", "Subir", "upload", "quiet"),
                ("Reiniciar Eris", "Se cierra y vuelve sola.", "Reiniciar", "restart", "quiet"),
                ("Apagar Eris", "Hasta que la vuelvas a abrir.", "Apagar", "quit", "danger")):
            made = button(words, role)
            made.clicked.connect(lambda _=False, n=name: self.asked.emit(n))
            tools.row(title, hint, made)
        return Page(about, tools)

    # ── what takes a moment ─────────────────────────────────────────────────

    def _aside(self, name: str, make) -> None:
        """Make a text in a thread; ``_fill`` puts it in its place."""
        def run():
            try:
                text = make()
            except Exception as exc:
                text = f"No pude verlo ({type(exc).__name__})."
            try:
                self._filled.emit(name, text)
            except RuntimeError:  # the window was closed meanwhile
                pass
        threading.Thread(target=run, name=f"eris-settings-{name}", daemon=True).start()

    def _look_inside(self, section: str) -> None:
        if section in self._loaded:
            return
        self._loaded.add(section)
        if section == "Memoria":
            self._aside("creations", creations)
            self._aside("world", world)
        else:
            self._aside("feeling", feeling)
            self._aside("load", load)

    def _fill(self, name: str, text: str) -> None:
        if name == "check":
            self._checked.setText(text)
            self._checked_box.show()
            self._check_btn.setEnabled(True)
            self._status_bar.setText("")
            return
        {"creations": self._creations, "world": self._world, "feeling": self._feeling, "load": self._load}[name].setText(text)

    def _check_everything(self) -> None:
        def look():
            from core import self_check
            return self_check.report(self_check.run())
        self._check_btn.setEnabled(False)
        self._status_bar.setText("Probando cada parte…")
        self._aside("check", look)

    def _open_memories(self):
        from gui.widgets.memories_window import MemoriesWindow
        MemoriesWindow(self).exec()

    # ── sound ───────────────────────────────────────────────────────────────

    def _on_voice_test_finished(self, message: str):
        self._status_bar.setText(message)
        self._voice_test_btn.setEnabled(True)

    def _test_voice(self):
        """Say a phrase out loud with the voice chosen in the list, saved or not."""
        backend, voice = self._tts.value(), self._voice.value()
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
                    pcm = asyncio.run(asyncio.wait_for(synthesize(text, backend=backend, voice=str(voice)), timeout=25.0))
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

    def _populate_audio_combos(self):
        from core.audio_config import audio_device_options
        for combo, kind, key in ((self._mic_cb, "input", "mic_device"), (self._spk_cb, "output", "speaker_device")):
            combo.clear()
            combo.addItem("El mejor que encuentre", "")
            for idx, words in audio_device_options(kind):
                combo.addItem(re.sub(r"^\W*\[\d+\]\s*|\s*\(\d+Hz\)$", "", words), idx)
            name, at = str(self._cfg.get(f"{key}_name") or ""), combo.findData(str(self._cfg.get(key)))
            if name and combo.itemText(at) != name:  # the numbers move when something is plugged in: the name is the one he chose
                named = combo.findText(name)
                at = named if named >= 0 else at
            combo.setCurrentIndex(max(0, at))

    def _detect_audio_devices(self):
        """Find the microphone and the speaker that work now, and leave them chosen."""
        try:
            from core.audio_config import get_device_name, resolve_mic, resolve_speaker
            self._status_bar.setText("Probando micrófonos y parlantes…")
            mic, speaker = resolve_mic(), resolve_speaker()
            self._populate_audio_combos()
            for combo, found in ((self._mic_cb, mic), (self._spk_cb, speaker)):
                combo.setCurrentIndex(max(0, combo.findData("" if found is None else str(found))))
            usual = "el de Windows"
            self._audio_row.say(f"Micrófono: {get_device_name(mic) or usual}. Parlante: {get_device_name(speaker) or usual}.")
            self._status_bar.setText("Listo: tocá «Guardar cambios» para usarlos.")
        except Exception as e:
            self._status_bar.setText("No pude probar los dispositivos.")
            print(f"[Settings] Audio detect error: {e}")

    # ── save ────────────────────────────────────────────────────────────────

    def reject(self):
        """Closed without saving: the colours that were only being looked at go back."""
        parts.wear(self._look_before)
        if C.get_theme() != self._theme_before:
            C.set_theme(self._theme_before)
        if self._bar_tried:
            self._try_on_the_bar()
        super().reject()

    def _save(self):
        if self._eleven.unseen():
            self._switch_section(1)  # a voice may have to be chosen there
            self._eleven.connect_account(then=self._save)
            return
        self._status_bar.setText("Guardando…")
        try:
            self._save_impl()
        except Exception as e:
            import traceback
            traceback.print_exc()
            self._status_bar.setText(f"No pude guardar: {e}")

    def _now_saved(self) -> dict:
        """The settings of this moment: what she changed while this was open stays changed."""
        return {**self._cfg, **self._load_config()}

    def values(self) -> dict:
        """What is on the window."""
        from core.audio_config import get_device_name

        def device(combo) -> tuple:
            try:
                number = int(combo.currentData())
            except (TypeError, ValueError):
                return None, ""
            return number, get_device_name(number)

        mic, mic_name = device(self._mic_cb)
        speaker, speaker_name = device(self._spk_cb)
        found = {key: made.isChecked() for key, made in self._switches.items()}
        if self._notices is not None:
            found.update(self._notices.values())
        if self._cfg.get("voice_pipeline") != "cascade":
            found["voice_mode"] = self._voice_mode.value()
        if self._tts.value() == "edge" or "Neural" in str(self._cfg.get("tts_voice") or ""):
            found["tts_voice"] = self._voice.value()
        found.update({
            "central_visual": self._central_visual.value() or "orb",
            "floating_visual": self._floating_visual.value() or "orb",
            "bar_style": self._bar_style.value(),
            "bar_size": self._bar_size.value(),
            "bar_pages": self._bar_pages.names(), "bar_pages_off": self._bar_pages.off(),
            "eris_theme": C.get_theme(),
            "tts_backend": self._tts.value(),
            "eris_voice": self._eris_voice.value(),
            "voice_clone_idle_minutes": self._idle.value(),
            "mic_device": mic, "mic_device_name": mic_name,
            "speaker_device": speaker, "speaker_device_name": speaker_name, "spk_device": speaker,
            "small_talk_minutes": self._talk_minutes.value(),
            "gemini_api_key": self._api_key.text(),
            "model_for_conversation": self._model_conv.value(),
            "groq_api_key": self._groq_key.text(),
            "openrouter_api_key": self._openrouter_key.text(),
            "cerebras_api_key": self._cerebras_key.text(),
            "ollama_base_url": self._ollama_url.text(),
            "ollama_model": self._ollama_model.text(),
            "ollama_vision_model": self._ollama_vision.text(),
            "openweather_city": self._city.text(),
            "openweather_api_key": self._weather_key.text(),
            "spotify_client_id": self._spotify_id.text(),
            "spotify_client_secret": self._spotify_secret.text(),
            "timezone": self._tz.text(),
            **self._eleven.values(),
        })
        return found

    def _chosen(self, now: dict) -> dict:
        """What to keep of the window, next to the settings of ``now``: she and the bar may have changed some meanwhile."""
        return {key: value for key, value in self.values().items()
                if value != self._shown.get(key) or now.get(key) == self._cfg.get(key)}

    def _save_impl(self):
        from core.logging_setup import API_CONFIG_PATH
        now = self._now_saved()
        if not now and API_CONFIG_PATH.exists() and API_CONFIG_PATH.stat().st_size > 4:
            raise OSError("no pude leer la configuración guardada; no la toqué")
        cfg = {"model_for_agents": "gemini", "model_for_search": "gemini", "os_system": "windows",
               "spotify_redirect_uri": "http://127.0.0.1:8888/callback", **now, **self._chosen(now)}
        if cfg.get("mic_device") is not None:  # on Linux many microphones open only at their own rate
            try:
                from core.audio_config import _mic_rate_for
                cfg["mic_device_rate"] = _mic_rate_for(cfg["mic_device"]) or None
            except Exception:
                pass
        API_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        API_CONFIG_PATH.write_text(json.dumps(cfg, indent=4), encoding="utf-8")
        if self._notices is not None and (cfg.get("bar_notices") or now.get("bar_notices")):
            from gui.widgets import eris_bar
            bar = eris_bar.current()
            if bar is not None:
                bar.app_notices.apply(cfg)
        try:
            from core.ollama_autostart import apply_autostart
            apply_autostart(bool(cfg.get("ollama_autostart", False)))
        except Exception as e:
            print(f"[Settings] ollama autostart apply skipped: {e}")
        try:
            from core import eris_autostart
            eris_autostart.apply(bool(cfg.get("start_with_windows", True)))
        except Exception as e:
            print(f"[Settings] ERIS autostart apply skipped: {e}")
        self._theme_before, self._look_before = C.get_theme(), parts.worn  # from now on, these are hers
        self._status_bar.setText("Guardado.")
        print(f"[Settings] Saved: {len(cfg)} keys, tts={cfg.get('tts_backend')} model={cfg.get('model_for_conversation')} "
              f"mic={cfg.get('mic_device')}")
        self.saved.emit(cfg)
        QTimer.singleShot(300, self.accept)


# ── the texts that take a moment (in a thread) ───────────────────────────────

def _rich(title: str, lines: list) -> str:
    return f"<p style='margin:0 0 10px 0'><b style='color:{P.TEXT}'>{html.escape(title)}</b><br>" + "<br>".join(lines) + "</p>"


def _plain(text) -> str:
    return html.escape(str(text or "").strip()).replace("\n", "<br>")


def creations() -> str:
    from core.auto_fabrica import estado
    from core.eris_fabrica import _load_state
    from core.procedimientos import listar_procedimientos
    items, ways, alone = _load_state().get("items", []), listar_procedimientos(), estado()
    if not items and not ways:
        return "Todavía nada. Pedile algo como «creá una librería para…» y aparece acá."
    blocks = []
    if items:
        blocks.append(_rich(f"Librerías y herramientas ({len(items)})", [
            f"{_plain(i['name'])}: {_plain(i.get('purpose') or i.get('description') or i.get('type'))}" for i in items[:40]]))
    if ways:
        blocks.append(_rich(f"Formas de hacer algo que aprendió ({len(ways)})", [
            f"{_plain(w['nombre'])}: {_plain(w['descripcion'])} ({w['pasos']} pasos, usada {w['veces_usado']} veces)" for w in ways[:20]]))
    blocks.append(_rich("Hechas sola", [f"{alone.get('totales', 0)} en total, {alone.get('creadas_hoy', 0)} hoy."]))
    return "".join(blocks)


def world() -> str:
    from core.ab_automated import ab_automated
    from core.rag_engine import rag_engine
    from core.self_improvement import get_self_improvement
    from core.session_summaries import _load_index
    from core.world_model import get_world_model
    try:
        model = json.loads(get_world_model() or "{}")
    except ValueError:
        model = {}
    talks = _load_index()
    return "".join((
        _rich("Cómo ve el mundo", [_plain((model.get("resumen_narrativo") or model.get("narrativa") or "Todavía no lo escribió.")[:300])]),
        _rich("Notas que puede recordar", [_plain(rag_engine({"action": "status"})), _plain(rag_engine({"action": "stats"}))]),
        _rich("Pruebas de sus instrucciones", [_plain(ab_automated({"action": "status"}))]),
        _rich("Lo que mejoró de sí misma", [_plain(get_self_improvement().get_improvement_report()[:1200])]),
        _rich("Charlas resumidas", [str(len(talks) if isinstance(talks, (list, dict)) else 0)])))


def feeling() -> str:
    from core.emotional_core import get_sentience
    now = get_sentience()
    return f"{str(now.get('label') or now['emotion']).capitalize()}, {now['intensity']:.0%}"


def load() -> str:
    import psutil
    memory, disk = psutil.virtual_memory(), psutil.disk_usage(os.path.abspath(os.sep))
    return (f"Procesador {psutil.cpu_percent(interval=0.3):.0f} %, memoria {memory.percent:.0f} % de {memory.total / 1024 ** 3:.0f} GB, "
            f"disco {disk.percent:.0f} %")
