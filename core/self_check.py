"""'Eris, probá tu configuración': try every part of her for real and say what fails.

Each check uses the part the way a turn does: the microphone's last seconds, a
short phrase made with her voice and written down by her own ear, one tiny
question to the brain, a real connection to the internet. They run at once, each
one bounded in time. Nothing is restarted, saved or changed. Idea: Capri.
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import threading
import time
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Optional

BASE = Path(__file__).resolve().parent.parent
LIMIT_S = 45.0             # the longest a check may take (a cold voice or a slow model)
HEARD_S = 60.0             # how far back the microphone's sound is looked at
QUIET_PEAK = 900           # under this, nobody could be understood
LOW_DISK_GB = 10.0
PHRASE = "Hola, soy Eris y estoy probando mi voz."

OK, WARN, FAIL = "ok", "warn", "fail"
_MARK = {OK: "BIEN", WARN: "OJO", FAIL: "FALLA"}


@dataclass
class Result:
    part: str
    state: str
    text: str
    fix: str = ""

    def line(self) -> str:
        return f"[{_MARK[self.state]}] {self.part}: {self.text}" + (f" Arreglo: {self.fix}" if self.fix else "")


def _config() -> dict:
    from memory.config_manager import load_api_keys
    return load_api_keys() or {}


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


# ── the parts ──

def _peak(pcm: bytes) -> int:
    import numpy as np
    sound = np.frombuffer(pcm, dtype=np.int16)
    return int(np.abs(sound.astype(np.int32)).max()) if sound.size else 0


def microphone() -> list:
    from core import mic_source
    source = mic_source.active()
    if source is None:
        if os.name == "nt":
            return [Result("Micrófono", FAIL, "no lo estoy escuchando ahora.",
                           "reiniciame; si sigue igual, elegí el micrófono en Ajustes.")]
        return [Result("Micrófono", WARN, "en esta PC no puedo medirlo desde acá.")]
    now = time.monotonic()
    name = source.name or "sin nombre"
    if not source.clip(now - 5, now):
        return [Result("Micrófono", FAIL, f"«{name}» no me manda sonido.",
                       "desenchufalo y volvé a enchufarlo, o elegí otro en Ajustes.")]
    peak = _peak(source.clip(now - HEARD_S, now))
    if peak == 0:
        return [Result("Micrófono", FAIL, f"«{name}» manda silencio total.",
                       "está muteado: mirá el botón del micrófono y el volumen de entrada en Windows.")]
    if peak < QUIET_PEAK:
        return [Result("Micrófono", WARN, f"«{name}» anda, pero en el último minuto llegó muy bajito.",
                       "si me hablaste recién, subile el volumen de entrada en Windows.")]
    return [Result("Micrófono", OK, f"te escucho por «{name}».")]


def _say(text: str, backend: str) -> bytes:
    import asyncio

    from core.tts_engine import synthesize
    return asyncio.run(synthesize(text, backend=backend)) or b""


def _cloned_voice() -> tuple:
    """(what it says about her cloned voice, its sound or b"")."""
    from core import game_mode, voice_clone_client as voice
    if game_mode.active():
        return Result("Voz", OK, "estás jugando, así que uso la voz liviana y te dejo la placa libre."), b""
    if voice.is_ready():
        began = time.monotonic()
        pcm = voice.synthesize_pcm(PHRASE)
        if pcm:
            return Result("Voz", OK, f"mi voz anda ({time.monotonic() - began:.1f} s para decir una frase)."), pcm
        return Result("Voz", FAIL, "mi voz está prendida pero no dijo nada.", "reiniciame."), b""
    if voice._server_alive():
        return Result("Voz", WARN, "mi voz se está cargando (tarda unos 35 segundos); mientras uso la de repuesto."), b""
    if voice.wake():
        return Result("Voz", OK, "mi voz estaba descansando y ya la desperté; en unos 35 segundos hablo con ella."), b""
    return Result("Voz", FAIL, "mi voz está apagada y uso la de repuesto.",
                  "reiniciame; si sigue igual, puede faltar memoria en la placa de video."), b""


def _eleven_voice() -> tuple:
    """(what it says about her voice of ElevenLabs, its sound or b"")."""
    from core import eleven_voice as eleven
    began = time.monotonic()
    try:
        why = eleven.resting() if eleven.chosen() else "setup"
        if why:
            raise eleven.Unavailable(why)
        pcm = b"".join(eleven.stream_pcm(PHRASE))
    except eleven.Unavailable as e:
        return Result("Voz", WARN, f"no estoy hablando con ElevenLabs. {eleven.words(e.why)}"), b""
    text = f"mi voz de ElevenLabs anda ({time.monotonic() - began:.1f} s para decir una frase)."
    try:
        text += " " + eleven.credits_words(eleven.credits(eleven.saved().key))
    except eleven.Unavailable:
        pass  # the key may not see them
    return Result("Voz", OK, text), pcm


def voice_and_ear() -> list:
    out, pcm = [], b""
    backend = str(_config().get("tts_backend") or "edge")
    hers = backend in ("qwen_clone", "elevenlabs")
    if hers:
        result, pcm = _cloned_voice() if backend == "qwen_clone" else _eleven_voice()
        out.append(result)
    if backend == "elevenlabs" and not pcm:
        result, pcm = _cloned_voice()
        out.append(replace(result, part="Voz de esta PC"))
    if not pcm:
        try:
            pcm = _say(PHRASE, "edge")
        except Exception:
            pcm = b""
        if not pcm:
            out.append(Result("Voz de repuesto", FAIL, "no respondió.", "necesita internet."))
        elif not hers:
            out.append(Result("Voz", OK, "puedo hablar."))
    out.append(_ear(pcm))
    return out


def _to_16k(pcm: bytes, rate: int = 24000) -> bytes:
    import numpy as np
    sound = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    length = int(sound.size * 16000 / rate)
    at = np.linspace(0, max(sound.size - 1, 0), length)
    return np.interp(at, np.arange(sound.size), sound).astype(np.int16).tobytes()


def _ear(pcm: bytes) -> Result:
    """Her own phrase, written down by the same ear that writes down his."""
    from core import speech_text
    if not pcm:
        return Result("Oído", WARN, "no lo pude probar porque no tuve una voz para escuchar.")
    heard = speech_text.transcribe(_to_16k(pcm), rescue=False)
    said = set(re.findall(r"\w{3,}", _plain(PHRASE)))
    got = said & set(re.findall(r"\w{3,}", _plain(heard)))
    if len(got) * 2 >= len(said):
        return Result("Oído", OK, "entiendo lo que se dice.")
    return Result("Oído", FAIL, f"dije «{PHRASE}» y entendí «{heard or 'nada'}».", "reiniciame.")


def speaker() -> list:
    from core import audio_config
    index = audio_config.resolve_speaker()
    if index is None:
        return [Result("Parlantes", FAIL, "no encuentro por dónde sonar.", "elegí una salida en Ajustes.")]
    return [Result("Parlantes", OK, f"sueno por «{audio_config._device_name(index) or 'la salida de Windows'}».")]


def _reaches(host: str) -> bool:
    try:
        with socket.create_connection((host, 443), timeout=5):
            return True
    except OSError:
        return False


def internet() -> list:
    if _reaches("www.google.com"):
        return [Result("Internet", OK, "hay conexión.")]
    if _reaches("1.1.1.1"):
        return [Result("Internet", FAIL, "hay conexión pero no se resuelven los nombres de las páginas.",
                       "reiniciá el router o cambiá el DNS.")]
    return [Result("Internet", FAIL, "no hay conexión.", "revisá el wifi o el cable.")]


def brain() -> list:
    from core import model_router
    began = time.monotonic()
    try:
        answer = model_router.quick_chat("Respondé solo con la palabra: lista", fast=True)
    except Exception:
        answer = ""
    if str(answer or "").strip():
        took = time.monotonic() - began
        if took > 12:
            return [Result("Cerebro", WARN, f"responde, pero lento ({took:.0f} s).",
                           "suele ser que los modelos gratis están llenos; se pasa solo.")]
        return [Result("Cerebro", OK, f"responde en {took:.1f} s.")]
    resting = " Los modelos de Gemini están descansando por el límite gratis." if not model_router.gemini_ok() else ""
    return [Result("Cerebro", FAIL, "ningún modelo respondió." + resting,
                   "si hay internet, esperá un rato o revisá la clave en Ajustes.")]


def local_eyes() -> list:
    from core import local_vision
    cfg = _config()
    if cfg.get("local_vision_enabled") is False:
        return []
    if local_vision._server_ready():
        return [Result("Modelo local", OK, "está listo para ver la pantalla sin internet.")]
    return [Result("Modelo local", WARN, "Ollama no responde: sin él no hay «avisame cuando» ni repuesto sin internet.",
                   "abrí Ollama.")]


def channels() -> list:
    out = []
    from core import discord_bot, telegram_channel
    if discord_bot.get_token():
        out.append(Result("Discord", OK, "conectado.") if discord_bot.running() else
                   Result("Discord", FAIL, "está apagado.", "reiniciame."))
    if telegram_channel.get_token():
        out.append(Result("Telegram", OK, "conectado.") if telegram_channel.running() else
                   Result("Telegram", FAIL, "está apagado.",
                          "reiniciame; si sigue igual, otro programa está usando el mismo bot."))
    return out


def body() -> list:
    from core import eris_body
    if not eris_body.chosen():
        return []
    mine = eris_body.get()
    if mine is not None and mine.online:
        return [Result("Cuerpo", OK, "lo tengo puesto.")]
    return [Result("Cuerpo", WARN, "está cerrado.", "pedime que lo abra.")]


def disk() -> list:
    free = shutil.disk_usage(BASE).free / 1024 ** 3
    if free < LOW_DISK_GB:
        return [Result("Disco", WARN, f"quedan {free:.0f} GB libres.", "borrá algo pesado que no uses.")]
    return [Result("Disco", OK, f"quedan {free:.0f} GB libres.")]


PARTS: dict = {
    "Micrófono": microphone, "Voz y oído": voice_and_ear, "Parlantes": speaker, "Cerebro": brain,
    "Internet": internet, "Modelo local": local_eyes, "Discord y Telegram": channels, "Cuerpo": body,
    "Disco": disk,
}


# ── running them ──

def run(parts: Optional[dict] = None, limit_s: float = LIMIT_S) -> list:
    """Every check at once; one that breaks or hangs is a result too, never an exception."""
    parts = PARTS if parts is None else parts
    done: dict = {}

    def job(name: str, check: Callable[[], list]) -> None:
        try:
            done[name] = check()
        except Exception as exc:
            print(f"[ERIS] Self-check {name}: {type(exc).__name__}: {exc}")
            done[name] = [Result(name, FAIL, "la prueba se rompió.", "mirá eris.log.")]

    threads = [threading.Thread(target=job, args=item, daemon=True, name="eris-self-check") for item in parts.items()]
    for thread in threads:
        thread.start()
    until = time.monotonic() + limit_s
    for thread in threads:
        thread.join(max(0.0, until - time.monotonic()))
    out = []
    for name in parts:
        out += done.get(name) or ([] if name in done else [Result(name, FAIL, "no respondió a tiempo.")])
    return out


def report(results: list) -> str:
    """Worst first, with the verdict on top."""
    bad = [r for r in results if r.state == FAIL]
    care = [r for r in results if r.state == WARN]
    good = [r for r in results if r.state == OK]
    if bad:
        head = f"Probé todo: {len(bad)} cosa{'s' if len(bad) > 1 else ''} no anda{'n' if len(bad) > 1 else ''}."
    elif care:
        head = "Probé todo: anda, con algo para mirar."
    else:
        head = "Probé todo y anda bien."
    return "\n".join([head] + [r.line() for r in bad + care + good])
