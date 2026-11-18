"""
core/speech/openai_whisper.py — Backend STT con openai-whisper.

Utiliza el modelo Whisper de OpenAI para transcripción local.
Requiere: pip install openai-whisper

Uso típico:
    from core.speech import OpenAIWhisperSTT
    stt = OpenAIWhisperSTT(model_size="base", language="es")
    result = stt.transcribe("audio.wav")
    print(result.text)
"""

from __future__ import annotations

import time
from typing import Any, Iterator

from core.speech.stt import STTBackend, STTResult


class OpenAIWhisperSTT(STTBackend):
    """Backend STT usando openai-whisper (modelo oficial de OpenAI)."""

    def __init__(
        self,
        model_size: str = "base",
        language: str = "es",
        device: str = "auto",
    ) -> None:
        super().__init__(model_name=f"whisper-{model_size}", language=language)
        self.model_size = model_size
        self.device = device
        self._model = None
        self._available = False
        self._load_model()

    def _load_model(self) -> None:
        """Carga el modelo Whisper."""
        try:
            import whisper

            self._model = whisper.load_model(self.model_size, device=self.device)
            self._available = True
        except ImportError:
            self._available = False
        except Exception:
            self._available = False

    def transcribe(self, audio_path: str) -> STTResult:
        """Transcribe un archivo de audio."""
        import time

        if not self._available or self._model is None:
            return STTResult(
                text="",
                confidence=0.0,
                language=self.language,
                duration_seconds=0.0,
                engine="openai-whisper",
                metadata={"error": "modelo no disponible"},
            )

        start = time.time()
        try:
            result = self._model.transcribe(audio_path, language=self.language)
            text = result.get("text", "").strip()
            duration = time.time() - start
            return STTResult(
                text=text,
                confidence=0.85,  # Whisper no devuelve confianza directa
                language=self.language,
                duration_seconds=duration,
                engine="openai-whisper",
            )
        except Exception as exc:
            return STTResult(
                text="",
                confidence=0.0,
                language=self.language,
                duration_seconds=time.time() - start,
                engine="openai-whisper",
                metadata={"error": str(exc)},
            )

    def transcribe_stream(self, audio_generator: Any) -> Any:
        """Transcribe un stream de audio (implementación simplificada)."""
        yield STTResult(
            text="",
            confidence=0.0,
            language=self.language,
            duration_seconds=0.0,
            engine="openai-whisper",
            metadata={"note": "streaming no implementado en esta versión"},
        )

    def is_available(self) -> bool:
        return self._available


__all__ = ["OpenAIWhisperSTT"]
