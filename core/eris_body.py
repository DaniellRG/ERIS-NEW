"""Her pixel-art body: a separate Godot program that ERIS drives over a local WebSocket.

The body (`body_path` in the config) lives on the desktop by itself: it breathes,
strolls and reacts to the mouse. This module sends what ERIS decides: the lips
follow the voice being played, the face follows her state, and the tool
``eris_body`` asks for gestures. The body may be closed at any moment; then every
call here does nothing and the link comes back alone.

One thread owns the orders and another one listens for touches. The body's limits
(chest and skirt are always refused) live in the body and no order skips them.
"""
import itertools
import json
import os
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Optional

import numpy as np

PORT = 47811
_WINDOWS = os.name == "nt"  # the body only runs there
RETRY_S = 4.0            # between attempts while the body is closed
FPS = 30                 # mouth levels per second
_IDLE_TICK = 0.1
_HEARTBEAT_S = 5.0       # notices a closed body while nothing is sent
_AGAIN_S = 0.35          # before repeating a refused order
_REST_AFTER_S = 0.6      # a state shorter than this never changes her face
_WALK_LOOK_S = 0.5       # she stops by herself at an edge
_WALK_END_S = 6.0        # to stop and turn back to him after a walk
_HOLD_MOOD_S = 60.0      # a face he asked for
_TOUCH_NOTE_S = 600.0    # how long a touch stays in her turn note
_LINE_EVERY_S = 45.0
_SILENCE = 0.012         # RMS under this is a closed mouth
_QUIET_PEAK = 0.05       # a very soft voice is not blown up to a wide mouth

_FEELINGS = {
    "happy": "smile", "grinning": "smile", "in_love": "smile", "blush_smile": "smile",
    "smiling": "smile", "astonished": "smile", "smile_tear": "sad", "pouting": "sad",
    "pleading": "sad", "sad": "sad", "angry": "angry", "furious": "angry",
    "loved": "smile", "party": "smile", "wink": "smile", "cool": "smile", "yum": "smile",
    "holding_tears": "sad", "fearful": "sad", "thinking": "thinking",
}
_LINES = {
    "pat": ("Mmm, qué lindo.", "Ay, seguí un ratito más.", "Así me quedo dormida, eh.",
            "Eso me gusta.", "Qué mimoso estás hoy."),
    "shy": ("Ey… me da vergüenza.", "Eh, todavía no me acostumbro.", "Despacito, que me pongo colorada."),
    "shoo": ("Bueno, basta, que me despeinás.", "¡Ya, ya! Dejame un rato.", "Me estás cansando, eh."),
    "sign": ("No. Ahí no se toca.", "Te dije que no.", "Leé el cartel."),
    "lifted": ("¡Ey, bajame!", "¡Cuidado que me caigo!", "¡Avisá antes de levantarme!"),
    "carried": ("¿A dónde me llevás?", "Dale, llevame a pasear.", "Desde acá arriba se ve todo."),
}
_TOUCHED = {
    "pat": "te acarició la cabeza y te gustó", "shy": "te acarició la cabeza y te dio vergüenza",
    "shoo": "te molestó tanto que te enojaste", "guard": "te tocó donde no y te cubriste",
    "hold": "te tocó la pollera y te la agarraste", "dodge": "insistió donde no y lo esquivaste",
    "sign": "insistió donde no y le mostraste el cartel de NO",
    "lifted": "te levantó y te asustaste", "carried": "te llevó en brazos, tranquila",
}


def _cfg() -> dict:
    from memory.config_manager import load_api_keys
    return load_api_keys() or {}


def _feeling() -> str:
    """The face for what she feels now, among the ones the body has."""
    try:
        from core.emotional_core import get_face_and_voice
        voice, face = get_face_and_voice()
    except Exception:
        return "neutral"
    return "angry" if voice == "frustracion" else _FEELINGS.get(face, "neutral")


