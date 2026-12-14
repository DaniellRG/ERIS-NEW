"""Cascade voice: microphone -> speech-to-text -> text reply -> spoken reply.

Gemini Live dictates its transcript at speaking pace, so a cloned voice that
re-reads it always waits for the next words. In the cascade, the whole reply is
text before ERIS speaks, and the cloned voice reads it in one stream.

Pieces:
- ``UtteranceDetector`` cuts the 16 kHz int16 mic stream into utterances: speech
  starts above an adaptive noise floor and ends after a silence.
- ``is_phantom`` drops what Whisper invents on noise ("Gracias.", credits).
- ``CascadeVoice`` runs one utterance at a time on a worker thread:
  transcribe -> accept (wake gate) -> respond -> speak. The mic is deaf while
  ERIS answers and for a short tail after, so she never hears herself.
"""
from __future__ import annotations

import queue
import re
import threading
import time
import unicodedata
from collections import deque
from typing import Callable, Optional

import numpy as np

SAMPLE_RATE = 16000


class UtteranceDetector:
    """Split a 16 kHz mono int16 PCM stream into utterances."""

    def __init__(self, rate: int = SAMPLE_RATE, frame_ms: int = 30,
                 end_silence_ms: int = 700, min_speech_ms: int = 250,
                 pre_roll_ms: int = 300, max_utterance_s: float = 30.0,
                 min_level: float = 0.012, floor_ratio: float = 3.0) -> None:
        self._frame_bytes = int(rate * frame_ms / 1000) * 2
        self._frame_ms = frame_ms
        self._end_silence_ms = end_silence_ms
        self._min_speech_ms = min_speech_ms
        self._max_bytes = int(rate * max_utterance_s) * 2
        self._min_level = min_level
        self._floor_ratio = floor_ratio
        self._pre_roll: deque[bytes] = deque(maxlen=max(1, pre_roll_ms // frame_ms))
        self._floor = min_level / floor_ratio
        self._pending = b""
        self.reset()

    def reset(self) -> None:
        """Forget any speech in progress (the noise floor is kept)."""
        self._pending = b""
        self._pre_roll.clear()
        self._speech: Optional[bytearray] = None
        self._voiced_ms = 0
        self._silence_ms = 0

    def _threshold(self) -> float:
        return max(self._min_level, self._floor * self._floor_ratio)

    def feed(self, pcm: bytes) -> list[bytes]:
        """Add mic audio; return the utterances it completed."""
        done: list[bytes] = []
        data = self._pending + pcm
        usable = len(data) - len(data) % self._frame_bytes
        self._pending = data[usable:]
        for i in range(0, usable, self._frame_bytes):
            utterance = self._frame(data[i:i + self._frame_bytes])
            if utterance is not None:
                done.append(utterance)
        return done

    def _frame(self, frame: bytes) -> Optional[bytes]:
        samples = np.frombuffer(frame, dtype=np.int16).astype(np.float32) / 32768.0
        level = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
        voiced = level > self._threshold()
        if self._speech is None:
            if not voiced:
                self._floor = 0.95 * self._floor + 0.05 * level
                self._pre_roll.append(frame)
                return None
            self._speech = bytearray(b"".join(self._pre_roll))
            self._pre_roll.clear()
        self._speech.extend(frame)
        if voiced:
            self._voiced_ms += self._frame_ms
            self._silence_ms = 0
        else:
            self._silence_ms += self._frame_ms
        if self._silence_ms >= self._end_silence_ms or len(self._speech) >= self._max_bytes:
            speech, voiced_ms = bytes(self._speech), self._voiced_ms
            self._speech, self._voiced_ms, self._silence_ms = None, 0, 0
            if voiced_ms >= self._min_speech_ms:
                return speech
        return None


_PHANTOM_PATTERNS = (
    r"gracias",
    r"muchas gracias",
    r"gracias por ver(?: el video)?",
    r"subtitulos? (?:realizados? )?por .*",
    r"amara\.org.*",
    r"suscribete.*",
)
_PHANTOM_RE = re.compile(r"^(?:%s)$" % "|".join(_PHANTOM_PATTERNS))


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s.]", " ", text)).strip(" .")


def is_phantom(text: str) -> bool:
    """True for what Whisper makes up on noise or silence."""
    plain = _plain(text or "")
    if len(re.sub(r"[^a-z0-9]", "", plain)) < 2:
        return True
    return bool(_PHANTOM_RE.match(plain))


_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def split_for_voice(text: str, limit: int = 1500) -> list[str]:
    """Cut a reply into blocks of at most ``limit`` characters.

    The cloned voice takes one block per request; each block ends at a
    sentence end when one fits, else at a space.
    """
    text = (text or "").strip()
    blocks: list[str] = []
    current = ""
    for sentence in _SENTENCE_END.split(text):
        while len(sentence) > limit:
            cut = sentence.rfind(" ", 0, limit + 1)
            cut = cut if cut > 0 else limit
            if current:
                blocks.append(current)
                current = ""
            blocks.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if not sentence:
            continue
        if current and len(current) + 1 + len(sentence) > limit:
            blocks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}" if current else sentence
    if current:
        blocks.append(current)
    return blocks


class CascadeVoice:
    """Answer each utterance: transcribe -> accept -> respond -> speak."""

    def __init__(self, transcribe: Callable[[bytes], str],
                 respond: Callable[[str], str], speak: Callable[[str], None], *,
                 accept: Callable[[str], Optional[str]] = lambda text: text,
                 is_muted: Callable[[], bool] = lambda: False,
                 detector: Optional[UtteranceDetector] = None,
                 echo_tail: float = 0.6) -> None:
        self._transcribe = transcribe
        self._respond = respond
        self._speak = speak
        self._accept = accept
        self._is_muted = is_muted
        self._detector = detector or UtteranceDetector()
        self._echo_tail = echo_tail
        self._lock = threading.Lock()
        self._busy = False
        self._deaf_until = 0.0
        self._queue: "queue.Queue[Optional[bytes]]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None

    def feed_mic(self, pcm: bytes) -> None:
        """Mic audio at 16 kHz int16 (any thread). Ignored while ERIS answers."""
        with self._lock:
            if self._busy or time.monotonic() < self._deaf_until or self._is_muted():
                self._detector.reset()
                return
            for utterance in self._detector.feed(pcm):
                self._busy = True
                self._detector.reset()
                self._queue.put(utterance)
                break

    def handle(self, audio: bytes) -> Optional[str]:
        """Answer one utterance; return the reply spoken, or None."""
        try:
            text = (self._transcribe(audio) or "").strip()
            if is_phantom(text):
                return None
            text = self._accept(text)
            if not text:
                return None
            reply = (self._respond(text) or "").strip()
            if not reply:
                return None
            self._speak(reply)
            return reply
        except Exception as exc:  # one bad turn never stops listening
            print(f"[ERIS] Cascade voice error: {type(exc).__name__}: {exc}")
            return None

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True,
                                            name="eris-cascade-voice")
            self._thread.start()

    def stop(self) -> None:
        if self._thread is not None:
            self._queue.put(None)
            self._thread.join(timeout=5)
            self._thread = None

    def _run(self) -> None:
        while True:
            audio = self._queue.get()
            if audio is None:
                return
            try:
                self.handle(audio)
            finally:
                with self._lock:
                    self._busy = False
                    self._deaf_until = time.monotonic() + self._echo_tail
                    self._detector.reset()
