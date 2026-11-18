"""
core/speech/stt.py — Interfaz base para backends de reconocimiento de voz.

Define STTBackend (clase abstracta) y STTResult (resultado de transcripción).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


@dataclass(slots=True)
class STTResult:
    """Resultado de una transcripción de audio."""

    text: str
    confidence: float  # 0.0 a 1.0
    language: str
    duration_seconds: float
    engine: str
    metadata: dict[str, Any] = None  # type: ignore[assignment]


class STTBackend:
    """
    Interfaz base para backends de reconocimiento de voz (speech-to-text).

    Subclases deben implementar:
        - transcribe(audio_path) -> STTResult
        - transcribe_stream(audio_generator) -> generador de STTResult parcial
        - is_available() -> bool
    """

    def __init__(self, model_name: str, language: str = "es") -> None:
        self.model_name = model_name
        self.language = language

    def transcribe(self, audio_path: str) -> STTResult:
        """Transcribe un archivo de audio y devuelve el resultado."""
        raise NotImplementedError

    def transcribe_stream(self, audio_generator) -> Any:
        """Transcribe un stream de audio en tiempo real (resultados parciales)."""
        raise NotImplementedError

    def is_available(self) -> bool:
        """Devuelve True si el backend está disponible (modelo cargado, etc.)."""
        raise NotImplementedError

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(model={self.model_name}, lang={self.language})"


__all__ = ["STTBackend", "STTResult"]
