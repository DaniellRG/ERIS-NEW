"""ERIS listens in Discord calls (odd/tasks/eris-discord.md S4, T3).

Discord calls are end-to-end encrypted (DAVE). discord-ext-voice-recv only
removes the transport encryption, so ``attach_dave`` wraps each reader's
decryptor and also removes the DAVE layer with discord.py's own session
(approach of voice-recv-dave, MIT, rewritten here). Each person's 48 kHz
stereo audio is cut into utterances (``Ear``), transcribed with
faster-whisper and, when the phrase is for her, answered by the brain and
spoken in the call (``Listener``).
"""
from __future__ import annotations

import queue
import random
import re
import threading
import time
import unicodedata
from collections import deque

import numpy as np

from core.cascade_voice import UtteranceDetector, is_phantom, is_stop_phrase

OPUS_SILENCE = b"\xf8\xff\xfe"
PCM_SILENCE_20MS = b"\x00" * 3840  # 20 ms of 48 kHz stereo int16
STATS: dict = {}  # decrypt outcomes, logged now and then to diagnose a call


def _count(key: str) -> None:
    STATS[key] = STATS.get(key, 0) + 1
# Whisper writes her name "Eres", "Eri", "Aeris" in a noisy call; "eres" only counts
# when it is called out (followed by a comma or !), not inside a sentence.
_NAME_RE = re.compile(r"\b(eris|aeris|heris|erys|eri)\b|\beres(?=\s*[,!?])")


# ── DAVE ─────────────────────────────────────────────────────────────────────

def dave_decrypt(vc, packet, data: bytes) -> bytes:
    """Remove the DAVE layer from one Opus frame (after transport decryption)."""
    conn = getattr(vc, "_connection", None)
    session = getattr(conn, "dave_session", None)
    # Only the session and the protocol version decide. davey 0.2.1 keeps
    # ``ready`` False on an active session that decrypts fine (seen live), so
    # it is not a gate: a frame that cannot be decrypted fails below instead.
    if session is None or not getattr(conn, "dave_protocol_version", 0):
        _count("bypass")
        _count("bypass_" + ("nosession" if session is None else "v0"))
        return data
    if data == OPUS_SILENCE:
        return data
    user_id = vc._get_id_from_ssrc(packet.ssrc)
    if user_id is None:
        _count("nouser")
        return OPUS_SILENCE
    try:
        import davey
        media = davey.MediaType.audio
    except Exception:
        media = None
    try:
        out = bytes(session.decrypt(user_id, media, bytes(data)))
        _count("ok")
        return out
    except Exception as e:
        text = str(e)
        if "Passthrough" in text or "Unencrypted" in text:
            _count("passthrough")
            return data
        _count("fail")
        if STATS["fail"] in (1, 50, 500):
            print(f"[Discord] DAVE decrypt failed ({STATS['fail']}x): {type(e).__name__}: {text[:120]}")
        return OPUS_SILENCE


def attach_dave(reader) -> None:
    transport = reader.decryptor.decrypt_rtp

    def decrypt_rtp(packet):
        data = transport(packet)
        if getattr(packet, "padding", False) and data:
            data = data[: len(data) - data[-1]]
        return dave_decrypt(reader.voice_client, packet, data)

    reader.decryptor.decrypt_rtp = decrypt_rtp


def guard_decode(original):
    """An Opus frame that cannot be decoded becomes 20 ms of silence instead
    of ending voice-recv's router thread (which would leave her deaf)."""
    def _decode_packet(self, packet):
        try:
            return original(self, packet)
        except Exception as e:
            from discord.opus import OpusError
            if not isinstance(e, OpusError):
                raise
            _count("opus_error")
            return packet, PCM_SILENCE_20MS
    return _decode_packet


def signal_transition(original):
    """discord.py 2.7.1 executes DAVE key transitions without telling the
    davey session ("in the future, the session should be signaled too"), so
    the session never builds decryptors for the other people in the call
    (NoDecryptorForUser). Prepare and execute the transition on the session
    first, then let discord.py do its own bookkeeping."""
    async def _execute_transition(self, transition_id):
        session = getattr(self, "dave_session", None)
        version = (getattr(self, "dave_pending_transitions", {}) or {}).get(transition_id)
        if session is not None and version is not None:
            try:
                session.prepare_transition(transition_id, version)
                session.execute_transition(transition_id)
                _count("transition")
            except Exception as e:
                _count("transition_fail")
                print(f"[Discord] DAVE transition {transition_id} failed: {type(e).__name__}: {e}")
        return await original(self, transition_id)
    return _execute_transition


