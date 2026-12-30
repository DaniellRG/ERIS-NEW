"""ERIS plays music in Discord calls (odd/tasks/eris-discord-music.md S1-S6).

Songs come from YouTube (a name, a video or a playlist link) or from a Spotify
link, whose songs are looked up on YouTube by "artist - title": Spotify audio
cannot be streamed. The audio is streamed through ffmpeg, never saved.

`Mixer` is the single audio source of a call: Discord takes one source per
bot, so her voice is mixed over the music, which is lowered while she talks.
"""
from __future__ import annotations

import asyncio
import difflib
import json
import re
import threading
import time
import unicodedata
import urllib.request
from collections import deque
from dataclasses import dataclass
from urllib.parse import urlparse

import numpy as np

try:  # vc.play() only takes discord.AudioSource objects
    from discord import AudioSource as _AudioBase
except Exception:  # discord.py missing: the mixer still works in tests
    _AudioBase = object

FRAME = 3840  # 20 ms of 48 kHz stereo int16
DUCK = 0.25  # music level while she speaks
DEFAULT_VOLUME = 50
VOLUME_STEP = 15
MAX_PLAYLIST = 50
MAX_QUEUE = 100
PLAYS = ("play", "play_next", "play_now")
HEARD_S = 45.0  # a song left playing this long was the right one
MAX_LOOKUPS = 2  # searches running at once per server
_SHOWN_IN_QUEUE = 5
_MAX_PAGE = 3_000_000


class MusicError(Exception):
    """A request she refuses or cannot serve; the text is said to the user."""


@dataclass
class Track:
    title: str
    query: str  # what yt-dlp opens: a video link or "ytsearch1:<words>"
    asked: str = ""  # the request as it was heard, to correct it or learn from it


def spoken_title(title: str) -> str:
    """A video's title without "(Official Video) | Album": it is read aloud."""
    text = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", str(title or ""))
    text = " ".join(text.split("|")[0].split()).strip(" -–")
    return text or str(title or "")


# ── what she understands ─────────────────────────────────────────────────────

def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
                  "youtu.be"}
_SPOTIFY_HOSTS = {"open.spotify.com"}
_URL_RE = re.compile(r"https?://[^\s<>]+")

_VOLUME_RE = re.compile(r"\bvolumen\b\D{0,12}?(\d{1,3})\b")
_LOUDER_RE = re.compile(r"\b(subi|subile|subir|sube)\b.*\b(volumen|musica)\b"
                        r"|\bmas (fuerte|alto)\b")
_QUIETER_RE = re.compile(r"\b(baja|bajale|bajar)\b.*\b(volumen|musica)\b"
                         r"|\bmas (bajo|despacio|suave|bajito)\b")
_RESUME_RE = re.compile(r"\b(segui|seguila|continua|continuala|reanuda|reanudala|despausa"
                        r"|despausala|dale play)\b|\b(saca|quita|saquen) la pausa\b")
# "reproducí la música que está en cola", "poné la cola", "seguí con la cola"
_PLAY_QUEUE_RE = re.compile(
    r"\b(reproduci|reproduce|reproducir|pone|pon|poneme|dale|segui|continua|arranca)\b\s+"
    r"(?:con\s+)?(?:(?:la|lo|las|los)\s+)?(?:(?:musica|canciones|cancion|temas)\s+)?"
    r"(?:que (?:esta|estan|hay)\s+)?(?:en\s+)?(?:la\s+)?cola\b")
_LEAD_PLAIN = r"^\W*(?:(?:che|oye|ey|hey|dale|bueno|porfa|por favor|eris|eres|eri|aeris|heris)\W+)*"
_PAUSE_RE = re.compile(r"\b(pausa|pausala|pausar|pausen|posa)\b")
_STOP_RE = re.compile(r"\b(para|parala|frena|frenala|quita|quitala|saca|sacala|apaga|apagala"
                      r"|corta|cortala|deten|detene)\b.*\b(musica|cancion|tema)\b|\bstop\b")
# "Eris, quitá todo / quitá el video": only "quitá/sacá" at the start of the request
_TAKE_AWAY_RE = re.compile(_LEAD_PLAIN + r"(?:quita|quitala|quitalo|saca|sacala|sacalo)\s+"
                           r"(?:todo|el video|ese video|la musica|eso que suena)\b")
_SKIP_RE = re.compile(r"\b(siguiente|skip|salta|saltala|saltea|otra cancion|otro tema)\b"
                      r"|\bcambia(la)? (de )?(cancion|tema)\b|\bpasa(la)? a la (otra|siguiente)\b"
                      r"|\bpasala\b")
_NOW_RE = re.compile(r"\bque (cancion|tema|musica) (es|suena|esta sonando)\b|\bque suena\b"
                     r"|\bque esta sonando\b|\bcomo se llama (la cancion|el tema|esto)\b")
