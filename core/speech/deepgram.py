"""
core/speech/deepgram.py — Backend STT con Deepgram API.

Utiliza la API de Deepgram para transcripción en la nube.
Requiere: clave de API de Deepgram y conexión a internet.

Uso típico:
    from core.speech import DeepgramSTT
    stt = DeepgramSTT(api_key="tu_clave_deepgram", language="es")
    result = stt.transcribe("audio.wav")
    print(result.text)
"""

from __future__ import annotations

import json
import time
import urllib.request
from typing import Any, Iterator

from core.speech.stt import STTBackend, STTResult


class DeepgramSTT(STTBackend):
    """Backend STT usando la API de Deepgram (nube)."""

    API_URL = "https://api.deepgram.com/v1/listen"

    def __init__(
        self,
        api_key: str,
        language: str = "es",
        model: str = "nova-2",
    ) -> None:
        super().__init__(model_name=f"deepgram-{model}", language=language)
        self.api_key = api_key
        self.model = model
        self._available = bool(api_key)

    def transcribe(self, audio_path: str) -> STTResult:
        """Transcribe un archivo de audio usando la API de Deepgram."""
        import time

        if not self._available:
            return STTResult(
                text="",
                confidence=0.0,
                language=self.language,
                duration_seconds=0.0,
                engine="deepgram",
                metadata={"error": "API key no configurada"},
            )

        start = time.time()
        try:
            with open(audio_path, "rb") as f:
                audio_data = f.read()

            params = f"?language={self.language}&model={self.model}&smart_format=true&punctuate=true"
            req = urllib.request.Request(
                f"{self.API_URL}{params}",
                data=audio_data,
                headers={
                    "Authorization": f"Token {self.api_key}",
                    "Content-Type": "audio/wav",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                result = json.loads(resp.read().decode("utf-8"))

            duration = time.time() - start
            channels = result.get("results", {}).get("channels", [])
            if channels:
                alternatives = channels[0].get("alternatives", [])
                if alternatives:
                    text = alternatives[0].get("transcript", "")
                    confidence = alternatives[0].get("confidence", 0.8)
                    return STTResult(
                        text=text,
                        confidence=float(confidence),
                        language=self.language,
                        duration_seconds=duration,
                        engine="deepgram",
                    )

            return STTResult(
                text="",
                confidence=0.0,
                language=self.language,
                duration_seconds=duration,
                engine="deepgram",
                metadata={"error": "sin transcripción"},
            )
        except Exception as exc:
            return STTResult(
                text="",
                confidence=0.0,
                language=self.language,
                duration_seconds=time.time() - start,
                engine="deepgram",
                metadata={"error": str(exc)},
            )

    def transcribe_stream(self, audio_generator: Any) -> Any:
        """Transcribe un stream de audio (usando Deepgram streaming)."""
        yield STTResult(
            text="",
            confidence=0.0,
            language=self.language,
            duration_seconds=0.0,
            engine="deepgram",
            metadata={"note": "streaming no implementado en esta versión"},
        )

    def is_available(self) -> bool:
        return self._available


__all__ = ["DeepgramSTT"]
