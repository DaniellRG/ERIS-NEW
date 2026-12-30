"""Light small talk: ERIS says something on her own while the owner is at the PC.

``should_small_talk`` decides; ``main._proactive_observation`` asks it once a
minute. She speaks only after ``small_talk_minutes`` (default 20) without a
word from either side, while the mouse or keyboard was used in the last
``PRESENT_IDLE_SEC`` seconds, and never while muted, busy, in game mode or
while the owner is away. Away comes from ``core.observer``: after a line he
does not answer she says one goodbye and stays quiet until he speaks again.

Settings in config/api_keys.json: ``small_talk_enabled`` (default true),
``small_talk_minutes`` (default 20); ``proactive_voice_enabled: false``
silences every line she starts on her own.
"""
from __future__ import annotations

import os
import random

DEFAULT_MINUTES = 20
PRESENT_IDLE_SEC = 120.0

_LINES = {
    "manana": [
        "Buen día. ¿Arrancaste con algo lindo hoy?",
        "¿Ya desayunaste o seguís a puro café?",
        "Te veo activo temprano. ¿Qué tenemos para hoy?",
        "Arrancó el día. ¿Algún plan o improvisamos?",
    ],
    "tarde": [
        "¿Cómo viene la tarde? Si necesitás una mano, acá estoy.",
        "¿Hiciste una pausa para comer algo?",
        "¿En qué andás? Me dio curiosidad.",
        "La tarde está larga, ¿no? ¿Qué estás tramando?",
    ],
    "noche": [
        "Ya es de noche. ¿Vas a seguir un rato más?",
        "¿Cómo te fue hoy? Contame algo.",
        "Noche tranquila. ¿Seguimos con algo o ya cortás?",
        "Acordate de descansar un poco, ¿eh?",
    ],
    "siempre": [
        "Estoy acá, por si querés charlar un rato.",
        "Hace rato que no hablamos. ¿Todo bien?",
        "¿Querés que te ayude con algo de lo que estás haciendo?",
        "Tomá un poco de agua, que no te veo moverte hace rato.",
    ],
}


def _part_of_day(hour: int) -> str:
    if 6 <= hour < 12:
        return "manana"
    if 12 <= hour < 19:
        return "tarde"
    return "noche"


def small_talk_line(hour: int, rng: random.Random | None = None) -> str:
    """One short line for this time of day, never one of the last few."""
    from core import variety
    return variety.pick("small_talk", _LINES[_part_of_day(hour)] + _LINES["siempre"], rng=rng)


def next_small_talk(hour: int) -> str:
    """A question she kept for later (`core.memory_tags`), asked once; something he told her
    days ago (`core.old_moments`); or a line for the hour."""
    try:
        from core import memory_tags
        item = memory_tags.due_followup()
        if item:
            memory_tags.mark_asked(item["id"])
            return item["text"]
    except Exception as e:
        print(f"[ERIS] Seguimiento no disponible: {e}")
    try:
        from core import old_moments
        line = old_moments.take()
        if line:
            return line
        old_moments.prepare_later()     # for the next quiet moment
    except Exception as e:
        print(f"[ERIS] Old moments: {type(e).__name__}")
    return small_talk_line(hour)


def system_idle_seconds() -> float:
    """Seconds since the last mouse or keyboard input (Windows); 0 elsewhere."""
    if os.name != "nt":
        return 0.0
    try:
        import ctypes
        from ctypes import wintypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return ((now - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return 0.0


def should_small_talk(*, quiet_s: float, input_idle_s: float, away: bool, muted: bool,
                      busy: bool, gaming: bool, cfg: dict) -> bool:
    """True when ERIS may start a little conversation right now."""
    if cfg.get("proactive_voice_enabled", True) is False or cfg.get("small_talk_enabled", True) is False:
        return False
    if away or muted or busy or gaming:
        return False
    if input_idle_s > PRESENT_IDLE_SEC:
        return False
    try:
        minutes = float(cfg.get("small_talk_minutes", DEFAULT_MINUTES))
    except (TypeError, ValueError):
        minutes = DEFAULT_MINUTES
    return quiet_s >= max(1.0, minutes) * 60
