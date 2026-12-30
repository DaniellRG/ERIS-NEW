"""Cascade voice: microphone -> speech-to-text -> text reply -> spoken reply.

Gemini Live dictates its transcript at speaking pace, so a cloned voice that
re-reads it always waits for the next words. In the cascade, the whole reply is
text before ERIS speaks, and the cloned voice reads it in one stream.

Pieces:
- ``UtteranceDetector`` cuts the 16 kHz int16 mic stream into utterances: speech
  starts above an adaptive noise floor and ends after a silence. With an
  end-of-turn model (``core/smart_turn.py``) a short pause ends the turn only
  when it sounds finished; otherwise it waits up to ``max_silence_ms``.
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
from typing import Any, Callable, Iterator, Optional

import numpy as np

SAMPLE_RATE = 16000


MAX_EXTRA_MS = 600     # ceiling of the learned extra end-of-turn wait
QUICK_FOLLOW_S = 1.2   # he spoke again this soon after his turn ended: it ended too early
CUT_NOTE_TTL_S = 30.0  # a cut note older than this is not about his next words
CHARS_PER_SECOND = 14.0  # about how fast her voice reads Spanish
FIRST_AUDIO_S = 0.7      # before the first sound of a reply
NEAR_END_CHARS = 40      # a "sí" with less than this left may answer her question


def cut_note(reply: str, elapsed: float) -> str:
    """What her next turn is told after he cut her off ``elapsed`` s into ``reply``.

    Only the time is known, so what she got to say is estimated from her
    speaking pace; the rest he never heard (idea: Open-LLM-VTuber keeps only
    the heard part of an interrupted reply).
    """
    n = int(max(0.0, elapsed - FIRST_AUDIO_S) * CHARS_PER_SECOND)
    said = reply[:n]
    if n < len(reply):
        said = said.rsplit(" ", 1)[0] if " " in said else ""
    said = said.strip()
    if len(said) < 12:
        return "[TE CORTÓ apenas empezaste a hablar: no escuchó tu respuesta anterior.]"
    return (f"[TE CORTÓ mientras hablabas: llegaste a decir más o menos «{said[-160:]}…» "
            "y el resto no lo escuchó.]")


class UtteranceDetector:
    """Split a 16 kHz mono int16 PCM stream into utterances."""

    def __init__(self, rate: int = SAMPLE_RATE, frame_ms: int = 30,
                 end_silence_ms: int = 700, min_speech_ms: int = 250,
                 pre_roll_ms: int = 300, max_utterance_s: float = 30.0,
                 min_level: float = 0.012, floor_ratio: float = 3.0,
                 end_of_turn: Optional[Callable[[bytes], Optional[bool]]] = None,
                 turn_check_ms: int = 300, max_silence_ms: int = 2000) -> None:
        self._frame_bytes = int(rate * frame_ms / 1000) * 2
        self._frame_ms = frame_ms
        self._end_silence_ms = end_silence_ms
        self._min_speech_ms = min_speech_ms
        self._max_bytes = int(rate * max_utterance_s) * 2
        self._min_level = min_level
        self._floor_ratio = floor_ratio
        self._end_of_turn = end_of_turn
        self._turn_check_ms = turn_check_ms
        self._max_silence_ms = max_silence_ms
        self._pre_roll: deque[bytes] = deque(maxlen=max(1, pre_roll_ms // frame_ms))
        self._floor = min_level / floor_ratio
        self._pending = b""
        self.extra_ms = 0  # learned: he keeps talking after short pauses (lengthen/relax)
        self.reset()

    def lengthen(self, step: int = 100) -> None:
        """He spoke again right after his turn ended: wait a little longer next time."""
        self.extra_ms = min(MAX_EXTRA_MS, self.extra_ms + step)

    def relax(self, step: int = 10) -> None:
        """A normal turn: the learned extra wait fades slowly."""
        self.extra_ms = max(0, self.extra_ms - step)

    def reset(self) -> None:
        """Forget any speech in progress (the noise floor is kept)."""
        self._pending = b""
        self._pre_roll.clear()
        self._speech: Optional[bytearray] = None
        self._voiced_ms = 0
        self._silence_ms = 0
        self._wait_ms = self._end_silence_ms + self.extra_ms  # silence that ends this pause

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
            self._wait_ms = self._end_silence_ms + self.extra_ms
        else:
            self._silence_ms += self._frame_ms
            crossed = (self._silence_ms >= self._turn_check_ms
                       > self._silence_ms - self._frame_ms)  # once per pause
            if (self._end_of_turn is not None and crossed
                    and self._voiced_ms >= self._min_speech_ms):
                self._wait_ms = self._ask_turn_model(bytes(self._speech))
        if self._silence_ms >= self._wait_ms or len(self._speech) >= self._max_bytes:
            speech, voiced_ms = bytes(self._speech), self._voiced_ms
            self._speech, self._voiced_ms, self._silence_ms = None, 0, 0
            self._wait_ms = self._end_silence_ms + self.extra_ms
            if voiced_ms >= self._min_speech_ms:
                return speech
        return None

    def _ask_turn_model(self, speech: bytes) -> int:
        """Silence (ms) that ends this pause, by the end-of-turn model."""
        try:
            finished = self._end_of_turn(speech)
        except Exception:
            finished = None
        if finished is True:
            return self._turn_check_ms + self.extra_ms
        if finished is False:
            return self._max_silence_ms
        return self._end_silence_ms + self.extra_ms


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


_STOP_WORDS = {"para", "basta", "callate", "calla", "silencio", "espera",
               "espere", "stop", "alto"}
_STOP_FILLER = {"eris", "ya", "che", "porfa", "ok"}


def is_stop_phrase(text: str) -> bool:
    """True for a short order to stop talking ("para", "basta", "Eris, callate")."""
    words = _plain(text or "").replace(".", " ").split()
    if not words or len(words) > 3:
        return False
    return (all(w in _STOP_WORDS or w in _STOP_FILLER for w in words)
            and any(w in _STOP_WORDS for w in words))


# A quick "ajá", "sí" or a laugh while she speaks: he is listening, not cutting her
# (idea: Capri desktop keeps talking over a laugh or a quick yeah).
_BACKCHANNEL_WORDS = {"si", "aja", "ajam", "aha", "uhum", "mhm", "mm", "mmm", "hm", "hmm",
                      "claro", "dale", "ok", "okey", "bien", "exacto", "obvio", "ya", "ah",
                      "oh", "uh", "re", "posta", "sisi", "risas", "risa"}
_LAUGH_RE = re.compile(r"^(?:j+[aeiou]+)+j*$|^(?:h+a+){2,}h*$")


def is_backchannel(text: str) -> bool:
    """True for at most 3 words of agreement or laughter ("ajá", "sí, sí", "jajaja")."""
    words = _plain(text or "").replace(".", " ").split()
    if not words or len(words) > 3:
        return False
    return all(w in _BACKCHANNEL_WORDS or _LAUGH_RE.match(w) for w in words)


_NO_WORDS = {"no", "nop", "nah", "nones"}


def is_short_no(text: str) -> bool:
    """A bare "no" (at most 3 words): weighed like a "sí", so neither answer is favored."""
    words = _plain(text or "").replace(".", " ").split()
    return 0 < len(words) <= 3 and all(w in _NO_WORDS or w in _BACKCHANNEL_WORDS
                                       for w in words) and any(w in _NO_WORDS for w in words)


def _content_words(text: str) -> list[str]:
    return [w for w in _plain(text or "").replace(".", " ").split() if len(w) >= 3]


def is_echo(heard: str, reply: str, share: float = 0.6) -> bool:
    """True when what the mic heard is ERIS's own reply coming back."""
    words = _content_words(heard)
    if not words:
        return True
    if len(words) < 5:  # short: only her exact words count ("para qué sirve eso" is not)
        flat = lambda t: " ".join(_plain(t or "").replace(".", " ").split())
        return f" {flat(heard)} " in f" {flat(reply)} "
    spoken = set(_content_words(reply))
    return sum(w in spoken for w in words) / len(words) >= share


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


