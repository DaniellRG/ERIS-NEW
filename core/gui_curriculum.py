"""Graded curriculum of GUI tasks ERIS learns to do with the mouse and eyes.

Each exercise is a visual goal (for computer_use) plus an objective check that
runs inside the VM (for core.lab_check): a task is done only when the check
proves it, never because the vision model said so. Tiers go facil -> medio ->
dificil -> extra. Only apps already in the clean snapshots are used here;
LibreOffice/Blender exercises arrive with their install steps (Capas 5-6).

Exercise fields:
  id        unique slug
  os        "windows" | "kali"
  tier      "facil" | "medio" | "dificil" | "extra"
  app       app it exercises (its first word must appear in the goal)
  goal      the instruction computer_use pursues
  check     a command run in the VM; exit 0 means progress
  expect    optional text the check's output must contain
  setup     optional command run after restore and before the task (precondition)
  max_steps step budget for computer_use
"""
from __future__ import annotations

import re

TIERS = ("facil", "medio", "dificil", "extra")
OSES = ("windows", "kali")

# Install commands reused by several exercises.
_WIN_LIBRE_INSTALL = ("winget install --id TheDocumentFoundation.LibreOffice -e --silent "
                      "--accept-package-agreements --accept-source-agreements")
_WIN_LIBRE_CHECK = r'if exist "C:\Program Files\LibreOffice\program\soffice.exe" (exit 0) else (exit 1)'
_KALI_LIBRE_INSTALL = "sudo apt-get update && sudo apt-get install -y libreoffice-writer libreoffice-calc"
_KALI_LIBRE_CHECK = "command -v libreoffice"

EXERCISES: list[dict] = [
    # ── Windows, fácil: open an app (verified by it running) ──
    {
        "id": "win-facil-calc",
        "os": "windows", "tier": "facil", "app": "Calculadora",
        "goal": "Abrí la Calculadora de Windows desde el menú Inicio o con Win+R (calc).",
        "check": "tasklist | findstr /i Calculator", "expect": "", "setup": "",
        "max_steps": 10,
    },
    {
        "id": "win-facil-paint",
        "os": "windows", "tier": "facil", "app": "Paint",
        "goal": "Abrí Paint de Windows desde el menú Inicio o con Win+R (mspaint).",
        "check": "tasklist | findstr /i mspaint", "expect": "", "setup": "",
        "max_steps": 10,
    },
    # ── Windows, medio: type and save, verified by file content ──
    {
        "id": "win-medio-notepad-save", "file": "saludo.txt",
        "os": "windows", "tier": "medio", "app": "Notepad",
        "goal": ("Abrí Notepad (el Bloc de notas), escribí exactamente 'Hola, soy ERIS' y guardá el "
                 "archivo como saludo.txt en el Escritorio."),
        "check": r'type "%USERPROFILE%\Desktop\saludo.txt"', "expect": "Hola, soy ERIS",
        "setup": r'del /q "%USERPROFILE%\Desktop\saludo.txt" 2>nul & exit /b 0',
        "max_steps": 16,
    },
    # ── Kali, fácil: open an app ──
    {
        "id": "kali-facil-mousepad",
        "os": "kali", "tier": "facil", "app": "Mousepad",
        "goal": "Abrí Mousepad desde el menú de aplicaciones.",
        "check": "pgrep -x mousepad", "expect": "", "setup": "",
        "max_steps": 10,
    },
    {
        "id": "kali-facil-firefox",
        "os": "kali", "tier": "facil", "app": "Firefox",
        "goal": "Abrí Firefox desde el menú o la barra de tareas.",
        "check": "pgrep -x firefox-esr || pgrep -x firefox", "expect": "", "setup": "",
        "max_steps": 10,
    },
    # ── Kali, medio: type and save, verified by file content ──
    {
        "id": "kali-medio-mousepad-save", "file": "saludo.txt",
        "os": "kali", "tier": "medio", "app": "Mousepad",
        "goal": ("Abrí Mousepad, escribí exactamente 'Hola, soy ERIS' y guardá el archivo como "
                 "saludo.txt en la carpeta de inicio (home)."),
        "check": "grep -q 'Hola, soy ERIS' ~/saludo.txt && cat ~/saludo.txt", "expect": "Hola, soy ERIS",
        "setup": "rm -f ~/saludo.txt",
        "max_steps": 16,
    },
    # ── Windows, difícil: install LibreOffice, write and save, verified by content ──
    {
        "id": "win-dificil-libre-writer", "file": "informe.txt",
        "os": "windows", "tier": "dificil", "app": "LibreOffice Writer",
        "goal": ("Abrí LibreOffice Writer, escribí exactamente 'Informe de ERIS' y guardá el documento "
                 "como informe.txt (formato Texto) en el Escritorio."),
        "bundle": "LibreOffice", "install": _WIN_LIBRE_INSTALL, "app_check": _WIN_LIBRE_CHECK,
        "check": r'type "%USERPROFILE%\Desktop\informe.txt"', "expect": "Informe de ERIS",
        "setup": r'del /q "%USERPROFILE%\Desktop\informe.txt" 2>nul & exit /b 0',
        "max_steps": 26,
    },
    {
        "id": "win-dificil-libre-calc", "file": "datos.csv",
        "os": "windows", "tier": "dificil", "app": "LibreOffice Calc",
        "goal": ("Abrí LibreOffice Calc, poné 10 en la celda A1, 20 en A2, y en A3 la suma con la fórmula "
                 "=A1+A2; guardá como datos.csv (formato CSV) en el Escritorio."),
        "bundle": "LibreOffice", "install": _WIN_LIBRE_INSTALL, "app_check": _WIN_LIBRE_CHECK,
        "check": r'type "%USERPROFILE%\Desktop\datos.csv"', "expect": "30",
        "setup": r'del /q "%USERPROFILE%\Desktop\datos.csv" 2>nul & exit /b 0',
        "max_steps": 28,
    },
    # ── Kali, difícil: install LibreOffice, write and save, verified by content ──
    {
        "id": "kali-dificil-libre-writer", "file": "informe.txt",
        "os": "kali", "tier": "dificil", "app": "LibreOffice Writer",
        "goal": ("Abrí LibreOffice Writer, escribí exactamente 'Informe de ERIS' y guardá el documento "
                 "como informe.txt (formato Texto) en la carpeta de inicio (home)."),
        "bundle": "LibreOffice", "install": _KALI_LIBRE_INSTALL, "app_check": _KALI_LIBRE_CHECK,
        "check": "grep -q 'Informe de ERIS' ~/informe.txt && cat ~/informe.txt", "expect": "Informe de ERIS",
        "setup": "rm -f ~/informe.txt",
        "max_steps": 26,
    },
    {
        "id": "kali-dificil-libre-calc", "file": "datos.csv",
        "os": "kali", "tier": "dificil", "app": "LibreOffice Calc",
        "goal": ("Abrí LibreOffice Calc, poné 10 en A1, 20 en A2, y en A3 la suma con la fórmula =A1+A2; "
                 "guardá como datos.csv (formato CSV) en la carpeta de inicio (home)."),
        "bundle": "LibreOffice", "install": _KALI_LIBRE_INSTALL, "app_check": _KALI_LIBRE_CHECK,
        "check": "grep -q 30 ~/datos.csv && cat ~/datos.csv", "expect": "30",
        "setup": "rm -f ~/datos.csv",
        "max_steps": 28,
    },
    # ── extra: Blender, the hardest — install, drive a complex app, save a real .blend ──
    {
        "id": "win-extra-blender", "file": "escena.blend",
        "os": "windows", "tier": "extra", "app": "Blender",
        "goal": ("Abrí Blender. Borrá el cubo que aparece por defecto (seleccionalo y apretá Suprimir/X) "
                 "y guardá el archivo como escena.blend en el Escritorio con File > Save As."),
        "bundle": "Blender", "install": ("winget install --id BlenderFoundation.Blender -e --silent "
                    "--accept-package-agreements --accept-source-agreements"),
        "app_check": r'where /r "C:\Program Files\Blender Foundation" blender.exe >nul 2>&1 && exit 0 || exit 1',
        "check": r'findstr /m /b /c:BLENDER "%USERPROFILE%\Desktop\escena.blend" >nul 2>&1 && exit 0 || exit 1',
        "expect": "",
        "setup": r'del /q "%USERPROFILE%\Desktop\escena.blend" 2>nul & exit /b 0',
        "max_steps": 34,
    },
    {
        "id": "kali-extra-blender", "file": "escena.blend",
        "os": "kali", "tier": "extra", "app": "Blender",
        "goal": ("Abrí Blender. Borrá el cubo que aparece por defecto (seleccionalo y apretá X o Suprimir) "
                 "y guardá el archivo como escena.blend en la carpeta de inicio (home) con File > Save As."),
        "bundle": "Blender", "install": "sudo apt-get update && sudo apt-get install -y blender",
        "app_check": "command -v blender",
        "check": "head -c7 ~/escena.blend | grep -q BLENDER", "expect": "",
        "setup": "rm -f ~/escena.blend",
        "max_steps": 34,
    },
]


