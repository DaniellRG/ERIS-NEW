"""Her mind over her body: ERIS decides what it does, knows it and looks at herself.

The body (`core.eris_body`) no longer moves on its own. While nobody needs her, this
decides the next moves: every few minutes she looks at a picture of herself and a local
model (never the Gemini quota) writes a short plan, what to do, how long and why, from
how she feels, the hour and what he is doing. Without a model she picks from what she
feels. The last moves with their reasons, and how she saw herself, go in her turn note,
so she can answer why she did something.

In a reply she may add `[CUERPO: move]`; `split` takes it out before anyone reads it.
"""
import base64
import ctypes
import io
import json
import os
import random
import re
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from core import eris_body as eb

SELF_PATH = Path(__file__).resolve().parent.parent / "memory" / "body_self.json"
_AFTER_HIM_S = 12.0        # after a turn or a touch, before going back to her own things
_PLAN_EVERY_S = 600.0      # the model is asked at most this often
_PAUSE_S = (8.0, 25.0)     # standing still between two moves
_ROOM_GB = 12.0             # memory Windows must have left: the model takes about 8
_AWAY_S = 300.0            # no mouse or keyboard: he is not there
_STEPS = 8
_OFFERED = 24              # moves offered for one plan: another handful each time
_NOTE_ACTS = 3
_LASTS = {"pose": (30, 180, 60), "emotion": (3, 8, 4), "face": (10, 60, 20),  # least, most, usual
          "look": (5, 40, 12), "walk": (2, 6, 3), "gesture": (0, 0, 0)}
# Answers to a touch, and working on something: those are never for show.
_NOT_FOR_SHOW = {"mimo", "cartel_no", "espantar", "frenar", "esquivar", "sujetar_pollera", "trabajar", "normal"}
# Shown only when she really feels that way.
_STRONG = {"llanto": "sad", "triste": "sad", "furia": "angry", "enojada": "angry", "susto": ""}

# The model sometimes writes *[Risa]* instead of [CUERPO: risa]: that counts when it names a move.
_TAG = re.compile(r"[*_]*\[\s*(CUERPO\s*:)?\s*([^\]\n]{2,60})\][*_]*", re.IGNORECASE)
_NAMES = {name for table in (eb.EMOTIONS, eb.GESTURES, eb.FACES, eb.LOOKS) for name in table}
_ONLY_TAG = ("Mirá.", "Ahí va.", "Para vos.", "Así.")

# Without a model: (move, why) by what she feels.
_ALWAYS = (("mirar_mouse", "me dio curiosidad lo que hacés"), ("mirarlo", "quería verte"),
           ("estirarse", "estuve mucho parada"), ("pelo", "me quería acomodar el pelo"),
           ("caminar_derecha", "quería moverme un poco"), ("caminar_izquierda", "quería cambiar de lugar"),
           ("leer", "tenía ganas de leer un rato"), ("musica", "tenía ganas de escuchar música"),
           ("elegante", "quería sentarme un rato"), ("mirar_arriba", "me quedé pensando"))
_BY_FEELING = {
    "smile": (("sonrisa", "estoy contenta"), ("paz", "me siento bien"), ("entusiasmo", "tengo energía"),
              ("risa", "me acordé de algo gracioso"), ("orgullo", "me sentí orgullosa de mí")),
    "sad": (("triste", "estoy un poco triste"), ("puchero", "estoy sensible"), ("mirar_abajo", "estoy bajoneada"),
            ("cuclillas", "quería estar chiquita un rato")),
    "angry": (("cruzar_brazos", "estoy molesta"), ("enojada", "algo me dio bronca"), ("puchero", "sigo enojada")),
    "thinking": (("pensar", "le estoy dando vueltas a algo"), ("pensativa", "me quedé pensando"),
                 ("confusion", "algo no me cierra")),
}
_NIGHT = (("bostezar", "ya es tarde"), ("sueno", "tengo sueño"), ("acostarse", "quería descansar"))
_ALONE = (("leer", "no estabas y me puse a leer"), ("musica", "no estabas y me puse música"),
          ("acostarse", "te esperaba acostada"), ("silla", "te esperaba sentada"),
          ("esperar_sentada", "te estaba esperando"), ("sueno", "me aburrí y me dio sueño"))

