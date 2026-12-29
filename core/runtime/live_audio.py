"""Gemini Live audio, moved verbatim from main.ErisLive (T4 slice 4).

Live session config, tool execution for Live, realtime sends, the microphone
loop, receiving Live answers (text, audio, tool calls) and playing audio.
``_ws_broadcast_audio`` is set by main_server.py in server mode (it streams the
played audio to the web client); it stays None in the desktop app.
``ErisLive`` inherits this mixin, so every method keeps its name and its ``self``.
"""
import asyncio
import base64
import json
import numpy as np
import subprocess
import sys
import threading
import time
import traceback
from core.audio_config import CHANNELS
from core.audio_config import CHUNK_SIZE
from core.audio_config import SEND_SAMPLE_RATE
from core.audio_config import get_eris_voice
from core.audio_config import mic_opened_rate
from core.audio_config import resample_int16
from core.audio_config import resolve_mic
from core.live_transcript import append_chunk as append_live_chunk
from core.logging_setup import API_CONFIG_PATH
from core.logging_setup import BASE_DIR
from core.runtime.deps import _eg_on_user_msg
from core.runtime.deps import _mobile_broadcast
from core.runtime.deps import react_to_user_interaction
from core.runtime.hardware import HW_CONTEXT_TEXT
from core.runtime.helpers import _WAKE_BUFFER_SECONDS
from core.runtime.helpers import _WAKE_CONVO_TIMEOUT
from core.runtime.helpers import _WAKE_SPEECH_THRESHOLD
from core.runtime.helpers import _WAKE_VAD_THRESHOLD
from core.runtime.helpers import _clean_transcript
from core.runtime.helpers import _has_wake_word
from core.runtime.helpers import _run_self_improvement
from core.runtime.helpers import _store_episode
from core.runtime.sound import sd
from core.tool_declarations import LIVE_TOOL_DECLARATIONS
from core.voice_clone_client import HER_VOICES
from google.genai import types

# Set at runtime (see the module docstring).
_ws_broadcast_audio = None


