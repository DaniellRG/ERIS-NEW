"""Start ERIS with Windows, minimized to the tray.

A hidden ``.vbs`` launcher in the user's Startup folder runs
``.venv\\Scripts\\pythonw.exe run.py --minimized`` from the repo folder (same
pattern as core/ollama_autostart.py). The setting is ``start_with_windows`` in
config/api_keys.json (on by default) and the checkbox in Settings.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
_STARTUP_DIR = (
    Path(os.environ.get("APPDATA", ""))
    / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
)
_LAUNCHER_NAME = "eris_autostart.vbs"
MINIMIZED_FLAG = "--minimized"


def _launcher() -> Path:
    return _STARTUP_DIR / _LAUNCHER_NAME


def _python() -> Path:
    return BASE / ".venv" / "Scripts" / "pythonw.exe"


def enable() -> bool:
    if os.name != "nt" and _STARTUP_DIR == Path():
        return False
    try:
        _STARTUP_DIR.mkdir(parents=True, exist_ok=True)
        vbs = (
            'Set WShell = CreateObject("WScript.Shell")\r\n'
            f'WShell.CurrentDirectory = "{BASE}"\r\n'
            f'WShell.Run """{_python()}"" ""{BASE / "run.py"}"" {MINIMIZED_FLAG}", 0, False\r\n'
        )
        _launcher().write_text(vbs, encoding="utf-8")
        return True
    except Exception as e:
        print(f"[ERIS] Autostart: no pude crear el lanzador ({type(e).__name__})")
        return False


def disable() -> bool:
    try:
        _launcher().unlink(missing_ok=True)
        return True
    except Exception as e:
        print(f"[ERIS] Autostart: no pude quitar el lanzador ({type(e).__name__})")
        return False


def is_enabled() -> bool:
    return _launcher().exists()


def apply(enabled: bool) -> bool:
    return enable() if enabled else disable()


def start_minimized(argv: list[str] | None = None) -> bool:
    return MINIMIZED_FLAG in (sys.argv if argv is None else argv)
