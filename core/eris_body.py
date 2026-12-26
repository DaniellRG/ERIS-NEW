"""Her pixel-art body: a separate Godot program that ERIS drives over a local WebSocket.

The body (`body_path` in the config) lives on the desktop by itself: it breathes,
strolls and reacts to the mouse. This module sends what ERIS decides: the lips
follow the voice being played, the face follows her state, and the tool
``eris_body`` asks for gestures. The body may be closed at any moment; then every
call here does nothing and the link comes back alone.

One thread owns the orders and another one listens for touches. The body's limits
(chest and skirt are always refused) live in the body and no order skips them.
"""
import atexit
import itertools
import json
import os
import re
import subprocess
import threading
import time
import unicodedata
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
_TOUCH_FACE_S = 8.0      # her face stays with a touch this long
_COUNT_S = 1800.0        # touches she counts in her turn note
_LINE_EVERY_S = 6.0      # between two spoken answers to touches
_SAME_LINE_S = 25.0      # ... and between two to the same kind of touch
_ANSWER_S = 0.6          # the body tells about a click sooner than this
_GESTURE_WAIT_S = 4.0    # a gesture of her own that could not start by then is dropped
_TRUST_EVERY_S = 60.0    # his words move her trust at most this often
_THINK_AFTER_S = 4.0     # a turn this long gets the thinking pose; before, only her face thinks
_WORK_AFTER_S = 2.5      # tools running this long get the chair and the laptop
_CHEER_AFTER_S = 10.0    # a job shorter than this is not celebrated
_CHEER_WAIT_S = 3.0      # her voice starts before this; she jumps when she is done talking
_BELLY = (0.38, 0.62, 0.36, 0.46)  # left, right, top, bottom of it in her window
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
    "guard": ("Ey, las manos quietas.", "Epa, ahí no.", "Tranquilo, eh. Eso no."),
    "hold": ("¡Ey, la pollera no!", "Con la pollera no se juega.", "¡Soltá, atrevido!"),
    "dodge": ("Ni lo sueñes.", "Fallaste.", "Muy lento, eh. Y no se toca."),
    "poke": ("¿Sí? Decime.", "¿Qué pasa?", "Acá estoy, ¿qué necesitás?"),
    "tickle": ("¡Ja, me hacés cosquillas!", "¡Ey, la panza no, que me río!", "Pará, que tengo cosquillas."),
}
_TOUCHED = {
    "pat": "te acarició la cabeza y te gustó", "shy": "te acarició la cabeza y te dio vergüenza",
    "shoo": "te molestó tanto que te enojaste", "guard": "te tocó donde no y te cubriste",
    "hold": "te tocó la pollera y te la agarraste", "dodge": "insistió donde no y lo esquivaste",
    "sign": "insistió donde no y le mostraste el cartel de NO",
    "lifted": "te levantó y te asustaste", "carried": "te llevó en brazos, tranquila",
    "poke": "te tocó un brazo o una pierna para llamarte", "tickle": "te hizo cosquillas en la panza",
}
_TOUCH_FACE = {
    "pat": "smile", "shy": "smile", "carried": "smile", "poke": "smile", "tickle": "smile",
    "shoo": "angry", "guard": "angry", "hold": "angry", "dodge": "angry", "sign": "angry",
}

