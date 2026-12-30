"""Her own voice: the cloned one, said by a local server, or the owner's of ElevenLabs.

With ``tts_backend`` "elevenlabs" ``stream_pcm`` asks core/eleven_voice.py first and the
server stays unloaded; it is loaded when ElevenLabs cannot speak for a while.

The server (tools/voice_clone_server.py) runs in its own Python environment with
CUDA torch and faster-qwen3-tts; ERIS never imports those. Settings live in
config/api_keys.json:

    tts_backend            "qwen_clone" to speak with the cloned voice
    voice_clone_python     python.exe of the voice environment
    voice_clone_ref_audio  WAV with the reference voice (a few seconds)
    voice_clone_ref_text   exact words of that WAV
    voice_clone_port       default 8771
    voice_clone_language   default "Spanish"

Every function degrades: when the server is missing, not ready or fails, callers
get b"" / False / VoiceCloneUnavailable and fall back to Edge.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, Iterable, Iterator, Optional

BASE = Path(__file__).resolve().parent.parent
SERVER_SCRIPT = BASE / "tools" / "voice_clone_server.py"
HER_VOICES = ("qwen_clone", "elevenlabs")  # the values of tts_backend said through this module
_STATE_FILE = BASE / "memory" / "voice_clone_server.json"
_LIFECYCLE_LOCK = threading.RLock()
_SHUTTING_DOWN = threading.Event()
SAMPLE_RATE = 24000
DEFAULT_PORT = 8771
MAX_TEXT_CHARS = 1800  # below the server's 2000
CONNECT_TIMEOUT = 2.0
READ_TIMEOUT = 30.0

_SPEAK_LOCK = threading.Lock()
# Idle shutdown (core/voice_idle.py): the server holds ~7 GB while loaded, so
# it is stopped after a while without speaking and started again on demand.
_LAST_USE = [time.monotonic()]
_IDLE_STOPPED = threading.Event()
_WAKE_LOCK = threading.Lock()


class VoiceCloneUnavailable(RuntimeError):
    """The voice server cannot speak right now."""


def _config() -> dict:
    try:
        from core.audio_config import get_config
        return get_config() or {}
    except Exception:
        return {}


def _load_state() -> dict:
    try:
        data = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _connection() -> Optional[tuple[int, str]]:
    """(port, token) of the server this ERIS launched, or None."""
    state = _load_state()
    port, token = state.get("port"), state.get("token")
    if isinstance(port, int) and isinstance(token, str) and token:
        return port, token
    return None


def _fit(text: str) -> str:
    """Trim to MAX_TEXT_CHARS, cutting at the last sentence end when possible."""
    text = " ".join(str(text or "").split())
    if len(text) <= MAX_TEXT_CHARS:
        return text
    head = text[:MAX_TEXT_CHARS]
    ends = [m.end() for m in re.finditer(r"[.!?…](?=\s|$)", head)]
    return head[: ends[-1]] if ends else head


def _health(timeout: float = 0.5) -> Optional[dict]:
    conn_info = _connection()
    if conn_info is None:
        return None
    try:
        conn = http.client.HTTPConnection("127.0.0.1", conn_info[0], timeout=timeout)
        conn.request("GET", "/health")
        resp = conn.getresponse()
        data = json.loads(resp.read())
        return data if resp.status == 200 and isinstance(data, dict) else None
    except Exception:
        return None


def is_ready(timeout: float = 0.5) -> bool:
    return bool((_health(timeout) or {}).get("ready"))


def _server_alive() -> bool:
    """The recorded server answers, ready or still loading the model."""
    return _health() is not None


def stream_pcm(text: str, chunk_bytes: int = 4800) -> Iterator[bytes]:
    """Open the request now (raises VoiceCloneUnavailable) and return a PCM chunk iterator.

    ElevenLabs goes first when the owner chose it; what it cannot say, this PC does.
    """
    from core import eleven_voice
    if eleven_voice.usable():
        try:
            return eleven_voice.stream_pcm(_fit(text))
        except eleven_voice.Unavailable:
            pass
    return stream_cloned(text, chunk_bytes)


def stream_cloned(text: str, chunk_bytes: int = 4800) -> Iterator[bytes]:
    """The cloned voice of this PC.

    In game mode (core.game_mode) the voice server is stopped to free the GPU:
    Gemini's voice says the text instead.
    """
    from core import game_mode
    touch()
    if game_mode.active():
        from core import gemini_voice
        pcm = gemini_voice.synthesize_pcm(_fit(text))
        if not pcm:
            raise VoiceCloneUnavailable("game mode: Gemini voice unavailable")
        return iter([pcm[i:i + chunk_bytes] for i in range(0, len(pcm), chunk_bytes)])
    conn_info = _connection()
    text = _fit(text)
    if conn_info is None or not text:
        if text and wake():
            raise VoiceCloneUnavailable("voice server waking up after being idle")
        raise VoiceCloneUnavailable("voice server not started")
    port, token = conn_info
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=CONNECT_TIMEOUT)
        conn.request("POST", "/speak", body=json.dumps({"text": text}).encode("utf-8"),
                     headers={"Content-Type": "application/json", "X-ERIS-Voice-Token": token})
        if conn.sock is not None:
            conn.sock.settimeout(READ_TIMEOUT)
        resp = conn.getresponse()
    except Exception as exc:
        raise VoiceCloneUnavailable(f"voice server unreachable: {exc}") from exc
    if resp.status != 200:
        resp.read()
        conn.close()
        raise VoiceCloneUnavailable(f"voice server answered {resp.status}")

    def chunks() -> Iterator[bytes]:
        carry = b""
        try:
            while True:
                data = resp.read1(chunk_bytes) if hasattr(resp, "read1") else resp.read(chunk_bytes)
                if not data:
                    break
                data = carry + data
                cut = len(data) - (len(data) % 2)  # never split an int16 sample
                carry = data[cut:]
                if cut:
                    yield data[:cut]
        finally:
            conn.close()

    return chunks()


def synthesize_pcm(text: str) -> bytes:
    """Whole utterance as PCM int16 24 kHz, or b"" when the voice server cannot speak."""
    try:
        return b"".join(stream_pcm(text))
    except Exception:
        return b""


def _play_with_sounddevice(chunks: Iterable[bytes]) -> None:
    import sounddevice as sd
    device = None
    try:
        from core.audio_config import resolve_speaker
        device = resolve_speaker()
    except Exception:
        device = None
    with sd.RawOutputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", device=device) as out:
        for chunk in chunks:
            out.write(chunk)


def play_sample(pcm: bytes) -> None:
    """A phrase out loud for the buttons of Settings, by the way her voice goes on this system."""
    if os.name != "nt" and shutil.which("pacat"):
        subprocess.run(["pacat", "--rate=24000", "--format=S16LE", "--channels=1"], input=pcm,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=True)
    else:
        _play_with_sounddevice([pcm])


class _Counted:
    """Iterate PCM chunks and remember whether any reached the caller."""

    def __init__(self, chunks: Iterable[bytes]) -> None:
        self._chunks = iter(chunks)
        self.delivered = False

    def __iter__(self) -> "_Counted":
        return self

    def __next__(self) -> bytes:
        chunk = next(self._chunks)
        self.delivered = True
        return chunk


def speak(text: str, player: Optional[Callable[[Iterable[bytes]], None]] = None) -> bool:
    """Play `text` with the cloned voice as it is generated.

    False only when no audio was played: the caller then falls back to another
    voice. A failure after part of the text was heard is not repeated.
    """
    with _SPEAK_LOCK:  # replies never overlap; wait before asking for audio
        try:
            chunks = _Counted(stream_pcm(text))
        except VoiceCloneUnavailable:
            return False
        try:
            (player or _play_with_sounddevice)(chunks)
        except Exception as exc:
            print(f"[voice] playback failed: {exc}")
            return chunks.delivered
    return True


def feed_queue(text: str, put: Callable[[bytes], None]) -> bool:
    """Stream the cloned voice into ERIS's own audio player (`put` per PCM chunk).

    False only when no audio was delivered; the caller then uses another voice.
    """
    with _SPEAK_LOCK:
        try:
            chunks = _Counted(stream_pcm(text))
        except VoiceCloneUnavailable:
            return False
        try:
            for chunk in chunks:
                put(chunk)
        except Exception as exc:
            print(f"[voice] stream failed: {exc}")
            return chunks.delivered
    return True


# A sentence ends at "!", "?" or a single "." (an ellipsis is a pause, not an
# end) before a space or the end of the text; a clause ends at ",", ";" or ":".
_SENTENCE_END = re.compile(r"(?:[!?]+|(?<!\.)\.(?!\.))[\"')\]\u00bb]*(?=\s|$)|\n")
_CLAUSE_END = re.compile(r"[,;:](?=\s)")
# The cloned voice garbles a word or two said alone: shorter pieces wait for
# the next one. A long sentence is cut at a comma so the voice never falls far
# behind a transcript that arrives at speaking pace.
MIN_PIECE_CHARS = 12
CLAUSE_MIN_CHARS = 40


class LiveSpeaker:
    """Speak a streamed reply sentence by sentence while it is still arriving.

    Gemini Live sends the transcript of its answer at speaking pace. Waiting for
    the whole answer before speaking means a silence as long as the answer, so
    each finished sentence is handed to ``say`` as soon as it is complete, on a
    worker thread, in order. Text that stops arriving for ``idle_flush``
    seconds is spoken too, so the last words never wait for the turn to end.
    The first piece waits ``start_delay`` seconds after the reply began (or
    until the reply is complete): that cushion of text lets the voice speak on
    without pauses while the rest arrives at speaking pace.
    ``on_start`` runs once before the first sentence,
    ``on_end`` once after the last (also when nothing was said), and
    ``fallback(sentence)`` runs when ``say`` returns False.
    """

    def __init__(self, say: Callable[[str], bool], on_start: Callable[[], None],
                 on_end: Callable[[], None],
                 fallback: Optional[Callable[[str], None]] = None,
                 idle_flush: float = 1.0, start_delay: float = 0.0) -> None:
        import queue
        import time
        self._clock = time.monotonic
        self._idle_flush = idle_flush
        self._lock = threading.Lock()
        self._latest = ""
        self._last_update = self._clock()
        self._start_delay = max(0.0, float(start_delay))
        self._began: Optional[float] = None
        self._say = say
        self._on_start = on_start
        self._on_end = on_end
        self._fallback = fallback
        self._queue: "queue.Queue[Optional[str]]" = queue.Queue()
        self._spoken_upto = 0
        self._finished = False
        self._cancelled = threading.Event()
        self._idle = threading.Event()
        self._idle.set()
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="eris-live-speaker")
        self._thread.start()

    def _push(self, sentence: str) -> None:
        sentence = sentence.strip()
        if sentence and not self._cancelled.is_set():
            self._idle.clear()
            self._queue.put(sentence)

    def update(self, full_text: str) -> None:
        """Queue every sentence of ``full_text`` finished since the last call."""
        with self._lock:
            if self._finished:
                return
            self._latest = full_text
            self._last_update = self._clock()
            if self._began is None and full_text.strip():
                self._began = self._last_update
            ends = sorted(
                [(m.end(), MIN_PIECE_CHARS) for m in _SENTENCE_END.finditer(full_text, self._spoken_upto)]
                + [(m.end(), CLAUSE_MIN_CHARS) for m in _CLAUSE_END.finditer(full_text, self._spoken_upto)])
            for end, min_chars in ends:
                piece = full_text[self._spoken_upto:end]
                if end > self._spoken_upto and len(piece.strip()) >= min_chars:
                    self._push(piece)
                    self._spoken_upto = end

    def _flush_rest(self, full_text: str) -> None:
        self._push(full_text[self._spoken_upto:])
        self._spoken_upto = max(self._spoken_upto, len(full_text))

    def finish(self, full_text: str) -> None:
        """Queue the rest of the reply and end the turn."""
        with self._lock:
            if self._finished:
                return
        self.update(full_text)
        with self._lock:
            self._flush_rest(full_text)
            self._finished = True
            self._queue.put(None)

    def _wait_cushion(self) -> None:
        import time
        while not self._cancelled.is_set():
            with self._lock:
                began = self._began if self._began is not None else self._clock()
                if self._finished or self._clock() - began >= self._start_delay:
                    return
            time.sleep(0.02)

    def _flush_if_stalled(self) -> None:
        with self._lock:
            if (not self._finished and self._spoken_upto < len(self._latest)
                    and self._clock() - self._last_update >= self._idle_flush):
                self._flush_rest(self._latest)

    def cancel(self) -> None:
        """Drop every sentence not spoken yet."""
        self._cancelled.set()

    def wait_idle(self, timeout: float) -> bool:
        return self._idle.wait(timeout)

    def join(self, timeout: float) -> bool:
        return self._done.wait(timeout)

    def _run(self) -> None:
        started = False
        try:
            import queue
            while True:
                try:
                    sentence = self._queue.get(timeout=min(0.2, self._idle_flush))
                except queue.Empty:
                    self._flush_if_stalled()
                    continue
                if sentence is None:
                    break
                if not self._cancelled.is_set():
                    if not started:
                        started = True
                        self._wait_cushion()
                        self._on_start()
                    try:
                        ok = self._say(sentence)
                    except Exception:
                        ok = False
                    if not ok and self._fallback and not self._cancelled.is_set():
                        try:
                            self._fallback(sentence)
                        except Exception:
                            pass
                if self._queue.empty():
                    self._idle.set()
        finally:
            self._idle.set()
            try:
                self._on_end()
            finally:
                self._done.set()


# A healthy server loads in ~35 s; one still loading after this is stuck.
LOAD_TIMEOUT = 300.0
STOP_WAIT = 10.0  # seconds to wait for a stopped server to free its port


def _terminate(pid: int) -> None:
    import signal
    os.kill(pid, signal.SIGTERM)  # TerminateProcess on Windows


def _ensure_server(cfg: Optional[dict] = None) -> str:
    """Start the voice server unless the one recorded in the state file already answers.

    A recorded server that failed to load the model, or is still loading after
    ``LOAD_TIMEOUT``, is stopped and started again, but only when its health
    reports the pid ERIS launched: a process ERIS did not start is never stopped.
    """
    from core import game_mode
    if game_mode.active():
        return "La voz clonada espera a que termines de jugar (modo juego)."
    cfg = _config() if cfg is None else cfg
    if _connection() is not None:
        if is_ready():
            return "La voz clonada ya está lista."
        health = _health()
        if health is not None:  # a second server would overwrite the token and lock ERIS out
            import time
            state = _load_state()
            try:
                started = float(state.get("started"))
            except (TypeError, ValueError):
                started = 0.0  # older state file: treat as loading too long
            if not health.get("error") and time.time() - started < LOAD_TIMEOUT:
                return "La voz clonada todavía está cargando el modelo."
            pid = state.get("pid")
            # ERIS launched it when /health is that process or its child (the venv launcher)
            if not pid or pid not in (health.get("pid"), health.get("ppid")):
                return ("La voz clonada no responde y no es un proceso que yo haya iniciado: "
                        "cerrá ERIS y volvé a abrirla.")
            try:
                # Only the server that answered: the launcher exits with it, and its pid
                # may already belong to another program.
                _terminate(int(health.get("pid") or pid))
            except Exception as exc:
                return f"No pude reiniciar la voz clonada: {exc}"
            deadline = time.time() + STOP_WAIT  # a new server cannot bind while the old one answers
            while _health() is not None:
                if time.time() >= deadline:
                    return "No pude reiniciar la voz clonada: el proceso anterior sigue respondiendo."
                time.sleep(0.2)
    python = Path(str(cfg.get("voice_clone_python") or ""))
    ref_audio = Path(str(cfg.get("voice_clone_ref_audio") or ""))
    if not python.is_file() or not ref_audio.is_file():
        return ("No se pudo iniciar la voz clonada: configurá voice_clone_python y "
                "voice_clone_ref_audio con rutas que existan.")
    try:
        port = int(cfg.get("voice_clone_port") or DEFAULT_PORT)
    except (TypeError, ValueError):
        port = DEFAULT_PORT
    token = secrets.token_urlsafe(32)
    argv = [str(python), "-I", str(SERVER_SCRIPT),
            "--ref-audio", str(ref_audio),
            "--ref-text", str(cfg.get("voice_clone_ref_text") or ""),
            "--language", str(cfg.get("voice_clone_language") or "Spanish"),
            "--port", str(port)]
    env = {k: v for k, v in os.environ.items()
           if k.upper() in ("PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP",
                            "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA",
                            "PROGRAMDATA", "HOME", "LANG", "CUDA_PATH", "HF_HOME")}
    env.update(ERIS_VOICE_TOKEN=token, PYTHONIOENCODING="utf-8")
    kwargs = {"env": env, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
              "stderr": subprocess.DEVNULL, "cwd": str(python.parent)}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen(argv, **kwargs)
    except Exception as exc:
        return f"No se pudo iniciar la voz clonada: {exc}"
    _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    import time
    _STATE_FILE.write_text(json.dumps({"port": port, "token": token, "pid": proc.pid,
                                       "started": time.time()}), encoding="utf-8")
    return f"Voz clonada iniciándose en 127.0.0.1:{port} (tarda ~40 s la primera vez)."


def ensure_server(cfg: Optional[dict] = None) -> str:
    """Start only while the owning ERIS application is still running."""
    with _LIFECYCLE_LOCK:
        if _SHUTTING_DOWN.is_set():
            return "La voz clonada no se inicia porque ERIS se está cerrando."
        return _ensure_server(cfg)


def begin_shutdown() -> None:
    """Prevent an in-flight game-mode restart from launching a late server."""
    _SHUTTING_DOWN.set()


def _stop_server() -> str:
    """Stop the voice server to free the graphics memory (game mode).

    Only the server ERIS launched is stopped: its /health must report the pid in
    the state file, or that pid as its parent (the venv launcher).
    """
    import time
    health = _health()
    if health is None:
        return "La voz clonada no estaba corriendo."
    pid = _load_state().get("pid")
    if not pid or pid not in (health.get("pid"), health.get("ppid")):
        return "La voz clonada no es un proceso que yo haya iniciado: no la detengo."
    try:
        _terminate(int(health.get("pid") or pid))
    except Exception as exc:
        return f"No pude detener la voz clonada: {exc}"
    deadline = time.time() + STOP_WAIT
    while _health() is not None:
        if time.time() >= deadline:
            return "No pude detener la voz clonada: sigue respondiendo."
        time.sleep(0.2)
    try:
        _STATE_FILE.unlink()
    except FileNotFoundError:
        pass
    return "Voz clonada detenida: liberé la memoria de la placa de video."


def touch(now: Optional[float] = None) -> None:
    """Mark the voice as used now (a reply, or the owner talking to her)."""
    _LAST_USE[0] = time.monotonic() if now is None else now


def _in_background(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, daemon=True, name="eris-voice-wake").start()


def stop_if_idle(limit_s: float, now: Optional[float] = None) -> Optional[str]:
    """Stop the server when nothing was said for ``limit_s`` seconds; None if kept."""
    from core import game_mode
    t0 = time.monotonic()
    now = t0 if now is None else now
    if game_mode.active() or now - _LAST_USE[0] < limit_s:
        return None
    with _LIFECYCLE_LOCK:
        if _SHUTTING_DOWN.is_set() or _health() is None:
            return None
        if now + (time.monotonic() - t0) - _LAST_USE[0] < limit_s:  # a reply started meanwhile
            return None
        result = _stop_server()
        if result.startswith("Voz clonada detenida"):
            _IDLE_STOPPED.set()
        return result


def prepare(backend: Optional[str] = None) -> str:
    """Get ready the voice the owner chose: at the start, after a change and after a game."""
    from core import eleven_voice
    if (backend or _config().get("tts_backend")) not in HER_VOICES:
        return ""
    if not eleven_voice.usable():
        return ensure_server()
    stop_server()
    _IDLE_STOPPED.set()  # ``wake`` loads it if ElevenLabs cannot speak
    return "Hablo con la voz de ElevenLabs; la de esta PC queda sin cargar, de repuesto."


def prepare_later(backend: Optional[str] = None) -> None:
    """``prepare`` without making anybody wait (stopping the server can take seconds)."""
    def job() -> None:
        if said := prepare(backend):
            print("[ERIS] " + said)
    _in_background(job)


def wake() -> bool:
    """Start the server again in the background after an idle stop (True when started)."""
    from core import eleven_voice, game_mode
    if eleven_voice.usable() or game_mode.active() or _SHUTTING_DOWN.is_set():
        return False
    with _WAKE_LOCK:
        if not _IDLE_STOPPED.is_set():
            return False
        _IDLE_STOPPED.clear()
    touch()
    _in_background(lambda: print("[ERIS] Waking the cloned voice: " + ensure_server()))
    return True


def stop_server() -> str:
    """Stop the owned voice process without racing its startup."""
    with _LIFECYCLE_LOCK:
        return _stop_server()


def shutdown_server() -> str:
    """Block future starts and stop the owned process before ERIS exits."""
    _SHUTTING_DOWN.set()
    with _LIFECYCLE_LOCK:
        return _stop_server()
