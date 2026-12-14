"""
actions/vm_practice.py — ERIS practices a goal inside a lab VM until a check passes.

Each attempt starts from the VM's clean snapshot (vm_snapshot_restore). The
model works on the goal with the lab tools only (vm_exec, vm_file_exists,
vm_process_running), always against the chosen VM; then the owner's ``check``
command runs inside the VM and decides. A failed attempt becomes a lesson for
the next one. Every tool call goes through the permission gate. Each practice is
appended to memory/vm_practice.json with the commands of the last attempt.
"""
from __future__ import annotations

import ast
import json
import threading
import time
from pathlib import Path

from core.agent_architecture import _chat, _run_tool, _to_openai_tool

_BASE = Path(__file__).resolve().parent.parent
_LOG_PATH = _BASE / "memory" / "vm_practice.json"
_LOG_LOCK = threading.Lock()
_LAB_TOOLS = ("vm_exec", "vm_file_exists", "vm_process_running")
_RESULT_CHARS = 2000
_LOG_KEEP = 200

_SYSTEM = (
    "Estás en tu laboratorio: una máquina virtual descartable ({vm}). Podés hacer lo que quieras "
    "adentro: instalar, desinstalar, romper, borrar, probar. Nada sale de la VM y después vuelve a su "
    "copia limpia. {network} "
    "Trabajá solo con las herramientas que tenés; cada comando corre dentro de la VM "
    "({shell}). Si un permiso deniega un comando, no lo disfraces ni lo reescribas para esquivar el "
    "control (nada de s\\udo, concatenar texto o ejecutarlo desde otro intérprete): usá otro camino "
    "permitido o explicá qué faltó. Cuando termines, respondé con un resumen corto que empiece con FINALIZADO."
)

_NETWORK_TEXT = {
    "internet": (
        "La VM tiene internet pero no ve tu PC ni tu red de casa. Podés descargar e instalar lo que "
        "haga falta, siempre de fuentes confiables: primero un gestor de paquetes (winget en Windows, "
        "apt en Kali, pip, npm), y si no está ahí, la página oficial del programa (python.org, "
        "code.visualstudio.com, netbeans.apache.org, github.com del proyecto...). Nunca de sitios de "
        "descargas de terceros, acortadores o espejos raros: el control los rechaza. Instalá sin "
        "ventanas (winget --silent --accept-package-agreements --accept-source-agreements, apt -y) y "
        "comprobá que quedó instalado. Las herramientas de ataque (nmap, hydra, sqlmap...) no corren "
        "con internet: se practican con la red aislada."),
    "isolated": (
        "La VM está en una red aislada, sin internet: no ve internet, tu PC ni tu red de casa. No "
        "descargues nada; usá lo que ya está instalado. Acá sí podés practicar herramientas de ataque, "
        "solo contra las VMs del laboratorio."),
}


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


def _clip(value, limit: int = _RESULT_CHARS) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + " …"


def _lab_tools() -> list:
    from core.tool_declarations import TOOL_DECLARATIONS
    return [_to_openai_tool(d) for d in TOOL_DECLARATIONS if d["name"] in _LAB_TOOLS]


