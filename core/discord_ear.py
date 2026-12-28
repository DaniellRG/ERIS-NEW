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

import difflib
import logging
import queue
import re
import struct
import threading
import time
import unicodedata
from collections import deque

import numpy as np

from core import call_orders
from core.cascade_voice import UtteranceDetector, is_phantom, is_stop_phrase

OPUS_SILENCE = b"\xf8\xff\xfe"
PCM_SILENCE_20MS = b"\x00" * 3840  # 20 ms of 48 kHz stereo int16
STATS: dict = {}  # decrypt outcomes, logged now and then to diagnose a call


def _count(key: str) -> None:
    STATS[key] = STATS.get(key, 0) + 1
# Whisper writes her name "Eres", "Eri", "Aeris" in a noisy call; "eres" only counts
# when it is called out (followed by a comma or !), not inside a sentence.
_NAME_RE = re.compile(r"\b(eris|aeris|heris|erys|eri)\b|\beres(?=\s*[,!?])|^\W*(ery|erick?|eriz|ris)\b")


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


def _is_feedback(data: bytes) -> bool:
    """RTCP the library does not know (RFC 5761: second byte 192-223; it only knows 200-204). Discord sends
    205 and 206, reports on the quality of the connection: no sound, and opened as audio they always fail."""
    return len(data) > 1 and 192 <= data[1] <= 223 and not 200 <= data[1] <= 204


def _shape(packet) -> str:
    """What kind of packet it is, never what is in it."""
    kind = getattr(packet, "payload", 0) | (128 if getattr(packet, "marker", False) else 0)
    return (f"tipo {kind}, {len(getattr(packet, 'data', b''))} bytes, fuentes {getattr(packet, 'cc', 0)}, "
            f"extendido {bool(getattr(packet, 'extended', False))}, relleno {bool(getattr(packet, 'padding', False))}")


def attach_dave(reader) -> None:
    transport = reader.decryptor.decrypt_rtp
    receive = getattr(reader, "callback", None)

    def decrypt_rtp(packet):
        sources = getattr(packet, "csrcs", ())
        if sources and str(getattr(reader.decryptor, "mode", "rtpsize")).endswith("rtpsize"):
            # They are part of the signed header; the library leaves them out and the packet never opens.
            packet.header += struct.pack(f">{len(sources)}I", *sources)
        try:
            data = transport(packet)
        except Exception:
            _count("transport_fail")
            if STATS["transport_fail"] in (1, 100, 1000):
                known = reader.voice_client._get_id_from_ssrc(packet.ssrc) is not None
                print(f"[Discord] no pude abrir {STATS['transport_fail']} paquete(s) de audio; el último: "
                      f"{_shape(packet)}, {'de alguien de la llamada' if known else 'de nadie conocido'}")
            raise
        if getattr(packet, "padding", False) and data:
            data = data[: len(data) - data[-1]]
        return dave_decrypt(reader.voice_client, packet, data)

    def callback(packet_data):
        if _is_feedback(packet_data):
            _count("feedback")
            return None
        return receive(packet_data)

    reader.decryptor.decrypt_rtp = decrypt_rtp
    if receive is not None:
        reader.callback = callback


def _not_each_packet(record) -> bool:
    """The library writes one line per packet it cannot open; decrypt_rtp counts them and says it once."""
    return "CryptoError decoding packet data" not in str(record.msg)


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
    logging.getLogger(vr_reader.__name__).addFilter(_not_each_packet)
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


# what the ear writes for a breath or a bump: "It's the", "Yeah.", "Okay, so"
_ENGLISH_NOISE = set("it s the and i a to you so of is that this okay ok yeah oh uh um but in we he she was".split())


def _is_noise(text: str) -> bool:
    words = _WORDS_RE.findall(_plain(text))
    return len(words) <= 3 and all(w in _ENGLISH_NOISE for w in words)


