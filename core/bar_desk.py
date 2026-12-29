"""What Eris's bar shows and does, without a window: music, weather, reminders, focus and tasks.

``Desk`` runs one thread while the bar is on the screen and hands ``facts()`` to it; the files,
the network and the programs of the PC are only touched there, and each page's things only while
that page is open. The windows are in ``gui/widgets/eris_bar.py``; the PC itself (volume, screen,
programs) in ``core/bar_pc.py`` and what the owner leaves in the bar in ``core/bar_keep.py``.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from core import bar_jobs, bar_keep, bar_pc, camera, mic_mute, radios

EVERY, WATCHING = 2.0, 1.0       # seconds between two looks: closed, and open
WEATHER_FOR, WEATHER_AGAIN = 1800.0, 300.0  # how long a weather is good, and the wait after a failure
_DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


PAGES = ("home", "music", "calendar", "files", "clipboard", "timer", "controls", "apps", "chat", "camera", "eris")
FIXED = ("home", "eris")  # they may change places, but are always there: his way in, and the way to her settings
STYLES = ("black", "glass", "light")
SIZES = {"small": 0.85, "normal": 1.0, "large": 1.25}
SWITCHES = {"wake_word_mode": True, "voice_owner_only": True, "cascade_barge_in": True, "proactive_voice_enabled": True}
_VOICES = {"elevenlabs": "ElevenLabs", "qwen_clone": "Clonada, en esta PC", "gemini": "Gemini", "edge": "Edge"}
_BRAINS = {"gemini-flash-latest": "Gemini Flash", "gemini-3.1-flash-lite": "Gemini Flash Lite", "gemini-pro-latest": "Gemini Pro",
           "ollama": "Ollama, en esta PC"}
_saving = threading.Lock()  # two switches pressed in a row are saved one after the other


def config() -> dict:
    try:
        from core.audio_config import get_config
        return get_config() or {}
    except Exception:
        return {}


def chosen() -> bool:
    """He picked the bar as the floating Eris."""
    return config().get("floating_visual") == "bar"


def alone() -> bool:
    """She is only the bar: the big window is not opened, and everything of hers is reached from the bar."""
    cfg = config()
    return cfg.get("floating_visual") == cfg.get("central_visual") == "bar"


def note() -> str:
    """For the owner's own chats, while they see her as the bar."""
    if not chosen():
        return ""
    files = [f["name"] for f in bar_keep.files()]
    return ("[SOS UNA BARRA] Te ve como una barra flotante arriba de la pantalla, sin cara ni cuerpo: tus barritas de sonido se mueven "
            "cuando hablás. Al abrirla tiene música con letra, calendario, archivos a mano, portapapeles, concentración con tareas y notas, "
            "controles de la PC (también silenciarle el micrófono), aplicaciones, esta charla, la cámara (verse, sacarse fotos, grabarse o grabar la pantalla o un juego), los trabajos en curso y tus propios controles. Cerrada, debajo se escribe lo que escuchás y lo que decís. La manejás vos también con eris_bar; no lo cuentes si no viene al caso."
            + (f" Archivos a mano: {', '.join(files[:8])}." if files else ""))


def style() -> str:
    """How it is dressed: ``bar_style`` in the settings, black unless he chose another one."""
    found = config().get("bar_style")
    return found if found in STYLES else STYLES[0]


def wear(name: str) -> None:
    if name in STYLES:
        _save(bar_style=name)


def size() -> str:
    """``bar_size`` in the settings: a name of ``SIZES``."""
    found = config().get("bar_size")
    return found if isinstance(found, str) and found in SIZES else "normal"


def set_size(name: str) -> None:
    if name in SIZES:
        _save(bar_size=name)


def _names(found) -> list:
    """The pages in a value of the settings, each one once; whatever is not a page is left out."""
    return list(dict.fromkeys(p for p in found if isinstance(p, str) and p in PAGES)) if isinstance(found, (list, tuple)) else []


def arranged(names) -> list:
    """Every page in the order of ``names``; one that is missing, new after an update, goes after its usual neighbour."""
    found = _names(names)
    for at, name in enumerate(PAGES):
        if name not in found:
            found.insert(found.index(PAGES[at - 1]) + 1 if at else 0, name)
    return found


def order() -> list:
    return arranged(config().get("bar_pages"))


