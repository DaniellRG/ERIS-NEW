"""telegram_channel — the owner talks with ERIS from the phone through a Telegram bot.

Only the paired owner reaches ERIS: an update counts only when both its sender
(``from.id``) and its chat (``chat.id``) match the owner saved by pairing, in a
private chat. Anything else is dropped before the brain or any tool sees it.

Pairing (scripts/telegram_pair.py): the owner types the BotFather token hidden,
it is checked with getMe and saved to config/api_keys.json; ERIS prints a
one-time code and whoever sends ``/start <code>`` to the bot first becomes the
owner (saved in data/telegram_state.json).

Messages go to the same brain as the desktop chat (GeminiTextChat with a
ToolDispatcher), one at a time on a worker thread that keeps the conversation.
The dispatcher's host has ``gate_global = False``: a tool that needs permission
asks the owner on Telegram and never takes over the desktop's dialog.

The bot token travels inside every API URL, so it is scrubbed from every error
this module returns or prints.
"""
from __future__ import annotations

import asyncio
import base64
import json
import queue
import re
import os
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

_BASE = Path(__file__).resolve().parent.parent
_KEYS_PATH = _BASE / "config" / "api_keys.json"
_STATE_PATH = _BASE / "data" / "telegram_state.json"
_STATE_LOCK = threading.Lock()
_API = "https://api.telegram.org"
_LIMIT = 4000
_POLL_TIMEOUT = 25
_TOKEN_RE = re.compile(r"\d{5,}:[A-Za-z0-9_-]{20,}")

_ADDITION = (
    "[CANAL TELEGRAM] Estás hablando con tu dueño desde su celular por Telegram. "
    "Respondé corto y natural, como en un chat; nada de tablas ni markdown pesado. "
    "Sos la misma de siempre: humor, sarcasmo y burla sana con él, sin repetir "
    "aperturas, chistes ni muletillas de mensajes anteriores. "
    "Si una acción necesita su permiso, se lo vas a pedir con botones en el mismo chat. "
    "Cuando te pida un audio o tu voz, NO uses ninguna herramienta: tu respuesta "
    "se le envía sola como nota de voz con tu voz (solo el audio, sin texto). Nunca digas que enviaste algo que no "
    "enviaste; si algo falla, decilo. "
    "Cuando te mande una foto ya la miraste: te llega lo que se ve en ella; respondé sobre "
    "eso (traducir, leer, anotar lo que te pida) sin sacar capturas de pantalla de la PC."
)

_VOICE_WORDS = r"(audio|audios|nota de voz|mensaje de voz|voz)"
_VOICE_ASK = (
    re.compile(r"\b(mand|envi|respond|contest|habl|grab|dec|dim|quier|hac|haz)\w*\b.{0,40}?\b"
               + _VOICE_WORDS + r"\b"),
    re.compile(r"\b(por|con|en)\s+(un\s+|una\s+|tu\s+)?" + _VOICE_WORDS + r"\b"),
)


def wants_voice(text: str) -> bool:
    """True when a text message asks ERIS to answer with her voice."""
    import unicodedata
    plain = unicodedata.normalize("NFKD", str(text or "").lower())
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch))
    return any(rx.search(plain) for rx in _VOICE_ASK)


class TelegramError(Exception):
    """A failed Bot API call; ``code`` is Telegram's error code (None for a network error)."""

    def __init__(self, message: str = "", code: int | None = None):
        super().__init__(message)
        self.code = code

    @property
    def transient(self) -> bool:
        """Worth sending again: no answer, rate limit or a Telegram server error."""
        return self.code is None or self.code == 429 or self.code >= 500


def redact(text, token: str = "") -> str:
    """``text`` without the bot token (by value and by shape)."""
    out = str(text)
    if token:
        out = out.replace(token, "<token>")
    return _TOKEN_RE.sub("<token>", out)