class LiveAudioMixin:
    async def _drain_audio_queue(self):
        """Vacía la cola de audio para cortar la reproducción de inmediato."""
        if self.audio_in_queue:
            while not self.audio_in_queue.empty():
                try:
                    self.audio_in_queue.get_nowait()
                except Exception:
                    break
        self.set_speaking(False)
        if self._turn_done_event:
            self._turn_done_event.set()
        if not self.ui.muted:
            self.ui.set_state("LISTENING")

    def _build_config(self) -> types.LiveConnectConfig:
        # Fase 1 (resto): el armado del contexto vive en un módulo reutilizable
        # (GUI/CLI/subagentes comparten la misma construcción). Acá solo queda
        # lo específico de Gemini Live: voz, tools y LiveConnectConfig.
        from core.context_builder import build_system_prompt
        self._hw_context = HW_CONTEXT_TEXT
        system_text = build_system_prompt(self)
        # Build SpeechConfig — try to set speaking rate for faster delivery
        _voice_name = get_eris_voice()
        _speech_cfg = None
        try:
            _speech_cfg = types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=_voice_name
                    )
                )
            )
        except Exception:
            _speech_cfg = None

        cfg_kwargs: dict = dict(
            response_modalities=["AUDIO"],
            speech_config=_speech_cfg,
            system_instruction=system_text,
            tools=[{"function_declarations": LIVE_TOOL_DECLARATIONS}],
            output_audio_transcription=types.AudioTranscriptionConfig(),
            input_audio_transcription=types.AudioTranscriptionConfig(),
        )

        try:
            cfg_kwargs["realtime_input_config"] = types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    start_of_speech_sensitivity="START_SENSITIVITY_HIGH",
                    end_of_speech_sensitivity="END_SENSITIVITY_HIGH",
                    prefix_padding_ms=100,
                    silence_duration_ms=400,
                )
            )
        except Exception:
            cfg_kwargs["realtime_input_config"] = {
                "automatic_activity_detection": {
                    "start_of_speech_sensitivity": "START_SENSITIVITY_HIGH",
                    "end_of_speech_sensitivity": "END_SENSITIVITY_HIGH",
                    "prefix_padding_ms": 100,
                    "silence_duration_ms": 500,
                }
            }

        try:
            cfg_kwargs["temperature"] = 0.2
        except Exception:
            pass

        return types.LiveConnectConfig(**cfg_kwargs)



    async def _execute_tool(self, fc) -> types.FunctionResponse:
        _resp = await self._tool_dispatcher.execute(fc)
        try:
            _tool_name = getattr(fc, "name", "tool")
            _txt = str(getattr(_resp, "response", ""))[:400]
            if _txt:
                self._remember(f"[Herramienta {_tool_name}] {_txt}")
        except Exception:
            pass
        return _resp

    async def _send_realtime(self):
        _ready = getattr(self, '_session_ready', None)
        if _ready is not None:
            try:
                await asyncio.wait_for(_ready.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                pass
        _batch = []
        _SEND_EVERY = 1  # FIX #6: reduced from 2 for lower mic latency
        try:
            while True:
                try:
                    msg = await self.out_queue.get()
                    _batch.append(msg["data"])
                    if len(_batch) < _SEND_EVERY:
                        continue
                    blob = types.Blob(data=b"".join(_batch), mimeType="audio/pcm;rate=16000")
                    try:
                        await self.session.send_realtime_input(audio=blob)
                    except Exception as _send_err:
                        print(f"[ERIS] SEND FAILED: {type(_send_err).__name__}")
                        raise
                    _batch.clear()
                except Exception as e:
                    print(f"[ERIS] send_realtime error: {e}")
                    traceback.print_exc()
        finally:
            if _batch:
                try:
                    blob = types.Blob(data=b"".join(_batch), mimeType="audio/pcm;rate=16000")
                    await self.session.send_realtime_input(audio=blob)
                except Exception:
                    pass

    async def _listen_audio(self):
        print("[ERIS] 🎤 Mic iniciado")
        if sd is None:
            print("[ERIS] 🎤 sounddevice no disponible (sin PortAudio) — mic deshabilitado")
            return
        _ready = getattr(self, '_session_ready', None)
        if _ready is not None:
            try:
                await asyncio.wait_for(_ready.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                pass  # start anyway
        loop = asyncio.get_event_loop()

        def callback(indata, frames, time_info, status):
            # ── Si el mic abrió a su tasa nativa (48k/44.1k), convertir a 16k
            #    para Vosk/Gemini (constante SEND_SAMPLE_RATE aguas abajo). ──
            try:
                if mic_rate != SEND_SAMPLE_RATE:
                    rs = resample_int16(indata, mic_rate, SEND_SAMPLE_RATE)
                    if rs is not indata:
                        indata = rs
                        frames = len(rs)
            except Exception:
                pass
            # ── Modo suspensión: solo Vosk local para frases de despertar ──
            if getattr(self, "is_sleeping", False):
                if getattr(self, "vosk_recognizer", None):
                    _s = time.monotonic()
                    _lvl = np.abs(np.asarray(indata, dtype=np.int16)).mean() / 32768.0
                    _sleepvad = getattr(self, "_sleep_vad_win", None)
                    if _sleepvad is None:
                        _sleepvad = []
                        self._sleep_vad_win = _sleepvad
                    _sleepvad.append(_lvl)
                    if len(_sleepvad) > 4:
                        _sleepvad.pop(0)
                    _has_voice = sum(_sleepvad) / len(_sleepvad) > _WAKE_VAD_THRESHOLD
                    del _s, _lvl
                    if _has_voice:
                        audio_data = indata.tobytes()
                        if self.vosk_recognizer.AcceptWaveform(audio_data):
                            res = json.loads(self.vosk_recognizer.Result())
                            text = res.get("text", "").lower()
                            # Mismo matcher tolerante de nombre/frases que en modo normal
                            if _has_wake_word(text):
                                self.is_sleeping = False
                                self._open_wake_gate()
                                self.ui.set_state("LISTENING")
                                self.ui.write_log("SYS: Despierta!")
                                # Show window from tray
                                try:
                                    def _show():
                                        from core import bar_desk
                                        if not bar_desk.chosen():  # the bar is always in sight
                                            self.ui.show_and_activate()
                                        tray = self.ui.tray_icon
                                        if tray is not None:
                                            tray.showMessage("ERIS", "Estoy aqui. Dime.", tray.icon(), 3000)
                                    from PyQt6.QtCore import QTimer
                                    QTimer.singleShot(0, _show)
                                except Exception:
                                    pass
                                # Play wake sound
                                try:
                                    import winsound
                                    winsound.Beep(500, 200)
                                    winsound.Beep(700, 200)
                                except Exception:
                                    pass
                        else:
                            # Detección incremental: despertar apenas reconoce el nombre
                            try:
                                partial = json.loads(self.vosk_recognizer.PartialResult())
                                _pt = partial.get("partial", "").strip()
                                if len(_pt.split()) >= 2 and _has_wake_word(_pt):
                                    self.is_sleeping = False
                                    self._open_wake_gate()
                                    self.ui.set_state("LISTENING")
                                    self.ui.write_log("SYS: Despierta!")
                                    try:
                                        import winsound
                                        winsound.Beep(500, 200)
                                        winsound.Beep(700, 200)
                                    except Exception:
                                        pass
                            except Exception:
                                pass
                return

            with self._speaking_lock:
                eris_speaking = self._is_speaking

            # ── Micrófono silenciado: no cortar el habla por el propio echo cuando
            #    Eris habla (el analogico porta el altavoz). Solo nivel para el orbe. ──
            if self.ui.muted:
                if eris_speaking:
                    try:
                        rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2))) / 32768.0
                        self.ui.set_audio_level(min(1.0, rms * 15))
                    except Exception:
                        pass
                return

            # ── Half-duplex: mientras ERIS habla, el mic del portátil (analógico)
            #    porta el eco de su propio altavoz; cortarse por ese RMS crea un
            #    loop de auto-interrupción y Eris se silencia a sí misma. Solo
            #    actualizamos el nivel del orbe; el corte real por voz lo resuelve
            #    la API (Gemini live hace barge-in con el stream de mic que recibe). ──
            if eris_speaking:
                try:
                    rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2))) / 32768.0
                    self.ui.set_audio_level(min(1.0, rms * 15))
                except Exception:
                    rms = 0.0
                # ── Interrupción por voz (barge-in local VAD): el usuario le
                #    habla encima mientras Eris habla. Su propio altavoz hace
                #    eco en el mic, así que medimos un piso que sigue ESE eco:
                #    si el nivel lo supera con margen sostenido, es voz humana
                #    de verdad y cortamos el playback para escuchar. ──
                try:
                    _b = getattr(self, "_voice_barge_cfg", None)
                    if _b is None:
                        _api_cfg = {}
                        try:
                            _api_cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
                        except Exception:
                            pass
                        _b = {
                            "enabled": bool(_api_cfg.get("voice_barge_in", True)),
                            "threshold": float(_api_cfg.get("voice_barge_threshold", 3.0)),
                            "frames": int(_api_cfg.get("voice_barge_frames", 6)),
                        }
                        self._voice_barge_cfg = _b
                    if _b["enabled"] and not self.ui.muted:
                        floor = getattr(self, "_eris_echo_floor", 0.0)
                        nf = floor * 0.90 + rms * 0.10
                        self._eris_echo_floor = nf
                        if floor > 0.003 and rms > nf * _b["threshold"]:
                            self._interrupt_frames = getattr(self, "_interrupt_frames", 0) + 1
                        else:
                            self._interrupt_frames = 0
                        if self._interrupt_frames >= _b["frames"]:
                            self._interrupt_frames = 0
                            self._eris_echo_floor = 0.0
                            self._last_barge_ts = time.time()
                            try:
                                print("[ERIS] ⚡ Voz del usuario -> barge-in: corto y escucho.")
                                self.ui.write_log("SYS: Te escucho...")
                            except Exception:
                                pass
                            if self._loop:
                                try:
                                    asyncio.run_coroutine_threadsafe(self._drain_audio_queue(), self._loop)
                                except Exception:
                                    pass
                    else:
                        self._interrupt_frames = 0
                except Exception:
                    pass
                return
            gain = getattr(self, "_mic_gain", None)
            if gain is None:
                try:
                    from memory.config_manager import BASE_DIR
                    api_cfg_path = BASE_DIR / "config" / "api_keys.json"
                    if api_cfg_path.exists():
                        c = json.loads(api_cfg_path.read_text(encoding="utf-8"))
                        gain = float(c.get("mic_gain", 2.5))
                    else:
                        gain = 2.5
                except Exception:
                    gain = 2.5
                self._mic_gain = gain
            # ── FIX #4: AGC with noise floor estimation ──
            raw_rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2))) / 32768.0
            # Estimate noise floor (running average of quiet periods)
            if not hasattr(self, '_noise_floor'):
                self._noise_floor = 0.001
                self._noise_floor_samples = 0
            if raw_rms < self._noise_floor * 2:
                # Quiet period — update noise floor estimate
                self._noise_floor = self._noise_floor * 0.95 + raw_rms * 0.05
                self._noise_floor_samples += 1
            # Only amplify if signal is above noise floor (actual speech)
            if raw_rms > self._noise_floor * 3 and raw_rms > 0.0005:
                # Speech detected — boost to target
                dynamic_gain = min(gain * 1.6, 0.03 / raw_rms)
                dynamic_gain = max(gain * 0.5, min(dynamic_gain, gain * 2.5))
            else:
                # Noise only — use base gain (don't boost noise)
                dynamic_gain = gain * 0.5
            amplified = (indata.astype(np.float32) * dynamic_gain).clip(-32768, 32767).astype(np.int16)
            # Calculate RMS audio level for sphere visualization
            try:
                rms = float(np.sqrt(np.mean(amplified.astype(np.float32) ** 2))) / 32768.0
                # Mientras ERIS habla, el orbe se mueve con SU voz (nivel de
                # playback), no con el ruido ambiente del micro
                if not eris_speaking:
                    nf = max(getattr(self, '_noise_floor', 0.001), 0.0005)
                    lvl = rms / nf                      # señal sobre ruido: ~1 en silencio, >>1 al hablar
                    _now = time.monotonic()
                    if _now - getattr(self, '_last_orb_sent', 0) >= 0.040:
                        self.ui.set_orb_audio_level(min(1.0, lvl * 0.15))
                        self._last_orb_sent = _now
            except Exception:
                rms = 0.0
            data = amplified.tobytes()

            # ── Activación por nombre: el audio NO va a Gemini hasta oír "Eris" ──
            if self._wake_mode and not self._wake_gate_open:
                self._wake_buffer.append((data, rms >= _WAKE_SPEECH_THRESHOLD))
                self._wake_buffer_bytes += len(data)
                max_bytes = int(16000 * 2 * _WAKE_BUFFER_SECONDS)
                while self._wake_buffer_bytes > max_bytes and self._wake_buffer:
                    old, _ = self._wake_buffer.pop(0)
                    self._wake_buffer_bytes -= len(old)
                # VAD: en silencio NO alimentar Vosk (antes se llamaba 125x/s en
                # silencio → un core al 100% y la UI inerte, clics sin efecto).
                # El buffer sí se acumula (barato) para no perder el inicio.
                _speech = False
                try:
                    if rms is not None:
                        _win = getattr(self, "_wake_vad_win", None)
                        if _win is None:
                            _win = []
                            self._wake_vad_win = _win
                        _win.append(rms)
                        if len(_win) > 4:
                            _win.pop(0)
                        _speech = sum(_win) / len(_win) > _WAKE_VAD_THRESHOLD
                except Exception:
                    _speech = True
                if _speech and getattr(self, "vosk_recognizer", None):
                    if self.vosk_recognizer.AcceptWaveform(data):
                        res = json.loads(self.vosk_recognizer.Result())
                        text = res.get("text", "").lower()
                        if _has_wake_word(text):
                            self._open_wake_gate()
                    else:
                        # Detección incremental: abrir el gate apenas dice el
                        # nombre (no esperar al final de la oración) → menor latencia
                        try:
                            partial = json.loads(self.vosk_recognizer.PartialResult())
                            _pt = partial.get("partial", "").strip()
                            # FIX #2: Allow single-word wake (was >= 2, now >= 1)
                            if _pt and _has_wake_word(_pt):
                                self._open_wake_gate()
                        except Exception:
                            pass
                return

