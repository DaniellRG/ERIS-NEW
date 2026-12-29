"""Music on this PC: put on, paused and told as it really is.

``core.now_playing`` asks the system what sounds, so "Suena" is only said when it does. A song
that is not a file of the PC is the real video of YouTube in his browser, not a search page.
See odd/tasks/eris-pc-music.md.
"""
from __future__ import annotations

import re
import threading
import time
import unicodedata

from core import now_playing
from core.now_playing import Track

START_WAIT = 9.0   # a page has this long to load and start
CHANGE_WAIT = 2.5  # and an order this long to show
SOON = 1.2         # a button he pressed is tried another way after this long without a change
_LOOK_EVERY = 0.4
_EXTRA = re.compile(r"\b(official|oficial|video|audio|lyrics?|letra|hd|hq|4k|mv|ft|feat|visualizer|remaster(ed)?|the|de|la|el|y)\b")


# A title that is a song's, for what a page puts on after hers.
_SONG = re.compile(r"\b(official|oficial|lyrics?|letra|visuali[sz]er|remix|ft|feat|vevo|topic|cover|karaoke|lo-?fi|playlist|soundtrack|ost|"
                   r"audio|m[uú]sica|music|canci[oó]n|song|en vivo|live session|[aá]lbum)\b", re.I)

_mine: Track | None = None  # the last one she put on
_times = 0


def put_on(track: Track) -> None:
    """She put this on: it is hers for the card and for her notes."""
    global _mine, _times
    _mine, _times = track, _times + 1


def put_on_times() -> int:
    return _times


def forget() -> None:
    global _mine
    _mine = None


def is_hers(track: Track) -> bool:
    return _mine is not None and (track.source, track.title) == (_mine.source, _mine.title)


def follows_hers(track: Track) -> bool:
    """Hers, or the song that came after it in the same program (a list goes on by itself)."""
    return is_hers(track) or (_mine is not None and track.source == _mine.source
                              and bool(_SONG.search(f"{track.title} {track.artist}")))


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _open(url: str) -> None:
    import webbrowser
    webbrowser.open(url)


def _find(query: str) -> tuple | None:
    """(title, link) of the song in YouTube, or None."""
    from core.discord_music import resolve
    found = resolve(query)
    if not found:
        return None
    if re.match(r"https?://", found[0].query):
        return found[0].title, found[0].query
    real = resolve(found[0].query.split(":", 1)[1])  # a Spotify link only gives the name
    return (found[0].title, real[0].query) if real else None


# ── what sounds ──────────────────────────────────────────────────────────────

def _words(text: str) -> set:
    plain = "".join(c for c in unicodedata.normalize("NFKD", str(text).lower()) if not unicodedata.combining(c))
    return set(re.findall(r"\w+", _EXTRA.sub(" ", plain)))


def _is_it(wanted: str, track: Track) -> bool:
    """Is this the song? A player shows "Gasolina" by "Daddy Yankee" for "Daddy Yankee - Gasolina (Official Video)"."""
    asked, title = _words(wanted), _words(track.title)
    if not asked or not title:
        return False
    return len(asked & (title | _words(track.artist))) >= 0.6 * len(asked) or len(title & asked) >= 0.8 * len(title)


def _clock(seconds: float) -> str:
    seconds = int(seconds)
    hours, minutes = seconds // 3600, seconds % 3600 // 60
    return f"{hours}:{minutes:02}:{seconds % 60:02}" if hours else f"{minutes}:{seconds % 60:02}"


def named(track: Track) -> str:
    return f"«{track.title}»" + (f" de {track.artist}" if track.artist else "") + (f" en {track.app}" if track.app else "")


def what() -> str:
    """What sounds now, in words."""
    tracks = now_playing.look()
    if not tracks:
        return "No suena nada en esta PC ahora." if now_playing.available() else "No puedo saber qué suena en esta PC."
    now = tracks[0]
    if not now.playing:
        return f"Ahora no suena nada. En pausa: {named(now)}."
    return f"Suena {named(now)}" + (f" ({_clock(now.position)} de {_clock(now.length)})" if now.length else "") + "."


def _until(right, seconds: float) -> Track | None:
    """The first track for which ``right`` holds, waiting a little for it."""
    end = time.monotonic() + seconds
    while True:
        found = next((t for t in now_playing.look() if right(t)), None)
        if found or time.monotonic() >= end:
            return found
        _sleep(_LOOK_EVERY)


# ── orders ───────────────────────────────────────────────────────────────────