_MLS_COMMIT, _MLS_WELCOME = 29, 30


def signal_immediate(original):
    """An MLS commit or welcome with transition id 0 applies at once: discord.py
    processes it but never switches the davey session's keys, so do it here."""
    async def received_binary_message(self, msg: bytes):
        result = await original(self, msg)
        try:
            if len(msg) >= 5 and msg[2] in (_MLS_COMMIT, _MLS_WELCOME):
                import struct
                tid = struct.unpack_from(">H", msg, 3)[0]
                conn = getattr(self, "_connection", None)
                session = getattr(conn, "dave_session", None)
                if tid == 0 and session is not None:
                    session.prepare_transition(0, getattr(conn, "dave_protocol_version", 1) or 1)
                    session.execute_transition(0)
                    _count("transition_now")
        except Exception as e:
            _count("transition_fail")
            print(f"[Discord] DAVE immediate transition failed: {type(e).__name__}: {e}")
        return result
    return received_binary_message


_INSTALLED = False


def install_dave() -> None:
    """Make every voice-recv reader DAVE-aware (call before connecting)."""
    global _INSTALLED
    if _INSTALLED:
        return
    from discord.ext.voice_recv import reader as vr_reader
    original = vr_reader.AudioReader.__init__

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            attach_dave(self)
        except Exception as e:
            print(f"[Discord] DAVE listening unavailable: {e}")

    vr_reader.AudioReader.__init__ = __init__
    from discord.ext.voice_recv import opus as vr_opus
    vr_opus.PacketDecoder._decode_packet = guard_decode(vr_opus.PacketDecoder._decode_packet)
    from discord import gateway, voice_state
    gateway.DiscordVoiceWebSocket.received_binary_message = signal_immediate(
        gateway.DiscordVoiceWebSocket.received_binary_message)
    voice_state.VoiceConnectionState._execute_transition = signal_transition(
        voice_state.VoiceConnectionState._execute_transition)
    _INSTALLED = True


# ── audio ────────────────────────────────────────────────────────────────────

def to_whisper_pcm(pcm48_stereo: bytes) -> bytes:
    """48 kHz stereo int16 -> 16 kHz mono int16."""
    usable = len(pcm48_stereo) - len(pcm48_stereo) % 4
    if usable <= 0:
        return b""
    st = np.frombuffer(pcm48_stereo[:usable], dtype=np.int16).reshape(-1, 2).astype(np.float32)
    mono = st.mean(axis=1)
    n = len(mono) - len(mono) % 3
    return mono[:n].reshape(-1, 3).mean(axis=1).astype(np.int16).tobytes()


class Ear:
    """One utterance detector per person in the call."""

    def __init__(self):
        self._detectors: dict = {}
        self._lock = threading.Lock()

    def feed(self, user_id: int, name: str, pcm48: bytes) -> list:
        pcm = to_whisper_pcm(pcm48)
        with self._lock:
            det = self._detectors.get(user_id)
            if det is None:
                det = self._detectors[user_id] = UtteranceDetector()
            return [(user_id, name, utt) for utt in det.feed(pcm)]


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


_WORDS_RE = re.compile(r"[^\W\d_]+")


def _latin(text: str) -> bool:
    """Only Latin letters: on noise Whisper writes Cyrillic or other scripts."""
    return all(unicodedata.name(ch, "").startswith("LATIN") for ch in text if ch.isalpha())


def should_answer(text: str, humans: int, in_window: bool = False) -> bool:
    """Named, alone with her, or still talking with her (`in_window`); never
    Whisper's noise inventions. Without her name a phrase needs real words:
    two when she is alone with that person, three in a group."""
    if not str(text or "").strip() or is_phantom(text):
        return False
    if _NAME_RE.search(_plain(text)):
        return True
    if not (humans <= 1 or in_window):
        return False
    return _latin(text) and len(_WORDS_RE.findall(text)) >= (2 if humans <= 1 else 3)