# ── Gate abierto (o modo libre): audio en vivo a Gemini ──
            if self._wake_mode:
                if rms >= _WAKE_SPEECH_THRESHOLD:
                    self._wake_last_activity = time.time()
                elif (not eris_speaking
                      and not getattr(self, "_auto_cont_on", False)
                      and (time.time() - self._wake_last_activity) > _WAKE_CONVO_TIMEOUT):
                    self._close_wake_gate()
                    try:
                        from core.session_summaries import finalize_session_summary
                        finalize_session_summary()
                    except Exception:
                        pass
                    return
            # ── FIX interferencia/echo-mi-misma: half-duplex cerrado + gate.
            #    El mic analógico porta el eco del propio altavoz de Eris.
            #    Mientra Eris HABLA no se manda su eco a Gemini (silencio limpio);
            #    solo reabre el canal cuando suena voz humana por encima del
            #    eco (barge-in local, _last_barge_ts) o cuando ya dejó de hablar.
            #    Además, si el nivel NO es voz (ruido de piso ya amplificado por
            #    el AGC), se envía silencio en vez del ruido → el ASR deja de
            #    alucinar letras de otros idiomas (árabe/tailandés). ──
            try:
                _ng = getattr(self, "_noise_gate_cfg", None)
                if _ng is None:
                    _api_cfg = {}
                    try:
                        _api_cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
                    except Exception:
                        pass
                    _ng = {
                        "enabled": bool(_api_cfg.get("mic_noise_gate", True)),
                        "level": float(_api_cfg.get("mic_noise_gate_level", 0.004)),
                        "speech_tail": float(_api_cfg.get("mic_speech_tail", 1.5)),
                    }
                    self._noise_gate_cfg = _ng
                _barge_ts = getattr(self, "_last_barge_ts", 0) or 0
                # ── Echo post-habla (reverb del altavoz): aunque _is_speaking ya
                #    volvió a False, el altavoz sigue sonando ~1s en la sala y el
                #    mic lo capta. Mientras ese tail esté vigente (y no haya
                #    barge-in humano real), se mantiene el silencio para que el
                #    ASR NO transcriba el eco como si el usuario hubiera hablado
                #    ("Tú:" fantasmas). Solo voz humana sostenida (> 1s después
                #    del ultimo speech) abre el canal. ──
                _tail = _ng.get("speech_tail", 1.5)
                _speech_end = getattr(self, "_speech_ended_ts", 0.0) or 0.0
                _in_tail = (time.time() - _speech_end) < _tail
                _es = eris_speaking or _in_tail
                if (_ng["enabled"] and ((_es or (rms is not None and rms < _ng["level"]))
                                        and (time.time() - _barge_ts) > 1.0)):
                    data = bytes(len(data))
            except Exception:
                pass
            loop.call_soon_threadsafe(self._put_audio_chunk, data)

        try:
            try:
                mic_device_idx = resolve_mic()
            except Exception:
                mic_device_idx = None
            # Linux: muchos mics abren SOLO a su tasa nativa (48k BT / 44.1k
            # analógico); el stream abre ahí y el callback resamplea a 16k.
            mic_rate = mic_opened_rate() if mic_device_idx is not None else SEND_SAMPLE_RATE
            if mic_device_idx is not None:
                try:
                    _mic_name = sd.query_devices(mic_device_idx)["name"]
                except Exception:
                    _mic_name = ""
            else:
                _mic_name = "(default)"
            print(f"[ERIS] 🎤 Mic seleccionado: {mic_device_idx} {_mic_name}")

            _mic_kw = dict(
                samplerate=mic_rate,
                channels=CHANNELS,
                dtype="int16",
                blocksize=max(64, int(round(CHUNK_SIZE * mic_rate / SEND_SAMPLE_RATE))),
                callback=callback,
            )
            try:
                mic_stream = sd.InputStream(device=mic_device_idx, **_mic_kw)
            except Exception as e:
                print(f"[ERIS] ⚠️ Mic '{mic_device_idx}' falló ({e}); usando default")
                mic_stream = sd.InputStream(device=None, **_mic_kw)

            with mic_stream:
                print("[ERIS] 🎤 Mic stream open")
                while True:
                    await asyncio.sleep(0.01)  # 10ms — máxima responsividad del mic
        except Exception as e:
            print(f"[ERIS] ❌ Mic: {e}")
            raise

    async def _receive_audio(self):
        print("[ERIS] 👂 Recv iniciado")
        # Signal: session ready once first WS message arrives
        if not hasattr(self, '_session_ready') or self._session_ready is None:
            self._session_ready = asyncio.Event()
        _first_msg = True
        _orig_recv = self.session._ws.recv
        async def _patched_recv(*a, **kw):
            nonlocal _first_msg
            msg = await _orig_recv(*a, **kw)
            if _first_msg:
                _first_msg = False
                self._session_ready.set()
            return msg
        self.session._ws.recv = _patched_recv
        out_buf, in_buf = [], []
        out_full = ""            # acumulador O(n) de la respuesta (sin joins por chunk)
        _clone_spk = None        # cloned voice: speaks each sentence as it arrives
        _mobile_buf = []         # batch para broadcast mobile (flush por frase)
        _first_chunk   = True
        _last_tool     = None   # track which tool was executing when error hit
        self._fi_early_fired = False   # Fish Audio: early synthesis fired this turn
        self._fi_early_buf = ""        # Fish Audio: NOT USED - kept for compat
        self._fi_synced_up_to = 0      # Fish Audio: NOT USED - kept for compat
        self._fi_sentences_spoken = "" # Fish Audio: exact text of sentences already sent to TTS
        self._fi_last_spoken_idx = 0   # Fish Audio: index into out_full for last spoken sentence end

        try:
            # ── FIX #1: Cache config reads (was reading JSON 25-50x/sec) ──
            _cached_tts_backend = "gemini"
            try:
                _cached_tts_backend = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8")).get("tts_backend", "gemini")
            except Exception:
                pass
            while True:
                async for response in self.session.receive():

                    if response.data:
                        if not self._stop_requested.is_set():
                            if _cached_tts_backend not in ("fish", "kokoro", "pykokoro", "edge", "sapi", *HER_VOICES):
                                self.audio_in_queue.put_nowait(response.data)
                                self._last_audio_ts = time.time()

                            # When a TTS backend, skip Gemini audio; TTS engine will be used

                    if response.server_content:
                        sc = response.server_content
                        
                        if getattr(sc, "interrupted", False):
                            # ── FIX #1: Don't drain — let remaining audio finish ──
                            # The "interrupted" flag means Gemini detected user voice,
                            # but with half-duplex this is often false-positive noise.
                            # Just log it; audio in queue will play out naturally.
                            self.ui.write_log("SYS: ⚡ Interrupción detectada (audio sigue).")

                        if sc.output_transcription and sc.output_transcription.text:
                            txt = _clean_transcript(sc.output_transcription.text)
                            if txt:
                                if _first_chunk:
                                    self.ui.clear_eris_response()
                                    _first_chunk = False
                                    self.ui.set_state("THINKING")
                                    try:
                                        from core.emotional_core import get_face_and_voice as _efc
                                        _voice_f, _face_f = _efc()
                                        self.ui.show_expression(_face_f, "")
                                    except Exception:
                                        pass
                                    # ── Pipeline pensar-antes-de-hablar: Eris
                                    #    piensa primero (estado emocional real
                                    #    + estilo) y lo muestra antes de hablar. ──
                                    try:
                                        self.ui.show_thought(self._derive_inner_thought(txt))
                                    except Exception:
                                        pass
                                    if self._first_transcript_time:
                                        now = time.time()
                                        print(f"[TIMING] ✅ First response chunk: +{now - self._first_transcript_time:.1f}s | text: {txt}")
                                # Chunks arrive without spaces and sometimes repeated:
                                # join them with every letter and a space between words.
                                out_full, frag = append_live_chunk(out_full, txt)
                                if frag:
                                    out_buf.append(frag)
                                    self.ui.stream_eris_chunk(frag)
                                    if _cached_tts_backend in HER_VOICES and self._stop_requested.is_set():
                                        if _clone_spk is not None:
                                            _clone_spk.cancel()  # stopped: drop what was not said
                                    elif _cached_tts_backend in HER_VOICES:
                                        try:
                                            if _clone_spk is None:
                                                _clone_spk = self._make_clone_speaker()
                                            _clone_spk.update(out_full)
                                        except Exception as _ecs:
                                            print(f"[ERIS] Cloned voice error: {_ecs}")
                                    # ── FIX #5: Debounce express_emotion (max 1x per 2s) ──
                                    if not hasattr(self, '_last_emo_time') or (time.time() - getattr(self, '_last_emo_time', 0)) > 2.0:
                                        self.ui.express_emotion(out_full)
                                        self._last_emo_time = time.time()
                                    # ── Fish Audio: accumulate text for single synthesis at turn_complete ──
                                    # DISABLED sentence streaming: each sentence = separate API call = gaps between sentences
                                    # Instead, accumulate full text and synthesize once at turn_complete for smooth audio
                                    if _cached_tts_backend == "fish":
                                        pass  # Text accumulates in out_full, synthesized at turn_complete
                                    # Broadcast a mobile agrupado por frase (evita flood)
                                    _mobile_buf.append(frag)
                                    _m_joined = "".join(_mobile_buf)
                                    if _m_joined.rstrip().endswith((".", "!", "?", "\n", ":", ";")) or len(_m_joined) >= 150:
                                        if _mobile_broadcast:
                                            _mobile_broadcast(_m_joined)
                                        _mobile_buf = []

                        if sc.input_transcription and sc.input_transcription.text:
                            txt = _clean_transcript(sc.input_transcription.text)
                            if txt:
                                if not self._first_transcript_time:
                                    self._first_transcript_time = time.time()
                                    print(f"[TIMING] 🔍 Input transcript: {txt}")
                                in_buf.append(txt)

                        if sc.turn_complete:
                            _stopped_turn = self._stop_requested.is_set()
                            self._stop_requested.clear()
                            # NOTE: _turn_done_event.set() moved AFTER TTS synthesis to prevent audio cutoff
                            full_in = " ".join(in_buf).strip()
                            if full_in and not full_in.startswith("[AUTO-CONTINUACIÓN]") and full_in != self._last_text_trigger:
                                self.ui.write_log(f"Tú: {full_in}")
                                threading.Thread(target=self._fire_phrase_triggers, args=(full_in,), daemon=True).start()
                            # ── Auto-continuación: si el usuario pidió una tarea por
                            #    voz, armar el modo para que Eris siga sola. Si el
                            #    usuario habla de nuevo, el modo suelto para que la
                            #    nueva instrucción tenga prioridad. El nudge interno
                            #    ([AUTO-CONTINUACIÓN]...) se excluye para no suicidar
                            #    el modo con su propio avance. ──
                            try:
                                if (full_in and full_in != self._last_text_trigger
                                        and not full_in.startswith("[AUTO-CONTINUACIÓN]")):
                                    if self._auto_cont_on:
                                        self._auto_cont_on = False
                                        print("[ERIS] 🛑 Usuario intervino — auto-continuación fuera")
                                    self._arm_auto_continue(full_in)
                            except Exception:
                                pass
                            # Reacción emocional también en la vía por voz
                            if full_in and full_in != self._last_text_trigger:
                                if react_to_user_interaction:
                                    threading.Thread(target=react_to_user_interaction, daemon=True).start()
                                if _eg_on_user_msg:
                                    threading.Thread(target=lambda: _eg_on_user_msg(None, full_in), daemon=True).start()
                                try:
                                    from core.emotional_state import react_to_user_text
                                    _face = react_to_user_text(full_in)
                                    if _face:
                                        self.ui.show_expression(_face)
                                except Exception:
                                    pass
                            # Activación por nombre: la conversación queda abierta
                            # (no repetir "Eris") hasta que el usuario la cierre con
                            # una frase de cierre o por inactividad
                            if self._wake_mode:
                                self._wake_last_activity = time.time()
                                if self._is_end_conversation(full_in):
                                    self._close_wake_gate()
                                    try:
                                        from core.session_summaries import finalize_session_summary
                                        _s_path = finalize_session_summary()
                                        if _s_path:
                                            self.ui.write_log(f"SYS: 💾 Resumen de sesión guardado en Obsidian.")
                                    except Exception:
                                        pass
                                elif not self._is_speaking:
                                    # Respuesta solo texto: volver a escuchar
                                    self.ui.set_state("LISTENING")
                            # ── Self-improvement cycle (async, non-blocking) ──
                            try:
                                if full_in and out_full:
                                    _si_context = {"session_id": getattr(self, '_session_id', '')}
                                    threading.Thread(
                                        target=_run_self_improvement,
                                        args=(full_in, out_full, _si_context),
                                        daemon=True
                                    ).start()
                            except Exception:
                                pass
                            # ── Cognitive Cycle post-interaccion (async, non-blocking) ──
                            try:
                                threading.Thread(
                                    target=self._run_cognitive_cycle,
                                    args=("interaction",),
                                    daemon=True
                                ).start()
                            except Exception:
                                pass
                            # Flush restante del broadcast mobile
                            if _mobile_buf and _mobile_broadcast:
                                _mobile_broadcast("".join(_mobile_buf))
                            _mobile_buf = []
                            # Persistir turno en contexto de reconexión
                            if full_in:
                                self._remember(f"Usuario: {full_in}")
                                # Guardar lo que el usuario pidió como tarea activa
                                if not self._active_task or len(full_in) > 20:
                                    self._active_task = full_in[:300]
                            if out_full:
                                self._remember(f"ERIS: {out_full}")
                                self._last_tool_context = f"Última respuesta: {out_full[:200]}"
                                # ── Auditoría de veracidad: cruzar lo que dijo contra el registro real
                                #    de tools (no inventar éxitos). Si se detecta
                                #    una afirmación sin respaldo, se anota la
                                #    corrección EN MEMORIA para que la mentira no
                                #    quede guardada como verdad. ──
                                try:
                                    from core.truth_audit import audit_turn
                                    _audit_flags = audit_turn(out_full)
                                    if _audit_flags:
                                        self._remember(
                                            f"AUDITORÍA DE VERACIDAD — en mi última respuesta "
                                            f"afirmé: '{out_full[:140]}' pero el registro real "
                                            f"muestra lo contrario: {_audit_flags[0][:140]}. "
                                            f"Lo reconozco y no lo vuelvo a afirmar sin verificar."
                                        )
                                except Exception:
                                    pass
                                # ── Guardrail anti-repetición: guarda la respuesta
                                #    final y detecta muletillas/reconstrucciones. ──
                                try:
                                    from core.repetition_guard import remember_reply
                                    remember_reply(out_full)
                                except Exception:
                                    pass
                                # ── Telegram: si el turno vino del chat, reenviar
                                #    la respuesta completa de ERIS allí. ──
                                try:
                                    _tgb = getattr(self, "_telegram_bridge", None)
                                    if _tgb and _tgb.is_pending_chat():
                                        _tgb.send(out_full)
                                except Exception:
                                    pass
                            # ── Resumen de sesión (memoria liviana, no historial) ──
                            try:
                                if full_in or out_full:
                                    from core.session_summaries import record_exchange
                                    record_exchange(full_in, out_full)
                            except Exception:
                                pass
                                                        # ── Fish Audio: synthesize full response at once (smooth, no gaps) ──
                            if _cached_tts_backend == "fish" and out_full.strip():
                                def _fish_play(_txt=out_full):
                                    try:
                                        _lf = asyncio.new_event_loop()
                                        try:
                                            from core.tts_engine import synthesize
                                            async def _do_fish():
                                                _femo = "neutral"
                                                try:
                                                    from core.emotional_core import get_face_and_voice
                                                    _femo = get_face_and_voice()[0]
                                                except Exception:
                                                    pass
                                                pcm = await synthesize(_txt, backend="fish", emotion=_femo)
                                                if pcm and len(pcm) > 100:
                                                    self.audio_in_queue.put_nowait(pcm)
                                            _lf.run_until_complete(_do_fish())
                                        finally:
                                            _lf.close()
                                    except Exception as _efi:
                                        print(f"[ERIS] Fish Audio error: {_efi}")
                                    finally:
                                        if self._turn_done_event:
                                            self._turn_done_event.set()
                                threading.Thread(target=_fish_play, daemon=True).start()
                                print(f"[ERIS] Fish Audio: {out_full[:60]}...")
                            # ── Kokoro/edge local: sentence-chunked synthesis (low latency, in order) ──
                            elif _cached_tts_backend in ("kokoro", "pykokoro", "edge") and out_full.strip():
                                import time as _t
                                if hasattr(self, '_response_start_ts'):
                                    print(f"[TIMING] TTS synthesis starting at {_t.time():.3f} (latency so far: {_t.time() - self._response_start_ts:.2f}s)", flush=True)
                                def _kokoro_play(_txt=out_full, _tb=_cached_tts_backend):
                                    try:
                                        import re as _kk_re
                                        _parts = [p for p in _kk_re.split(r'(?<=[.!?\n])', _txt) if p.strip()]
                                        if not _parts:
                                            _parts = [_txt]
                                        print(f"[ERIS][dbg] kokoro_play start backend={_tb} chunks={len(_parts)} textlen={len(_txt)}", flush=True)
                                        _lf = asyncio.new_event_loop()
                                        try:
                                            from core.tts_engine import synthesize
                                            async def _do_kokoro(_chunks=_parts):
                                                # ── Streaming local: prefetch solapado.
                                                #    Mientras suena la frase actual, la siguiente YA
                                                #    se está sintetizando → cero huecos entre frases
                                                #    (voz local continua, no entrecortada). ──
                                                import asyncio as _k_as
                                                async def _synth(_s, _tb=_tb):
                                                    try:
                                                        _r = await synthesize(_s.strip(), backend=_tb)
                                                        print(f"[ERIS][dbg] synth {_tb} bytes={len(_r) if _r else 0}", flush=True)
                                                        return _r
                                                    except Exception as _tts_error:
                                                        print(f"[ERIS] TTS {_tb} falló: {type(_tts_error).__name__}: {_tts_error}", flush=True)
                                                        return None
                                                _pend = _k_as.create_task(_synth(_chunks[0]))
                                                for _j, _s2 in enumerate(_chunks[1:], start=1):
                                                    _nxt = (_k_as.create_task(_synth(_s2))
                                                            if _j < len(_chunks) else None)
                                                    _pcm = await _pend
                                                    print(f"[ERIS][dbg] chunk {_j} pcm={len(_pcm) if _pcm else 0}", flush=True)
                                                    if _pcm and len(_pcm) > 100:
                                                        try:
                                                            self.audio_in_queue.put_nowait(_pcm)
                                                        except Exception as _qe:
                                                            print(f"[ERIS][dbg] enqueue chunk {_j} failed: {_qe!r}", flush=True)
                                                    _pend = _nxt
                                                _pcm = await _pend
                                                print(f"[ERIS][dbg] last chunk pcm={len(_pcm) if _pcm else 0}", flush=True)
                                                if _pcm and len(_pcm) > 100:
                                                    try:
                                                        self.audio_in_queue.put_nowait(_pcm)
                                                        import time as _t
                                                        if hasattr(self, '_response_start_ts'):
                                                            print(f"[TIMING] First audio enqueued at {_t.time():.3f} (total latency: {_t.time() - self._response_start_ts:.2f}s)", flush=True)
                                                            del self._response_start_ts
                                                    except Exception as _qe2:
                                                        print(f"[ERIS][dbg] enqueue last failed: {_qe2!r}", flush=True)
                                            _lf.run_until_complete(_do_kokoro())
                                        finally:
                                            _lf.close()
                                    except Exception as _ekk:
                                        import traceback as _kk_tb
                                        print(f"[ERIS] Kokoro error ({type(_ekk).__name__}: {_ekk})", flush=True)
                                        _kk_tb.print_exc()
                                        print(f"[ERIS] Kokoro error traceback end", flush=True)
                                    finally:
                                        if self._turn_done_event:
                                            self._turn_done_event.set()
                                threading.Thread(target=_kokoro_play, daemon=True).start()
                                print(f"[ERIS] 🎙️ {_cached_tts_backend}: {out_full[:60]}...")
                            # ── Her own voice (cloned or ElevenLabs), streamed into the player ──
                            elif _cached_tts_backend in HER_VOICES and _stopped_turn:
                                if _clone_spk is not None:
                                    _clone_spk.cancel()  # stopped: never flush the rest
                                _clone_spk = None
                                if self._turn_done_event:
                                    self._turn_done_event.set()
                            elif _cached_tts_backend in HER_VOICES:
                                try:
                                    if _clone_spk is None:
                                        _clone_spk = self._make_clone_speaker()
                                    _clone_spk.finish(out_full)
                                except Exception as _ecl:
                                    print(f"[ERIS] Cloned voice error: {_ecl}")
                                    if self._turn_done_event:
                                        self._turn_done_event.set()
                                _clone_spk = None
                                if out_full.strip():
                                    print(f"[ERIS] 🎙️ {_cached_tts_backend}: {out_full[:60]}...")
                            # ── SAPI local (Windows, 100% offline): sintetizar con Windows SAPI ──
                            elif _cached_tts_backend == "sapi" and out_full.strip():
                                def _sapi_play(_txt=out_full):
                                    try:
                                        _lf = asyncio.new_event_loop()
                                        try:
                                            from core.tts_engine import synthesize
                                            async def _do_sapi():
                                                pcm = await synthesize(_txt, backend="sapi")
                                                if pcm and len(pcm) > 100:
                                                    try:
                                                        self.audio_in_queue.put_nowait(pcm)
                                                    except Exception:
                                                        pass
                                            _lf.run_until_complete(_do_sapi())
                                        finally:
                                            _lf.close()
                                    except Exception as _esi:
                                        print(f"[ERIS] SAPI error: {_esi}")
                                    finally:
                                        if self._turn_done_event:
                                            self._turn_done_event.set()
                                threading.Thread(target=_sapi_play, daemon=True).start()
                                print(f"[ERIS] 🎙️ SAPI: {out_full[:60]}...")
                            else:
                                if self._turn_done_event:
                                    self._turn_done_event.set()
                            # ── Memoria episódica de largo plazo: guardar solo
                            #    turnos significativos, en hilo daemon ──
                            try:
                                if full_in and out_full and len(full_in) >= 10:
                                    _mem_evt = (
                                        f"Conversación: usuario preguntó \"{full_in[:140]}\" "
                                        f"y ERIS respondió \"{out_full[:140]}\""
                                    )
                                    threading.Thread(
                                        target=_store_episode,
                                        args=(_mem_evt, "conversation", 0.6),
                                        daemon=True,
                                    ).start()
                            except Exception:
                                pass
                            # ── Auto-continuación: si hay tarea en curso y Eris usó
                            #    tools sin declarar TAREA COMPLETA, empujarla a seguir
                            #    sola (sin que el usuario deba decir "dale"). ──
                            try:
                                if self._auto_cont_on:
                                    asyncio.create_task(
                                        self._maybe_push_auto_continue(out_full or "")
                                    )
                            except Exception:
                                pass
                            in_buf = []
                            out_buf = []
                            out_full = ""
                            _first_chunk = True
                            self._fi_early_fired = False
                            self._fi_early_buf = ""
                            self._fi_synced_up_to = 0
                            self._fi_sentences_spoken = ""
                            self._fi_last_spoken_idx = 0

                    if response.tool_call:
                        self.ui.clear_eris_response()
                        self.ui.set_state("THINKING")
                        _first_chunk = True
                        # ── FIX #2 (mejorado): drain SOLO audio viejo ──
                        # Vaciar la cola de audio corta a ERIS a mitad de frase
                        # cuando llega un tool_call entre oraciones. Ahora solo se
                        # descarta si no hay audio fluyendo hace >2.5s (stale);
                        # si está hablando, el resto del turno sigue fluido.
                        _last_audio = getattr(self, '_last_audio_ts', 0.0)
                        _audio_stale = (time.time() - _last_audio) > 2.5
                        if _audio_stale and not self._is_speaking:
                            try:
                                while not self.audio_in_queue.empty():
                                    self.audio_in_queue.get_nowait()
                                self.set_speaking(False)
                            except Exception:
                                pass
                        fcs = response.tool_call.function_calls
                        for fc in fcs:
                            print(f"[ERIS] 📞 {fc.name}")
                            _last_tool = fc.name
                        self._auto_cont_turn_used_tools = True
                        # Guardar contexto de tarea activa para reconexión
                        _tool_names = ", ".join(fc.name for fc in fcs)
                        self._active_task = f"Ejecutando tool(s): {_tool_names}"
                        self._last_tool_context = f"Tools en curso: {_tool_names}"
                        # Execute all tool calls in parallel when there are multiple
                        if len(fcs) > 1:
                            tasks = [asyncio.create_task(self._execute_tool(fc)) for fc in fcs]
                            fn_responses = list(await asyncio.gather(*tasks))
                        else:
                            fn_responses = [await self._execute_tool(fcs[0])]
                        try:
                            await self.session.send_tool_response(
                                function_responses=fn_responses
                            )
                            _last_tool = None  # only clear AFTER successful send
                            # Tools completados exitosamente — actualizar contexto de tarea
                            self._last_tool_context = f"Tools completados: {', '.join(r.name for r in fn_responses)}"
                        except Exception as tool_err:
                            print(f"[ERIS] ❌ send_tool_response failed: {tool_err}")
                            # ── Resilient: save results for delivery on reconnect ──
                            try:
                                from core.resilient import get_manager
                                _rm = get_manager()
                                for resp in fn_responses:
                                    _rm.save_result_for_delivery(resp.name, str(resp.response)[:5000])
                                print("[RESILIENT] 💾 Tool results saved for later delivery")
                            except Exception as _re:
                                print(f"[RESILIENT] Error saving results: {_re}")
                            raise
        except Exception as e:
            # ── Drain remaining audio before session dies (prevent mid-word cutoff) ──
            try:
                if self.audio_in_queue and not self.audio_in_queue.empty():
                    _chunks = []
                    while not self.audio_in_queue.empty():
                        try:
                            _chunks.append(self.audio_in_queue.get_nowait())
                        except Exception:
                            break
                    if _chunks:
                        print(f"[ERIS] 🔊 Draining {len(_chunks)} remaining audio chunks before reconnect")
            except Exception:
                pass
            msg  = str(e)
            code = getattr(e, "status_code", 0) or getattr(e, "code", 0) or 0
            # Detect 1011 (internal server error) regardless of exception type
            if code == 1011 or "1011" in msg or "Internal error" in msg:
                tool_info = f" durante '{_last_tool}'" if _last_tool else ""
                print(f"[ERIS] ⚡ API 1011{tool_info} — reconectando...")
                self._api_1011_tool = _last_tool
            elif code == 1008 or "1008" in msg or "policy violation" in msg.lower():
                print(f"[ERIS] ⚠️ Sesión cerrada por la API (1008, política). Reconectando...")
            else:
                print(f"[ERIS] ❌ Recv: {e}")
                traceback.print_exc()
            raise

    async def _play_audio(self):
        print("[ERIS] 🔊 Play iniciado")
        _np = np  # alias used by both the Windows and Linux writers
        samples_played = 0

        # ── Audio playback: pacat en Linux, sounddevice en Windows ──
        _IS_WIN = sys.platform == "win32"
        _sd = None
        if _IS_WIN:
            try:
                import sounddevice as _sd_mod
                _sd = _sd_mod
            except Exception:
                _sd = None

        if _IS_WIN and _sd is not None:
            # Windows: usar sounddevice RawOutputStream (pacat no existe)
            import numpy as _np  # noqa: E402
            _sd_stream = None
            _sd_device = None
            # El índice guardado en config se desfasa cuando se conectan o
            # desconectan dispositivos USB. resolve_speaker() valida que el
            # dispositivo tenga salida real y sanea el config; si el índice
            # guardado apunta a un micrófono, la apertura fallaba y Eris
            # quedaba muda aunque Gemini entregara audio.
            try:
                from core.audio_config import resolve_speaker as _resolve_speaker
                _sd_device = _resolve_speaker()
            except Exception as _rs_e:
                print(f"[ERIS] ⚠️ resolve_speaker falló: {_rs_e}")
                _sd_device = None
            _open_errors = []
            _candidates = ([_sd_device] if _sd_device is not None else []) + [None]
            # Tasa ORIGEN del audio en la cola: Gemini Live nativo y
            # core.tts_engine (mp3_to_pcm_int16) entregan SIEMPRE 24 kHz.
            _SRC_RATE = 24000
            _out_rate = None
            for _cand in _candidates:
                # Abrir a una tasa que el dispositivo REALMENTE reproduzca. Un
                # endpoint virtual (FxSound) acepta abrir a 24 kHz pero entrega
                # SILENCIO; su tasa por defecto (44100/48000) sí suena. Si la
                # tasa por defecto difiere de 24 kHz, se abre a esa y se
                # remuestrea cada bloque en _write_audio.
                _try_rate = _SRC_RATE
                try:
                    _dev_for_rate = _cand if _cand is not None else _sd.default.device[1]
                    _def_rate = int(_sd.query_devices(_dev_for_rate)["default_samplerate"])
                    if _def_rate and _def_rate != _SRC_RATE:
                        _try_rate = _def_rate
                except Exception:
                    _try_rate = _SRC_RATE
                try:
                    _sd_stream = _sd.RawOutputStream(
                        device=_cand,
                        samplerate=_try_rate, channels=1, dtype="int16",
                        blocksize=max(240, _try_rate // 10),
                    )
                    _sd_stream.start()
                    _sd_device = _cand
                    _out_rate = _try_rate
                    break
                except Exception as _e:
                    _open_errors.append(f"device={_cand}@{_try_rate}: {_e}")
                    _sd_stream = None
            if _sd_stream is not None:
                if _sd_device is not None:
                    try:
                        _sd_name = str(_sd.query_devices(_sd_device)["name"])
                    except Exception:
                        _sd_name = str(_sd_device)
                else:
                    _sd_name = "default"
                print(f"[ERIS] 🎧 Audio: sounddevice RawOutputStream iniciado (Windows, device={_sd_device} '{_sd_name}')")
            else:
                print("[ERIS] ❌ Sin salida de audio: " + " | ".join(_open_errors))
                try:
                    self.ui.write_log("SYS: ❌ No pude abrir la salida de audio. Revisá Ajustes > Voz.")
                except Exception:
                    pass

            def _write_audio(data):
                if _sd_stream is not None:
                    try:
                        arr = _np.frombuffer(data, dtype=_np.int16)
                        if arr.size:
                            # Remuestrear 24 kHz -> tasa del stream (p. ej. 44100)
                            # para que el endpoint la reproduzca (24 kHz = silencio).
                            if _out_rate and _out_rate != _SRC_RATE:
                                arr = resample_int16(arr, _SRC_RATE, _out_rate)
                            rms = float(_np.sqrt(_np.mean(arr.astype(_np.float32) ** 2))) / 32768.0
                            _n = getattr(self, '_dbg_writes', 0) + 1
                            self._dbg_writes = _n
                            if _n <= 6:
                                _peak = int(_np.max(_np.abs(arr)))
                                print(f"[ERIS][dbg] write_audio #{_n} samples={arr.size} peak={_peak} rms={rms:.4f} rate={_out_rate}", flush=True)
                            _sd_stream.write(arr.tobytes())
                            self.ui.set_audio_level(min(1.0, rms * 12))
                    except Exception as _we:
                        print(f"[ERIS][dbg] write_audio error: {_we!r}", flush=True)
                else:
                    self.ui.set_audio_level(0)

            def _paplayer_stop():
                if _sd_stream is not None:
                    try:
                        _sd_stream.stop()
                        _sd_stream.close()
                    except Exception:
                        pass
        else:
            # Linux: pacat (PulseAudio/PipeWire)
            _pa_proc = None
            _pa_lock = threading.Lock()

            def _paplayer_write(data):
                try:
                    _pa_lock.acquire(timeout=2)
                    try:
                        if _pa_proc and _pa_proc.stdin and not _pa_proc.stdin.closed:
                            try:
                                _pa_proc.stdin.write(data)
                                _pa_proc.stdin.flush()
                            except (BrokenPipeError, OSError):
                                print(f"[ERIS] ⚠️ pacat dejó de aceptar audio (exit={_pa_proc.poll()})")
                    finally:
                        _pa_lock.release()
                except Exception:
                    pass

            def _paplayer_stop():
                nonlocal _pa_proc
                try:
                    _pa_lock.acquire(timeout=2)
                    try:
                        if _pa_proc:
                            try:
                                _pa_proc.stdin.close()
                            except Exception:
                                pass
                            try:
                                _pa_proc.terminate()
                                _pa_proc.wait(timeout=2)
                            except Exception:
                                _pa_proc.kill()
                    finally:
                        _pa_lock.release()
                        _pa_proc = None
                except Exception:
                    pass

            try:
                _pa_proc = subprocess.Popen(
                    ["pacat", "--rate=24000",
                     "--format=S16LE", "--channels=1"],
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                )
                print("[ERIS] 🎧 Audio: pacat iniciado (PulseAudio)")
            except Exception as e:
                print(f"[ERIS] ⚠️ pacat no disponible ({e})")
                _pa_proc = None

            def _write_audio(data):
                if _pa_proc is not None:
                    _paplayer_write(data)
                    try:
                        arr = _np.frombuffer(data, dtype=_np.int16)
                        if arr.size:
                            rms = float(_np.sqrt(_np.mean(arr.astype(_np.float32) ** 2))) / 32768.0
                            self.ui.set_audio_level(min(1.0, rms * 12))
                    except Exception:
                        pass
                else:
                    self.ui.set_audio_level(0)

        async def _audio_loop():
            _stop_req = getattr(self, '_stop_requested', None)
            while True:
                if _stop_req and _stop_req.is_set():
                    print("[ERIS] ⏹ Play thread: stop requestado")
                    break

                try:
                    _pcm_raw = await asyncio.wait_for(self.audio_in_queue.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue
                except asyncio.CancelledError:
                    break
                except Exception as _qerr:
                    # La cola puede estar rota tras reconexión — reintentar en 0.3s
                    await asyncio.sleep(0.3)
                    continue

                if _pcm_raw is None:
                    continue

                try:
                    _pcm = base64.b64decode(_pcm_raw) if isinstance(_pcm_raw, str) else _pcm_raw
                except Exception:
                    continue

                if len(_pcm) < 8:
                    continue

                _write_audio(_pcm)
                # Broadcast audio to connected WebSocket agents (server mode)
                if _ws_broadcast_audio is not None:
                    try:
                        _ws_broadcast_audio(_pcm)
                    except Exception:
                        pass

            print("[ERIS] 🔇 Play thread: fin del loop de audio (cleanup)")
            try:
                _paplayer_stop()
            except Exception:
                pass

        await _audio_loop()
