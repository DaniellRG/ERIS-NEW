"""What the owner says, written down: one speech-to-text for the PC voice, Discord
calls and Telegram voice notes.

NVIDIA's Parakeet TDT 0.6b v3 (25 languages, CC-BY-4.0) through sherpa-onnx, int8
on CPU. On Spanish phrases with room noise it got about 7% of the words wrong where
Whisper ``base`` got 44%, and took 0.2 s instead of 0.5-0.9 s (odd/tasks/eris-hearing.md).

* The model (670 MB) is downloaded once, in the background, to ``data/models/parakeet``;
  Whisper answers meanwhile, and whenever Parakeet cannot.
* ``HINTS`` are words she hears often. Without them "Eris" was written "Elis" or "Edis".
* Parakeet picks the language by itself: a noisy short phrase may come out in English
  or Cyrillic, and then Whisper hears it again in Spanish.

``stt_engine: "whisper"`` turns Parakeet off; ``cascade_stt_model`` is Whisper's size.
"""
from __future__ import annotations

import json
import re
import threading
import unicodedata
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parent.parent
MODEL_DIR = BASE / "data" / "models" / "parakeet"
REPO_ID = "csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
FILES = ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt", "bpe.vocab")
RATE = 16000
PIECE_S = 30            # memory grows with the length: longer audio goes in pieces
THREADS = 4
HINT_SCORE = 4.0

HINTS = ("Eris", "Eris, coloca", "Eris, pon", "Eris, quita", "Eris, pausa", "Pausa",
         "Reproduciendo", "Canción", "Discord")  # no artists: "Bad Bunny" was heard where nobody said it

_STATE = {"model": None, "fetching": False, "failed": False}
_LOAD_LOCK = threading.Lock()
_USE_LOCK = threading.Lock()