class BotAPI:
    """Minimal Bot API client. ``call`` returns the ``result`` or raises a
    TelegramError whose message never contains the token."""

    def __init__(self, token: str, session=None):
        self.token = token
        self._session = session

    def _http(self):
        if self._session is None:
            import requests
            self._session = requests.Session()
        return self._session

    def call(self, method: str, files: dict | None = None, http_timeout: int = 40, **params):
        url = f"{_API}/bot{self.token}/{method}"
        try:
            if files:
                resp = self._http().post(url, data=params, files=files, timeout=http_timeout)
            else:
                resp = self._http().post(url, json=params, timeout=http_timeout)
            data = resp.json()
        except Exception as e:
            raise TelegramError(redact(f"{method}: {e}", self.token)) from None
        if not data.get("ok"):
            raise TelegramError(redact(f"{method}: {data.get('error_code')} {data.get('description')}",
                                       self.token), code=data.get("error_code"))
        return data.get("result")

    def download(self, file_id: str, timeout: int = 60) -> bytes:
        info = self.call("getFile", file_id=file_id)
        url = f"{_API}/file/bot{self.token}/{info['file_path']}"
        try:
            resp = self._http().get(url, timeout=timeout)
            resp.raise_for_status()
            return resp.content
        except Exception as e:
            raise TelegramError(redact(f"download: {e}", self.token)) from None


# ── state and keys ───────────────────────────────────────────────────────────

