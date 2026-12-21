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
import re
import threading
import time
import unicodedata

import numpy as np

from core.cascade_voice import UtteranceDetector, is_phantom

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


def should_answer(text: str, humans: int) -> bool:
    """Named, or alone with her in the call; never Whisper's noise inventions."""
    if not str(text or "").strip() or is_phantom(text):
        return False
    return humans <= 1 or bool(_NAME_RE.search(_plain(text)))


# ── the listener ─────────────────────────────────────────────────────────────

_SPOKEN_PART = 120  # characters per spoken piece; short pieces start sooner


class Listener:
    """Transcribe -> decide -> brain -> speak, one utterance at a time."""

    def __init__(self, transcribe, brain, say, humans, log=print, command=None,
                 note=None, remember=None, music=None, music_do=None, music_state=None):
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
            self.log(f"[Discord] {name} dijo: {text[:120]} "
                     f"(escuchado en {time.monotonic() - started:.1f} s)")
        if not should_answer(text, self.humans()):
            return
        from core.discord_voice import voice_command
        verb = voice_command(text)
        if verb and self.command is not None:
            self.log(f"[Discord] orden por voz: {verb}")
            self.command(verb)
            return
        if self.music is not None and self.music(text):
            self.log(f"[Discord] música por voz: {text[:80]}")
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
            for command in commands if self.music_do is not None else []:
                self.log(f"[Discord] música pedida por el cerebro: {command}")
                self.music_do(command)
            if self.remember is not None:
                try:
                    self.remember(user_id, name, text, str(reply or "").strip())
                except Exception:
                    pass
        reply = str(reply or "").strip()
        self.log(f"[Discord] respondo (pensado en {time.monotonic() - thinking:.1f} s): "
                 f"{reply[:120] or '(nada)'}")
        # sentence by sentence: the first one plays while the next is being made
        from core.cascade_voice import split_for_voice
        for part in split_for_voice(reply, _SPOKEN_PART):
            self.say(part)

    def submit(self, user_id: int, name: str, pcm16: bytes) -> None:
        self._queue.put((user_id, name, pcm16))

    def _run(self):
        while True:
            item = self._queue.get()
            if item is None:
                return
            try:
                self.handle(*item)
            except Exception as e:
                self.log(f"[Discord] listener failed: {e}")

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True, name="eris-discord-ear")
        self._thread.start()

    def stop(self, wait: bool = False) -> None:
        self._queue.put(None)
        if wait and self._thread is not None:
            self._thread.join(timeout=10)


_WHISPER = {"model": None, "lock": threading.Lock()}


def whisper_transcribe(pcm16: bytes) -> str:
    """faster-whisper on CPU, same model setting as the desktop cascade voice."""
    with _WHISPER["lock"]:
        if _WHISPER["model"] is None:
            from faster_whisper import WhisperModel

            from core.telegram_channel import _stt_size
            _WHISPER["model"] = WhisperModel(_stt_size(), device="cpu", compute_type="int8")
        model = _WHISPER["model"]
        audio = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
        segments, _ = model.transcribe(audio, language="es", beam_size=1, vad_filter=True,
                                       hotwords="Eris")
        return " ".join(s.text.strip() for s in segments).strip()
