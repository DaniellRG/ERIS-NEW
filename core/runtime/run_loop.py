"""The ERIS session loop, moved verbatim from main.ErisLive.run (T4 slice 5).

Picks the voice pipeline (cascade or Gemini Live), connects, runs the audio
tasks and reconnects on failure.
``ErisLive`` inherits this mixin, so ``run`` keeps its name and its ``self``.
"""
import asyncio
import json
import time
import traceback
from core.audio_config import LIVE_MODEL
from core.audio_config import get_api_key
from core.logging_setup import API_CONFIG_PATH
from core.runtime.deps import _ollama_check
from core.runtime.deps import _start_vision_guardian
from core.runtime.deps import already_briefed_today
from google import genai
from pathlib import Path


class RunLoopMixin:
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
                                (Path(__file__).resolve().parents[2] / "config" / "api_keys.json")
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