def control(name: str) -> str:
    """play, pause, next, previous or stop on what sounds; the answer is how it ended."""
    tracks = now_playing.look()
    if not tracks:
        return "No hay nada sonando ni en pausa." if now_playing.available() else "No puedo manejar lo que suena en esta PC."
    now = tracks[0]
    if name in ("pause", "stop"):  # stopping never closes his page
        sounding = [t for t in tracks if t.playing]
        if not sounding:
            return f"Ya estaba en pausa: {named(now)}."
        for track in sounding:
            now_playing.command("pause", track.source)
        left = _until(lambda t: not t.playing and t.source == now.source, CHANGE_WAIT)
        return f"Pausé {named(now)}." if left else f"No pude pausarlo: sigue {named(now)}."
    if name == "play":
        if not now.playing:
            now_playing.command("play", now.source)
        sounds = _until(lambda t: t.playing and t.source == now.source, CHANGE_WAIT)
        return f"Suena {named(sounds)}." if sounds else f"No pude hacer que siga {named(now)}."
    now_playing.command(name, now.source)
    other = _until(lambda t: t.source == now.source and t.title != now.title, CHANGE_WAIT)
    if other:
        if follows_hers(now):
            put_on(other)
        return f"Suena {named(other)}."
    where, instead = ("a la siguiente", " Poné vos otra que le guste con action=play.") if name == "next" else ("a la anterior", "")
    return f"No pude pasar {where}: sigue {named(now)}.{instead}"


# The buttons of a video's own page, by their words (plain, without accents) and their key.
_PAGE = {
    "play": re.compile(r"^(reproducir|play)\b.*\(k\)$"), "pause": re.compile(r"^(pausar?|pause)\b.*\(k\)$"),
    "next": re.compile(r"^(siguiente|next)\b.*\((mayus|shift)\W*n\)$|^(ir al |go to )?(siguiente|next|proximo) video$"),
    "previous": re.compile(r"^(anterior|previous)\b.*\((mayus|shift)\W*p\)$|^(ir al |go to )?((video )?anterior|previous video)$"),
}
_pressing = threading.Lock()


def _plain(text: str) -> str:
    text = "".join(c for c in unicodedata.normalize("NFKD", str(text).lower()) if not unicodedata.combining(c))
    return " ".join(text.split())


def press(name: str, source: str) -> str:
    """A button he pressed on the bar: play, pause, next or previous for that program. The order is looked at
    and tried another way when nothing changed; words only when it did not work."""
    with _pressing:
        now = _of(source)
        if now is None:
            return "Eso ya no está abierto"
        return _play_or_pause(now, name == "play") if name in ("play", "pause") else _pass(now, name)


def _of(source: str) -> Track | None:
    return next((t for t in now_playing.look() if t.source == source), None)


def _play_or_pause(now: Track, wanted: bool) -> str:
    name = "play" if wanted else "pause"

    def so(track: Track) -> bool:
        return track.source == now.source and track.playing is wanted
    if now.playing is wanted:
        return ""
    for order in (name, "toggle"):
        now_playing.command(order, now.source)
        if _until(so, SOON) or (not wanted and _of(now.source) is None):  # some close it when it stops
            return ""
    if _press_page(now, name) and _until(so, SOON):
        return ""
    return f"{now.app or 'Ese programa'} no me dejó {'hacer que siga' if wanted else 'pausarlo'}"


def _pass(now: Track, name: str) -> str:
    def other(track: Track) -> bool:
        return track.source == now.source and (track.title != now.title or track.position < min(now.position - 3, 5))
    if name in now.can:
        now_playing.command(name, now.source)
    elif name == "previous":  # there is no other one before: from the beginning
        return "" if now_playing.seek(0.0, now.source) else "Ese programa no me dejó volver al principio"
    elif not _press_page(now, name):
        return "Para pasar de video, dejá su pestaña a la vista en el navegador" if now_playing.on_a_page(now) else "Ahí no hay otro"
    there = _until(other, CHANGE_WAIT)
    if there and there.title != now.title and follows_hers(now):
        put_on(there)
    return "" if there or name == "previous" else "No pude pasar al siguiente"  # the first of a list has none before


def _press_page(track: Track, name: str) -> bool:
    """Press the button of the video's own page, only when that page is the one in view in its window."""
    try:
        from actions import open_app as apps
        from core import program_ui as ui
        title = _plain(track.title)[:40]
        for hwnd, words in apps._top_windows().items():
            if title and title in _plain(words) and apps._window_program(hwnd) in ui._BROWSERS:
                window = ui.Window(hwnd)
                button = next((c for c in window.settled().controls if _PAGE[name].search(_plain(c.name))), None)
                if button is not None:
                    window.press(button)
                    return True
    except Exception as e:  # not Windows, or the browser does not let itself be read
        print(f"[ERIS] [MÚSICA] No pude usar el botón de la página: {type(e).__name__}: {e}")
    return False


