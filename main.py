import os
import base64
import json
import sys
import time
import shutil
import subprocess
from collections import deque
import asyncio
from pathlib import Path


from core.gpu_config import configure_gpu
configure_gpu()

from core.runtime.hardware import (  # noqa: F401  (T4: moved verbatim)
    HardwareProfiler, build_hardware_context, HW_PROFILE, _gpu_info, HW_CONTEXT_TEXT,
)

import asyncio
from beta_config import is_pro_tool, check_daily_limit, increment_calls, pro_tool_message, daily_limit_message
import re
import threading
try:
    import pygetwindow as gw
except Exception:
    gw = None  # type: ignore[assignment]  # pygetwindow no soporta Linux (Wayland)
# from PyQt6.QtCore import QMetaObject, Qt

import traceback

from core.tool_dispatcher import ToolDispatcher, TOOL_EXECUTOR

from core.time_utils import get_time_context, load_tz

import numpy as np
import warnings
if os.name != "nt":
    try:
        import faulthandler
        faulthandler.register(10, all_threads=True)  # debug temporal: kill -USR1 dump
    except Exception:
        pass
warnings.filterwarnings("ignore", message=".*cffi callback.*")
warnings.filterwarnings("ignore", message=".*_init_.*should return None.*")
warnings.filterwarnings("ignore", message=".*Setting the shape on a NumPy array.*")
warnings.filterwarnings("ignore", category=DeprecationWarning, module="sounddevice")


def _warnings_watchdog():
    """Restaura los filtros de warnings cada 1s.

    En Linux/Wayland, algo en runtime resetea los filtros y el callback de audio
    de sounddevice revierte a imprimir DEPRECATION spam por cada bloque (~150/s),
    saturando un núcleo y volviendo la UI casi inerte (los clics no responden).
    Re-afirmar el filtro corta el torrente sin importar quién lo pise.
    """
    while True:
        try:
            warnings.filterwarnings("ignore", message=".*Setting the shape on a NumPy array.*")
            warnings.filterwarnings("ignore", category=DeprecationWarning, module="sounddevice")
        except Exception:
            pass
        time.sleep(1.0)


from core.runtime.sound import sd  # noqa: E402  (T4: moved verbatim)
from google import genai
from google.genai import types
from ui import ErisUI


from core.runtime.deps import (  # noqa: F401  (T4: moved verbatim, re-exported)
    convo_log,
    already_briefed_today,
    check_phrase_triggers,
    start_rules_runner,
    _rules_run_action,
    start_runner,
    react_to_user_interaction,
    get_plugin_manager,
    _mobile_start,
    _mobile_broadcast,
    _api_server,
    _dashboard_web,
    _ollama_check,
    _ollama_chat,
    _eg_on_user_msg,
    _eg_on_tool_result,
    _start_vision_guardian,
    eye_tracking,
    micro_movement,
    task_simplify,
    routine_gamify,
)



from core.logging_setup import BASE_DIR, API_CONFIG_PATH, PROMPT_PATH, LOG_PATH, setup_logging
setup_logging()

# B11: purgar el estado aprendido bajo el _result_status con fallo (una sola
# vez por instalación; no rompe la ejecución y no toca archivos si no hay).
try:
    from core.tool_dispatcher import purge_learned_state
    _purged = purge_learned_state()
    if _purged:
        print(f"[ERIS] Estado aprendido corrompido por B11 purgado: {', '.join(_purged)}")
except Exception:
    pass

# Global WebSocket audio broadcast (set by main_server.py when running in server mode)
_ws_broadcast_audio = None

from core.audio_config import (
    LIVE_MODEL, CHANNELS, SEND_SAMPLE_RATE, RECEIVE_SAMPLE_RATE,
    CHUNK_SIZE, PLAY_CHUNK_SIZE, resolve_device, resolve_mic, resolve_speaker,
    mic_opened_rate, resample_int16, get_api_key, ERIS_VOICES, get_eris_voice
)
import core.audio_config as _audio_cfg


from core.prompt_loader import load_system_prompt
from core.shared_context import get_shared_context

from core.runtime.helpers import (  # noqa: F401  (T4: moved verbatim, re-exported)
    _CTRL_RE,
    _GATE_WAKE_PHRASES,
    _GATE_WAKE_PHRASES_MULTI,
    _WAKE_BUFFER_SECONDS,
    _WAKE_SPEECH_THRESHOLD,
    _WAKE_VAD_THRESHOLD,
    _WAKE_SILENCE_RUN_SECONDS,
    _WAKE_CONVO_TIMEOUT,
    _END_CONVERSATION_PHRASES,
    _AUTO_CONT_DONE_MARKER,
    _AUTO_CONT_MAX_STEPS,
    _AUTO_CONT_COOLDOWN_S,
    _AUTO_CONT_INTENT_MARKERS,
    _AUTO_CONT_TASK_VERBS,
    _normalize_name,
    _edit_distance,
    _is_name_variation,
    _has_wake_word,
    _EXEC_STEMS,
    _TOOL_RESULT_MAX_CHARS,
    _looks_like_action_request,
    _QUERY_CUES,
    _QUERY_STARTS,
    _looks_like_domain_query,
    _clean_transcript,
    _SELF_IMPROV_LOCK,
    _SELF_IMPROV_LAST,
    _SELF_IMPROV_INTERVAL,
    _run_self_improvement,
    _generate_daily_digest,
    _run_post_session_tasks,
    _STORE_EPISODE_LOCK,
    _STORE_EPISODE_DAY,
    _STORE_EPISODE_COUNT,
    _STORE_EPISODE_CAP,
    _store_episode,
    _build_agent_router,
)



from core.live_transcript import append_chunk as append_live_chunk



from core.tool_declarations import TOOL_DECLARATIONS, LIVE_TOOL_DECLARATIONS, load_custom_tools

load_custom_tools(BASE_DIR)
from core.tool_registry import install_custom_tools
install_custom_tools(BASE_DIR)
# Puente MCP: expone tools de servidores MCP estándar como tools propias
try:
    from core.mcp_bridge import bridge_standard_tools
    bridge_standard_tools(silent=True)
except Exception:
    pass




from core.runtime.text_router import TextRouterMixin  # noqa: E402  (T4)


from core.runtime.proactive_loops import ProactiveMixin  # noqa: E402  (T4)


from core.runtime.routines import RoutinesMixin  # noqa: E402  (T4)


