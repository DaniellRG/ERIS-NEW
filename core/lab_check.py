"""The objective judge for a lab task.

A task done with the mouse and eyes (computer_use) or with commands is only
"done" when a command run inside the VM proves it: the check exits 0 and, when
given, its output contains an expected text. What ERIS says she did never
counts — only the VM's own answer does. OS-specific checks are the caller's
job (``type f.txt`` on Windows, ``grep -q`` on Kali).
"""
from __future__ import annotations

import ast
import json


def _as_dict(result) -> dict:
    if isinstance(result, dict):
        return result
    text = str(result)
    for parse in (json.loads, ast.literal_eval):
        try:
            value = parse(text)
            if isinstance(value, dict):
                return value
        except Exception:
            continue
    return {"ok": False, "stdout": "", "stderr": text, "exit_code": -1}


def check_task(vm: str, check: str, expect: str = "", *, runner=None, player=None,
               timeout: int = 120, eris_report: str = "") -> dict:
    """Run ``check`` inside ``vm`` and judge the task by its result alone.

    Returns {passed, exit_code, output, feedback}. ``eris_report`` is accepted
    only to make clear it is ignored: the verdict comes from the command.
    """
    if runner is None:
        from core.agent_architecture import _run_tool as runner
    try:
        verdict = _as_dict(runner("vm_exec", {"vm": vm, "cmd": check, "timeout": timeout}, player))
    except Exception as e:  # a broken runner never passes a task
        return {"passed": False, "exit_code": -1, "output": "",
                "feedback": f"No pude correr el chequeo en la VM: {e}"}
    exit_code = verdict.get("exit_code")
    output = (verdict.get("stdout") or "") + (verdict.get("stderr") or "")
    passed = exit_code == 0 and (not expect or expect in output)
    if passed:
        feedback = "Verificado en la VM: el chequeo salió 0" + (
            f" y su salida contiene '{expect}'." if expect else ".")
    elif exit_code != 0:
        feedback = (f"El chequeo en la VM falló (exit {exit_code}). Lo que diga ERIS no cambia "
                    "el hecho: la tarea no quedó hecha de verdad.")
    else:
        feedback = f"El chequeo salió 0 pero su salida no contiene '{expect}': la tarea no quedó completa."
    return {"passed": passed, "exit_code": exit_code, "output": output, "feedback": feedback}
