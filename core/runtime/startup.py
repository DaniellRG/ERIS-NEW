"""How ERIS starts, moved verbatim from main.ErisLive.__init__ (T4 slice 5).

Builds the runtime state and starts the background services in the same order
as before (voice server, game mode, text brain, channels, loops...).
``ErisLive`` inherits this mixin, so ``ErisLive(ui)`` still runs this ``__init__``.
"""
import asyncio
import json
import threading
import time
from core.logging_setup import API_CONFIG_PATH
from core.runtime.deps import _api_server
from core.runtime.deps import _dashboard_web
from core.runtime.deps import _mobile_start
from core.runtime.deps import get_plugin_manager
from core.runtime.deps import start_rules_runner
from core.runtime.deps import start_runner
from core.runtime.helpers import _build_agent_router
from core.runtime.helpers import _warnings_watchdog
from core.shared_context import get_shared_context
from core.tool_dispatcher import ToolDispatcher
from ui import ErisUI


class StartupMixin:
    def _toggle_quiet(self) -> None:
        """The quiet switch (Ctrl+Alt+P, Alt+Q, tray): seen in the log and the tray, never said aloud."""
        from core import focus_mode
        text = ("Me quedo tranquila: no empiezo charla sola, pero te contesto." if focus_mode.toggle_hush()
                else "Listo, vuelvo a hablarte por mi cuenta.")
        self.ui.write_log("[TRANQUILA] " + text)
        self._tray_message(text)

    def _switched(self, key: str, on: bool) -> None:
        """A switch of hers was pressed in the bar: the ones kept in memory follow without a new session."""
        if key == "wake_word_mode":
            self._wake_mode = on

    def _tray_message(self, text: str) -> None:
        """A Windows notice from her tray icon: seen even when she is muted."""
        try:
            from core.gui_thread import run_on_gui
            tray = self.ui.tray_icon
            if tray is not None:
                run_on_gui(lambda: tray.showMessage("ERIS", text))
        except Exception as exc:
            print(f"[ERIS] Tray notice: {type(exc).__name__}: {exc}")

    def _connect_body(self) -> None:
        """Open and link her body, or close it when he went back to the orb."""
        try:
            from core import eris_body

            def touched(line, _self=self):
                _self.ui.write_log("[CUERPO] " + line)
                busy = getattr(_self, "_turn_busy", False) or getattr(_self, "_is_speaking", False)
                muted = getattr(_self.ui, "muted", False)
                print(f"[ERIS] Touch answer: {'muted' if muted else 'busy' if busy else line}")
                if not busy and not muted:
                    _self._announce(line)

            def linked(online, _self=self):
                _self.ui._marshal(_self.ui._win._sync_look)

            if not eris_body.chosen():
                eris_body.stop()
            elif eris_body.get() is None:
                eris_body.start(touched, linked)
        except Exception as exc:
            print(f"[ERIS] Body init: {exc}")

    def __init__(self, ui: ErisUI):
        self.ui             = ui
        self.session        = None
        self.is_sleeping    = False
        self.vosk_recognizer = None
        self._agent_router  = _build_agent_router()
        # Supresión de eco post-habla: _speech_ended_ts marca el instante en que
        # Eris termina de hablar; el gate mantiene la escucha cerrada durante
        # mic_speech_tail (reverb del altavoz) para que su propio eco no se
        # transcriba como si hubiera hablado el usuario (Tú: fantasmas).
        self._speech_ended_ts = 0.0
        # Activación por nombre: responde solo cuando escucha "Eris, ..."
        self._wake_mode       = True
        self._wake_gate_open  = False   # el audio fluye a Gemini solo si el gate está abierto
        self._wake_buffer     = []      # (data, is_speech) ring buffer para reenviar al activarse
        self._wake_buffer_bytes = 0
        self._wake_last_activity = time.time()  # para cierre por inactividad
        self._wake_convo_started = time.time()  # para no loguear cierres triviales
        self._online_logged = False             # para no spamear "ERIS en línea" en cada reconexión
        self._convo_ctx = []                    # últimas interacciones, sobreviven a reconexiones
        self._shared = get_shared_context()     # Fase 1.2: contexto único (GUI/CLI/subagentes)
        from core.controller import Controller
        self._controller = Controller(state=self._shared)   # Fase 3 T2: lógica de negocio fuera de la UI
        # Conectar dispatcher y LLM al controller para el loop agéntico
        try:
            from core.tool_dispatcher import ToolDispatcher
            self._controller.set_dispatcher(ToolDispatcher(self))
        except Exception as _td_err:
            print(f"[ErisLive] ToolDispatcher no disponible: {_td_err}")
        from core.events import get_event_bus
        self.bus = get_event_bus()                          # Fase 3 T3: bus de eventos para desacoplar GUI↔núcleo
        self._turn_mode = ""                     # Fase 3.1b: modo del turno (INVESTIGAR/EDITAR/AUTONOMO)
        self._turn_prefix = ""                   # prefijo interno a anteponer al texto del turno
        self._active_task = ""                   # tarea en curso (para reconexión sin olvido)
        self._last_tool_context = ""             # contexto del último tool ejecutado
        # ── Auto-continuación: Eris sigue sola en tareas largas ──
        self._auto_cont_on = False               # hay una tarea multi-paso activa
        self._auto_cont_steps = 0                # avances automáticos emitidos
        self._auto_cont_last_ts = 0.0            # último avance (cooldown anti-loop)
        self._auto_cont_turn_used_tools = False  # el turno recién cerrado usó tools
        self._session_rec_on = False             # acumulando resumen de sesión actual
        # ── Rutinas recurrentes (Eris agenda y ejecuta sola) ──
        self._routines_stop = threading.Event()
        self._routines_thread = None
        try:
            from memory.config_manager import BASE_DIR as _BD
            _wake_cfg_path = _BD / "config" / "api_keys.json"
            if _wake_cfg_path.exists():
                _wc = json.loads(_wake_cfg_path.read_text(encoding="utf-8"))
                self._wake_mode = bool(_wc.get("wake_word_mode", True))
        except Exception:
            pass
        # Voz offline (Vosk/Ollama): desactivada por defecto — causa crash de
        # asyncio/Python 3.14 que cuelga el puerto mobile (~10-12 min).
        # Para reactivar: "offline_voice": true en config/api_keys.json
        self._offline_voice_enabled = False
        self._voice_mode = "cloud"   # "cloud" (Gemini Live) | "local" (Vosk+SAPI, sin internet)
        try:
            if API_CONFIG_PATH.exists():
                _ocfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
                self._offline_voice_enabled = bool(_ocfg.get("offline_voice", False))
                self._voice_mode = str(_ocfg.get("voice_mode", "cloud")).lower()
        except Exception:
            pass
        # Iniciar carga de Vosk en segundo plano para no congelar la UI.
        # Siempre se carga (no solo con offline_voice): es el reconocedor de la
        # activación por nombre ("Eris, ...") — sin él el gate jamás se abre y
        # el micrófono parece muerto.
        threading.Thread(target=self._init_vosk, daemon=True).start()
        self.audio_in_queue = None
        # Iniciar scheduler y motor de reglas en background al arrancar ERIS
        if start_runner:
            start_runner(player=ui, speak=None)
        if start_rules_runner:
            start_rules_runner(player=ui, speak=None)
        # ── Calendar daemon: avisos persistentes 10min ──
        try:
            from actions.calendar_manager import start_calendar_daemon
            start_calendar_daemon(player=ui)
        except Exception as _cal_e:
            print(f"[ERIS] Calendar daemon start: {_cal_e}")
        # ── Training: cargar dominio de tools al contexto (P4) ──
        try:
            from actions.training_loop import mastery_summary
            _mastery = mastery_summary()
            if _mastery.get("tools_mastered"):
                get_shared_context().set_training_mastery(_mastery)
                print(f"[ERIS] Training: {_mastery['tools_mastered']}/{_mastery['tools_total']} tools dominadas (nivel {_mastery['level']})")
        except Exception as _tr_e:
            print(f"[ERIS] Training mastery load: {_tr_e}")
        # ── Telegram bot: responder mensajes del dueño en background ──
        try:
            from actions.telegram_bot import ensure_bot_started
            ensure_bot_started()
        except Exception as _tgb:
            print(f"[ERIS] Telegram bot start: {_tgb}")
        # ── Start with Windows (minimized to the tray), on unless turned off ──
        try:
            from core import eris_autostart as _eris_autostart
            from core.audio_config import get_config as _get_cfg
            _eris_autostart.apply(bool(_get_cfg().get("start_with_windows", True)))
        except Exception as _eas:
            print(f"[ERIS] Autostart: {_eas}")
        # ── Discord bot: only in servers the owner created, conversation only ──
        try:
            from core import discord_bot as _discord_bot
            if _discord_bot.get_token() and _discord_bot.owner_id() is not None:
                # While she is in a Discord call the desktop voice stays muted.
                _discord_bot.on_call_change(_discord_bot.DesktopMute(
                    lambda: bool(getattr(self.ui, "muted", False)),
                    lambda v: setattr(self.ui, "muted", v)))
                print(f"[ERIS] {_discord_bot.start()}")
        except Exception as _dsb:
            print(f"[ERIS] Discord bot start: {_dsb}")
        self.out_queue      = None
        self._loop          = None
        self._is_speaking   = False
        self._speaking_lock = threading.Lock()
        self._stop_requested = threading.Event()
        self.ui.on_text_command = self._on_text_command
        self.ui.on_stop_command = self._on_stop_pressed
        self.ui.on_config_saved = self._apply_config
        self.ui._win.on_look_changed = self._connect_body
        self._turn_done_event: asyncio.Event | None = None
        self._api_1011_tool: str | None = None   # tracks tool name when 1011 hits
        self._reconnect_event: asyncio.Event | None = None
        self._first_connect = True  # flag for auto morning brief + guardian start
        self._session_id = f"eris_{int(time.time())}"
        self._fallback_mode = False  # Ollama fallback when Gemini keeps failing
        self._first_transcript_time = 0.0
        self._last_text_trigger = ""
        self._fallback_chat_thread: threading.Thread | None = None
        self._tool_dispatcher = ToolDispatcher(self)

        # ── Connectivity monitor + offline mode ──
        self._connectivity = None
        self._offline_pipeline = None
        self._self_healer = None
        try:
            from core.connectivity import get_monitor
            self._connectivity = get_monitor(on_mode_change=self._on_mode_change)
            self._connectivity.start()
        except Exception as _ce:
            print(f"[ERIS] Connectivity monitor init: {_ce}")
        try:
            if self._offline_voice_enabled:
                from core.offline_voice import get_offline_pipeline
                self._offline_pipeline = get_offline_pipeline(
                    on_text_response=self._on_offline_response
                )
                # Voz local: leer backend del config
                try:
                    _cfg_backend = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8")).get("tts_backend", "sapi")
                    if _cfg_backend == "gemini":
                        _cfg_backend = "none"  # gemini=Live; offline pipeline no habla
                    self._offline_pipeline.set_tts_backend(_cfg_backend)
                    self._offline_pipeline.enable_ptt(True)
                except Exception as _ptt:
                    print(f"[ERIS] PTT setup: {_ptt}")
        except Exception as _oe:
            print(f"[ERIS] Offline pipeline init: {_oe}")

        # Her own voice: ElevenLabs, or the local voice server started in the background.
        try:
            from core.audio_config import get_config as _vc_cfg
            from core import voice_clone_client
            if _vc_cfg().get("tts_backend") in voice_clone_client.HER_VOICES:
                self._voice_server_start_thread = threading.Thread(
                    target=lambda: print("[ERIS] " + voice_clone_client.prepare()),
                    daemon=True, name="eris-voice-server-start")
                self._voice_server_start_thread.start()
        except Exception as _vc_e:
            print(f"[ERIS] Cloned voice init: {_vc_e}")

        # Game mode: a full-screen game unloads the cloned voice from the GPU.
        try:
            from core.game_mode import GameModeWatcher
            self._game_mode = GameModeWatcher()
            self._game_mode.start()
        except Exception as _gm_e:
            print(f"[ERIS] Game mode init: {_gm_e}")

        # She reacts while the owner plays, once they asked for it (core.game_buddy)
        try:
            from core import game_buddy
            game_buddy.start(self)
        except Exception as _gb_e:
            print(f"[ERIS] Game reactions init: {_gb_e}")

        # What she says in the games window (core.mini_games)
        try:
            from core import mini_games

            def _in_a_game(line, _self=self):
                busy = getattr(_self, "_turn_busy", False) or getattr(_self, "_is_speaking", False)
                if not busy and not getattr(_self.ui, "muted", False):
                    _self._announce(line)
            mini_games.set_speaker(_in_a_game)
        except Exception as _mg_e:
            print(f"[ERIS] Mini games init: {_mg_e}")

        # Idle voice: free the cloned voice's memory after a while without speaking.
        try:
            from core.voice_idle import VoiceIdleWatcher
            self._voice_idle = VoiceIdleWatcher()
            self._voice_idle.start()
        except Exception as _vi_e:
            print(f"[ERIS] Voice idle init: {_vi_e}")

        # What plays on the PC: her little player, her headphones and her notes.
        try:
            from core import music_watch
            from gui.widgets import music_card
            self._music_watch = music_watch.start(music_card)
        except Exception as _mw_e:
            print(f"[ERIS] Music watch init: {_mw_e}")

        # What she learns about her owner: read once each talk is over.
        try:
            from core import owner_notes
            owner_notes.start()
        except Exception as _on_e:
            print(f"[ERIS] Owner notes init: {_on_e}")

        # Code from the owner's other PC: check GitHub every few minutes and
        # offer the new commits on a floating card (core/code_sync.py).
        try:
            if hasattr(self.ui, "show_update"):
                from core import code_sync as _code_sync
                self._code_sync = _code_sync.Watcher(self.ui.show_update)
                self._code_sync.start()
        except Exception as _cs_e:
            print(f"[ERIS] Code sync init: {_cs_e}")

        # Gemini text chat with tools (for when Live mode is unavailable)
        self._gemini_text_chat = None
        try:
            from core.gemini_text_chat import GeminiTextChat
            self._gemini_text_chat = GeminiTextChat(tool_dispatcher=self._tool_dispatcher,
                                                    recall_memories=True,
                                                    learning_channel="pc_text")
            self._restore_chat_history()
        except Exception as _gtc_e:
            print(f"[ERIS] GeminiTextChat init: {_gtc_e}")

        # She waits while he uses the mouse and goes on after (core.pc_console)
        try:
            from core import pc_console
            pc_console.set_notifier(self._mouse_note)
        except Exception as _mn_e:
            print(f"[ERIS] Mouse notes init: {_mn_e}")

        # "Avisame cuando…" (core.screen_alert) tells the owner through her voice and the log
        try:
            from core import screen_alert

            def _alert_owner(text, _self=self):
                _self.ui.write_log("[AVISO] " + text)
                if not getattr(_self.ui, "muted", False):
                    _self._announce(text)
            screen_alert.set_notifier(_alert_owner)
        except Exception as _sa_e:
            print(f"[ERIS] Screen alert init: {_sa_e}")

        def _notice(tag, _self=self):
            """A notice in the log and the tray, and aloud unless muted."""
            def tell(text):
                _self.ui.write_log(f"[{tag}] {text}")
                if not getattr(_self.ui, "muted", False):
                    _self._announce(text)
                _self._tray_message(text)
            return tell

        # ElevenLabs stopped speaking for a cause that lasts: no credits, a wrong key (core.eleven_voice)
        try:
            from core import eleven_voice
            eleven_voice.set_notifier(_notice("VOZ"))
        except Exception as _ev_e:
            print(f"[ERIS] ElevenLabs notice init: {_ev_e}")

        # Claude Code or Codex finished or needs him (core.ai_notice)
        try:
            from core import ai_notice
            ai_notice.set_notifier(_notice("IA"))
            self._ai_notice = ai_notice.AiNoticeWatcher()
            self._ai_notice.start()
        except Exception as _an_e:
            print(f"[ERIS] AI notice init: {_an_e}")

        # A job GPT did in a folder with the owner's ChatGPT account (core.gpt_codex)
        try:
            from core import gpt_codex, openai_brain
            gpt_codex.set_notifier(_notice("GPT"))
            openai_brain.set_notifier(_notice("GPT"))  # no credit or a refused key in a long job
        except Exception as _gc_e:
            print(f"[ERIS] GPT notice init: {_gc_e}")

        # Pages, topics and coins he asked her to watch (core.proactive_monitor)
        try:
            from core import proactive_monitor
            proactive_monitor.set_notifier(_notice("WEB"))
            proactive_monitor.start()
        except Exception as _pm_e:
            print(f"[ERIS] Web watch init: {_pm_e}")

        # Reminders and alarms (core.reminder_engine): said out loud, in the log and in the tray
        try:
            from core import reminder_engine

            def _remind_owner(text, _self=self):
                _self.ui.write_log("[RECORDATORIO] " + text)
                if not getattr(_self.ui, "muted", False):
                    _self._announce(text)
                _self._tray_message(text)
            reminder_engine.set_notifier(_remind_owner)
            reminder_engine.start()
        except Exception as _re_e:
            print(f"[ERIS] Reminders init: {_re_e}")

        # Screen clips (core.screen_clip): only on request or Ctrl+Alt+R, never in the background
        try:
            from core import screen_clip

            def _clip_owner(text, _self=self):
                _self.ui.write_log("[CLIP] " + text)
                if not getattr(_self.ui, "muted", False):
                    _self._announce(text)
            screen_clip.set_notifier(_clip_owner)
            screen_clip.start_hotkey()
        except Exception as _sc_e:
            print(f"[ERIS] Screen clip init: {_sc_e}")

        # "Concentración" (core.focus_mode): she says when each rest begins and ends
        try:
            from core import focus_mode

            def _focus_owner(text, _self=self):
                _self.ui.write_log("[CONCENTRACIÓN] " + text)
                if not getattr(_self.ui, "muted", False):
                    _self._announce(text)
            focus_mode.set_notifier(_focus_owner)
            focus_mode.resume()
            focus_mode.start_hotkey(self._toggle_quiet)
            self.ui._win.on_quiet_command = self._toggle_quiet
            if focus_mode.hushed():
                self.ui.write_log("[TRANQUILA] Sigo sin hablar por mi cuenta (Ctrl+Alt+P para cambiarlo).")
        except Exception as _fm_e:
            print(f"[ERIS] Focus init: {_fm_e}")

        # His microphone (core.mic_mute): Ctrl+Alt+S, also inside a game
        try:
            from core import mic_mute
            mic_mute.start_hotkey(lambda: self.ui.write_log("[MICRÓFONO] " + mic_mute.toggle()))
            if (mic_mute.look() or {}).get("muted"):
                self.ui.write_log("[MICRÓFONO] El micrófono sigue silenciado: nadie te oye, Eris tampoco (Ctrl+Alt+S).")
        except Exception as _mm_e:
            print(f"[ERIS] Microphone init: {_mm_e}")

        # The camera (core.camera): why it went off by itself, and that she stopped seeing him
        try:
            from core import camera
            camera.set_notifier(lambda text: self.ui.write_log("[CÁMARA] " + text))
        except Exception as _ca_e:
            print(f"[ERIS] Camera init: {_ca_e}")

        # Images made in Google Flow (core.flow_images) are announced when they are ready
        try:
            from core import flow_images

            def _image_owner(text, _self=self):
                _self.ui.write_log("[IMAGEN] " + text)
                if not getattr(_self.ui, "muted", False):
                    _self._announce(text)
            flow_images.set_notifier(_image_owner)
            from core import flow_site
            flow_site.cleanup_stale()  # a hidden Flow window left by an exit mid-job
        except Exception as _fi_e:
            print(f"[ERIS] Flow images init: {_fi_e}")

        # Her pixel-art body (core.eris_body), when it is the floating visual he chose
        self._connect_body()

        # Alt+Q quick menu (gui.widgets.quick_menu) over whatever is in front
        try:
            from core import screen_clip
            from core import focus_mode
            from gui.widgets import quick_menu, screen_marks, text_grab

            def _hush(_self=self):
                if getattr(_self, "_cascade_voice_obj", None) is not None:
                    _self._cascade_interrupt()
                else:
                    _self.ui.write_log("SYS: Callate solo corta la voz en cascada.")
            quick_menu.configure(
                send=self._on_text_command,
                toggle_clip=screen_clip._on_hotkey,
                clip_recording=lambda: screen_clip.status()["recording"],
                toggle_mute=self.ui._win.toggle_mute_quiet,
                is_muted=lambda _self=self: bool(_self.ui.muted),
                stop_speaking=_hush,
                clear_marks=screen_marks.clear,
                show_main=self.ui._win.show_main,
                toggle_quiet=self._toggle_quiet,
                is_quiet=lambda: focus_mode.hushed() is not None,
                order=self.ui._win.order,
                switched=self._switched,
                grab_text=text_grab.start,
            )
            quick_menu.start_hotkey(self.ui._marshal)
            text_grab.start_hotkey(self.ui._marshal)
        except Exception as _qm_e:
            print(f"[ERIS] Quick menu init: {_qm_e}")

        try:
            from core.self_healing import get_healer
            self._self_healer = get_healer()
            self._self_healer.start_monitoring(interval=300)
        except Exception as _she:
            print(f"[ERIS] Self-healing init: {_she}")
        # ── Self-improvement loop (periodic background scan) ──
        self._improvement_timer = None
        try:
            from actions.self_improvement_loop import generate_suggestions, save_suggestion
            def _run_improvement_scan():
                time.sleep(300)  # diferir el 1er ciclo (pesa ~1-2 min CPU): la UI debe responder ya
                while True:
                    try:
                        suggestions = generate_suggestions()
                        for s in suggestions:
                            save_suggestion(s)
                        if suggestions:
                            print(f"[ERIS] 🔍 Auto-mejora: {len(suggestions)} sugerencia(s) generada(s)")
                    except Exception:
                        pass
                    try:
                        from actions.self_evolution import autonomous_reflect
                        ref = autonomous_reflect()
                        if ref:
                            print(f"[ERIS] ✨ Reflexion autonoma: {ref[:120]}...")
                    except Exception:
                        pass
                    try:
                        from actions.research_agent import research
                        _res = research({"action": "auto"}, None)
                        if _res:
                            print(f"[ERIS] 🧠 Investigacion autonoma: {_res.splitlines()[0][:100]}")
                    except Exception:
                        pass
                    time.sleep(3600)
            self._improvement_timer = threading.Thread(target=_run_improvement_scan, daemon=True)
            self._improvement_timer.start()
            print("[ERIS] 🔍 Auto-mejora loop iniciado (cada 1 hora)")
        except Exception as _ie:
            print(f"[ERIS] Auto-mejora loop init: {_ie}")
        # ── Evolución continua (autoconocimiento + Obsidian + anti-estancamiento) ──
        self._evolution_thread = None
        try:
            def _run_evolution_scan():
                time.sleep(600)  # diferir el 1er tick (health audit 448 tools pesa): UI libre al boot
                while True:
                    try:
                        from core.self_evolution import run_evolution_tick
                        _ev = run_evolution_tick()
                        print(f"[ERIS] 🌱 Evolución: {_ev[:110]}...")
                    except Exception:
                        pass
                    time.sleep(1800)
            self._evolution_thread = threading.Thread(target=_run_evolution_scan, daemon=True)
            self._evolution_thread.start()
            print("[ERIS] 🌱 Evolución continua iniciada (tick cada 30 min)")
        except Exception as _ee:
            print(f"[ERIS] Evolución loop init: {_ee}")
        # ── Autocuidado al arranque: se revisa a fondo SUS pilares y se
        #    autoconfigura lo roto/faltante (crea, repara, instala) ──
        try:
            def _run_startup_care():
                time.sleep(120)  # deja que la UI cargue; el care profundo pesa
                try:
                    from core.self_evolution import run_full_care_now
                    _care = run_full_care_now()
                    print(f"[ERIS] 🛟 Autocuidado de arranque: {_care[:220]}")
                    try:
                        self.ui.write_log("[ERIS autocuidado] " + _care[:220])
                    except Exception:
                        pass
                except Exception:
                    pass
            threading.Thread(target=_run_startup_care, daemon=True).start()
        except Exception:
            pass
        # ── Mantenimiento proactivo: backups, limpieza de logs y reportes ──
        try:
            from core.maintenance_scheduler import start_maintenance_scheduler
            _mt = start_maintenance_scheduler(interval=60)
            if _mt:
                print("[ERIS] 🧰 Mantenimiento proactivo iniciado (backups/limpieza/reportes)")
        except Exception as _me:
            print(f"[ERIS] Mantenimiento init: {_me}")
        # ── Auto-salud proactiva: vigila config/disco/RAM/logs de ERIS y avisa ──
        try:
            from core.self_health import run_self_health_loop

            def _self_health_alert(prob: dict):
                try:
                    _txt = f"{prob['area']}: {prob['msg']}"
                    self.ui.write_log(f"[AUTO-SALUD] 🚨 {prob['level'].upper()} — {_txt}")
                    if prob["level"] == "error" and prob["area"] == "config":
                        print(f"[ERIS] 🩺 Config rota: {prob['msg']}")
                    else:
                        print(f"[ERIS] 🩺 {_txt[:120]}")
                        try:
                            from core import focus_mode
                            if not focus_mode.quiet():
                                self._announce(f"Alerta: {_txt[:180]}")
                        except Exception:
                            pass
                except Exception:
                    pass

            self._self_health_thread = threading.Thread(
                target=run_self_health_loop, args=(_self_health_alert,),
                daemon=True, name="eris-self-health",
            )
            self._self_health_thread.start()
            print("[ERIS] 🩺 Auto-salud proactiva iniciada (chequeo cada 5 min)")
        except Exception as _she:
            print(f"[ERIS] Auto-salud init: {_she}")
        # ── Rutinas recurrentes: Eris agenda tareas propias y las ejecuta sola,
        #    inyectando el comando en su sesión al vencer (frecuencia: 30s). ──
        try:
            self._routines_stop.clear()
            self._routines_thread = threading.Thread(
                target=self._routines_loop, daemon=True,
                name="eris-routines",
            )
            self._routines_thread.start()
            print("[ERIS] 🔁 Rutinas recurrentes activas (check cada 30s)")
        except Exception as _re:
            print(f"[ERIS] Rutinas init: {_re}")
        # ── Tareas desatendidas: retomar la cola que dejó el usuario
        #    (un reinicio no pierde el trabajo pendiente). ──
        try:
            from core.unattended_runner import start_if_pending
            if start_if_pending():
                print("[ERIS] Tareas desatendidas: retomando la cola pendiente")
        except Exception as _ue:
            print(f"[ERIS] Tareas desatendidas init: {_ue}")
        # ── Tripulación de sub-agentes: Eris administra 26 sub-agentes
        #    especializados. El daemon registra la tripulación al arrancar y
        #    despacha tareas en cola no atendidas (frecuencia: 30s). ──
        try:
            from core.sub_agent_crew import register_all_sub_agents
            register_all_sub_agents()
            try:
                from core.sub_agents import get_sub_agent_registry
                _n_sub = get_sub_agent_registry().get_stats().get("agents_registered", "")
            except Exception:
                _n_sub = ""
            print(f"[ERIS] 🤖 Tripulación de {_n_sub} sub-agentes registrada")
            self._subagents_stop = threading.Event()
            self._subagents_thread = threading.Thread(
                target=self._sub_agents_loop, daemon=True,
                name="eris-sub-agents",
            )
            self._subagents_thread.start()
            print("[ERIS] 🤖 Tripulación activa (check cada 30s)")
        except Exception as _se:
            print(f"[ERIS] Tripulación init: {_se}")
        # ── Motor de barreras: detecta señales reales (metas estancadas,
        #    tareas de la tripulación en error), avanza diagnóstico/plan,
        #    cierra lo VERIFICADO con evidencia y escala lo vencido. Nunca
        #    crea capacidades solo (eso necesita un `spec` que aporta Eris). ──
        try:
            def _barrier_loop():
                time.sleep(420)  # diferir: no pelear por CPU al arrancar
                while True:
                    try:
                        from core.barrier_engine import run_barrier_tick
                        _res = run_barrier_tick()
                        if _res:
                            print(f"[ERIS] 🧗 {_res}")
                    except Exception as _be:
                        print(f"[ERIS] Barreras tick error: {_be}")
                    time.sleep(1200)  # cada 20 min
            threading.Thread(target=_barrier_loop, daemon=True,
                             name="eris-barrier-tick").start()
            print("[ERIS] 🧗 Motor de barreras activo (tick cada 20 min)")
        except Exception as _be:
            print(f"[ERIS] Barreras init: {_be}")
        # ── Tablas de crecimiento: reconstruye las tablas desde escalada +
        #    barreras resueltas y las espeja en Obsidian Crecimiento/. 1/día. ──
        try:
            def _crecimiento_loop():
                time.sleep(900)  # diferir: no pelear por CPU al arrancar
                while True:
                    try:
                        from core.crecimiento import actualizar
                        _res = actualizar(reindexar=True)
                        print(f"[ERIS] 🌳 Crecimiento: +{_res.get('agregadas')} filas, "
                              f"tabla {_res.get('maestra')}")
                    except Exception as _ce:
                        print(f"[ERIS] Crecimiento tick error: {_ce}")
                    time.sleep(86400)  # 1 vez por día
            threading.Thread(target=_crecimiento_loop, daemon=True,
                             name="eris-crecimiento-tick").start()
            print("[ERIS] 🌳 Tablas de crecimiento activas (actualización diaria)")
        except Exception as _ce:
            print(f"[ERIS] Crecimiento init: {_ce}")
        # ── A/B automático de prompts: el daemon prueba variantes de estilo con
        #    el modelo local según ab_interval_hours y aplica la ganadora como
        #    [ESTILO ACTIVO]. Chequea cada hora si toca ronda. ──
        try:
            def _ab_loop():
                from core.ab_automated import run_ab_round
                time.sleep(1800)  # diferir: no pelear por CPU al arrancar
                while True:
                    try:
                        _res = run_ab_round()
                        if _res and not _res.startswith("SIN ronda"):
                            print(f"[ERIS] A/B prompts: {_res}")
                    except Exception as _abe:
                        print(f"[ERIS] A/B aut error: {_abe}")
                    time.sleep(3600)
            threading.Thread(target=_ab_loop, daemon=True, name="eris-ab-auto").start()
            print("[ERIS] 🧪 A/B automático de prompts activo")
        except Exception as _abe:
            print(f"[ERIS] A/B init: {_abe}")
        # ── Guardiana: supervigilancia continua de ERIS ──
        # Vigila su salud, detecta y repara anomalías SOLO cuando algo se rompe, sin
        # pisar los loops de evolución/autocuidado/mantenimiento ya activos.
        try:
            def _run_guardian_supervision():
                time.sleep(300)  # diferir: deja cargar UI + evolución/autocuidado
                from agents.guardiana_agent import _guardian_watch
                _guardian_watch()  # bucle que chequea y repara, dentro del daemon
            threading.Thread(target=_run_guardian_supervision, daemon=True).start()
            print("[ERIS] 🛡️ Guardiana: supervigilancia continua iniciada")
        except Exception as _ge:
            print(f"[ERIS] Guardiana init: {_ge}")
        # ── Auto-informe semanal: genera balance en Obsidian el día configurado. ──
        try:
            def _informe_semanal_loop():
                from core import bond, focus_mode, game_mode, observer, presence
                from core.informe_semanal import _background_check, tell_if_due

                def _tell(text):
                    self.ui.write_log("[TU SEMANA] " + text)
                    self._announce(text)
                time.sleep(60)
                checked = 0.0
                while True:
                    try:
                        if time.monotonic() - checked >= 3600 or not checked:
                            checked = time.monotonic()
                            _background_check()
                            bond.count()  # her prompt reads it without the log
                        # told once, when he is at the PC and free to listen
                        busy = (getattr(self.ui, "muted", False) or self._is_speaking
                                or getattr(self, "_turn_busy", False) or focus_mode.current() or focus_mode.quiet()
                                or game_mode.active() or observer.is_away()
                                or presence.system_idle_seconds() > 60)
                        if not busy and 9 <= time.localtime().tm_hour < 23:
                            if not tell_if_due(_tell):
                                bond.tell_year_if_due(_tell)
                    except Exception as _is_e:
                        print(f"[ERIS] Informe semanal: {type(_is_e).__name__}")
                    time.sleep(120)
            threading.Thread(target=_informe_semanal_loop, daemon=True, name="eris-informe-semanal").start()
            print("[ERIS] 📅 Informe semanal daemon activo")
        except Exception as _isr:
            print(f"[ERIS] Informe semanal init: {_isr}")
        # Auto-descubrir plugins
        if get_plugin_manager:
            try:
                pm = get_plugin_manager()
                loaded, errors = pm.discover()
                if loaded:
                    print(f"[ERIS] Plugins cargados: {loaded}")
            except Exception:
                pass
        # Idle timer para modo proactivo (y reloj compartido con CLI/daemons)
        self._last_user_interaction = time.time()
        get_shared_context().touch_activity()
        self._proactive_thread = threading.Thread(target=self._proactive_loop, daemon=True)
        self._proactive_thread.start()

        # El ojo guardián: detecta y corrige errores del código en tiempo real
        self._guard_thread = threading.Thread(target=self._code_guard_loop, daemon=True)
        self._guard_thread.start()

        # Auto-fábrica: crea tools de patrones repetidos cada ~30 min
        self._autofab_thread = threading.Thread(target=self._auto_fabrica_loop, daemon=True)
        self._autofab_thread.start()

        # Watchdog de warnings: evita que el spam de DeprecationWarning del
        # callback de audio deje la UI inert (clics sin efecto) en Linux.
        threading.Thread(target=_warnings_watchdog, daemon=True).start()

        # Auto-backup scheduler (memoria, config, knowledge cada interval_hours)
        try:
            from actions.auto_backup import start_auto_backup_scheduler
            start_auto_backup_scheduler()
            print("[ERIS] Auto-backup scheduler activo (cada 6h)")
        except Exception as _abe:
            print(f"[ERIS] Auto-backup scheduler init: {_abe}")

        # Health endpoint (liveness para el watchdog) + canal /chat para
        # inyectar texto de forma programática (sin keystrokes sintéticos).
        if _mobile_start:
            try:
                _health_url = _mobile_start(port=8765, inject_callback=self._inject_chat_text)
                print(f"[MAIN] Endpoint de salud: {_health_url}")
            except Exception as _me:
                print(f"[MAIN] Error iniciando endpoint de salud: {_me}")

        # API REST server (port 8080): host from its own config, 127.0.0.1 by
        # default (it used to listen on every interface, reachable from the LAN).
        if _api_server:
            try:
                _api_msg = _api_server({"action": "start", "port": 8080})
                print(f"[MAIN] API REST: {_api_msg}")
            except Exception as _ae:
                print(f"[MAIN] Error iniciando API REST: {_ae}")

        # Web dashboard (puerto 8888) — frontend con chat y quick actions
        if _dashboard_web:
            try:
                _dash_msg = _dashboard_web({"action": "start", "port": 8888})
                print(f"[MAIN] {str(_dash_msg).splitlines()[0]}")
            except Exception as _de:
                print(f"[MAIN] Error iniciando web dashboard: {_de}")

        # MCP HTTP server (puerto 8899) — expone 528 tools para Claude Desktop, Cursor, etc.
        try:
            from core.mcp_server import start_mcp_http_background
            start_mcp_http_background(host="127.0.0.1", port=8899)
        except Exception as _mcp_e:
            print(f"[MAIN] MCP HTTP server no iniciado: {_mcp_e}")
