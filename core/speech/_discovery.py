"""
core/speech/_discovery.py — Descubrimiento automático de backends de voz para ERIS.

Descubre automáticamente qué backends de TTS y STT están disponibles en el
sistema basándose en las claves de API configuradas y los paquetes instalados.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List


def discover_tts_backends() -> List[Dict[str, Any]]:
    """Descubre backends de TTS disponibles basándose en claves de API."""
    backends: List[Dict[str, Any]] = []

    # Kokoro (local, siempre disponible si está instalado)
    try:
        import pykokoro  # noqa: F401
        backends.append({
            "name": "kokoro",
            "type": "local",
            "available": True,
            "description": "Kokoro-82M TTS local",
        })
    except ImportError:
        pass

    # Edge TTS (Windows, requiere internet)
    try:
        import edge_tts  # noqa: F401
        backends.append({
            "name": "edge",
            "type": "cloud",
            "available": True,
            "description": "Edge TTS de Microsoft",
        })
    except ImportError:
        pass

    # Voicebox (local, puerto 17493)
    try:
        import urllib.request
        urllib.request.urlopen("http://127.0.0.1:17493/profiles", timeout=2)
        backends.append({
            "name": "voicebox",
            "type": "local",
            "available": True,
            "description": "Voicebox local (voz clonada, puerto 17493)",
        })
    except Exception:
        pass

    # ElevenLabs (requiere API key)
    if os.environ.get("ELEVENLABS_API_KEY"):
        backends.append({
            "name": "elevenlabs",
            "type": "cloud",
            "available": True,
            "description": "ElevenLabs TTS en la nube",
        })

    # Cartesia (requiere API key)
    if os.environ.get("CARTESIA_API_KEY"):
        backends.append({
            "name": "cartesia",
            "type": "cloud",
            "available": True,
            "description": "Cartesia TTS en la nube",
        })

    return backends


def discover_stt_backends() -> List[Dict[str, Any]]:
    """Descubre backends de STT disponibles basándose en paquetes instalados."""
    backends: List[Dict[str, Any]] = []

    # Faster-Whisper
    try:
        import faster_whisper  # noqa: F401
        backends.append({
            "name": "faster_whisper",
            "type": "local",
            "available": True,
            "description": "Faster-Whisper STT local",
        })
    except ImportError:
        pass

    # OpenAI Whisper
    try:
        import whisper  # noqa: F401
        backends.append({
            "name": "openai_whisper",
            "type": "local",
            "available": True,
            "description": "OpenAI Whisper STT local",
        })
    except ImportError:
        pass

    # Deepgram (requiere API key)
    if os.environ.get("DEEPGRAM_API_KEY"):
        backends.append({
            "name": "deepgram",
            "type": "cloud",
            "available": True,
            "description": "Deepgram STT en la nube",
        })

    return backends


def discover_all() -> Dict[str, List[Dict[str, Any]]]:
    """Descubre todos los backends de voz disponibles."""
    return {
        "tts": discover_tts_backends(),
        "stt": discover_stt_backends(),
    }


__all__ = ["discover_tts_backends", "discover_stt_backends", "discover_all"]
