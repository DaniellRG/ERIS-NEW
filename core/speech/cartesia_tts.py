"""
core/speech/cartesia_tts.py — Backend de TTS con Cartesia para ERIS.

Modelo: OpenJarvis core/speech/cartesia_tts.py. Utiliza la API de Cartesia
para síntesis de voz en la nube con voces de alta calidad.

Requiere: clave de API de Cartesia y conexión a internet.

Uso típico:
    from core.speech import CartesiaTTS
    tts = CartesiaTTS(api_key="tu_clave_cartesia", voice_id="tu_voz")
    audio = tts.synthesize("Hola, soy Eris")
"""

from __future__ import annotations

import json
import time
import urllib.request
from typing import Any, Optional

from core.speech.stt import STTBackend, STTResult


class CartesiaTTS(STTBackend):
    """Backend de síntesis de voz usando Cartesia API."""

    API_URL = "https://api.cartesia.ai/v1/tts"

    def __init__(
        self,
        api_key: str,
        voice_id: str = "default",
        model_id: str = "sonic-english",
        language: str = "es",
    ) -> None:
        super().__init__(model_name=f"cartesia-{model_id}", language=language)
        self.api_key = api_key
        self.voice_id = voice_id
        self.model_id = model_id
        self._available = bool(api_key)

    def synthesize(self, text: str, **kwargs: Any) -> bytes:
        """Sintetiza texto a audio usando Cartesia API."""
        if not self._available:
            return b""

        try:
            payload = {
                "model_id": self.model_id,
                "voice_id": self.voice_id,
                "text": text,
                "language": self.language,
            }
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                self.API_URL,
                data=data,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except Exception:
            return b""

    def transcribe(self, audio_path: str) -> STTResult:
        """Cartesia es solo TTS, no STT. Devuelve resultado vacío."""
        return STTResult(
            text="",
            confidence=0.0,
            language=self.language,
            duration_seconds=0.0,
            engine="cartesia-tts",
            metadata={"error": "Cartesia es solo TTS, no soporta STT"},
        )

    def transcribe_stream(self, audio_generator: Any) -> Any:
        """Cartesia no soporta streaming de STT."""
        yield STTResult(
            text="",
            confidence=0.0,
            language=self.language,
            duration_seconds=0.0,
            engine="cartesia-tts",
            metadata={"error": "Cartesia es solo TTS, no soporta STT streaming"},
        )

    def is_available(self) -> bool:
        return self._available


__all__ = ["CartesiaTTS"]
