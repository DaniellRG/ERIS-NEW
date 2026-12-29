# -*- coding: utf-8 -*-
"""
gui/widgets/eris_ui.py — ErisUI de ERIS.

Contiene la clase pública ErisUI (API de integración con main.py).
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPixmap
from PyQt6.QtWidgets import QApplication, QSplashScreen

from gui.styles import C, _base_dir, _load_saved_theme
from gui.widgets.floating import FloatingOrb
from gui.widgets.main_window import MainWindow, _MarshalBridge, _NullWindow
from gui.widgets.vrm import VrmAvatar
from core.ui_panels import FloatingPermiso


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

        from core import bar_desk
        from gui.widgets import bar_parts
        bar_parts.wear(bar_desk.style())  # every window of hers takes its colours from there
        alone = bar_desk.alone()  # only the bar: no splash, no window, and no orb until another look is chosen
        pixmap = QPixmap(400, 300)
        pixmap.fill(QColor(C.BG))
        self._splash = QSplashScreen(pixmap)
        if not alone:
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

        self._float_orb = FloatingOrb(asleep=alone)
        self._last_vol = 0.0
        if server_mode:
            # Headless: use null window stub so ErisLive/Eris motor works without GUI
            self._win = _NullWindow()
            print("[ERIS-UI] Server mode: MainWindow omitted (headless)")
        else:
            try:
                self._win = MainWindow(float_orb=self._float_orb)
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
            if self._vrm_ok:
                self._win.make_vrm = self._make_vrm
        self._app.processEvents()
        if not server_mode:
            from core.eris_autostart import start_minimized
            if start_minimized() or self._win.only_bar():
                # Started with Windows, or Eris is only the bar: this window stays out of sight.
                self._splash.close()
                self._win.hide()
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

    def _make_vrm(self):
        avatar = VrmAvatar()
        avatar.show_main_callback = self._orb_clicked
        return avatar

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
        from core import eris_body
        eris_body.on_state(state)

    def show_update(self, info: dict):
        """Thread-safe: show the floating "update available" card (core/code_sync)."""
        self._marshal(self._win.show_update_card, info)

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

    def saying(self, text: str):
        """A line she starts on her own: the bar writes it while it is heard."""
        from gui.widgets import eris_bar
        self._marshal(eris_bar.saying, text)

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
