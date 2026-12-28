"""use_program: ERIS handles any program of the PC and remembers how (odd/tasks/eris-programs.md).

``do`` reaches a goal by the program's own buttons, menus and fields (core.program_pilot),
``learn`` studies it, ``guide``/``list``/``forget`` are about what she knows
(core.program_memory). A program that shows no controls goes to computer_use.
"""
from __future__ import annotations

import os
import threading
import time

from core import program_memory as memory
from core import program_pilot as pilot
from core import program_ui as ui

_LOCK = threading.Lock()
_START_WAIT = 25.0  # a program that was closed gets this long to show its window
_DO = ("do", "hacer", "usar", "run")
_LEARN = ("learn", "aprender", "estudiar", "study")


def _on_windows() -> bool:
    return os.name == "nt"


def _busy_elsewhere() -> bool:
    """He plays, or he is typing or clicking right now: her program stays behind."""
    try:
        from core import game_mode, pc_console
        return bool(game_mode.active()) or pc_console._idle_seconds() < 1.5
    except Exception:
        return False


def _window(program: str, player=None) -> ui.Window:
    """The program's window, opening it when it is closed, in sight of the owner if he is free."""
    hwnd = ui.find_window(program)
    if not hwnd:
        from actions import open_app as apps
        said = str(apps.open_app({"app_name": program}, player=player))
        end = time.monotonic() + _START_WAIT
        hwnd = ui.find_window(program)
        while not hwnd and time.monotonic() < end and not said.startswith("No encontré"):
            time.sleep(0.5)
            hwnd = ui.find_window(program)
        if not hwnd:
            raise ui.ProgramError(said if said.startswith("No encontré") else f"abrí {program} pero no aparece su ventana")
    window = ui.Window(hwnd)
    if not _busy_elsewhere():
        from core import background_input
        if background_input.bring_to_front(hwnd):
            return window
    window.show()
    return window


def _do(program: str, goal: str, player=None) -> str:
    window = _window(program, player)
    done = pilot.work(window, program, goal)
    if done.blind:
        from actions.computer_use import computer_use
        return computer_use({"goal": f"En el programa {program}: {goal}", "target": "pc"}, player=player)
    steps = " → ".join(["…"] * (len(done.steps) > 8) + [memory.step_words(s) for s in done.steps[-8:]])
    said = (done.said or "quedó hecho").rstrip(". ")
    if done.ok:
        return f"Listo en {program}: {said}." + (f" Lo que hice: {steps}." if steps else "")
    return f"No lo logré en {program}: {said}." + (f" Llegué a hacer: {steps}." if steps else " No cambié nada.")


def _learn(program: str, player=None) -> str:
    guide = pilot.study(_window(program, player), program)
    return "Ya lo estudié (sin tocar nada). " + memory.tell(guide)


def use_program(parameters: dict = None, player=None) -> str:
    """Tool entry point; see the declaration for the actions."""
    params = parameters or {}
    program = str(params.get("program") or params.get("app") or "").strip()
    goal = str(params.get("goal") or "").strip()
    action = ui.fold(params.get("action") or ("do" if goal or not program else "guide")).strip()
    if action in ("list", "listar", "lista"):
        known = memory.everything()
        return "Programas que ya sé manejar: " + "; ".join(
            f"{g['name']} ({len(g.get('known', []))} cosas probadas)" for g in known) + "." if known else \
            "Todavía no estudié ningún programa. Puedo manejar cualquiera igual, y me lo voy acordando."
    if not program:
        return "Error: falta 'program' (el nombre del programa)."
    if action in ("guide", "guia", "ver"):
        guide = memory.load(program)
        return memory.tell(guide) if len(guide) > 1 else (
            f"Todavía no sé nada de {program}: lo puedo estudiar ahora (action=learn) o usar directamente (action=do).")
    if action in ("forget", "olvidar"):
        job = str(params.get("task") or "").strip()
        return f"Olvidé {'eso de ' if job else 'lo que sabía de '}{program}." if memory.forget(program, job) else \
            f"No tenía guardado eso de {program}."
    if action not in _DO + _LEARN:
        return f"Error: acción desconocida '{action}'. Acciones: do, learn, guide, list, forget."
    if action in _DO and not goal:
        return "Error: falta 'goal' (qué tiene que quedar hecho en el programa)."
    if not _on_windows():
        return "Error: manejar programas por sus botones solo funciona en Windows por ahora."
    if not _LOCK.acquire(blocking=False):
        return "Error: todavía estoy usando otro programa; termino eso primero."
    try:
        return _learn(program, player) if action in _LEARN else _do(program, goal, player)
    except ui.ProgramError as e:
        return f"No lo logré en {program}: {e}"
    except Exception as e:  # never leave the owner without an answer
        from core.pc_console import PCConsoleError
        why = str(e) if isinstance(e, PCConsoleError) else f"error inesperado ({type(e).__name__}: {e})"
        return f"No lo logré en {program}: {why}"
    finally:
        _LOCK.release()
