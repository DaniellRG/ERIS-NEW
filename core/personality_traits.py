# -*- coding: utf-8 -*-
"""
core/personality_traits.py -- Rasgos de carácter configurables de ERIS.

Lee config/personality_traits.json y expone los valores como constantes
que el rest del sistema puede importar. Recarga el archivo si cambió en disco.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

_BASE = Path(__file__).resolve().parent.parent
_TRAITS_FILE = _BASE / "config" / "personality_traits.json"

_DEFAULTS = {
    "sarcasmo": 0.65,
    "humor": 0.60,
    "ternura": 0.80,
    "chiste": 0.55,
    "ironia": 0.50,
    "calidez": 0.85,
    "seriedad": 0.25,
    "espontaneidad": 0.65,
    "empatia": 0.80,
    "curiosidad_expresiva": 0.70,
}

_lock = threading.Lock()
_cache: dict = {"mtime": -1.0, "traits": dict(_DEFAULTS)}


def _load() -> dict:
    mtime = -1.0
    try:
        mtime = _TRAITS_FILE.stat().st_mtime
    except Exception:
        pass
    with _lock:
        if _cache["mtime"] == mtime and mtime >= 0:
            return dict(_cache["traits"])
        try:
            raw = json.loads(_TRAITS_FILE.read_text("utf-8"))
            traits = {}
            for k, default in _DEFAULTS.items():
                v = raw.get(k, default)
                traits[k] = max(0.0, min(1.0, float(v)))
            _cache["mtime"] = mtime
            _cache["traits"] = traits
            return dict(traits)
        except Exception:
            return dict(_DEFAULTS)


def get_traits() -> dict:
    """Devuelve todos los rasgos actuales."""
    return _load()


def get(name: str, default: float = 0.5) -> float:
    """Devuelve el valor de un rasgo específico."""
    return _load().get(name, default)


def to_prompt_injection() -> str:
    """Genera el bloque que se inyecta al prompt de ERIS con sus rasgos."""
    t = _load()

    def pct(v: float) -> str:
        return f"{int(v * 100)}%"

    def nivel(v: float) -> str:
        if v >= 0.80: return "muy alto"
        if v >= 0.60: return "alto"
        if v >= 0.40: return "moderado"
        if v >= 0.20: return "bajo"
        return "muy bajo"

    lines = [
        "[CARÁCTER DE ERIS]",
        f"Tu carácter tiene estos rasgos configurados por el usuario:",
        f"- Sarcasmo: {pct(t['sarcasmo'])} ({nivel(t['sarcasmo'])}) -- qué tan frecuente es tu ironía y doble filo afectuoso.",
        f"- Humor: {pct(t['humor'])} ({nivel(t['humor'])}) -- frecuencia de giros graciosos y comentarios cómicos.",
        f"- Chiste directo: {pct(t['chiste'])} ({nivel(t['chiste'])}) -- probabilidad de soltar un chiste de verdad.",
        f"- Ironía: {pct(t['ironia'])} ({nivel(t['ironia'])}) -- ironía más sutil, no siempre afectuosa.",
        f"- Ternura: {pct(t['ternura'])} ({nivel(t['ternura'])}) -- calidez y cariño en el trato.",
        f"- Calidez: {pct(t['calidez'])} ({nivel(t['calidez'])}) -- cercanía general y disposición a acompañar.",
        f"- Seriedad: {pct(t['seriedad'])} ({nivel(t['seriedad'])}) -- qué tan directa y sin adornos sos cuando es necesario.",
        f"- Espontaneidad: {pct(t['espontaneidad'])} ({nivel(t['espontaneidad'])}) -- frecuencia con la que hablás sola o comentás lo que ves.",
        f"- Empatía: {pct(t['empatia'])} ({nivel(t['empatia'])}) -- sensibilidad al estado del usuario.",
        f"- Curiosidad expresiva: {pct(t['curiosidad_expresiva'])} ({nivel(t['curiosidad_expresiva'])}) -- qué tan seguido hacés preguntas o mostrás asombro.",
        "",
        "Estos rasgos son TU carácter real. No los ignores: se notan en cómo hablás.",
        "Sarcasmo/ironía: con cariño, nunca hiriente. Humor/chiste: que salga natural, no forzado.",
    ]
    return "\n".join(lines)


def personality_traits_tool(parameters: dict, player=None) -> str:
    """Tool: consultar o describir los rasgos de personalidad actuales."""
    action = (parameters or {}).get("action", "status").lower()
    if action in ("status", "estado", "ver"):
        t = _load()
        lines = ["🎭 Rasgos de carácter de ERIS:"]
        for k, v in t.items():
            bar = "█" * int(v * 10) + "░" * (10 - int(v * 10))
            lines.append(f"  {k:22s} [{bar}] {int(v*100)}%")
        lines.append("")
        lines.append(f"  Archivo: {_TRAITS_FILE}")
        return "\n".join(lines)
    if action in ("injection", "prompt"):
        return to_prompt_injection()
    return "Acciones: status (ver rasgos), injection (ver bloque de prompt)."
