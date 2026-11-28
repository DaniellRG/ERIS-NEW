"""
core/tts_engine.py — Motor de síntesis de voz (TTS) para ERIS.

Solo backends activos:
- voicebox: voz clonada local (puerto 17493)
- edge: Edge TTS de Windows (nativo)

Todo lo demás se eliminó para simplicidad.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional

def get_config() -> dict:
    """Lee api_keys.json"""
    from core.audio_config import get_config as _get_cfg
    return _get_cfg()


def get_backend() -> str:
    cfg = get_config()
    return cfg.get("tts_backend", "voicebox")


def get_voice() -> str:
    cfg = get_config()
    return cfg.get("tts_voice", "")


def _voicebox_base_url() -> str:
    cfg = get_config()
    return (cfg.get("voicebox_api_url") or "http://127.0.0.1:17493").rstrip("/")


# ── Edge TTS ────────────────────────────────────────────────────────────────

async def _synthesize_edge(text: str, voice: str = "", emotion: str | None = None,
                           rate: str | None = None, pitch: str | None = None,
                           volume: float = 1.0) -> bytes:
    """Synthesize con Edge TTS."""
    try:
        import edge_tts
    except ImportError:
        print("[TTS] [!] edge-tts no instalado: pip install edge-tts")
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


# ── VoiceBox ────────────────────────────────────────────────────────────────

async def _synthesize_voicebox(text: str, voice: str = "") -> bytes:
    """Synthesize con Voicebox (voz clonada local, 127.0.0.1:17493).

    `voice` es el profile_id de la voz clonada (configurado en tts_voice).
    Flujo: POST /generate -> polling GET /generate/{id}/status ->
    GET /audio/{id} (WAV) -> PCM 24kHz mono int16.
    """
    import asyncio as _asyncio
    import json as _json
    import urllib.error
    import urllib.request

    base = _voicebox_base_url()
    profile_id = (voice or "").strip()
    if not profile_id:
        print("[TTS] [!] voicebox: no se configuró profile_id (tts_voice).")
        return b""

    def _post_generate():
        url = f"{base}/generate"
        payload = _json.dumps({
            "text": text,
            "profile_id": profile_id,
            "language": "es",
            "engine": "chatterbox_turbo",
        }).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        }, method="POST")
        with urllib.request.urlopen(req, timeout=30) as resp:
            return _json.loads(resp.read().decode("utf-8"))

    def _get_status(gen_id: str):
        url = f"{base}/generate/{gen_id}/status"
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            return _json.loads(resp.read().decode("utf-8"))

    def _get_audio(gen_id: str) -> bytes:
        url = f"{base}/audio/{gen_id}"
        req = urllib.request.Request(url, headers={"Accept": "audio/wav"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.read()

    try:
        gen = await asyncio.to_thread(_post_generate)
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        print(f"[TTS] [!] Voicebox generate error {e.code}: {body}")
        return b""
    except Exception as e:
        print(f"[TTS] [!] Voicebox generate error: {e}")
        return b""

    gen_id = gen.get("id") or gen.get("generation_id")
    if not gen_id:
        print(f"[TTS] [!] Voicebox no devolvió id de generación: {gen}")
        return b""

    status = gen.get("status")
    if status == "completed":
        audio_path = gen.get("audio_path")
        if audio_path:
            try:
                wav_data = await asyncio.to_thread(_get_audio, gen_id)
            except Exception as e:
                print("[TTS] [!] Voicebox audio fetch error: {e}")
                return b""
        else:
            print("[TTS] [!] Voicebox completó sin audio_path")
            return b""
    else:
        deadline = time.monotonic() + 60.0
        while status in (None, "generating", "pending", "queued"):
            if time.monotonic() > deadline:
                print("[TTS] [!] Voicebox timeout esperando generación")
                return b""
            await _asyncio.sleep(1.5)
            try:
                st = await asyncio.to_thread(_get_status, gen_id)
            except Exception as e:
                print("[TTS] [!] Voicebox status error: {e}")
                return b""
            status = st.get("status") or status
            if status == "completed":
                break
            if status in ("failed", "error", "cancelled"):
                print("[TTS] [!] Voicebox generación falló: {status}")
                return b""

        if status != "completed":
            print("[TTS] [!] Voicebox generación no completó (status={status})")
            return b""

        try:
            wav_data = await asyncio.to_thread(_get_audio, gen_id)
        except Exception as e:
            print("[TTS] [!] Voicebox audio fetch error: {e}")
            return b""

    if not wav_data or len(wav_data) < 100:
        return b""

    import io as _io
    import wave as _wave

    wav_buf = _io.BytesIO(wav_data)
    try:
        with _wave.open(wav_buf, "rb") as wf:
            n_channels = wf.getnchannels()
            samp_width = wf.getsampwidth()
            frame_rate = wf.getframerate()
            n_frames = wf.getnframes()
            pcm = wf.readframes(n_frames)
    except Exception as e:
        print("[TTS] [!] Voicebox WAV read error: {e}")
        return b""

    if n_channels != 1 or samp_width != 2 or frame_rate != 24000:
        print(
            f"[TTS] [!] Voicebox WAV no es 24kHz mono int16 "
            f"(ch={n_channels}, sw={samp_width}, rate={frame_rate}); "
            f"devolviendo PCM crudo."
        )
    return pcm if pcm else b""


# ── Dispatcher principal ───────────────────────────────────────────────────

async def synthesize(text: str, backend: str | None = None, voice: str = "",
                     emotion: str | None = None,
                     rate: str | None = None, pitch: str | None = None,
                     volume: float = 1.0) -> bytes:
    """Sintetiza texto a PCM 24kHz mono int16.

    `backend`: "voicebox" o "edge". Si es None, usa el configurado en api_keys.json.
    `voice`: profile_id de VoiceBox o nombre de voz de Edge.
    """
    if backend is None:
        backend = get_backend()
    if voice is None:
        voice = get_voice()

    if backend == "voicebox":
        return await _synthesize_voicebox(text, voice)

    if backend == "edge":
        return await _synthesize_edge(text, voice, emotion=emotion,
                                      rate=rate, pitch=pitch, volume=volume)

    # Fallback a voicebox
    print("[TTS] [!] Backend '{backend}' no soportado, usando voicebox")
    return await _synthesize_voicebox(text, voice)


def list_voices() -> list[dict]:
    """Devuelve las voces disponibles para el Ajustes de Eris."""
    cfg = get_config()
    result = []

    # Voicebox
    if cfg.get("tts_backend") == "voicebox" or cfg.get("voicebox_api_url"):
        vname = cfg.get("tts_voice", "<profile_id>")
        result.append({"backend": "voicebox", "name": f"Voicebox: {vname}",
                       "type": "local", "voice": vname})

    # Edge
    edge_voices = [
        ("es-AR-ElenaNeural", "Edge: Elena (es-AR)"),
        ("es-AR-TomasNeural", "Edge: Tomas (es-AR)"),
        ("es-ES-ElviraNeural", "Edge: Elvira (es-ES)"),
        ("es-MX-DaliaNeural", "Edge: Dalia (es-MX)"),
    ]
    for vid, vname in edge_voices:
        result.append({"backend": "edge", "name": vname, "type": "cloud", "voice": vid})

    return result


async def warmup_kokoro():
    """Mantenido por compatibilidad, no hace nada."""
    pass


async def synthesize_elevenlabs_streaming(text: str, voice: str = "") -> bytes:
    """Mantenido por compatibilidad, no hace nada (VoiceBox es el backend)."""
    return b""