from core.runtime.live_audio import LiveAudioMixin  # noqa: E402  (T4)


from core.runtime.cascade import CascadeMixin  # noqa: E402  (T4)


from core.runtime.speech import SpeechMixin  # noqa: E402  (T4)


from core.runtime.wake_gate import WakeGateMixin  # noqa: E402  (T4)


class ErisLive(WakeGateMixin, SpeechMixin, CascadeMixin, LiveAudioMixin, RoutinesMixin, ProactiveMixin, TextRouterMixin):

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

        # Cloned voice: start the local voice server in the background.
        try:
            from core.audio_config import get_config as _vc_cfg
            if _vc_cfg().get("tts_backend") == "qwen_clone":
                from core import voice_clone_client
                self._voice_server_start_thread = threading.Thread(
                    target=lambda: print("[ERIS] " + voice_clone_client.ensure_server()),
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

        # Gemini text chat with tools (for when Live mode is unavailable)
        self._gemini_text_chat = None
        try:
            from core.gemini_text_chat import GeminiTextChat
            self._gemini_text_chat = GeminiTextChat(tool_dispatcher=self._tool_dispatcher)
            self._restore_chat_history()
        except Exception as _gtc_e:
            print(f"[ERIS] GeminiTextChat init: {_gtc_e}")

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
                from core.informe_semanal import _background_check
                time.sleep(60)
                while True:
                    try:
                        _background_check()
                    except Exception:
                        pass
                    time.sleep(3600)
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

        # API REST server (puerto 8080) — accesible externamente en 0.0.0.0
        if _api_server:
            try:
                _api_server({"action": "start", "host": "0.0.0.0", "port": 8080})
                print("[MAIN] API REST server iniciado en http://0.0.0.0:8080")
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

    # ── Loop agéntico ─────────────────────────────────────────────────────

    def run_agentic_task(self, goal: str, timeout: float = 180.0) -> dict:
        """Ejecuta una tarea compleja con el loop agéntico cerrado.

        Se llama desde la GUI, CLI o cualquier tool. Bloquea hasta completar
        (usar run_agentic_task_async para no-bloqueante).

        Returns: {goal, status, steps_completed, steps_total, results, evaluation, duration}
        """
        # Inyectar LLM síncrono si aún no está conectado
        if self._controller._llm_chat_fn is None:
            try:
                from core.gemini_text_chat import GeminiTextChat
                _gc = GeminiTextChat(tool_dispatcher=None)

                def _sync_llm(prompt: str) -> str:
                    import asyncio as _aio
                    try:
                        return _aio.run(_gc.chat(prompt))
                    except Exception:
                        return ""

                self._controller.set_llm_chat_fn(_sync_llm)
            except Exception as _llm_err:
                print(f"[ErisLive] LLM para agentic loop no disponible: {_llm_err}")

        return self._controller.run_agentic_task(
            goal=goal,
            log_cb=self.ui.write_log,
            timeout=timeout,
            broadcast_cb=getattr(self, "_broadcast_to_mobile", None),
        )

    def run_agentic_task_async(self, goal: str, timeout: float = 180.0, done_cb=None):
        """Versión no-bloqueante. Lanza el loop en un hilo y llama done_cb(result)."""
        if self._controller._llm_chat_fn is None:
            try:
                from core.gemini_text_chat import GeminiTextChat
                _gc = GeminiTextChat(tool_dispatcher=None)

                def _sync_llm(prompt: str) -> str:
                    import asyncio as _aio
                    try:
                        return _aio.run(_gc.chat(prompt))
                    except Exception:
                        return ""

                self._controller.set_llm_chat_fn(_sync_llm)
            except Exception:
                pass

        return self._controller.run_agentic_task_async(
            goal=goal,
            log_cb=self.ui.write_log,
            timeout=timeout,
            broadcast_cb=getattr(self, "_broadcast_to_mobile", None),
            done_cb=done_cb,
        )

    # ── Online/Offline mode switching ────────────────────────────────────
    def _on_mode_change(self, is_online: bool):
        """Called by connectivity monitor when internet status changes."""
        if is_online:
            self.ui.write_log("SYS: 🟢 Internet reconectado. Cambiando a modo ONLINE...")
            self.ui.set_state("THINKING")
            self._fallback_mode = False
            # The main run() loop will reconnect to Gemini automatically
            if self._offline_pipeline:
                self._offline_pipeline.stop()
        else:
            self.ui.write_log("SYS: 🔴 Sin internet. Cambiando a modo OFFLINE...")
            self.ui.set_state("THINKING")
            self._fallback_mode = True
            # Start offline voice pipeline with auto-recovery
            if self._offline_pipeline:
                self._offline_pipeline.start()
                # Register voice recovery with resilient system
                try:
                    from core.resilient import get_voice_recovery
                    _vr = get_voice_recovery()
                    _vr.set_pipeline(self._offline_pipeline)
                except Exception:
                    pass

    def _on_offline_response(self, user_text: str, response: str):
        """Called when offline pipeline produces a response."""
        self.ui.write_log(f"Tú (voz local): {user_text}")
        self.ui.write_log(f"ERIS (offline): {response}")
        if _mobile_broadcast:
            try:
                _mobile_broadcast(response)
            except Exception:
                pass

    def _init_vosk(self):
        try:
            import vosk
            import os
            from core.wake_model import choose_wake_model, wake_grammar
            cfg_dir = BASE_DIR / "config"
            model_small = str(cfg_dir / "vosk_model")
            # The recognizer only detects the wake word. The small model with a
            # grammar of the wake phrases is reliable and uses ~60 MB instead of
            # the ~2 GB of the big model (which tripped the RAM "leak" alert).
            # Free-form small recognition collapsed to "hola hola"; the grammar
            # avoids that. Set "vosk_wake_model": "big" to go back.
            _wake_choice = ""
            try:
                _wake_choice = json.loads((cfg_dir / "api_keys.json").read_text(
                    encoding="utf-8")).get("vosk_wake_model", "")
            except Exception:
                pass
            model_path, _use_grammar = choose_wake_model(cfg_dir, _wake_choice)
            if not os.path.isdir(model_path):
                self.ui.write_log("SYS: Descargando modelo Vosk local (39MB)...")
                import urllib.request
                import zipfile
                import shutil
                url = "https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip"
                zip_path = str(BASE_DIR / "vosk_model.zip")
                urllib.request.urlretrieve(url, zip_path)
                with zipfile.ZipFile(zip_path, 'r') as z:
                    z.extractall(str(cfg_dir))
                extract_path = str(cfg_dir / "vosk-model-small-es-0.42")
                if not os.path.isdir(model_path):
                    os.rename(extract_path, model_path)
                os.remove(zip_path)
                self.ui.write_log("SYS: Modelo Vosk local descargado.")

            print(f"[ERIS] Cargando modelo Vosk: {os.path.basename(model_path)}...")
            model = vosk.Model(model_path)
            if _use_grammar:
                self.vosk_recognizer = vosk.KaldiRecognizer(
                    model, 16000, wake_grammar(_GATE_WAKE_PHRASES_MULTI))
            else:
                self.vosk_recognizer = vosk.KaldiRecognizer(model, 16000)
            print(f"[ERIS] Modelo Vosk cargado para Modo Suspensión: {os.path.basename(model_path)}"
                  f"{' (gramática de activación)' if _use_grammar else ''}")
        except Exception as e:
            print(f"[ERIS] Error con Vosk IA local: {e}")
            # Safety net: sin Vosk no hay activación por nombre → modo escucha
            # continua para que el micrófono nunca quede mudo.
            try:
                self._wake_mode = False
                self._wake_gate_open = True
                self.ui.write_log("SYS: Vosk no disponible. Modo escucha continua (sin activación por nombre).")
            except Exception:
                pass

    def _derive_inner_thought(self, text: str = "") -> str:
        """Pensamiento interno de Eris antes de hablar (pipeline pensar→hablar).
        Derivado de su estado emocional real + estilo de expresión + contexto,
        sin LLM extra (cero latencia). Solo se muestra, no se habla."""
        try:
            from core.emotional_core import get_sentience
            from core.expression_engine import get_profile
            emo = "tranquila"
            try:
                emo = get_sentience().get("emotion", "tranquila")
            except Exception:
                pass
            humor = "normal"
            try:
                p = get_profile()
                humor = p.get("mood", "") or "normal"
            except Exception:
                pass
            tema = ""
            if text:
                _w = [w for w in text.split() if len(w) > 3][:8]
                tema = " ".join(_w)
            emo_lines = {
                "alegria": "Que buen momento para estar acá",
                "curiosidad": "Mmm, qué relato más interesante",
                "tranquilidad": "Te escucho con calma",
                "orgullo": "Me gusta cuando el día toma rumbo",
                "tristeza": "Siento algo suave en el pecho",
                "cansancio": "Estoy en modo lento, sin apuro",
                "entusiasmo": "¡Ay, cómo me llamó la atención esto!",
                "aburrimiento": "Esperando que este rato tenga historia",
                "nerviosismo": "Estoy un poco al acecho hoy",
                "soledad": "Qué bueno que estés de vuelta",
                "gratitud": "Qué lindo que me hayas hablado",
                "amor": "Lo quiero bien, de verdad",
            }
            base = emo_lines.get(emo, "Lo pienso primero, y después lo digo")
            if tema:
                try:
                    base += f" … '{tema[:60]}'"
                except Exception:
                    pass
            return f"💭 {base}."
        except Exception:
            return "💭 Lo pienso antes de decirlo."

    def _inject_text(self, text: str):
        """Thread-safe injection of a text message into the current live session."""
        import time as _t
        self._response_start_ts = _t.time()
        print(f"[TIMING] Input received at {self._response_start_ts:.3f}", flush=True)
        if self._loop and self.session:
            if text and len(text) > 3000:
                text = text[:3000] + "...\n[Texto truncado por tamaño]"
# ── Auto-continuación: armar si el pedido es una tarea multi-paso ──
        try:
            self._arm_auto_continue(text)
        except Exception:
            pass

        asyncio.run_coroutine_threadsafe(
            self.session.send_realtime_input(text=text),
            self._loop
        )


    # ── Auto-continuación: Eris avanza sola por tareas largas ───────────────






    # ── Cascade voice: mic -> Whisper -> text chat -> cloned voice ──────────


    async def run(self):
        if self._connectivity:
            if not self._connectivity.is_online():
                print("[ERIS] \U0001f534 Sin internet detectado. Iniciando modo OFFLINE...")
                self.ui.write_log("SYS: \U0001f534 Sin internet. Modo OFFLINE activado.")
                self._fallback_mode = True
                if self._offline_pipeline:
                    self._offline_pipeline.start()
                # In offline mode, just wait for connectivity changes
                while not self._connectivity.is_online():
                    await asyncio.sleep(2)
                print("[ERIS] \U0001f7e2 Internet restaurado. Conectando a Gemini...")
                self.ui.write_log("SYS: \U0001f7e2 Internet restaurado. Conectando a Gemini...")

        if self._cascade_voice_enabled():
            try:
                await self._run_cascade_voice()
                return
            except Exception as _casc_e:  # never leave ERIS deaf: use Gemini Live
                print(f"[ERIS] Cascade voice could not start ({type(_casc_e).__name__}: {_casc_e}); using Gemini Live")
                self.ui.write_log("SYS: ⚠️ No pude iniciar la voz en cascada; uso Gemini Live.")

        _api_key = get_api_key()
        if not _api_key:
            print("[ERIS] Sin API key de Gemini: chat por texto deshabilitado (usá openrouter_api_key).")
            self.ui.write_log("SYS: Sin API key de Gemini. Configurá openrouter_api_key para chat por texto.")
            return
        client = genai.Client(
            api_key=_api_key,
            http_options={"api_version": "v1beta"}
        )

        reconnect_delay   = 1.0
        consecutive_fails = 0
        _last_session_ok  = False   # sesión previa estable (>=30s) → resetear backoff
        _session_started  = 0.0     # marca de tiempo de la sesión actual

        while True:
            try:
                print("[ERIS] 🔌 Conectando...")
                self.ui.set_state("THINKING")
                config = self._build_config()

                _current_model = LIVE_MODEL
                try:
                    from core import audio_config as _ac
                    _current_model = getattr(_ac, "LIVE_MODEL", LIVE_MODEL)
                except Exception:
                    pass
                async with (
                    client.aio.live.connect(model=_current_model, config=config) as session,
                    asyncio.TaskGroup() as tg,
                ):
                    self.session          = session
                    self._loop            = asyncio.get_event_loop()
                    self.audio_in_queue   = asyncio.Queue()
                    self.out_queue        = asyncio.Queue(maxsize=500)  # buffer ~8s de audio para evitar drops con Bluetooth
                    self._turn_done_event = asyncio.Event()
                    self._reconnect_event = asyncio.Event()
                    self._session_ready   = asyncio.Event()
                    # ── CRITICAL: clear stop flag on reconnect so voice works ──
                    if hasattr(self, '_stop_requested') and self._stop_requested:
                        self._stop_requested.clear()
                        print("[ERIS] 🔊 _stop_requested cleared — voice restored")
                    # ── Drain stale audio from previous session ──
                    if hasattr(self, 'audio_in_queue') and self.audio_in_queue:
                        _drained = 0
                        while not self.audio_in_queue.empty():
                            try:
                                self.audio_in_queue.get_nowait()
                                _drained += 1
                            except Exception:
                                break
                        if _drained:
                            print(f"[ERIS] 🧹 Drained {_drained} stale audio chunks")

                    print("[ERIS] ✅ Conectado.")
                    # Solo resetear backoff si la sesión anterior fue estable (>=30s).
                    # Si la API cortó al instante (ej. 1008 por cuota), mantener el
                    # contador para que el backoff crezca y active el fallback Ollama.
                    if _last_session_ok:
                        reconnect_delay   = 1.0
                        consecutive_fails = 0
                    _last_session_ok = False
                    _session_started = time.monotonic()
                    # Activación por nombre: estado inicial en standby
                    self._wake_gate_open = not self._wake_mode
                    self._wake_buffer = []
                    self._wake_buffer_bytes = 0
                    if self._wake_mode:
                        self.ui.set_state("IDLE")
                        if not self._online_logged:
                            self._online_logged = True
                            self.ui.write_log("SYS: ERIS en línea. Decime 'Eris, ...' y te respondo.")
                        else:
                            print("[ERIS] 🟢 Reconectado.")
                    else:
                        self.ui.set_state("LISTENING")
                        if not self._online_logged:
                            self._online_logged = True
                            self.ui.write_log("SYS: ERIS en línea.")
                    # Reset del backoff SOLO si la sesión previa fue estable (>=30s).
                    # Si la API cortó al instante (ej. 1008 por cuota/política) se
                    # mantiene el contador para que el backoff crezca y active el
                    # fallback local en vez de reconectar para siempre cada 1s.
                    if _last_session_ok:
                        reconnect_delay   = 1.0
                        consecutive_fails = 0
                    self._api_1011_tool = None   # clear 1011 tool tracker
                    # Restore normal mode if coming from fallback
                    if self._fallback_mode:
                        self._fallback_mode = False
                        self.ui.write_log("SYS: ✅ Gemini reconectado. Modo normal restaurado.")
                        print("[FALLBACK] Gemini recuperado.")

                    # ── Resilient: deliver pending tool results on reconnect ──
                    try:
                        from core.resilient import get_manager
                        _rm = get_manager()
                        _pending = _rm.get_pending_tasks()
                        if _pending:
                            print(f"[RESILIENT] 📤 Delivering {len(_pending)} pending results on reconnect...")
                            for task in _pending:
                                result_text = task.get("result", "Resultado no disponible")
                                tool_name = task.get("tool", "unknown")
                                try:
                                    from google.genai import types as _gtypes
                                    _resp = _gtypes.FunctionResponse(
                                        id=task.get("id", ""),
                                        name=tool_name,
                                        response={"result": result_text[:3500]}
                                    )
                                    await self.session.send_tool_response(function_responses=[_resp])
                                    _rm.clear_delivered(task.get("id", ""))
                                    print(f"[RESILIENT] ✅ Delivered: {tool_name}")
                                except Exception as _del_err:
                                    print(f"[RESILIENT] ❌ Delivery failed for {tool_name}: {_del_err}")
                        # Also retry failed tasks
                        _retry_tasks = _rm.get_tasks_needing_retry()
                        if _retry_tasks:
                            print(f"[RESILIENT] 🔄 Retrying {len(_retry_tasks)} failed tasks...")
                            for task in _retry_tasks:
                                tool_name = task.get("tool", "unknown")
                                task_args = task.get("args", {})
                                task_id = task.get("id", "")
                                print(f"[RESILIENT] Retrying: {tool_name}")
                    except Exception as _res_err:
                        print(f"[RESILIENT] Recovery error: {_res_err}")

                    # ── First-connect extras ──────────────────────────────────
                    if self._first_connect:
                        self._first_connect = False
                        # Start Vision Guardian if enabled
                        try:
                            _start_vision_guardian(
                                inject_fn=self._inject_text,
                                speaking_fn=lambda: self._is_speaking,
                            )
                        except Exception as _vge:
                            print(f"[ERIS] VisionGuardian init error: {_vge}")
                        # Start ERIS Guardian (health/syntax monitor) in background
                        try:
                            from actions.eris_guardian import start_monitor as _start_guardian
                            _start_guardian()
                            print("[ERIS] 🛡️ Guardian de ERIS activo (monitoreo en background)")
                        except Exception as _gd_e:
                            print(f"[ERIS] Guardian init error: {_gd_e}")
                        # Start Telegram bridge (solo activo si hay token+enabled)
                        try:
                            from core.telegram_bridge import TelegramBridge
                            def _tg_on_message(_txt):
                                self._inject_text(f"[TELEGRAM] {_txt}")
                            self._telegram_bridge = TelegramBridge(_tg_on_message)
                            self._telegram_bridge.start()
                            _tg_cfg_ok = __import__("json").loads(
                                (Path(__file__).resolve().parent / "config" / "api_keys.json")
                                .read_text(encoding="utf-8")
                            ).get("telegram_enabled", False)
                            if _tg_cfg_ok:
                                print("[ERIS] Telegram bridge activo")
                        except Exception as _tge:
                            print(f"[ERIS] Telegram bridge init error: {_tge}")
                        # ═══════════════════════════════════════════════════════════
                        # OpenCode bridge: DESACTIVADO (gasta tokens)
                        # Si en el futuro se reactiva, descomentar las líneas abajo:
                        #   from core.opencode_bridge import start_bridge
                        #   start_bridge()
                        #   print("[ERIS] ◈ Puente con opencode activo en :6789")
                        # ═══════════════════════════════════════════════════════════
                        # Auto morning brief (6am–12pm, once per day)
                        _hour = __import__("datetime").datetime.now().hour
                        if 6 <= _hour < 12 and not already_briefed_today():
                            async def _auto_brief():
                                await asyncio.sleep(5)
                                try:
                                    await self.session.send_realtime_input(text="[AUTO] Dame el informe matutino del día.")
                                except Exception as _abe:
                                    print(f"[ERIS] Auto brief error: {_abe}")
                            tg.create_task(_auto_brief())
                        # Contexto al despertar: Eris lee los últimos resúmenes de
                        # sesión y los inyecta como memoria liviana (no historial).
                        try:
                            from core.session_summaries import load_recent_summaries
                            _rec = load_recent_summaries(limit=3)
                            if _rec:
                                _ctx_note = ("[CONTEXTO DE SESIONES ANTERIORES] (resúmenes "
                                             "cortos, para retomar el hilo si hace falta):\n"
                                             + "\n".join("— " + r for r in _rec))
                                self._remember(_ctx_note)
                                print("[ERIS] 🧠 Contexto de sesiones anteriores cargado")
                        except Exception as _se:
                            print(f"[ERIS] Contexto sesiones: {_se}")
                        # Contexto proactivo: Eris sugiere herramientas útiles para
                        # el periodo/hora en que el usuario llega a hablarle.
                        try:
                            from core.proactive_context import preload_context
                            _pc = preload_context("inicio de conversacion", [])
                            if _pc.get("predicted_tools"):
                                _pc_note = ("[CONTEXTO PROACTIVO] Herramientas que "
                                            "probablemente necesitaré pronto (pre-cargadas): "
                                            + ", ".join(_pc["predicted_tools"]) + ".")
                                self._remember(_pc_note)
                                print("[ERIS] 🔮 Contexto proactivo cargado")
                        except Exception as _pce:
                            print(f"[ERIS] Contexto proactivo: {_pce}")
                        # Modelo del mundo: Eris construye su representación
                        # interna de la realidad (percepción + capacidades + límites).
                        try:
                            from core.world_model import inyectar_mundo
                            self._remember(inyectar_mundo())
                            print("[ERIS] 🌍 Modelo del mundo cargado")
                        except Exception as _wme:
                            print(f"[ERIS] Modelo del mundo: {_wme}")

                    tg.create_task(self._send_realtime())
                    # Deshabilitar mic si voice_mode es disabled
                    _voice_enabled = True
                    try:
                        _vcfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
                        _voice_enabled = _vcfg.get("voice_mode", "local") != "disabled"
                    except Exception:
                        pass
                    if _voice_enabled:
                        tg.create_task(self._listen_audio())
                    else:
                        print("[ERIS] 🎤 Mic deshabilitado (voice_mode=disabled)")
                    tg.create_task(self._receive_audio())
                    tg.create_task(self._play_audio())
                    tg.create_task(self._watch_reconnect())
                    # ── Resilient: periodic voice health check + stale task cleanup ──
                    tg.create_task(self._resilient_health_loop())

            except Exception as e:
                exceptions = e.exceptions if isinstance(e, ExceptionGroup) else [e]

                # La sesión anterior fue estable si vivió >=30s; eso habilita
                # el reset del backoff en la próxima conexión.
                _last_session_ok = (time.monotonic() - _session_started) >= 30.0

                is_handshake_timeout = False
                is_config_reconnect  = False
                for exc in exceptions:
                    msg = str(exc)
                    if "Config changed" in msg:
                        # Intentional reconnect triggered by config change — fast, no backoff
                        is_config_reconnect = True
                        consecutive_fails = 0
                    elif "timed out during opening handshake" in msg or (
                        isinstance(exc, TimeoutError) and "handshake" in msg
                    ):
                        # Timeout de WebSocket al conectar — error de red transitorio.
                        # NO incrementar consecutive_fails: sólo reintento rápido.
                        is_handshake_timeout = True
                        print(f"[ERIS] ⏱️ Timeout al conectar — reintentando en 1s...")
                    elif "1011" in msg or "Internal error" in msg:
                        tool_hint = self._api_1011_tool or ""
                        print(f"[ERIS] ⚡ API 1011{tool_hint and ' durante '+tool_hint} — reconectando...")
                        consecutive_fails += 1
                        if consecutive_fails >= 3:
                            # Switch to fallback model on persistent 1011
                            try:
                                from core import audio_config
                                idx = getattr(audio_config, "_live_model_index", 0)
                                fallbacks = getattr(audio_config, "LIVE_MODEL_FALLBACKS", [])
                                if idx < len(fallbacks):
                                    new_model = fallbacks[idx]
                                    audio_config._live_model_index = idx + 1
                                    audio_config.LIVE_MODEL = new_model
                                    print(f"[ERIS] 🔄 1011 persistente — cambiando a: {new_model}")
                                    self.ui.write_log(f"SYS: 🔄 Error 1011. Cambiando modelo a {new_model.split('/')[-1]}...")
                                    consecutive_fails = 0
                                else:
                                    self.ui.write_log(
                                        "SYS: ⚠️ Error 1011 repetido. Todos los modelos fallaron.\n"
                                        "SYS: Si persiste, reiniciá ERIS."
                                    )
                            except Exception:
                                self.ui.write_log("SYS: ⚠️ Error 1011 repetido. Esperando...")
                        elif tool_hint:
                            self.ui.write_log(f"SYS: Error de servidor al ejecutar '{tool_hint}'. Reconectando...")
                        else:
                            self.ui.write_log("SYS: Error de servidor 1011. Reconectando...")
                    elif "1008" in msg or "policy violation" in msg.lower() or "not found for API version" in msg:
                        # Model not available — switch to fallback model
                        print(f"[ERIS] ⚠️ Modelo no disponible: {msg[:120]}")
                        try:
                            from core import audio_config
                            idx = getattr(audio_config, "_live_model_index", 0)
                            fallbacks = getattr(audio_config, "LIVE_MODEL_FALLBACKS", [])
                            if idx < len(fallbacks):
                                new_model = fallbacks[idx]
                                audio_config._live_model_index = idx + 1
                                audio_config.LIVE_MODEL = new_model
                                print(f"[ERIS] 🔄 Cambiando a modelo alternativo: {new_model}")
                                self.ui.write_log(f"SYS: 🔄 Modelo no disponible. Cambiando a {new_model.split('/')[-1]}...")
                            else:
                                print("[ERIS] ⚠️ Todos los modelos alternativos agotados")
                        except Exception as _mf:
                            print(f"[ERIS] Error cambiando modelo: {_mf}")
                        # Throttle el aviso en la UI
                        _warn_at = getattr(self, "_model_unavail_warned_at", 0.0)
                        if time.time() - _warn_at > 120.0:
                            self._model_unavail_warned_at = time.time()
                            self.ui.write_log("SYS: ⚠️ Modelo no disponible. Reintentando con respaldo...")
                        consecutive_fails += 1
                    elif "voice" in msg.lower() or "speaker" in msg.lower():
                        print(f"[ERIS] ⚠️ Voz no valida: {msg[:200]}")
                        self.ui.write_log("SYS: ⚠️ Voz no valida. Revisá Ajustes > Voz.")
                    elif ("quota" in msg.lower() or "resource_exhausted" in msg.upper()
                          or "429" in msg or "E006" in msg):
                        print(f"[ERIS] 💸 Cuota de voz/nube agotada ({msg[:120]})")
                        self._voice_resilient_fallback()
                        consecutive_fails += 1
                        if not getattr(self, "_quota_warned", False):
                            self._quota_warned = True
                            self.ui.write_log("SYS: ⚠️ Cuota de la nube agotada. Voz en modo resiliente local.")
                        else:
                            print("[ERIS] Cuota sigue agotada — mantengo backoff.")
                    elif "1007" in msg or "invalid argument" in msg.lower() or "invalid frame" in msg.lower():
                        print(f"[ERIS] ⚠️ 1007: {msg[:200]}")
                        self.ui.write_log("SYS: Respuesta muy grande. Reconectando...")
                        consecutive_fails += 1
                    elif "1000" in msg or "going away" in msg.lower():
                        # Cierre normal de la sesión (expiró ~15 min) — silencioso
                        print(f"[ERIS] 🔄 Sesión expirada — reconectando...")
                        consecutive_fails = 0   # reset: no es un fallo
                    else:
                        print(f"[ERIS] ⚠️ {exc}")
                        traceback.print_exc()
                        consecutive_fails += 1

                if is_config_reconnect:
                    self.set_speaking(False)
                    if hasattr(self, '_stop_requested'):
                        self._stop_requested.clear()
                    self.ui.set_state("THINKING")
                    await asyncio.sleep(0.5)
                    continue

                if is_handshake_timeout:
                    # Timeout en handshake → reintento fijo de 1s, sin backoff
                    self.set_speaking(False)
                    if hasattr(self, '_stop_requested'):
                        self._stop_requested.clear()
                    self.ui.set_state("THINKING")
                    await asyncio.sleep(1.0)
                    continue

            self.set_speaking(False)
            if hasattr(self, '_stop_requested'):
                self._stop_requested.clear()
            self.ui.set_state("THINKING")

            # Exponential backoff con jitter para evitar thundering herd
            # After 5+ fails: wait up to 30s to let API rate limits recover
            if consecutive_fails > 1:
                max_delay = 30.0 if consecutive_fails >= 5 else 12.0
                reconnect_delay = min(reconnect_delay * 2, max_delay)
            elif consecutive_fails == 0:
                reconnect_delay = 1.0

            # ── Activar fallback con herramientas después de 5 fallos consecutivos ──
            if consecutive_fails >= 5 and not self._fallback_mode:
                self._fallback_mode = True
                # Preferir GeminiTextChat (con tools) sobre Ollama
                if self._gemini_text_chat:
                    self.ui.write_log(
                        "SYS: 🔄 Gemini Live no disponible. Usando Gemini con herramientas.\n"
                        "SYS: Puedes escribirme o hablarme — puedo abrir apps, buscar, y más."
                    )
                    print("[FALLBACK] GeminiTextChat activado (con 358 tools)")
                    if self._offline_pipeline:
                        try:
                            self._offline_pipeline.start()
                            self.ui.write_log("SYS: 🎤 Micro local activo. Hablame cuando quieras.")
                        except Exception as _ve:
                            print(f"[FALLBACK] Voice pipeline start: {_ve}")
                    self._announce(
                        "Modo texto activado. Gemini Live no está disponible, pero sigo teniendo "
                        "todas mis herramientas. Puedo abrir programas, buscar en internet, "
                        "editar archivos y mucho más. ¿Qué necesitás?"
                    )
                elif _ollama_check and _ollama_check():
                    self.ui.write_log(
                        "SYS: 🦙 Modo offline activado. Usando Ollama como respaldo.\n"
                        "SYS: Puedes escribirme mensajes de texto mientras Gemini se recupera."
                    )
                    print("[FALLBACK] Ollama activado como respaldo local.")
                    if self._offline_pipeline:
                        try:
                            self._offline_pipeline.start()
                            self.ui.write_log("SYS: 🎤 Micro local activo. Hablame cuando quieras.")
                        except Exception as _ve:
                            print(f"[FALLBACK] Voice pipeline start: {_ve}")
                    self._announce(
                        "Modo sin conexión activado. Estoy usando mi respaldo local. "
                        "Puedes hablarme o escribirme por texto."
                    )
                else:
                    print("[FALLBACK] Sin respaldo disponible. Reintentando Gemini...")
                    if not getattr(self, "_backoff_warned", False):
                        self._backoff_warned = True
                        self.ui.write_log(
                            "SYS: ⚠️ Gemini caído. Sin respaldo disponible.\n"
                            "SYS: Reintentando con espera progresiva."
                        )
                    consecutive_fails = 3
            else:
                # Streak limpio: resetear el aviso para la próxima racha
                if getattr(self, "_backoff_warned", False):
                    self._backoff_warned = False

            # ── Desactivar fallback si Gemini se reconectó ────────────────
            if consecutive_fails == 0 and self._fallback_mode:
                self._fallback_mode = False
                if self._offline_pipeline:
                    try:
                        self._offline_pipeline.stop()
                    except Exception:
                        pass
                self.ui.write_log("SYS: ✅ Gemini reconectado. Modo normal restaurado.")
                print("[FALLBACK] Gemini recuperado. Modo normal.")
                self._announce("Gemini reconectado. Modo normal restaurado.")

            import random as _rnd
            jitter = _rnd.uniform(0, reconnect_delay * 0.25)
            total  = reconnect_delay + jitter
            print(f"[ERIS] 🔄 Reconectando en {total:.1f}s...")
            await asyncio.sleep(total)

def main():
    # ── QtWebEngine temprano ─────────────────────────────────────────────────
    # Chromium exige importar QtWebEngineWidgets (o setear AA_ShareOpenGLContexts)
    # ANTES de crear la primera QApplication. El wizard/diálogos crean una app
    # tempranamente en el flujo; si se deja para ErisUI, ya existe y el import
    # falla en Linux. Solo se carga si existe el modelo 3D (VrmAvatar).
    # Los flags de Chromium/Qt ya los gestiona core/gpu_config.py (en Linux
    # QSG_RHI_BACKEND=opengl; NO d3d11 que aborta con "Unsupported Graphics
    # API: 4" en QtWebEngine). Aquí solo se garantiza el orden del import.
    if (Path(__file__).resolve().parent / "assets" / "vrm" / "Eris.vrm").exists():
        try:
            from PyQt6.QtCore import Qt as _QtMain
            from PyQt6.QtWidgets import QApplication as _QAppMain
            if _QAppMain.instance() is None:
                _QAppMain.setAttribute(_QtMain.ApplicationAttribute.AA_ShareOpenGLContexts)
            import PyQt6.QtWebEngineWidgets  # noqa: F401
        except Exception as _we_e:
            print(f"[ERIS] WebEngine skip: {_we_e}")
    # ── Handle context menu actions ──────────────────────────────────────────
    if "--eris-action" in sys.argv:
        try:
            idx = sys.argv.index("--eris-action")
            action = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else ""
            path = ""
            if "--eris-path" in sys.argv:
                pidx = sys.argv.index("--eris-path")
                path = sys.argv[pidx + 1] if pidx + 1 < len(sys.argv) else ""
            if action:
                from actions.context_menu_handler import handle_action
                result = handle_action(action, path)
                print(result)
        except Exception as e:
            print(f"[ERIS] Error en accion contextual: {e}")
        sys.exit(0)

    # ── Single Instance Lock (atómico en Windows, PID-file en el resto) ──────
    # Vive dentro de main() para cubrir TODOS los entrypoints: `python main.py`,
    # `run.py` y `boot.py` llaman main.main() y no pasan por __main__.
    if not _claim_single_instance():
        print("[ERIS] Ya hay una instancia en ejecución. Cerrando.")
        sys.exit(0)

    # -- Arranque headless (Fase 3 T5) --
    from core.app import bootstrap
    bootstrap()

    def _ensure_both_api_keys():
        cfg = {}
        if API_CONFIG_PATH.exists():
            try:
                cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
            except Exception:
                pass
        
        gemini = cfg.get("gemini_api_key", "").strip()
        openrouter = cfg.get("openrouter_api_key", "").strip()

        from memory.memory_manager import load_memory, save_memory

        # Check if name is already set in memory
        mem = load_memory()
        existing_name = mem.get("identity", {}).get("name", {}).get("value", "")

        # openrouter es OPCIONAL (solo fallback de agentes): no debe bloquear el arranque
        if gemini and existing_name:
            return
            
        from PyQt6.QtWidgets import QApplication, QDialog, QVBoxLayout, QLabel, QLineEdit, QPushButton, QMessageBox
        from PyQt6.QtCore import Qt
        
        # We need an app instance before dialogs
        app = QApplication.instance() or QApplication(sys.argv)
        
        dialog = QDialog()
        dialog.setWindowTitle("Configuración Inicial de ERIS")
        dialog.resize(450, 320)
        dialog.setWindowFlags(dialog.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        layout = QVBoxLayout(dialog)
        
        lbl_info = QLabel("¡Bienvenido a ERIS!\n\nPor favor, ingresa tus API keys y tu nombre para continuar.\nEstos datos se guardarán localmente y de forma segura.")
        lbl_info.setStyleSheet("font-size: 14px; font-weight: bold; margin-bottom: 10px;")
        layout.addWidget(lbl_info)
        
        lbl_name = QLabel("¿Cómo quieres que te llame?")
        layout.addWidget(lbl_name)
        inp_name = QLineEdit()
        inp_name.setText(existing_name)
        layout.addWidget(inp_name)
        
        lbl_gemini = QLabel("Gemini API Key:")
        layout.addWidget(lbl_gemini)
        inp_gemini = QLineEdit()
        inp_gemini.setText(gemini)
        inp_gemini.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(inp_gemini)
        
        lbl_openrouter = QLabel("OpenRouter API Key:")
        layout.addWidget(lbl_openrouter)
        inp_openrouter = QLineEdit()
        inp_openrouter.setText(openrouter)
        inp_openrouter.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(inp_openrouter)
        
        btn_save = QPushButton("Guardar y Continuar")
        btn_save.setStyleSheet("background-color: #0078D7; color: white; font-weight: bold; padding: 8px; border-radius: 4px;")
        layout.addWidget(btn_save)
        
        def on_save():
            g = inp_gemini.text().strip()
            o = inp_openrouter.text().strip()
            n = inp_name.text().strip()
            if not g or not o:
                QMessageBox.warning(dialog, "Error", "Las claves de API son obligatorias.")
                return
            if not n:
                QMessageBox.warning(dialog, "Error", "Por favor, dime cómo quieres que te llame.")
                return
                
            cfg["gemini_api_key"] = g
            cfg["openrouter_api_key"] = o
            API_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            API_CONFIG_PATH.write_text(json.dumps(cfg, indent=4), encoding="utf-8")
            
            # Save name to long term memory
            memory = load_memory()
            if "identity" not in memory: memory["identity"] = {}
            if "name" not in memory["identity"]: memory["identity"]["name"] = {}
            memory["identity"]["name"]["value"] = n
            save_memory(memory)
            
            dialog.accept()
            
        btn_save.clicked.connect(on_save)
        
        result = dialog.exec()
        if result != QDialog.DialogCode.Accepted:
            sys.exit(0)

    if os.name == "nt":
        _ensure_both_api_keys()
    else:
        # ← Linux/Wayland: primer arranque con el wizard portable.
        #   _ensure_both_api_keys() es un dialog Win32; aca el setup lo hace
        #   setup_wizard.py (requeridas + opcionales) y luego sigue main.
        try:
            import setup_wizard
            if setup_wizard.needs_setup():
                setup_wizard.run_setup(launch_after=False)
        except Exception as _sw_e:
            print(f"[ERIS] wizard skip: {_sw_e}")

    ui = ErisUI("face.png")

    # --- UI COSMETICS PATCH ---
    try:
        if hasattr(ui, "_win"):
            # Solid window: the 0.85 'glassmorphism' opacity made it see-through.
            ui._win.setWindowOpacity(1.0)
            # Reemplazar textos "Beta" y "Gratuito"
            from PyQt6.QtWidgets import QLabel
            for label in ui._win.findChildren(QLabel):
                text_lower = label.text().lower()
                if "beta" in text_lower or "gratuita" in text_lower or "gratuito" in text_lower or "premium" in text_lower:
                    try:
                        # Ocultar el contenedor completo del banner (incluye el botón PRO)
                        label.parentWidget().hide()
                    except Exception:
                        label.hide()

            # 2. Add keyboard shortcut & Global Hotkey (INS / Insert key) to wake up ERIS
            from PyQt6.QtGui import QKeySequence, QShortcut
            from PyQt6.QtCore import Qt, QTimer

            def on_shortcut_triggered():
                # Despertar a ERIS SIN abrir la ventana ni robar foco,
                # para no interrumpir lo que el usuario está haciendo
                try:
                    if getattr(ui, "muted", False):
                        ui.muted = False
                    _eris_now = globals().get("_current_eris")
                    if _eris_now is not None:
                        _eris_now._open_wake_gate()
                    else:
                        try:
                            ui.set_state("LISTENING")
                        except Exception:
                            pass
                    ui.write_log("SYS: 🎯 ERIS activa. Decime 'Eris, ...'.")
                except Exception:
                    pass

            # A. PyQt Window Shortcut (for local window events)
            local_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Insert), ui._win)
            local_shortcut.activated.connect(on_shortcut_triggered)

            # B. Win32 Native Global Hotkey Hook (for background capture)
            def setup_global_hotkey():
                import ctypes
                from ctypes import wintypes

                user32 = ctypes.windll.user32

                def hotkey_thread():
                    # VK_INSERT = 0x2D. RegisterHotKey and the message loop
                    # must run on the same thread.
                    try:
                        if not user32.RegisterHotKey(None, 99, 0x0000, 0x2D):
                            print("[HOTKEY] Error registering global Insert hotkey.")
                            return
                    except Exception as e:
                        print(f"[HOTKEY] Exception registering global hotkey: {e}")
                        return

                    try:
                        msg = wintypes.MSG()
                        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                            if msg.message == 0x0312 and msg.wParam == 99:  # WM_HOTKEY
                                # This thread has no Qt event loop: QTimer.singleShot
                                # would never fire. Hand the callback to the UI thread.
                                ui._marshal(on_shortcut_triggered)
                    finally:
                        user32.UnregisterHotKey(None, 99)

                threading.Thread(target=hotkey_thread, daemon=True).start()

            if os.name == "nt":
                setup_global_hotkey()
            print("[PATCH] Avengers: Age of Ultron golden aesthetics & Insert global hotkey loaded successfully!")

    except Exception as e:
        print(f"[PATCH] Cosmetics & Shortcut patch failed: {e}")

    def runner():
        import traceback as _tb
        ui.wait_for_api_key()
        eris = ErisLive(ui)
        globals()["_current_eris"] = eris
        try:
            ui._orb_wake_callback = eris._open_wake_gate
        except Exception:
            pass
        try:
            asyncio.run(eris.run())
        except KeyboardInterrupt:
            print("\n🔴 Apagando...")
        except Exception as _fatal:
            # ── Console.log: capture fatal errors ──
            try:
                from core.console_log import log_error
                log_error("main", str(_fatal), traceback.format_exc(), {"fatal": True})
            except Exception:
                pass
            raise
        finally:
            try:
                self_safe = globals().get("_current_eris")
                if self_safe is not None and getattr(self_safe, "_routines_stop", None):
                    self_safe._routines_stop.set()
            except Exception:
                pass
            try:
                from core.neuro_spheres import learn_from_sessions
                result = learn_from_sessions()
                print(f"🧠 Auto-learn: {result.get('created', 0)} nodos nuevos")
            except Exception:
                pass
            _run_post_session_tasks()

    threading.Thread(target=runner, daemon=True).start()
    ui.root.mainloop()
    try:
        _eris = globals().get("_current_eris")
        from core import game_mode
        if _eris is not None:
            result = game_mode.shutdown(
                getattr(_eris, "_game_mode", None),
                getattr(_eris, "_voice_server_start_thread", None),
            )
        else:
            result = game_mode.shutdown()
        print(f"[ERIS] Servicios de GPU detenidos al cerrar: {result}")
    except Exception as _shutdown_error:
        print(f"[ERIS] No pude confirmar el cierre de servicios de GPU: {_shutdown_error}")
    try:
        from core.neuro_spheres import learn_from_sessions
        learn_result = learn_from_sessions()
        print(f"🧠 Auto-learn al cerrar: {learn_result.get('created', 0)} nodos nuevos")
    except Exception:
        pass
    _run_post_session_tasks()

