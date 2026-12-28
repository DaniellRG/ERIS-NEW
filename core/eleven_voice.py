"""Her voice from the owner's ElevenLabs account.

    tts_backend            "elevenlabs" to speak with it
    elevenlabs_api_key     the owner's key (Settings writes it; it never leaves this PC but to ElevenLabs)
    elevenlabs_voice_id    which voice of the account
    elevenlabs_model       eleven_v4_turbo (default), eleven_v4 or eleven_flash_v2_5

``stream_pcm`` gives 24 kHz mono int16 sound or raises ``Unavailable`` before the first
sound, so the caller can say the text with another voice (core/voice_clone_client.py does).
A cause that lasts (no credits, a wrong key, a deleted voice...) rests the service, also
over a restart, and is told to the owner once; a new key, voice or model is tried at once.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlencode

import requests

STATE = Path(__file__).resolve().parent.parent / "memory" / "eleven_voice.json"
HOST = "https://api.elevenlabs.io"
SOCKET = "wss://api.elevenlabs.io"
FORMAT = "pcm_24000"
LANGUAGE = "es"

# Expressive and fast, but it only talks through the dialogue websocket; the most
# expressive, at twice the price; the plain one, which says what the others refuse.
TURBO, BEST, LIGHT = "eleven_v4_turbo", "eleven_v4", "eleven_flash_v2_5"
CREDITS_PER_LETTER = {TURBO: 0.5, BEST: 1.0, LIGHT: 0.5}
DEFAULT_MODEL = TURBO

TIMEOUT = (5, 20)        # to connect, and without a byte
CHUNK = 4800             # 0.1 s of sound
RETRY_S = 0.6            # a busy service is asked once more after this
PAUSE_S = 20             # one failure of the network: not asked again on every sentence
LONG_PAUSE_S = 300       # two in a row: the voice of this PC takes over meanwhile
MODEL_REST_S = 600       # a model that refused
LONG_REST_S = 12 * 3600  # a cause that lasts is tried again after this, or when the credits renew

_KEY = re.compile(r"[\x21-\x7e]{8,200}")
_VOICE = re.compile(r"[A-Za-z0-9]{8,64}")
_MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
           "octubre", "noviembre", "diciembre")

_CODES = {
    "invalid_api_key": "key", "missing_api_key": "key", "invalid_authorization_header": "key",
    "missing_permissions": "permission", "insufficient_permissions": "permission",
    "quota_exceeded": "credits", "insufficient_credits": "credits",
    "voice_not_found": "voice", "invalid_voice_id": "voice",
    "voice_access_denied": "plan", "subscription_required": "plan", "feature_not_available": "plan",
    "detected_unusual_activity": "blocked",
    "model_not_found": "model", "model_access_denied": "model", "unsupported_model": "model",
    "model_not_supported": "model", "invalid_output_format": "model",
    "concurrent_limit_exceeded": "busy", "too_many_concurrent_requests": "busy",
    "rate_limit_exceeded": "busy", "system_busy": "busy",
}
_STATUS = {401: "key", 402: "credits", 403: "permission", 404: "voice", 408: "busy", 429: "busy"}
_LASTING = ("key", "permission", "credits", "voice", "plan", "blocked", "model")

_WORDS = {
    "key": "ElevenLabs no reconoce la clave guardada. Pegá una nueva en Configuración, Voz y audio.",
    "permission": "La clave de ElevenLabs no tiene permiso para hablar. En su página, editá la clave y "
                  "dale acceso a «Texto a voz».",
    "credits": "Se terminaron los créditos de ElevenLabs.",
    "voice": "ElevenLabs no encuentra la voz elegida. Elegila de nuevo en Configuración, Voz y audio.",
    "plan": "Tu plan de ElevenLabs no deja usar esa voz desde un programa. Con las que creaste vos sí se puede.",
    "blocked": "ElevenLabs bloqueó el uso gratis desde esta conexión, algo que pasa con una VPN o con más de "
               "una cuenta. Probá sin VPN o con un plan pago.",
    "model": "ElevenLabs no deja usar sus modelos de voz con esta clave o este plan.",
    "network": "No pude llegar a ElevenLabs. Puede ser internet.",
    "busy": "ElevenLabs está con mucho trabajo ahora. Probá de nuevo en un rato.",
    "sound": "ElevenLabs no devolvió ningún sonido.",
    "setup": "Falta la clave o la voz de ElevenLabs. Se ponen en Configuración, Voz y audio.",
    "voices_hidden": "La clave de ElevenLabs no deja ver tus voces. En su página, editá la clave y dale "
                     "permiso de lectura a «Voces».",
    "credits_hidden": "La clave de ElevenLabs no deja ver los créditos. En su página, editá la clave y dale "
                      "permiso de lectura a «Usuario».",
}

_lock = threading.Lock()
_net = {"until": 0.0, "lost": 0}      # failures of the network in a row, and how long it is left alone
_model_rest: dict[str, float] = {}
_notifier: Callable[[str], None] | None = None

_now = time.time
_clock = time.monotonic
_sleep = time.sleep
_http = requests.request


class Unavailable(RuntimeError):
    """ElevenLabs cannot say it; ``why`` is a key of ``_WORDS``. It never holds the key or a raw answer."""

    def __init__(self, why: str, detail: str = "") -> None:
        super().__init__(f"{why} ({detail})" if detail else why)
        self.why = why


class Account(NamedTuple):
    key: str
    voice: str
    model: str

    @property
    def mark(self) -> str:
        """Tells one account, voice and model from another without holding them."""
        return hashlib.sha256("\n".join(self).encode("utf-8")).hexdigest()[:16]


class Voice(NamedTuple):
    id: str
    name: str
    own: bool


class Credits(NamedTuple):
    used: int
    total: int
    renews: float

    @property
    def left(self) -> int:
        return max(0, self.total - self.used)


# ── settings and state ───────────────────────────────────────────────────────

def _config() -> dict:
    try:
        from core.audio_config import get_config
        return get_config() or {}
    except Exception:
        return {}


def account_of(cfg: dict) -> Account:
    model = str(cfg.get("elevenlabs_model") or "")
    return Account(str(cfg.get("elevenlabs_api_key") or "").strip(),
                   str(cfg.get("elevenlabs_voice_id") or "").strip(),
                   model if model in CREDITS_PER_LETTER else DEFAULT_MODEL)


def saved() -> Account:
    return account_of(_config())


def chosen() -> bool:
    """The owner chose this voice and it has a key and a voice."""
    cfg = _config()
    account = account_of(cfg)
    return cfg.get("tts_backend") == "elevenlabs" and bool(account.key and account.voice)


def usable() -> bool:
    """She speaks with it now, so the voice of this PC is not needed."""
    return chosen() and not resting() and not (_net["lost"] > 1 and _clock() < _net["until"])


def _load() -> dict:
    from core import safe_json
    try:
        return safe_json.load(STATE)
    except OSError:
        return {}


def _save(state: dict) -> None:
    from core import safe_json
    try:
        safe_json.save(STATE, state)
    except OSError as e:
        print(f"[ERIS] ElevenLabs voice: its rest was not saved ({type(e).__name__})")


def resting(account: Account | None = None) -> str:
    """Why this account cannot speak for now, or an empty text."""
    account = account or saved()
    state = _load()
    until = state.get("until")
    if state.get("mark") == account.mark and isinstance(until, (int, float)) and _now() < until:
        return str(state.get("why") or "")
    return ""


# ── what she tells the owner ─────────────────────────────────────────────────

def set_notifier(fn: Callable[[str], None] | None) -> None:
    global _notifier
    _notifier = fn


def _tell(text: str) -> None:
    print(f"[ERIS] [VOZ] {text}")
    if _notifier:
        _notifier(text)


def _aside(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, daemon=True, name="eris-eleven-notice").start()


def _day(moment: float) -> str:
    d = datetime.fromtimestamp(moment)
    return f"{d.day} de {_MONTHS[d.month - 1]}"


def words(why: str, renews: float = 0) -> str:
    """The cause in plain words, with what to do about it."""
    text = _WORDS.get(why, _WORDS["network"])
    if why == "credits" and renews > _now():
        text += f" Vuelven el {_day(renews)}."
    return text


def credits_words(credits: Credits) -> str:
    left, total = (f"{n:,}".replace(",", ".") for n in (credits.left, credits.total))
    text = f"Quedan {left} de {total} créditos de ElevenLabs."
    return text + (f" Se renuevan el {_day(credits.renews)}." if credits.renews > 0 else "")


def credits_for(text: str, model: str) -> int:
    return math.ceil(len(text) * CREDITS_PER_LETTER[model])


def letters_for(credits: Credits, model: str) -> int:
    """How many letters she can still say this month."""
    return int(credits.left / CREDITS_PER_LETTER[model])


def _failed(account: Account, failure: Unavailable) -> None:
    print(f"[ERIS] ElevenLabs voice: {failure}")
    if failure.why in ("network", "busy"):
        _net["lost"] += 1
        _net["until"] = _clock() + (PAUSE_S if _net["lost"] == 1 else LONG_PAUSE_S)
    elif failure.why in _LASTING:
        with _lock:
            before = _load()
            told = before.get("mark") == account.mark and before.get("why") == failure.why
            _save({"mark": account.mark, "why": failure.why, "until": _now() + LONG_REST_S})
        if not told:
            _aside(lambda: _explain(account, failure.why))


def _explain(account: Account, why: str) -> None:
    renews = 0.0
    if why == "credits":
        try:
            renews = credits(account.key).renews
        except Unavailable:
            pass  # a key without permission to see them
        with _lock:
            state = _load()
            if state.get("mark") == account.mark and _now() < renews < state.get("until", 0):
                _save({**state, "until": renews + 60})
    _tell(words(why, renews) + " Mientras tanto hablo con mi otra voz.")


def _worked(account: Account) -> None:
    _net.update(until=0.0, lost=0)
    with _lock:
        if _load().get("mark") == account.mark:
            _save({})


# ── asking ───────────────────────────────────────────────────────────────────

def _cause(status, *codes) -> Unavailable:
    for code in codes:
        if code in _CODES:
            return Unavailable(_CODES[code], f"{status} {code}")
    if isinstance(status, int) and status >= 500:
        return Unavailable("busy", str(status))
    return Unavailable("network" if isinstance(status, int) and 300 <= status < 400
                       else _STATUS.get(status, "sound"), str(status))


def _refusal(status: int, body) -> Unavailable:
    detail = body.get("detail") if isinstance(body, dict) else None
    detail = detail if isinstance(detail, dict) else {}
    return _cause(status, detail.get("status"), detail.get("code"))  # `status` is the older, more precise one


def _ask(method: str, path: str, key: str, **kw):
    """One request to ElevenLabs and nowhere else: a redirect would carry the key with it."""
    if not _KEY.fullmatch(key):
        raise Unavailable("key", "it does not look like one")
    try:
        answer = _http(method, HOST + path, headers={"xi-api-key": key}, timeout=TIMEOUT,
                       allow_redirects=False, **kw)
        if answer.status_code == 200:
            return answer
        with answer:
            try:
                body = answer.json()
            except ValueError:
                body = None
    except (requests.RequestException, OSError) as e:
        raise Unavailable("network", type(e).__name__) from None
    raise _refusal(answer.status_code, body)


def _ask_json(path: str, key: str, hidden: str, **params) -> dict:
    """What the account answers; ``hidden`` is the cause when the key may not see it."""
    try:
        with _ask("GET", path, key, params=params) as answer:
            data = answer.json()
    except Unavailable as e:
        raise Unavailable(hidden if e.why == "permission" else e.why, str(e)) from None
    except (requests.RequestException, OSError, ValueError) as e:
        raise Unavailable("network", type(e).__name__) from None
    return data if isinstance(data, dict) else {}


def _plain(text: str, account: Account) -> Iterator[bytes]:
    with _ask("POST", f"/v1/text-to-speech/{account.voice}/stream", account.key,
              params={"output_format": FORMAT}, stream=True,
              json={"text": text, "model_id": account.model, "language_code": LANGUAGE}) as answer:
        try:
            yield from answer.iter_content(CHUNK)
        except (requests.RequestException, OSError) as e:
            raise Unavailable("network", type(e).__name__) from None


def _dialogue(text: str, account: Account) -> Iterator[bytes]:
    """The model that only talks through the text-to-dialogue websocket."""
    from websockets.exceptions import (
        ConnectionClosed,
        InvalidHandshake,
        InvalidStatus,
        WebSocketException,
    )
    from websockets.sync.client import connect
    if not _KEY.fullmatch(account.key):
        raise Unavailable("key", "it does not look like one")
    address = f"{SOCKET}/v1/text-to-dialogue/stream-input?" + urlencode(
        {"model_id": account.model, "output_format": FORMAT, "language_code": LANGUAGE})
    heard = False
    try:
        with connect(address, additional_headers={"xi-api-key": account.key}, open_timeout=TIMEOUT[0],
                     close_timeout=1, max_size=2 ** 24) as ws:
            try:
                for message in ({"voices": [account.voice]},
                                {"inputs": [{"text": text, "voice_id": account.voice, "new_turn": False}]},
                                {"close_socket": True}):
                    ws.send(json.dumps(message))
            except ConnectionClosed:
                pass  # refused at once: the reason is there to be read
            while True:
                answer = json.loads(ws.recv(timeout=TIMEOUT[1]))
                if answer.get("error"):
                    known = _cause(answer.get("code"), answer["error"])
                    raise known if known.why != "sound" else Unavailable("model", "refused by the socket")
                if answer.get("audio"):
                    heard = True
                    yield base64.b64decode(answer["audio"])
                if answer.get("is_final"):
                    return
    except InvalidStatus as e:
        status = e.response.status_code
        raise _cause(status) if status in _STATUS or status >= 500 else Unavailable("model", str(status)) from None
    except InvalidHandshake as e:  # something on the way lets no websocket through: the plain one says it
        raise Unavailable("model", type(e).__name__) from None
    except ConnectionClosed as e:
        if heard and e.rcvd is not None and e.rcvd.code in (1000, 1001, 1005):
            return
        raise Unavailable("network", "closed") from None
    except (WebSocketException, OSError, ValueError, AttributeError) as e:
        raise Unavailable("network", type(e).__name__) from None


def _speak(text: str, account: Account) -> Iterator[bytes]:
    """The sound of the text. A busy service is asked once more, and the plain model says,
    with the same voice, what the chosen one refuses."""
    if not account.key or not account.voice:
        raise Unavailable("setup")
    if not _VOICE.fullmatch(account.voice):
        raise Unavailable("voice", "it does not look like one")
    model = LIGHT if _clock() < _model_rest.get(account.model, 0.0) else account.model
    busy = False
    while True:
        heard = False
        try:
            for chunk in (_dialogue if model == TURBO else _plain)(text, account._replace(model=model)):
                heard = heard or bool(chunk)
                yield chunk
            if heard:
                return
            raise Unavailable("sound", "empty")
        except Unavailable as e:
            if heard:
                raise
            if e.why == "busy" and not busy:
                busy = True
                _sleep(RETRY_S)
            elif e.why in ("model", "sound") and model != LIGHT:
                if e.why == "model":
                    print(f"[ERIS] ElevenLabs voice: {model} refused ({e}); {LIGHT} for a while")
                    _model_rest[model] = _clock() + MODEL_REST_S
                model = LIGHT
            else:
                raise


def _whole(chunks: Iterator[bytes]) -> Iterator[bytes]:
    """The same sound, never cut in the middle of a sample."""
    carry = b""
    for chunk in chunks:
        chunk = carry + chunk
        cut = len(chunk) - len(chunk) % 2
        carry = chunk[cut:]
        if cut:
            yield chunk[:cut]


# ── what the rest of ERIS uses ───────────────────────────────────────────────

def stream_pcm(text: str, account: Account | None = None) -> Iterator[bytes]:
    """Say the text: chunks of 24 kHz mono int16 sound. ``Unavailable`` comes before the first
    one, or in the middle when the connection breaks."""
    account = account or saved()
    text = " ".join(str(text or "").split())
    if not any(c.isalnum() for c in text):
        return iter(())
    why = resting(account) or ("network" if _clock() < _net["until"] else "")
    if why:
        raise Unavailable(why, "resting")
    chunks = _whole(_speak(text, account))
    try:
        first = next(chunks, b"")
        if not first:
            raise Unavailable("sound", "empty")
    except Unavailable as e:
        _failed(account, e)
        raise
    _worked(account)

    def sound() -> Iterator[bytes]:
        yield first
        try:
            yield from chunks
        except Unavailable as e:
            _failed(account, e)
            raise

    return sound()


def sample(text: str, account: Account) -> bytes:
    """A phrase said with an account on trial (the Settings button). It is asked even when the
    service rests, a failure rests nothing, and a success ends the rest of that account."""
    pcm = b"".join(_whole(_speak(text, account)))
    if not pcm:
        raise Unavailable("sound", "empty")
    _worked(account)
    return pcm


def voices(key: str) -> list[Voice]:
    """The voices of the account, the owner's first."""
    found, page = [], None
    for _ in range(5):
        params = {"page_size": 100, **({"next_page_token": page} if page else {})}
        data = _ask_json("/v2/voices", key, "voices_hidden", **params)
        for v in data.get("voices") or []:
            if isinstance(v, dict) and v.get("voice_id"):
                own = v.get("is_owner")
                own = v.get("category") in ("generated", "cloned") if own is None else bool(own)
                found.append(Voice(str(v["voice_id"]), str(v.get("name") or "").strip(), own))
        page = data.get("next_page_token")
        if not data.get("has_more") or not page:
            break
    return sorted(found, key=lambda v: not v.own)


def named(found: list[Voice], name: str) -> Voice | None:
    return next((v for v in found if v.name.casefold() == name.strip().casefold()), None)


def credits(key: str) -> Credits:
    data = _ask_json("/v1/user/subscription", key, "credits_hidden")
    try:
        return Credits(int(data["character_count"]), int(data["character_limit"]),
                       float(data.get("next_character_count_reset_unix") or 0))
    except (KeyError, TypeError, ValueError):
        raise Unavailable("network", "unknown answer") from None
