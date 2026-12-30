"""computer_use: ERIS uses the owner's PC like a person (see -> act -> verify).

Each step: screenshot, one vision request for the next action, perform it with the
mouse and keyboard (core.pc_console, which waits while the owner uses the PC and goes
on after), wait for the screen to settle, check the expected effect and feed the
result into the next step. Runs are recorded in memory/computer_use.json.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from core import background_input
from core import screen_grounding as sg
from core import pc_console as pc

_BASE = Path(__file__).resolve().parent.parent
_LOG_PATH = _BASE / "memory" / "computer_use.json"
_LOG_LOCK = threading.Lock()
_LOG_KEEP = 200
_DEFAULT_STEPS, _MAX_STEPS = 25, 40
_FALSE_DONE = 3  # times she may say "done" with the screen saying otherwise
_SETTLE_SECONDS = 1.0
_RECHECK_SECONDS = 2.5  # apps and pages can take a moment to show up
_CLICKS = {"click": ("left", False), "double_click": ("left", True), "right_click": ("right", False)}
_REFINED = ("click", "double_click", "right_click", "drag")


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _on_windows() -> bool:
    return os.name == "nt"


def _record(entry: dict) -> None:
    with _LOG_LOCK:
        try:
            data = json.loads(_LOG_PATH.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                data = []
        except Exception:
            data = []
        data.append(entry)
        _LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _LOG_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data[-_LOG_KEEP:], ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(_LOG_PATH)


def _perform(act: dict) -> None:
    kind, point = act["action"], act["point"]
    if kind in _CLICKS:
        button, double = _CLICKS[kind]
        pc.click(*point, button=button, double=double)
    elif kind == "move":
        pc.move(*point)
    elif kind == "drag":
        pc.drag(*point, *act["point2"])
    elif kind == "stroke":
        pc.stroke(act["path"])
    elif kind == "scroll":
        pc.scroll(*point, act["scroll"])
    elif kind == "type":
        pc.type_text(act["text"])
    elif kind == "key":
        pc.press(act["keys"])
    # "wait" does nothing but let the screen change


def _refine(act: dict, goal: str, png: bytes, w: int, h: int) -> None:
    hint = act["thought"] or goal
    for key in ("point", "point2"):
        if act.get(key):
            try:
                act[key] = sg.refine_point(hint, png, w, h, act[key])
            except sg.GroundingError:
                pass  # keep the first look


def _check(act: dict, before: bytes) -> tuple[bool, str, bytes]:
    """Screenshot after the action and whether the expected effect shows."""
    _sleep(_SETTLE_SECONDS)
    after = pc.screenshot()[0]
    if not act["expect"]:
        return True, "", after
    try:
        ok, why = sg.verify(act["expect"], before, after)
        if not ok:  # look once more: the effect may still be loading
            _sleep(_RECHECK_SECONDS)
            after = pc.screenshot()[0]
            ok, why = sg.verify(act["expect"], before, after)
    except sg.GroundingError as e:
        return False, f"no pude verificar: {e}", after
    return ok, why, after


def _step_entry(act: dict, ok: bool, why: str) -> dict:
    return {"action": act["action"], "point": act["point"], "text": act["text"][:80], "keys": act.get("keys") or "",
            "ok": ok, "why": why[:200]}


def _with_alert(history: list, failures: list) -> list:
    """After two or more failed steps, tell the model plainly to change strategy."""
    if len(failures) < 2:
        return history
    alert = (f"ALERTA: ya fallaron {len(failures)} pasos ({'; '.join(failures[-4:])}). "
             "No repitas esos caminos: probá otra estrategia (otro nombre, ícono visible, Win+R, teclado).")
    return history + [alert]


def _history_line(n: int, act: dict, ok: bool, why: str) -> str:
    what = act["text"] or act["keys"] or (str(act["point"]) if act["point"] else "")
    return (f"Paso {n}: {act['action']} {what}".strip() + f" -> esperado: {act['expect'] or 'n/a'}; "
            + ("verificado" if ok else "NO se verificó") + (f" ({why})" if why else ""))


def _run(goal: str, max_steps: int, refine: bool) -> tuple[list, str]:
    steps, history, failures, false_done = [], [], [], 0
    left, window = max_steps, 0
    while left > 0:
        left -= 1
        png, w, h = pc.screenshot()
        try:
            act = sg.next_action(goal, png, w, h, _with_alert(history, failures))
        except sg.GroundingError as e:
            return steps, f"No lo logré: no pude decidir el siguiente paso ({e})."
        if act["action"] == "fail":
            return steps, f"No lo logré: {act['thought'] or 'sin motivo'}"
        if act["action"] == "done":
            done, why = _goal_reached(goal, png, history)
            if done:
                n = len(steps)
                reason = act["thought"] or "objetivo cumplido"
                return steps, f"Listo en {n} {'paso' if n == 1 else 'pasos'}: {reason}{why}"
            false_done += 1
            if done is None or false_done >= _FALSE_DONE:
                return steps, f"No lo logré: {why}"
            history.append(f"Dijiste que ya estaba, pero mirando la pantalla NO está cumplido: {why}. "
                           "Seguí hasta que se vea.")
            continue
        if refine and act["action"] in _REFINED:
            _refine(act, goal, png, w, h)
        try:
            _perform(act)
            ok, why, _ = _check(act, png)
        except pc.OwnerMoved as e:  # he needs the mouse: wait for him, look again and go on
            try:
                pc.wait_until_free()
            except pc.PCConsoleError as stop:
                steps.append(_step_entry(act, False, str(stop)))
                return steps, f"No lo logré: {stop}"
            left += 1  # his interruption never spends one of her steps
            if window and background_input.foreground_hwnd() != window:
                background_input.bring_to_front(window)  # what she was working on, if it is still there
            history.append(_paused_line(act, e.typed))
            continue
        except pc.PCConsoleError as e:
            steps.append(_step_entry(act, False, str(e)))
            return steps, f"No lo logré: {e}"
        window = background_input.foreground_hwnd()
        steps.append(_step_entry(act, ok, why))
        history.append(_history_line(len(steps), act, ok, why))
        if not ok:
            what = act["text"] or act["keys"] or act["action"]
            failures.append(f"{act['action']} {what}: {why}"[:160])
    return steps, f"No lo logré: se acabó el presupuesto de {max_steps} pasos."


def _paused_line(act: dict, typed: int) -> str:
    what = act["text"] or act["keys"] or act["action"]
    line = (f"El dueño usó la PC cuando ibas a hacer {act['action']} «{what}»: mirá de nuevo cómo quedó la "
            "pantalla, volvé a tu ventana si la movió, la tapó o la minimizó, y seguí por donde ibas sin "
            "repetir lo que ya está hecho.")
    if act["action"] == "type" and typed:
        line += f" De ese texto ya escribiste «{act['text'][:typed]}»; falta solo «{act['text'][typed:]}»."
    return line


def _goal_reached(goal: str, png: bytes, history: list) -> tuple[bool | None, str]:
    """(True, note) finished, (False, what is missing), (None, why) nobody could look."""
    try:
        ok, why = sg.achieved(goal, png, history)
    except sg.GroundingError as e:
        return None, f"hice los pasos pero no pude comprobar el resultado en la pantalla ({e})"
    if ok is None:
        return True, f" (esto no se ve en la pantalla, comprobalo con otra herramienta: {why})"
    return ok, "" if ok else (why or "no se ve cumplido")


def _bounded_steps(value) -> int:
    try:
        return max(1, min(int(value or _DEFAULT_STEPS), _MAX_STEPS))
    except (TypeError, ValueError):
        return _DEFAULT_STEPS


def computer_use(parameters: dict = None, player=None) -> str:
    """Pursue ``goal`` on the owner's PC by looking at the screen and using the mouse and keyboard."""
    params = parameters or {}
    goal = str(params.get("goal") or "").strip()
    if not goal:
        return "Error: falta 'goal' (qué tiene que lograr ERIS en la pantalla)."
    if not _on_windows():
        return "Error: manejar tu PC con el mouse solo funciona en Windows por ahora."
    pc.begin()
    refine = params.get("refine")
    refine = True if refine is None else str(refine).lower() not in ("false", "0", "no")
    started = time.time()
    try:
        steps, outcome = _run(goal, _bounded_steps(params.get("max_steps")), refine)
    except pc.PCConsoleError as e:
        steps, outcome = [], f"No lo logré: {e}"
    except Exception as e:  # never lose the record of a run that broke
        steps, outcome = [], f"No lo logré: error inesperado ({type(e).__name__}: {e})"
    _record({"goal": goal, "steps": steps, "outcome": outcome, "seconds": round(time.time() - started),
             "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    return outcome