_QUEUE_RE = re.compile(r"\b(cola|que sigue|que viene despues|lista de (canciones|reproduccion))\b")
# The play word must open the request ("Eris, poné...", "¿me podés poner...?"): inside
# another sentence ("me toca ir al médico", "abrí el bloc y pon hola") it is not music.
_LEAD = (r"^\W*(?:(?:che|oye|ey|hey|dale|bueno|porfa|por favor|eris|eres|eri|aeris|heris)\W+)*"
         r"(?:(?:me|nos)\s+(?:podes|podrias|puedes)\s+|(?:podes|podrias|puedes|queres)\s+"
         r"|(?:me|nos)\s+(?=pones\b))?")  # "me toca ir al médico" stays out
_PLAY_WORDS = (r"pone|pones|poneme|ponme|pon|poner|ponenos|ponela|ponelo|reproduci|reproducime"
               r"|reproduce|reproducir|toca|tocame|tocar|tocanos|play|coloca|colocame|colocanos"
               r"|colocale|colocar|colocas|colocate|colocala|colocalo|mete|metele|meteme|metenos")
_PLAY_RE = re.compile(_LEAD + r"(" + _PLAY_WORDS + r")\b\s*(.*)$")
# "Coloca Eris, coloca el TT...": her name and a repeated play word are not the song
_REPEAT_RE = re.compile(r"^(?:(?:eris|eres|eri|aeris|heris)\b[\W_]*|(?:" + _PLAY_WORDS + r")\b\s*)")
# "..., pero ya, ya, pilas": hurry words after the song
_HURRY_RE = re.compile(r"\s*[,.]\s*(?:pero|que|porque|dale|ya|rapido|apurate|pilas|por favor|porfa)\b.*$")
# hurry words at the very end without a comma: "poné Despacito ya", "... rapido porfa"
_HURRY_TAIL_RE = re.compile(r"(?:\s+(?:ya|rapido|apurate|pilas|por favor|porfa|dale))+\s*$")
# "poné una cualquiera": her brain picks the song and starts it with a [MUSICA: ...] tag
_ANY_SONG_RE = re.compile(r"^(cualquier(a| cosa| cancion| tema)?|que (vos )?quieras|que te guste"
                          r"|lo que (vos )?quieras|lo que te guste|alguna|buena|bueno|nada)?$")
_FILLER_RE = re.compile(r"^(la|el|los|las|un|una|unos|unas|esta|este|algo de|algo|cualquier|alguna"
                        r"|alguno|musica|cancion"
                        r"|canciones|tema|temas|temazo|de|del|por favor|porfa)\b\s*")
# "poneme un chiste" is not a song
_NOT_SONGS = ("un chiste", "chistes", "atencion", "las pilas", "al dia", "contento", "contenta",
              "feliz", "triste", "a prueba", "de acuerdo", "en orden", "a trabajar", "las cosas",
              "nervioso", "nerviosa", "celoso", "celosa", "un ejemplo", "un nombre", "una nota",
              "una alarma", "la alarma", "un recordatorio", "un timer", "un temporizador",
              "el despertador", "un despertador", "un mensaje", "una cita", "un evento")
# "¿puedes reproducir películas o algo así?": a question about movies, not a song
_MOVIES_RE = re.compile(r"^(?:(?:una|un|la|las|los|unas)\s+)?(?:peliculas?|pelis?|series?|videos?)"
                        r"(?:\s+(?:o algo|o lo que sea|por el estilo|de cualquier)\b.*)?$")


def _music_link(text: str) -> str | None:
    for url in _URL_RE.findall(str(text or "")):
        url = url.rstrip(").,!?>")
        host = (urlparse(url).hostname or "").lower()
        if host in _YOUTUBE_HOSTS or host in _SPOTIFY_HOSTS:
            return url
    return None


def music_command(text: str) -> tuple[str, object] | None:
    """('play', query) | ('pause'|'resume'|'skip'|'stop'|'now'|'queue', None) |
    ('volume', 0-100 or '+'/'-'), or None when the phrase is not about music."""
    plain = _plain(text)
    if not plain.strip():
        return None
    if link := _music_link(text):  # first: a link's letters never read as a command
        return ("play", link)
    if m := _VOLUME_RE.search(plain):
        return ("volume", int(m.group(1)))
    if _LOUDER_RE.search(plain):
        return ("volume", "+")
    if _QUIETER_RE.search(plain):
        return ("volume", "-")
    if _RESUME_RE.search(plain) or _PLAY_QUEUE_RE.search(plain):
        return ("resume", None)
    if _PAUSE_RE.search(plain):
        return ("pause", None)
    if _STOP_RE.search(plain) or _TAKE_AWAY_RE.search(plain):
        return ("stop", None)
    if _SKIP_RE.search(plain):
        return ("skip", None)
    if _NOW_RE.search(plain):
        return ("now", None)
    if _QUEUE_RE.search(plain):
        return ("queue", None)
    m = _PLAY_RE.search(plain)
    if not m:
        return None
    query = _HURRY_RE.sub("", m.group(2)).strip(" ¿?¡!.,")
    query = _HURRY_TAIL_RE.sub("", query).strip(" ¿?¡!.,")
    while (shorter := _REPEAT_RE.sub("", query, count=1).strip(" ¿?¡!.,")) != query:
        query = shorter
    if query.startswith(_NOT_SONGS) or _MOVIES_RE.match(query):
        return None
    songs = []
    for part in _THEN_RE.split(query):
        part = part.strip(" ,.")
        while True:
            shorter = _FILLER_RE.sub("", part, count=1).strip()
            if shorter == part:
                break
            part = shorter
        if not _ANY_SONG_RE.match(part):
            songs.append(part)
    if not songs:
        return None
    return ("play", "|".join(songs))