def should_answer(text: str, humans: int, in_window: bool = False) -> bool:
    """Named, alone with her, or still talking with her (`in_window`); never
    Whisper's noise inventions. Without her name a phrase needs real words:
    two when she is alone with that person, three in a group."""
    if not str(text or "").strip() or is_phantom(text) or _is_noise(text):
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
# "Eris, ¿me escuchas?": answered at once, without her brain
HEAR_ACKS = ("Sí, te escucho clarito.", "Te oigo bien, decime.", "Fuerte y claro.", "Sí, acá estoy, te oigo.",
             "Te escucho perfecto, contame.", "Sí, sí, te oigo bien.")
_HEAR_ME_RE = re.compile(r"^[\W_]*(?:(?:eris|eres|eri|aeris|heris|feris|hola|alo|hey|oye|ey|si|no|ya|ahora)[\W_]+)*"
                         r"(?:(?:ya\s+)?(?:me|nos)\s+(?:escuchas|escuchais|oyes|ois|oiste|copias|estas\s+(?:escuchando|oyendo))"
                         r"|estas\s+(?:ahi|aqui|aca))(?:\s+bien)?(?:[\W_]+(?:eris|ahora|o\s+no))*[\W_]*$")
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
SPOKEN_OVER_MUSIC = 160  # shorter while a song plays: they are listening to it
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


def voice_parts(reply: str, most: int = SPOKEN_MAX) -> list[str]:
    """The reply as spoken pieces: at most about SPOKEN_MAX characters, cut at a
    sentence end, and a short first piece."""
    from core.cascade_voice import split_for_voice
    text = " ".join(str(reply or "").split())
    if not text:
        return []
    kept = ""
    for sentence in _SENTENCE_RE.split(text):
        if kept and len(kept) + 1 + len(sentence) > most:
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


MUSIC_TALK_S = 90.0  # a song may be named this long after someone spoke of music
HOLD_S = 12.0  # "Eris, coloca." ... "<song>": how long the rest is waited for
REFINE_S = 10.0  # "<song>" ... "de <artist>"
EXPECT_S = 12.0  # an answer to her question, said without her name over the music
_ONE_WORD_NOISE = {"yeah", "okay", "gracias", "eso", "bueno", "claro", "nada"}
# unnamed, "mete" or "toca" can be about anything
_CLEAR_PLAY_RE = re.compile(r"\b(pon\w*|coloc\w+|reproduc\w+|play|agreg\w+)\b")
_ASKS_ACTION_RE = re.compile(r"\b(pon\w*|coloc\w+|reproduc\w+|agreg\w+|quit\w+|sac[aáo]\w*|borr\w+|cancel\w+|"
                             r"para\w*|deten\w*|cort[ae]\w*|elimin\w+|repit\w+|cambi\w+|siguiente|deja\w*|"
                             r"volumen|sub[ei]\w*|baj[ae]\w*|cola|musica|cancion|limpi\w+|vaci\w+)\b")
_CLAIMS_RE = re.compile(
    r"\b(?:ya|ahi|ahora)\s+(?:mismo\s+)?(?:(?:te|se|les)\s+)?(?:la|lo|las|los)?\s*(?:pongo|puse|coloco|coloque|"
    r"agregue|agrego|anote|anoto|quite|quito|pare|paro|corte|corto|borre|borro|cancele|saque|saco|cambie|"
    r"acomode|busco|limpie|va|deje|sumo|sume)\b|\b(?:te|se)\s+(?:la|lo)\s+(?:pongo|agrego|anoto|coloco|busco|sumo)\b|"
    r"\banotad[oa]\b|\b(?:quedo|queda)\s+(?:todo\s+)?(?:en silencio|vacia|limpia|borrada)\b|"
    r"\bla (?:quito|saco|paro|corto|borro)\b|\bcola (?:vacia|borrada|limpia)\b")
_NOTHING_DONE = ("[AVISO DEL SISTEMA, no lo leas en voz alta] En esa respuesta dijiste que hacías algo con la "
                 "música, pero no escribiste ninguna etiqueta, así que NO pasó nada. Si te pidieron algo con la "
                 "música, respondé otra vez en una frase corta CON la etiqueta que lo hace; si no, respondé sin "
                 "decir que hiciste algo.")