# Spanish name -> (the body's gesture, how she tells it). Being lifted, carried or seated on a
# window is not here: only he can cause it. A drawing added later works by its own name.
GESTURES = {
    "paz": ("peace", "hice la seña de la paz"), "saludar": ("wave", "te saludé con la mano"),
    "sentarse": ("sit", "me senté"), "arrodillarse": ("kneel", "me arrodillé"),
    "agacharse": ("squat", "me agaché"), "estirarse": ("stretch", "me estiré"),
    "bostezar": ("yawn", "bostecé"), "senalar": ("point", "señalé"),
    "cruzar_brazos": ("cross", "me crucé de brazos"), "pelo": ("hair", "me acomodé el pelo"),
    "pollera": ("skirt", "me acomodé la pollera"), "pensativa": ("chin", "me apoyé el mentón en las manos"),
    "timida": ("shy", "me puse tímida"), "mimo": ("pat", "puse cara de que me hacen un mimo"),
    "cartel_no": ("sign", "saqué el cartel de NO"), "espantar": ("shoo", "espanté con la mano, enojada"),
    "frenar": ("guard", "te frené con la mano"), "esquivar": ("dodge", "me corrí para esquivarte"),
    "sujetar_pollera": ("hold", "me sujeté la pollera"), "festejar": ("joy", "salté de alegría"),
    # Long poses: they stay until she is told to stop, he talks to her or their time is up.
    "leer": ("read", "me puse las gafas y me senté a leer"), "musica": ("music", "me puse los auriculares"),
    "pensar": ("think", "me puse a pensar con la mano en el mentón"),
    "trabajar": ("work", "saqué la silla y la laptop"), "silla": ("chair", "me senté en la silla, pensativa"),
    "elegante": ("elegant", "me senté con las piernas cruzadas"),
    "esperar_sentada": ("waitsit", "me senté a esperar"), "esperar": ("wait", "me quedé esperando de pie"),
    "acostarse": ("lounge", "me acosté boca abajo"), "cuclillas": ("crouch", "me puse en cuclillas"),
}
DOING = {
    "read": "leyendo un libro", "music": "escuchando música", "think": "pensando", "work": "trabajando en la laptop",
    "chair": "sentada en la silla, pensativa", "elegant": "sentada con las piernas cruzadas",
    "waitsit": "esperando sentada", "wait": "esperando de pie", "lounge": "acostada boca abajo",
    "crouch": "en cuclillas, dibujando en el piso",
}

# What his words do to her at once, before the answer: (pattern, gesture, face, trust).
# Only short messages said to her; the text comes in lower case and without accents.
_SOFT = r"(?:hermos|lind|precios|divin|bell|tiern|dulce|geni|buen|la mejor|increible|bonit)"
_WORDS = [(re.compile(pattern), gesture, face, trust) for pattern, gesture, face, trust in (
    (r"\bte (?:odio|detesto)\b", "", "sad", -1),
    (r"\b(?:sos|eres) (?:una? |muy |re |tan |bien |medio )*(?:tont|estupid|idiota|inutil|fea\b|bob|mal[ao]\b|pesad)",
     "", "angry", -1),
    (r"\bte (?:amo|adoro|extran\w+)\b|\bte quiero(?! \w+[aei]r(?:te|me|lo|la|le|nos)?\b)", "shy", "", 1),
    (rf"\b(?:sos|eres|estas) (?:una? |muy |re |tan |bien |mi )*{_SOFT}", "shy", "", 1),
    (rf"\bque {_SOFT}\w* (?:sos|eres|estas)\b", "shy", "", 1),
    (r"\bbuenas noches\b|\bme voy a dormir\b|\ba dormir\b", "yawn", "", 0),
    (r"^(?:chau|adios|nos vemos|hasta (?:luego|manana|pronto))\b", "wave", "", 0),
    (r"\b(?:gracias|genia|bien hecho|te felicito)\b", "", "smile", 1),
    (r"^(?:hola|holi\w*|buenas|buen dia|buenos dias|hey|ey)\b", "wave", "", 0),
)]
_MAX_WORDS = 10
_HELD = ("fidget_perch", "fidget_lifted", "fidget_carried")  # only he puts her there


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


