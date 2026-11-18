"""
core/speech/_tts_discovery.py — Descubrimiento de backends de TTS para ERIS.

Descubre automáticamente qué backends de TTS están disponibles basándose
en claves de API configuradas y paquetes instalados.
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


__all__ = ["discover_tts_backends"]