TALK_WINDOW = 20.0  # seconds a person keeps talking with her without saying her name
CUT_GRACE = 3.0  # seconds after a cut in which a stop phrase only stops her
# a bare "Eris": a short answer (one said lately is not said again), never a complaint
ACKS = ("¿Sí?", "Decime.", "Acá estoy.", "¿Qué onda?", "Te escucho, decime.", "¿Qué pasó?",
        "Dale, contame.", "¿Sí, qué hay?", "Presente.", "Mande, mande.")
_BARE_RE = re.compile(r"^(?:[\W_]*(?:eris|eres|eri|aeris|heris)[\W_]*)+$")


class BargeIn:
    """Cuts her off when the person she is talking with speaks over her for
    about 0.7 s (35 frames of 20 ms); a pause of 0.3 s starts the count again."""

    FRAMES = 35
    QUIET = 15
    LEVEL = 600  # RMS of 16-bit audio; below it a frame is silence

    def __init__(self):
        self._voiced: dict = {}
        self._quiet: dict = {}
        self._lock = threading.Lock()

    def feed(self, user_id: int, pcm48: bytes, speaking: bool, partner: bool) -> bool:
        with self._lock:
            if not speaking or not partner:
                self._voiced.pop(user_id, None)
                self._quiet.pop(user_id, None)
                return False
            samples = np.frombuffer(pcm48[: len(pcm48) // 2 * 2], dtype=np.int16)
            rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2))) if samples.size else 0.0
            if rms >= self.LEVEL:
                self._voiced[user_id] = self._voiced.get(user_id, 0) + 1
                self._quiet[user_id] = 0
            else:
                self._quiet[user_id] = self._quiet.get(user_id, 0) + 1
                if self._quiet[user_id] >= self.QUIET:
                    self._voiced[user_id] = 0
            if self._voiced.get(user_id, 0) >= self.FRAMES:
                self._voiced[user_id] = 0
                return True
            return False


# ── the listener ─────────────────────────────────────────────────────────────

_SPOKEN_PART = 120  # characters per spoken piece; short pieces start sooner
SPOKEN_MAX = 350  # a spoken reply ends at the sentence end before this
FIRST_PIECE = 70  # the first piece is short so her voice starts sooner
_SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+")


def _first_cut(text: str) -> int:
    """Where the first spoken piece ends: a sentence end, else a comma, else a space."""
    head = text[: FIRST_PIECE + 1]
    for pattern, least in ((r"[.!?…](?=\s)", 12), (r",(?=\s)", 25)):
        ends = [m.end() for m in re.finditer(pattern, head) if m.end() >= least]
        if ends:
            return ends[0] if pattern.startswith("[") else ends[-1]
    cut = head.rfind(" ")
    return cut if cut >= 12 else len(text)


def voice_parts(reply: str) -> list[str]:
    """The reply as spoken pieces: at most about SPOKEN_MAX characters, cut at a
    sentence end, and a short first piece."""
    from core.cascade_voice import split_for_voice
    text = " ".join(str(reply or "").split())
    if not text:
        return []
    kept = ""
    for sentence in _SENTENCE_RE.split(text):
        if kept and len(kept) + 1 + len(sentence) > SPOKEN_MAX:
            break
        kept = f"{kept} {sentence}" if kept else sentence
    if len(kept) > SPOKEN_MAX * 1.5:  # one endless sentence
        cut = kept.rfind(" ", 0, SPOKEN_MAX)
        kept = kept[: cut if cut > 0 else SPOKEN_MAX].rstrip(" ,;:") + "…"
    if len(kept) <= FIRST_PIECE:
        return [kept]
    cut = _first_cut(kept)
    first, rest = kept[:cut].strip(), kept[cut:].strip()
    return [first] + (split_for_voice(rest, _SPOKEN_PART) if rest else [])


_JOIN_GAP = b"\x00\x00" * 4000   # 0.25 s of silence between joined phrases
_JOIN_MAX = 30 * 32000             # Whisper reads up to 30 s at once


def join_by_person(batch: list) -> list:
    """Phrases one person said while she was busy become one, in first-heard order.

    "Eris cambiá la música" ... "otra diferente" used to be answered one by
    one, late (idea: discord-voice-companion drops older queued phrases).
    """
    joined: dict = {}
    for user_id, name, pcm16 in batch:
        if user_id in joined:
            joined[user_id][2] = (joined[user_id][2] + _JOIN_GAP + pcm16)[-_JOIN_MAX:]
        else:
            joined[user_id] = [user_id, name, pcm16]
    return [tuple(v) for v in joined.values()]


