"""Audio chunks and the wake gate, moved verbatim from main.ErisLive (T4 slice 4).

Queueing and resampling output audio, opening and closing the name-activated
listening gate, and spotting a phrase that ends the conversation.
``ErisLive`` inherits this mixin, so every method keeps its name and its ``self``.
"""
import time
from core.audio_config import CHUNK_SIZE
from core.audio_config import RECEIVE_SAMPLE_RATE
from core.audio_config import SEND_SAMPLE_RATE
from core.audio_config import resample_int16
from core.runtime.helpers import _END_CONVERSATION_PHRASES
from core.runtime.helpers import _WAKE_SILENCE_RUN_SECONDS


class WakeGateMixin:
    def _put_audio_chunk(self, data: bytes):
        """Encola un chunk de audio PCM para enviar a Gemini (thread-safe)."""
        try:
            if self.out_queue:
                self.out_queue.put_nowait({"data": data, "mime_type": "audio/pcm"})
        except Exception:
            pass

    def _resample_out_audio(self, data: bytes, src: int = 24000) -> bytes:
        """Re-muestrea el audio de salida de Gemini Live (24kHz nativo) a
        RECEIVE_SAMPLE_RATE (48kHz) para que el hardware no lo acelere 2x
        (voz de ardilla). Sin numpy en un fallo raro, devuelve data intacto."""
        if not data or src <= 0 or src == RECEIVE_SAMPLE_RATE:
            return data
        try:
            import numpy as _np
            arr = _np.frombuffer(data, dtype=_np.int16)
            if arr.size == 0:
                return data
            rv = resample_int16(arr, src, RECEIVE_SAMPLE_RATE)
            if rv is not None and len(rv) > 0:
                return _np.asarray(rv, dtype=_np.int16).tobytes()
        except Exception:
            pass
        return data

    def _open_wake_gate(self):
        """Detectó la palabra de activación: abre el gate y reenvía el audio
        bufferizado (recortado a la última ráfaga de voz) para que Gemini
        escuche el comando que siguió a 'Eris'."""
        if self._wake_gate_open:
            return
        self._wake_gate_open = True
        self._wake_last_activity = time.time()
        self._wake_convo_started = time.time()
        self.ui.set_state("LISTENING")
        self.ui.write_log("SYS: Te escucho...")
        if self._loop and self.out_queue:
            buf = list(self._wake_buffer)
            self._wake_buffer = []
            self._wake_buffer_bytes = 0
            # Recortar al inicio de la última ráfaga de voz para no reenviar
            # conversación previa que estuviera en el buffer
            chunk_seconds = CHUNK_SIZE / float(SEND_SAMPLE_RATE)
            silence_limit = max(1, int(_WAKE_SILENCE_RUN_SECONDS / chunk_seconds))
            start, silence_run, speech_found = 0, 0, False
            for i in range(len(buf) - 1, -1, -1):
                if buf[i][1]:
                    speech_found = True
                    silence_run = 0
                elif speech_found:
                    silence_run += 1
                    if silence_run >= silence_limit:
                        start = i + 1
                        break
            if speech_found:
                replay = [d for d, _ in buf[start:]]
            else:
                replay = [d for d, _ in buf]
            for chunk in replay:
                self._loop.call_soon_threadsafe(self._put_audio_chunk, chunk)
        else:
            self._wake_buffer = []
            self._wake_buffer_bytes = 0

    def _close_wake_gate(self):
        """Cierra la conversación: ERIS vuelve a standby esperando 'Eris'."""
        if not self._wake_gate_open:
            return
        self._wake_gate_open = False
        self._wake_buffer = []
        self._wake_buffer_bytes = 0
        self.ui.set_state("IDLE")
        # Solo loguear el standby si hubo una conversación real (≥3s);
        # los cierres por timeout de falso positivo no ensucian el log
        if time.time() - self._wake_convo_started >= 3.0:
            self.ui.write_log("SYS: En standby. Decime 'Eris' cuando quieras hablar.")

    def _is_end_conversation(self, text: str) -> bool:
        """True si el usuario indicó que termina la conversación."""
        if not text:
            return False
        tl = text.lower()
        return any(p in tl for p in _END_CONVERSATION_PHRASES)
