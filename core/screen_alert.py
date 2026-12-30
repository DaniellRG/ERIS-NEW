"""'Avisame cuando…': watch the screen until something happens, then tell the owner.

Each watch is a daemon thread that grabs the primary screen every ``interval``
seconds and, only when the picture changed (or every ``FORCE_CHECK_S``), asks
the LOCAL vision model (``core.local_vision``, never the Gemini quota) whether
the owner's condition holds. A yes is confirmed by a second look a moment later;
then she tells him once (voice and log through the notifier the runtime sets,
plus Telegram when he has been away from the PC) and the watch ends. After
``minutes`` or repeated failures she says she stopped. Nothing is clicked or
typed and no screenshot is saved. Idea: Capri desktop's Lookout.
"""
from __future__ import annotations

import base64
import io
import json
import re
import threading
import time
import uuid
from typing import Callable, Optional

MAX_WATCHES = 3
DEFAULT_INTERVAL = 20.0
MIN_INTERVAL = 10.0
MAX_INTERVAL = 600.0
DEFAULT_MINUTES = 60
MAX_MINUTES = 240
MINUTE = 60.0              # seconds in a minute (tests shorten it)
FORCE_CHECK_S = 180.0      # ask the model at least this often, even if nothing moved
CONFIRM_DELAY = 3.0        # a yes is looked at again after this long
MAX_FAILURES = 3           # consecutive model or screenshot failures before giving up
THUMB = (160, 90)          # grayscale thumbnail compared between grabs
PIXEL_DELTA = 24           # a thumbnail pixel this much brighter/darker changed
CHANGED_PIXELS = 3         # this many changed pixels make a new picture

_LOCK = threading.Lock()
_watches: dict = {}
_notifier: Optional[Callable[[str], None]] = None


def set_notifier(fn: Optional[Callable[[str], None]]) -> None:
    """The runtime's way to tell the owner something (voice + log)."""
    global _notifier
    _notifier = fn


def _notify(text: str) -> None:
    fn = _notifier
    try:
        if fn is not None:
            fn(text)
        else:
            print(f"[ERIS] {text}")
    except Exception as exc:
        print(f"[ERIS] Screen alert could not speak: {exc}")
    try:  # he left the PC: the phone gets it too
        from core import presence
        if presence.system_idle_seconds() >= 300:
            from core import telegram_channel
            telegram_channel.notify(text)
    except Exception:
        pass


def grab_screen() -> tuple:
    """(grayscale thumbnail bytes, 1280 px JPEG as base64) of the primary screen."""
    from PIL import ImageGrab
    image = ImageGrab.grab()
    thumb = image.convert("L").resize(THUMB).tobytes()
    image.thumbnail((1280, 1280))
    buf = io.BytesIO()
    image.convert("RGB").save(buf, format="JPEG", quality=80)
    return thumb, base64.b64encode(buf.getvalue()).decode("ascii")


def _changed(before: Optional[bytes], after: bytes) -> bool:
    if before is None or len(before) != len(after):
        return True
    moved = 0
    for a, b in zip(before, after):
        if abs(a - b) >= PIXEL_DELTA:
            moved += 1
            if moved >= CHANGED_PIXELS:
                return True
    return False


_JSON = re.compile(r"\{.*\}", re.S)


def parse_answer(text: str) -> tuple:
    """(holds: True/False/None, detail) from the model's JSON answer."""
    match = _JSON.search(text or "")
    if not match:
        return None, ""
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None, ""
    holds = data.get("cumple")
    if not isinstance(holds, bool):
        return None, ""
    return holds, str(data.get("detalle") or "")[:200]


def judge_screen(condition: str, jpeg_b64: str) -> tuple:
    """Ask the local vision model; (holds, detail), or (None, why it failed)."""
    from core import local_vision
    prompt = (
        "Mirá esta captura de la pantalla de la PC. Condición que el dueño quiere saber: "
        f"«{condition}». ¿Se cumple AHORA según lo que se ve? Si no se ve claro, es false. "
        'Respondé solo JSON: {"cumple": true o false, "detalle": "qué ves, en pocas palabras"}')
    answer, why = local_vision.ask([{"text": prompt}, {"inline_data": {"data": jpeg_b64}}],
                                   json_mode=True)
    if answer is None:
        return None, why or "el modelo local no respondió"
    holds, detail = parse_answer(answer)
    if holds is None:
        return None, "el modelo local no respondió con sí o no"
    return holds, detail