_SAFE_FILE = re.compile(r"^[A-Za-z0-9._-]+$")


def target_path(exercise: dict) -> str | None:
    """Where the exercise's file must end up (the folder its check reads):
    the Desktop on Windows, the home folder on Kali."""
    name = str(exercise.get("file") or "")
    if not _SAFE_FILE.match(name):
        return None
    if exercise.get("os") == "windows":
        return f"%USERPROFILE%\\Desktop\\{name}"
    return f"$HOME/{name}"


def locate_command(exercise: dict) -> str | None:
    """A command that prints ``TARGET=<expanded target path>`` and then lists
    where the exercise's file ended up in the user's folders, so a failed save
    can teach the folder and the exact path to type. None when the exercise
    saves no file (or its name is not a plain file name)."""
    target = target_path(exercise)
    if target is None:
        return None
    name = exercise["file"]
    if exercise.get("os") == "windows":
        return f'echo TARGET={target} & dir /s /b "%USERPROFILE%\\{name}" 2>nul'
    return f"echo \"TARGET={target}\"; find ~ -name '{name}' -not -path '*/.cache/*' 2>/dev/null | head -5"


def exercises(os: str | None = None, tier: str | None = None) -> list[dict]:
    """Exercises filtered by OS and/or tier. Unknown values raise ValueError."""
    if os is not None and os not in OSES:
        raise ValueError(f"OS desconocido: {os!r} (usá {', '.join(OSES)})")
    if tier is not None and tier not in TIERS:
        raise ValueError(f"Nivel desconocido: {tier!r} (usá {', '.join(TIERS)})")
    return [e for e in EXERCISES
            if (os is None or e["os"] == os) and (tier is None or e["tier"] == tier)]


def get(exercise_id: str) -> dict | None:
    return next((e for e in EXERCISES if e["id"] == exercise_id), None)