def load_state() -> dict:
    try:
        data = json.loads(_STATE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(**fields) -> dict:
    with _STATE_LOCK:
        data = load_state()
        data.update(fields)
        _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(_STATE_PATH)
        return data


def get_token() -> str:
    try:
        return str(json.loads(_KEYS_PATH.read_text(encoding="utf-8")).get("telegram_bot_token") or "")
    except Exception:
        return ""


def save_token(token: str) -> None:
    """Store the token in config/api_keys.json, keeping every other key
    (UTF-8 without BOM, atomic replace)."""
    try:
        data = json.loads(_KEYS_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("api_keys.json is not an object")
    except FileNotFoundError:
        data = {}
    data["telegram_bot_token"] = token
    tmp = _KEYS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_KEYS_PATH)


def owner() -> tuple[int, int] | None:
    st = load_state()
    try:
        return int(st["owner_user_id"]), int(st["owner_chat_id"])
    except Exception:
        return None


def is_owner(message: dict, who: tuple[int, int] | None = None) -> bool:
    """True only for a private-chat message from the paired owner."""
    who = who if who is not None else owner()
    if not who or not isinstance(message, dict):
        return False
    sender = (message.get("from") or {}).get("id")
    chat = message.get("chat") or {}
    return (chat.get("type") == "private" and sender == who[0] and chat.get("id") == who[1])


def _image_of(message: dict) -> tuple[str, str] | None:
    """(file_id, mime) of the image in a message: the largest photo size, or an image file."""
    sizes = message.get("photo") or []
    if sizes and sizes[-1].get("file_id"):
        return sizes[-1]["file_id"], "image/jpeg"
    doc = message.get("document") or {}
    mime = str(doc.get("mime_type") or "")
    if (doc.get("file_id") and mime.startswith("image/")
            and int(doc.get("file_size") or 0) <= _IMAGE_MAX_BYTES):
        return doc["file_id"], mime
    return None


def split_text(text: str, limit: int = _LIMIT) -> list[str]:
    """Telegram allows 4096 characters per message: split on paragraphs,
    lines or spaces, never losing text."""
    text = str(text or "").strip() or "Listo."
    parts = []
    while len(text) > limit:
        cut = max(text.rfind("\n\n", 0, limit), text.rfind("\n", 0, limit), text.rfind(" ", 0, limit))
        if cut <= 0:
            cut = limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    parts.append(text)
    return parts


# ── pairing ──────────────────────────────────────────────────────────────────

def new_code() -> str:
    return f"{secrets.randbelow(10**8):08d}"


def pair(api: BotAPI, code: str, deadline_s: float = 300, clock=time.monotonic) -> dict | None:
    """Wait for ``/start <code>`` in a private chat; its sender becomes the owner."""
    end = clock() + deadline_s
    offset = None
    while clock() < end:
        params = {"timeout": 20, "allowed_updates": ["message"]}
        if offset is not None:
            params["offset"] = offset
        for upd in api.call("getUpdates", http_timeout=35, **params) or []:
            offset = upd["update_id"] + 1
            msg = upd.get("message") or {}
            chat = msg.get("chat") or {}
            if chat.get("type") == "private" and str(msg.get("text") or "").strip() == f"/start {code}":
                sender = (msg.get("from") or {}).get("id")
                st = save_state(owner_user_id=sender, owner_chat_id=chat["id"], offset=offset,
                                owner_name=(msg.get("from") or {}).get("first_name", ""))
                api.call("sendMessage", chat_id=chat["id"],
                         text="Listo, ya te reconozco. Desde ahora te contesto solo a vos.")
                return st
    return None


# ── voice notes ──────────────────────────────────────────────────────────────

_VOICE_CHARS = 1200   # longer replies go as text only; the voice fades on long audio
_VOICE_BLOCK = 300    # the cloned voice speaks one block per request


def _stt_size() -> str:
    try:
        return str(json.loads(_KEYS_PATH.read_text(encoding="utf-8")).get("cascade_stt_model") or "base")
    except Exception:
        return "base"


class Transcriber:
    """A voice note's words (``core/speech_text.py``, the same ear as the PC voice)."""

    def __call__(self, path: str) -> str:
        import numpy as np
        from faster_whisper import decode_audio

        from core import speech_text
        audio = decode_audio(path, sampling_rate=speech_text.RATE)
        return speech_text.transcribe((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def pcm_to_ogg(pcm: bytes, rate: int = 24000) -> bytes:
    """Mono int16 PCM to an OGG/Opus voice note (fixed argv, no shell)."""
    argv = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(rate),
            "-ac", "1", "-i", "pipe:0", "-c:a", "libopus", "-b:a", "32k", "-f", "ogg", "pipe:1"]
    r = subprocess.run(argv, input=pcm, capture_output=True, timeout=120)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError(f"ffmpeg: {r.stderr.decode('utf-8', 'replace')[:200]}")
    return r.stdout


def speak_ogg(text: str) -> bytes:
    """ERIS's configured voice (cloned voice or Edge) as a voice note."""
    from core import tts_engine
    from core.cascade_voice import split_for_voice
    pcm = b"".join(asyncio.run(tts_engine.synthesize(block))
                   for block in split_for_voice(text[:_VOICE_CHARS], _VOICE_BLOCK))
    if not pcm:
        raise RuntimeError("la voz no generó audio")
    return pcm_to_ogg(pcm)


# ── the host the dispatcher talks to ─────────────────────────────────────────

class RemoteHost:
    """What ToolDispatcher needs from ERIS, for a remote chat. ``gate_global``
    keeps it from binding the desktop permission dialog."""

    gate_global = False
    is_sleeping = False
    muted = True
    visual_mode = False

    def __init__(self, ask=None, session: str = "telegram"):
        self.ui = self
        self._session_id = session
        self._ask = ask

    def set_state(self, state):
        pass

    def write_log(self, msg):
        pass

    def speak(self, text, **kwargs):
        pass

    def speak_error(self, text):
        pass

    def ask(self, question, options=None, timeout=120) -> bool:
        if self._ask is None:
            return False  # nobody to ask: fail closed
        try:
            return bool(self._ask(question))
        except Exception:
            return False


class Brain:
    """ERIS's text chat for one remote conversation, on its own event loop."""

    def __init__(self, ask=None):
        self._ask = ask
        self._chat = None
        self._loop = None

    def _ensure(self):
        if self._chat is None:
            from core.gemini_text_chat import GeminiTextChat
            from core.tool_dispatcher import ToolDispatcher
            self._loop = asyncio.new_event_loop()
            self._chat = GeminiTextChat(tool_dispatcher=ToolDispatcher(RemoteHost(self._ask)),
                                        recall_memories=True, learning_channel="telegram")
            try:
                self._chat.refresh_system_prompt(extra=_ADDITION)
            except Exception:
                pass

    def __call__(self, text: str) -> str:
        self._ensure()
        from core.gemini_text_chat import in_plain_words
        return in_plain_words(self._loop.run_until_complete(self._chat.chat(text)))


# ── photos ───────────────────────────────────────────────────────────────────

_IMAGE_MAX_BYTES = 10 * 1024 * 1024  # an image sent as a file; photos are always smaller
_SEE_PROMPT = (
    "El dueño de ERIS le mandó esta imagen por Telegram. Describí en español lo que se ve, "
    "con detalle, y copiá textualmente todo el texto que aparezca (carteles, menús, "
    "pantallas, documentos), en su idioma original. No inventes lo que no se ve.")


def see_image(image: bytes, mime: str, question: str = "", intro: str | None = None) -> str:
    """What the Gemini vision chain sees in an image; RuntimeError when no model can look.
    ``intro`` replaces the Telegram request (Discord passes its own)."""
    from actions import video_analyzer
    said = "Lo que escribieron" if intro else "El dueño escribió"
    prompt = (intro or _SEE_PROMPT) + (
        f"\n{said} junto a la imagen: {question}" if question else "")
    parts = [{"text": prompt},
             {"inline_data": {"mime_type": mime, "data": base64.b64encode(image).decode()}}]
    answer, why = video_analyzer._gemini_vision(parts)
    if not answer:
        raise RuntimeError(why or "la visión no respondió")
    return answer


def photo_turn(seen: str, caption: str) -> str:
    """The text the brain gets for a photo: what was seen plus what the owner wrote."""
    asked = caption or "(no escribió nada; contale qué ves y si hay algo útil)"
    return (f"[El dueño te mandó una foto por Telegram. Lo que se ve en ella:\n{seen}]\n\n"
            f"Lo que escribió con la foto: {asked}")


_SEND_RETRY_WAITS = (2, 5)  # seconds before the second and third try of a reply


# ── the channel ──────────────────────────────────────────────────────────────

class TelegramChannel:
    def __init__(self, api: BotAPI, brain=None, who: tuple[int, int] | None = None, log=print,
                 transcriber=None, speaker=None, see=None):
        self.api = api
        self.see = see if see is not None else see_image
        self.transcriber = transcriber if transcriber is not None else Transcriber()
        self.speaker = speaker if speaker is not None else speak_ogg
        self.who = who if who is not None else owner()
        self.brain = brain if brain is not None else Brain(ask=self.ask_owner)
        self.log = log
        self.approval_timeout = 120  # seconds; no answer means no
        self._pending: dict[str, dict] = {}
        self._pending_lock = threading.Lock()
        self._inbox: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self._sleep = time.sleep
        self._threads: list[threading.Thread] = []

    # Updates ------------------------------------------------------------------
    def handle_update(self, update: dict) -> str:
        """Route one update; returns what happened (for logs and tests)."""
        if "callback_query" in update:
            return self._handle_callback(update["callback_query"])
        msg = update.get("message")
        if not msg:
            return "skipped"
        if not is_owner(msg, self.who):
            sender = (msg.get("from") or {}).get("id")
            self.log(f"[Telegram] ignored a message from {sender} (not the owner)")
            return "ignored"
        text = str(msg.get("text") or "").strip()
        if text:
            if text.split()[0].lower() in ("/start", "/help"):
                self.send("Estoy acá. Escribime lo que necesites y lo hago desde tu PC.")
                return "command"
            self._inbox.put(("text", text))
            return "queued"
        voice = msg.get("voice") or msg.get("audio")
        if voice and voice.get("file_id"):
            self._inbox.put(("voice", voice["file_id"]))
            return "queued"
        image = _image_of(msg)
        if image:
            self._inbox.put(("photo", (image[0], str(msg.get("caption") or "").strip(), image[1])))
            return "queued"
        self.send("Por ahora entiendo texto, audios y fotos.")
        return "unsupported"

    def _handle_callback(self, cq: dict) -> str:
        """A Yes/No button press. Only the owner's press, in the owner's chat,
        on a question still waiting, counts; each button works once."""
        sender = (cq.get("from") or {}).get("id")
        chat = ((cq.get("message") or {}).get("chat") or {})
        if not self.who or sender != self.who[0] or chat.get("id") != self.who[1]:
            self.log(f"[Telegram] ignored a button press from {sender} (not the owner)")
            return "ignored"
        verb, _, token = str(cq.get("data") or "").partition(":")
        slot = None
        if verb in ("ok", "no"):
            with self._pending_lock:
                slot = self._pending.pop(token, None)
        if slot is None:
            self._answer_callback(cq, "Esa pregunta ya no está esperando.")
            return "stale"
        slot["answer"] = verb == "ok"
        slot["event"].set()
        self._answer_callback(cq, "Hecho" if verb == "ok" else "Cancelado")
        return "approved" if verb == "ok" else "denied"

    def _answer_callback(self, cq: dict, text: str) -> None:
        try:
            self.api.call("answerCallbackQuery", callback_query_id=cq.get("id"), text=text)
        except TelegramError:
            pass

    # Work ---------------------------------------------------------------------
    def process(self, kind: str, payload) -> None:
        self._action("typing")
        if kind == "voice":
            try:
                text = self._transcribe(payload)
            except Exception as e:
                self.send(f"No pude escuchar el audio: {redact(e, self.api.token)}")
                return
            if not text:
                self.send("No llegué a entender el audio, ¿me lo repetís?")
                return
        elif kind == "photo":
            file_id, caption, mime = payload
            try:
                seen = self.see(self.api.download(file_id), mime, caption)
            except Exception as e:
                self.send(f"No pude ver la foto: {redact(e, self.api.token)}")
                return
            text = caption
            payload = photo_turn(seen, caption)
        else:
            text = payload
        try:
            reply = self.brain(payload if kind == "photo" else text)
        except Exception as e:
            reply = f"Tuve un problema al responder: {redact(e, self.api.token)}"
        # Voice in, or a text asking for an audio: the voice note is the whole
        # answer. If it cannot be made, the answer arrives in writing instead.
        if kind == "voice" or wants_voice(text):
            if self._send_voice(reply):
                return
            if kind != "voice":
                self.send("Perdón, no pude grabar el audio; te lo dejo escrito.")
        self.send(reply)

    def _action(self, action: str) -> None:
        try:
            self.api.call("sendChatAction", chat_id=self.who[1], action=action)
        except TelegramError:
            pass

    def _transcribe(self, file_id: str) -> str:
        audio = self.api.download(file_id)
        fd, path = tempfile.mkstemp(prefix="eris_tg_", suffix=".ogg")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(audio)
            return str(self.transcriber(path) or "").strip()
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def _send_voice(self, reply: str) -> bool:
        self._action("record_voice")
        try:
            ogg = self.speaker(reply)
            self.api.call("sendVoice", files={"voice": ("eris.ogg", ogg, "audio/ogg")},
                          chat_id=self.who[1])
            return True
        except Exception as e:
            self.log(f"[Telegram] voice reply failed: {redact(e, self.api.token)}")
            return False

    def send(self, text: str) -> None:
        """Send a reply; a Telegram hiccup (network, 429, 5xx) is retried twice."""
        for part in split_text(text):
            for attempt, wait in enumerate(_SEND_RETRY_WAITS + (None,)):
                try:
                    self.api.call("sendMessage", chat_id=self.who[1], text=part)
                    break
                except TelegramError as e:
                    self.log(f"[Telegram] {e}")
                    if wait is None or not e.transient:
                        break
                    self._sleep(wait)

    def ask_owner(self, question: str) -> bool:
        """Ask the owner with Yes/No buttons and wait; no answer in time = no."""
        token = secrets.token_hex(8)
        slot = {"event": threading.Event(), "answer": False}
        with self._pending_lock:
            self._pending[token] = slot
        try:
            sent = self.api.call(
                "sendMessage", chat_id=self.who[1],
                text=f"Necesito tu permiso:\n\n{question}",
                reply_markup={"inline_keyboard": [[
                    {"text": "Sí, dale", "callback_data": f"ok:{token}"},
                    {"text": "No", "callback_data": f"no:{token}"}]]})
        except TelegramError as e:
            with self._pending_lock:
                self._pending.pop(token, None)
            self.log(f"[Telegram] could not ask: {e}")
            return False
        answered = slot["event"].wait(self.approval_timeout)
        with self._pending_lock:
            self._pending.pop(token, None)
        allowed = bool(slot["answer"]) if answered else False
        verdict = "Permitido." if allowed else ("Denegado." if answered else "Sin respuesta: no lo hice.")
        try:
            self.api.call("editMessageText", chat_id=self.who[1],
                          message_id=(sent or {}).get("message_id"),
                          text=f"{question}\n\n{verdict}")
        except TelegramError:
            pass
        return allowed

    # Loops ----------------------------------------------------------------------
    def poll_once(self, offset: int | None) -> int | None:
        params = {"timeout": _POLL_TIMEOUT, "allowed_updates": ["message", "callback_query"]}
        if offset is not None:
            params["offset"] = offset
        for upd in self.api.call("getUpdates", http_timeout=_POLL_TIMEOUT + 15, **params) or []:
            offset = upd["update_id"] + 1
            try:
                self.handle_update(upd)
            except Exception as e:
                self.log(f"[Telegram] update failed: {redact(e, self.api.token)}")
        if offset is not None:
            save_state(offset=offset)
        return offset

    def _poll_loop(self):
        offset = load_state().get("offset")
        delay = 2
        while not self._stop.is_set():
            try:
                offset = self.poll_once(offset)
                delay = 2
            except TelegramError as e:
                if " 409 " in f" {e} ":
                    self.log("[Telegram] another program is reading this bot (409); stopping.")
                    self._stop.set()
                    return
                self.log(f"[Telegram] {e}")
                self._stop.wait(delay)
                delay = min(delay * 2, 60)
            except Exception as e:
                self.log(f"[Telegram] poll failed: {redact(e, self.api.token)}")
                self._stop.wait(delay)
                delay = min(delay * 2, 60)

    def _work_loop(self):
        while not self._stop.is_set():
            try:
                kind, payload = self._inbox.get(timeout=1)
            except queue.Empty:
                continue
            self.process(kind, payload)

    def start(self):
        for target, name in ((self._poll_loop, "telegram-poll"), (self._work_loop, "telegram-work")):
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self):
        self._stop.set()

    def running(self) -> bool:
        return any(t.is_alive() for t in self._threads) and not self._stop.is_set()


# ── module-level control (used by the telegram_bot tool and main.py) ─────────

_CHANNEL: TelegramChannel | None = None
_CHANNEL_LOCK = threading.Lock()


def start() -> str:
    global _CHANNEL
    with _CHANNEL_LOCK:
        if _CHANNEL is not None and _CHANNEL.running():
            return "El canal de Telegram ya está activo."
        token = get_token()
        if not token:
            return "Falta el token del bot. Corré: python scripts/telegram_pair.py"
        if owner() is None:
            return "Falta vincular al dueño. Corré: python scripts/telegram_pair.py"
        _CHANNEL = TelegramChannel(BotAPI(token))
        _CHANNEL.start()
        return "Canal de Telegram activo: te contesto solo a vos."


def stop() -> str:
    with _CHANNEL_LOCK:
        if _CHANNEL is None or not _CHANNEL.running():
            return "El canal de Telegram no está activo."
        _CHANNEL.stop()
        return "Canal de Telegram detenido."


def running() -> bool:
    return _CHANNEL is not None and _CHANNEL.running()


def send_file(path) -> str:
    """Send the owner one file of this PC, as it is."""
    from pathlib import Path
    who, token = owner(), get_token()
    if not who or not token:
        return "Telegram no está vinculado todavía (python scripts/telegram_pair.py)."
    api = _CHANNEL.api if _CHANNEL is not None else BotAPI(token)
    name = Path(path).name
    try:
        with open(path, "rb") as file:
            api.call("sendDocument", files={"document": (name, file)}, http_timeout=180, chat_id=who[1])
        return f"Mandé {name} a tu Telegram."
    except OSError as e:
        return f"No pude leer {name}: {type(e).__name__}"
    except TelegramError as e:
        return f"No pude mandar {name}: {e}"


def notify(text: str) -> str:
    """Send the owner a message (ERIS informing on her own)."""
    who, token = owner(), get_token()
    if not who or not token:
        return "Telegram no está vinculado todavía (python scripts/telegram_pair.py)."
    api = _CHANNEL.api if _CHANNEL is not None else BotAPI(token)
    try:
        for part in split_text(text):
            api.call("sendMessage", chat_id=who[1], text=part)
        return "Mensaje enviado a tu Telegram."
    except TelegramError as e:
        return f"No pude enviar el mensaje: {e}"