class _Watch:
    def __init__(self, condition, interval, minutes, grab, judge):
        self.id = uuid.uuid4().hex[:6]
        self.condition = condition
        self.interval = interval
        self.minutes = minutes
        self.grab = grab
        self.judge = judge
        self.started = time.time()
        self.stop = threading.Event()
        self.checks = 0
        self.thread = threading.Thread(target=self._run, daemon=True,
                                       name=f"eris-screen-alert-{self.id}")

    def info(self) -> dict:
        return {"id": self.id, "condition": self.condition, "interval": self.interval,
                "minutes": self.minutes, "checks": self.checks, "status": "watching",
                "since": self.started}

    def _look(self):
        _, jpeg = self.grab()
        self.checks += 1
        return self.judge(self.condition, jpeg)

    def _run(self) -> None:
        deadline = self.started + self.minutes * MINUTE
        last_thumb, last_ask, failures = None, 0.0, 0
        try:
            while not self.stop.is_set():
                if time.time() >= deadline:
                    _notify(f"Dejé de mirar si «{self.condition}»: pasaron {self.minutes} "
                            "minutos y no lo vi.")
                    return
                try:
                    thumb, jpeg = self.grab()
                except Exception as exc:
                    failures += 1
                    if failures >= MAX_FAILURES:
                        _notify(f"Dejé de mirar si «{self.condition}»: no puedo sacar "
                                f"captura de la pantalla ({exc}).")
                        return
                    self.stop.wait(self.interval)
                    continue
                now = time.time()
                if _changed(last_thumb, thumb) or now - last_ask >= FORCE_CHECK_S:
                    last_thumb, last_ask = thumb, now
                    self.checks += 1
                    holds, detail = self.judge(self.condition, jpeg)
                    if holds is None:
                        last_thumb = None  # ask again next time, even if nothing moved
                        failures += 1
                        if failures >= MAX_FAILURES:
                            _notify(f"Dejé de mirar si «{self.condition}»: {detail}.")
                            return
                    else:
                        failures = 0
                        if holds and self._confirmed():
                            extra = f" ({detail})" if detail else ""
                            _notify(f"¡Ya está! «{self.condition}»{extra}.")
                            return
                self.stop.wait(self.interval)
        finally:
            with _LOCK:
                _watches.pop(self.id, None)

    def _confirmed(self) -> bool:
        if self.stop.wait(CONFIRM_DELAY):
            return False
        try:
            holds, _ = self._look()
        except Exception:
            return False
        return holds is True


def start(condition: str, interval: Optional[float] = None, minutes: Optional[float] = None,
          *, grab: Optional[Callable] = None, judge: Optional[Callable] = None) -> dict:
    """Start watching for ``condition``; returns the watch, or ``status: refused``."""
    condition = " ".join(str(condition or "").split())[:200]
    if not condition:
        return {"status": "refused", "why": "empty"}
    try:
        interval = float(interval) if interval else DEFAULT_INTERVAL
    except (TypeError, ValueError):
        interval = DEFAULT_INTERVAL
    try:
        minutes = int(minutes) if minutes else DEFAULT_MINUTES
    except (TypeError, ValueError):
        minutes = DEFAULT_MINUTES
    interval = min(MAX_INTERVAL, max(MIN_INTERVAL, interval))
    minutes = min(MAX_MINUTES, max(1, minutes))
    with _LOCK:
        if len(_watches) >= MAX_WATCHES:
            return {"status": "refused", "why": "too_many"}
        watch = _Watch(condition, interval, minutes,
                       grab or (lambda: grab_screen()), judge or (lambda c, j: judge_screen(c, j)))
        _watches[watch.id] = watch
    watch.thread.start()
    return watch.info()


def list_watches() -> list:
    with _LOCK:
        return [w.info() for w in _watches.values()]


def cancel(watch_id: str) -> bool:
    """Stop one watch by id, or every watch with ``all``; silent."""
    with _LOCK:
        targets = list(_watches.values()) if watch_id == "all" else (
            [_watches[watch_id]] if watch_id in _watches else [])
        for w in targets:
            _watches.pop(w.id, None)
    for w in targets:
        w.stop.set()
    return bool(targets)
