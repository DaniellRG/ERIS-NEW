"""ERIS's ears and eyes on the PC: what plays on the speakers and what is on screen.

`listen` records a few seconds of the PC's own sound from a loopback input
("Mezcla estéreo" / Stereo Mix, or `pc_audio_device` in the config), writes
the words with faster-whisper and asks the Gemini vision chain about the audio
itself (music, a video, a call). `watch` adds a screenshot to the same request.
When Gemini cannot answer, the local model on this PC gets the words and the
screenshot. Nothing is saved: audio and image only live for the request.

Used by the `live_reactions` tool (actions `listen` and `watch_along`).
"""
import base64
import io
import wave

import numpy as np

DEFAULT_SECONDS = 10
MAX_SECONDS = 30
RATE = 16000
SILENCE_RMS = 60.0
_LOOPBACK_NAMES = ("mezcla est", "stereo mix", "loopback", "what u hear", "lo que se oye")
_API_ORDER = ("Windows WASAPI", "Windows DirectSound", "MME", "Windows WDM-KS")
_NO_DEVICE = ("No encuentro cómo escuchar el sonido de la PC. Activá 'Mezcla estéreo' en "
              "Configuración de sonido > Más opciones > Grabar (clic derecho, Mostrar "
              "dispositivos deshabilitados, Habilitar), o poné `pc_audio_device` en la config.")


def _config() -> dict:
    try:
        from memory.config_manager import load_api_keys
        return load_api_keys() or {}
    except Exception:
        return {}


def _sd():
    import sounddevice
    return sounddevice


def find_loopback(sd) -> int | None:
    """Index of the input that records the PC's own sound, or None."""
    devices = list(sd.query_devices())
    apis = [a.get("name", "") for a in sd.query_hostapis()]
    wanted = _config().get("pc_audio_device")
    if isinstance(wanted, int) and 0 <= wanted < len(devices):
        return wanted
    if isinstance(wanted, str) and wanted.strip():
        names = [wanted.strip().lower()]
    else:
        names = _LOOPBACK_NAMES
    found = [i for i, d in enumerate(devices)
             if d.get("max_input_channels", 0) > 0
             and any(n in d.get("name", "").lower() for n in names)]
    if not found:
        return None

    def rank(i):
        api = apis[devices[i]["hostapi"]] if devices[i]["hostapi"] < len(apis) else ""
        return _API_ORDER.index(api) if api in _API_ORDER else len(_API_ORDER)
    return min(found, key=rank)


def record(sd, device: int, seconds: float) -> bytes:
    """`seconds` of the device as 16 kHz mono int16 PCM."""
    info = sd.query_devices(device)
    rate = int(info.get("default_samplerate") or 44100)
    channels = max(1, min(2, int(info.get("max_input_channels") or 1)))
    data = sd.rec(int(seconds * rate), samplerate=rate, channels=channels, dtype="int16", device=device)
    sd.wait()
    mono = np.asarray(data, dtype=np.float32).reshape(len(data), -1).mean(axis=1)
    n = int(len(mono) * RATE / rate)
    if n <= 0:
        return b""
    resampled = np.interp(np.linspace(0, len(mono) - 1, n), np.arange(len(mono)), mono)
    return np.clip(resampled, -32768, 32767).astype(np.int16).tobytes()


def loudness(pcm: bytes) -> float:
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    return float(np.sqrt((samples ** 2).mean())) if samples.size else 0.0


def _wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return buf.getvalue()


def _transcribe(pcm: bytes) -> str:
    from core.discord_ear import whisper_transcribe
    return whisper_transcribe(pcm, language=None)


def _screenshot_b64() -> str:
    from PIL import ImageGrab
    img = ImageGrab.grab().convert("RGB")
    img.thumbnail((1280, 1280))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    return base64.b64encode(buf.getvalue()).decode()


def _remote(parts: list):
    from actions.video_analyzer import _gemini_vision_remote
    return _gemini_vision_remote(parts)


