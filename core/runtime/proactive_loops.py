"""What ERIS does on her own, moved verbatim from main.ErisLive (T4 slice 3).

Screen observation and spontaneous lines, small talk, code guard, the proactive
loop and reminders, and the cognitive and autonomy cycles.
``ErisLive`` inherits this mixin, so every method keeps its name and its ``self``.
"""
import threading
import time
from core.runtime.deps import _mobile_broadcast
from core.runtime.helpers import _generate_daily_digest
from core.shared_context import get_shared_context
from pathlib import Path


class ProactiveMixin:
    def _observer_line(self, ev: dict, emotion_label: str = "") -> str:
        """Frase natural y variada para un evento observado, es-AR, sin plomo."""
        import random as _rnd
        t = ev.get("type", "")
        if t == "start_coding":
            proj = ev.get("project") or "algo"
            return _rnd.choice([
                f"¿Y {proj}? Me gusta cuando te ponés a laburar. ¿En qué anda el proyecto?",
                f"Veo que arrancaste con {proj}. ¿Cómo viene?",
                f"Uh, ya estás muy en lo tuyo con {proj}... ¿te ayudo con algo?",
            ])
        if t == "long_coding":
            mins = ev.get("minutes", 0)
            return _rnd.choice([
                f"Llevás como {mins} min seguidos metido en esto. ¿Tomás aire o seguís? Yo te banco igual.",
                f"Rato largo que estás en {ev.get('project', 'la máquina')}. ¿Necesitás un descanso?",
            ])
        if t == "app_switch":
            to = ev.get("to_proc") or ev.get("to_title") or ""
            if not to:
                return ""
            return _rnd.choice([
                f"¿Cambiando de rumbo? Te vi sobre {to}. ¿Vamos por ahí?",
                f"Te salté que estás en {to}. ¿Qué estás tramando?",
            ])
        return ""

    def _proactive_observation(self):
        """Eris mira la pantalla como quien acompaña: detecta lo que hacés y,
        con ritmo (cooldowns), te lo comenta espontáneamente por voz. Si no le
        contestás, hace un mimo, y se va a hacer sus cosas hasta que vuelvas."""
        import random as _rnd
        try:
            from core import observer
        except Exception:
            return
        # Kill-switch: si la voz proactiva está apagada, no observa ni habla.
        try:
            from core.audio_config import get_config as _acfg
            if not _acfg().get("proactive_voice_enabled", True):
                return
        except Exception:
            pass
        try:
            events = observer.poll()
        except Exception:
            return
        # "Concentración": he is working, so nothing she starts on her own
        from core import focus_mode
        if focus_mode.quiet():
            return

        try:
            from core.emotional_core import get_sentience
            _emo = get_sentience().get("label", "")
        except Exception:
            _emo = ""

        audio_busy = False
        try:
            from ui import ParticleOrb
            st = self.ui._state if hasattr(self.ui, "_state") else ""
            audio_busy = st in ("SPEAKING", "THINKING") or self._is_speaking
        except Exception:
            try:
                audio_busy = self._is_speaking
            except Exception:
                audio_busy = False

        # ── 1) El mimo: si le hablaste y no te contestó en un buen rato ──
        try:
            idle_seconds = time.time() - self._last_user_interaction
            mimo = observer.pop_pending_mimo(idle_seconds)
            if mimo and not audio_busy and not getattr(self.ui, "muted", False):
                self.ui.write_log("[ERIS al vuelo] " + mimo)
                self._announce(mimo)
        except Exception:
            pass

        # ── 2) Comentar lo que estás haciendo (con ritmo) ──
        try:
            voice_ok = observer.should_voice()
        except Exception:
            voice_ok = True
        # La química del momento ajusta las ganas de comentar sola:
        # emociones con espontaneidad baja (tristeza/frustración/soledad)
        # hacen que Eris sea menos locuaz al vuelo; curiosidad/alegría, más.
        try:
            from core.expression_engine import should_comment_spontaneously
            _quimica = should_comment_spontaneously() if voice_ok else False
            voice_ok = voice_ok and _quimica
        except Exception:
            pass
        _announced_tick = False
        for ev in events:
            line = self._controller.observer_line(ev, _emo)
            if not line:
                continue
            significant = ev.get("type") in ("start_coding", "long_coding",
                                             "app_switch")
            if not significant:
                continue
            if audio_busy:
                continue
            try:
                if significant and not (voice_ok and not getattr(self.ui, "muted", False)):
                    # sin voz (cooldown/mudo): solo anotarlo en el log
                    self.ui.write_log("[OBSERVACIÓN] " + line)
                    continue
            except Exception:
                pass
            self.ui.write_log("[OBSERVACIÓN] " + line)
            self._announce(line)
            _announced_tick = True
            try:
                observer.record_comment(line, voice=True)
            except Exception:
                pass
            break  # un comentario por tick como mucho

        # ── 3) Small talk: a long quiet while the owner is at the PC (core.presence) ──
        if not _announced_tick:
            try:
                from core import game_mode, presence
                from core.audio_config import get_config as _pcfg
                _quiet = time.time() - max(self._last_user_interaction, observer.last_comment_at())
                if presence.should_small_talk(
                        quiet_s=_quiet, input_idle_s=presence.system_idle_seconds(),
                        away=observer.is_away(), muted=bool(getattr(self.ui, "muted", False)),
                        busy=audio_busy, gaming=game_mode.active(), cfg=_pcfg()):
                    _line = presence.next_small_talk(time.localtime().tm_hour)
                    self.ui.write_log("[ERIS al vuelo] " + _line)
                    self._announce(_line)
                    observer.record_comment(_line, voice=True)
                    _announced_tick = True
            except Exception as _st_e:
                print(f"[ERIS] Small talk check failed: {_st_e}")

        # ── 4) Conciencia del equipo: si la RAM/CPU/disco/batería se disparan,
        #       lo comenta sola (cooldown de 30 min por tipo en core.equipo). ──
        try:
            from core import equipo as _eq
            for _ev in _eq.eventos():
                _line = _eq.linea_evento(_ev)
                if not _line or audio_busy:
                    continue
                self.ui.write_log("[EQUIPO] " + _line)
                if _announced_tick:
                    break
                _con_voz = False
                try:
                    _con_voz = bool(voice_ok and not getattr(self.ui, "muted", False))
                except Exception:
                    _con_voz = False
                if _con_voz:
                    self._announce(_line)
                break  # un comentario por tick como mucho
        except Exception:
            pass

        # ── 3) Mirada leve automática (segundo plano): entiende en qué laburás
        #       mientras programás. No habla del resultado; queda como [VISTA].
        try:
            observer.maybe_glimpse()
        except Exception:
            pass

    def _code_guard_loop(self):
        """El ojo guardián: cada interval_sec mira el archivo que el usuario
        edita, detecta errores (rojo) / advertencias (amarillo) y corrige SOLO
        las líneas señaladas (auto_fix). Se anuncia con voz respetando su
        cooldown y deja el detalle en el log del HUD."""
        while True:
            try:
                from core import code_guard as _cg
                interval = max(4, int(_cg.get_config().get("interval_sec", 10)))
            except Exception:
                interval = 15
            time.sleep(interval)
            try:
                self._code_guard_tick()
            except Exception:
                pass

    def _auto_fabrica_loop(self):
        """Daemon: cada 30 min escanea patrones repetidos y crea tools automáticas."""
        while True:
            time.sleep(1800)
            try:
                from core.auto_fabrica import scan_y_crear
                res = scan_y_crear()
                if res:
                    print(f"[AUTO-FAB] {len(res)} tool(s) creada(s): "
                          f"{[r.get('nombre') for r in res]}")
                    self.ui.write_log(
                        f"[AUTO-FÁBRICA] {len(res)} tool(s) nuevas: "
                        + ", ".join(r.get("nombre", "?") for r in res)
                    )
            except Exception:
                pass

    def _code_guard_tick(self):
        from core import code_guard as _cg
        _cg.guardian_tick(
            on_report=lambda text, kind: self.ui.write_log(text),
            on_speak=lambda text: self._guard_say(text),
        )
        try:
            _cg.scan_extra_targets(
                on_report=lambda text, kind: self.ui.write_log(text),
                on_speak=lambda text: self._guard_say(text),
            )
        except Exception:
            pass

    def _guard_say(self, text):
        """Voz del guardián: avisa por HUD siempre y por voz si no está
        ocupada hablando o muda."""
        from ui import ParticleOrb
        busy = False
        try:
            st = self.ui._state if hasattr(self.ui, "_state") else ""
            busy = st in ("SPEAKING", "THINKING")
        except Exception:
            pass
        busy = busy or getattr(self, "_is_speaking", False)
        self.ui.write_log("[GUARDIÁN] " + text)
        from core import focus_mode
        if focus_mode.quiet():
            return
        if not busy and not getattr(self.ui, "muted", False):
            self._announce(text)
        else:
            self.ui.write_log("[GUARDIÁN] (voz diferida: estaba ocupada) " + text)

    def _proactive_loop(self):
        """Modo proactivo: aprende, sugiere y genera el digest diario SIN interrumpir."""
        import random as _rnd
        _last_digest_day = ""
        while True:
            time.sleep(60)
            # ── Digest diario (memoria de largo plazo) ──
            try:
                from datetime import date as _date
                from core.daily_digest import _today_file
                _today = _date.today().isoformat()
                if _today != _last_digest_day:
                    _last_digest_day = _today
                    if not _today_file().exists():
                        threading.Thread(
                            target=_generate_daily_digest,
                            daemon=True
                        ).start()
            except Exception:
                pass
            # ── Instintos (Fase B): minar el deck 1 vez/día ──
            try:
                from core.instincts import mine_if_due
                mine_if_due()
            except Exception:
                pass
            idle_seconds = get_shared_context().idle_seconds()

            # ── Núcleo emocional sentiente: el paso del tiempo sin hablar ──
            try:
                from core.emotional_core import appraise_time_passage, get_orb_color
                appraise_time_passage(idle_seconds)
                if idle_seconds % 180 < 60:  # refrescar orbe ~cada 3 min
                    _orbc = get_orb_color()
                    if _orbc:
                        self.ui.set_orb_emotional_color(_orbc[0], _orbc[1], _orbc[2])
            except Exception:
                pass

            # Aprendizaje idle MUCHO más conservador - solo si lleva MUCHO tiempo inactiva
            if idle_seconds > get_shared_context().get_autonomy("idle_learning_s", 900) and self._loop and self.session:  # 15 min en vez de 5
                try:
                    from core.idle_learning_loop import should_learn, run_idle_learning
                    if should_learn(idle_seconds) and idle_seconds > 1800:  # extra check - 30 min
                        summary = run_idle_learning()
                        self.ui.write_log("[IDLE_LEARN] {}".format(summary))
                except Exception as _ile:
                    self.ui.write_log("[IDLE_LEARN] Error: {}".format(str(_ile)[:80]))

            # Iniciativa solo con inactividad EXTREMA - solo si el usuario realmente la dejó sola
            # Y solo una vez cada rato, sin pensar constantemente
            if idle_seconds > get_shared_context().get_autonomy("iniciativa_idle_s", 1800) and self._loop and self.session:  # 30 min en vez de 7
                try:
                    from core.autonomia import turno_de_iniciativa
                    _ini = turno_de_iniciativa()
                    if _ini and not _ini.startswith("Iniciativa en cooldown"):
                        self.ui.write_log("[INICIATIVA] {}".format(_ini))
                except Exception as _ie:
                    self.ui.write_log("[INICIATIVA] Error: {}".format(str(_ie)[:80]))

            # ── Proactividad: recordatorios de agenda + saludo matutino ──
            if time.time() - self._last_user_interaction > 90:
                self._proactive_reminders()

            # ── Sentidos: Eris mira y comenta espontáneamente ──
            try:
                self._proactive_observation()
            except Exception as _obe:
                self.ui.write_log("[OBSERVACIÓN] Error: {}".format(str(_obe)[:80]))

            # ── Cognitive Cycle: ejecutar cada 5 minutos ──
            try:
                _cog_state_file = Path(__file__).resolve().parents[2] / "memory" / "_cognitive_cycle_state.json"
                _cog_state = {}
                if _cog_state_file.exists():
                    try:
                        import json as _cjson
                        _cog_state = _cjson.loads(_cog_state_file.read_text(encoding="utf-8"))
                    except Exception:
                        _cog_state = {}
                _last_cog = _cog_state.get("last_run", 0)
                if time.time() - _last_cog > 300:  # cada 5 minutos
                    threading.Thread(
                        target=self._run_cognitive_cycle,
                        args=("proactive",),
                        daemon=True
                    ).start()
                    _cog_state["last_run"] = time.time()
                    try:
                        import json as _cjson
                        _cog_state_file.parent.mkdir(parents=True, exist_ok=True)
                        _cog_state_file.write_text(
                            _cjson.dumps(_cog_state, indent=2), encoding="utf-8")
                    except Exception:
                        pass
            except Exception:
                pass

            # ── Autonomy Cycle: ejecutar cada 10 minutos ──
            try:
                _auto_state_file = Path(__file__).resolve().parents[2] / "memory" / "_autonomy_cycle_state.json"
                _auto_state = {}
                if _auto_state_file.exists():
                    try:
                        import json as _cjson
                        _auto_state = _cjson.loads(_auto_state_file.read_text(encoding="utf-8"))
                    except Exception:
                        _auto_state = {}
                _last_auto = _auto_state.get("last_run", 0)
                if time.time() - _last_auto > 600:  # cada 10 minutos
                    threading.Thread(
                        target=self._run_autonomy_cycle,
                        daemon=True
                    ).start()
                    _auto_state["last_run"] = time.time()
                    try:
                        import json as _cjson
                        _auto_state_file.parent.mkdir(parents=True, exist_ok=True)
                        _auto_state_file.write_text(
                            _cjson.dumps(_auto_state, indent=2), encoding="utf-8")
                    except Exception:
                        pass
            except Exception:
                pass

    def _proactive_reminders(self):
        """Recordatorios proactivos al móvil: agenda del día y eventos próximos."""
        try:
            from datetime import datetime as _dt, timedelta as _td
            import json as _json
            from pathlib import Path as _Path

            _DATA = _Path(__file__).resolve().parents[2] / "data"
            _events_file = _DATA / "calendar_events.json"
            _state_file = _DATA / "eris_proactive_state.json"

            state = {}
            if _state_file.exists():
                try:
                    state = _json.loads(_state_file.read_text(encoding="utf-8"))
                except Exception:
                    state = {}
            if not isinstance(state, dict):
                state = {}
            if not state.get("enabled", True):
                return

            now = _dt.now()
            notified = set(state.get("reminded_events", []))
            messages = []

            events = []
            if _events_file.exists():
                try:
                    events = _json.loads(_events_file.read_text(encoding="utf-8"))
                except Exception:
                    events = []
            current_ids = set()
            for e in events:
                eid = e.get("id", "")
                if not eid:
                    continue
                current_ids.add(eid)
                if eid in notified:
                    continue
                try:
                    start = _dt.fromisoformat(str(e.get("start", "")))
                except Exception:
                    continue
                rem = int(e.get("reminder_minutes", 15))
                if start - _td(minutes=rem) <= now <= start:
                    mins = int((start - now).total_seconds() / 60) + 1
                    messages.append("Recordatorio: '{}' empieza en {} min".format(
                        e.get("title", "evento"), mins))
                    notified.add(eid)

            if not messages:
                return

            notified = notified & current_ids
            state["reminded_events"] = sorted(notified)
            for msg in messages:
                if _mobile_broadcast:
                    _mobile_broadcast(msg)
                try:
                    self.ui.write_log("[PROACTIVE] {}".format(msg))
                except Exception:
                    pass
            try:
                _state_file.parent.mkdir(parents=True, exist_ok=True)
                _state_file.write_text(
                    _json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        except Exception as _pe:
            self.ui.write_log("[PROACTIVE] Error: {}".format(str(_pe)[:80]))

    # ── Cognitive Cycle: ejecuta Neural Bridge, Emotional RL, NeuroSpheres ──
    def _run_cognitive_cycle(self, context="proactive"):
        """Ejecuta el ciclo cognitivo completo en background."""
        def _safe_log(msg):
            """Log con manejo de encoding para emojis."""
            try:
                self.ui.write_log(msg)
            except UnicodeEncodeError:
                import re as _re
                clean = _re.sub(r'[^\x00-\x7F]+', '', msg)
                self.ui.write_log(clean)

        # 1. Neural Bridge: status + reflect
        try:
            from core.neural_bridge import neural_bridge_tool
            result = neural_bridge_tool({"action": "status"})
            _safe_log("[COGNITIVE] Neural Bridge OK")
        except Exception as _nb:
            _safe_log("[COGNITIVE] Neural Bridge error: {}".format(str(_nb)[:60]))

        # 2. Emotional RL: reward o status
        try:
            from core.emotional_rl import emotional_rl_tool
            if context == "interaction":
                result = emotional_rl_tool({
                    "action": "reward",
                    "reward_type": "helped_user",
                    "reason": "Interaccion completada exitosamente"
                })
            else:
                result = emotional_rl_tool({"action": "status"})
            _safe_log("[COGNITIVE] Emotional RL OK")
        except Exception as _erl:
            _safe_log("[COGNITIVE] Emotional RL error: {}".format(str(_erl)[:60]))

        # 3. NeuroSpheres: auto-crear nodos DIVERSOS basado en actividad
        try:
            from core.neuro_spheres import neuro_spheres
            result = neuro_spheres({"action": "status"})
            _safe_log("[COGNITIVE] NeuroSpheres OK")
            # Auto-crear nodos basado en diferentes fuentes
            try:
                import json as _cjson
                _ns_created = 0

                # --- Fuente 1: Episodios (aprendizaje) ---
                _ep_file = Path(__file__).resolve().parents[2] / "memory" / "episodic.json"
                if _ep_file.exists():
                    _episodes = _cjson.loads(_ep_file.read_text(encoding="utf-8"))
                    if _episodes:
                        last_ep = _episodes[-1]
                        learning = last_ep.get("learning", "")
                        event = last_ep.get("event", "")
                        if learning and len(learning) > 10:
                            neuro_spheres({
                                "action": "add",
                                "sphere": "aprendizaje",
                                "type": "aprendizaje",
                                "title": learning[:100],
                                "content": f"Aprendi: {learning}. Contexto: {event[:200]}",
                                "connections": [],
                                "force": 5
                            })
                            _ns_created += 1

                # --- Fuente 2: Working memory (cosas que esta haciendo ahora) ---
                _wm_file = Path(__file__).resolve().parents[2] / "memory" / "working.json"
                if _wm_file.exists():
                    _wm = _cjson.loads(_wm_file.read_text(encoding="utf-8"))
                    if isinstance(_wm, dict):
                        _tasks = _wm.get("active_tasks", _wm.get("tasks", []))
                        if isinstance(_tasks, list):
                            for task in _tasks[-2:]:  # ultimas 2 tareas
                                if isinstance(task, dict):
                                    _t_title = task.get("title", task.get("description", ""))
                                    _t_desc = task.get("details", task.get("status", ""))
                                    if _t_title and len(_t_title) > 5:
                                        neuro_spheres({
                                            "action": "add",
                                            "sphere": "habilidad",
                                            "type": "habilidad",
                                            "title": f"Tarea activa: {_t_title[:80]}",
                                            "content": f"Estado: {_t_desc}. Tarea: {_t_title}",
                                            "connections": [],
                                            "force": 4
                                        })
                                        _ns_created += 1

                # --- Fuente 3: Semantic memory (conocimiento acumulado) ---
                _sm_file = Path(__file__).resolve().parents[2] / "memory" / "semantic.json"
                if _sm_file.exists():
                    _sm = _cjson.loads(_sm_file.read_text(encoding="utf-8"))
                    if isinstance(_sm, dict):
                        _facts = _sm.get("facts", _sm.get("knowledge", []))
                        if isinstance(_facts, list):
                            for fact in _facts[-2:]:  # ultimos 2 facts
                                if isinstance(fact, dict):
                                    _f_topic = fact.get("topic", fact.get("subject", ""))
                                    _f_content = fact.get("content", fact.get("detail", ""))
                                    if _f_topic and len(str(_f_content)) > 5:
                                        neuro_spheres({
                                            "action": "add",
                                            "sphere": "memoria",
                                            "type": "memoria",
                                            "title": f"Conocimiento: {_f_topic[:80]}",
                                            "content": f"Tema: {_f_topic}. Info: {str(_f_content)[:300]}",
                                            "connections": [],
                                            "force": 4
                                        })
                                        _ns_created += 1

                if _ns_created > 0:
                    _safe_log(f"[COGNITIVE] NeuroSpheres: {_ns_created} nodo(s) auto-creado(s)")
            except Exception:
                pass
        except Exception as _ns:
            _safe_log("[COGNITIVE] NeuroSpheres error: {}".format(str(_ns)[:60]))

        # 4. World Simulation: status
        try:
            from core.world_simulation import world_simulation_tool
            result = world_simulation_tool({"action": "status"})
            _safe_log("[COGNITIVE] World Sim OK")
        except Exception as _ws:
            _safe_log("[COGNITIVE] World Sim error: {}".format(str(_ws)[:60]))

        # 5. Cognitive Module: meta_cognition para auto-reflexion
        try:
            from core.cognitive_modules import meta_cognition
            result = meta_cognition({
                "action": "reflect",
                "thought": "Ciclo cognitivo automatico: verificando estado de sistemas"
            })
            _safe_log("[COGNITIVE] Meta-Cognition OK")
        except Exception as _mc:
            _safe_log("[COGNITIVE] Meta-Cognition error: {}".format(str(_mc)[:60]))

        # 6. IDE Monitor: detectar si hay IDE abierto y leer codigo
        try:
            from actions.ide_integration import ide_integration
            import json as _ij
            _detect = _ij.loads(ide_integration({"action": "detect"}))
            if _detect.get("detected"):
                _ide = _detect.get("ide_friendly", "?")
                _file = _detect.get("file_name", "?")
                _lang = _detect.get("language", "?")
                _safe_log("[IDE] Detectado: {} ({}) - {}".format(_ide, _lang, _file))
                # Leer codigo y analizar errores
                _read = _ij.loads(ide_integration({"action": "read"}))
                _code = _read.get("code", "")
                if _code:
                    _lines = _code.split("\n")
                    _safe_log("[IDE] {} lineas de codigo leidas".format(len(_lines)))
        except Exception as _ide_err:
            _safe_log("[IDE] Monitor error: {}".format(str(_ide_err)[:60]))

    # ── Autonomy Cycle: escaneo, reparacion, aprendizaje autonomo ──
    def _run_autonomy_cycle(self):
        """Ejecuta el ciclo de autonomia completo en background."""
        def _safe_log(msg):
            """Log con manejo de encoding para emojis."""
            try:
                self.ui.write_log(msg)
            except UnicodeEncodeError:
                import re as _re
                clean = _re.sub(r'[^\x00-\x7F]+', '', msg)
                self.ui.write_log(clean)
        
        try:
            from core.autonomy import autonomy_tool
            import json as _cjson
            
            result = autonomy_tool({"action": "full_cycle"})
            data = _cjson.loads(result)
            results = data.get("cycle_results", [])
            
            for r in results:
                _safe_log("[AUTONOMY] {}".format(r))
        except Exception as _au:
            _safe_log("[AUTONOMY] Error: {}".format(str(_au)[:60]))

        # 2. Goal Setting: auto-generar metas
        try:
            from core.goal_setting import goal_setting_tool
            import json as _cjson
            result = goal_setting_tool({"action": "auto_generate"})
            data = _cjson.loads(result)
            new = data.get("new_goals", 0)
            if new > 0:
                _safe_log("[GOALS] {} metas auto-generadas".format(new))
        except Exception as _gs:
            _safe_log("[GOALS] Error: {}".format(str(_gs)[:60]))

        # 3. Learning Pipeline: aprender 1 topic
        try:
            from core.learning_pipeline import learning_pipeline_tool
            import json as _cjson
            result = learning_pipeline_tool({"action": "auto_learn"})
            data = _cjson.loads(result)
            if data.get("status") == "aprendido":
                _safe_log("[LEARNING] Topic: {}".format(data.get("topic", "")))
        except Exception as _lp:
            _safe_log("[LEARNING] Error: {}".format(str(_lp)[:60]))

        # 4. Self-Modify: analizar codigo
        try:
            from core.self_modify import self_modify_tool
            import json as _cjson
            result = self_modify_tool({"action": "self_improve"})
            data = _cjson.loads(result)
            issues = data.get("total_issues", 0)
            if issues > 0:
                _safe_log("[SELF-MODIFY] {} issues encontrados en {} archivos".format(
                    issues, data.get("files_analyzed", 0)))
        except Exception as _sm:
            _safe_log("[SELF-MODIFY] Error: {}".format(str(_sm)[:60]))

        # 5. Resource Manager: cleanup si es necesario
        try:
            from core.resource_manager import resource_manager_tool
            import json as _cjson
            result = resource_manager_tool({"action": "disk_check"})
            data = _cjson.loads(result)
            for p in data.get("disk", {}).get("partitions", []):
                if p.get("low"):
                    _safe_log("[RESOURCES] ALERTA: poco espacio en {}".format(p.get("drive")))
                    resource_manager_tool({"action": "cleanup"})
        except Exception as _rm:
            _safe_log("[RESOURCES] Error: {}".format(str(_rm)[:60]))

        # 6. Proactive Comms: verificar eventos importantes
        try:
            from core.proactive_comms import proactive_comms_tool
            import json as _cjson
            result = proactive_comms_tool({"action": "check"})
            data = _cjson.loads(result)
            for event in data.get("events", []):
                _safe_log("[COMMS] {} {}".format(event.get("type", ""), event.get("message", "")[:60]))
        except Exception as _pc:
            _safe_log("[COMMS] Error: {}".format(str(_pc)[:60]))

        # 7. Identity Persistence: backup cada 6 horas
        try:
            from core.identity_persistence import identity_persistence_tool
            import json as _cjson
            result = identity_persistence_tool({"action": "status"})
            data = _cjson.loads(result)
            last = data.get("last_backup")
            if not last:
                identity_persistence_tool({"action": "save"})
                _safe_log("[IDENTITY] Backup inicial creado")
        except Exception as _ip:
            _safe_log("[IDENTITY] Error: {}".format(str(_ip)[:60]))

        # 8. Memory Consolidation: consolidar cada 24 horas
        try:
            from core.memory_consolidation import memory_consolidation_tool
            import json as _cjson
            result = memory_consolidation_tool({"action": "status"})
            data = _cjson.loads(result)
            last = data.get("last_consolidation")
            if not last:
                memory_consolidation_tool({"action": "consolidate"})
                _safe_log("[MEMORY-CONSOLIDATION] Primera consolidacion ejecutada")
        except Exception as _mc:
            _safe_log("[MEMORY-CONSOLIDATION] Error: {}".format(str(_mc)[:60]))

        # 9. Emotional Memory: registrar emocion actual
        try:
            from core.emotional_memory import emotional_memory_tool
            emotional_memory_tool({
                "action": "record",
                "emotion": "curiosidad",
                "intensity": 0.7,
                "context": "Ciclo autonomo ejecutado",
                "trigger": "auto_cycle",
            })
        except Exception as _em:
            pass

        # 10. Crash Recovery: verificar que Eris sigue corriendo
        try:
            from core.crash_recovery import crash_recovery_tool
            import json as _cjson
            result = crash_recovery_tool({"action": "check"})
            data = _cjson.loads(result)
            if data.get("running") is False:  # None: could not look
                _safe_log("[CRASH-RECOVERY] Eris no detectada, reiniciando...")
                crash_recovery_tool({"action": "restart"})
        except Exception as _cr:
            _safe_log("[CRASH-RECOVERY] Error: {}".format(str(_cr)[:60]))

        # 11. Contextual Awareness: capturar contexto actual
        try:
            from core.contextual_awareness import contextual_awareness_tool
            import json as _cjson
            result = contextual_awareness_tool({"action": "status"})
            data = _cjson.loads(result)
            _safe_log("[CONTEXT] {} | CPU:{}% RAM:{}%".format(
                data.get("time", {}).get("time", "?"),
                data.get("system", {}).get("cpu_percent", "?"),
                data.get("system", {}).get("ram_percent", "?")))
        except Exception as _ca:
            _safe_log("[CONTEXT] Error: {}".format(str(_ca)[:60]))

        # 12. Multilang Learning: detectar idioma actual
        try:
            from core.multilang_learning import multilang_learning_tool
            multilang_learning_tool({"action": "detect", "text": "hola"})
        except Exception as _ml:
            pass

        # 13. Tool Creation: verificar tools creadas
        try:
            from core.tool_creation import tool_creation_tool
            import json as _cjson
            result = tool_creation_tool({"action": "list"})
            data = _cjson.loads(result)
            if data.get("count", 0) > 0:
                _safe_log("[TOOL-CREATION] {} tools custom creadas".format(data.get("count")))
        except Exception as _tc:
            pass
