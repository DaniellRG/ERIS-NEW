"""Cascade voice (mic -> Whisper -> text brain -> cloned voice), moved verbatim from main.ErisLive (T4 slice 4).

``ErisLive`` inherits this mixin, so every method keeps its name and its ``self``.
"""
import asyncio
import json
import os
import numpy as np
import threading
import time
from core.audio_config import CHANNELS
from core.audio_config import SEND_SAMPLE_RATE
from core.audio_config import mic_opened_rate
from core.audio_config import resample_int16
from core.audio_config import resolve_mic
from core.audio_config import resolve_speaker
from core.logging_setup import API_CONFIG_PATH
from core.runtime.helpers import _WAKE_CONVO_TIMEOUT
from core.runtime.sound import sd
from core.speech_text import calls_her


_ON_IT = ("Dale, me pongo con eso.", "Va, lo hago yo.", "Ya mismo, dejámelo a mí.",
          "Me encargo, dame un ratito.", "Voy con eso.")


_ANSWER_WINDOW = 25.0  # seconds he has to answer a question she started with


class CascadeMixin:
    def _cascade_voice_enabled(self) -> bool:
        """``voice_pipeline: "cascade"`` replaces Gemini Live for voice."""
        try:
            cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return False
        return cfg.get("voice_pipeline") == "cascade" and self._gemini_text_chat is not None

    def _still_talking(self, began: float) -> bool:
        """Their talk goes on while she works or speaks, and for a while after the last word of either:
        counted from his alone, a long answer used up all the time he had to go on."""
        if self._is_speaking or getattr(self, "_turn_busy", False):
            return True
        return began - max(self._wake_last_activity, self._speech_ended_ts) <= _WAKE_CONVO_TIMEOUT

    def _answers_her(self, began: float) -> bool:
        """She asked him something on her own and this is his voice: he need not say her name."""
        return (getattr(self, "_asked_him", False) and getattr(self, "_knows_his_voice", False)
                and began - self._speech_ended_ts <= _ANSWER_WINDOW)

    def _cascade_accept(self, text: str):
        """Wake-word mode on the transcript: answer only inside a conversation."""
        if not self._wake_mode:
            return text
        now = time.time()
        began = now - getattr(getattr(self, "_cascade_voice_obj", None), "heard_seconds", 0.0)
        if self._wake_gate_open and not self._still_talking(began):
            self._close_wake_gate()
        if not self._wake_gate_open:
            if not (calls_her(text) or self._answers_her(began)):
                return None
            self._open_wake_gate()
        self._asked_him = False
        self._wake_last_activity = now
        if self._is_end_conversation(text):
            self._close_wake_gate()
        return text

    def _wake_idle_check(self) -> None:
        """Back to standby when their talk is over, so the orb shows whether she still listens."""
        if self._wake_mode and self._wake_gate_open and not getattr(self.ui, "muted", False) \
                and not self._still_talking(time.time()):
            self._close_wake_gate()

    async def _watch_the_talk(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            try:
                self._wake_idle_check()
            except Exception as exc:
                print(f"[ERIS] Wake check: {type(exc).__name__}: {exc}")

    def _cascade_speak(self, text: str) -> None:
        """Speak a whole reply with her own voice (Edge for a block it cannot say).

        The reply goes out in short blocks (``VOICE_BLOCK_CHARS``): the next one is
        generated while the current one plays, in one output stream.
        ``_cascade_interrupt()`` (barge-in) cuts the stream and skips the rest.
        """
        from core import eleven_voice, voice_clone_client
        from core.cascade_voice import (PAID_AHEAD_S, VOICE_BLOCK_CHARS, open_speaker, play_blocks,
                                        split_for_voice)
        from core.audio_config import resolve_speaker
        from core import eris_body, voice_meter

        hush = self._cascade_hush
        hush.clear()

        def speaker(device):
            return sd.RawOutputStream(samplerate=24000, channels=1, dtype="int16", device=device)

        def player(chunks):
            with open_speaker(speaker, resolve_speaker()) as out:
                delay = getattr(out, "latency", 0.0)
                delay = float(delay) if isinstance(delay, (int, float)) else 0.0
                for chunk in chunks:
                    eris_body.voice(chunk, 24000, delay)  # her lips
                    voice_meter.voice(chunk, 24000, delay)  # her sound bars
                    arr = np.frombuffer(chunk, dtype=np.int16)
                    if arr.size:
                        rms = float(np.sqrt(np.mean((arr.astype(np.float32) / 32768.0) ** 2)))
                        self.ui.set_audio_level(min(1.0, rms * 12))
                    out.write(chunk)

        def edge(block: str) -> bytes:
            from core.tts_engine import synthesize
            pcm = asyncio.run(synthesize(block, backend="edge"))
            return pcm if pcm and len(pcm) > 100 else b""

        eris_body.saying(text)
        self.set_speaking(True)
        try:
            play_blocks(split_for_voice(text, VOICE_BLOCK_CHARS), feed=voice_clone_client.feed_queue,
                        fallback=edge, play=player, hush=hush,
                        ahead=PAID_AHEAD_S if eleven_voice.usable() else None)
        finally:
            eris_body.hush()
            voice_meter.hush()
            self.ui.set_audio_level(0)
            self.set_speaking(False)

    @property
    def _cascade_hush(self) -> threading.Event:
        hush = getattr(self, "_cascade_hush_event", None)
        if hush is None:
            hush = self._cascade_hush_event = threading.Event()
        return hush

    def _cascade_interrupt(self) -> None:
        """Barge-in: stop the reply ERIS is speaking now."""
        print("[ERIS] ✋ Interrumpida por voz")
        self._cascade_hush.set()

    def _cascade_barge_in_enabled(self) -> bool:
        try:
            cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return True
        return bool(cfg.get("cascade_barge_in", True))

    def _cascade_transcriber(self):
        """What the mic heard, as text (``core/speech_text.py``)."""
        from core import speech_text
        speech_text.warm_up()
        return speech_text.transcribe

    def _cascade_respond(self, text: str):
        """Answer a spoken turn; the owner spoke, so he is present again."""
        self._last_user_interaction = time.time()
        from core import eris_body
        eris_body.heard(text)
        try:
            from core.emotional_core import appraise_user_text
            appraise_user_text(text)  # typed turns already do it (text_router)
            from actions.emotional_growth import on_user_message
            on_user_message(None, text)
        except Exception as exc:
            print(f"[ERIS] Feeling failed: {exc}")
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
        from core import discord_bot, learning_log
        if reply := discord_bot.desktop_call(text):
            return reply
        chat = self._gemini_text_chat
        chat.before_long_work = self._cascade_on_it
        try:
            with learning_log.channel("cascade"):  # the reply is logged as a spoken one
                return self._gemini_get_response(text)
        finally:
            chat.before_long_work = None

    def _cascade_on_it(self, tool: str) -> None:
        """Say one short line before work that takes a while, instead of a long silence."""
        from core.variety import pick
        voice = getattr(self, "_cascade_voice_obj", None)
        if voice is not None and not getattr(self.ui, "muted", False):
            voice.say_now(pick("on_it", _ON_IT))
            self.ui.set_state("THINKING")

    def _mouse_note(self, text: str) -> None:
        """She waits while he uses the PC, or goes on: in the log and out loud."""
        self.ui.write_log("[MOUSE] " + text)
        voice = getattr(self, "_cascade_voice_obj", None)
        if voice is not None and not getattr(self.ui, "muted", False):
            voice.say_now(text)

    def _cascade_owner_check(self):
        """Owner-only listening (``voice_owner_only``): another voice is ignored."""
        from core import speaker_gate
        try:
            cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
        gate = speaker_gate.from_config(cfg)
        if gate is None:
            return lambda audio: None
        if gate.enrolled() and gate.warm_up():
            self._knows_his_voice = True
            print("[ERIS] Solo tu voz: activo")
        elif not gate.enrolled():
            print("[ERIS] Solo tu voz: sin perfil (python scripts/voice_enroll.py)")
        return gate.is_owner

    def _cascade_detector(self):
        """Utterance detector; with the end-of-turn model when it loads."""
        from core import smart_turn
        from core.cascade_voice import UtteranceDetector
        try:
            cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
        model = smart_turn.from_config(cfg)
        if model is None or not model.warm_up():
            return UtteranceDetector()
        print("[ERIS] Fin de turno inteligente: activo")
        return UtteranceDetector(end_of_turn=model.is_complete)

    async def _run_cascade_voice(self):
        from core import work_stop
        from core.cascade_voice import CascadeVoice
        self.ui.write_log("SYS: 🎙️ Voz en cascada: te escucho y respondo con mi voz.")
        transcribe = await asyncio.to_thread(self._cascade_transcriber)
        is_owner = await asyncio.to_thread(self._cascade_owner_check)
        detector = await asyncio.to_thread(self._cascade_detector)
        voice = CascadeVoice(transcribe=transcribe, respond=self._cascade_respond,
                             speak=self._cascade_speak, accept=self._cascade_accept,
                             is_muted=lambda: bool(getattr(self.ui, "muted", False)),
                             interrupt=(self._cascade_interrupt
                                        if self._cascade_barge_in_enabled() else None),
                             is_owner=is_owner,
                             near_owner=getattr(getattr(is_owner, "__self__", None), "near", lambda audio: False),
                             detector=detector, stop_work=work_stop.request)
        voice.start()
        self._cascade_voice_obj = voice  # _announce speaks through it
        if os.name == "nt":
            # the real microphone in its own process: follows every change of device or equalizer
            from core.audio_config import get_config
            from core.mic_source import MicSource
            mic = MicSource(voice.feed_mic, saved=lambda: str(get_config().get("mic_device_name") or ""))
            mic.start()
            print("[ERIS] 🎙️ Voz en cascada activa")
            if not (self._wake_mode and not self._wake_gate_open):
                self.ui.set_state("LISTENING")
            try:
                await self._watch_the_talk()
            finally:
                mic.stop()
        try:
            mic_device = resolve_mic()
        except Exception:
            mic_device = None
        mic_rate = mic_opened_rate() if mic_device is not None else SEND_SAMPLE_RATE

        def callback(indata, frames, time_info, status):
            try:
                data = resample_int16(indata, mic_rate, SEND_SAMPLE_RATE)
                voice.feed_mic(np.asarray(data, dtype=np.int16).reshape(-1).tobytes())
            except Exception:
                pass

        kw = dict(samplerate=mic_rate, channels=CHANNELS, dtype="int16",
                  blocksize=int(mic_rate * 0.02), callback=callback)
        try:
            stream = sd.InputStream(device=mic_device, **kw)
        except Exception as exc:
            print(f"[ERIS] ⚠️ Mic '{mic_device}' falló ({exc}); usando default")
            stream = sd.InputStream(device=None, **kw)
        print(f"[ERIS] 🎙️ Voz en cascada activa (mic {mic_device}, {mic_rate} Hz)")
        if not (self._wake_mode and not self._wake_gate_open):
            self.ui.set_state("LISTENING")
        with stream:
            await self._watch_the_talk()
