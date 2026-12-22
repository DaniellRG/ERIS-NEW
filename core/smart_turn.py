"""End-of-turn detection with Smart Turn v3.2 (pipecat-ai, BSD-2-Clause).

The cascade voice used to end an utterance after a fixed 0.7 s of silence, so a
pause to think cut the owner off mid-sentence. Smart Turn listens to the last
8 s of the turn and says whether it sounds finished (intonation, a trailing
"y...", a half question).

- ``log_mel`` reproduces Whisper's feature extractor (``WhisperFeatureExtractor
  (chunk_length=8)``) in numpy, so ``transformers`` is not needed.
- ``SmartTurn.is_complete`` answers True/False, or None when it cannot judge
  (model missing, download failed, a model error): the caller then falls back to
  the plain silence rule. The model (8.7 MB, int8, CPU) is downloaded once into
  ``data/models/smart_turn/`` (gitignored).
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

import numpy as np

REPO_ID = "pipecat-ai/smart-turn-v3"
MODEL_FILE = "smart-turn-v3.2-cpu.onnx"
MODEL_DIR = Path(__file__).resolve().parent.parent / "data" / "models" / "smart_turn"

SAMPLE_RATE = 16000
WINDOW_SECONDS = 8
N_SAMPLES = SAMPLE_RATE * WINDOW_SECONDS
N_FFT = 400
HOP = 160
N_MELS = 80
DEFAULT_THRESHOLD = 0.5


def _log(msg: str) -> None:
    print(msg, flush=True)


def _hz_to_mel(freq):
    """Slaney mel scale (what Whisper uses)."""
    freq = np.asarray(freq, dtype=np.float64)
    mels = 3.0 * freq / 200.0
    log_region = freq >= 1000.0
    mels = np.where(log_region, 15.0 + np.log(np.maximum(freq, 1e-10) / 1000.0) * (27.0 / np.log(6.4)), mels)
    return mels


def _mel_to_hz(mels):
    mels = np.asarray(mels, dtype=np.float64)
    freq = 200.0 * mels / 3.0
    log_region = mels >= 15.0
    return np.where(log_region, 1000.0 * np.exp(np.log(6.4) * (mels - 15.0) / 27.0), freq)


def _mel_filters() -> np.ndarray:
    """(N_FFT//2 + 1, N_MELS) triangular filters with slaney normalization."""
    fft_freqs = np.linspace(0, SAMPLE_RATE // 2, N_FFT // 2 + 1)
    mel_freqs = np.linspace(_hz_to_mel(0.0), _hz_to_mel(SAMPLE_RATE / 2), N_MELS + 2)
    filter_freqs = _mel_to_hz(mel_freqs)
    diff = np.diff(filter_freqs)
    slopes = filter_freqs[None, :] - fft_freqs[:, None]
    down = -slopes[:, :-2] / diff[:-1]
    up = slopes[:, 2:] / diff[1:]
    filters = np.maximum(0.0, np.minimum(down, up))
    enorm = 2.0 / (filter_freqs[2:N_MELS + 2] - filter_freqs[:N_MELS])
    return filters * enorm[None, :]


_FILTERS = _mel_filters()
_WINDOW = np.hanning(N_FFT + 1)[:-1]  # periodic Hann


def fit_window(audio: np.ndarray) -> np.ndarray:
    """Keep the last 8 s; shorter audio gets zeros at the start."""
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if audio.size >= N_SAMPLES:
        return audio[-N_SAMPLES:]
    return np.pad(audio, (N_SAMPLES - audio.size, 0))


def log_mel(audio: np.ndarray) -> np.ndarray:
    """Whisper log-mel features of an 8 s window: float32 (80, 800)."""
    x = fit_window(audio).astype(np.float64)
    x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)
    x = np.pad(x, (N_FFT // 2, N_FFT // 2), mode="reflect")
    n_frames = 1 + (x.size - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n_frames)[:, None]
    power = np.abs(np.fft.rfft(x[idx] * _WINDOW, n=N_FFT, axis=1)) ** 2
    mel = np.maximum(power @ _FILTERS, 1e-10).T
    spec = np.log10(mel)[:, :-1]
    spec = np.maximum(spec, spec.max() - 8.0)
    return ((spec + 4.0) / 4.0).astype(np.float32)


def model_path(download: bool = True) -> Optional[Path]:
    """Local model file, downloading it once; None when it is not available."""
    path = MODEL_DIR / MODEL_FILE
    if path.exists():
        return path
    if not download:
        return None
    try:
        from huggingface_hub import hf_hub_download
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        return Path(hf_hub_download(REPO_ID, MODEL_FILE, local_dir=str(MODEL_DIR)))
    except Exception as e:
        _log(f"[ERIS] Fin de turno: no pude bajar el modelo ({type(e).__name__})")
        return None


class SmartTurn:
    """Says whether a turn sounds finished. Fails open (None)."""

    def __init__(self, threshold: float = DEFAULT_THRESHOLD, path: Optional[Path] = None) -> None:
        self.threshold = threshold
        self._path = path
        self._session = None
        self._failed = False
        self._lock = threading.Lock()

    def warm_up(self) -> bool:
        """Load the model now (it may download); True when it is ready."""
        return self._load() is not None

    def _load(self):
        with self._lock:
            if self._session is not None or self._failed:
                return self._session
            try:
                import onnxruntime as ort
                path = self._path or model_path()
                if path is None:
                    self._failed = True
                    return None
                so = ort.SessionOptions()
                so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                so.inter_op_num_threads = 1
                so.intra_op_num_threads = 1
                so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                self._session = ort.InferenceSession(str(path), sess_options=so,
                                                     providers=["CPUExecutionProvider"])
            except Exception as e:
                _log(f"[ERIS] Fin de turno: modelo no disponible ({type(e).__name__})")
                self._failed = True
            return self._session

    def probability(self, pcm: bytes) -> Optional[float]:
        """Chance (0-1) that the turn in this 16 kHz int16 audio is finished."""
        session = self._load()
        if session is None or not pcm:
            return None
        try:
            audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
            features = log_mel(audio)[None, :, :]
            out = session.run(None, {"input_features": features})
            return float(np.asarray(out[0]).reshape(-1)[0])
        except Exception as e:
            _log(f"[ERIS] Fin de turno: error del modelo ({type(e).__name__})")
            return None

    def is_complete(self, pcm: bytes) -> Optional[bool]:
        prob = self.probability(pcm)
        if prob is None:
            return None
        return prob > self.threshold


def from_config(cfg: dict) -> Optional[SmartTurn]:
    """``cascade_turn_model`` (default on) and ``cascade_turn_threshold``."""
    if not cfg.get("cascade_turn_model", True):
        return None
    try:
        threshold = float(cfg.get("cascade_turn_threshold", DEFAULT_THRESHOLD))
    except (TypeError, ValueError):
        threshold = DEFAULT_THRESHOLD
    return SmartTurn(threshold=threshold)
