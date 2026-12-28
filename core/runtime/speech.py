"""How ERIS speaks, moved verbatim from main.ErisLive (T4 slice 4).

Speaking state, the cloned-voice Live speaker, speak/announce, and the TTS
backend checks and fallback.
``ErisLive`` inherits this mixin, so every method keeps its name and its ``self``.
"""
import asyncio
import json
import threading
import time
from core.logging_setup import API_CONFIG_PATH


class SpeechMixin:
    def set_speaking(self, value: bool):
        with self._speaking_lock:
            self._is_speaking = value
        if not value:
            # Timestamp de fin de habla: el gate lo usa para ignorar el eco
            # del altavoz durante la reverb residual (ver _speech_ended_ts).
            self._speech_ended_ts = time.time()
        try:
            self.ui.set_face_speaking(value)
        except Exception:
            pass
        if value:
            self.ui.set_state("SPEAKING")
        elif not self.ui.muted:
            if self._wake_mode and not self._wake_gate_open:
                self.ui.set_state("IDLE")
            else:
                self.ui.set_state("LISTENING")

    def _make_clone_speaker(self):
        """Speak a Gemini Live reply with the cloned voice, sentence by sentence.

        Each finished sentence of the transcript is synthesized while the rest
        is still arriving, so the voice starts about one sentence after the
        reply does. The orb shows SPEAKING from the first sentence until the
        player has drained the audio; then the turn is marked done.
        """
        from core import voice_clone_client
        loop = self._loop
        queue_ = self.audio_in_queue

        def put(chunk: bytes) -> None:
            if self._stop_requested.is_set():  # stopped: drop the rest of the sentence
                return
            loop.call_soon_threadsafe(queue_.put_nowait, chunk)

        def say(sentence: str) -> bool:
            if self._stop_requested.is_set():
                return True
            return voice_clone_client.feed_queue(sentence, put)

        def fallback(sentence: str) -> None:
            from core.tts_engine import synthesize
            pcm = asyncio.run(synthesize(sentence, backend="edge"))
            if pcm and len(pcm) > 100:
                put(pcm)

        def on_end() -> None:
            deadline = time.time() + 120
            while not queue_.empty() and time.time() < deadline:
                time.sleep(0.05)
            time.sleep(0.3)  # the last chunk is still in the speaker
            if self._is_speaking:
                self.set_speaking(False)
            event = self._turn_done_event
            if event is not None:
                loop.call_soon_threadsafe(event.set)

        try:  # cushion of text before speaking: fewer pauses, later start
            start_delay = float(json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
                                .get("voice_clone_start_delay", 1.5))
        except Exception:
            start_delay = 1.5
        return voice_clone_client.LiveSpeaker(
            say=say, on_start=lambda: self.set_speaking(True),
            on_end=on_end, fallback=fallback, start_delay=start_delay)

    def speak(self, text: str):
        if not self._loop or not self.session:
            return
        asyncio.run_coroutine_threadsafe(
            self.session.send_realtime_input(text=text),
            self._loop
        )

    def speak_error(self, tool_name: str, error: str):
        short = str(error)[:120]
        self.ui.write_log(f"ERR: {tool_name} — {short}")
        self.speak(f"I'm afraid {tool_name} ran into a problem, sir. {short}")

    def _announce(self, text: str):
        """Speak a line she starts on her own, without Gemini.

        In cascade mode it goes through the cascade voice (her cloned voice, after
        the turn in progress); the old path queues audio for Gemini Live, whose
        queue does not exist in cascade mode, so those lines used to be silent.
        """
        voice = getattr(self, "_cascade_voice_obj", None)
        if voice is not None:
            try:
                self.ui.express_emotion(text)
            except Exception:
                pass
            if voice.announce(text):
                self._asked_him = text.rstrip(" \"'»)").endswith("?")  # he may answer without her name
                return

        def _job():
            try:
                import asyncio
                import numpy as _np
                from core.tts_engine import synthesize, get_backend
                self.ui.express_emotion(text)
                _backend = get_backend()
                if _backend == "gemini":
                    _backend = "edge"
                _emotion = "neutral"
                _vp = {"speed": 1.0, "pitch": 1.0, "volume": 1.0}
                try:
                    from core.emotional_core import get_face_and_voice
                    _emotion = get_face_and_voice()[0]
                except Exception:
                    pass
                try:
                    from core.expression_engine import get_voice_params
                    _vp = get_voice_params(_emotion)
                except Exception:
                    pass
                try:
                    from core.expression_engine import get_face_expression
                    _cara, _color = get_face_expression()
                    self.ui.show_expression(_cara, text)
                    self.ui.set_emotional_color(_color, 0.9, _emotion)
                except Exception:
                    pass
                _rate = None
                _pitch = None
                _sp = float(_vp.get("speed", 1.0))
                _pi = float(_vp.get("pitch", 1.0))
                if _sp and _sp != 1.0:
                    _rate = f"{'+' if _sp > 1 else ''}{int(round((_sp - 1) * 100))}%"
                if _pi and _pi != 1.0:
                    _pitch = f"{'+' if _pi > 1 else ''}{int(round((_pi - 1) * 50))}Hz"
                _vol = float(_vp.get("volume", 1.0))
                pcm = asyncio.run(synthesize(text, backend=_backend, emotion=_emotion,
                                             rate=_rate, pitch=_pitch, volume=_vol))
                if pcm and len(pcm) > 0:
                    # ── FIX #3: Route through audio_in_queue instead of sd.play ──
                    _audio = _np.frombuffer(pcm, dtype=_np.int16).tobytes()
                    self.ui.set_face_speaking(True)
                    try:
                        # El audio se encola a 24 kHz; pacat lo declara a 24k
                        # (punto único de reproducción) y PipeWire remuestrea al sink.
                        self.audio_in_queue.put_nowait(_audio)
                        # Wait for playback to finish (duración fuente 24k).
                        import time as _t
                        _t.sleep(len(_audio) / (24000 * 2))
                    except Exception:
                        pass
                    self.ui.set_face_speaking(False)
            except Exception as e:
                print(f"[ERIS] Aviso por voz falló: {e}")
        threading.Thread(target=_job, daemon=True).start()
    def _tts_backend_works(self, backend: str) -> bool:
        """True solo si el backend local sintetiza de verdad (no alcanza con que
        importe: edge puede dar 403 y quedar mudo). Corre en un hilo propio para
        ser seguro desde un contexto async (el loop del Live)."""
        return self._controller.tts_backend_works(backend)

    def _voice_resilient_fallback(self):
        """Auto-reparación de voz: si la cuota de TTS en nube (Gemini/elevens/fish)
        se agota, Eris pasa SOLA a TTS local (kokoro si está, sino edge) y lo
        persiste, para no quedarse muda. Después de llamarla, si el usuario quiere
        volver, solo cambia el backend en Ajustes.

        Blindaje: solo persiste un backend local que REALMENTE sintetice (ver
        _tts_backend_works). Si ninguno funciona (p. ej. edge caído/403), NO cambia
        nada: quedarse en nube es mejor que quedar mudo para siempre. Bug real
        2026-10-12: persistía `edge` sin edge-tts instalado → silencio total."""
        from pathlib import Path as _P
        import json as _j
        _cfg_path = _P(__file__).resolve().parents[2] / "config" / "api_keys.json"
        _cur = "gemini"
        try:
            _all = _j.loads(_cfg_path.read_text(encoding="utf-8"))
            _cur = str(_all.get("tts_backend", "gemini")).lower()
        except Exception:
            _all = {}
        if _cur in ("kokoro", "pykokoro", "edge"):
            if getattr(self, "_voice_resilient", False):
                self.ui.write_log("SYS: Voz ya en modo local (resiliente).")
            return
        _new = None
        for _cand in ("sapi", "kokoro", "piper", "edge", "gtts"):
            if self._tts_backend_works(_cand):
                _new = _cand
                break
        if _new is None:
            # Ningún TTS local funcional: no persistimos un backend que dejaría a
            # Eris muda. Se queda en nube (se recupera sola cuando vuelva la cuota).
            print("[ERIS] ⚠️ Cuota de voz agotada y sin TTS local funcional: sigo en nube.")
            try:
                self.ui.write_log("SYS: ⚠️ Cuota de voz en nube agotada y sin TTS local disponible; reintentaré en nube.")
            except Exception:
                pass
            return
        _all["tts_backend"] = _new
        self._voice_resilient = True
        try:
            _cfg_path.write_text(_j.dumps(_all, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"[ERIS] 💾 Cuota de voz agotada → tts_backend={_new} (persistido).")
            self.ui.write_log(f"SYS: 💸 Cuota de voz en nube agotada. Pasé a TTS local ({_new}). Mi voz sigue conmigo.")
        except Exception as _e:
            print(f"[ERIS] Voice fallback persist error: {_e}")
        try:
            self._remember("Hoy agoté la cuota de voz en nube. Pasé sola a TTS local (" + _new + ") para seguir hablando. Puedo volver a nube si me lo piden.")
        except Exception:
            pass

    def _on_stop_pressed(self):
        """Llamado desde el hilo de la UI al presionar DETENER o ESC."""
        self._stop_requested.set()
        self.set_speaking(False)
        self.ui.write_log("SYS: Respuesta detenida.")
        if self._loop:
            asyncio.run_coroutine_threadsafe(self._drain_audio_queue(), self._loop)
