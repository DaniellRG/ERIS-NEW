# -*- coding: utf-8 -*-
"""
gui/widgets/main_window.py — the window nobody sees.

There is no big window: Eris is only the look her owner chose, floating (core/her_look.py).
MainWindow stays hidden and holds what is not a look: the tray, the signals from other
threads, Settings and her other windows, and which look is on the desktop (_sync_look).
Never call show() on it.
"""
from __future__ import annotations

import os
import threading

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QDialog, QFileDialog, QMainWindow, QMenu, QSystemTrayIcon, QTextEdit

from core import focus_mode, her_look, voice_meter
from core.platform import _SHELL32
from gui.styles import THEMES, C, _base_dir
from gui.widgets.settings import SettingsDialog
from gui.widgets.vrm import VrmAnimStudio
from gui.widgets.options import OptionDialog
from core.ui_panels import FloatingPermiso, apply_theme_from_ui
from gui.widgets.chrome import _FloatingTerminal, _QuickMessage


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
        self.on_look_changed = None  # another look was chosen outside Settings: her body is opened or closed
        self._muted = False
        self._state = "IDLE"
        self._away = False           # he asked her to go out of sight
        self._look = "orb"           # what is seen now (_sync_look)
        self._float_orb = float_orb
        self._float_face = None      # made the first time it is her look
        self._vrm_avatar = vrm_avatar
        self.make_vrm = None         # how to make her 3D model, the first time it is needed (ErisUI)
        self._settings_open = None
        self._menu = None
        self._theme_worn = C.get_theme()
        self._eris_accum = ""
        self._floating_permiso = FloatingPermiso()

        self._setup_window()
        self._setup_ui()
        self._setup_tray()
        self._setup_signals()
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

    def _setup_window(self):
        self.setWindowTitle("ERIS-AGENT")
        icon_path = str(_base_dir() / "assets" / "ICOERIS.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        try:
            _SHELL32.SetCurrentProcessExplicitAppUserModelID("ERIS.Assistant.v2")
        except Exception:
            pass

    def _setup_ui(self):
        """Nothing of this window is seen: only what is written in it, for the code that reads it."""
        self._transcript = QTextEdit(self)
        self._transcript.document().setMaximumBlockCount(2000)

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
        show_a = menu.addAction("Mostrar a Eris")
        show_a.triggered.connect(lambda: self.show_main() if self._away or self._look == "bar" else self.put_away())
        menu.aboutToShow.connect(lambda: show_a.setText(
            "Abrir la barra" if self._look == "bar" else "Mostrar a Eris" if self._away else "Esconder a Eris"))
        looks = menu.addMenu("Apariencia")

        def fill():
            from gui.widgets import look_menu
            looks.clear()
            look_menu.add_looks(looks, self)
        menu.aboutToShow.connect(fill)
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
            dialog = self._settings_open = SettingsDialog(None)
            dialog.setWindowIcon(self._tray.icon())
            dialog.saved.connect(self._on_config_saved)
            dialog.asked.connect(self.order)
            dialog.finished.connect(self._settings_closed)
            dialog.set_state(self._state)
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
        C.set_theme(theme)
        apply_theme_from_ui(THEMES.get(theme, THEMES["gold"]))
        self._theme_worn = theme
        for ball in (getattr(self._float_orb, "_orb", None), self._vrm_avatar):
            if hasattr(ball, "sync_theme"):
                ball.sync_theme()

    def wear_look(self, look: str) -> None:
        """Another look, chosen in a menu: kept, and seen at once."""
        try:
            her_look.wear(look)
        except OSError as exc:
            print(f"[ERIS] Look: {exc}")
            return
        if self._settings_open is not None:
            self._settings_open.wears(look)  # or saving there would bring the old one back
        self._away = False
        if self.on_look_changed:
            self.on_look_changed()
        self._sync_look()

    def _on_config_saved(self, cfg: dict):
        if C.get_theme() != self._theme_worn:
            self._apply_theme(C.get_theme())
        self._away = self._away and her_look.now() == self._look
        if self.on_config_saved:
            self.on_config_saved(cfg)
        self._sync_look()
        from gui.widgets import eris_bar
        if eris_bar.current():
            eris_bar.current().redress()  # its look and its colour may be others now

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

    def _sync_look(self) -> None:
        """One ERIS at a time: the look he chose is on the desktop, and nothing else of her."""
        from core import eris_body
        from gui.widgets import eris_bar
        look, seen = her_look.now(), not self._away
        eris_bar.sync(look == "bar", self._open_settings, self._state)
        eris_body.float_window(look == "body" and seen)
        self._look = look
        if look == "vrm" and self._vrm() is None:
            self._look = "orb"
        elif look == "face":
            self._face()
        # The small orb keeps the place of a body that is closed, or still opening.
        shown = "orb" if look == "body" and not eris_body.online() else self._look
        for name, one in (("orb", self._float_orb), ("face", self._float_face), ("vrm", self._vrm_avatar)):
            if one is None:
                continue
            if shown != name or not seen:
                one.hide_float()
            elif not one.isVisible():
                one.show_float()
                one.set_state(self._state)

    def _face(self):
        """Her face on the desktop, made the first time it is asked for."""
        if self._float_face is None:
            from gui.widgets.floating_face import FloatingFace
            self._float_face = FloatingFace()
            self._float_face.write_callback = self._wheel_chat
            self._float_face.menu_callback = self.open_menu
        return self._float_face

    def _floating_one(self):
        """The window she is seen in now, or None (the bar, her body, out of sight)."""
        for one in (self._float_face, self._float_orb, self._vrm_avatar):
            if one is not None and one.isVisible():
                return one
        return None

    def open_menu(self, at) -> None:
        """The right button on one of her floating looks."""
        from gui.widgets import look_menu
        self._menu = look_menu.build(self, self._floating_one())
        self._menu.aboutToHide.connect(self._menu.deleteLater)
        self._menu.popup(at)

    def show_main(self):
        """Bring her back to sight and in front of everything; the bar also opens."""
        self._away = False
        self._sync_look()
        if self._look == "bar":
            from gui.widgets import eris_bar
            bar = eris_bar.current()
            if bar is not None:
                bar.open_up()
                bar.stay(6)
        elif self._floating_one() is not None:
            self._floating_one().raise_()

    def put_away(self):
        """Out of the way, as he asked her: the open bar closes, any other look is hidden until she is called back."""
        if self._look == "bar":
            from gui.widgets import eris_bar
            if eris_bar.current():
                eris_bar.current().close_up()
            return
        self._away = True
        self._sync_look()

    def _apply_state(self, state: str):
        self._state = state
        if self._settings_open is not None:
            self._settings_open.set_state(state)
        from gui.widgets import eris_bar
        eris_bar.set_state(state)
        if self._floating_one() is not None:
            self._floating_one().set_state(state)


    def _wheel_files(self):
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
        one = self._floating_one()
        anchor = None
        if one is not None:
            anchor = one.seen().translated(one.pos()) if hasattr(one, "seen") else one.frameGeometry()
        self._quick_msg = _QuickMessage(self.on_text_command, parent=None, anchor=anchor)
        self._quick_msg.open()

    def _wheel_terminal(self):
        if hasattr(self, "_term_float") and self._term_float and self._term_float.isVisible():
            self._term_float.raise_(); return
        self._term_float = _FloatingTerminal(parent=None)
        self._term_float.show()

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
            self._transcript.clear()
            self._eris_accum = ""
            return
        # Accumulate and show in transcript
        self._eris_accum = self._eris_accum + chunk
        self._update_eris_line(self._eris_accum)

    def _quit_app(self, _checked=False, coming_back=False):
        """Close Eris; ``coming_back`` when she starts again at once."""
        if not coming_back:  # nobody is left to say that his microphone is silenced
            from core import mic_mute
            mic_mute.release()
        self._shutdown_sig.emit()
        QApplication.quit()

    # ── Public API ─────────────────────────────────────────────────────────
    def set_state(self, state: str):
        self._state_sig.emit(state)

    def write_log(self, text: str):
        if text == "__hide__":
            return
        if text.startswith("__"):
            return
        from gui.widgets import eris_bar
        eris_bar.heard(text)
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
        if self._float_face is not None:
            self._float_face.set_audio(level)
        self.set_orb_audio_level(level)

    def set_face_speaking(self, value: bool):
        if self._float_face is not None:
            self._float_face.set_speaking(value)
        if self._vrm_avatar and self._vrm_avatar.isVisible():
            self._vrm_avatar.set_state("SPEAKING" if value else "IDLE")

    def set_orb_audio_level(self, level: float):
        for one in (self._float_orb, self._vrm_avatar):
            if one is not None and one.isVisible():
                one.set_audio_level(level)

    def set_emotional_color(self, hex_color: str, strength: float = 0.5, emotion: str = ""):
        """Tiñe el orbe con el sentimiento dominante de Eris."""
        if self._float_orb:
            self._float_orb.set_emotional_color(hex_color, strength, emotion)
        if self._vrm_avatar and self._vrm_avatar.isVisible():
            self._vrm_avatar.set_emotional_color(hex_color, strength, emotion)

    def set_music(self, level: float):
        if self._float_face is not None:
            self._float_face.set_music(level)

    def express_emotion(self, text: str):
        if self._float_face is not None and self._float_face.isVisible():
            self._float_face.express_emotion(text)

    def show_expression(self, name: str, text: str = ""):
        if self._float_face is not None and self._float_face.isVisible():
            self._float_face.show_expression(name, text)
            return "cara"
        return "orbe"

    def visual_mode(self) -> str:
        """How she is seen now: bar, orb, face, body or vrm."""
        return self._look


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
    def raise_(self): pass


