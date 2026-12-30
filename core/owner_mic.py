"""What the owner says in a Discord call, taken from their real microphone.

Discord sends whatever microphone it uses: with an equalizer (SteelSeries Sonar, FxSound)
that is a filtered copy whose noise gate eats the start and the soft parts of a phrase.
When they are at this PC, ERIS already hears the real microphone, so a phrase that
arrived through Discord is read from there. Discord decides WHEN they spoke (muted there means
nothing is taken) and both sounds must rise and fall together: on a phone, in another room or
with another voice near the PC they do not, and Discord's copy is used.
"""
from __future__ import annotations

import time

import numpy as np

from core import mic_source

RATE = 16000
STEP = 320  # 20 ms
LATE_S = 1.5    # Discord's sound arrives after the microphone's
AROUND_S = 0.3  # kept on each side: what the noise gate ate
ALIKE = 0.6
MIN_RMS = 60.0


def _loudness(pcm: np.ndarray) -> np.ndarray:
    n = len(pcm) // STEP * STEP
    rms = np.sqrt((pcm[:n].reshape(-1, STEP).astype(np.float32) ** 2).mean(axis=1))
    smooth = np.convolve(np.log1p(rms), np.ones(3) / 3, mode="same")
    return smooth


def match(sent: bytes, mic: bytes) -> tuple[float, int]:
    """How alike they rise and fall (-1..1), and where in ``mic`` (20 ms steps) ``sent`` starts."""
    a = _loudness(np.frombuffer(sent, dtype=np.int16))
    b = _loudness(np.frombuffer(mic, dtype=np.int16))
    if len(a) < 20 or len(b) < len(a) or a.std() < 0.2:
        return 0.0, 0
    a = (a - a.mean()) / a.std()
    best, at = 0.0, 0
    for lag in range(len(b) - len(a) + 1):
        part = b[lag:lag + len(a)]
        spread = part.std()
        if spread < 0.2:
            continue
        r = float(np.mean(a * (part - part.mean())) / spread)
        if r > best:
            best, at = r, lag
    return best, at


def clean(sent: bytes, *, source=None, now: float | None = None) -> bytes:
    """The same phrase from the real microphone, or ``sent`` when it is not there."""
    source = source or mic_source.active()
    if source is None or not sent:
        return sent
    now = time.monotonic() if now is None else now
    mic = source.clip(now - len(sent) / (2 * RATE) - LATE_S, now)
    alike, at = match(sent, mic)
    if alike < ALIKE:
        return sent
    around = int(AROUND_S * RATE)
    start = max(0, at * STEP - around)
    end = at * STEP + len(sent) // 2 + around
    found = mic[start * 2:end * 2]
    if np.percentile(np.expm1(_loudness(np.frombuffer(found, dtype=np.int16))), 90) < MIN_RMS:
        return sent
    return found
