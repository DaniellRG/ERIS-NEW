"""
core/speech/elevenlabs_tts.py — Backend de TTS con ElevenLabs para ERIS.

Modelo: OpenJarvis core/speech/elevenlabs_tts.py. Utiliza la API de ElevenLabs
para síntesis de voz en la nube con voces de alta calidad y clonación.

Requiere: clave de API de ElevenLabs y conexión a internet.

Uso típico:
    from core.speech import ElevenLabsTTS
    tts = ElevenLabsTTS(api_key="tu_clave_elevenlabs", voice_id="tu_voz")
    audio = tts.synthesize("Hola, soy Eris")
"""

from __future__ import annotations

import json
import time
import urllib.request
from typing import Any, Optional

from core.speech.stt import STTBackend, STTResult


class ElevenLabsTTS(STTBackend):
    """Backend de síntesis de voz usando ElevenLabs API."""

    API_URL = "https://api.elevenlabs.io/v1/text-to-speech"

    def __init__(
        self,
        api_key: str,
        voice_id: str = "default",
        model_id: str = "eleven_multilingual_v2",
        language: str = "es",
    ) -> None:
        super().__init__(model_name=f"elevenlabs-{model_id}", language=language)
        self.api_key = api_key
        self.voice_id = voice_id
        self.model_id = model_id
        self._available = bool(api_key)

    def synthesize(self, text: str, **kwargs: Any) -> bytes:
        """Sintetiza texto a audio usando ElevenLabs API."""
        if not self._available:
            return b""

        try:
            payload = {
                "text": text,
                "model_id": self.model_id,
                "voice_id": self.voice_id,
            }
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                f"{self.API_URL}/{self.voice_id}",
                data=data,
                headers={
                    "xi-api-key": self.api_key,
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except Exception:
            return b""

    def transcribe(self, audio_path: str) -> STTResult:
        """ElevenLabs es solo TTS, no STT. Devuelve resultado vacío."""
        return STTResult(
            text="",
            confidence=0.0,
            language=self.language,
            duration_seconds=0.0,
            engine="elevenlabs-tts",
            metadata={"error": "ElevenLabs es solo TTS, no soporta STT"},
        )

    def transcribe_stream(self, audio_generator: Any) -> Any:
        """ElevenLabs no soporta streaming de STT."""
        yield STTResult(
            text="",
            confidence=0.0,
            language=self.language,
            duration_seconds=0.0,
            engine="elevenlabs-tts",
            metadata={"error": "ElevenLabs es solo TTS, no soporta STT streaming"},
        )

    def is_available(self) -> bool:
        return self._available


__all__ = ["ElevenLabsTTS"]