def _feel_touch(reaction: str) -> None:
    try:
        from core.emotional_core import appraise_touch
        appraise_touch(reaction)
    except Exception as exc:
        print(f"[ERIS] Touch feeling failed: {type(exc).__name__}: {exc}")


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def _answer_to(text: str) -> tuple:
    """(gesture, face, trust) for what he just said to her, or ``("", "", 0)``."""
    said = re.sub(r"^(?:(?:hola|ey|hey) )?eris ", lambda m: m.group().replace("eris ", ""), _plain(text))
    if not said or len(said.split()) > _MAX_WORDS:
        return "", "", 0
    for pattern, gesture, face, trust in _WORDS:
        found = pattern.search(said)
        if found and not re.search(r"\bno (?:\w+ )?$", said[:found.start()]):
            return gesture, face, trust
    return "", "", 0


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

    def __init__(self, cmd: str, fields: dict, until: float, own: bool = False):
        self.cmd, self.fields, self.until = cmd, fields, until
        self.own = own  # hers, not asked for: dropped rather than covering her lips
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
        self._touches: deque = deque(maxlen=60)  # (time, reaction)
        self._line_at = -_SAME_LINE_S
        self._said_at: dict = {}
        self._trust_at = -_TRUST_EVERY_S
        self._turn_at = 0.0             # when the turn she is answering began, or 0
        self._tool_at = 0.0             # when its first tool began
        self._proved = False            # a tool proved the job was done
        self._posed = False             # this turn is about her body: no pose of its own
        self._phase, self._next_phase = "", 0.0
        self._cheer_at = 0.0
        self._attend = False            # he spoke: put away what she was doing
        self._was = ""                  # ... and what it was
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

    def hold_mood(self, mood: str, seconds: float = _HOLD_MOOD_S) -> None:
        """A face he asked for or caused: kept that long, whatever she is doing."""
        with self._lock:
            self._held, self._held_until = mood, time.monotonic() + seconds
        self._wake.set()

    def heard(self, text: str) -> None:
        """He said something to her: a greeting, a compliment or an insult shows at once."""
        gesture, face, trust = _answer_to(text)
        if not self.online:
            return
        with self._lock:
            self._cheer_at = 0.0
            if not self._turn_at:
                self._was, self._attend = self.state.get("scene") or "", True
        self._wake.set()
        if not (gesture or face):
            return
        if face:
            self.hold_mood(face, _TOUCH_FACE_S)
        now = time.monotonic()
        with self._lock:
            if gesture in self.state.get("fidgets", ()):
                self._jobs.append(_Job("fidget", {"name": gesture}, now + _GESTURE_WAIT_S, own=True))
            if trust and now - self._trust_at >= _TRUST_EVERY_S:
                self._trust_at = now
                self._jobs.append(_Job("trust", {"add": trust}, now + _GESTURE_WAIT_S))
        self._wake.set()

    # A turn on the PC: she thinks, works while tools run, and celebrates a long job.

    def turn_started(self) -> None:
        with self._lock:
            self._turn_at, self._tool_at = time.monotonic(), 0.0
            self._proved = self._posed = False
            self._cheer_at = 0.0

    def tool_started(self, name: str) -> None:
        with self._lock:
            if name == "eris_body":
                self._posed, self._phase = True, ""  # what he asked her body to do stays
            elif self._turn_at and not self._tool_at:
                self._tool_at = time.monotonic()

    def finished(self, proved: bool) -> None:
        """The reply is ready; ``proved`` when a tool really did the job."""
        with self._lock:
            self._proved = bool(proved)

    def turn_ended(self) -> None:
        now = time.monotonic()
        with self._lock:
            if self._proved and not self._posed and self._tool_at and now - self._tool_at >= _CHEER_AFTER_S:
                self._cheer_at = now + _CHEER_WAIT_S
            self._turn_at = self._tool_at = 0.0
        self._wake.set()

    def rest(self) -> str:
        """Stand and look at him, from a walk or from a long pose."""
        self.order("state")
        if self.state.get("scene"):
            return self.order("stop")
        return self.end_walk()

    def new_gestures(self) -> list:
        """Poses the body has that this program has no Spanish name for."""
        known = {name for name, _ in GESTURES.values()}
        return [name for name in self.state.get("fidgets", ()) if name not in known]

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
        new = self.new_gestures()
        if new:
            line += f" Gestos nuevos que también podés hacer, por su nombre: {', '.join(new)}."
        if self._was in DOING:
            line += f" Cuando te habló estabas {DOING[self._was]}."
        now = time.monotonic()
        with self._lock:
            touches = list(self._touches)
        if touches and now - touches[-1][0] < _TOUCH_NOTE_S:
            at, last = touches[-1]
            times = sum(1 for t, reaction in touches if reaction == last and now - t < _COUNT_S)
            line += f" Hace {max(1, round((now - at) / 60))} min él {_TOUCHED[last]}"
            line += f" ({times} veces en la última media hora)." if times > 1 else "."
        trust = self.state.get("trust")
        if isinstance(trust, (int, float)):
            how = ("todavía te da vergüenza que te toque" if trust < 30 else
                   "sus mimos te gustan" if trust < 70 else "te sentís muy cerca de él")
            line += f" Tu confianza con él: {round(trust)} de 100, {how}."
        return line

    # ── the orders thread ──

    def _run(self) -> None:
        from websockets.sync.client import connect
        while not self._stop.is_set():
            try:
                with connect(self._url, open_timeout=3, close_timeout=1) as ws:
                    self.state = self._send(ws, "state").get("state", {})
                    self._mouth = 1.0  # a mouth left open by an earlier ERIS is closed
                    if self.state.get("scene") in ("think", "work"):  # ... and her work is put away
                        self._send(ws, "stop")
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
                self._phase = ""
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
            sent = self._listen_to_him(ws) or sent
            sent = self._show_phase(ws, now) or sent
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

    def _listen_to_him(self, ws) -> bool:
        """He spoke: a long pose of hers ends, because it hides her lips."""
        with self._lock:
            attend, self._attend = self._attend, False
        if not attend:
            return False
        if self._send(ws, "state").get("state", {}).get("scene"):
            self._send(ws, "stop")
        return True

    def _wanted_phase(self, now: float) -> str:
        with self._lock:
            if not self._turn_at or self._posed:
                return ""
            if self._ui_state == "SPEAKING" or self._levels:
                return self._phase  # never cover her lips
            if self._tool_at:
                return "working" if now - self._tool_at >= _WORK_AFTER_S else self._phase
            return "thinking" if now - self._turn_at >= _THINK_AFTER_S else ""

    def _show_phase(self, ws, now: float) -> bool:
        with self._lock:
            if self._cheer_at and now >= self._cheer_at and self._ui_state != "SPEAKING" and not self._levels:
                self._cheer_at = 0.0
                self._jobs.append(_Job("task", {"phase": "done"}, now, own=True))
        wanted = self._wanted_phase(now)
        if wanted == self._phase or now < self._next_phase:
            return False
        self._next_phase = now + _AGAIN_S
        if wanted and str(self._send(ws, "state").get("state", {}).get("animation", "")) in _HELD:
            return True  # in his hand, or sitting where he put her: she stays there
        if self._send(ws, "task", phase=wanted or "none").get("ok") or not wanted:
            with self._lock:
                self._phase = "" if self._posed else wanted
        return True

    def _run_job(self, ws, now: float) -> bool:
        with self._lock:
            job = self._jobs[0] if self._jobs else None
        if job is None or now < job.next_try:
            return False
        if job.own and self._levels:  # a pose hides the mouth, and she is already talking
            with self._lock:
                self._jobs.popleft()
            job.done.set()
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
                str(s.get("animation", "")) in _HELD:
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
                            self._touched(str(message.get("zone") or ""), str(message.get("reaction") or ""))
            except Exception:
                pass
            self._stop.wait(RETRY_S)

    def last_touch(self) -> float:
        with self._lock:
            return self._touches[-1][0] if self._touches else 0.0

    def _touched(self, zone: str, reaction: str) -> None:
        """The body already moved by itself; here she feels it, shows it and says something."""
        reaction = reaction or "poke"  # arms and legs have no drawing of their own
        print(f"[ERIS] Touch: {zone} -> {reaction}")
        if reaction not in _TOUCHED:
            return
        now = time.monotonic()
        with self._lock:
            self._touches.append((now, reaction))
        if reaction in _TOUCH_FACE:
            self.hold_mood(_TOUCH_FACE[reaction], _TOUCH_FACE_S)
        _feel_touch(reaction)
        if self._notify is None or now - self._line_at < _LINE_EVERY_S or \
                now - self._said_at.get(reaction, -_SAME_LINE_S) < _SAME_LINE_S:
            return
        self._line_at = self._said_at[reaction] = now
        from core.variety import pick
        try:
            self._notify(pick(f"body_{reaction}", _LINES[reaction]))
        except Exception as exc:
            print(f"[ERIS] Body line failed: {exc}")