_MEANT = (
    "Alguien pidió una canción en voz alta y un programa la escribió mal, como sonó. "
    "Respondé SOLO con lo que hay que buscar en YouTube, en una línea: 'título - artista', o el "
    "artista o género si no nombró un título. El título tiene que SONAR como el texto ('promenza' "
    "es 'Provenza'): nunca lo cambies por otra canción del mismo artista; si ninguna suena "
    "parecida, dejá el título como está y corregí solo el artista. Conservá TODOS los artistas que "
    "nombró; si no nombró ninguno, agregá el artista solo si estás seguro. No agregues nada más."
    "{many}{known}\n\nTexto: {query}")


SOUNDS_ALIKE = 0.6


def _alike(a: str, b: str) -> float:
    a, b = (" ".join(re.findall(r"[a-z0-9]+", _plain(t))) for t in (a, b))
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


_ARTIST_CUT = re.compile(r"\s+(?:de|del|con|by|feat\.?|ft\.?)\s+|\s+-\s+")


def _same_title(heard: str, meant: str) -> bool:
    """The title itself sounds alike: "neblina de anuel aa" became "Niv Al - Anuel
    AA" because the artist alone made both phrases look the same."""
    cut = _ARTIST_CUT.split(_plain(heard), maxsplit=1)
    if len(cut) < 2 or not cut[0].strip():
        return True  # no artist named: the whole phrase was already compared
    return max(_alike(cut[0], part) for part in [*meant.split(" - "), meant]) >= SOUNDS_ALIKE


def song_as_meant(query: str, ask=None, songs=None) -> str:
    """The song he most likely said; what was heard when nothing better comes back.
    "títima pregunto de baponi" played a video about a flying car. ``songs`` (a
    ``call_mind.Songs``) knows what this group asked for before."""
    if _URL_RE.search(query):
        return query
    if songs is not None and "|" not in query and (known := songs.meant(query)):
        return known
    if ask is None:
        from core.model_router import quick_chat as ask
    many = " Son varias, separadas por '|': devolvelas en el mismo orden con '|'." if "|" in query else ""
    known = songs.hint(query) if songs is not None else ""
    try:
        meant = str(ask(_MEANT.format(query=query, many=many, known=known), fast=True) or "").strip(" \"'`.")
    except Exception:
        return query
    parts = [part.strip() for part in meant.split("|")]
    if (not meant or "\n" in meant or len(parts) != query.count("|") + 1
            or any(not 0 < len(part) <= 120 for part in parts)):
        return query
    if any(_alike(a, b) < SOUNDS_ALIKE or not _same_title(a, b)
           for a, b in zip(query.split("|"), parts)):
        return query  # the model picked some other song
    return "|".join(parts)


# "poné A y después B, luego C": several songs, queued in that order
# only between two songs: "Después de ti" alone is a song title
_THEN_RE = re.compile(r"(?<=\S)(?:\s*,\s*|\s+)(?:y\s+)?(?:despues|luego)\s+(?:de\s+esa\s+)?"
                      r"|,\s*y\s+tambien\s+|\s+y\s+tambien\s+")


_TAG_RE = re.compile(r"\[\s*m[uú]sica(?:\s+(ya|ahora|sigue|siguiente|despu[eé]s))?\s*:\s*([^\]]*)\]", re.I)
_TAG_WHEN = {"ya": "play_now", "ahora": "play_now", "sigue": "play_next", "siguiente": "play_next",
             "despues": "play_next"}
_TAG_CONTROLS = {
    "pausa": ("pause", None), "pausar": ("pause", None), "reanudar la cola": ("resume", None),
    "seguir con la cola": ("resume", None), "reproducir la cola": ("resume", None),
    "seguir": ("resume", None), "segui": ("resume", None), "continuar": ("resume", None),
    "reanudar": ("resume", None),
    "siguiente": ("skip", None), "saltar": ("skip", None),
    "parar": ("stop", None), "para la musica": ("stop", None),
    "parar la musica": ("stop", None), "stop": ("stop", None), "detener": ("stop", None),
    "subir volumen": ("volume", "+"), "subir el volumen": ("volume", "+"),
    "bajar volumen": ("volume", "-"), "bajar el volumen": ("volume", "-"),
    "que suena": ("now", None), "cola": ("queue", None),
    "borrar cola": ("clear", None), "borrar la cola": ("clear", None),
    "vaciar cola": ("clear", None), "vaciar la cola": ("clear", None),
    "limpiar cola": ("clear", None), "limpiar la cola": ("clear", None),
    "otra vez": ("again", None), "de nuevo": ("again", None), "repetir": ("again", None),
    "quitar esta": ("drop", None), "quitar": ("drop", None), "cancelar todo": ("stop", None),
    "parar todo": ("stop", None),
}


