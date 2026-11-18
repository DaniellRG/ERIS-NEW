"""
core/speech/faster_whisper.py — Backend STT con faster-whisper.

Utiliza el modelo faster-whisper para transcripción local rápida y precisa.
Requiere: pip install faster-whisper

Uso típico:
    from core.speech import FasterWhisperSTT
    stt = FasterWhisperSTT(model_size="base", language="es")
    result = stt.transcribe("audio.wav")
    print(result.text)
"""

from __future__ import annotations

from typing import Any, Iterator

from core.speech.stt import STTBackend, STTResult


class FasterWhisperSTT(STTBackend):
    """Backend STT usando faster-whisper (inferencia local optimizada)."""

    def __init__(
        self,
        model_size: str = "base",
        language: str = "es",
        device: str = "auto",
        compute_type: str = "auto",
    ) -> None:
        super().__init__(model_name=f"faster-whisper-{model_size}", language=language)
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self._model = None
        self._available = False
        self._load_model()

    def _load_model(self) -> None:
        """Carga el modelo faster-whisper."""
        try:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.model_size,
                device=self.device,
                compute_type=self.compute_type,
            )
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
                engine="faster-whisper",
                metadata={"error": "modelo no disponible"},
            )

        start = time.time()
        try:
            segments, info = self._model.transcribe(
                audio_path,
                language=self.language,
                beam_size=5,
                vad_filter=True,
            )
            text_parts = []
            for segment in segments:
                text_parts.append(segment.text)
            text = " ".join(text_parts).strip()
            duration = time.time() - start
            return STTResult(
                text=text,
                confidence=float(getattr(info, "probability", 0.8)),
                language=self.language,
                duration_seconds=duration,
                engine="faster-whisper",
            )
        except Exception as exc:
            return STTResult(
                text="",
                confidence=0.0,
                language=self.language,
                duration_seconds=time.time() - start,
                engine="faster-whisper",
                metadata={"error": str(exc)},
            )

    def transcribe_stream(self, audio_generator: Iterator[bytes]) -> Iterator[STTResult]:
        """Transcribe un stream de audio (implementación simplificada)."""
        # En una implementación completa, se usaría VAD + transcripción por chunks
        yield STTResult(
            text="",
            confidence=0.0,
            language=self.language,
            duration_seconds=0.0,
            engine="faster-whisper",
            metadata={"note": "streaming no implementado en esta versión"},
        )

    def is_available(self) -> bool:
        return self._available


__all__ = ["FasterWhisperSTT"]