def hidden() -> list:
    off = _names(config().get("bar_pages_off"))
    return [p for p in PAGES if p in off and p not in FIXED]


def shown() -> list:
    off = hidden()
    return [p for p in order() if p not in off]


def keep_pages(names, off) -> None:
    """The order of all the pages, and the ones without a button."""
    _save(bar_pages=arranged(names), bar_pages_off=[p for p in PAGES if p in off and p not in FIXED])


def placed(names: list, off: list, name: str, to: int) -> list:
    """``names`` with a page in the place ``to`` (from 1) of the ones that are seen."""
    rest = [p for p in names if p != name]
    seen = [p for p in rest if p not in off]
    at = max(1, to) - 1
    rest.insert(rest.index(seen[at]) if at < len(seen) else rest.index(seen[-1]) + 1, name)
    return rest


def move_page(name: str, to: int) -> None:
    if name in PAGES:
        keep_pages(placed(order(), hidden(), name, to), hidden())


def show_page(name: str, on: bool) -> None:
    if name in PAGES and name not in FIXED:
        keep_pages(order(), [p for p in hidden() if p != name] + ([] if on else [name]))


def _save(**new) -> None:
    from memory.config_manager import CONFIG_FILE, load_api_keys, save_api_keys
    with _saving:
        kept = load_api_keys()
        if not kept and CONFIG_FILE.exists():  # busy or damaged: writing now would lose every key
            raise OSError("the settings cannot be read right now")
        kept.update(new)
        save_api_keys(kept)


# ── herself ──────────────────────────────────────────────────────────────────

def herself() -> dict:
    """How she is, with what she speaks and thinks, and the switches that change how she behaves."""
    cfg = config()
    voice, model = str(cfg.get("tts_backend") or "edge"), str(cfg.get("model_for_conversation") or "gemini-flash-latest")
    named = str(cfg.get("elevenlabs_voice_name") or "") if voice == "elevenlabs" else ""
    return {"feeling": Desk._safe(_feeling, ""), "voice": named or _VOICES.get(voice, voice), "brain": _BRAINS.get(model, model),
            "switches": {key: bool(cfg.get(key, usual)) for key, usual in SWITCHES.items()}}


def _feeling() -> str:
    from core.emotional_core import get_sentience
    now = get_sentience()
    return str(now.get("label") or now["emotion"]).capitalize()


def set_switch(key: str, on: bool) -> None:
    """Keep one of her switches; who reads the settings at each turn follows at once."""
    if key in SWITCHES:
        _save(**{key: bool(on)})


# ── music ────────────────────────────────────────────────────────────────────

_last = ""  # the program that sounded last


def track():
    """What the bar is about: a song first, then anything that sounds, then what he paused last, to go on with it."""
    global _last
    from core import music_watch
    tracks = music_watch.tracks()
    songs = [t for t in tracks if music_watch.is_music(t)]
    sounding = [t for t in songs + tracks if t.playing]
    if sounding:
        _last = sounding[0].source
        return sounding[0]
    left = [t for t in tracks if t.source == _last]
    return next(iter(left or songs or [t for t in tracks if t.app]), None)


def press(name: str, source: str) -> str:
    """A button of what plays; words only when it did not work."""
    from core import music_watch, pc_music
    said = pc_music.press(name, source)
    music_watch.refresh()
    return said