# ── the one body of this ERIS ──

_body: Optional[Body] = None
_hwnd = 0
_float = True            # she is seen on the desktop, not only in the main window
_UNSEEN = 0x80000 | 0x20  # WS_EX_LAYERED | WS_EX_TRANSPARENT: no pixels there and clicks go through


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


def floating() -> bool:
    """The owner chose her body as the floating visual."""
    return _cfg().get("floating_visual") == "body"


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


def _user32():
    import ctypes
    return ctypes.windll.user32


def float_window(show: bool) -> None:
    """Show or hide her on the desktop. Hidden she goes on living: Windows still draws the copy in the main window."""
    global _float
    _float = bool(show)
    keep_float()


def keep_float() -> None:
    """Apply the last choice; a body that was opened again starts visible."""
    hwnd = window()
    if not hwnd:
        return
    try:
        user32 = _user32()
        # A window that answers nothing would make this one wait. IsHungAppWindow is no use
        # here: it says yes to a Godot window that is working.
        if not user32.SendMessageTimeoutW(hwnd, 0, 0, 0, 0, 300, None):
            return
        style = user32.GetWindowLongW(hwnd, -20)
        if _float and style & _UNSEEN:
            user32.SetLayeredWindowAttributes(hwnd, 0, 255, 2)
            user32.SetWindowLongW(hwnd, -20, style & ~_UNSEEN)
        elif not _float and style & _UNSEEN != _UNSEEN:
            user32.SetWindowLongW(hwnd, -20, style | _UNSEEN)
            user32.SetLayeredWindowAttributes(hwnd, 0, 0, 2)
    except Exception as exc:
        print(f"[ERIS] Body window: {type(exc).__name__}: {exc}")