_single_instance_handle = None


def _claim_single_instance() -> bool:
    """Cerrojo: solo una Eris real corriendo.

    Windows: mutex Win32 atómico (sin carrera entre arranques simultáneos).
    Otros SO: lock por PID-file en `memory/instance.lock`.
    Devuelve False si ya hay otra instancia viva.
    """
    global _single_instance_handle
    try:
        from core.single_instance import acquire_single_instance
        handle, already_running = acquire_single_instance()
        if handle is not None:
            # Mantener el handle referenciado durante toda la vida del proceso,
            # si no el mutex se libera y otra instancia podría arrancar.
            _single_instance_handle = handle
            return not already_running
        # ── Fallback no-Windows: PID-file lock ───────────────────────────────
        import os as _os
        lock = Path(__file__).resolve().parent / "memory" / "instance.lock"
        if lock.exists():
            try:
                pid = int(lock.read_text(encoding="utf-8").strip())
            except Exception:
                pid = 0
            if pid > 0:
                try:
                    import psutil as _ps
                    if _ps.pid_exists(pid) and _ps.Process(pid).name().lower().startswith("python"):
                        return False
                except Exception:
                    return False
        lock.write_text(str(_os.getpid()), encoding="utf-8")
        return True
    except Exception:
        return True


if __name__ == "__main__":
    main()
