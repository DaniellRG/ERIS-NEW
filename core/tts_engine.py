"""
core/tts_engine.py — Text-to-speech engine for ERIS.

Gemini Live delivers native audio through response.data and does not use this
module. The local fallback here is Edge TTS. The previous cloned-voice and
cloud TTS integrations are no longer present.
"""

from __future__ import annotations

import asyncio
import json

SUPPORTED_BACKENDS = (
    "gemini", "edge", "system", "kokoro", "pykokoro",
    "fish", "sapi", "piper", "gtts", "qwen_clone",
)


def get_config() -> dict:
    """Read api_keys.json."""
    from core.audio_config import get_config as _get_cfg
    return _get_cfg()


def get_backend() -> str:
    return get_config().get("tts_backend", "gemini")


def get_voice() -> str:
    return get_config().get("tts_voice", "")


def _rate_from_config() -> str:
    """Convert tts_speed (0.5-2.0) to an Edge TTS rate string ("+0%")."""
    try:
        speed = float(get_config().get("tts_speed", 1.0))
    except (TypeError, ValueError):
        speed = 1.0
    speed = max(0.5, min(2.0, speed))
    pct = round((speed - 1.0) * 100)
    return f"{pct:+d}%"


# ── Edge TTS ────────────────────────────────────────────────────────────────

async def _synthesize_edge(text: str, voice: str = "", emotion: str | None = None,
                           rate: str | None = None, pitch: str | None = None,
                           volume: float = 1.0) -> bytes:
    try:
        import edge_tts
    except ImportError:
        print("[TTS] edge-tts not installed: pip install edge-tts")
        return b""

    if not voice or voice == "bark":
        voice = "es-AR-ElenaNeural"

    rate_ = rate or "+0%"
    pitch_ = pitch or "+0Hz"

    try:
        communicate = edge_tts.Communicate(text, voice, rate=rate_, pitch=pitch_)
        chunks = []
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                chunks.append(chunk["data"])
        return b"".join(chunks)
    except Exception as e:
        print(f"[TTS] Edge error: {e}")
        return b""


# ── Dispatcher ──────────────────────────────────────────────────────────────

async def synthesize(text: str, backend: str | None = None, voice: str = "",
                     emotion: str | None = None,
                     rate: str | None = None, pitch: str | None = None,
                     volume: float = 1.0) -> bytes:
    """Synthesize text with the local Edge TTS fallback.

    Gemini's own voice is played from the Live response audio and never arrives
    here. "qwen_clone" asks the local cloned-voice server
    (core.voice_clone_client) and uses Edge when it cannot speak.
    Any other configured backend than "edge" falls back to Edge so
    callers that ask for audio (translator, CLI, local announcements) keep
    producing sound.
    """
    if backend is None:
        backend = get_backend()
    if voice is None:
        voice = get_voice()

    if backend == "qwen_clone":
        from core import voice_clone_client
        pcm = await asyncio.to_thread(voice_clone_client.synthesize_pcm, text)
        if pcm:
            return pcm
        print("[TTS] Cloned voice unavailable; using edge fallback")
        voice = ""
    elif backend == "edge":
        if rate is None:
            rate = _rate_from_config()
        mp3 = await _synthesize_edge(text, voice, emotion=emotion,
                                     rate=rate, pitch=pitch, volume=volume)
        return mp3_to_pcm_int16(mp3)

    if backend not in SUPPORTED_BACKENDS:
        print(f"[TTS] Unsupported backend '{backend}'; using edge fallback")
    if rate is None:
        rate = _rate_from_config()
    mp3 = await _synthesize_edge(text, voice, emotion=emotion,
                                 rate=rate, pitch=pitch, volume=volume)
    return mp3_to_pcm_int16(mp3)




# -- MP3 to PCM int16 @24kHz --

def mp3_to_pcm_int16(mp3_bytes: bytes, target_rate: int = 24000) -> bytes:
    if not mp3_bytes:
        return b""
    try:
        import miniaudio
        decoded = miniaudio.decode(mp3_bytes,
                                   output_format=miniaudio.SampleFormat.SIGNED16,
                                   nchannels=1,
                                   sample_rate=target_rate)
        return bytes(decoded.samples)
    except Exception as _e:
        print(f"[TTS] mp3_to_pcm_int16 error: {_e}")
        return b""

def list_voices() -> list[dict]:
    """Return the voices offered by the Eris settings UI."""
    edge_voices = [
        ("es-AR-ElenaNeural", "Edge: Elena (es-AR)"),
        ("es-AR-TomasNeural", "Edge: Tomas (es-AR)"),
        ("es-ES-ElviraNeural", "Edge: Elvira (es-ES)"),
        ("es-MX-DaliaNeural", "Edge: Dalia (es-MX)"),
    ]
    return [{"backend": "edge", "name": name, "type": "cloud", "voice": vid}
            for vid, name in edge_voices]


def tts_set_voice(parameters: dict | None = None) -> str:
    """Configure TTS: list voices, set voice, speed or backend.

    Entry point for the `tts_set_voice` tool (see core/tool_registry.py).
    Persists changes to api_keys.json.
    """
    from memory.config_manager import load_api_keys, save_api_keys

    params = parameters or {}
    action = str(params.get("action") or "list_voices").lower()
    cfg = load_api_keys()

    if action == "list_voices":
        return json.dumps(list_voices(), ensure_ascii=False)

    if action == "set_voice":
        voice = params.get("voice")
        if not voice:
            return f"Current voice: {cfg.get('tts_voice') or '(not set)'}"
        cfg["tts_voice"] = str(voice)
        if params.get("backend"):
            cfg["tts_backend"] = str(params["backend"]).lower()
        save_api_keys(cfg)
        current_backend = cfg.get("tts_backend") or get_backend()
        return f"Voice set to: {voice} (backend: {current_backend})"

    if action == "set_backend":
        backend = str(params.get("backend") or "").lower()
        if not backend:
            return f"Current backend: {cfg.get('tts_backend') or get_backend()}"
        if backend not in SUPPORTED_BACKENDS:
            return (f"Unsupported backend: {backend}. "
                    f"Valid: {', '.join(SUPPORTED_BACKENDS)}")
        cfg["tts_backend"] = backend
        save_api_keys(cfg)
        return f"Backend set to: {backend}"

    if action == "set_speed":
        raw = params.get("speed", 1.0)
        try:
            speed = float(raw)
        except (TypeError, ValueError):
            return f"Invalid speed: {raw!r} (expected 0.5 to 2.0)"
        if not 0.5 <= speed <= 2.0:
            return f"Speed out of range: {speed} (expected 0.5 to 2.0)"
        cfg["tts_speed"] = speed
        save_api_keys(cfg)
        return f"Speed set to: {speed}"

    return (
        f"Unknown action: {action}. Valid: list_voices, set_voice, "
        f"set_speed, set_backend"
    )


async def warmup_kokoro():
    """Kept for compatibility; no-op."""
    pass