def _tag_command(inner: str):
    inner = inner.strip()
    if not inner:
        return None
    plain = _plain(inner).strip(" .!¡")
    if v := re.fullmatch(r"volumen\s*(?:al\s*)?(\d{1,3})\s*%?", plain):
        return ("volume", int(v.group(1)))
    if plain in _TAG_CONTROLS:
        return _TAG_CONTROLS[plain]
    if m := re.fullmatch(r"(?:quitar|borrar|sacar)\s+(?:de la cola\s+)?(.+)", plain):
        which = re.sub(r"\s+de la cola$", "", m.group(1))
        return ("remove", int(which) if which.isdigit() else which)
    return ("play", inner.replace("|", " "))


def split_music_tags(reply: str) -> tuple[list, str]:
    """Her brain starts or controls music by writing [MUSICA: <song>] (one tag per
    song; they are queued in order) or [MUSICA: pausa|seguir|siguiente|parar|
    volumen 30...]. Returns the commands and the reply without the tags. A song
    title is never read as a control word."""
    reply = str(reply or "")
    text = " ".join(_TAG_RE.sub(" ", reply).split())
    commands: list = []
    for m in _TAG_RE.finditer(reply):
        command = _tag_command(m.group(2))
        if command is None:
            continue
        if m.group(1) and command[0] == "play":
            command = (_TAG_WHEN[_plain(m.group(1))], command[1])
        if command[0] == "play" and commands and commands[-1][0] == "play":
            commands[-1] = ("play", f"{commands[-1][1]}|{command[1]}")
        else:
            commands.append(command)
    return commands, text


def split_music_tag(reply: str) -> tuple[tuple[str, object] | None, str]:
    """The first command of `split_music_tags`."""
    commands, text = split_music_tags(reply)
    return (commands[0] if commands else None), text


# ── where songs come from ────────────────────────────────────────────────────

def _fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read(_MAX_PAGE).decode("utf-8", "replace")


def _ytdl(query: str, flat: bool) -> dict:
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True,
            "playlistend": MAX_PLAYLIST}
    if flat:
        opts["extract_flat"] = "in_playlist"
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(query, download=False) or {}


def _spotify(url: str, fetch) -> list[Track]:
    m = re.search(r"/(track|album|playlist)/([A-Za-z0-9]+)", urlparse(url).path)
    if not m:
        raise MusicError("Ese link de Spotify no es una canción, un álbum ni una playlist.")
    kind, sid = m.groups()
    page = fetch(f"https://open.spotify.com/embed/{kind}/{sid}")
    data = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
                     page, re.S)
    if not data:
        raise MusicError("No pude leer ese link de Spotify.")
    entity = json.loads(data.group(1))["props"]["pageProps"]["state"]["data"]["entity"]

    def clean(text) -> str:
        return " ".join(str(text or "").replace("\xa0", " ").split())
    pairs = []
    if kind == "track":
        artists = ", ".join(clean(a.get("name")) for a in entity.get("artists", []) or [])
        pairs.append((clean(entity.get("name") or entity.get("title")), artists))
    else:
        for item in (entity.get("trackList") or [])[:MAX_PLAYLIST]:
            pairs.append((clean(item.get("title")), clean(item.get("subtitle"))))
    return [Track(f"{name} - {artist}" if artist else name,
                  f"ytsearch1:{artist} - {name}" if artist else f"ytsearch1:{name}")
            for name, artist in pairs if name]


def _youtube_tracks(info: dict) -> list[Track]:
    entries = info.get("entries") if "entries" in info else [info]
    tracks = []
    for e in list(entries or [])[:MAX_PLAYLIST]:
        if not e:
            continue
        url = e.get("webpage_url") or e.get("url") or \
            (f"https://www.youtube.com/watch?v={e['id']}" if e.get("id") else "")
        if url:
            tracks.append(Track(str(e.get("title") or "una canción"), url))
    return tracks


def resolve(query: str, fetch=_fetch, ytdl=_ytdl) -> list[Track]:
    """The songs a request names. Links other than YouTube or Spotify are refused."""
    query = str(query or "").strip()
    if re.match(r"https?://", query, re.I):
        host = (urlparse(query).hostname or "").lower()
        if host in _SPOTIFY_HOSTS:
            return _spotify(query, fetch)
        if host in _YOUTUBE_HOSTS:
            return _youtube_tracks(ytdl(query, True))
        raise MusicError("Solo pongo links de YouTube o Spotify.")
    return _best_result(query, ytdl(f"ytsearch{RESULTS}:{query}", True))


RESULTS = 5  # search results looked at: the first one is sometimes an hour-long mix
MAX_SONG_S = 15 * 60
_LONG_RE = re.compile(r"\b(mix|playlist|album|disco|sesion|set|en vivo|live|concierto|completo)\b")


