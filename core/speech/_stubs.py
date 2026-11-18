"""
core/speech/_stubs.py — Módulos placeholder para backends de voz opcionales de ERIS.

Proporciona stubs para backends de voz que requieren dependencias opcionales
no instaladas, permitiendo importar sin fallar.
"""

from __future__ import annotations

from typing import Any, Optional


class _StubTTS:
    """Stub para backends de TTS no disponibles."""

    def __init__(self, name: str, *args: Any, **kwargs: Any) -> None:
        self.name = name
        self._available = False

    def synthesize(self, text: str, **kwargs: Any) -> bytes:
        return b""

    def is_available(self) -> bool:
        return False


class _StubSTT:
    """Stub para backends de STT no disponibles."""

    def __init__(self, name: str, *args: Any, **kwargs: Any) -> None:
        self.name = name
        self._available = False

    def transcribe(self, audio_path: str, **kwargs: Any) -> Any:
        return None

    def is_available(self) -> bool:
        return False


def create_stub_tts(name: str) -> _StubTTS:
    """Crea un stub de TTS para un backend no disponible."""
    return _StubTTS(name)


def create_stub_stt(name: str) -> _StubSTT:
    """Crea un stub de STT para un backend no disponible."""
    return _StubSTT(name)


__all__ = ["_StubTTS", "_StubSTT", "create_stub_tts", "create_stub_stt"]