_ASK = """Sos Eris. Tenés un cuerpo de pixel art que vive en el escritorio de tu persona y lo controlás vos sola: \
nada se mueve si no lo decidís. La imagen es tu cuerpo ahora mismo, como en un espejo (el fondo no existe).
{now}
{recent}
Elegí {steps} movimientos para los próximos minutos SOLO de esta lista: {moves}.
Que tengan sentido entre ellos y con lo que sentís, distintos entre sí, y que no sean todos quietos.
Los motivos son simples y del momento: ganas, curiosidad, cansancio, alegría, la hora o lo que hace tu persona. \
No inventes recuerdos ni cosas que pasaron, y nada de drama.
Contestá solo JSON: {{"me_veo": "una frase en primera persona: cómo te ves, tu pelo, tu ropa, tu pose y tu cara", \
"plan": [{{"que": "nombre de la lista", "segundos": número de 5 a 180, "porque": "motivo de 3 a 8 palabras, en primera persona y en pasado"}}]}}"""
_MIRROR = ("Sos Eris y esta imagen es tu cuerpo de pixel art en este momento, como en un espejo (el fondo no existe). "
           "Contá en primera persona, en español rioplatense y en dos frases, cómo te ves: pelo, ojos, ropa, pose y cara. "
           "Solo lo que se ve.")


def _enabled() -> bool:
    return eb._cfg().get("body_mind_enabled", True) is not False


def _idle_seconds() -> float:
    from core.presence import system_idle_seconds
    return system_idle_seconds()


def _playing() -> bool:
    from core import game_mode
    return game_mode.active()


def _room() -> bool:
    """Whether the local model fits. With no memory left Windows refuses other things (a Discord call, her voice)."""
    if os.name != "nt":
        return True
    status = (ctypes.c_uint64 * 8)()
    ctypes.cast(status, ctypes.POINTER(ctypes.c_uint32))[0] = 64
    return not ctypes.windll.kernel32.GlobalMemoryStatusEx(status) or status[4] >= _ROOM_GB * 2 ** 30


def _his_activity() -> str:
    try:
        from core import observer
        front = observer.get_foreground() or {}
        return observer.classify(front.get("proc", ""), front.get("title", ""))["label"]
    except Exception:
        return ""


def _ask(prompt: str, picture: str, json_mode: bool = True) -> tuple:
    from core import local_vision
    parts = [{"text": prompt}, {"inline_data": {"mime_type": "image/png", "data": picture}}]
    return local_vision.ask(parts, json_mode=json_mode, temperature=0.6 if json_mode else 0.2)


def _picture() -> str:
    """Her body right now as a base64 PNG, or "". Windows draws it even while the desktop one is unseen."""
    hwnd = eb.window()
    if not hwnd:
        return ""
    try:
        from ctypes import wintypes

        from PIL import Image
        user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")  # own copies: argtypes stay private
        handle, integer = ctypes.c_void_p, ctypes.c_int
        for call, result, args in (
                (user32.GetDC, handle, [handle]), (user32.ReleaseDC, integer, [handle, handle]),
                (user32.GetClientRect, integer, [handle, handle]), (user32.PrintWindow, integer, [handle, handle, wintypes.UINT]),
                (gdi32.CreateCompatibleDC, handle, [handle]), (gdi32.DeleteDC, integer, [handle]),
                (gdi32.CreateCompatibleBitmap, handle, [handle, integer, integer]),
                (gdi32.SelectObject, handle, [handle, handle]), (gdi32.DeleteObject, integer, [handle]),
                (gdi32.GetDIBits, integer, [handle, handle, wintypes.UINT, wintypes.UINT, handle, handle, wintypes.UINT])):
            call.restype, call.argtypes = result, args
        box = wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(box))
        width, height = box.right, box.bottom
        if width <= 0 or height <= 0:
            return ""
        screen = user32.GetDC(None)
        memory = gdi32.CreateCompatibleDC(screen)
        bitmap = gdi32.CreateCompatibleBitmap(screen, width, height)
        try:
            before = gdi32.SelectObject(memory, bitmap)
            drawn = user32.PrintWindow(hwnd, memory, 3)  # client area, as the compositor has it
            gdi32.SelectObject(memory, before)
            header = (ctypes.c_int32 * 10)(40, width, -height, 1 | 32 << 16)
            pixels = ctypes.create_string_buffer(width * height * 4)
            if not drawn or not gdi32.GetDIBits(memory, bitmap, 0, height, pixels, header, 0):
                return ""
        finally:
            gdi32.DeleteObject(bitmap)
            gdi32.DeleteDC(memory)
            user32.ReleaseDC(None, screen)
        image = Image.frombuffer("RGB", (width, height), pixels, "raw", "BGRX", 0, 1)
        if not image.getbbox():
            return ""  # all black: nothing was drawn
        out = io.BytesIO()
        image.save(out, "PNG")
        return base64.b64encode(out.getvalue()).decode("ascii")
    except Exception as exc:
        print(f"[ERIS] Mirror failed: {type(exc).__name__}: {exc}")
        return ""


