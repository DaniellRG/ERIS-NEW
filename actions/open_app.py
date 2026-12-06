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

def find_executable(app_name: str) -> str:
    """Scan standard system folders recursively to find executable, desktop link, or document matching name."""
    app_lower = app_name.lower().strip()
    
    # 1. Prioritize scanning shortcut files (.lnk) in Start Menu and Desktop first
    try:
        from actions.path_helper import get_desktop_path
        desktop_dir = str(get_desktop_path())
    except Exception:
        desktop_dir = os.path.join(os.path.expanduser("~"), "Desktop")

    start_menu_dirs = [
        os.path.join(os.environ.get("ProgramData", "C:\\ProgramData"), "Microsoft\\Windows\\Start Menu\\Programs"),
        os.path.join(os.environ.get("APPDATA", ""), "Microsoft\\Windows\\Start Menu\\Programs"),
        desktop_dir
    ]
    
    # First pass: Exact match in shortcuts (.lnk)
    for base_dir in start_menu_dirs:
        if not base_dir or not os.path.exists(base_dir):
            continue
        for root, dirs, files in os.walk(base_dir):
            for file in files:
                if file.lower().endswith(".lnk"):
                    file_name_no_ext = os.path.splitext(file)[0].lower().strip()
                    if app_lower == file_name_no_ext:
                        return os.path.join(root, file)
                        
    # Second pass: Partial match in shortcuts (.lnk)
    for base_dir in start_menu_dirs:
        if not base_dir or not os.path.exists(base_dir):
            continue
        for root, dirs, files in os.walk(base_dir):
            for file in files:
                if file.lower().endswith(".lnk"):
                    file_name_no_ext = os.path.splitext(file)[0].lower().strip()
                    if app_lower in file_name_no_ext:
                        return os.path.join(root, file)
                        
    # 2. If no shortcut found, scan Program Files and standard search dirs
    exe_search_dirs = [
        os.path.join(os.environ.get("ProgramFiles", "C:\\Program Files")),
        os.path.join(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)")),
        os.path.join(os.environ.get("LocalAppData", ""), "Programs"),
        os.environ.get("LocalAppData", ""),  # Scan Local AppData (e.g. Discord, WhatsApp)
        os.environ.get("APPDATA", ""),       # Scan Roaming AppData (e.g. Spotify)
        "C:\\Windows\\System32"
    ]
    
    # Avoid scanning extremely heavy directories or restricted Windows Store directories
    excluded_dirs = ["windowsapps", "redist", "uninst", "drivers", "systemvolumeinformation", "temp", "cache"]
    
    # First pass: Exact match of executable name (.exe)
    for base_dir in exe_search_dirs:
        if not base_dir or not os.path.exists(base_dir):
            continue
        for root, dirs, files in os.walk(base_dir):
            depth = root.count(os.sep) - base_dir.count(os.sep)
            if depth > 4:
                dirs.clear()
                continue
            dirs[:] = [d for d in dirs if d.lower() not in excluded_dirs]
            
            for file in files:
                if file.lower().endswith(".exe"):
                    file_name_no_ext = os.path.splitext(file)[0].lower().strip()
                    if app_lower == file_name_no_ext:
                        return os.path.join(root, file)

    # Second pass: Partial match of executable name (.exe)
    for base_dir in exe_search_dirs:
        if not base_dir or not os.path.exists(base_dir):
            continue
        for root, dirs, files in os.walk(base_dir):
            depth = root.count(os.sep) - base_dir.count(os.sep)
            if depth > 4:
                dirs.clear()
                continue
            dirs[:] = [d for d in dirs if d.lower() not in excluded_dirs]
            
            for file in files:
                if file.lower().endswith(".exe"):
                    file_name_no_ext = os.path.splitext(file)[0].lower().strip()
                    if app_lower in file_name_no_ext:
                        return os.path.join(root, file)

    # 3. Last resort: scan User Documents/Downloads for matching files
    try:
        from actions.path_helper import get_desktop_path, get_documents_path, get_downloads_path
        desktop_dir = str(get_desktop_path())
        documents_dir = str(get_documents_path())
        downloads_dir = str(get_downloads_path())
    except Exception:
        desktop_dir = os.path.join(os.path.expanduser("~"), "Desktop")
        documents_dir = os.path.join(os.path.expanduser("~"), "Documents")
        downloads_dir = os.path.join(os.path.expanduser("~"), "Downloads")

    doc_search_dirs = [
        desktop_dir,
        documents_dir,
        downloads_dir
    ]
    doc_extensions = [".docx", ".xlsx", ".pptx", ".pdf", ".txt", ".csv", ".zip", ".png", ".jpg", ".mp3", ".mp4", ".py", ".bat", ".vbs"]
    
    for base_dir in doc_search_dirs:
        if not base_dir or not os.path.exists(base_dir):
            continue
        for root, dirs, files in os.walk(base_dir):
            depth = root.count(os.sep) - base_dir.count(os.sep)
            if depth > 4:
                dirs.clear()
                continue
            for file in files:
                ext = os.path.splitext(file)[1].lower()
                if ext in doc_extensions:
                    file_name_no_ext = os.path.splitext(file)[0].lower().strip()
                    if app_lower == file_name_no_ext or app_lower in file_name_no_ext:
                        return os.path.join(root, file)
                        
    return None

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

        # Standard Mappings
        mappings = {
            "notepad": "notepad.exe",
            "bloc de notas": "notepad.exe",
            "calculator": "calc.exe",
            "calculadora": "calc.exe",
            "chrome": "chrome.exe",
            "google chrome": "chrome.exe",
            "explorer": "explorer.exe",
            "explorador de archivos": "explorer.exe",
            "cmd": "cmd.exe",
            "terminal": "powershell.exe",
            "powershell": "powershell.exe",
            "paint": "mspaint.exe",
            "taskmgr": "taskmgr.exe",
            "administrador de tareas": "taskmgr.exe"
        }

        executable = mappings.get(app_lower, None)

        # Custom protocols / special launchers for common apps
        # (This avoids scanning or missing apps like WhatsApp/Discord/Spotify)
        custom_launchers = {
            "whatsapp": "whatsapp:",
            "spotify": "spotify:",
            "steam": "steam:",
            "discord": os.path.expandvars(r"%LocalAppData%\Discord\Update.exe") + " --processStart Discord.exe",
        }

        if not executable and app_lower in custom_launchers:
            executable = custom_launchers[app_lower]
        
        if not executable:
            executable = find_executable(app_name)

        if not executable:
            executable = app_name

        try:
            os.startfile(executable)
        except Exception:
            # Fallback for executables with spaces or parameters
            cmd_exec = f'"{executable}"' if " " in executable and not executable.startswith('"') else executable
            subprocess.Popen(cmd_exec, shell=True)

        if player:
            player.write_log(f"🚀 Abriendo aplicación: '{app_name}'.")

        # Esperar a que el proceso esté listo (ventana interactuable)
        process_name = os.path.basename(executable or app_name)
        if process_name and not process_name.startswith("http"):
            try:
                from actions.app_launch_wait import wait_for_app
                wait_result = wait_for_app(
                    {"process_name": process_name, "timeout_seconds": 30},
                    player=player,
                )
                if wait_result.get("ready"):
                    return (
                        f"Programa abierto y listo: {wait_result['title']}"
                        f" (esperé {wait_result['waited_seconds']}s)."
                    )
                else:
                    return (
                        "Programa abriendo, tardó más de lo esperado. "
                        "Puede que aún esté cargando."
                    )
            except Exception:
                pass  # Si falla la espera, retornar el mensaje original

        return f"Aplicación '{app_name}' iniciada correctamente (Ruta: {executable})."

    except Exception as e:
        traceback.print_exc()
        return f"Error intentando abrir '{app_name}': {str(e)}"
