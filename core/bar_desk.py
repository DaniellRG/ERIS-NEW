"""What Eris's bar shows and does, without a window: music, weather, reminders, focus and tasks.

``Desk`` runs one thread while the bar is on the screen and hands ``facts()`` to it; the files,
the network and the programs of the PC are only touched there. The windows are in
``gui/widgets/eris_bar.py``.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

EVERY, WATCHING = 2.0, 1.0       # seconds between two looks: closed, and open
WEATHER_FOR, WEATHER_AGAIN = 1800.0, 300.0  # how long a weather is good, and the wait after a failure
_DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


def config() -> dict:
    try:
        from core.audio_config import get_config
        return get_config() or {}
    except Exception:
        return {}


def chosen() -> bool:
    """He picked the bar as the floating Eris."""
    return config().get("floating_visual") == "bar"


# ── music ────────────────────────────────────────────────────────────────────

def track():
    """What the bar is about: a song first, then anything that sounds, then what was left paused."""
    from core import music_watch
    tracks = music_watch.tracks()
    songs = [t for t in tracks if music_watch.is_music(t)]
    sounding = [t for t in songs + tracks if t.playing]
    return next(iter(sounding or songs), None)


def press(name: str, source: str) -> None:
    from core import music_watch, now_playing
    now_playing.command(name, source)
    music_watch.look_now()


def seek(seconds: float, source: str) -> None:
    from core import music_watch, now_playing
    now_playing.seek(seconds, source)
    music_watch.look_now()


# ── weather ──────────────────────────────────────────────────────────────────

_SKY = {  # wttr.in's codes, by the picture they get
    "sun": (113,), "cloud_sun": (116,), "cloud": (119, 122), "fog": (143, 248, 260),
    "storm": (200, 386, 389, 392, 395),
    "snow": (179, 182, 185, 227, 230, 281, 284, 311, 314, 317, 320, 323, 326, 329, 332, 335, 338, 350, 362,
             365, 368, 371, 374, 377),
}


def _sky(code: int) -> str:
    return next((name for name, codes in _SKY.items() if code in codes), "rain")


def _ask_weather(city: str) -> bytes:
    url = f"https://wttr.in/{urllib.parse.quote(city)}?format=j1&lang=es"
    request = urllib.request.Request(url, headers={"User-Agent": "curl/8.0"})
    with urllib.request.urlopen(request, timeout=8) as answer:
        return answer.read(200_000)


def read_weather(raw: bytes, city: str = "") -> dict:
    data = json.loads(raw.decode("utf-8"))
    data = data.get("data", data)  # the service answers in either shape
    now, today = data["current_condition"][0], data["weather"][0]
    place = city or data["nearest_area"][0]["areaName"][0]["value"]
    words = (now.get("lang_es") or now.get("weatherDesc") or [{"value": ""}])[0]["value"].strip()
    return {"now": int(now["temp_C"]), "high": int(today["maxtempC"]), "low": int(today["mintempC"]),
            "words": words[:1].upper() + words[1:], "sky": _sky(int(now["weatherCode"])), "city": place}


# ── reminders ────────────────────────────────────────────────────────────────

def when_said(at: datetime, now: datetime) -> str:
    days = (at.date() - now.date()).days
    hour = at.strftime("%H:%M")
    if days <= 0:
        return f"Hoy {hour}"
    if days == 1:
        return f"Mañana {hour}"
    return f"{_DAYS[at.weekday()].capitalize()} {hour}" if days < 7 else at.strftime("%d/%m ") + hour


def next_reminder(now: datetime | None = None) -> dict | None:
    from core import reminder_engine
    now = now or datetime.now()
    coming = []
    for entry in reminder_engine.active():
        try:
            at = datetime.fromisoformat(entry["trigger_at"])
        except (KeyError, TypeError, ValueError):
            continue
        if at > now - timedelta(minutes=1):
            coming.append((at, str(entry.get("text") or entry.get("name") or "")))
    if not coming:
        return None
    at, text = min(coming)
    return {"text": text, "when": when_said(at, now), "more": len(coming) - 1}


# ── tasks: the same list her task_manager tool keeps ─────────────────────────

_tasks_lock = threading.Lock()


def tasks() -> list:
    """[{id, title, done}], what is left first."""
    from actions import task_manager
    found = [{"id": t.get("id", ""), "title": str(t.get("title", "")), "done": t.get("state") == "done"}
             for t in task_manager._load() if isinstance(t, dict)]
    return sorted(found, key=lambda t: t["done"])


def _tell_tasks(**what) -> None:
    from actions.task_manager import task_manager
    with _tasks_lock:
        task_manager(what)


def add_task(title: str) -> None:
    title = " ".join(title.split())
    if title:
        _tell_tasks(action="add", title=title)


def mark_task(task_id: str, done: bool) -> None:
    _tell_tasks(action="move", task_id=task_id, state="done" if done else "pending")


def clear_done() -> None:
    for task in tasks():
        if task["done"]:
            _tell_tasks(action="delete", task_id=task["id"])


# ── focus ────────────────────────────────────────────────────────────────────

def focus(now: float | None = None) -> dict:
    """The round that runs (seconds left and part done) and how many were finished today."""
    from core import focus_mode
    now = time.time() if now is None else now
    day = datetime.fromtimestamp(now).strftime("%Y-%m-%d")
    done = sum(1 for r in focus_mode.rounds_since(day) if r.get("finished", True))
    session = focus_mode.current()
    if not session:
        return {"on": False, "done": done}
    whole = max(1.0, session["work" if session["phase"] == "work" else "rest"] * focus_mode.MINUTE)
    left = max(0.0, session["until"] - now)
    return {"on": True, "phase": session["phase"], "left": left, "until": session["until"], "whole": whole,
            "round": session["round"], "rounds": session["rounds"], "topic": session["topic"], "done": done}


# ── all of it ────────────────────────────────────────────────────────────────

class Desk:
    """Gathers what the bar shows and gives it to ``tell`` (called on this thread)."""

    def __init__(self, tell, clock=time.monotonic):
        self._tell, self._clock = tell, clock
        self.open = False
        self._weather, self._weather_until = None, 0.0
        self._picture, self._picture_of, self._tries = b"", None, 0
        self._wake, self._stop = threading.Event(), threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive() and not self._stop.is_set():
            return
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(self._stop,), daemon=True, name="eris-bar")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def look_now(self) -> None:
        self._wake.set()

    def do(self, work, *args) -> None:
        """Something he pressed: on its own thread, because a program may take seconds to obey."""
        def run():
            try:
                work(*args)
            except Exception as exc:
                print(f"[ERIS] [BARRA] {getattr(work, '__name__', 'orden')}: {type(exc).__name__}: {exc}")
            self.look_now()
        threading.Thread(target=run, daemon=True, name="eris-bar-order").start()

    def _run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            facts = self.facts()
            if stop.is_set():
                return
            try:
                self._tell(facts)
            except RuntimeError:  # the window is gone
                return
            self._wake.wait(WATCHING if self.open else EVERY)
            self._wake.clear()

    def facts(self) -> dict:
        found = {"hidden": self._safe(_full_screen, False), "track": self._safe(track), "focus": self._safe(focus, {"on": False, "done": 0}),
                 "clip": self._safe(_clip, False)}
        found["picture"] = self._safe(lambda: self._cover(found["track"]), b"")
        if self.open:
            found.update(tasks=self._safe(tasks, []), reminder=self._safe(next_reminder), weather=self._safe(self._sky_now))
        return found

    @staticmethod
    def _safe(look, otherwise=None):
        """One part that fails is empty; the others still show."""
        try:
            return look()
        except Exception:
            return otherwise

    def _cover(self, playing) -> bytes:
        from core import now_playing
        song = (playing.source, playing.title) if playing else None
        if song != self._picture_of:
            self._picture, self._picture_of, self._tries = b"", song, 0
        if playing and not self._picture and self._tries < 5:  # a page gives it a little after the title
            self._tries += 1
            self._picture = now_playing.cover(playing.source) or b""
        return self._picture

    def _sky_now(self):
        now = self._clock()
        if now >= self._weather_until:
            self._weather_until = now + WEATHER_AGAIN
            city = str(config().get("openweather_city") or "").strip()
            self._weather = read_weather(_ask_weather(city), city)
            self._weather_until = now + WEATHER_FOR
        return self._weather


def _full_screen() -> bool:
    from core import game_mode
    return game_mode.something_full_screen()


def _clip() -> bool:
    from core import screen_clip
    return bool(screen_clip.status()["recording"])
