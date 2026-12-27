"""Owner-only listening: ERIS answers a spoken turn only when it sounds like the owner.

The owner reads a few phrases once (``scripts/voice_enroll.py``). Their averaged
speaker embedding (sherpa-onnx with the CAM++ model in ``data/models/speaker``)
is kept in ``data/voice_profiles/owner.json`` (gitignored: it is biometric data).
Each utterance is embedded and compared with it by cosine similarity.

Without a profile, without the model, with too little audio or when the model
fails, ``is_owner`` answers ``None`` (cannot judge) and the caller lets the turn
through: this filter keeps the TV and other people out, it is not a lock, and it
must never leave ERIS deaf.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np

BASE = Path(__file__).resolve().parent.parent
MODEL_PATH = BASE / "data" / "models" / "speaker" / "3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx"
PROFILE_PATH = BASE / "data" / "voice_profiles" / "owner.json"
SAMPLE_RATE = 16000
DEFAULT_THRESHOLD = 0.45
NEAR = 0.15  # other voices score around 0.0, the owner's own phrases from 0.25
MIN_SECONDS = 0.8
ENROLL_SAMPLES = 3

Embedder = Callable[[np.ndarray], np.ndarray]


def _log(line: str) -> None:
    try:
        print(line, flush=True)
    except Exception:
        pass


def pcm_to_float(pcm: bytes) -> np.ndarray:
    """16 kHz mono int16 PCM -> float32 in [-1, 1]."""
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


def _unit(vec) -> np.ndarray:
    vec = np.asarray(vec, dtype=np.float64).reshape(-1)
    norm = np.linalg.norm(vec)
    return vec / norm if norm > 0 else vec


def cosine(a, b) -> float:
    return float(np.dot(_unit(a), _unit(b)))


def sherpa_embedder(model_path: Path = MODEL_PATH) -> Embedder:
    """Speaker embeddings with sherpa-onnx; one lock because two threads listen."""
    import sherpa_onnx

    if not Path(model_path).exists():
        raise FileNotFoundError(f"speaker model missing: {model_path}")
    config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(model_path), num_threads=1)
    extractor = sherpa_onnx.SpeakerEmbeddingExtractor(config)
    lock = threading.Lock()

    def embed(audio: np.ndarray) -> np.ndarray:
        with lock:
            stream = extractor.create_stream()
            stream.accept_waveform(SAMPLE_RATE, np.asarray(audio, dtype=np.float32))
            stream.input_finished()
            if not extractor.is_ready(stream):
                raise ValueError("audio too short for a speaker embedding")
            return np.asarray(extractor.compute(stream), dtype=np.float64)
    return embed


class OwnerVoice:
    """Is this utterance the owner's voice? True, False, or None (cannot judge)."""

    def __init__(self, embed: Optional[Embedder] = None, *, profile_path: Path = PROFILE_PATH,
                 threshold: float = DEFAULT_THRESHOLD, min_seconds: float = MIN_SECONDS,
                 model_path: Path = MODEL_PATH) -> None:
        self._embed = embed
        self._profile_path = Path(profile_path)
        self.threshold = threshold
        self._min_seconds = min_seconds
        self._model_path = Path(model_path)
        self._broken = False
        self._lock = threading.Lock()
        self._profile_key: Optional[float] = None
        self._profile: Optional[np.ndarray] = None

    # ── loading ──

    def _embedder(self) -> Optional[Embedder]:
        with self._lock:
            if self._embed is None and not self._broken:
                try:
                    self._embed = sherpa_embedder(self._model_path)
                except Exception as exc:
                    self._broken = True
                    _log(f"[ERIS] Voice check off: {type(exc).__name__}: {exc}")
            return self._embed

    def profile(self) -> Optional[np.ndarray]:
        """The owner's saved embedding, re-read when the file changes."""
        try:
            key = self._profile_path.stat().st_mtime
        except OSError:
            return None
        if key != self._profile_key:
            self._profile_key, self._profile = key, None
            try:
                data = json.loads(self._profile_path.read_text(encoding="utf-8"))
                if data.get("model") != self._model_path.name:
                    _log("[ERIS] Voice profile was made with another model; enroll again.")
                else:
                    self._profile = _unit(data["embedding"])
            except Exception as exc:
                _log(f"[ERIS] Voice profile unreadable: {type(exc).__name__}")
        return self._profile

    def warm_up(self) -> bool:
        """Load the model now instead of on the first turn; False if it cannot load."""
        return self._embedder() is not None

    def enrolled(self) -> bool:
        return self.profile() is not None

    # ── judging ──

    def _embedding(self, pcm: bytes) -> Optional[np.ndarray]:
        audio = pcm_to_float(pcm)
        if len(audio) < self._min_seconds * SAMPLE_RATE:
            return None
        embed = self._embedder()
        if embed is None:
            return None
        try:
            return _unit(embed(audio))
        except Exception:
            return None

    def score(self, pcm: bytes) -> Optional[float]:
        """Cosine similarity with the owner, or None when it cannot judge."""
        owner = self.profile()
        if owner is None:
            return None
        vec = self._embedding(pcm)
        if vec is None or vec.shape != owner.shape:
            return None
        return cosine(vec, owner)

    def is_owner(self, pcm: bytes) -> Optional[bool]:
        score = self.score(pcm)
        if score is None:
            return None
        seconds = len(pcm) / 2 / SAMPLE_RATE
        if score < self.threshold:
            _log(f"[ERIS] Voice check: {score:.2f} < {self.threshold} (not the owner, {seconds:.1f} s)")
        else:
            _log(f"[ERIS] Voice check: {score:.2f} (owner, {seconds:.1f} s)")
        return score >= self.threshold

    def near(self, pcm: bytes) -> bool:
        """Below the limit, but it may still be the owner (another microphone, a cold)."""
        score = self.score(pcm)
        return score is not None and score >= NEAR

    # ── enrolling ──

    def enroll(self, samples: list[bytes]) -> dict:
        """Average the samples into the owner's profile (needs ``ENROLL_SAMPLES``)."""
        vecs = [v for v in (self._embedding(pcm) for pcm in samples) if v is not None]
        if len(vecs) < ENROLL_SAMPLES:
            return {"ok": False, "samples": len(vecs),
                    "error": f"Necesito {ENROLL_SAMPLES} grabaciones claras de al menos "
                             f"{self._min_seconds} s; tengo {len(vecs)}."}
        pairs = [cosine(a, b) for i, a in enumerate(vecs) for b in vecs[i + 1:]]
        mean = _unit(np.mean(vecs, axis=0))
        profile = {"model": self._model_path.name, "dim": int(mean.shape[0]),
                   "samples": len(vecs), "consistency": round(min(pairs), 3),
                   "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "embedding": [round(float(x), 6) for x in mean]}
        self._profile_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._profile_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(profile), encoding="utf-8")
        os.replace(tmp, self._profile_path)
        self._profile_key = None
        return {"ok": True, "samples": len(vecs), "consistency": profile["consistency"]}


def from_config(cfg: dict) -> Optional[OwnerVoice]:
    """``voice_owner_only`` (default on) and ``voice_owner_threshold``."""
    if not cfg.get("voice_owner_only", True):
        return None
    try:
        threshold = float(cfg.get("voice_owner_threshold", DEFAULT_THRESHOLD))
    except (TypeError, ValueError):
        threshold = DEFAULT_THRESHOLD
    return OwnerVoice(threshold=threshold)