def _best_result(query: str, info: dict) -> list[Track]:
    """The first result that is a song and whose title shares the words asked for:
    "After Party" once put on a mix by a DJ with that name."""
    entries = [e for e in (info.get("entries") if "entries" in info else [info]) or [] if e]
    words = {w for w in re.findall(r"[a-z0-9]+", _plain(query)) if len(w) > 2}

    def shared(e) -> float:
        title = set(re.findall(r"[a-z0-9]+", _plain(f"{e.get('title')} {e.get('channel') or e.get('uploader') or ''}")))
        return len(words & title) / len(words) if words else 1.0
    pool = entries
    if not _LONG_RE.search(_plain(query)):
        pool = [e for e in entries if float(e.get("duration") or 0) <= MAX_SONG_S] or entries
    best = max((shared(e) for e in pool), default=0.0)
    chosen = next((e for e in pool if shared(e) >= best * 0.75), None)
    return _youtube_tracks({"entries": [chosen]}) if chosen else []


_AGENTS: dict = {}  # stream URL -> the User-Agent YouTube gave it to (403 without it)


def _extract(query: str) -> dict:
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "format": "bestaudio/best", "noplaylist": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(query, download=False) or {}


def stream_url(query: str) -> str:
    info = _extract(query)
    if info.get("entries"):
        info = info["entries"][0] or {}
    if not info.get("url"):
        raise MusicError("No pude abrir el audio de esa canción.")
    agent = (info.get("http_headers") or {}).get("User-Agent")
    if agent:
        if len(_AGENTS) > 50:
            _AGENTS.clear()
        _AGENTS[info["url"]] = str(agent)
    return info["url"]


def _ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


class _Primed:
    """A started stream: the frame read to prove it plays comes first."""

    def __init__(self, source, first: bytes):
        self._source, self._first = source, first

    def read(self) -> bytes:
        if self._first is not None:
            frame, self._first = self._first, None
            return frame
        return self._source.read()

    def is_opus(self) -> bool:
        return False

    def cleanup(self) -> None:
        _cleanup(self._source)


def _open(url: str, audio_cls):
    """One ffmpeg stream (the URL is one argv item, never a shell); a stream that
    gives no audio (YouTube answered 403) is an error, never a silent song."""
    import shlex
    agent = _AGENTS.get(url)
    before = "-nostdin " + (f"-user_agent {shlex.quote(agent)} " if agent else "")
    # -rw_timeout (microseconds): a stalled stream ends instead of blocking the
    # mixer, and with it her voice
    before += "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -rw_timeout 15000000"
    source = audio_cls(url, executable=_ffmpeg(), before_options=before, options="-vn")
    if not hasattr(source, "read"):
        return source
    first = source.read()
    if not first:
        _cleanup(source)
        raise MusicError("YouTube no me dejó abrir esa canción.")
    return _Primed(source, first)


def open_source(track: Track, audio_cls=None):
    """The song's stream; when YouTube refuses that video ("Sign in to confirm
    you're not a bot", or a 403 on the audio), the next search results for it."""
    if audio_cls is None:
        import discord
        audio_cls = discord.FFmpegPCMAudio
    try:
        return _open(stream_url(track.query), audio_cls)
    except Exception as first:
        try:
            info = _ytdl(f"ytsearch4:{track.title}", True)
        except Exception:
            raise first
        for alt in _youtube_tracks(info):
            if alt.query == track.query:
                continue
            try:
                return _open(stream_url(alt.query), audio_cls)
            except Exception:
                continue
        raise first


# ── the mixer: music plus her voice, one source ──────────────────────────────

def _cleanup(source) -> None:
    try:
        source.cleanup()
    except Exception:
        pass


