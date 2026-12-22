# -*- coding: utf-8 -*-
"""
open_app.py — Intelligent application finder and launcher with Windows protocol support for ERIS.
"""
import os
import glob
import shlex
import shutil
import subprocess
import webbrowser
import traceback

def find_executable(app_name: str) -> str | None:
    """An installed program or shortcut named like the request, or None.

    Only looks where programs are installed (Start menu and Desktop shortcuts,
    Program Files, the per-user Programs folder, System32), never in tool caches,
    documents or scripts. Every word the owner said must be a whole word of the
    file's name ("word" never matches "antiword"); an exact name wins.
    """
    said = _norm(app_name).split()
    if not said:
        return None
    try:
        from actions.path_helper import get_desktop_path
        desktop_dir = str(get_desktop_path())
    except Exception:
        desktop_dir = os.path.join(os.path.expanduser("~"), "Desktop")
    env = os.environ.get
    shortcut_dirs = [
        os.path.join(env("ProgramData", "C:\\ProgramData"), "Microsoft", "Windows", "Start Menu", "Programs"),
        os.path.join(env("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
        desktop_dir,
    ]
    program_dirs = [
        env("ProgramFiles", "C:\\Program Files"),
        env("ProgramFiles(x86)", "C:\\Program Files (x86)"),
        os.path.join(env("LocalAppData", ""), "Programs"),
        os.path.join(env("SystemRoot", "C:\\Windows"), "System32"),
    ]
    skip = {"windowsapps", "redist", "uninst", "drivers", "temp", "cache", "installer"}

    def scan(dirs, ext, max_depth):
        partial = None
        for base in dirs:
            if not base or not os.path.isdir(base):
                continue
            for root, sub, files in os.walk(base):
                if root.count(os.sep) - base.count(os.sep) >= max_depth:
                    sub.clear()
                sub[:] = [d for d in sub if d.lower() not in skip]
                for file in files:
                    stem, e = os.path.splitext(file)
                    if e.lower() != ext:
                        continue
                    words = _norm(stem).split()
                    if words == said:
                        return os.path.join(root, file)
                    if partial is None and all(w in words for w in said):
                        partial = os.path.join(root, file)
        return partial

    return scan(shortcut_dirs, ".lnk", 6) or scan(program_dirs, ".exe", 4)


def open_app(parameters: dict, response=None, player=None) -> str:
    """Launch local desktop applications based on user request."""
    app_name = parameters.get("app_name", "").strip()
    if not app_name:
        return "Error: Se requiere el parámetro 'app_name'."

    app_lower = app_name.lower().strip()

    try:
        # Check URLs
        if app_lower.startswith("http://") or app_lower.startswith("https://") or app_lower.endswith(".com") or app_lower.endswith(".org") or app_lower.endswith(".net") or app_lower.endswith(".es") or app_lower.endswith(".cl"):
            url = app_name if app_lower.startswith("http") else f"https://{app_name}"
            webbrowser.open(url)
            if player: player.write_log(f"🌐 Abriendo web: '{url}'.")
            return f"Abriendo web: {url}"

        # Web apps — always open in browser
        web_apps = {
            "youtube": "https://www.youtube.com",
            "google": "https://www.google.com",
            "gmail": "https://mail.google.com",
            "maps": "https://maps.google.com",
            "reddit": "https://www.reddit.com",
            "twitter": "https://twitter.com",
            "x": "https://x.com",
            "facebook": "https://www.facebook.com",
            "instagram": "https://www.instagram.com",
            "tiktok": "https://www.tiktok.com",
            "twitch": "https://www.twitch.tv",
            "netflix": "https://www.netflix.com",
            "github": "https://github.com",
            "stackoverflow": "https://stackoverflow.com",
            "wikipedia": "https://www.wikipedia.com",
            "chatgpt": "https://chatgpt.com",
            "notion": "https://www.notion.so",
            "linkedin": "https://www.linkedin.com",
            "amazon": "https://www.amazon.com",
            "mercadolibre": "https://www.mercadolibre.com",
            "claude": "https://claude.ai",
            "deepseek": "https://chat.deepseek.com",
        }
        if app_lower in web_apps:
            webbrowser.open(web_apps[app_lower])
            if player: player.write_log(f"🌐 Abriendo {app_name}: '{web_apps[app_lower]}'.")
            return f"Abriendo {app_name}: {web_apps[app_lower]}"

        # ── Linux / macOS: binario real (PATH) + .desktop + detach ──
        if os.name != "nt":
            _aliases = {
                "chrome": "google-chrome", "google chrome": "google-chrome",
                "firefox": "firefox", "terminal": "foot",
                "explorador de archivos": "xdg-open", "file manager": "xdg-open",
            }
            # Navegador genérico: no es un binario único — abrir en el navegador
            # por defecto (webbrowser usa xdg-open en Wayland/X11).
            if app_lower in ("navegador", "navegador web", "browser", "internet",
                             "web browser", "navegador de internet"):
                for _b in ("google-chrome", "chromium", "brave", "firefox",
                           "microsoft-edge", "vivaldi", "opera"):
                    _be = shutil.which(_b)
                    if _be:
                        subprocess.Popen([_be], start_new_session=True,
                                         stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
                        if player:
                            player.write_log(f"🌐 Abriendo navegador: '{_b}'.")
                        return f"Navegador '{_b}' iniciado."
                webbrowser.open("https://www.google.com")
                if player:
                    player.write_log("🌐 Abriendo navegador por defecto.")
                return "Navegador por defecto iniciado."
            _target = _aliases.get(app_lower, app_lower)
            exe = shutil.which(_target) or shutil.which(app_lower)
            if not exe:
                # Buscar .desktop (nombre exacto o parcial) y usar su Exec=
                for _d in ("/usr/share/applications",
                           "/usr/local/share/applications",
                           os.path.expanduser("~/.local/share/applications")):
                    if not os.path.isdir(_d):
                        continue
                    _dp = os.path.join(_d, f"{_target}.desktop")
                    if not os.path.isfile(_dp):
                        _cands = glob.glob(os.path.join(_d, f"*{_target}*.desktop"))
                        _dp = _cands[0] if _cands else ""
                    if _dp and os.path.isfile(_dp):
                        try:
                            for _line in open(_dp, encoding="utf-8"):
                                if _line.startswith("Exec="):
                                    _cmd = shlex.split(_line[5:].split("%")[0])
                                    if _cmd:
                                        subprocess.Popen(_cmd, start_new_session=True,
                                                         stdout=subprocess.DEVNULL,
                                                         stderr=subprocess.DEVNULL)
                                        if player:
                                            player.write_log(f"🚀 Abriendo aplicación: '{app_name}' ({os.path.basename(_dp)}).")
                                        return (f"Aplicación '{app_name}' iniciada "
                                                f"({os.path.basename(_dp)}).")
                        except Exception:
                            pass
            if exe:
                subprocess.Popen([exe], start_new_session=True,
                                 stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
                if player:
                    player.write_log(f"🚀 Abriendo aplicación: '{app_name}'.")
                return f"Aplicación '{app_name}' iniciada correctamente (Ruta: {exe})."

        return _open_windows_app(app_name, player)

    except Exception as e:
        traceback.print_exc()
        return f"Error intentando abrir '{app_name}': {str(e)}"


# ── Windows: installed apps from the Start menu (desktop and Store apps) ──

import time
import unicodedata
import difflib

WINDOW_WAIT = 15.0  # seconds to wait for the app's window
OTHER_WINDOW_GRACE = 6.0  # extra wait for the app's own window when another one appeared
_START_APPS_TTL = 600.0
_start_apps_cache: tuple = (0.0, [])

# Spanish (and short) names the owner says -> the Start menu name
_ALIASES = {
    "calculadora": "calculator", "bloc de notas": "notepad", "notas adhesivas": "sticky notes",
    "notas rapidas": "sticky notes", "ajustes": "configuracion", "configuracion de windows": "configuracion",
    "settings": "configuracion", "reloj": "clock", "alarmas": "clock", "tiempo": "weather",
    "clima": "weather", "el tiempo": "weather", "fotos": "photos", "recortes": "snipping tool",
    "herramienta de recortes": "snipping tool", "grabadora de sonido": "sound recorder",
    "grabadora de voz": "sound recorder", "reproductor multimedia": "media player",
    "tienda": "microsoft store", "microsoft tienda": "microsoft store", "seguridad de windows": "windows security",
    "antivirus": "windows security", "administrador de tareas": "task manager", "task manager": "task manager",
    "explorador de archivos": "file explorer", "explorador": "file explorer", "archivos": "file explorer",
    "panel de control": "control panel", "camara": "camera", "edge": "microsoft edge",
    "vs code": "visual studio code", "vscode": "visual studio code", "code": "visual studio code",
    "obs": "obs studio", "writer": "libreoffice writer", "calc": "libreoffice calc",
    "impress": "libreoffice impress", "vlc": "vlc media player", "acrobat": "adobe acrobat",
    "pdf": "adobe acrobat", "lector de pdf": "adobe acrobat", "nvidia": "nvidia app",
    "epic": "epic games launcher", "epic games": "epic games launcher", "gog": "gog galaxy",
    "virtualbox": "oracle virtualbox", "mysql": "mysql workbench 8.0 ce", "rider": "jetbrains rider",
    "xbox": "xbox", "to do": "microsoft to do", "tareas": "microsoft to do", "teams": "microsoft teams",
    "telefono": "phone link", "enlace movil": "phone link", "paint": "paint", "terminal": "terminal",
    "consola": "terminal", "simbolo del sistema": "command prompt", "cmd": "command prompt",
    "powershell": "windows powershell", "github desktop": "github", "7zip": "7-zip file manager", "7-zip": "7-zip file manager",
}
_OFFICE_TWINS = {"word": "LibreOffice Writer", "microsoft word": "LibreOffice Writer",
                 "excel": "LibreOffice Calc", "microsoft excel": "LibreOffice Calc",
                 "powerpoint": "LibreOffice Impress", "microsoft powerpoint": "LibreOffice Impress",
                 "chrome": "Microsoft Edge", "google chrome": "Microsoft Edge"}
_SKIP_WORDS = ("uninstall", "desinstal", "reset preferences", "release notes", "readme", "a prueba de errores",
               "safe mode",
               "documentation", "documentacion", "help", "ayuda", "website", "en la web", "license")


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text).lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.replace("-", " ").replace("_", " ").split())


def _start_apps() -> list:
    """(name, AppID) for every app in the Start menu, desktop and Store apps alike."""
    global _start_apps_cache
    stamp, apps = _start_apps_cache
    if apps and time.time() - stamp < _START_APPS_TTL:
        return apps
    try:
        import json as _json
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
            capture_output=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        data = _json.loads(out.stdout.decode("utf-8", "replace") or "[]")
        if isinstance(data, dict):
            data = [data]
        apps = [(d.get("Name") or "", d.get("AppID") or "") for d in data if d.get("AppID")]
    except Exception as exc:
        print(f"[open_app] Get-StartApps failed: {exc}")
        apps = []
    _start_apps_cache = (time.time(), apps)
    return apps


def _find_start_app(app_name: str, apps: list):
    """Best Start menu entry for what the owner said, or None."""
    said = _norm(app_name)
    wanted = {said, _norm(_ALIASES.get(said, said))}
    usable = [(n, a) for n, a in apps if n and not any(w in _norm(n) for w in _SKIP_WORDS)]
    for name, appid in usable:  # exact name
        if _norm(name) in wanted:
            return name, appid
    for target in wanted:  # every word of the request in the name; shortest wins
        words = target.split()
        hits = [(n, a) for n, a in usable
                if words and all(w in _norm(n).split() for w in words)]
        if hits:
            return min(hits, key=lambda h: len(h[0]))
    return None


def _launch_appid(appid: str) -> None:
    # Fixed argv, no shell: explorer opens desktop and Store apps alike.
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{appid}"])


def _top_windows() -> dict:
    """Visible top-level windows with a title: {hwnd: title}."""
    if os.name != "nt":
        return {}
    import ctypes
    import ctypes.wintypes as wt
    user32 = ctypes.windll.user32
    found = {}

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def _cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                found[hwnd] = buf.value
        return True

    user32.EnumWindows(_cb, 0)
    return found


_GENERIC_WORDS = {"app", "microsoft", "windows", "media", "player", "studio", "desktop", "manager",
                  "file", "the", "for", "del", "las", "los", "con", "64 bit"}


def _name_words(*names) -> set:
    """Distinctive words of an app's name, used to recognise its windows."""
    return {w for n in names for w in _norm(n).split() if len(w) >= 3 and w not in _GENERIC_WORDS}


def _window_program(hwnd) -> str:
    """Executable name (no extension, lowercase) of the process that owns a window, or ""."""
    if os.name != "nt":
        return ""
    try:
        import ctypes
        import ctypes.wintypes as wt
        pid = wt.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(wt.HWND(hwnd), ctypes.byref(pid))
        if not pid.value:
            return ""
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ""
        try:
            size = wt.DWORD(1024)
            buf = ctypes.create_unicode_buffer(size.value)
            if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return ""
            return os.path.splitext(os.path.basename(buf.value))[0].lower()
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return ""


def _belongs_to(hwnd, title: str, words: set) -> bool:
    """The window's title or the program that owns it carries a word of the app's name."""
    if words & set(_norm(title).split()):
        return True
    program = _norm(_window_program(hwnd) or "")
    return bool(program) and any(w in program for w in words)


def _wait_new_window(before: dict, names=()) -> str:
    """Title of the window the launch opened. A new window whose title shares a word
    with the app's name wins; any other new window (another app may open late) is
    only accepted when no better one shows up within OTHER_WINDOW_GRACE seconds."""
    words = _name_words(*names)
    deadline = time.time() + WINDOW_WAIT
    other, other_since = "", 0.0
    while time.time() < deadline:
        new = [(h, t) for h, t in _top_windows().items() if h not in before]
        for hwnd, title in new:
            if _belongs_to(hwnd, title, words):
                return title
        if new and not other:
            other, other_since = new[0][1], time.time()
        if other and time.time() - other_since >= OTHER_WINDOW_GRACE:
            return other
        time.sleep(0.3)
    return other


def _is_program_match(app_name: str, path: str) -> bool:
    """A file found on disk is only launched when it is a program or shortcut whose
    own name holds every word the owner said (never a script, document or a name
    that merely contains the word, like antiword for word)."""
    stem, ext = os.path.splitext(os.path.basename(path))
    if ext.lower() not in (".exe", ".lnk"):
        return False
    said = _norm(app_name).split()
    have = _norm(stem).split()
    return bool(said) and all(w in have for w in said)


def _open_windows_app(app_name: str, player=None) -> str:
    before = _top_windows()
    system = {"notepad": "notepad.exe", "bloc de notas": "notepad.exe"}
    exe = system.get(_norm(app_name))
    label = app_name
    if exe:
        label = "Notepad"
        subprocess.Popen([exe])
    else:
        apps = _start_apps()
        hit = _find_start_app(app_name, apps)
        if hit:
            label, appid = hit
            _launch_appid(appid)
        else:
            path = find_executable(app_name)
            if path and not _is_program_match(app_name, path):
                path = None
            if not path:
                names = [n for n, _ in apps if not any(w in _norm(n) for w in _SKIP_WORDS)]
                close = difflib.get_close_matches(app_name, names, n=3, cutoff=0.4)
                close += [n for n in names if _norm(app_name) in _norm(n) and n not in close][:3]
                twin = _OFFICE_TWINS.get(_norm(app_name))
                if twin:
                    close = [n for n in names if n == twin] + close
                hint = f" Parecidos instalados: {', '.join(dict.fromkeys(close))}." if close else ""
                return f"No encontré '{app_name}' instalado en esta PC.{hint}"
            label = os.path.splitext(os.path.basename(path))[0]
            if path.lower().endswith(".exe"):
                subprocess.Popen([path])  # fixed argv, no shell
            else:
                os.startfile(path)
    if player:
        player.write_log(f"🚀 Abriendo aplicación: '{label}'.")
    title = _wait_new_window(before, (label, app_name))
    if title:
        return f"Abrí {label}. Ventana: {title}."
    words = _name_words(label, app_name)
    if any(_belongs_to(h, t, words) for h, t in before.items()):
        return f"{label} ya estaba abierta: la dejé al frente."
    return (f"Lancé {label}, pero todavía no veo una ventana nueva: puede estar cargando "
            f"o ya estaba abierta (en ese caso queda al frente).")
