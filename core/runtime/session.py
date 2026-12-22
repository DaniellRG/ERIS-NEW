"""Agent tasks, mode changes and inner thoughts, moved verbatim from main.ErisLive (T4 slice 5).

Running an agentic task, online/offline mode callbacks, the local Vosk wake
model, inner thoughts and injecting text into the live session.
``ErisLive`` inherits this mixin, so every method keeps its name and its ``self``.
"""
import asyncio
import json
import os
from core.logging_setup import BASE_DIR
from core.runtime.deps import _mobile_broadcast
from core.runtime.helpers import _GATE_WAKE_PHRASES_MULTI


class SessionMixin:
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
                _gc = GeminiTextChat(tool_dispatcher=None, turn_notes=False)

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
                _gc = GeminiTextChat(tool_dispatcher=None, turn_notes=False)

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
