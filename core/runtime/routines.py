"""Background routines of ERIS, moved verbatim from main.ErisLive (T4 slice 3).

Auto-continuation of multi-step tasks, the sub-agent and routine loops, live
config reload and the reconnect/health watchers.
``ErisLive`` inherits this mixin, so every method keeps its name and its ``self``.
"""
import asyncio
import core.audio_config as _audio_cfg
import json
import threading
import time
from core.logging_setup import API_CONFIG_PATH
from core.runtime.helpers import _AUTO_CONT_COOLDOWN_S
from core.runtime.helpers import _AUTO_CONT_DONE_MARKER
from core.runtime.helpers import _AUTO_CONT_INTENT_MARKERS
from core.runtime.helpers import _AUTO_CONT_MAX_STEPS
from core.runtime.helpers import _AUTO_CONT_TASK_VERBS
from core.shared_context import get_shared_context


class RoutinesMixin:
    def _arm_auto_continue(self, prompt: str):
        """Activa el modo de avance automático si el pedido parece una tarea
        multi-paso (crear/instalar/investigar/hacer algo con tools)."""
        if not prompt:
            return
        low = prompt.lower()
        if not any(v in low for v in _AUTO_CONT_TASK_VERBS):
            return
        if self._is_end_conversation(prompt):
            return
        self._auto_cont_on = True
        self._auto_cont_steps = 0
        self._auto_cont_last_ts = 0.0
        self._active_task = prompt[:300]
        self.ui.write_log(f"SYS: 🚀 Modo autónomo activado ({prompt[:60]}...)")
        print(f"[ERIS] 🚀 Auto-continuación armada: {prompt[:80]}")

    async def _maybe_push_auto_continue(self, last_response: str):
        """Tras un turno, si Eris usó tools y NO declaró TAREA COMPLETA, le
        inyecta un avance silencioso para que siga sola (sin que el usuario
        tenga que decir 'dale')."""
        try:
            if not self._auto_cont_on:
                return
            # ⛔ Anti-bucle: si esta respuesta es idéntica a una reciente ya
            #    registrada (≥2 copias = Eris repite lo mismo), es un bucle
            #    típico de LLM degradado (cuota agotada / sin fallback) →
            #    cortar la auto-continuación en vez de empujarla a seguir
            #    repitiendo el mismo texto indefinidamente. (remember_reply
            #    corre ANTES que este chequeo, por eso el umbral ≥2: en el
            #    turno 1 la respuesta recién guardada cuenta 1 = ella misma.)
            try:
                from core import repetition_guard as _rg
                _cur = (last_response or "").strip()
                if len(_cur) >= 20:
                    _dupes = sum(
                        1 for r in _rg.recent_replies()
                        if (r or "").strip() == _cur
                    )
                    if _dupes >= 2:
                        self._auto_cont_on = False
                        self._auto_cont_steps = 0
                        self.ui.write_log(
                            "SYS: ⛔ Misma respuesta repetida — auto-continuación "
                            "detenida (posible LLM degradado/cuota agotada)."
                        )
                        print("[ERIS] ⛔ Auto-continuación detenida: misma respuesta "
                              f"repetida {_dupes}x (bucle anti-repetición)")
                        return
            except Exception:
                pass
            # Si ya declaró que terminó toda la tarea → apagar el modo.
            if _AUTO_CONT_DONE_MARKER in last_response.upper():
                self._auto_cont_on = False
                self._auto_cont_steps = 0
                self.ui.write_log("SYS: ✅ Tarea completada por Eris (auto-continuación fuera).")
                print("[ERIS] ✅ TAREA COMPLETA detectada — auto-continuación apagada")
                return
            # Sombrero: solo avanza si el turno realmente hizo trabajo (tools) o
            # si Eris dejó claro que va a seguir con la tarea.
            if not self._auto_cont_turn_used_tools and not any(
                    m in last_response.lower() for m in _AUTO_CONT_INTENT_MARKERS):
                return
            _max_steps = int(get_shared_context().get_autonomy("auto_cont_max_steps", _AUTO_CONT_MAX_STEPS))
            _cooldown = float(get_shared_context().get_autonomy("auto_cont_cooldown_s", _AUTO_CONT_COOLDOWN_S))
            if self._auto_cont_steps >= _max_steps:
                self._auto_cont_on = False
                self.ui.write_log(f"SYS: ⚠️ Tope de {_max_steps} avances — freno a pedirte.")
                return
            now = time.time()
            if now - self._auto_cont_last_ts < _cooldown:
                return
            if not self.session or not self._loop:
                return
            self._auto_cont_steps += 1
            self._auto_cont_last_ts = now
            nudge = (
                "[AUTO-CONTINUACIÓN] Seguí trabajando SOLA la tarea que te pidió "
                "el usuario, sin esperar su confirmación. Contame con una frase "
                "corta y en voz vivaz qué acabas de hacer y cuál es el próximo paso "
                "(por ejemplo 'creé el archivo, ahora lo pruebo'), y seguí de "
                "inmediato con la herramienta que corresponda: escribí, ejecutá, "
                "probá, verificá. Cuando estés segura de que TODO termina y quedó "
                "VERIFICADO (compilá/ejecutá/probá el resultado, idealmente con "
                "`mission action=verify` antes de declarar listo), recién ahí "
                f"respondé exactamente: '{_AUTO_CONT_DONE_MARKER}'. No digas "
                "'dale' ni preguntes si seguir."
            )
            self._auto_cont_turn_used_tools = False
            self.ui.write_log(f"SYS: 🤖 Avance automático #{self._auto_cont_steps} (sigo sola)...")
            print(f"[ERIS] 🤖 Auto-continuación push #{self._auto_cont_steps}")
            # Deja terminar el TTS del turno anterior antes de mover ficha.
            await asyncio.sleep(2.0)
            await self.session.send_realtime_input(text=nudge)
        except Exception as e:
            print(f"[ERIS] ❌ auto-continue push: {e}")

    def _sub_agents_loop(self):
        """Hilo daemon: SOLO despacha cuando hay tareas reales en cola.
        No piensa constantemente. Se activa únicamente al haber trabajo."""
        _idle_count = 0
        while not self._subagents_stop.is_set():
            try:
                # Espera más larga si no hay trabajo
                for _ in range(60):  # 60s por defecto
                    if self._subagents_stop.wait(1.0):
                        return
                try:
                    from core.sub_agents import get_sub_agent_registry, SubAgentStatus
                    from core.sub_agent_crew import dispatch_to_sub_agent
                    reg = get_sub_agent_registry()
                except Exception:
                    continue
                requeued = 0
                try:
                    requeued = reg.requeue_stuck_tasks()
                    if requeued:
                        print(f"[ERIS] 🤖 {requeued} tarea(s) trabada(s) re-encoladas")
                        _idle_count = 0
                except Exception:
                    pass
                pending = reg.get_pending_tasks()
                if not pending:
                    _idle_count += 1
                    # Si lleva mucho tiempo sin nada, dormir aún más
                    if _idle_count >= 5:
                        # 5 minutos extra sin hacer nada
                        for _ in range(300):
                            if self._subagents_stop.wait(1.0):
                                return
                        _idle_count = 0
                    continue
                _idle_count = 0
                for task in pending[:1]:  # Solo 1 a la vez, más conservador
                    try:
                        tid = task.id
                        self.ui.write_log(f"SYS: 🤖 Tripulación → {task.agent_key}: {task.description[:60]}")
                        reg.update_task_status(tid, SubAgentStatus.WORKING)
                        try:
                            out = dispatch_to_sub_agent(task.agent_key, task.params)
                            reg.update_task_status(tid, SubAgentStatus.DONE, result=str(out))
                            print(f"[ERIS] 🤖 {task.agent_key} → {str(out)[:80]}")
                        except Exception as _ea:
                            reg.update_task_status(tid, SubAgentStatus.ERROR, error=str(_ea))
                            print(f"[ERIS] 🤖 sub-agente {task.agent_key}: {_ea}")
                    except Exception as _sa:
                        print(f"[ERIS] 🤖 tripulación loop: {_sa}")
            except Exception as _sa:
                print(f"[ERIS] 🤖 tripulación loop: {_sa}")

    def _routines_loop(self):
        """Hilo daemon: cada 30s revisa cron_scheduler y ejecuta los jobs vencidos
        inyectando su comando en la sesión live (sin armar auto-continuación)."""
        while not self._routines_stop.is_set():
            try:
                for _ in range(30):
                    if self._routines_stop.wait(1.0):
                        return
                if self._wake_gate_open and self.session and self._loop:
                    due = self._routines_check_due()
                    for job in due:
                        name = job.get("name", "?")
                        command = job.get("command", "")
                        if not command:
                            continue
                        prefix = "[AUTO]"
                        self.ui.write_log(f"SYS: 🔁 Rutina '{name}' → {command[:60]}")
                        print(f"[ERIS] 🔁 Ejecutando rutina '{name}': {command[:60]}")
                        # Ejecutar dentro del loop async para respetar la sesión.
                        self._loop.call_soon_threadsafe(
                            self._inject_routine, name, f"{prefix} {command}"
                        )
                        try:
                            from core.cron_scheduler import cron_scheduler_tool
                            cron_scheduler_tool({"action": "execute", "name": name})
                        except Exception:
                            pass
            except Exception as _re:
                print(f"[ERIS] 🔁 rutinas loop: {_re}")

    def _inject_routine(self, name: str, text: str):
        """Marca el job como ejecutado e inyecta su comando en la sesión viva."""
        try:
            if self.session:
                fut = self.session.send_realtime_input(text=text)
                asyncio.ensure_future(fut)
        except Exception as _re2:
            print(f"[ERIS] 🔁 inyectar rutina {name}: {_re2}")

    def _routines_check_due(self) -> list[dict]:
        """Jobs vencidos desde cron_scheduler (action=check_due)."""
        try:
            import json as _json
            from core.cron_scheduler import cron_scheduler_tool
            raw = cron_scheduler_tool({"action": "check_due"})
            parsed = _json.loads(raw)
            return parsed.get("due", [])
        except Exception:
            return []

    def _apply_config(self, cfg: dict):
        """Called from UI thread when user saves settings. Triggers session reconnect."""
        _audio_cfg._cached_api_key = None  # Invalidate cached key so new one is loaded on reconnect
        self._mic_threshold = None  # Force re-read mic sensitivity on next callback
        self._connect_body()  # the floating visual may have changed
        # Apply voice mode change
        try:
            new_vm = cfg.get("voice_mode", "cloud").lower()
            if new_vm in ("cloud", "local"):
                self._voice_mode = new_vm
                print(f"[ERIS] ⚙️ Voice mode changed to: {new_vm}")
        except Exception:
            pass
        # Apply TTS backend change
        try:
            if self._offline_pipeline:
                new_backend = cfg.get("tts_backend", "sapi")
                if new_backend == "gemini":
                    new_backend = "edge"
                if new_backend == "qwen_clone":
                    from core import voice_clone_client
                    threading.Thread(target=voice_clone_client.ensure_server, daemon=True).start()
                self._offline_pipeline.set_tts_backend(new_backend)
                print(f"[ERIS] ⚙️ TTS backend changed to: {new_backend}")
        except Exception as _tts_e:
            print(f"[ERIS] TTS backend update error: {_tts_e}")
        # Re-read activación por nombre desde config
        try:
            _wc = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
            self._wake_mode = bool(_wc.get("wake_word_mode", True))
        except Exception:
            pass
        print("[ERIS] ⚙️ Config actualizada — reconectando sesión...")
        self.ui.write_log("SYS: Aplicando nueva configuración...")
        if self._reconnect_event and self._loop:
            self._loop.call_soon_threadsafe(self._reconnect_event.set)

    async def _watch_reconnect(self):
        """Task that triggers a graceful reconnect when config changes."""
        if self._reconnect_event:
            await self._reconnect_event.wait()
            raise RuntimeError("Config changed — reconnect requested")

    async def _resilient_health_loop(self):
        """Periodic health check: voice pipeline recovery + stale task cleanup."""
        while True:
            await asyncio.sleep(120)  # Check every 120 seconds
            try:
                # Voice pipeline health check
                if self._offline_pipeline and self._fallback_mode:
                    if not self._offline_pipeline.check_health():
                        print("[RESILIENT] 🔄 Voice pipeline unhealthy — auto-restarting...")
                        self._offline_pipeline.auto_restart()
                # Stale task cleanup
                from core.resilient import get_manager
                _rm = get_manager()
                _rm.cleanup_stale()
            except Exception as e:
                print(f"[RESILIENT] Health loop error: {e}")
