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

TIERS = ("facil", "medio", "dificil", "extra")
OSES = ("windows", "kali")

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
        "id": "win-medio-notepad-save",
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
        "id": "kali-medio-mousepad-save",
        "os": "kali", "tier": "medio", "app": "Mousepad",
        "goal": ("Abrí Mousepad, escribí exactamente 'Hola, soy ERIS' y guardá el archivo como "
                 "saludo.txt en la carpeta de inicio (home)."),
        "check": "grep -q 'Hola, soy ERIS' ~/saludo.txt && cat ~/saludo.txt", "expect": "Hola, soy ERIS",
        "setup": "rm -f ~/saludo.txt",
        "max_steps": 16,
    },
]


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