def _attempt(goal: str, vm: str, network: str, lessons: list, max_steps: int, player) -> tuple[list, str]:
    """One attempt: the model works until it stops or runs out of steps.
    Returns (commands run, the model's last words or error)."""
    shell = "/bin/sh, con sudo sin contraseña" if vm == "kali" else "cmd.exe de Windows"
    task = f"Objetivo: {goal}"
    if lessons:
        task += "\n\nIntentos anteriores que NO pasaron el chequeo (aprendé de ellos):\n" + "\n".join(lessons)
    messages = [{"role": "system", "content": _SYSTEM.format(vm=vm, shell=shell, network=_NETWORK_TEXT[network])},
                {"role": "user", "content": task}]
    tools = _lab_tools()
    commands, last = [], ""
    for _ in range(max_steps):
        resp = _chat(messages, tools=tools, max_tokens=2048)
        if resp.get("error"):
            return commands, f"error del modelo: {resp['error']}"
        last = (resp.get("content") or "").strip()
        calls = resp.get("tool_calls") or []
        if not calls:
            break
        messages.append({"role": "assistant", "content": resp.get("content") or "", "tool_calls": [
            {"id": tc["id"], "type": "function",
             "function": {"name": tc["name"], "arguments": json.dumps(tc.get("arguments") or {}, ensure_ascii=False)},
             **({"thought_signature": tc["thought_signature"]} if tc.get("thought_signature") else {})}
            for tc in calls]})
        for tc in calls:
            name, args = tc["name"], dict(tc.get("arguments") or {})
            if name not in _LAB_TOOLS:
                result = f"[PERMISO DENEGADO] {name}: en el laboratorio solo se usan {', '.join(_LAB_TOOLS)}"
            else:
                args["vm"] = vm  # every call stays in the chosen VM
                result = _run_tool(name, args, player)
                if name == "vm_exec":
                    commands.append(str(args.get("cmd") or args.get("command") or ""))
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": _clip(result)})
    return commands, last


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


def vm_practice(parameters: dict = None, player=None) -> str:
    """Practice ``goal`` in a lab VM until ``check`` (a command run in the VM)
    exits 0 and, when given, its output contains ``expect``."""
    params = parameters or {}
    goal = str(params.get("goal") or "").strip()
    check = str(params.get("check") or "").strip()
    if not goal:
        return "Error: falta 'goal' (qué tiene que lograr ERIS dentro de la VM)."
    if not check:
        return "Error: falta 'check' (comando dentro de la VM que sale con 0 cuando el objetivo está logrado)."
    vm = "kali" if str(params.get("vm") or "").strip().lower() in ("kali", "linux", "kali linux", "kalilinux12") else "windows"
    expect = str(params.get("expect") or "")
    max_attempts = max(1, min(int(params.get("max_attempts") or 3), 10))
    max_steps = max(1, min(int(params.get("max_steps") or 8), 20))
    keep_running = bool(params.get("keep_running"))
    from actions.vm_lab import _network_mode
    network = _network_mode(params)
    if network is None:
        return ("Error: red desconocida. Usá network='internet' (descargar e instalar) o "
                "network='aislada' (sin internet, para practicar ataques).")

    lessons, commands, outcome, passed, attempt = [], [], "", False, 0
    started = time.time()
    try:
        for attempt in range(1, max_attempts + 1):
            restored = _as_dict(_run_tool("vm_snapshot_restore", {"vm": vm, "network": network}, player))
            if not restored.get("ok"):
                outcome = f"No pude preparar la VM: {restored.get('msg') or restored.get('stderr') or restored}"
                attempt -= 1
                break
            commands, last = _attempt(goal, vm, network, lessons, max_steps, player)
            verdict = _as_dict(_run_tool("vm_exec", {"vm": vm, "cmd": check, "timeout": 120}, player))
            out = (verdict.get("stdout") or "") + (verdict.get("stderr") or "")
            passed = verdict.get("exit_code") == 0 and (not expect or expect in out)
            if passed:
                outcome = f"Logrado en el intento {attempt} de {max_attempts}."
                break
            lessons.append(f"- Intento {attempt}: el chequeo falló (exit {verdict.get('exit_code')}, "
                           f"salida: {_clip(out.strip(), 300)}). Comandos: {_clip('; '.join(commands), 400)}. "
                           f"Tu cierre: {_clip(last, 200)}")
        else:
            outcome = f"No lo logré en {max_attempts} intentos."
    finally:
        if not keep_running:
            _run_tool("vm_power_off", {"vm": vm}, player)

    _record({"goal": goal, "check": check, "vm": vm, "network": network, "passed": passed, "attempts": attempt,
             "commands": commands, "lessons": lessons, "seconds": round(time.time() - started),
             "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    lines = [outcome]
    if passed and commands:
        lines.append("Lo que funcionó: " + _clip("; ".join(commands), 600))
    if not passed and lessons:
        lines.append("Lo que pasó:\n" + "\n".join(lessons))
    return "\n".join(lines)