def _post_click(x: float, y: float) -> bool:
    """Click the body's window at a fraction of its size, without moving the mouse."""
    hwnd = window()
    if not hwnd:
        return False
    import ctypes
    from ctypes import wintypes
    user32, box = ctypes.windll.user32, wintypes.RECT()
    if not user32.GetClientRect(ctypes.c_void_p(hwnd), ctypes.byref(box)):
        return False
    at = (int(y * box.bottom) << 16) | int(x * box.right)
    # Down and up together: a press that lasts would pick her up and carry her to the real mouse.
    return bool(user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0201, 1, at)
                and user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0202, 0, at))


def click(x: float, y: float) -> None:
    """He clicked her copy in the main window: the body answers as if he had clicked her.

    The body decides (its limits included). It says nothing about a short click on the
    belly, so an unanswered one there is a tickle.
    """
    body = _body
    since = time.monotonic()
    if body is None or not _post_click(x, y):
        return
    left, right, top, bottom = _BELLY
    if left <= x <= right and top <= y <= bottom:
        def later():
            if body.last_touch() < since:
                body._touched("belly", "tickle")
        timer = threading.Timer(_ANSWER_S, later)
        timer.daemon = True
        timer.start()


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
        atexit.register(float_window, True)  # without ERIS nobody else could show her again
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


def heard(text: str) -> None:
    """His words, as soon as they arrive. Never raises into a turn."""
    if _body is not None:
        try:
            _body.heard(text)
        except Exception as exc:
            print(f"[ERIS] Gesture failed: {type(exc).__name__}: {exc}")


def _tell(what: str, *args) -> None:
    """Something about the turn, for her body. Never raises into it."""
    if _body is not None:
        try:
            getattr(_body, what)(*args)
        except Exception as exc:
            print(f"[ERIS] Body {what} failed: {type(exc).__name__}: {exc}")


def turn_started() -> None:
    _tell("turn_started")


def tool_started(name: str) -> None:
    _tell("tool_started", name)


def finished(proved: bool) -> None:
    _tell("finished", proved)


def turn_ended() -> None:
    _tell("turn_ended")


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