# The cloned voice drifts (fainter, then noise) on long requests: about 80 s
# of audio in one request lost most of its level. Short blocks keep it clean.
VOICE_BLOCK_CHARS = 300
PCM_SECOND = 48000    # bytes of one second of her voice (24 kHz, 16 bits)
PAID_AHEAD_S = 6.0    # sound kept ready with a voice paid by the letter


class _Stopped(Exception):
    pass


SPEAKER_RETRY_WAIT = 1.0  # seconds before opening a speaker that just failed again


def open_speaker(opener: Callable[[Any], Any], device: Any, *, sleep: Callable[[float], None] = None):
    """``opener(device)``, retried once when the device vanished for a moment, then the default output.

    A sound driver that restarts (FxSound, a headset plugged in) makes PortAudio fail with
    "no driver installed"; the whole reply used to be lost. Other errors are raised as they are."""
    def portaudio(exc: Exception) -> bool:
        return type(exc).__name__ == "PortAudioError"

    sleep = sleep or time.sleep
    try:
        return opener(device)
    except Exception as exc:
        if not portaudio(exc):
            raise
        print(f"[ERIS] Speaker failed ({exc}); trying again")
    sleep(SPEAKER_RETRY_WAIT)
    try:
        return opener(device)
    except Exception as exc:
        if device is None or not portaudio(exc):
            raise
        print(f"[ERIS] Speaker {device} still failing; using the default output")
    return opener(None)


