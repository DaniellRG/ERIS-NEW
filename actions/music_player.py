import os
import shutil
import subprocess
import sys
from pathlib import Path

from core.user_folders import folder as user_folder

MEDIA_EXTS = {
    ".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".wma",
    ".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm", ".m4v",
    ".mpg", ".mpeg", ".3gp",
}

_AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".wma"}


def _music_dirs() -> list[Path]:
    """Carpetas de música PORTABLES (sin rutas Windows hardcodeadas).
    Extra: ERIS_MUSIC_DIRS (separadas por os.pathsep)."""
    dirs = [
        user_folder("music"),
        Path.home() / "Música",
        user_folder("downloads"),
    ]
    env = os.environ.get("ERIS_MUSIC_DIRS", "")
    for extra in env.split(os.pathsep):
        if extra.strip():
            dirs.append(Path(extra.strip()).expanduser())
    if os.name == "nt":
        drives = [Path(f"{d}:\\Music") for d in "CDEFGH"]
        dirs.extend(p for p in drives if p.exists())
    return dirs


def _find_media_files(query: str = "") -> list[Path]:
    """Songs and videos of the PC; with a query, the songs whose name has all its words."""
    from core.pc_music import _words
    wanted, files = _words(query), []
    if query and not wanted:
        return []
    for folder in dict.fromkeys(_music_dirs()):
        for top, _, names in os.walk(folder):
            for name in names:
                path = Path(top, name)
                kinds = _AUDIO_EXTS if query else MEDIA_EXTS
                if path.suffix.lower() in kinds and wanted <= _words(path.stem):
                    files.append(path)
    return files


def _open_path(path: Path) -> None:
    """Abre un archivo con el reproductor por defecto. Multiplataforma."""
    p = str(path)
    if os.name == "nt":
        os.startfile(p)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", p])
    else:
        # Linux/Wayland: xdg-open respeta la app por defecto (mpv/vlc/etc.).
        opener = shutil.which("xdg-open") or "xdg-open"
        subprocess.Popen(
            [opener, p],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )


def _play_path(path: Path, player=None) -> str:
    """A file he names: only sound and video, because opening a program would run it."""
    if not path.exists():
        return f"No encontré el archivo: {path}"
    if path.suffix.lower() not in MEDIA_EXTS:
        return f"No reconozco el formato {path.suffix}. Soporto: {', '.join(sorted(MEDIA_EXTS))}"
    return _play_file(path, player)


def _play_file(path: Path, player=None) -> str:
    """Open a file in his player and say it sounds only when it does."""
    from core import pc_music
    try:
        return pc_music.start(lambda: _open_path(path), path.stem, "el reproductor")
    except OSError as e:
        return f"No pude reproducir {path.name}: {str(e)[:80]}"


# What he may call each order, and what it is for core.pc_music.
_ORDERS = {"pause": "pause", "pausar": "pause", "stop": "stop", "detener": "stop", "resume": "play", "seguir": "play",
           "next": "next", "siguiente": "next", "previous": "previous", "anterior": "previous"}


def music_player(parameters: dict = None, player=None) -> str:
    from core import pc_music
    params = parameters or {}
    action = (params.get("action") or "play").lower()
    query = params.get("query") or " ".join(filter(None, (params.get("artist"), params.get("song"))))
    path_str = params.get("path", "")
    volume = params.get("volume")

    # ── Play a specific file by path (any format, any location) ──
    if action in ("play_file", "abrir", "reproducir_archivo"):
        if not path_str:
            return "Necesito la ruta del archivo. Usá 'path'."
        return _play_path(Path(path_str), player)

    # ── Play by search query ──
    if action in ("play", "reproducir", "poner"):
        if path_str and Path(path_str).exists():
            return _play_path(Path(path_str), player)
        if query:
            files = _find_media_files(query)
            if files:
                return _play_file(files[0], player)
        return pc_music.play(query)

    elif action in ("now", "que_suena", "what", "sonando"):
        return pc_music.what()

    elif action in ("show_card", "hide_card", "card_off"):  # the little player on his screen
        from core import music_watch
        return {"show_card": music_watch.show_card, "hide_card": music_watch.hide_card, "card_off": music_watch.card_off}[action]()

    elif action in ("seek", "adelantar", "retroceder"):
        return pc_music.seek(params.get("time"))

    elif action in _ORDERS:
        return pc_music.control(_ORDERS[action])

    elif action in ("volume", "volumen"):
        try:
            vol = int(volume or "50")
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            from comtypes import CLSCTX_ALL
            devices = AudioUtilities.GetSpeakers()
            iface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            v = iface.QueryInterface(IAudioEndpointVolume)
            v.SetMasterVolumeLevelScalar(max(0, min(100, vol)) / 100, None)
            return f"Volumen: {vol}%"
        except Exception as e:
            return f"Error de volumen: {str(e)[:80]}"

    elif action in ("list", "listar", "biblioteca"):
        files = _find_media_files()
        if not files:
            return "No encontré archivos multimedia."
        audio = [f for f in files if f.suffix in {".mp3",".wav",".flac",".m4a",".ogg",".aac",".wma"}]
        video = [f for f in files if f not in audio]
        lines = []
        if audio:
            lines.append(f"Audio ({len(audio)}): " + ", ".join(f.stem for f in audio[:8]))
            if len(audio) > 8:
                lines[-1] += f" y {len(audio)-8} más"
        if video:
            lines.append(f"Video ({len(video)}): " + ", ".join(f.stem for f in video[:5]))
            if len(video) > 5:
                lines[-1] += f" y {len(video)-5} más"
        return "\n".join(lines) if lines else "No hay archivos multimedia."

    elif action in ("shuffle", "aleatorio"):
        import random
        files = _find_media_files()
        if not files:
            return "No hay archivos para mezclar."
        random.shuffle(files)
        return _play_file(files[0], player)

    else:
        return (
            "Acciones:\n"
            "  play / reproducir — Busca y reproduce (query o path)\n"
            "  play_file / abrir — Reproduce un archivo específico (path)\n"
            "  now — Qué está sonando en esta PC\n"
            "  pause / resume / stop / next / previous — Control de lo que suena\n"
            "  show_card / hide_card / card_off — Reproductor chiquito en la pantalla\n"
            "  volume — Volumen del sistema (0-100)\n"
            "  list — Listar biblioteca\n"
            "  shuffle — Reproducir aleatorio\n\n"
            "Soporta audio: MP3, WAV, FLAC, M4A, OGG, AAC\n"
            "Soporta video: MP4, AVI, MKV, MOV, WMV, FLV, WEBM, MPG\n"
            "Usá 'path' para reproducir archivos de cualquier ubicación."
        )
