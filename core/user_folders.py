"""The folders the owner really sees (Desktop, Documents, Pictures...).

With OneDrive the Desktop he looks at is ``~/OneDrive/Desktop`` while
``~/Desktop`` may still exist as a leftover nobody opens: files ERIS "left on
the desktop" went there and he never found them. ``folder`` asks Windows (XDG on
Linux) and ``redirect_args`` fixes the paths a model writes before a tool runs.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# kind: (Windows CSIDL, default name, other names people and models write, XDG key)
_KINDS = {
    "desktop": (0x10, "Desktop", ("Escritorio",), "XDG_DESKTOP_DIR"),
    "documents": (0x05, "Documents", ("Documentos", "Mis documentos"), "XDG_DOCUMENTS_DIR"),
    "pictures": (0x27, "Pictures", ("Imágenes", "Imagenes"), "XDG_PICTURES_DIR"),
    "videos": (0x0E, "Videos", ("Vídeos",), "XDG_VIDEOS_DIR"),
    "music": (0x0D, "Music", ("Música", "Musica"), "XDG_MUSIC_DIR"),
    "downloads": (None, "Downloads", ("Descargas",), "XDG_DOWNLOAD_DIR"),
}
_PROFILE = 0x28
_DOWNLOADS_ID = "{374DE290-123F-4565-9164-39C4925E467B}"
_BY_NAME = {name.lower(): kind for kind, (_, default, others, _x) in _KINDS.items()
            for name in (default, *others)}
_NAMES = "|".join(sorted((re.escape(n) for n in _BY_NAME), key=len, reverse=True))
# Arguments that are words for people or programs, not places.
_NOT_PATHS = frozenset({"content", "text", "message", "goal", "body", "prompt", "query", "description",
                        "subject", "details", "new_text", "old_text", "caption"})


def free_path(path: Path) -> Path:
    """The same path, or 'name (1)' when something is there already: nothing is ever written over."""
    n, free = 0, path
    while free.exists():
        n += 1
        free = path.with_name(f"{path.stem} ({n}){path.suffix}")
    return free


def _csidl(number: int) -> Path | None:
    import ctypes
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, number, None, 0, buf) != 0 or not buf.value:
        return None
    return Path(buf.value)


def _downloads() -> Path | None:
    import winreg
    key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
        return Path(os.path.expandvars(winreg.QueryValueEx(k, _DOWNLOADS_ID)[0]))


def _windows(kind: str) -> Path | None:
    number = _KINDS[kind][0]
    # another home (a test, another account) never gets this account's folders
    if _csidl(_PROFILE) != Path.home():
        return None
    return _downloads() if number is None else _csidl(number)


def folder(kind: str) -> Path:
    """The real ``desktop``/``documents``/``pictures``/``videos``/``music``/``downloads``."""
    _, default, _others, xdg = _KINDS[kind]
    real = None
    try:
        if os.name == "nt":
            real = _windows(kind)
        else:
            from actions.path_helper import _xdg_dir
            real = _xdg_dir(xdg)
    except Exception:
        real = None
    return real if real and real.is_dir() else Path.home() / default


def _pattern() -> re.Pattern:
    home = r"[\\/]+".join(re.escape(part) for part in re.split(r"[\\/]+", str(Path.home())))
    start = rf"(?:{home}|~|%USERPROFILE%|\$env:USERPROFILE|\$HOME|\$\{{HOME\}})"
    return re.compile(rf"(?<![\w.]){start}[\\/]+({_NAMES})(?![\w.-])((?:[\\/][^\"'<>|\n]*)?)", re.IGNORECASE)


def redirect(text: str) -> str:
    """``text`` with every ``~/Desktop``-like folder replaced by the real one.

    A full path that already exists as written is left alone."""
    def real(m: re.Match) -> str:
        there = folder(_BY_NAME[m[1].lower()])
        written = Path(os.path.expandvars(os.path.expanduser(m[0].strip())))
        if m[2].strip("\\/ ") and written.exists():
            return m[0]
        return str(there) + m[2]
    return _pattern().sub(real, text)


def redirect_args(args: dict, tool: str = "") -> dict:
    """A tool's arguments with the paths pointing where the owner really looks.
"""
    if not isinstance(args, dict):
        return args
    try:
        return {k: redirect(v) if isinstance(v, str) and k not in _NOT_PATHS and len(v) < 4000 else v
                for k, v in args.items()}
    except Exception:
        return args
