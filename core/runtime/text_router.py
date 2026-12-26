"""How ERIS answers a typed or spoken turn, moved verbatim from main.ErisLive (T4 slice 2).

Chat memory and history, text commands, agent handoff, fallback chat, the
Gemini text brain, audio/image/document files and phrase triggers.
``ErisLive`` inherits this mixin, so every method keeps its name and its ``self``.
"""
import asyncio
import json
import os
import re
import threading
import time
import traceback
from core.audio_config import get_api_key
from core.logging_setup import BASE_DIR
from core.runtime.deps import _eg_on_user_msg
from core.runtime.deps import _mobile_broadcast
from core.runtime.deps import _ollama_chat
from core.runtime.deps import _rules_run_action
from core.runtime.deps import check_phrase_triggers
from core.runtime.deps import convo_log
from core.runtime.deps import eye_tracking
from core.runtime.deps import micro_movement
from core.runtime.deps import react_to_user_interaction
from core.runtime.deps import routine_gamify
from core.runtime.deps import task_simplify
from core.runtime.helpers import _AUTO_CONT_DONE_MARKER
from core.runtime.helpers import _TOOL_RESULT_MAX_CHARS
from core.runtime.helpers import _looks_like_action_request
from core.runtime.helpers import _looks_like_domain_query
from core.shared_context import get_shared_context
from core.tool_dispatcher import TOOL_EXECUTOR
from google import genai
from google.genai import types
from pathlib import Path