class Mixer(_AudioBase):
    """Reads 20 ms of music and of her voice and adds them. Returns b"" when
    there is nothing to play, which ends Discord's player; the owner of the
    mixer starts it again when something new arrives."""

    def __init__(self, on_music_end=None):
        self._lock = threading.Lock()
        self._music = None
        self._clips: deque = deque()
        self.paused = False
        self.volume = DEFAULT_VOLUME
        self.on_music_end = on_music_end

    def set_music(self, source) -> None:
        with self._lock:
            old, self._music = self._music, source
        if old is not None and old is not source:
            _cleanup(old)

    def say(self, pcm: bytes, done) -> None:
        with self._lock:
            self._clips.append([bytes(pcm), 0, done])

    def speaking(self) -> bool:
        """True while some of her voice is still waiting to be played."""
        with self._lock:
            return bool(self._clips)

    def clear_voice(self) -> None:
        """Drop her voice (she was interrupted); the music goes on."""
        with self._lock:
            clips, self._clips = list(self._clips), deque()
        for _, _, done in clips:
            done()

    def has_content(self) -> bool:
        with self._lock:
            return bool(self._clips) or (self._music is not None and not self.paused)

    def is_opus(self) -> bool:
        return False

    def cleanup(self) -> None:
        """Discord calls this whenever its player stops; the mixer lives on."""

    def close(self) -> None:
        self.set_music(None)
        with self._lock:
            clips, self._clips = list(self._clips), deque()
        for _, _, done in clips:
            done()

    def _take_voice(self) -> tuple[bytes, list]:
        buf, finished = bytearray(), []
        with self._lock:
            while len(buf) < FRAME and self._clips:
                clip = self._clips[0]
                data, pos = clip[0], clip[1]
                chunk = data[pos:pos + FRAME - len(buf)]
                buf += chunk
                clip[1] += len(chunk)
                if clip[1] >= len(data):
                    self._clips.popleft()
                    finished.append(clip[2])
        return (bytes(buf.ljust(FRAME, b"\0")) if buf else b""), finished

    def read(self) -> bytes:
        with self._lock:
            music = None if self.paused else self._music
            volume = max(0, min(100, int(self.volume)))
        m = b""
        if music is not None:
            try:
                m = music.read() or b""
            except Exception:
                m = b""
            if len(m) < FRAME:
                with self._lock:
                    ended = self._music is music
                    if ended:
                        self._music = None
                if ended:
                    _cleanup(music)
                    if self.on_music_end is not None:
                        self.on_music_end()
                m = m.ljust(FRAME, b"\0") if len(m) >= 2 else b""
        v, finished = self._take_voice()
        for done in finished:
            done()
        if not m and not v:
            return b""
        out = np.zeros(FRAME // 2, dtype=np.float64)
        if m:
            out += np.frombuffer(m, dtype=np.int16) * (volume / 100) * (DUCK if v else 1.0)
        if v:
            out += np.frombuffer(v, dtype=np.int16)
        return np.clip(np.rint(out), -32768, 32767).astype(np.int16).tobytes()


# ── the player: queue and controls ───────────────────────────────────────────

class MusicPlayer:
    """One per server. Runs on the bot's event loop; `kick` (re)starts the
    call's audio so the mixer is read."""

    def __init__(self, mixer, kick, resolve=resolve, open_source=open_source, log=print,
                 verdict=None, clock=time.monotonic):
        self.verdict = verdict  # (track, True when it was the right song), for learning
        self.clock = clock
        self._since = 0.0  # when the current song started
        self._last: Track | None = None  # the song before this one, for "otra vez"
        self._opening: Track | None = None  # the song being opened right now
        self._cleared = 0  # bumped by "borrá la cola": a search in flight drops its song
        self._given_up: set = set()  # requests corrected while they were being searched
        self.mixer = mixer
        self.kick = kick
        self._resolve = resolve
        self._open = open_source
        self.log = log
        self.queue: deque = deque()
        self.now: Track | None = None
        self._starting = False
        self._gen = 0  # bumped by stop(): a start that was in flight drops its song
        self._start_lock = asyncio.Lock()  # one song starts at a time
        self._lookups = 0

    @property
    def busy(self) -> bool:
        return self.now is not None or bool(self.queue) or self._starting

    def has_last(self) -> bool:
        return self._last is not None

    async def handle(self, command, asked: str = "") -> str:
        """Runs one command and says what really happened. ``asked`` is the song
        as it was heard, before its title was corrected."""
        verb, arg = command
        if verb in PLAYS:
            return await self._play(str(arg or ""), asked=asked, when=verb)
        if verb == "refine":  # "Neblina" ... "de Anuel AA": the same request, complete
            return await self._refine(str(arg[0]), str(arg[1]), asked)
        if verb in ("skip", "next"):
            if verb == "next" and not self.queue:
                return "No hay más canciones en la cola. ¿Cuál pongo?"
            self._judge()
            track = await self._start_next()
            return (f"Paso a la siguiente: {spoken_title(track.title)}." if track else
                    "No hay más canciones en la cola, corto la música.")
        if verb == "clear":
            return self._clear()
        if verb == "drop":
            return await self._drop()
        if verb == "wrong":
            return await self._wrong()
        if verb == "remove":
            return self._remove(arg)
        if verb == "again":
            return await self._again()
        if verb == "promote":
            return await self._promote()
        if verb == "stop" and not self.busy and not self._lookups:
            return "Ya está todo parado."
        if verb == "stop":
            self.stop()
            return "Listo, corté la música."
        if verb == "pause":
            self.mixer.paused = True
            return "Pausada."
        if verb == "resume":
            if self.now is None and self.queue and not self._starting:
                track = await self._start_next()
                return (f"Pongo {spoken_title(track.title)}." if track else
                        "No pude poner esa canción.")
            self.mixer.paused = False
            self.kick()
            return "Sigue la música."
        if verb == "volume":
            return self._volume(arg)
        if verb == "now":
            return f"Está sonando {spoken_title(self.now.title)}." if self.now else "No está sonando nada."
        if verb == "queue":
            return self._queue_text()
        return ""

    async def _play(self, query: str, asked: str = "", when: str = "play") -> str:
        """``when``: "play" goes to the end of the queue, "play_next" right after the
        current song and "play_now" takes its place."""
        if not query.strip():
            return "¿Qué querés que ponga?"
        if len(self.queue) >= MAX_QUEUE:
            return f"La cola está llena ({MAX_QUEUE} canciones)."
        if self._lookups >= MAX_LOOKUPS:
            return "Esperá, todavía estoy buscando otras canciones."
        gen, cleared = self._gen, self._cleared
        queries = [q.strip() for q in query.split("|") if q.strip()]
        heard = [q.strip() for q in asked.split("|") if q.strip()]
        if len(heard) != len(queries):
            heard = queries
        self._lookups += 1
        tracks: list = []
        try:
            loop = asyncio.get_running_loop()
            for q, said in zip(queries, heard):
                found = list(await loop.run_in_executor(None, self._resolve, q) or [])
                for track in found:
                    track.asked = said
                tracks += found
        except MusicError as e:
            if not tracks:
                return str(e)
        except Exception as e:
            self.log(f"[Discord] music search failed: {e}")
            if not tracks:
                return "No pude buscar esa canción."
        finally:
            self._lookups -= 1
        if gen != self._gen or cleared != self._cleared:  # stopped, left or cleared meanwhile
            return "Cancelé esa canción."
        tracks = [t for t in tracks if t.asked not in self._given_up]
        if self._given_up.intersection(heard):
            self._given_up.difference_update(heard)
            if not tracks:
                return ""  # the complete request is already on its way
        if not tracks:
            return "No encontré esa canción."
        if len(tracks) == 1 and (said := await self._already(tracks[0], when)):
            return said
        room = MAX_QUEUE - len(self.queue)
        if room <= 0:
            return f"La cola está llena ({MAX_QUEUE} canciones)."
        tracks = tracks[:room]
        several = len(queries) > 1
        idle = self.now is None and not self._starting
        if when == "play" and not idle:
            self.queue.extend(tracks)
        else:  # idle with a queue: after "esa no es", what he asks for goes first
            self.queue.extendleft(reversed(tracks))
        if when == "play_now":
            self._judge()
        if idle or when == "play_now":
            started = await self._start_next()
            if started is None:
                return ("Cancelé esa canción." if gen != self._gen else
                        "No pude poner esa canción.")
            name = spoken_title(started.title)
            if several and len(tracks) > 1:
                rest = ", ".join(spoken_title(t.title) for t in tracks[1:_SHOWN_IN_QUEUE + 1])
                return f"Pongo {name}. Después vienen: {rest}."
            if len(tracks) > 1:
                return f"Agregué {len(tracks)} canciones. Arranco con {name}."
            return f"Pongo {name}."
        was_paused = self.mixer.paused
        if was_paused:  # asking for more music means "play"
            self.mixer.paused = False
            self.kick()
        if len(tracks) > 1:
            reply = f"Agregué {len(tracks)} canciones a la cola"
        elif when == "play_next":
            reply = f"Después de esta va {spoken_title(tracks[0].title)}"
        else:
            reply = (f"Agregué {spoken_title(tracks[0].title)} a la cola "
                     f"(va en el puesto {len(self.queue)})")
        return reply + (" y sigo con la música." if was_paused else ".")

    async def _already(self, track: Track, when: str) -> str:
        """Asked again for a song that is playing or waiting: never put it twice."""
        name = spoken_title(track.title)
        current = self._opening or self.now
        if current is not None and current.query == track.query:
            if self.mixer.paused:
                self.mixer.paused = False
                self.kick()
                return f"Sigue {name}."
            return f"Esa ya está sonando: {name}."
        for i, waiting in enumerate(self.queue):
            if waiting.query == track.query:
                if when == "play" and current is not None:
                    return f"{name} ya está en la cola, en el puesto {i + 1}."
                del self.queue[i]  # it moves to where he wants it now
                break
        return ""

    def _judge(self, right: bool | None = None) -> None:
        """Tell whoever learns whether the song playing was the one asked for;
        without a verdict, one heard for a while was."""
        track = self.now
        if track is None or self.verdict is None or not track.asked:
            return
        if right is None:
            if self.clock() - self._since < HEARD_S:
                return
            right = True
        try:
            self.verdict(track, right)
        except Exception as e:
            self.log(f"[Discord] could not learn from a song: {e}")

    def _clear(self) -> str:
        n = len(self.queue)
        self._cleared += 1
        self.queue.clear()
        if not n:
            return "La cola ya estaba vacía."
        gone = "Borré la cola: era una canción" if n == 1 else f"Borré la cola: eran {n} canciones"
        return gone + (f". Sigue sonando {spoken_title(self.now.title)}." if self.now else ".")

    async def _drop(self) -> str:
        """Only the song playing goes away; the queue stays."""
        if self.now is None and not self._starting:
            return "No está sonando nada."
        if not self.queue:
            self.stop()
            return "Listo, la quité."
        self._judge()
        track = await self._start_next()
        return (f"La quité. Ahora va {spoken_title(track.title)}." if track else "Listo, la quité.")

    async def _wrong(self) -> str:
        """"Esa no es": it is taken off and never offered again for those words."""
        if self.now is None and not self._starting:
            return "No está sonando nada. ¿Cuál querés?"
        self._judge(False)
        self._gen += 1  # a search still running for the same mistake is dropped
        self.now = None
        self.mixer.paused = False
        self.mixer.set_music(None)
        return "Perdón, la quité. Decime el título y quién la canta."

    def _remove(self, which) -> str:
        items = list(self.queue)
        if not items:
            return "La cola está vacía."
        at = None
        if isinstance(which, int):
            at = len(items) - 1 if which == -1 else which - 1
        else:
            scores = [max(_alike(which, t.asked), _alike(which, spoken_title(t.title)),
                          1.0 if _plain(which) in _plain(f"{t.title} {t.asked}") else 0.0) for t in items]
            if max(scores) >= SOUNDS_ALIKE:
                at = scores.index(max(scores))
        if at is None or not 0 <= at < len(items):
            return "Esa no está en la cola. " + self._queue_text()
        track = items[at]
        del self.queue[at]
        return f"Saqué {spoken_title(track.title)} de la cola."

    async def _again(self) -> str:
        track = self.now or self._last
        if track is None:
            return "No hay ninguna canción para repetir."
        self.queue.appendleft(Track(track.title, track.query, track.asked))
        started = await self._start_next()
        return (f"Va de nuevo {spoken_title(started.title)}." if started else
                "No pude ponerla de nuevo.")

    async def _promote(self) -> str:
        """"Ponla ya": the last song asked for stops waiting."""
        if not self.queue:
            return (f"Ya está sonando {spoken_title(self.now.title)}." if self.now else
                    "¿Cuál pongo?")
        self.queue.rotate(1)
        track = await self._start_next()
        return f"Pongo {spoken_title(track.title)}." if track else "No pude poner esa canción."

    async def _refine(self, old: str, new: str, asked: str) -> str:
        """The rest of a title came in the next phrase: the half request goes away."""
        at = next((i for i, t in enumerate(self.queue) if t.asked == old), None)
        if at is not None:
            del self.queue[at]
            return await self._play(new, asked=asked)
        if self.now is not None and self.now.asked == old:
            return await self._play(new, asked=asked, when="play_now")
        self._given_up.add(old)  # still being searched
        return await self._play(new, asked=asked)

    def state(self) -> str:
        """What is playing, for her brain, so she never says a song plays when it does not."""
        if not self.busy:
            return ""
        if self.now is not None:
            head = f"suena {spoken_title(self.now.title)}" + (" (en pausa)" if self.mixer.paused else "")
        else:
            head = "nada suena todavía"
        items = list(self.queue)[:_SHOWN_IN_QUEUE]
        if items:
            head += "; en cola: " + ", ".join(f"{i}. {spoken_title(t.title)}" for i, t in enumerate(items, 1))
        return f"[MÚSICA EN LA LLAMADA: {head}]"

    async def _start_next(self) -> Track | None:
        gen = self._gen
        async with self._start_lock:
            if gen != self._gen:
                return None
            self._starting = True
            try:
                return await self._open_next(gen)
            finally:
                self._starting = False

    async def _open_next(self, gen: int) -> Track | None:
        loop = asyncio.get_running_loop()
        while self.queue:
            track = self._opening = self.queue.popleft()
            try:
                source = await loop.run_in_executor(None, self._open, track)
            except Exception as e:
                self.log(f"[Discord] could not play {track.title}: {e}")
                continue
            finally:
                self._opening = None
            if gen != self._gen:  # stopped or left while it was opening
                _cleanup(source)
                return None
            if self.now is not None:
                self._last = self.now
            self.now, self._since = track, self.clock()
            self.mixer.paused = False
            self.mixer.set_music(source)
            self.log(f"[Discord] música: {track.title}")
            self.kick()
            return track
        self.now = None
        self.mixer.set_music(None)
        return None

    def music_ended(self) -> None:
        """Called on the event loop when the mixer finished a song."""
        if self._starting:  # a skip is already opening the next one
            return
        self._judge()
        self._last, self.now = self.now or self._last, None
        asyncio.get_running_loop().create_task(self._start_next())

    def stop(self) -> None:
        self._gen += 1
        self._judge()
        self.queue.clear()
        self._last, self.now = self.now or self._last, None
        self.mixer.paused = False
        self.mixer.set_music(None)

    def _volume(self, arg) -> str:
        current = int(self.mixer.volume)
        if arg == "+":
            value = current + VOLUME_STEP
        elif arg == "-":
            value = current - VOLUME_STEP
        else:
            value = int(arg)
        self.mixer.volume = max(0, min(100, value))
        return f"Volumen al {self.mixer.volume}%."

    def _queue_text(self) -> str:
        if not self.queue:
            return "La cola está vacía."
        items = list(self.queue)
        shown = ", ".join(f"{i}. {spoken_title(t.title)}"
                          for i, t in enumerate(items[:_SHOWN_IN_QUEUE], 1))
        more = len(items) - _SHOWN_IN_QUEUE
        return f"Sigue: {shown}" + (f" y {more} más." if more > 0 else ".")