def play_blocks(blocks: list[str], *, feed: Callable[[str, Callable[[bytes], None]], bool],
                fallback: Callable[[str], bytes], play: Callable[[Iterator[bytes]], None],
                hush: threading.Event, ahead: Optional[float] = None) -> None:
    """Speak ``blocks`` as one continuous stream.

    A producer thread generates each block (``feed(block, put)``; ``fallback``
    when it delivered nothing) while ``play`` is still playing the previous
    one, so short blocks leave no pause. ``hush`` stops both. With ``ahead`` a
    block is asked for only when fewer seconds of sound than that wait to be
    heard: a voice paid by the letter is not paid for what an interruption cuts.
    """
    chunks: "queue.Queue[Optional[bytes]]" = queue.Queue()
    done = threading.Event()
    delivered = [False]  # audio of the current block already queued
    made, taken = [0], [0]  # bytes queued and handed to the speaker, each counted by one thread

    def put(chunk: bytes) -> None:
        if hush.is_set() or done.is_set():
            raise _Stopped()
        delivered[0] = True
        made[0] += len(chunk)
        chunks.put(chunk)

    def produce() -> None:
        try:
            for block in blocks:
                while ahead is not None and made[0] - taken[0] > ahead * PCM_SECOND:
                    if hush.wait(0.05) or done.is_set():
                        return
                if hush.is_set() or done.is_set():
                    return
                delivered[0] = False
                try:
                    ok = feed(block, put)
                except _Stopped:
                    return
                except Exception as exc:
                    print(f"[ERIS] Voice block failed: {type(exc).__name__}: {exc}")
                    ok = delivered[0]  # never repeat audio already queued
                if hush.is_set() or done.is_set():
                    return
                if not ok:
                    try:
                        pcm = fallback(block)
                    except Exception as exc:  # skip this block, keep the rest of the reply
                        print(f"[ERIS] Voice fallback failed: {type(exc).__name__}: {exc}")
                        pcm = b""
                    if pcm:
                        made[0] += len(pcm)
                        chunks.put(pcm)
        finally:
            chunks.put(None)

    def stream() -> Iterator[bytes]:
        while not hush.is_set():
            try:
                chunk = chunks.get(timeout=0.05)  # notice a hush while a block is generating
            except queue.Empty:
                continue
            if chunk is None or hush.is_set():
                return
            taken[0] += len(chunk)
            yield chunk

    producer = threading.Thread(target=produce, daemon=True, name="eris-voice-blocks")
    producer.start()
    try:
        play(stream())
    finally:
        done.set()