def _config() -> dict:
    try:
        return json.loads((BASE / "config" / "api_keys.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


# ── the model ────────────────────────────────────────────────────────────────

def _present() -> bool:
    return all((MODEL_DIR / name).exists() for name in FILES)


def _fetch() -> None:
    try:
        from huggingface_hub import hf_hub_download
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        for name in FILES:
            hf_hub_download(REPO_ID, name, local_dir=str(MODEL_DIR))
        print("[ERIS] Oído nuevo: modelo descargado")
        recognizer()
    except Exception as e:
        _STATE["failed"] = True  # tried again at the next start
        print(f"[ERIS] Oído nuevo: no pude bajar el modelo ({type(e).__name__}); sigo con Whisper")
    finally:
        _STATE["fetching"] = False


def _fetch_in_background() -> None:
    _STATE["fetching"] = True
    print("[ERIS] Oído nuevo: bajando el modelo (670 MB); mientras tanto uso Whisper")
    threading.Thread(target=_fetch, daemon=True, name="eris-ear-model").start()


def _load():
    import sherpa_onnx
    hints = MODEL_DIR / "hints.txt"
    hints.write_text("\n".join(HINTS) + "\n", encoding="utf-8")
    part = {name.split(".")[0]: str(MODEL_DIR / name) for name in FILES}
    return sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=part["encoder"], decoder=part["decoder"], joiner=part["joiner"],
        tokens=part["tokens"], num_threads=THREADS, model_type="nemo_transducer",
        decoding_method="modified_beam_search", hotwords_file=str(hints),
        hotwords_score=HINT_SCORE, modeling_unit="bpe", bpe_vocab=part["bpe"])


def recognizer():
    """The loaded model, or None while it is missing, failed or turned off."""
    if _STATE["model"] is not None:
        return _STATE["model"]
    if _STATE["failed"] or str(_config().get("stt_engine", "parakeet")).lower() == "whisper":
        return None
    with _LOAD_LOCK:
        if _STATE["model"] is None and not _STATE["failed"]:
            if not _present():
                if not _STATE["fetching"]:
                    _fetch_in_background()
                return None
            try:
                _STATE["model"] = _load()
                print("[ERIS] Oído nuevo (Parakeet): activo")
            except Exception as e:
                _STATE["failed"] = True
                print(f"[ERIS] Oído nuevo: no cargó ({type(e).__name__}: {e}); sigo con Whisper")
    return _STATE["model"]


def _recognizer():
    return recognizer()


def warm_up() -> None:
    """Load at start, so the first phrase does not wait."""
    if _recognizer() is None:
        _whisper(b"\x00\x00" * RATE)


def _whisper(pcm16: bytes) -> str:
    from core.discord_ear import whisper_model_transcribe
    return whisper_model_transcribe(pcm16, "es")


# ── the text ─────────────────────────────────────────────────────────────────

def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


_ENGLISH = frozenset("it's that's how's what's i'm you're don't the it is what how have has you are "
                     "this that and do did your with for was were they".split())
# written the same in Spanish, or in half the song titles: no proof by themselves
_SPANISH = frozenset("el la los las un una de del que y a en es no si por para con me te se lo mi tu "
                     "pon pone coloca quita pausa eris como cual hola dale ya esta este eso".split())


def looks_foreign(text: str) -> bool:
    """Not Spanish: another alphabet, or English words and not one Spanish one."""
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return False
    if sum(ch.isascii() or "LATIN" in unicodedata.name(ch, "") for ch in letters) * 2 < len(letters):
        return True
    words = re.findall(r"[a-z']+", _plain(text).replace("’", "'"))
    return any(w in _ENGLISH for w in words) and not any(w in _SPANISH for w in words)


# "eres", "aires" are ordinary words: her name only when called out ("Eres, ...")
_NAME = re.compile(r"^(\W*(?:(?:oye|ey|hey|che|hola|dale|bueno|ok)\W+)?)"
                   r"(?:(?:elis|ellis|edis|eriz|erys|erris|iris|heris|aeris|aris|enis|evis|eri)\b"
                   r"|(?:eres|aires|aries|eles)(?=\s*[,!?]))", re.I)


def fix_name(text: str) -> str:
    """Her name misheard where he calls her: the start of the phrase."""
    return _NAME.sub(lambda m: m.group(1) + "Eris", text, count=1)


# In the middle of a phrase only what is no word of every day: "quieres" and "interesante" hold "eres".
_HER = re.compile(r"\b(?:eris|heris|aeris|eiris|airis|erys|eriz|erris|iris)\b")
_ARE_YOU_THERE = re.compile(r"\W*(?:(?:hola|oye|ey|hey|che|eh)\W+)*(?:estas ahi|me (?:escuchas|oyes)|despierta(?:te)?)\W*")


def calls_her(text: str) -> bool:
    """Her name, or a phrase that only asks whether she is there."""
    plain = _plain(fix_name(text))
    return bool(_HER.search(plain) or _ARE_YOU_THERE.fullmatch(plain))


def _pieces(audio: np.ndarray):
    """At most ``PIECE_S`` each, cut at the quietest 0.1 s of the last 8 s."""
    limit, step = PIECE_S * RATE, RATE // 10
    while len(audio) > limit:
        start = limit - 8 * RATE
        tail = audio[start:limit]
        loud = np.abs(tail[:len(tail) // step * step]).reshape(-1, step).mean(axis=1)
        cut = start + int(loud.argmin()) * step + step // 2
        yield audio[:cut]
        audio = audio[cut:]
    if len(audio):
        yield audio


def transcribe(pcm16: bytes, rescue: bool = True) -> str:
    """Spanish speech (16 kHz mono int16) to text. ``rescue``: a phrase written in
    another language goes through Whisper too (2 to 13 s here); a call with music
    says no, there it is almost always someone singing."""
    model = _recognizer()
    if model is None:
        return fix_name(_whisper(pcm16))
    audio = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
    said = []
    try:
        with _USE_LOCK:
            for piece in _pieces(audio):
                stream = model.create_stream()
                stream.accept_waveform(RATE, piece)
                model.decode_stream(stream)
                said.append(stream.result.text.strip())
    except Exception as e:
        print(f"[ERIS] Oído nuevo: falló ({type(e).__name__}); uso Whisper")
        return fix_name(_whisper(pcm16))
    text = " ".join(part for part in said if part)
    if rescue and looks_foreign(text):
        text = _whisper(pcm16)
    return fix_name(text)