_NOT_DONE = "No te entendí bien y no hice nada. Decímelo de nuevo, cortico."
_WHICH_ONE = "Esa no la agarré. Decime el nombre y el artista."
_HER_CHOICE_RE = re.compile(r"\b(otra|otro|cualquier\w*|algun\w*|algo|una de|lo que|la que|quieras|sorprend\w+|parecid\w+)\b")
_NOT_A_TITLE = set("eris se llama llaman que la el los las lo de del es una un banda cancion musica tema con esa ese "
                   "eso si no pon ponme coloca colocame reproduce quiero dije digo te estoy diciendo por favor grupo "
                   "artista cantante me y a en".split())


def _alike(a: str, b: str) -> bool:
    """Two words that sound alike ("bat"/"bad", "omen"/"omens")."""
    least = 0.6 if max(len(a), len(b)) <= 3 else 0.7
    return min(len(a), len(b)) >= 3 and difflib.SequenceMatcher(None, a, b).ratio() >= least


def as_said(song: str, text: str) -> str:
    """The song her brain wrote, or the artist plus the title he really said when she
    put a title she knows in the place of one she does not."""
    artist, dash, title = song.partition(" - ")
    plain = _plain(text)
    if not dash or _HER_CHOICE_RE.search(plain):
        return song
    names, titles = (_WORDS_RE.findall(_plain(part)) for part in (artist, title))
    said = [w for w in _WORDS_RE.findall(plain) if w not in _NOT_A_TITLE]
    rest = [w for w in said if not any(_alike(w, n) for n in names)]
    if len(rest) == len(said) or len([w for w in rest if len(w) >= 3]) < 2 or \
            any(_alike(w, t) for w in rest for t in titles):
        return song  # the artist was not named, only the artist was, or the title is the one he said
    return f"{artist} {' '.join(rest)}"