def seek(seconds: float, source: str) -> str:
    from core import music_watch, now_playing
    moved = now_playing.seek(seconds, source)
    music_watch.refresh()
    return "" if moved else "Ese programa no me dejó moverlo"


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
        self.open, self.page = False, "home"
        self.month: tuple | None = None    # the first and the last day the calendar shows
        self.wanted: list = []             # programs whose picture is missing on the page
        self._pictures: dict = {}
        self._light, self._light_until = None, 0.0
        self._song, self._words = None, None
        self._last: dict = {}              # orders that repeat fast (a slider): only the newest counts
        self._last_lock = threading.Lock()
        self._turn, self._turning = 0, threading.Lock()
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

    def do_last(self, work, *args) -> None:
        """An order of something that is being dragged: those that pile up meanwhile are skipped."""
        with self._last_lock:
            running = work in self._last
            self._last[work] = args
        if not running:
            self.do(self._keep_up, work)

    def _keep_up(self, work) -> None:
        done = None
        while True:
            with self._last_lock:
                args = self._last[work]
                if args is done:
                    del self._last[work]
                    return
            done = args
            try:
                work(*args)
            except Exception as exc:
                print(f"[ERIS] [BARRA] {work.__name__}: {type(exc).__name__}: {exc}")

    def turn_volume(self, by: int) -> None:
        """The wheel over the closed bar: quick turns are added up, never lost."""
        with self._last_lock:
            self._turn += by
        self.do(self._turn_now)

    def _turn_now(self) -> None:
        with self._turning:
            with self._last_lock:
                by, self._turn = self._turn, 0
            if by:
                self._tell({"turned": bar_pc.turn_volume(by)})

    def bring(self, name: str, look) -> None:
        """Something the bar needs once (the list of speakers): looked at apart and told when it is there."""
        def fetch():
            self._tell({name: look()})
        self.do(fetch)

    def answer(self, work, *args) -> None:
        """An order whose words matter: "" when it was done, else what to tell him."""
        self.bring("answered", lambda: work(*args))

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
        at_camera = self.open and self.page == "camera"
        if not at_camera:  # nobody looks at that page: whatever happened, it does not keep the camera on
            self._safe(lambda: camera.let_go("page"))
        found = {"camera": self._safe(lambda: camera.state(whole=at_camera), {"on": False, "who": [], "sees": False}),
                 "hidden": self._safe(_full_screen, False), "track": self._safe(track), "focus": self._safe(focus, {"on": False, "done": 0}),
                 "clip": self._safe(_clip, False), "mic": self._safe(mic_mute.look), "jobs": self._safe(bar_jobs.now, []),
                 "listening": {what: self._safe(lambda what=what: bar_pc.in_use(what), []) for what in ("microphone", "webcam")}}
        found["picture"] = self._safe(lambda: self._cover(found["track"]), b"")
        if self.open:
            found.update(tasks=self._safe(tasks, []), reminder=self._safe(next_reminder), weather=self._safe(self._sky_now),
                         files=self._safe(bar_keep.files, []))
            for name, look in self._of_page().items():
                found[name] = self._safe(look)
        return found

    def _of_page(self) -> dict:
        """What only the open page needs."""
        page = self.page
        if page in ("home", "timer"):
            return {"notes": bar_keep.notes}
        if page == "music":
            return {"volume": bar_pc.volume, "words": self._lyrics}
        if page == "calendar":
            return {"agenda": lambda: bar_keep.agenda(*self.month) if self.month else []}
        if page == "controls":
            return {"volume": bar_pc.volume, "programs": bar_pc.programs, "light": self._brightness, "load": bar_pc.load,
                    "radios": radios.look}
        if page == "camera":
            return {"chosen": camera.choices, "record": _recorder}
        if page == "eris":
            return {"herself": herself}
        if page == "apps":
            return {"apps": bar_pc.apps, "pictures": self._app_pictures}
        return {}

    def _brightness(self):
        if self._clock() >= self._light_until:  # the screen takes its time to answer
            self._light, self._light_until = bar_pc.brightness(), self._clock() + 10
        return self._light

    def set_brightness(self, level: int) -> None:
        self._light, self._light_until = level, self._clock() + 10
        bar_pc.set_brightness(level)

    def _app_pictures(self) -> dict:
        """A handful at each look, so the page opens at once and fills up."""
        missing = [app for app in self.wanted if app not in self._pictures]
        for app in missing[:12]:
            self._pictures[app] = self._safe(lambda app=app: bar_pc.app_picture(app))
        if len(missing) > 12:
            self._wake.set()
        return dict(self._pictures)

    def _lyrics(self):
        """The words of the song, asked on their own thread: the site may take seconds. None while it looks."""
        playing = self._safe(track)
        song = (playing.title, playing.artist) if playing else None
        if song != self._song:
            self._song, self._words = song, None
            if song:
                self.do(self._ask_lyrics, song, playing.length)
        return self._words

    def _ask_lyrics(self, song: tuple, length: float) -> None:
        from core import lyrics
        found = self._safe(lambda: lyrics.find(*song, length), {"timed": [], "plain": []})
        if song == self._song:
            self._words = found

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


def _recorder() -> dict:
    from core import screen_clip
    return screen_clip.status()


def _clip() -> bool:
    return bool(_recorder()["recording"])