class TextRouterMixin:
    def _remember(self, text: str, cap: int = 24, max_len: int = 600):
        """Acumula interacciones recientes para reinyectarlas al reconectar.
        Cuando el ventana se llena, lo que se descarta se comprime en un
        resumen de sesión largo que también se reinyecta (no se pierde el hilo).
        Cap aumentado de 12→24 y max_len de 400→600 para preservar más contexto
        durante reconexiones (fix: Eris olvidaba tareas al reconectar)."""
        try:
            text = str(text).strip()
            if not text:
                return
            # Fase B: aprender de correcciones del usuario (instintos con
            # confianza). Es aditivo, no toca personalidad ni audio.
            if text.startswith("Usuario: "):
                try:
                    from core.instincts import observe_user_message
                    _last_eris = ""
                    for _it in reversed(self._convo_ctx):
                        if str(_it).startswith("ERIS: "):
                            _last_eris = str(_it)
                            break
                    _project = getattr(self._shared, "project_root", None)
                    observe_user_message(
                        text, last_response=_last_eris, project=_project
                    )
                except Exception:
                    pass
            if len(text) > max_len:
                text = text[:max_len] + "…"
            self._convo_ctx.append(text)
            if len(self._convo_ctx) > cap:
                dropped = self._convo_ctx[:len(self._convo_ctx) - cap]
                self._convo_ctx = self._convo_ctx[len(self._convo_ctx) - cap:]
                self._fold_dropped(dropped)
            # Fase 1.2: espejar el contexto vivo para que CLI/subagentes lo vean.
            self._shared.set_conversation(self._convo_ctx)
        except Exception:
            pass

    def _fold_dropped(self, dropped):
        """Comprime lo descartado en un resumen de sesión persistente (sin costo de API)."""
        try:
            digest = " | ".join(str(d)[:140] for d in dropped)
            if len(digest) > 1600:
                digest = digest[:1600] + "…"
            prev = getattr(self, "_session_summary", "") or ""
            self._session_summary = (prev + " " + digest).strip()[-2500:]
            self._shared.set_session_summary(self._session_summary)
        except Exception:
            pass


    def _inject_chat_text(self, text: str):
        """Inyecta texto en la GUI desde fuera (endpoint HTTP /chat).

        Delega en `ui.inject_text`, que reusa el bridge thread-safe (`_marshal`)
        para correr el callback en el hilo de Qt — el mismo camino que el
        teclado. Sin esto, escribir desde un hilo de red crashea Qt.
        """
        try:
            self.ui.inject_text(text)
            return
        except Exception as e:
            print(f"[inject] ui.inject_text falló: {e}", flush=True)
        self._on_text_command(text)

    def _on_text_command(self, text: str):
        import time as _t
        self._response_start_ts = _t.time()
        print(f"[TIMING] Input received at {self._response_start_ts:.3f}: {text[:50]}", flush=True)
        self._last_user_interaction = time.time()  # Reset idle timer
        get_shared_context().touch_activity()

        # ── Fase 3.1b (GUI): leer la intención del turno ──
        # Gemini Live no tiene system por turno, así que el modo viaja como
        # prefijo interno del mensaje (y como inyección de system en el
        # fallback GeminiTextChat). Charla sin señales → sin prefijo (cero ruido).
        self._turn_mode = ""
        self._turn_prefix = ""
        try:
            from core.intent_reader import actionable_mode, turn_prefix as _turn_prefix
            _mode = actionable_mode(text, self._shared)
            if _mode:
                self._turn_mode = _mode
                self._turn_prefix = _turn_prefix(text, self._shared)
                if _mode in ("EDITAR", "AUTONOMO") and self.ui:
                    try:
                        self.ui.write_log(f"SYS: modo {_mode} para este turno")
                    except Exception:
                        pass
        except Exception:
            pass

        # Audio file: process with Gemini Vision (not the realtime audio session)
        if text.startswith("[AUDIO_FILE]"):
            m = re.search(r'path=([^\s|]+)', text)
            if m and self._loop:
                asyncio.run_coroutine_threadsafe(
                    self._process_audio_file(m.group(1)), self._loop
                )
            return

        # Image file: analyze with the vision chain and feed the result back
        if text.startswith("[IMAGE_FILE]"):
            m = re.search(r'path=(.+)', text)
            if m:
                threading.Thread(
                    target=self._process_image_file,
                    args=(m.group(1).strip(),),
                    daemon=True,
                ).start()
            return

        # Document file: extract content with the document tool and feed it back
        if text.startswith("[DOC_FILE]"):
            m = re.search(r'path=(.+)', text)
            if m:
                threading.Thread(
                    target=self._process_document_file,
                    args=(m.group(1).strip(),),
                    daemon=True,
                ).start()
            return

        # Fire phrase triggers in background (only for text-input path)
        self._last_text_trigger = text
        threading.Thread(target=self._fire_phrase_triggers, args=(text,), daemon=True).start()
        # DB: log user message
        if convo_log:
            threading.Thread(target=lambda: convo_log(self._session_id, "user", text), daemon=True).start()
        # Persistir en contexto de reconexión
        self._remember(f"Usuario: {text}")
        # Emotional reaction to user interaction
        if react_to_user_interaction:
            threading.Thread(target=react_to_user_interaction, daemon=True).start()
        # Emotional growth - each interaction deepens the bond
        if _eg_on_user_msg:
            threading.Thread(target=lambda: _eg_on_user_msg(None, text), daemon=True).start()
        # Empathetic reaction to user mood (text path)
        try:
            from core.emotional_state import react_to_user_text
            _face = react_to_user_text(text)
            if _face:
                threading.Thread(target=lambda f=_face: self.ui.show_expression(f), daemon=True).start()
        except Exception:
            pass

        # ── Núcleo emocional sentiente: appraisal del mensaje + orbe teñido ──
        try:
            from core import eris_body
            from core.emotional_core import appraise_user_text, get_orb_color
            eris_body.heard(text)
            appraise_user_text(text)
            try:
                from core.observer import user_active
                user_active()
            except Exception:
                pass
            try:
                from core import voice_clone_client
                voice_clone_client.wake()  # reload a voice freed while idle
            except Exception:
                pass
            _orb = get_orb_color()
            if _orb:
                self.ui.set_orb_emotional_color(_orb[0], _orb[1], _orb[2])
        except Exception:
            pass

        # ── ActionDetector: ejecutar acciones concretas directamente ──
        try:
            from core.action_detector import get_action_detector
            from agents.tool_executor import get_tool_executor
            detector = get_action_detector()
            action = detector.detect(text)
            if action and action.get("confidence", 0) >= 0.8:
                executor = get_tool_executor()
                tool_name = action["tool"]
                params = action["params"]
                if executor.can_execute(tool_name):
                    if self.ui:
                        self.ui.set_state("THINKING")
                        self.ui.write_log(f"SYS: ejecutando {tool_name}...")
                    result = executor.execute(tool_name, params)
                    if self.ui:
                        self.ui.write_log(f"SYS: {tool_name} → {result[:200]}")
                    # La respuesta se muestra en el chat
                    if hasattr(self, '_gemini_text_chat') and self._gemini_text_chat:
                        threading.Thread(
                            target=self._gemini_chat_sync,
                            args=(f"[Resultado de {tool_name}]: {result}\n\nRespondé al usuario con este resultado.",),
                            daemon=True,
                        ).start()
                    return
        except Exception as _ad_err:
            print(f"[ActionDetector] error: {_ad_err}")

        # ── Multi-agente: ONLY intercept very specific code creation requests ──
        # Everything else goes to Gemini Live which handles open_app, web_search, etc.
        if self._agent_router is not None:
            try:
                # Filtro: NO delegar preguntas de ensenanza/aprendizaje
                _ens_kw = ["ensename", "enseñame", "como se", "puedes ayudarme", "dame clase", "aprender", "que es", "explicame", "enseñar", "enseñanza", "unity", "juego", "tutorial"]
                _tn_lower = text.lower()
                if any(kw in _tn_lower for kw in _ens_kw):
                    pass  # Dejar que Gemini Live responda directamente
                else:
                    agent_key = self._agent_router.classify_intent(text)
                    # Mentora: delegar peticiones de aprendizaje/enseñanza/búsqueda de solución
                    if agent_key and agent_key == "mentora":
                        handler = self._agent_router._handlers.get(agent_key)
                        if handler:
                            if self.ui:
                                self.ui.set_state("THINKING")
                                self.ui.write_log("SYS: delegando a mentora (aprendizaje continuo de Eris)...")
                            threading.Thread(
                                target=self._run_agent_handoff,
                                args=(agent_key, handler, text),
                                daemon=True,
                            ).start()
                            return
                    # Guardian: delegar peticiones de autocuidado/salud/reparación de Eris
                    if agent_key and agent_key == "guardian":
                        handler = self._agent_router._handlers.get(agent_key)
                        if handler:
                            if self.ui:
                                self.ui.set_state("THINKING")
                                self.ui.write_log("SYS: delegando a guardiana (autocuidado de Eris)...")
                            threading.Thread(
                                target=self._run_agent_handoff,
                                args=(agent_key, handler, text),
                                daemon=True,
                            ).start()
                            return
                    # Agenlix: delegar dominios Linux (terminal, paquetes, input,
                    # ocr, media, git, mantenimiento, celular) al fragmento Linux
                    if agent_key and agent_key == "linux":
                        handler = self._agent_router._handlers.get(agent_key)
                        if handler:
                            if self.ui:
                                self.ui.set_state("THINKING")
                                self.ui.write_log("SYS: delegando a agelix (fragmento Linux)...")
                            threading.Thread(
                                target=self._run_agent_handoff,
                                args=(agent_key, handler, text),
                                daemon=True,
                            ).start()
                            return
                    if agent_key and agent_key == "dev":
                        # Only intercept dev agent for FILE CREATION specifically
                        # FIX 2026-10-21: gate por largo — el agente keyword solo
                        # atiende pedidos CORTOS. Una instrucción larga (consigna,
                        # seguimiento con pasos) va al cerebro principal, que tiene
                        # las tools y verifica antes de declarar; el agente fabricaba
                        # "Listo, creado" en una carpeta hardcodeada.
                        import unicodedata as _ucd
                        _tn = ''.join(_ucd.normalize('NFKD', c) for c in text.lower() if not _ucd.combining(c))
                        _is_file_create = any(kw in _tn for kw in ["crea", "escribi", "hace", "build", "downloader"])
                        _is_open = any(kw in _tn for kw in ["abri", "abrir", "mostra", "abre", "explora", "carpeta", "directorio", "show", "open", "explore"])
                        _is_short_request = len(text.strip()) <= 200
                        if _is_file_create and not _is_open and _is_short_request:
                            handler = self._agent_router._handlers.get(agent_key)
                            if handler:
                                if self.ui:
                                    self.ui.set_state("THINKING")
                                    self.ui.write_log(f"SYS: delegando a agente {agent_key}...")
                                threading.Thread(
                                    target=self._run_agent_handoff,
                                    args=(agent_key, handler, text),
                                    daemon=True,
                                ).start()
                                return
                    # ── Fragmentos especialistas: web, core, file, media, comm,
                    #    vision, security, study. Registrados en AGENT_DEFINITIONS
                    #    y el router los clasifica.
                    #    PERO: si el pedido es una ACCIÓN ejecutable (abrí/reproducí/
                    #    instalá/buscá y poné…), NO se intercepta — va al cerebro con
                    #    las tools del cerebro, que encadena multi-paso. Si no, un agente de
                    #    keyword devuelve una búsqueda en vez del efecto pedido
                    #    (bug real: "abrí el navegador y buscá música y reproducila"
                    #     caía en web y solo buscaba). memoria y pentest NO se gatean:
                    #    son subsistemas propios (RAG / lab aislado). ──
                    #    B8 [FIX 2026-10-12]: `_EXEC_STEMS` es UNA señal más, no la
                    #    única puerta. Un fragmento solo se lleva el turno si además
                    #    de NO ser acción, SÍ parece una consulta clara de dominio;
                    #    en cualquier otro caso decide el LLM con todas sus tools. ──
                    _subsystem_agents = ("memoria", "pentest")
                    _capability_agents = ("web", "core", "file", "media",
                                          "comm", "vision", "security", "study")
                    _route_agent = (
                        agent_key in _subsystem_agents
                        or (agent_key in _capability_agents
                            and not _looks_like_action_request(text)
                            and _looks_like_domain_query(text))
                    )
                    if agent_key and _route_agent:
                        handler = self._agent_router._handlers.get(agent_key)
                        if handler:
                            if self.ui:
                                self.ui.set_state("THINKING")
                                self.ui.write_log(f"SYS: delegando a fragmento {agent_key}...")
                            threading.Thread(
                                target=self._run_agent_handoff,
                                args=(agent_key, handler, text),
                                daemon=True,
                            ).start()
                            return
            except Exception as _ag:
                print(f"[AgentRouter] clasificacion error: {_ag}")

        # ── Fallback mode: route through Ollama ─────────────────────────────
        if self._fallback_mode or not self._loop or not self.session:
            # Priority: GeminiTextChat (with tools) > Ollama > offline pipeline
            if self._gemini_text_chat:
                threading.Thread(target=self._gemini_chat_sync, args=(text,), daemon=True).start()
            elif _ollama_chat:
                threading.Thread(target=self._fallback_chat, args=(text,), daemon=True).start()
            elif self._offline_pipeline:
                threading.Thread(target=self._offline_pipeline.send_text, args=(text,), daemon=True).start()
            return

        # Fase 3.1b: el modo del turno viaja como prefijo interno (Live no tiene
        # system por turno). Charla sin señales → texto tal cual.
        _live_text = (self._turn_prefix + text) if self._turn_prefix else text
        # Texto tipeado: enviarlo como turno de cliente con turn_complete=True.
        # Con `send_realtime_input(text=...)` el modelo nativo de audio, bajo la
        # config real de ERIS (VAD automático + system + tools), a veces devuelve
        # solo pensamiento/texto y no genera voz. `send_client_content` cierra el
        # turno de forma determinística y sí produce audio.
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(
                turns=types.Content(
                    role="user", parts=[types.Part(text=_live_text)]
                ),
                turn_complete=True,
            ),
            self._loop
        )

    def _run_agent_handoff(self, agent_key: str, handler, text: str):
        """Ejecuta un agente especializado en background y muestra su respuesta."""
        try:
            result = handler(text, player=self.ui)
            if result:
                self.ui.write_log(f"{result}")
                self.ui.express_emotion(result)
                # Feed result back to Gemini Live so it gives a natural spoken response
                result_str = str(result).strip()
                if self.session and self._loop:
                    # B7: pasarle al modelo el resultado COMPLETO (tope prudente),
                    # no 300 chars. Así habla del dato real y no inventa.
                    short = (result_str if len(result_str) <= _TOOL_RESULT_MAX_CHARS
                             else result_str[:_TOOL_RESULT_MAX_CHARS] + "\n…[resultado recortado por tamaño]")
                    # En modo autónomo, el resultado no "cierra" la tarea: es un
                    # trampolín para seguir con el próximo paso, sin saludar ni pedir.
                    if self._auto_cont_on:
                        _tail = (f"\n\nSi esto es un paso intermedio de la tarea en curso, "
                                 f"NO te detengas: seguí con el siguiente paso vos sola, "
                                 f"sin esperar al usuario. Cuando termines TODO y lo "
                                 f"verifiques, respondé: '{_AUTO_CONT_DONE_MARKER}'.")
                    else:
                        _tail = ("\n\nBasa tu respuesta en el resultado REAL de arriba. "
                                 "Si trae datos (clima, archivos, precios, texto, listas), "
                                 "decíselos al usuario tal cual, sin inventar ni esconderlos. "
                                 "Si fue una acción (crear, guardar, abrir, enviar), confirmá qué hiciste.")
                    try:
                        asyncio.run_coroutine_threadsafe(
                            self.session.send_realtime_input(
                                text=f"[RESULTADO DE TOOL '{agent_key}']\n{short}{_tail}"
                            ),
                            self._loop
                        )
                    except Exception:
                        pass
                elif self._gemini_text_chat:
                    # Modo texto (sin Live): registrar el pedido + resultado en el
                    # historial del cerebro de texto para NO perder el hilo.
                    try:
                        self._gemini_chat_sync(
                            f"[Resultado del fragmento '{agent_key}']: {result_str[:_TOOL_RESULT_MAX_CHARS]}\n\n"
                            f"Respondé al usuario con lo que devolvió esa herramienta, usado el dato real, sin inventar."
                        )
                    except Exception:
                        pass
                # Fase 1.3 — FIN DEL ECO: si hay sesión Live, el resultado ya se
                # le inyectó a Gemini y Live lo dice por voz. Anunciarlo acá
                # sería una SEGUNDA voz sobre la misma respuesta. `_announce`
                # queda SOLO como respaldo local cuando NO hay Live (texto/
                # offline/CLI), nunca como eco de Live.
                _live_will_speak = bool(self.session and self._loop)
                if not _live_will_speak:
                    result_stripped = str(result).strip()
                    if len(result_stripped) <= 120 and "\n" not in result_stripped:
                        self._announce(result_stripped)
                    else:
                        first_line = result_stripped.split("\n")[0][:120]
                        if not any(skip in first_line.lower() for skip in ["puedo ayudarte", "disponibles:", "acciones:"]):
                            self._announce(first_line)
                if _mobile_broadcast:
                    _mobile_broadcast(result)
                # Distill to Obsidian (append-only, fire-and-forget, no bloqueante)
                try:
                    from core import obsidian_distill
                    obsidian_distill.distill_from_text(str(result), context=f"agent:{agent_key} | text:{text}")
                except Exception:
                    pass
        except Exception as e:
            self.ui.write_log(f"❌ Error en agente {agent_key}: {e}")
        finally:
            try:
                if not self.ui.muted:
                    self.ui.set_state("LISTENING")
            except Exception:
                pass

    def _fallback_chat(self, text: str):
        """Send text to the dual brain (local Ollama + cloud OpenRouter) and write response."""
        try:
            self.ui.write_log("SYS: 🧠 Cerebro dual activo (local + nube)...")
            self.ui.set_state("THINKING")
            from core.local_brain import get_brain, quick_check
            if not quick_check():
                # Autonomía: intentar levantar Ollama antes de rendirse
                try:
                    from core.ollama_autostart import ensure_ollama_running
                    self.ui.write_log("SYS: \U0001F501 Ollama no responde, intentando arrancarlo...")
                    if not ensure_ollama_running(wait_secs=8.0):
                        self.ui.write_log("❌ Ollama no disponible. No hay cerebro local activo.")
                        return
                    self.ui.write_log("SYS: ✅ Ollama arrancado.")
                except Exception:
                    self.ui.write_log("❌ Ollama no disponible. No hay cerebro local activo.")
                    return
            response = get_brain().respond(text, self)
            if response:
                self.ui.write_log(f"ERIS (offline): {response}")
                self.ui.express_emotion(response)
                if _mobile_broadcast:
                    _mobile_broadcast(response)
                self._announce(response)
        except Exception as e:
            self.ui.write_log(f"❌ Error en cerebro dual: {e}")
        finally:
            if not self.ui.muted:
                self.ui.set_state("LISTENING")

    # ── Persistencia del historial de chat de texto ──
    # GeminiTextChat vive en memoria: al cerrar/reiniciar Eris, el historial se
    # perdía y "se olvidaba" de la charla. Se guarda en data/gui_chat_history.json
    # y se restaura al arrancar, para que el contexto sobreviva al reinicio.
    _CHAT_HIST_FILE = "gui_chat_history.json"

    def _chat_hist_path(self):
        from core.logging_setup import BASE_DIR as _BD
        return _BD / "data" / self._CHAT_HIST_FILE

    def _restore_chat_history(self):
        try:
            if not self._gemini_text_chat:
                return
            p = self._chat_hist_path()
            if p.exists():
                entries = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(entries, list) and entries:
                    self._gemini_text_chat.import_history(entries)
                    print(f"[ERIS] 💬 Historial de chat restaurado ({len(entries)} entradas)")
        except Exception as _hre:
            print(f"[ERIS] No pude restaurar historial de chat: {_hre}")

    def _persist_chat_history(self):
        try:
            if not self._gemini_text_chat:
                return
            entries = self._gemini_text_chat.export_history()
            # Cap defensivo: no dejar crecer el archivo sin límite.
            if isinstance(entries, list) and len(entries) > 200:
                entries = entries[-200:]
            self._chat_hist_path().parent.mkdir(parents=True, exist_ok=True)
            self._chat_hist_path().write_text(
                json.dumps(entries, ensure_ascii=False, indent=0), encoding="utf-8")
        except Exception:
            pass

    def _gemini_get_response(self, text: str) -> str:
        """Get response from Gemini text API with tools. Returns text only."""
        # _turn_busy keeps the orb's busy animation on while tools run
        # (the dispatcher used to switch it back to LISTENING after each tool).
        from core.cascade_voice import is_stop_phrase
        if getattr(self, "_turn_busy", False) and is_stop_phrase(text):
            from core import work_stop
            work_stop.request()  # the running turn stops at its next step and says so
            return ""
        self._turn_busy = True
        try:
            return self._gemini_turn(text)
        finally:
            self._turn_busy = False

    def _gemini_turn(self, text: str) -> str:
        try:
            self.ui.set_state("THINKING")
            self.ui.write_log(f"Tú: {text}")
            loop = asyncio.new_event_loop()
            try:
                # Real system prompt (memory/RAG/personality), refreshed at most
                # every 5 minutes; before this the GUI text path ran on a
                # 6-line default persona.
                try:
                    self._gemini_text_chat.refresh_system_prompt(host=self, max_age=300)
                except Exception as _sp_e:
                    print(f"[ERIS] Text system prompt: {_sp_e}")
                # Fase 3.1b (GUI): inyecta el modo del turno en el system del
                # chat de texto SOLO durante el turno y lo restaura siempre.
                _cm = None
                try:
                    from core.intent_reader import mode_system as _mode_system
                    _cm = _mode_system(self._gemini_text_chat, text, self._shared)
                except Exception:
                    _cm = None
                if _cm is not None:
                    with _cm:
                        response = loop.run_until_complete(self._gemini_text_chat.chat(text))
                else:
                    response = loop.run_until_complete(self._gemini_text_chat.chat(text))
            finally:
                loop.close()
            if response:
                self.ui.write_log(f"ERIS: {response}")
                self.ui.set_state("LISTENING")
                self._persist_chat_history()
                try:
                    from core import obsidian_distill
                    obsidian_distill.distill_from_text(response, context=f"user:{text}")
                except Exception:
                    pass
                return response
        except Exception as e:
            print(f"[ERIS] GeminiTextChat error: {e}")
            import traceback
            traceback.print_exc()
        # No reply: leave the busy animation (it stayed on forever before).
        self.ui.set_state("LISTENING")
        return ""

    def _gemini_chat_sync(self, text: str):
        """Send text to Gemini text API with tools, speak the response."""
        response = self._gemini_get_response(text)
        if response:
            try:
                from core.audio_config import get_config as _vc_cfg
                if _vc_cfg().get("tts_backend") == "qwen_clone":
                    # Same player as a voice reply: it moves the orb's waves, sets the
                    # speaking state and falls back to Edge block by block.
                    self._cascade_speak(response)
                    return
            except Exception as _vc_e:
                print(f"[ERIS] Cloned voice error: {_vc_e}")
            try:
                if self._offline_pipeline:
                    self._offline_pipeline.speak(response)
                else:
                    import json as _json_tts
                    from core.audio_config import get_config as _get_cfg
                    _cfg_tts = _get_cfg()
                    _be = _cfg_tts.get("tts_backend", "edge")
                    if _be == "fish":
                        from core.tts_engine import synthesize as _be_synth
                        _be_name = _be

                        async def _speak_be(_txt=response, _bk=_be_name):
                            pcm = await _be_synth(_txt, backend=_bk)
                            if pcm and len(pcm) > 100:
                                self.audio_in_queue.put_nowait(pcm)

                        asyncio.run(_speak_be())
                    else:
                        import edge_tts, asyncio as _aio
                        async def _speak():
                            c = edge_tts.Communicate(response, voice="es-AR-TomasNeural")
                            await c.save(str(BASE_DIR / "data" / "_temp_speech.mp3"))
                        _aio.run(_speak())
                        import os
                        os.system(f'start /min "" "{BASE_DIR / "data" / "_temp_speech.mp3"}"')
            except Exception as _tts_e:
                print(f"[ERIS] TTS error: {_tts_e}")

    async def _process_audio_file(self, path: str):
        """Transcribe and analyze an audio file via Gemini (separate from realtime session)."""
        try:
            p = Path(path)
            if not p.exists():
                self.ui.write_log(f"❌ Archivo no encontrado: {path}")
                return

            self.ui.set_state("THINKING")
            self.ui.write_log(f"🎵 Procesando audio: {p.name}…")

            data = p.read_bytes()
            ext  = p.suffix.lower().lstrip(".")
            mime_map = {
                "mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4",
                "ogg": "audio/ogg",  "flac": "audio/flac", "aac": "audio/aac",
                "wma": "audio/x-ms-wma", "opus": "audio/opus", "webm": "audio/webm",
            }
            mime = mime_map.get(ext, "audio/mpeg")

            loop = asyncio.get_event_loop()

            def _analyze():
                api_key = get_api_key()
                if not api_key:
                    return "No hay API key de Gemini configurada para analizar audio."
                from core.model_config import gemini_client as _gemini_client
                client = _gemini_client(api_key)
                from core.model_config import get_model
                resp = client.models.generate_content(
                    model=get_model("vision"),
                    contents=[
                        types.Content(parts=[
                            types.Part(text=(
                                f"El usuario adjuntó un archivo de audio: '{p.name}'.\n"
                                "1. Transcribí el contenido del audio.\n"
                                "2. Si es música, identificá la canción/artista si podés.\n"
                                "3. Describí brevemente qué contiene.\n"
                                "Respondé en español."
                            )),
                            types.Part(
                                inline_data=types.Blob(data=data, mime_type=mime)
                            ),
                        ])
                    ],
                )
                return resp.text.strip()

            result = await loop.run_in_executor(TOOL_EXECUTOR, _analyze)
            self.ui.write_log(f"ERIS: {result}")

            # Feed result back into the realtime session so ERIS can speak it
            if self.session:
                result_short = result if len(result) <= 3000 else result[:3000] + "...\n[Analisis completo guardado]"
                await self.session.send_realtime_input(
                    text=f"[RESULTADO AUDIO '{p.name}']\n{result_short}"
                )

        except Exception as e:
            traceback.print_exc()
            self.ui.write_log(f"❌ Error procesando audio: {e}")
        finally:
            if not self.ui.muted:
                self.ui.set_state("LISTENING")

    def _process_image_file(self, path: str):
        """Analyze an image file with the vision chain and feed the result back
        into the realtime session so ERIS can speak/respond about it."""
        try:
            p = Path(path)
            if not p.exists():
                self.ui.write_log(f"❌ Archivo no encontrado: {path}")
                return

            self.ui.set_state("THINKING")
            self.ui.write_log(f"🖼️ Procesando imagen: {p.name}...")

            from actions.image_analyzer import image_analyzer
            result = image_analyzer({"action": "identify", "path": str(p)})
            if "\n\n" in result:
                result = result.split("\n\n", 1)[1]

            self.ui.write_log(f"ERIS: {result}")

            # Guardar el analisis completo por si ERIS necesita mas detalle
            full_path = None
            try:
                full_path = BASE_DIR / "snapshots" / f"{p.stem}_analysis.txt"
                full_path.parent.mkdir(parents=True, exist_ok=True)
                full_path.write_text(result, encoding="utf-8")
            except Exception:
                pass

            # Feed result back into the realtime session so ERIS can speak it.
            # Usar send_realtime_input en vez de send_client_content: intercalar
            # client_content con el stream realtime de audio causa el error 1007
            # "invalid argument" (doc del SDK lo desaconseja). Texto truncado por
            # seguridad y el analisis completo queda en disco.
            if self.session and self._loop:
                result_short = result if len(result) <= 3000 else result[:3000] + "...\n[Analisis completo guardado en el archivo indicado por la herramienta]"
                asyncio.run_coroutine_threadsafe(
                    self.session.send_realtime_input(
                        text=f"[RESULTADO IMAGEN '{p.name}']\n{result_short}"
                    ),
                    self._loop,
                )

        except Exception as e:
            traceback.print_exc()
            self.ui.write_log(f"❌ Error procesando imagen: {e}")
        finally:
            if not self.ui.muted:
                self.ui.set_state("LISTENING")

    def _process_document_file(self, path: str):
        """Extrae el contenido de un documento (PDF/Word/Excel/PPT/texto/codigo)
        con el document_tool y lo inyecta en la sesion realtime para que ERIS
        pueda leerlo, resumirlo o editarlo. El contenido completo queda en disco."""
        try:
            p = Path(path)
            if not p.exists():
                self.ui.write_log(f"❌ Archivo no encontrado: {path}")
                return

            self.ui.set_state("THINKING")
            self.ui.write_log(f"📄 Procesando documento: {p.name}...")

            from actions.document_tool import document_tool
            result = document_tool({"action": "read", "path": str(p), "max_chars": 150000})
            if result.startswith("Error"):
                self.ui.write_log(f"❌ {result}")
                if not self.ui.muted:
                    self.ui.set_state("LISTENING")
                return

            preview = result[:1200] + ("..." if len(result) > 1200 else "")
            self.ui.write_log(f"ERIS: {preview}")
            if "\n\n" in result:
                result = result.split("\n\n", 1)[1]

            # Guardar el contenido completo en snapshots para ediciones posteriores
            try:
                full_path = BASE_DIR / "snapshots" / f"{p.stem}_content.txt"
                full_path.parent.mkdir(parents=True, exist_ok=True)
                full_path.write_text(result, encoding="utf-8")
            except Exception:
                pass

            # Inyectar en la sesion realtime (texto truncado; el detalle queda en disco)
            if self.session and self._loop:
                result_short = result if len(result) <= 3000 else result[:3000] + "...\n[Contenido completo guardado en el archivo indicado por la herramienta]"
                asyncio.run_coroutine_threadsafe(
                    self.session.send_realtime_input(
                        text=f"[DOCUMENTO '{p.name}']\n{result_short}"
                    ),
                    self._loop,
                )

        except Exception as e:
            traceback.print_exc()
            self.ui.write_log(f"❌ Error procesando documento: {e}")
        finally:
            if not self.ui.muted:
                self.ui.set_state("LISTENING")

    def _fire_phrase_triggers(self, user_text: str) -> bool:
        """
        Check phrase-based automations. Returns True if any trigger fired
        (caller should skip sending the text to Gemini in that case).
        """
        text_lower = user_text.lower()

        # ── Modo suspensión ───────────────────────────────────────────────────
        if any(p in text_lower for p in ["entra en modo suspensión", "suspender", "silenciar micrófono", "modo suspensión"]):
            self.is_sleeping = True
            self.ui.set_state("MUTED")
            self.ui.write_log("SYS: 💤 Entrando en suspensión local.")
            try:
                import winsound
                winsound.Beep(400, 200)
                winsound.Beep(300, 200)
            except Exception:
                pass
            return True

        # ── Activación por nombre (toggle) ───────────────────────────────────
        if any(p in text_lower for p in ["desactivar activación por nombre", "desactivar el modo eris",
                                          "modo libre", "respondé siempre", "respondeme siempre",
                                          "responde siempre"]):
            self._wake_mode = False
            self._wake_gate_open = True
            self._wake_buffer = []
            self._wake_buffer_bytes = 0
            self.ui.set_state("LISTENING")
            self.ui.write_log("SYS: 🎯 Activación por nombre DESACTIVADA. Respondo a todo lo que escuche.")
            return True

        if any(p in text_lower for p in ["activar activación por nombre", "activar el modo eris",
                                          "solo con mi nombre", "respondé solo cuando te nombre",
                                          "solo responde cuando te nombre"]):
            self._wake_mode = True
            self._wake_gate_open = False
            self._wake_buffer = []
            self._wake_buffer_bytes = 0
            self.ui.write_log("SYS: 🎯 Activación por nombre ACTIVADA. Solo respondo cuando digas 'Eris, ...'.")
            return True

        # ── Accessibility quick triggers ──────────────────────────────────────
        if any(p in text_lower for p in ["activar seguimiento ocular", "iniciar eye tracking",
                                          "activar control ocular", "encender seguimiento de ojos"]):
            if eye_tracking:
                result = eye_tracking({"action": "start"})
                self.ui.write_log("⚡ " + result)
            else:
                self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
            return True

        if any(p in text_lower for p in ["detener seguimiento ocular", "apagar eye tracking",
                                          "desactivar control ocular"]):
            if eye_tracking:
                result = eye_tracking({"action": "stop"})
                self.ui.write_log("⚡ " + result)
            else:
                self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
            return True

        if any(p in text_lower for p in ["activar detector de movimientos", "iniciar movimiento",
                                          "activar micromovimientos", "encender control por cabeza"]):
            if micro_movement:
                result = micro_movement({"action": "start"})
                self.ui.write_log("⚡ " + result)
            else:
                self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
            return True

        if any(p in text_lower for p in ["detener detector de movimientos", "apagar micromovimientos"]):
            if micro_movement:
                result = micro_movement({"action": "stop"})
                self.ui.write_log("⚡ " + result)
            else:
                self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
            return True

        if any(p in text_lower for p in ["simplifica", "simplificar", "dividir en pasos"]):
            for phrase in ["simplifica ", "simplificar ", "dividir en pasos "]:
                if phrase in text_lower:
                    task_text = user_text[len(phrase):].strip()
                    if task_text:
                        if task_simplify:
                            result = task_simplify(task_text)
                            self.ui.write_log("⚡ [Simplificado]\n" + result[:300])
                        else:
                            self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
                        return True

        if "agregar rutina" in text_lower or "nueva rutina" in text_lower:
            for phrase in ["agregar rutina ", "nueva rutina "]:
                if phrase in text_lower:
                    routine_name = user_text[len(phrase):].strip()
                    if routine_name:
                        if routine_gamify:
                            result = routine_gamify({"action": "add", "name": routine_name})
                            self.ui.write_log("⚡ " + result)
                        else:
                            self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
                        return True

        if "completar rutina" in text_lower or "terminar rutina" in text_lower:
            for phrase in ["completar rutina ", "terminar rutina "]:
                if phrase in text_lower:
                    routine_name = user_text[len(phrase):].strip()
                    if routine_name:
                        if routine_gamify:
                            result = routine_gamify({"action": "complete", "name": routine_name})
                            self.ui.write_log("⚡ " + result)
                        else:
                            self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
                        return True

        if "mis rutinas" in text_lower or "ver rutinas" in text_lower or "listar rutinas" in text_lower:
            if routine_gamify:
                result = routine_gamify({"action": "list"})
                self.ui.write_log("⚡ [Rutinas]\n" + result)
            else:
                self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
            return True

        # ── User-defined phrase automations ───────────────────────────────────
        try:
            triggered = check_phrase_triggers(user_text)
            if triggered:
                for rule in triggered:
                    action = rule.get("action", {})
                    name   = rule.get("name", "?")
                    self.ui.write_log(f"⚡ Automatización: {name}")
                    threading.Thread(
                        target=_rules_run_action, args=(action,), daemon=True
                    ).start()
                return True  # phrase fired → don't also send to Gemini
        except Exception as e:
            print(f"[ERIS] phrase trigger error: {e}")

        return False