_TIME = re.compile(r"([+-]?)\s*(?:(\d+):)?(\d+)(?::(\d+)|\s*(s|seg|segundos?|m|min|minutos?|h|horas?))?")
_CLOSE_S = 5.0     # a program rounds to the nearest picture it can show


def _target(time_said: str, position: float) -> float | None:
    """'+60', '-1:30', '5:00', '2 minutos' or '0' as a second of the song; None when it is not a time."""
    said = str(time_said or "").strip().lower()
    if said in ("inicio", "principio", "start"):
        return 0.0
    found = _TIME.fullmatch(said)
    if not found:
        return None
    sign, hours, first, seconds, unit = found.groups()
    if seconds is None and hours is not None:       # "5:30" is 5 minutes and 30 seconds
        hours, first, seconds = None, hours, first
    if seconds is not None:
        total = int(hours or 0) * 3600 + int(first) * 60 + int(seconds)
    else:
        total = int(first) * {"m": 60, "h": 3600}.get((unit or "s")[0], 1)
    return max(0.0, position + (total if sign == "+" else -total)) if sign else float(total)


def seek(time_said: str) -> str:
    """Forward, back or to a minute of what sounds; the answer says where it really is."""
    tracks = now_playing.look()
    if not tracks:
        return control("play")      # the same words: nothing there, or this PC cannot tell
    now = tracks[0]
    to = _target(time_said, now.position)
    if to is None:
        return "Error: no entendí a dónde. Usá time='+60', '-30', '5:00' o '0'."
    if now.length and to >= now.length:
        return f"No llega hasta ahí: {named(now)} dura {_clock(now.length)} y va por {_clock(now.position)}."
    now_playing.seek(to, now.source)
    there = _until(lambda t: t.source == now.source and abs(t.position - to) <= _CLOSE_S, CHANGE_WAIT)
    if there:
        return f"Listo, {named(there)} está en {_clock(there.position)}" + (f" de {_clock(there.length)}." if there.length else ".")
    return f"Ese programa no me dejó moverlo: {named(now)} sigue en {_clock(now.position)}."


def play(query: str) -> str:
    """Put a song on: its real video in his browser."""
    query = str(query or "").strip()
    if not query:
        return "Error: falta qué poner. Elegí vos una canción concreta que le guste (artista y título) y volvé a llamarme."
    try:
        found = _find(query)
    except Exception as e:
        return f"No pude buscar «{query}» en YouTube: {str(e)[:120]}"
    return play_link(found[1], found[0]) if found else f"No encontré «{query}» en YouTube."


def play_link(url: str, title: str = "") -> str:
    if not re.match(r"https?://", url):  # Windows would run a program given as a link
        return "Error: eso no es un enlace de internet."
    return start(lambda: _open(url), title, "el navegador")


def start(opening, title: str, where: str) -> str:
    """Open something that plays and say it sounds only when it does. What was sounding is paused first."""
    before = [t for t in now_playing.look() if t.playing]
    for track in before:
        now_playing.command("pause", track.source)
    opening()
    old = {(t.source, t.title) for t in before}

    def is_it(track: Track) -> bool:
        return _is_it(title, track) if title else (track.source, track.title) not in old
    if not now_playing.available():
        return f"Abrí {_called(title)} en {where}; en esta PC no puedo comprobar si está sonando."
    sounds = _until(lambda t: t.playing and is_it(t), START_WAIT)
    if not sounds:  # some browsers open a video stopped
        stopped = next((t for t in now_playing.look() if not t.playing and is_it(t)), None)
        if (stopped and now_playing.command("play", stopped.source)) or _press_play():
            sounds = _until(lambda t: t.playing and is_it(t), CHANGE_WAIT * 2)
    if sounds:
        put_on(sounds)
        return f"Suena {named(sounds)}."
    return f"Error: abrí {_called(title)} en {where} pero no está sonando (puede estar cargando o esperando un clic)."


def _called(title: str) -> str:
    return f"«{title}»" if title else "eso"


def _press_play() -> bool:
    """Press play on the YouTube page of his browser. The button of the video says its key, "(k)":
    every list of the page has buttons called just "Reproducir"."""
    from core import program_ui as ui
    try:
        hwnd = ui.find_window("YouTube")
        if not hwnd:
            return False
        window = ui.Window(hwnd)
        keys = {ui.fold(c.name).strip(): c for c in reversed(window.settled().controls)
                if c.role == "Button" and c.name.strip().endswith("(k)")}
        button = next((c for name, c in keys.items() if re.match(r"reproducir|play", name)), None)
        if button is None or any(re.match(r"pausa|pause", name) for name in keys):  # it plays already
            return False
        window.press(button)
        return True
    except Exception as e:  # not Windows, or the browser does not let itself be read
        print(f"[ERIS] [MÚSICA] No pude apretar reproducir: {e}")
        return False