# No closing \b: a misheard request comes glued ("colocatiti me pregunto")
_MUSIC_TALK_RE = re.compile(r"\b(music|cancion|tema\b|temazo|playlist|lista|disco\b|album|artista|spotify|"
                            r"youtube|pon|coloc|reproduc|mete(?:le|te)?\b|toca|suena|sonar|"
                            r"escuchar|canta|dj\b|otra\b|cambia)")


class Listener:
    """Transcribe -> decide -> brain -> speak, one utterance at a time."""

    def __init__(self, transcribe, brain, say, humans, log=print, command=None,
                 note=None, remember=None, music=None, music_do=None, music_state=None,
                 speaking=None, interrupt=None, clock=time.monotonic):
        self.speaking = speaking  # () -> True while her voice is playing
        self.interrupt = interrupt  # stops her voice (thread-safe)
        self.clock = clock
        self._window: dict = {}  # user_id -> until when they talk with her without her name
        self._window_lock = threading.Lock()
        self._said: deque = deque(maxlen=2)  # the last phrases she answered
        self._cut_at = None  # when her voice was last cut
        self.command = command  # runs a spoken "join"/"leave"
        self.music = music  # text -> True when it took the phrase as a music request
        self.music_do = music_do  # runs a command her brain asked for with [MUSICA: ...]
        self.music_state = music_state  # () -> what is playing, told to her brain
        self.note = note  # user_id -> what she remembers of them (first time only)
        self.remember = remember  # (user_id, name, said, reply) after she answers
        self.transcribe = transcribe
        self.brain = brain
        self.say = say
        self.humans = humans
        self.log = log
        self._queue: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None

    def handle(self, user_id: int, name: str, pcm16: bytes) -> None:
        started = time.monotonic()
        try:
            text = str(self.transcribe(pcm16) or "").strip()
        except Exception as e:
            self.log(f"[Discord] could not transcribe: {e}")
            return
        if text:
            waiting = self._queue.qsize()
            self.log(f"[Discord] {name} dijo: {text[:120]} "
                     f"({len(pcm16) / 32000:.1f} s de audio, escuchado en "
                     f"{time.monotonic() - started:.1f} s"
                     + (f", {waiting} en espera" if waiting else "") + ")")
        humans = self.humans()
        partner = self.in_window(user_id)
        speaking = bool(self.speaking()) if self.speaking is not None else False
        # a stop phrase longer than the barge-in arrives after her voice was cut
        speaking = speaking or self._recently_cut()
        plain = _plain(text)
        named = bool(_NAME_RE.search(plain))
        if speaking and (named or partner or humans <= 1) and \
                is_stop_phrase(re.sub(r"[^\w\s]", " ", text)):
            self.log(f"[Discord] {name} me pidió que pare")
            self._cut()
            return
        if not should_answer(text, humans, partner):
            return
        if speaking:  # a new phrase for her cuts what she was saying
            self.log(f"[Discord] {name} me interrumpió")
            self._cut()
        from core.discord_voice import voice_command
        verb = voice_command(text)
        if verb and self.command is not None:
            self.log(f"[Discord] orden por voz: {verb}")
            self.command(verb)
            return
        if self.music is not None and self.music(text):
            self.log(f"[Discord] música por voz: {text[:80]}")
            self._open_window(user_id)
            return
        if _BARE_RE.match(plain):
            from core import variety
            ack = variety.pick("discord_ack", ACKS)
            self._open_window(user_id)
            self.say(ack)
            return
        thinking = time.monotonic()
        turn = f"(por voz) {name}: {text}"
        if self.music_state is not None:
            try:
                state = self.music_state() or ""
            except Exception:
                state = ""
            if state:
                turn = f"{state}\n{turn}"
        note = ""
        if self.note is not None:
            try:
                note = self.note(user_id) or ""
            except Exception:
                note = ""
        try:
            reply = self.brain(f"{note}\n\n{turn}" if note else turn)
        except Exception as e:
            self.log(f"[Discord] voice brain failed: {e}")
            reply = "Perdón, se me trabó el cerebro. ¿Me lo repetís?"
        else:
            from core.discord_music import split_music_tags
            commands, reply = split_music_tags(reply)
            if any(c[0] == "play" for c in commands) and not self._music_talk(text):
                self.log(f"[Discord] nadie pidió música: no pongo {commands}")
                commands = [c for c in commands if c[0] != "play"]
                reply = str(reply or "").strip() or "¿Cómo? No te escuché bien."
            for command in commands if self.music_do is not None else []:
                self.log(f"[Discord] música pedida por el cerebro: {command}")
                self.music_do(command)
            if self.remember is not None and str(reply or "").strip():
                try:
                    self.remember(user_id, name, text, str(reply or "").strip())
                except Exception:
                    pass
        self._said.append(text)
        reply = str(reply or "").strip()
        self._open_window(user_id)
        self.log(f"[Discord] respondo (pensado en {time.monotonic() - thinking:.1f} s): "
                 f"{reply[:120] or '(nada)'}")
        # piece by piece: the first one plays while the next is being made
        for part in voice_parts(reply):
            self.say(part)

    def _music_talk(self, text: str) -> bool:
        """Someone spoke of music in this phrase or in the last ones answered: her
        brain once put on a song when asked about something else."""
        return bool(_MUSIC_TALK_RE.search(_plain(" ".join([*self._said, text]))))

    def in_window(self, user_id: int) -> bool:
        with self._window_lock:
            return self._window.get(user_id, 0.0) > self.clock()

    def _open_window(self, user_id: int) -> None:
        with self._window_lock:
            self._window[user_id] = self.clock() + TALK_WINDOW

    def barged(self) -> None:
        """Her voice was just cut by someone talking over her."""
        self._cut_at = self.clock()

    def _recently_cut(self) -> bool:
        at = self._cut_at
        return at is not None and self.clock() - at < CUT_GRACE

    def _cut(self) -> None:
        self._cut_at = self.clock()
        if self.interrupt is not None:
            try:
                self.interrupt()
            except Exception as e:
                self.log(f"[Discord] could not interrupt: {e}")

    def submit(self, user_id: int, name: str, pcm16: bytes) -> None:
        self._queue.put((user_id, name, pcm16))

    def _run(self):
        while True:
            item = self._queue.get()
            if item is None:
                return
            batch, stop = [item], False
            while True:  # what piled up while she was busy
                try:
                    more = self._queue.get_nowait()
                except queue.Empty:
                    break
                if more is None:
                    stop = True
                    break
                batch.append(more)
            for user_id, name, pcm16 in join_by_person(batch):
                try:
                    self.handle(user_id, name, pcm16)
                except Exception as e:
                    self.log(f"[Discord] listener failed: {e}")
            if stop:
                return

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True, name="eris-discord-ear")
        self._thread.start()

    def stop(self, wait: bool = False) -> None:
        self._queue.put(None)
        if wait and self._thread is not None:
            self._thread.join(timeout=10)