_NAMES_HER_RE = re.compile(r"\beris\b", re.IGNORECASE)


def _log(line: str) -> None:
    """Print a diagnostic line; a console that cannot encode it never costs a turn."""
    try:
        print(line, flush=True)
    except Exception:
        pass


class CascadeVoice:
    """Answer each utterance: transcribe -> accept -> respond -> speak.

    With ``interrupt``, the mic keeps listening while ERIS speaks (barge-in):
    her own words heard back are ignored, a short stop phrase only stops her,
    and anything else stops her and is answered as the next turn.
    """

    def __init__(self, transcribe: Callable[[bytes], str],
                 respond: Callable[[str], str], speak: Callable[[str], None], *,
                 accept: Callable[[str], Optional[str]] = lambda text: text,
                 is_muted: Callable[[], bool] = lambda: False,
                 detector: Optional[UtteranceDetector] = None,
                 echo_tail: float = 0.6,
                 interrupt: Optional[Callable[[], None]] = None,
                 is_owner: Callable[[bytes], Optional[bool]] = lambda audio: None,
                 near_owner: Callable[[bytes], bool] = lambda audio: False,
                 stop_work: Optional[Callable[[], None]] = None) -> None:
        # called when he says "pará" while she works on a request
        self._stop_work = stop_work
        self._transcribe = transcribe
        self._is_owner = is_owner
        self._near_owner = near_owner
        self._respond = respond
        self._speak = speak
        self._accept = accept
        self._is_muted = is_muted
        self._detector = detector or UtteranceDetector()
        self._echo_tail = echo_tail
        self._lock = threading.Lock()
        self._busy = False
        self._deaf_until = 0.0
        self._queue: "queue.Queue[Optional[bytes | str]]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._interrupt = interrupt
        self._speaking: Optional[str] = None  # reply being spoken now
        self._barge_queue: "queue.Queue[Optional[tuple[bytes, Optional[str]]]]" = queue.Queue()
        self._barge_thread: Optional[threading.Thread] = None
        self._held: Optional[bytes] = None  # heard while she was thinking, answered next
        self._turn_at = 0.0   # when his last turn ended
        self._spoke_at = 0.0  # when she started speaking the current reply
        self._cut: Optional[tuple[str, float]] = None  # (note, when) after he cut her off
        self.heard_seconds = 0.0  # how long the phrase being judged lasted

    def feed_mic(self, pcm: bytes) -> None:
        """Mic audio at 16 kHz int16 (any thread). Ignored while ERIS answers."""
        with self._lock:
            if (self._busy and self._speaking is not None
                    and self._interrupt is not None and not self._is_muted()):
                for utterance in self._detector.feed(pcm):
                    self._detector.reset()
                    self._barge_queue.put((utterance, self._speaking))
                    break
                return
            if (self._busy and self._speaking is None and not self._is_muted()
                    and time.monotonic() >= self._deaf_until):
                # she is thinking: keep what he says (it used to be dropped,
                # so he had to say it again); the newest one is answered next
                for utterance in self._detector.feed(pcm):
                    self._detector.reset()
                    began = time.monotonic() - len(utterance) / (2 * SAMPLE_RATE)
                    if began - self._turn_at < QUICK_FOLLOW_S:
                        self._detector.lengthen()  # his turn ended too early
                    self._held = utterance
                    if self._stop_work is not None and self._barge_thread is not None:
                        self._barge_queue.put((utterance, None))
                    break
                return
            if self._busy or time.monotonic() < self._deaf_until or self._is_muted():
                self._detector.reset()
                return
            for utterance in self._detector.feed(pcm):
                self._busy = True
                self._detector.reset()
                self._detector.relax()
                self._turn_at = time.monotonic()
                self._queue.put(utterance)
                break

    def handle(self, audio: bytes) -> Optional[str]:
        """Answer one utterance; return the reply spoken, or None."""
        try:
            other = self._other_voice(audio)
            if other and not self._near_owner(audio):
                _log("[ERIS] Heard (ignored, otra voz)")
                return None
            text = (self._transcribe(audio) or "").strip()
            if other and not _NAMES_HER_RE.search(text):
                # close to the limit: the owner calling her by name always gets through
                _log("[ERIS] Heard (ignored, otra voz)")
                return None
            if is_phantom(text):
                return None
            heard = text
            self.heard_seconds = len(audio) / (2 * SAMPLE_RATE)
            text = self._accept(text)
            if not text:
                _log(f"[ERIS] Heard (ignored, sin 'Eris'): {heard}")
                return None
            _log(f"[ERIS] Heard: {text}")
            return self._answer(text)
        except Exception as exc:  # one bad turn never stops listening
            print(f"[ERIS] Cascade voice error: {type(exc).__name__}: {exc}")
            return None

    def _other_voice(self, audio: bytes) -> bool:
        """True only when the voice check is sure this is not the owner."""
        try:
            verdict = self._is_owner(audio)
            if verdict:
                from core import mic_source
                source = mic_source.active()
                if source is not None:
                    source.heard_owner()
            return verdict is False
        except Exception:
            return False

    def _answer(self, text: str) -> Optional[str]:
        with self._lock:
            cut, self._cut = self._cut, None
        note = cut[0] if cut and time.monotonic() - cut[1] < CUT_NOTE_TTL_S else ""
        reply = (self._respond(f"{note}\n{text}" if note else text) or "").strip()
        if not reply:
            return None
        self._say(reply)
        return reply

    def announce(self, text: str) -> bool:
        """Say ``text`` on her own (small talk, an alert) after the turn in progress.

        It goes through the same worker as his turns, so it never talks over a
        reply, and he can cut it like one. False when the voice is not running.
        """
        text = (text or "").strip()
        if not text or self._thread is None:
            return False
        self._queue.put(("announce", text))
        return True

    def _say(self, reply: str, channel: str = "cascade") -> None:
        """Speak ``reply``; barge-in listens while it plays.

        ``channel`` is the learning log's: a cut of a line she started on her own
        judges that line (``presence``), not his last turn.
        """
        with self._lock:
            self._speaking = reply
            self._say_channel = channel
            self._spoke_at = time.monotonic()
            self._detector.reset()
        try:
            self._speak(reply)
        finally:
            with self._lock:
                self._speaking = None
                # the tail of her own voice is never kept as his words
                self._deaf_until = time.monotonic() + self._echo_tail

    def _barge(self, audio: bytes, reply: Optional[str]) -> None:
        """Judge one utterance heard while ERIS was speaking ``reply``.

        ``reply`` is None when she was working in silence: only a stop phrase counts
        (anything else stays held and is answered next)."""
        if reply is None:
            self._stop_if_asked(audio)
            return
        try:
            if self._other_voice(audio):
                return
            text = (self._transcribe(audio) or "").strip()
            if is_phantom(text):
                return
            self.heard_seconds = len(audio) / (2 * SAMPLE_RATE)
            if is_stop_phrase(text):
                if self._cut_if_speaking(reply):
                    self._learn_cut("stop_phrase", text)
                    self._interrupt()
                return
            if is_backchannel(text) or is_short_no(text):
                # mid-reply he is only listening; near the end it may answer her question
                if not self._near_end(reply):
                    if is_backchannel(text):
                        self._learn_backchannel(text)
                    return
                text = self._accept(text)
                if text:
                    self._queue.put(text)  # answered after her reply, which goes on
                return
            if is_echo(text, reply):
                return
            text = self._accept(text)
            if not text:
                return
            self._queue.put(text)
            if self._cut_if_speaking(reply):
                self._learn_cut("barge_in", text)
                self._interrupt()
        except Exception as exc:
            print(f"[ERIS] Cascade barge-in error: {type(exc).__name__}: {exc}")

    def _stop_if_asked(self, audio: bytes) -> None:
        try:
            if self._other_voice(audio) or not is_stop_phrase((self._transcribe(audio) or "").strip()):
                return
            with self._lock:
                if self._held is audio:
                    self._held = None  # it is an order, not the next question
                working = self._busy and self._speaking is None
            if working:
                _log("[ERIS] ✋ Me pediste que pare lo que estoy haciendo")
                self._stop_work()
        except Exception as exc:
            print(f"[ERIS] Cascade stop error: {type(exc).__name__}: {exc}")

    def say_now(self, line: str) -> None:
        """A short line in the middle of his turn ("me pongo con eso"), from the turn's own thread."""
        self._say(line)

    def _cut_if_speaking(self, reply: str) -> bool:
        """Note what she got to say, in one step with the check that she still speaks."""
        with self._lock:
            if self._speaking is not reply:
                return False
            now = time.monotonic()
            self._cut = (cut_note(reply, now - self._spoke_at), now)
            self._cut_after = now - self._spoke_at
            return True

    def _near_end(self, reply: str) -> bool:
        """She finished ``reply`` or has about ``NEAR_END_CHARS`` of it left."""
        with self._lock:
            if self._speaking is not reply:
                return True
            elapsed = time.monotonic() - self._spoke_at
        said = int(max(0.0, elapsed - FIRST_AUDIO_S) * CHARS_PER_SECOND)
        return len(reply) - said <= NEAR_END_CHARS

    def _learn_backchannel(self, heard: str) -> None:
        """He was listening: the learning log keeps it as a good sign, not a cut."""
        try:
            from core import learning_log
            learning_log.signal("backchannel", channel=getattr(self, "_say_channel", "cascade"),
                                detail=heard)
        except Exception:
            pass

    def _learn_cut(self, kind: str, heard: str) -> None:
        """The learning log keeps that he cut this reply, and after how long."""
        try:
            from core import learning_log
            learning_log.signal(kind, channel=getattr(self, "_say_channel", "cascade"),
                                value=round(getattr(self, "_cut_after", 0.0), 2), detail=heard)
        except Exception:
            pass

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True,
                                            name="eris-cascade-voice")
            self._thread.start()
        if self._interrupt is not None and self._barge_thread is None:
            self._barge_thread = threading.Thread(target=self._run_barge, daemon=True,
                                                  name="eris-cascade-barge")
            self._barge_thread.start()

    def stop(self) -> None:
        if self._barge_thread is not None:
            self._barge_queue.put(None)
            self._barge_thread.join(timeout=5)
            self._barge_thread = None
        if self._thread is not None:
            self._queue.put(None)
            self._thread.join(timeout=5)
            self._thread = None

    def _run_barge(self) -> None:
        while True:
            item = self._barge_queue.get()
            if item is None:
                return
            self._barge(*item)

    def _run(self) -> None:
        while True:
            audio = self._queue.get()
            if audio is None:
                return
            try:
                if isinstance(audio, tuple):  # ("announce", text): she speaks on her own
                    if self._is_muted():
                        continue
                    with self._lock:
                        self._busy = True
                    self._say(audio[1], channel="presence")
                elif isinstance(audio, str):  # a request heard while she spoke
                    with self._lock:
                        self._busy = True
                    self._answer(audio)
                else:
                    self.handle(audio)
            except Exception as exc:
                print(f"[ERIS] Cascade voice error: {type(exc).__name__}: {exc}")
            finally:
                with self._lock:
                    held, self._held = self._held, None
                    if held is not None:  # he spoke while she thought: still busy
                        self._queue.put(held)
                        self._turn_at = time.monotonic()
                    else:
                        self._busy = False
                        self._deaf_until = time.monotonic() + self._echo_tail
                    self._detector.reset()
