"""
core/speech/voice_io.py — Utilidades de entrada/salida de voz para ERIS.

Proporciona funciones para capturar audio del micrófono y reproducir
audio a través de los altavoces, integradas con el sistema STT/TTS.

Requiere: sounddevice, numpy (opcional)
"""

from __future__ import annotations

import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional


@dataclass(slots=True)
class AudioChunk:
    """Un fragmento de audio capturado."""

    data: bytes
    sample_rate: int
    channels: int
    timestamp: float


class VoiceIO:
    """
    Utilidades de E/S de voz.

    Permite capturar audio del micrófono y guardarlo en archivos WAV
    para posterior transcripción con STT.
    """

    def __init__(self, sample_rate: int = 16000, channels: int = 1) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self._sounddevice = None
        self._try_import_sounddevice()

    def _try_import_sounddevice(self) -> None:
        """Intenta importar sounddevice (opcional)."""
        try:
            import sounddevice as sd

            self._sounddevice = sd
        except ImportError:
            self._sounddevice = None

    def is_available(self) -> bool:
        """Devuelve True si hay soporte de audio disponible."""
        return self._sounddevice is not None

    def record(self, duration_seconds: float) -> Optional[AudioChunk]:
        """
        Graba audio del micrófono durante *duration_seconds*.

        Devuelve un AudioChunk o None si sounddevice no está disponible.
        """
        if not self._sounddevice:
            return None

        try:
            import numpy as np

            recording = self._sounddevice.rec(
                int(duration_seconds * self.sample_rate),
                samplerate=self.sample_rate,
                channels=self.channels,
            )
            self._sounddevice.wait()
            audio_data = recording.tobytes()
            return AudioChunk(
                data=audio_data,
                sample_rate=self.sample_rate,
                channels=self.channels,
                timestamp=__import__("time").time(),
            )
        except Exception:
            return None

    def save_wav(self, audio_chunk: AudioChunk, file_path: str) -> bool:
        """Guarda un AudioChunk como archivo WAV."""
        try:
            with wave.open(file_path, "wb") as wf:
                wf.setnchannels(audio_chunk.channels)
                wf.setsampwidth(2)  # 16-bit
                wf.setframerate(audio_chunk.sample_rate)
                wf.writeframes(audio_chunk.data)
            return True
        except Exception:
            return False

    def transcribe_file(self, file_path: str, stt_backend: Any) -> Any:
        """
        Transcribe un archivo de audio usando un backend STT.

        Devuelve el STTResult del backend.
        """
        return stt_backend.transcribe(file_path)


__all__ = ["VoiceIO", "AudioChunk"]