_WHISPER = {"model": None, "lock": threading.Lock()}


def whisper_transcribe(pcm16: bytes, language: str | None = "es") -> str:
    """Spanish goes through ``core/speech_text.py``, like the desktop voice.
    `language=None` lets Whisper detect it (songs and videos in other languages)."""
    if language == "es":
        from core import speech_text
        return speech_text.transcribe(pcm16)
    return whisper_model_transcribe(pcm16, language)


def whisper_model_transcribe(pcm16: bytes, language: str | None = "es") -> str:
    """faster-whisper on CPU (``cascade_stt_model``, default ``base``), loaded once.
    hotwords: without it Whisper writes "Eres"/"Aeris" for her name."""
    with _WHISPER["lock"]:
        if _WHISPER["model"] is None:
            from faster_whisper import WhisperModel

            from core.telegram_channel import _stt_size
            _WHISPER["model"] = WhisperModel(_stt_size(), device="cpu", compute_type="int8")
        model = _WHISPER["model"]
        audio = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
        segments, _ = model.transcribe(audio, language=language, beam_size=1, vad_filter=True,
                                       condition_on_previous_text=False, hotwords="Eris")
        return " ".join(s.text.strip() for s in segments
                        if getattr(s, "no_speech_prob", 0.0) < 0.6).strip()
