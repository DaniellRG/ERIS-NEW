"""Gemini's own voice through the speech-generation API (runs on Google's servers).

Used while game mode is on (core.game_mode): it needs no graphics card, so the
cloned-voice model can be unloaded and the game gets the GPU memory back.

Settings in config/api_keys.json:

    gemini_api_key      the key ERIS already uses for Gemini
    game_voice_models   models to try, in order (default ``DEFAULT_MODELS``)
    game_voice_name     prebuilt Gemini voice (default ``DEFAULT_VOICE``)

``synthesize_pcm`` returns PCM int16 mono 24 kHz, or b"" when Gemini cannot
speak (no key, quota, network): the caller then uses Edge.
"""
from __future__ import annotations

import base64
import io
import re
import threading
import time
import wave

import numpy as np
import requests

from core import gemini_quota

SAMPLE_RATE = 24000
DEFAULT_MODELS = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts", "gemini-2.5-flash-preview-tts")
DEFAULT_VOICE = "Kore"
TIMEOUT = 30
MAX_TEXT_CHARS = 1800
_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
_NOT_THERE = 86400.0  # a model that does not exist (404) is asked again in a day

_COOLDOWN: dict[str, float] = {}
_LOCK = threading.Lock()


def _config() -> dict:
    try:
        from core.audio_config import get_config
        return get_config() or {}
    except Exception:
        return {}


def _models(cfg: dict) -> list[str]:
    models = cfg.get("game_voice_models")
    if isinstance(models, list) and all(isinstance(m, str) and m for m in models):
        return models
    return list(DEFAULT_MODELS)


def _to_pcm(data: bytes, mime: str) -> bytes:
    """PCM int16 mono 24 kHz from a WAV or raw L16 answer."""
    rate = SAMPLE_RATE
    if data[:4] == b"RIFF":
        with wave.open(io.BytesIO(data)) as w:
            rate = w.getframerate()
            channels = w.getnchannels()
            frames = w.readframes(w.getnframes())
        samples = np.frombuffer(frames, dtype=np.int16)
        if channels > 1:
            samples = samples.reshape(-1, channels).mean(axis=1).astype(np.int16)
    else:
        found = re.search(r"rate=(\d+)", mime or "")
        if found:
            rate = int(found.group(1))
        samples = np.frombuffer(data[: len(data) - len(data) % 2], dtype=np.int16)
    if rate != SAMPLE_RATE and samples.size:
        count = max(1, round(samples.size * SAMPLE_RATE / rate))
        positions = np.linspace(0, samples.size - 1, count)
        samples = np.interp(positions, np.arange(samples.size), samples.astype(np.float32)).astype(np.int16)
    return samples.tobytes()


def synthesize_pcm(text: str) -> bytes:
    """The whole utterance spoken by Gemini, or b"" when it cannot speak."""
    text = " ".join(str(text or "").split())[:MAX_TEXT_CHARS]
    cfg = _config()
    key = str(cfg.get("gemini_api_key") or "")
    if not text or not key:
        return b""
    body = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {
                "voiceName": str(cfg.get("game_voice_name") or DEFAULT_VOICE)}}},
        },
    }
    for model in _models(cfg):
        with _LOCK:
            if _COOLDOWN.get(model, 0.0) > time.time() or gemini_quota.resting(model):
                continue
        try:
            resp = requests.post(_URL.format(model=model), json=body,
                                 headers={"x-goog-api-key": key}, timeout=TIMEOUT)
        except Exception as exc:
            print(f"[voice] Gemini voice unreachable: {type(exc).__name__}")
            return b""
        if resp.status_code != 200:
            print(f"[voice] Gemini voice {model} answered {resp.status_code}")
            if resp.status_code == 429:
                gemini_quota.spent(model, getattr(resp, "text", ""))
            elif resp.status_code == 404:
                with _LOCK:
                    _COOLDOWN[model] = time.time() + _NOT_THERE
            if resp.status_code in (404, 429) or resp.status_code >= 500:
                continue
            return b""
        try:
            part = resp.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
            pcm = _to_pcm(base64.b64decode(part["data"]), str(part.get("mimeType", "")))
        except Exception as exc:
            print(f"[voice] Gemini voice gave no audio: {type(exc).__name__}")
            continue
        if pcm:
            return pcm
    return b""