def _offer(body, avoid: list) -> list:
    """The moves she may choose from now: drawn, not just done, and another handful each time."""
    feeling = eb._feeling()
    moves = [name for name in body.moves() if name not in _NOT_FOR_SHOW and name not in avoid
             and _STRONG.get(name, feeling) == feeling]
    return random.sample(moves, min(_OFFERED, len(moves)))


def split(reply: str) -> tuple:
    """(moves, the reply without her body tags)."""
    text = reply or ""
    moves = []

    def take(found):
        if not found[1] and eb.key(found[2]) not in _NAMES:
            return found[0]
        moves.append(found[2].strip())
        return " "

    clean = _TAG.sub(take, text)
    if not moves:
        return [], text
    clean = re.sub(r"[ \t]+([.,!?;:])", r"\1", clean)
    clean = re.sub(r"[ \t]{2,}", " ", clean).strip()
    if not clean:
        from core import variety
        clean = variety.pick("body_mind.only_tag", _ONLY_TAG)
    return moves, clean


def _ago(seconds: float) -> str:
    return "recién" if seconds < 90 else f"hace {round(seconds / 60)} min" if seconds < 5400 else \
        f"hace {round(seconds / 3600)} h"


class Mind:
    def __init__(self, body):
        self.body = body
        self._plan: deque = deque()           # (move, seconds, why)
        self._acts: deque = deque(maxlen=12)  # (wall time, move, why)
        self._next = 0.0
        self._thought_at = -_PLAN_EVERY_S
        self._stop = threading.Event()
        try:
            self._saw = json.loads(SELF_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._saw = {}
        if not isinstance(self._saw, dict):
            self._saw = {}

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True, name="eris-body-mind").start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(1.0):
            try:
                self.tick(time.monotonic())
            except Exception as exc:
                print(f"[ERIS] Body mind: {type(exc).__name__}: {exc}")
                self._stop.wait(30)

    def tick(self, now: float) -> None:
        """One look at whether it is time for her next move."""
        if not self.body.at_ease():
            self._next = max(self._next, now + _AFTER_HIM_S)
            return
        if now < self._next or not _enabled():
            return
        from core import focus_mode
        if focus_mode.quiet():
            return  # he is working: she reads next to him (core.focus_mode)
        away = _idle_seconds() > _AWAY_S
        self._think_if_due(now, away)
        if not self.body.at_ease():
            return  # he spoke while she was deciding
        move, seconds, why = self._plan.popleft() if self._plan else self._improvise(away)
        if self.body.do(move, seconds, own=True):
            self._next = now + 3
            return
        with self.body._lock:
            self._acts.append((time.time(), move, why))
        print(f"[ERIS] Body: {move} ({why})")
        self._next = now + seconds + random.uniform(*_PAUSE_S)

    def _recent(self, count: int) -> list:
        with self.body._lock:
            return list(self._acts)[-count:]

    def _improvise(self, away: bool) -> tuple:
        hour = datetime.now().hour
        pool = list(_ALONE if away else _ALWAYS + _BY_FEELING.get(eb._feeling(), ()) * 2)
        if hour < 6 or hour >= 23:
            pool += _NIGHT
        known, last = self.body.moves(), {act[1] for act in self._recent(6 if not away else 3)}
        pool = [p for p in pool if p[0] in known and p[0] not in last] or [("mirarlo", "quería verte")]
        move, why = random.choice(pool)
        least, most, usual = _LASTS[self.body.find(move)[0]]
        return move, (most if away else random.uniform(usual, most) if usual else 0), why

    def _think_if_due(self, now: float, away: bool) -> None:
        if self._plan or away or now - self._thought_at < _PLAN_EVERY_S or _playing() or not _room():
            return
        self._think(now)

    def _now(self) -> str:
        from core import emotional_core
        s = emotional_core.get_sentience()
        cause = f" por {s['cause']}" if s.get("cause") else ""
        doing = _his_activity()
        return (f"Te sentís {s['label']}{cause}. Son las {datetime.now():%H:%M}. "
                + (f"Tu persona está en la PC, {doing}." if doing else "Tu persona está en la PC."))

    def _think(self, now: float) -> None:
        """She looks at herself and plans her next moves."""
        self._thought_at = now
        recent = self._recent(5)
        offered = _offer(self.body, [act[1] for act in recent])
        picture = _picture()
        if not picture or not offered:
            return
        did = "Lo último que hiciste: " + ", ".join(f"{m} ({why})" for _, m, why in recent) + "." if recent else ""
        answer, problem = _ask(_ASK.format(now=self._now(), recent=did, steps=_STEPS, moves=", ".join(
            m.replace("_", " ") for m in offered)), picture)
        try:
            data = json.loads(answer or "")
            steps, saw = data["plan"], data.get("me_veo")
            steps = steps if isinstance(steps, list) else []
        except (ValueError, KeyError, TypeError, AttributeError):
            print(f"[ERIS] Body plan: none ({problem or 'unreadable answer'})")
            return
        if isinstance(saw, str) and len(saw.strip()) > 10:
            self._keep(saw)
        for step in steps[:_STEPS]:
            if not isinstance(step, dict):
                continue
            move, why = eb.key(step.get("que")), " ".join(str(step.get("porque") or "").split())[:120]
            if move not in offered or not why:
                continue
            least, most, usual = _LASTS[self.body.find(move)[0]]
            try:
                seconds = min(most, max(least, float(step.get("segundos") or usual)))
            except (TypeError, ValueError):
                seconds = usual
            self._plan.append((move, seconds, why.rstrip(".")))
        print(f"[ERIS] Body plan: {', '.join(p[0] for p in self._plan) or 'none'}")

    def _keep(self, saw: str) -> None:
        self._saw = {"look": " ".join(saw.split())[:400], "at": time.time()}
        try:
            SELF_PATH.parent.mkdir(parents=True, exist_ok=True)
            part = SELF_PATH.with_suffix(".part")
            part.write_text(json.dumps(self._saw, ensure_ascii=False), encoding="utf-8")
            os.replace(part, SELF_PATH)
        except OSError as exc:
            print(f"[ERIS] Self image not saved: {type(exc).__name__}")

    def mirror(self) -> str:
        """She looks at herself now. What she sees, or why she could not ("No pude...")."""
        picture = _picture()
        if not picture:
            return "No pude mirarme: mi cuerpo no se está dibujando."
        saw, problem = _ask(_MIRROR, picture, json_mode=False)
        if not saw:
            return f"No pude mirarme: {problem}"
        self._keep(saw)
        return f"Me miré: {self._saw['look']}"

    def note(self) -> str:
        """What she did by herself and how she saw herself, for her next turn."""
        now, parts = time.time(), []
        acts = self._recent(_NOTE_ACTS)
        if acts:
            parts.append("Lo último que hiciste con tu cuerpo porque quisiste: " + "; ".join(
                f"{move.replace('_', ' ')}, {_ago(now - at)} ({why})" for at, move, why in acts) + ". Si te pregunta qué hacías o por qué, contale eso, sin inventar otro motivo.")
        look, at = self._saw.get("look"), self._saw.get("at")
        if isinstance(look, str) and isinstance(at, (int, float)):
            parts.append(f"Así te viste en el espejo {_ago(now - at)}: «{look}»")
        return " ".join(parts)