class Listener:
    """Transcribe -> decide -> do it or ask the brain -> speak, one utterance at a time."""

    def __init__(self, transcribe, brain, say, humans, log=print, command=None,
                 note=None, remember=None, music=None, music_do=None, music_state=None,
                 speaking=None, interrupt=None, clock=time.monotonic, journal=None,
                 roster=None, others=None):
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
        self.journal = journal  # everything said in the call (call_mind.Journal)
        self.roster = roster  # user_id -> who is in the call and who is speaking
        self.others = others  # user_id -> the names of the other people in the call
        self.quiet = False  # "cállate": only her name or an order gets a word out of her
        self._expected: dict = {}  # user_id -> until when an answer to her is awaited
        self._held: dict = {}  # user_id -> until when the song of "coloca..." is awaited
        self._last_play: dict = {}  # user_id -> (song asked for, when)
        self._music_at = None  # when someone last spoke of music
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
        state = self._state()
        playing = bool(state) and "(en pausa)" not in state
        if text and self.journal is not None:
            self.journal.add(user_id, name, text, music=playing)
        humans = self.humans()
        partner = self.in_window(user_id)
        speaking = bool(self.speaking()) if self.speaking is not None else False
        # a stop phrase longer than the barge-in arrives after her voice was cut
        speaking = speaking or self._recently_cut()
        named = self._named(user_id, _plain(text))
        if speaking and (named or partner or humans <= 1) and \
                is_stop_phrase(re.sub(r"[^\w\s]", " ", text)):
            self.log(f"[Discord] {name} me pidió que pare")
            if ("hush", None) in call_orders.controls(text):
                self.quiet = True
            self._cut()
            return
        if self._finish_title(user_id, text):
            return
        if held := self._take_held(user_id, text):
            text, partner = held, True
        orders = call_orders.understand(text)
        if not self._for_her(user_id, text, humans, named, partner, orders, playing):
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
        if ("hush", None) in orders:
            self.quiet = True
            self.log(f"[Discord] {name} me pidió silencio")
            self._cut()
            if all(o[0] == "hush" for o in orders):
                return
        elif ("unhush", None) in orders:
            self.quiet = False
        if self.music is not None and self.music(text):
            self.log(f"[Discord] música por voz: {text[:80]} -> {orders or ''}")
            self._said.append(text)
            self._music_at = self.clock()
            for order in orders:
                if order[0].startswith("play"):
                    self._last_play[user_id] = (order[1], self.clock())
                elif order[0] in ("wrong", "next"):  # she asks which one it was
                    self._held[user_id] = self.clock() + HOLD_S
            self._open_window(user_id)
            return
        if self.music is not None and call_orders.unfinished(text):
            self._held[user_id] = self.clock() + HOLD_S
            self._open_window(user_id)
            self.say("¿Cuál?")
            return
        can_hear = bool(_HEAR_ME_RE.match(_plain(text)))
        if can_hear or _BARE_RE.match(_plain(text)):
            from core import variety
            ack = variety.pick(*(("discord_hear", HEAR_ACKS) if can_hear else ("discord_ack", ACKS)))
            self._open_window(user_id)
            self._expected[user_id] = self.clock() + EXPECT_S
            self.say(ack)
            return
        self._think(user_id, name, text, state, playing, named or humans <= 1)

    def _think(self, user_id: int, name: str, text: str, state: str, playing: bool,
               called: bool = True) -> None:
        """Her brain reads the phrase, with who is there and what was just said."""
        thinking = time.monotonic()
        turn = f"(por voz) {name}: {text}"
        if self.journal is not None:
            self.journal.told()
        for extra in (state, self.journal.recent() if self.journal is not None else "",
                      self._ask(self.roster, user_id), self._ask(self.note, user_id)):
            if extra:
                turn = f"{extra}\n{turn}"
        commands: list = []
        try:
            commands, reply = self._answer(turn, text)
        except Exception as e:
            self.log(f"[Discord] voice brain failed: {e}")
            reply = "Perdón, se me trabó el cerebro. ¿Me lo repetís?"
        else:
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
        if commands or _MUSIC_TALK_RE.search(_plain(text)):
            self._music_at = self.clock()
        self._open_window(user_id)
        if called and reply.endswith("?"):  # once: her questions never chain over a song
            self._expected[user_id] = self.clock() + EXPECT_S
        self.log(f"[Discord] respondo (pensado en {time.monotonic() - thinking:.1f} s): "
                 f"{reply[:120] or '(nada)'}")
        if commands and self.quiet:
            return  # the player says what it did; nothing else over the song
        # piece by piece: the first one plays while the next is being made
        for part in voice_parts(reply, SPOKEN_OVER_MUSIC if playing or commands else SPOKEN_MAX):
            self.say(part)

    def _answer(self, turn: str, text: str) -> tuple[list, str]:
        """Her reply and the music orders in it. A reply that says something was
        done without its order is asked again: "¡Listo, ya quedó en silencio!"
        was once said while the song went on."""
        from core.discord_music import PLAYS, split_music_tags
        commands, reply = split_music_tags(self.brain(turn))
        if not commands and self.music_do is not None and _ASKS_ACTION_RE.search(_plain(text)) \
                and _CLAIMS_RE.search(_plain(reply)):
            self.log(f"[Discord] dije que lo hice y no era cierto: {reply[:80]}")
            commands, reply = split_music_tags(self.brain(_NOTHING_DONE))
            if not commands and _CLAIMS_RE.search(_plain(reply)):
                reply = _NOT_DONE
        plays = [c for c in commands if c[0] in PLAYS]
        if plays and not self._music_talk(text) and not self._names_it(plays, text):
            self.log(f"[Discord] nadie pidió música: no pongo {commands}")
            commands = [c for c in commands if c[0] not in PLAYS]
            reply = str(reply or "").strip() or _WHICH_ONE
        commands = [(c[0], as_said(c[1], text)) if c[0] in PLAYS and isinstance(c[1], str) else c for c in commands]
        return commands, reply

    @staticmethod
    def _ask(source, user_id) -> str:
        if source is None:
            return ""
        try:
            return source(user_id) or ""
        except Exception:
            return ""

    def _state(self) -> str:
        try:
            return str(self.music_state() or "") if self.music_state is not None else ""
        except Exception:
            return ""

    def _other_names(self, user_id) -> set:
        """The first letters of the other people's names, to know whom he talks to."""
        try:
            names = self.others(user_id) if self.others is not None else []
        except Exception:
            names = []
        words = [w for n in names for w in _WORDS_RE.findall(_plain(n))]
        return {w[:5] for w in words if len(w) >= 4}

    def _named(self, user_id, plain: str) -> bool:
        m = _NAME_RE.search(plain)
        # a friend called Eric is not her
        return bool(m) and not (m.group(2) and m.group(2)[:5] in self._other_names(user_id))

    def _finish_title(self, user_id, text: str) -> bool:
        """"de Anuel AA" right after "pon Neblina": the same request, complete."""
        song, at = self._last_play.get(user_id, ("", 0.0))
        if not song or "|" in song or self.music_do is None or self.clock() - at > REFINE_S:
            return False
        rest = call_orders.rest_of_title(text)
        if not rest or call_orders.understand(text):
            return False
        self._last_play[user_id] = (f"{song} {rest}", self.clock())
        self.log(f"[Discord] completo el pedido: {song} {rest}")
        self.music_do(("refine", (song, f"{song} {rest}")))
        self._open_window(user_id)
        return True

    def _take_held(self, user_id, text: str) -> str:
        """The song of a "coloca..." said before, as one request; "" when it is not."""
        until = self._held.get(user_id, 0.0)
        if until <= self.clock() or not text or is_phantom(text) or not _latin(text):
            return ""
        words = _WORDS_RE.findall(_plain(text))
        if not words or call_orders.understand(text) or call_orders.unfinished(text) or \
                _BARE_RE.match(_plain(text)):
            return ""  # an order of its own, or still only "Eris"
        if len(words) == 1 and (len(words[0]) < 4 or words[0] in _ONE_WORD_NOISE):
            return ""
        self._held.pop(user_id, None)
        whole = f"pon {text}"
        return whole if call_orders.request(whole) else ""

    def _for_her(self, user_id, text: str, humans: int, named: bool, partner: bool,
                 orders: list, playing: bool) -> bool:
        plain = _plain(text)
        if orders and not named and humans > 1:
            asks_song = any(o[0].startswith("play") for o in orders)
            if asks_song and not _CLEAR_PLAY_RE.search(plain):
                return False
            # "quita la canción" while one plays can only be for her
            return partner or (playing and not asks_song and call_orders.speaks_of_music(text))
        if orders:
            return True
        if call_orders.unfinished(text):  # "Eris." ... "Coloca."
            return named or partner or humans <= 1
        if not should_answer(text, humans, partner):
            return False
        if named or humans <= 1:
            return True
        # still talking with her, without her name
        if any(w[:5] in self._other_names(user_id) for w in _WORDS_RE.findall(plain)):
            return False
        if not (playing or self.quiet):
            return True
        # over a song it is nearly always singing: only an answer to her or a request
        expected = self._expected.pop(user_id, 0.0) > self.clock()
        return expected or (len(plain.split()) <= 12 and bool(_CLEAR_PLAY_RE.search(plain)))

    def _music_talk(self, text: str) -> bool:
        """Someone spoke of music in this phrase or in the last ones answered: her
        brain once put on a song when asked about something else."""
        return bool(_MUSIC_TALK_RE.search(_plain(" ".join([*self._said, text]))))

    def _names_it(self, plays: list, text: str) -> bool:
        """He named it a while after the request: "se llama Bad Omens, la banda"."""
        if self._music_at is None or self.clock() - self._music_at > MUSIC_TALK_S:
            return False
        said = [w for w in _WORDS_RE.findall(_plain(text)) if len(w) >= 4]
        return any(_alike(w, t) for c in plays for t in _WORDS_RE.findall(_plain(str(c[1])))
                   if len(t) >= 4 for w in said)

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


def whisper_transcribe(pcm16: bytes, language: str | None = "es", rescue: bool = True) -> str:
    """Spanish goes through ``core/speech_text.py``, like the desktop voice.
    `language=None` lets Whisper detect it (songs and videos in other languages)."""
    if language == "es":
        from core import speech_text
        return speech_text.transcribe(pcm16) if rescue else speech_text.transcribe(pcm16, rescue=False)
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
