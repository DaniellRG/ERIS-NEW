"""What plays on this PC, asked to the system itself.

Every player (a browser tab, Spotify, VLC) tells Windows what it plays and lets it pause it;
on Linux it is MPRIS, through ``playerctl``. So "suena" is a fact and never a guess.
See odd/tasks/eris-pc-music.md.
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from datetime import datetime, timezone

LIMIT = 4.0  # seconds the system may take to answer
_APPS = {"spotify": "Spotify", "msedge": "Edge", "chrome": "Chrome", "firefox": "Firefox", "opera": "Opera", "brave": "Brave",
         "vlc": "VLC", "microsoft.zunemusic": "Reproductor multimedia", "microsoft.media.player": "Reproductor multimedia",
         "msedgewebview2": ""}  # a program with a web page inside: its name is not known here
# A page can play anything, and a browser tells the system that all of it is music.
_WEB = re.compile(r"firefox|chrom|msedge|opera|brave|vivaldi|webview|_crx_|^[0-9a-f]{16}$", re.I)
_LINUX_MUSIC = {"spotify", "spotifyd", "ncspot", "rhythmbox", "audacious", "elisa", "strawberry", "clementine", "lollypop",
                "amberol", "cmus", "mpd", "deezer", "tidal", "tidal-hifi", "gnome-music"}
_KINDS = {1: "music", 2: "video"}
_ORDERS = {"play": "try_play_async", "pause": "try_pause_async", "toggle": "try_toggle_play_pause_async", "next": "try_skip_next_async",
           "previous": "try_skip_previous_async", "stop": "try_stop_async"}


@dataclass(frozen=True)
class Track:
    """A song or video a program has open."""
    title: str
    artist: str = ""
    app: str = ""
    playing: bool = False
    position: float = 0.0  # seconds
    length: float = 0.0    # 0 when the program does not say it
    source: str = ""       # how the system calls the program
    kind: str = ""         # "music" or "video" when the program says it
    can: tuple = ("play", "pause", "next", "previous", "seek")


def app_name(source: str) -> str:
    """The name he knows of the program that plays."""
    name = re.sub(r"\.exe$", "", str(source).rsplit("!", 1)[-1], flags=re.I)
    if re.fullmatch(r"[0-9A-Fa-f]{16}", name):  # Firefox signs with a number of its own
        return "Firefox"
    name = re.sub(r"\.chromeprofile\..*$", "", name, flags=re.I)  # another profile of the same browser
    return _APPS.get(name.lower(), name)


def look() -> list:
    """Everything the programs have open to play, what sounds first; [] when there is nothing."""
    try:
        found = _sessions()
    except Exception:  # an old Windows, no package, no playerctl
        return []
    tracks = [Track(title=" ".join(s["title"].split()), artist=" ".join(s["artist"].split()), app=app_name(s["source"]),
                    playing=s["state"] == "playing", position=s["position"], length=s["length"], source=s["source"],
                    kind=s.get("kind", ""), can=s.get("can", Track.can))
              for s in found if s["title"].strip()]
    return sorted(tracks, key=lambda t: not t.playing)


def current() -> Track | None:
    """What sounds now, or None."""
    return next((t for t in look() if t.playing), None)


def plays_music(track: Track) -> bool:
    """Is it a song in a music program? What a browser plays never counts: it may be any video."""
    return track.kind == "music" and not _WEB.search(track.source)


def on_a_page(track: Track) -> bool:
    """Is it a tab of a browser?"""
    return bool(_WEB.search(track.source))


def available() -> bool:
    """Can this PC tell what plays?"""
    try:
        _sessions()
        return True
    except Exception:
        return False


def command(name: str, source: str = "") -> bool:
    """play, pause, toggle, next, previous or stop, for ``source`` or for what sounds (else what was paused)."""
    if not source:
        tracks = look()
        if not tracks:
            return False
        source = tracks[0].source
    try:
        return bool(_command(name, source))
    except Exception:
        return False


def seek(seconds: float, source: str) -> bool:
    """Go to that second of what a program plays. True when the program took the order."""
    try:
        return bool(_seek(max(0.0, seconds), source))
    except Exception:
        return False


def cover(source: str) -> bytes:
    """The picture of what a program plays, or b""."""
    if os.name != "nt":
        return b""
    try:
        return _wait(_windows_cover(source))
    except Exception:
        return b""


def _sessions() -> list:
    return _wait(_windows_sessions()) if os.name == "nt" else _linux_sessions()


def _command(name: str, source: str) -> bool:
    return _wait(_windows_command(name, source)) if os.name == "nt" else _linux_command(name, source)


def _seek(seconds: float, source: str) -> bool:
    if os.name == "nt":
        return _wait(_windows_seek(seconds, source))
    _playerctl("-p", source, "position", f"{seconds:.1f}")
    return True


# ── Windows: media sessions ──────────────────────────────────────────────────

_loop: asyncio.AbstractEventLoop | None = None
_loop_lock = threading.Lock()


def _wait(work, limit: float = LIMIT):
    """``work`` done in the loop these calls live in, from any thread."""
    global _loop
    with _loop_lock:
        if _loop is None:
            _loop = asyncio.new_event_loop()
            threading.Thread(target=_loop.run_forever, daemon=True, name="eris-media").start()
    return asyncio.run_coroutine_threadsafe(asyncio.wait_for(work, limit), _loop).result(limit + 1)


async def _windows_all() -> list:
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    return list((await Manager.request_async()).get_sessions())


async def _windows_sessions() -> list:
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status
    found = []
    for session in await _windows_all():
        try:
            about = await session.try_get_media_properties_async()
            info = session.get_playback_info()
            playing, line = info.playback_status == Status.PLAYING, session.get_timeline_properties()
            can = ("play", "pause", *(["next"] if info.controls.is_next_enabled else []),
                   *(["previous"] if info.controls.is_previous_enabled else []),
                   *(["seek"] if info.controls.is_playback_position_enabled else []))
            kind = _KINDS.get(int(about.playback_type or 0), "")
        except OSError:  # that program closed meanwhile, or is not ready
            continue
        position, length = line.position.total_seconds(), line.end_time.total_seconds()
        if playing and length:  # the program only writes it down now and then
            position += max(0.0, (datetime.now(timezone.utc) - line.last_updated_time).total_seconds())
        found.append({"title": about.title or "", "artist": about.artist or "", "source": session.source_app_user_model_id,
                      "state": "playing" if playing else "paused", "position": min(position, length), "length": length,
                      "kind": kind, "can": can})
    return found


async def _windows_command(name: str, source: str) -> bool:
    for session in await _windows_all():
        if session.source_app_user_model_id == source:
            return bool(await getattr(session, _ORDERS[name])())
    return False


async def _windows_seek(seconds: float, source: str) -> bool:
    for session in await _windows_all():
        if session.source_app_user_model_id == source:
            return bool(await session.try_change_playback_position_async(int(seconds * 10_000_000)))
    return False


async def _windows_cover(source: str) -> bytes:
    from winrt.windows.storage.streams import Buffer, InputStreamOptions
    for session in await _windows_all():
        if session.source_app_user_model_id == source:
            picture = (await session.try_get_media_properties_async()).thumbnail
            if picture is None:
                return b""
            stream = await picture.open_read_async()
            held = Buffer(stream.size)
            await stream.read_async(held, held.capacity, InputStreamOptions.READ_AHEAD)
            return bytes(held)
    return b""


# ── Linux: MPRIS ─────────────────────────────────────────────────────────────

def _playerctl(*args) -> str:
    program = shutil.which("playerctl")
    if not program:
        raise OSError("playerctl is not installed")
    done = subprocess.run([program, *args], capture_output=True, text=True, encoding="utf-8", timeout=LIMIT)
    return done.stdout


def _linux_sessions() -> list:
    shape = "{{playerName}}\t{{status}}\t{{title}}\t{{artist}}\t{{position}}\t{{mpris:length}}"
    found = []
    for line in _playerctl("-a", "metadata", "--format", shape).splitlines():
        parts = line.split("\t")
        if len(parts) != 6:
            continue
        position, length = (float(p) / 1e6 if p.strip().isdigit() else 0.0 for p in parts[4:])
        found.append({"title": parts[2], "artist": parts[3], "source": parts[0], "state": parts[1].lower(),
                      "position": position, "length": length, "kind": "music" if parts[0].lower() in _LINUX_MUSIC else ""})
    return found


def _linux_command(name: str, source: str) -> bool:
    _playerctl("-p", source, "play-pause" if name == "toggle" else name)
    return True
