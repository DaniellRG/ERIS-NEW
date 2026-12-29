"""How loud her voice is at each moment, so whatever draws her moves with what is heard.

The player hands over each piece of sound before it plays; a piece may last seconds, so its
levels go on a timeline that starts when that piece will be heard. Any thread may write or read.
"""
from __future__ import annotations

import collections
import threading
import time

import numpy as np

STEP = 1 / 30       # seconds of sound behind each level
_KEEP = 1.5         # how far back the levels are kept: the bars show the last instants too
_QUIET = 250.0      # under this RMS (16 bits) she is between two words
_FORGET = 0.25      # how fast an old loud peak stops counting, per second of sound

_lock = threading.Lock()
_levels: collections.deque = collections.deque()  # (moment it is heard, level 0..1)
_end = 0.0
_peak = 0.0


def voice(pcm: bytes, rate: int = 24000, delay: float = 0.0, now: float | None = None) -> None:
    """A piece of 16-bit mono sound that will be heard after ``delay`` seconds, or after the previous one."""
    global _end, _peak
    now = time.monotonic() if now is None else now
    sound = np.frombuffer(pcm[:len(pcm) // 2 * 2], dtype=np.int16).astype(np.float32)
    if not sound.size:
        return
    size = max(1, int(rate * STEP))
    with _lock:
        at = max(now + delay, _end)
        for start in range(0, sound.size, size):
            piece = sound[start:start + size]
            rms = float(np.sqrt(np.mean(piece * piece)))
            _peak = max(rms, _peak * (1 - _FORGET * STEP), _QUIET * 4)
            _levels.append((at + start / rate, 0.0 if rms < _QUIET else min(1.0, rms / _peak)))
        _end = at + sound.size / rate
        while _levels and _levels[0][0] < now - _KEEP:
            _levels.popleft()


def nudge(level: float, now: float | None = None) -> None:
    """A level somebody else measured (a voice that does not pass through ``voice``)."""
    global _end
    now = time.monotonic() if now is None else now
    with _lock:
        if _end > now - 0.5:  # the timeline knows better
            return
        _levels.append((now, max(0.0, min(1.0, float(level)))))
        while _levels[0][0] < now - _KEEP:
            _levels.popleft()


def hush() -> None:
    """She stopped: what was still to be heard will not be."""
    global _end
    with _lock:
        _levels.clear()
        _end = 0.0


def level(at: float | None = None) -> float:
    """How loud she is (0..1) at that moment of ``time.monotonic``; 0 when nothing sounds."""
    at = time.monotonic() if at is None else at
    with _lock:
        for moment, value in reversed(_levels):
            if moment <= at:
                return value if at - moment < 0.15 else 0.0
    return 0.0