def _local(parts: list):
    from core import local_vision
    return local_vision.ask(parts)


def _ask(question: str, transcript: str, pcm: bytes | None, screen: str | None) -> str:
    what = "lo que suena ahora en la PC de tu dueño (audio adjunto)" if pcm else ""
    if screen:
        what = (what + " y " if what else "") + "una captura de su pantalla"
    prompt = (f"Sos ERIS. Esto es {what}. "
              + (f"Transcripción automática del audio (puede fallar): «{transcript}». " if transcript else "")
              + "Contá en pocas frases qué es: si es música, qué canción y artista parece, el género "
                "y la onda; si es un video, una charla o un juego, de qué trata y qué se dice o se ve. "
                "No inventes: nombrá una canción, un artista o un programa solo si lo reconocés "
                "con seguridad por la letra, la voz o la melodía; si dudás, decí que no lo "
                "reconocés y describí cómo suena. Un tono o un ruido simple es eso, no un tema. "
              + (f"Lo que te preguntó: {question}" if question else ""))
    media = []
    if screen:
        media.append({"inline_data": {"mime_type": "image/jpeg", "data": screen}})
    if pcm:
        media.append({"inline_data": {"mime_type": "audio/wav",
                                      "data": base64.b64encode(_wav(pcm)).decode()}})
    answer, why = _remote([{"text": prompt}] + media)
    if answer:
        return answer
    if not transcript and not screen:
        return f"No pude entender lo que suena: {why}"  # the local model has no ears
    # the local model has no ears: it gets the words and the screen
    local_parts = [{"text": prompt}] + [m for m in media if m["inline_data"]["mime_type"] != "audio/wav"]
    answer, why_local = _local(local_parts)
    if answer:
        return answer
    return f"No pude entender lo que suena ni lo que se ve: {why}; local: {why_local}"


def _seconds(seconds) -> int:
    """2-30 s; missing or unreadable is the default."""
    if seconds is None or seconds == "":
        return DEFAULT_SECONDS
    try:
        value = int(float(seconds))
    except (TypeError, ValueError):
        return DEFAULT_SECONDS
    return max(2, min(MAX_SECONDS, value))


def _hear(seconds) -> tuple[bytes | None, str | None]:
    """(pcm, None) with sound, (None, None) for silence, (None, message) when it cannot listen."""
    try:
        sd = _sd()
        device = find_loopback(sd)
    except Exception as e:
        return None, f"No pude abrir el audio de la PC: {type(e).__name__}"
    if device is None:
        return None, _NO_DEVICE
    secs = _seconds(seconds)
    try:
        pcm = record(sd, device, secs)
    except Exception as e:
        return None, f"No pude grabar el audio de la PC: {type(e).__name__}: {e}"
    return (pcm, None) if loudness(pcm) >= SILENCE_RMS else (None, None)


def listen(seconds=None, question: str = "") -> str:
    """What plays on the PC right now."""
    pcm, problem = _hear(seconds)
    if problem:
        return problem
    if pcm is None:
        return "No suena nada en la PC ahora."
    transcript = _transcribe_safe(pcm)
    answer = _ask(question, transcript, pcm, None)
    return answer if answer.startswith("No pude") else f"Escuché la PC: {answer}"


def watch(seconds=None, question: str = "") -> str:
    """What is on screen and what plays, together."""
    try:
        screen = _screenshot_b64()
    except Exception:
        screen = None
    pcm, problem = _hear(seconds)
    if screen is None and pcm is None:
        return problem or "No pude ver la pantalla y no suena nada."
    transcript = _transcribe_safe(pcm) if pcm else ""
    answer = _ask(question, transcript, pcm, screen)
    if answer.startswith("No pude"):
        return answer
    if problem:  # she saw the screen but could not hear: say how to fix it
        return f"Miré la pantalla: {answer}\n{problem}"
    return f"Miré y escuché la PC: {answer}"


def _transcribe_safe(pcm: bytes) -> str:
    try:
        return _transcribe(pcm)
    except Exception:
        return ""