def _spoken_face(text: str) -> str:
    """The face of the words themselves (the rules of her drawn face), or "" when they say nothing."""
    try:
        from face_design import _emotion_for
        found = _emotion_for(text or "")
    except Exception:
        return ""
    return _FEELINGS.get(found[0], "") if found else ""


class _Job:
    """An order from the tool, repeated until the body accepts it or time is up."""

    def __init__(self, cmd: str, fields: dict, until: float):
        self.cmd, self.fields, self.until = cmd, fields, until
        self.next_try = 0.0
        self.done = threading.Event()
        self.problem = ""


class Body:
    """The link. Every public method can be called from any thread and never raises."""

    def __init__(self, port: Optional[int] = None):
        self._url = f"ws://127.0.0.1:{port or PORT}"
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self.online = False
        self.state: dict = {}
        self._levels: deque = deque()   # (time it is heard, level)
        self._voice_end = 0.0
        self._peak = _QUIET_PEAK
        self._mouth = 0.0
        self._ui_state, self._ui_since = "IDLE", 0.0
        self._mood = "neutral"
        self._words_face = ""
        self._held, self._held_until = "", 0.0
        self._next_mood = 0.0
        self._walk_until = 0.0
        self._walk_look = 0.0
        self._jobs: deque = deque()
        self._touch, self._touch_at = "", 0.0
        self._line_at = -_LINE_EVERY_S
        self._notify: Optional[Callable[[str], None]] = None
        self._on_link: Optional[Callable[[bool], None]] = None

    # ── life ──

    def start(self) -> None:
        for work, name in ((self._run, "eris-body"), (self._hear, "eris-body-touch")):
            threading.Thread(target=work, daemon=True, name=name).start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def set_notifier(self, notify: Callable[[str], None]) -> None:
        self._notify = notify

    def on_link(self, changed: Callable[[bool], None]) -> None:
        """``changed(online)`` each time the body appears or goes away."""
        self._on_link = changed

    # ── what ERIS tells it ──

    def on_state(self, state: str) -> None:
        with self._lock:
            if state == self._ui_state:
                return
            self._ui_state, self._ui_since = state, time.monotonic()
        if state == "SPEAKING":
            self._mood, self._words_face = self._words_face or _feeling(), ""
        self._wake.set()

    def saying(self, text: str) -> None:
        """The words she is about to speak: they choose her face before her general mood does."""
        self._words_face = _spoken_face(text)

    def voice(self, pcm: bytes, rate: int = 24000, delay: float = 0.0) -> None:
        """16-bit mono audio about to be played; ``delay`` is the speaker's own latency."""
        if not self.online:
            return
        samples = np.frombuffer(pcm[:len(pcm) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
        size = max(1, rate // FPS)
        with self._lock:
            at = max(time.monotonic() + delay, self._voice_end)
            for i in range(0, samples.size, size):
                part = samples[i:i + size]
                rms = float(np.sqrt(np.mean(part * part)))
                self._peak = max(rms, self._peak * 0.995, _QUIET_PEAK)
                self._levels.append((at + i / rate, 0.0 if rms < _SILENCE else min(1.0, rms / self._peak)))
            self._voice_end = at + samples.size / rate
        self._wake.set()

    def hush(self) -> None:
        with self._lock:
            self._levels.clear()
            self._voice_end = 0.0
        self._wake.set()

    def hold_mood(self, mood: str) -> None:
        """A face he asked for: kept for a minute, whatever she is doing."""
        with self._lock:
            self._held, self._held_until = mood, time.monotonic() + _HOLD_MOOD_S
        self._wake.set()

    def order(self, cmd: str, wait: float = 8.0, **fields) -> str:
        """Run one order, waiting until she can. ``""`` when done, else why not (Spanish)."""
        if not self.online:
            return "No pude: mi cuerpo está cerrado."
        job = _Job(cmd, fields, time.monotonic() + wait)
        with self._lock:
            self._jobs.append(job)
        self._wake.set()
        if not job.done.wait(wait + 4):
            return "No pude: mi cuerpo no contestó."
        return job.problem

    def walk(self, side: str, seconds: float) -> str:
        problem = self.order("walk", degrees=270 if side.startswith("i") else 90)
        if not problem:
            with self._lock:
                self._walk_until = time.monotonic() + seconds
                self._walk_look = time.monotonic() + _WALK_LOOK_S
        return problem

    @property
    def walking(self) -> bool:
        return self._walk_until > 0

    def end_walk(self) -> str:
        with self._lock:
            self._walk_until = 0.0
        return self.order("face", degrees=0)

    def note(self) -> str:
        """One line for her next turn, so she knows she has a body and who touched it."""
        if not self.online:
            return ""
        line = ("[TU CUERPO] Tenés un cuerpo de pixel art en su escritorio que mueve los labios cuando hablás; "
                "con la herramienta eris_body hacés gestos, caras y caminás. Si te pide un saludo, un gesto o "
                "que camines, hacelo con esa herramienta: contarlo no mueve tu cuerpo. "
                "Nunca escribas tus gestos entre corchetes o asteriscos.")
        ago = time.monotonic() - self._touch_at
        if self._touch and ago < _TOUCH_NOTE_S:
            line += f" Hace {max(1, round(ago / 60))} min él {self._touch}."
        return line

    # ── the orders thread ──

    def _run(self) -> None:
        from websockets.sync.client import connect
        while not self._stop.is_set():
            try:
                with connect(self._url, open_timeout=3, close_timeout=1) as ws:
                    self.state = self._send(ws, "state").get("state", {})
                    self._mouth = 1.0  # a mouth left open by an earlier ERIS is closed
                    self._link(True)
                    self._serve(ws)
            except Exception:
                pass  # closed, starting or restarting: try again below
            self._link(False)
            self._stop.wait(RETRY_S)

    def _link(self, online: bool) -> None:
        if online == self.online:
            return
        self.online = online
        if not online:
            self.hush()
            with self._lock:
                jobs, self._walk_until = list(self._jobs), 0.0
                self._jobs.clear()
            for job in jobs:
                job.problem = "No pude: mi cuerpo está cerrado."
                job.done.set()
        print(f"[ERIS] Body {'connected' if online else 'closed'}")
        if self._on_link:
            try:
                self._on_link(online)
            except Exception as exc:
                print(f"[ERIS] Body link notice failed: {exc}")

    def _send(self, ws, cmd: str, **fields) -> dict:
        number = next(self._ids)
        ws.send(json.dumps({"cmd": cmd, "id": number, **fields}))
        while True:
            reply = json.loads(ws.recv(timeout=3))
            if reply.get("id") == number:
                self.state = reply.get("state", self.state)
                return reply

    def _serve(self, ws) -> None:
        beat = time.monotonic()
        while not self._stop.is_set():
            now = time.monotonic()
            sent = self._move_mouth(ws, now)
            sent = self._run_job(ws, now) or sent
            sent = self._end_walk_on_time(ws, now) or sent
            sent = self._show_mood(ws, now) or sent
            if sent:
                beat = now
            elif now - beat > _HEARTBEAT_S:
                self._send(ws, "state")
                beat = now
            self._wake.wait(1 / FPS if self._levels or self._mouth else _IDLE_TICK)
            self._wake.clear()
            left = now + 1 / FPS - time.monotonic()
            if left > 0:  # _wake may be set by every audio chunk
                self._stop.wait(left)

    def _move_mouth(self, ws, now: float) -> bool:
        level = None
        with self._lock:
            while self._levels and self._levels[0][0] <= now:
                level = self._levels.popleft()[1]
            if level is None and not self._levels:
                level = 0.0
        if level is None or level == self._mouth:
            return False
        self._send(ws, "mouth", level=round(level, 3))
        self._mouth = level
        return True

    def _run_job(self, ws, now: float) -> bool:
        with self._lock:
            job = self._jobs[0] if self._jobs else None
        if job is None or now < job.next_try:
            return False
        reply = self._send(ws, job.cmd, **job.fields)
        if not reply.get("ok") and now < job.until:
            job.next_try = now + _AGAIN_S
            if job.cmd == "fidget":
                self._turn_front(ws)
            return True
        if not reply.get("ok"):
            job.problem = "No pude: mi cuerpo está ocupado con otra cosa."
        with self._lock:
            self._jobs.popleft()
        job.done.set()
        return True

    def _end_walk_on_time(self, ws, now: float) -> bool:
        if not self._walk_until:
            return False
        if now < self._walk_until:
            if now < self._walk_look:
                return False
            self._walk_look = now + _WALK_LOOK_S
            s = self._send(ws, "state").get("state", {})
            if not (s.get("walking") or s.get("turning") or s.get("stopping")):
                with self._lock:
                    self._walk_until = now
            return True
        if self._turn_front(ws) or now > self._walk_until + _WALK_END_S:
            with self._lock:
                self._walk_until = 0.0
        return True

    def _wanted_mood(self, now: float) -> str:
        with self._lock:
            state, since = self._ui_state, self._ui_since
            if self._held and now < self._held_until:
                return self._held
            self._held = ""
        if state == "SPEAKING":
            return self._mood
        if now - since < _REST_AFTER_S:  # between two tools she passes through other states
            return self.state.get("mood", "neutral")
        return "thinking" if state == "THINKING" else "neutral"

    def _show_mood(self, ws, now: float) -> bool:
        if self._walk_until or self._jobs or now < self._next_mood:
            return False
        wanted = self._wanted_mood(now)
        if wanted == self.state.get("mood", "neutral"):
            return False
        self._next_mood = now + _AGAIN_S
        if wanted != "neutral" and not self._turn_front(ws):
            return True
        self._send(ws, "mood", value=wanted)
        return True

    def _turn_front(self, ws) -> bool:
        """True when she stands facing him; else moves one step towards that."""
        s = self._send(ws, "state").get("state", {})
        if s.get("fidgeting") or s.get("turning") or s.get("stopping") or \
                str(s.get("animation", "")) in ("fidget_perch", "fidget_lifted", "fidget_carried"):
            return False
        if s.get("walking"):
            self._send(ws, "stop")
            return False
        if s.get("facing"):
            self._send(ws, "face", degrees=0)
            return False
        return True

    # ── touches ──

    def _hear(self) -> None:
        from websockets.sync.client import connect
        while not self._stop.is_set():
            try:
                with connect(self._url, open_timeout=3, close_timeout=1) as ws:
                    ws.send(json.dumps({"cmd": "listen"}))
                    while not self._stop.is_set():
                        try:
                            message = json.loads(ws.recv(timeout=1))
                        except TimeoutError:
                            continue
                        if message.get("event") == "touch":
                            self._touched(str(message.get("reaction") or ""))
            except Exception:
                pass
            self._stop.wait(RETRY_S)

    def _touched(self, reaction: str) -> None:
        if reaction not in _TOUCHED:
            return
        now = time.monotonic()
        self._touch, self._touch_at = _TOUCHED[reaction], now
        if reaction not in _LINES or now - self._line_at < _LINE_EVERY_S or self._notify is None:
            return
        self._line_at = now
        from core.variety import pick
        try:
            self._notify(pick(f"body_{reaction}", _LINES[reaction]))
        except Exception as exc:
            print(f"[ERIS] Body line failed: {exc}")


# ── the one body of this ERIS ──

_body: Optional[Body] = None
_hwnd = 0


def _launcher() -> Optional[Path]:
    path = str(_cfg().get("body_path") or "").strip()
    cmd = Path(path) / "Eris-Desktop.cmd" if path else None
    return cmd if cmd and _WINDOWS and cmd.is_file() else None


def installed() -> bool:
    """There is a body on this PC."""
    return _launcher() is not None


def chosen() -> bool:
    """The owner picked the body, floating or inside the main window, and it is on this PC."""
    cfg = _cfg()
    return "body" in (cfg.get("floating_visual"), cfg.get("central_visual")) and installed()


def window() -> int:
    """The handle of the body's window, or 0. It is the only Godot window that owns the link's port."""
    if _body is None or not _body.online or not _WINDOWS:
        return 0
    global _hwnd
    import ctypes
    user32 = ctypes.windll.user32
    if _hwnd and user32.IsWindow(ctypes.c_void_p(_hwnd)):
        return _hwnd
    _hwnd = 0
    import psutil
    try:
        pid = next((c.pid for c in psutil.net_connections("tcp4")
                    if c.laddr and c.laddr.port == PORT and c.status == psutil.CONN_LISTEN), 0)
    except psutil.Error:
        pid = 0
    if not pid:
        return 0
    from ctypes import wintypes

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(hwnd, _):
        global _hwnd
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(owner))
        name = ctypes.create_unicode_buffer(32)
        user32.GetClassNameW(ctypes.c_void_p(hwnd), name, 32)
        if owner.value == pid and name.value == "Engine" and user32.IsWindowVisible(ctypes.c_void_p(hwnd)):
            _hwnd = int(hwnd)
            return False
        return True

    user32.EnumWindows(look, 0)
    return _hwnd


def _open() -> bool:
    import socket
    try:
        socket.create_connection(("127.0.0.1", PORT), timeout=0.5).close()
        return True
    except OSError:
        return False


def launch() -> bool:
    """Open the body unless it is already open. False when it is not on this PC."""
    cmd = _launcher()
    if cmd is None:
        return False
    if not _open():
        subprocess.Popen(["cmd.exe", "/c", str(cmd)], cwd=str(cmd.parent),
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return True


def close() -> bool:
    """Ask the body's window to close (never a forced kill: it saves on the way out)."""
    cmd = _launcher()
    if cmd is None:
        return False
    import psutil
    closed = False
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        line = " ".join(proc.info["cmdline"] or [])
        if "godot" in (proc.info["name"] or "").lower() and str(cmd.parent) in line and "desk.tscn" in line:
            subprocess.run(["taskkill", "/PID", str(proc.info["pid"])], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            closed = True
    return closed


def get() -> Optional[Body]:
    return _body


def start(notify: Callable[[str], None], on_link: Callable[[bool], None]) -> Optional[Body]:
    """Open the body and link to it, when the owner chose it."""
    global _body
    if not chosen():
        return None
    if _body is None:
        _body = Body()
        _body.set_notifier(notify)
        _body.on_link(on_link)
        _body.start()
    launch()
    return _body


def stop() -> None:
    """Back to the orb: unlink and close the body."""
    global _body
    if _body is not None:
        _body.stop()
        _body = None
        close()


def online() -> bool:
    return _body is not None and _body.online


def on_state(state: str) -> None:
    if _body is not None:
        _body.on_state(state)


def show_emotion(name: str) -> bool:
    """Put an emotion of her drawn face on the body. False when there is no body to show it."""
    if not online():
        return False
    _body.hold_mood(_FEELINGS.get(name, "neutral"))
    return True


def saying(text: str) -> None:
    if _body is not None:
        _body.saying(text)


def voice(pcm: bytes, rate: int = 24000, delay: float = 0.0) -> None:
    """Never raises: a lip problem must not cost her voice."""
    if _body is not None:
        try:
            _body.voice(pcm, rate, delay)
        except Exception as exc:
            print(f"[ERIS] Lips failed: {type(exc).__name__}: {exc}")


def hush() -> None:
    if _body is not None:
        _body.hush()


def note() -> str:
    return _body.note() if _body is not None else ""
