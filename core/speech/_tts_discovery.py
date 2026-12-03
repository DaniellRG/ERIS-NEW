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
