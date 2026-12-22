"""gui_prepare — install an app once in a lab VM, in the background, and keep it.

A long install (LibreOffice ~300 MB, Blender) should not run again on every
training attempt. ``start`` launches ``prepare`` on a daemon thread and
returns at once: restore the clean base with internet, install the app unless
it is already there, prove it with the exercise's ``app_check``, power the VM
off and save it as a lab snapshot ``eris_lab_<app>``. The state lives in
memory/gui_prepared.json (preparing / ready / failed). When a job ends it
leaves a notice that ``pending_hint`` puts in ERIS's system prompt until she
reads ``status``, so she learns the app is ready without waiting on it.
gui_train restores the prepared copy instead of reinstalling.

The VM is busy while its job runs: ``busy(vm)`` tells gui_train to wait.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path

_BASE = Path(__file__).resolve().parent.parent
_STATE_PATH = _BASE / "memory" / "gui_prepared.json"
_LOCK = threading.Lock()
_JOBS: dict[tuple[str, str], threading.Thread] = {}
_INSTALL_TIMEOUT = 1200


def prepared_name(app: str) -> str:
    """The lab snapshot that holds ``app`` installed: eris_lab_<slug>."""
    slug = re.sub(r"[^a-z0-9]+", "_", str(app or "").strip().lower()).strip("_")
    return f"eris_lab_{slug or 'app'}"


def bundle_of(exercise: dict) -> str:
    """What one install provides: exercises sharing an installer (Writer and
    Calc come with LibreOffice) share one prepared copy."""
    return str(exercise.get("bundle") or exercise.get("app") or "").strip()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _load() -> dict:
    try:
        data = json.loads(_STATE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _update(vm: str, app: str, **fields) -> dict:
    with _LOCK:
        data = _load()
        entry = dict((data.get(vm) or {}).get(app) or {})
        entry.update(fields)
        data.setdefault(vm, {})[app] = entry
        _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(_STATE_PATH)
        return entry


def _running(vm: str, app: str | None = None) -> bool:
    with _LOCK:
        return any(t.is_alive() for (v, a), t in _JOBS.items()
                   if v == vm and (app is None or a == app))


def busy(vm: str) -> bool:
    """True while a preparation job uses this VM."""
    return _running(vm)


def ready_snapshot(vm: str, app: str) -> str | None:
    """The prepared snapshot name when ``app`` is ready on ``vm``."""
    entry = (_load().get(vm) or {}).get(app) or {}
    return entry.get("snapshot") if entry.get("status") == "ready" else None


def _as_dict(result) -> dict:
    if isinstance(result, dict):
        return result
    try:
        value = json.loads(str(result))
        if isinstance(value, dict):
            return value
    except Exception:
        pass
    import ast
    try:
        value = ast.literal_eval(str(result))
        if isinstance(value, dict):
            return value
    except Exception:
        pass
    return {"ok": False, "exit_code": -1, "stderr": str(result)}


def _default_taker(vm: str, name: str) -> str:
    from actions import vm_lab
    target = vm_lab._target({"vm": vm})
    return vm_lab.snapshot_take(target, name) if target else f"VM desconocida '{vm}'"


def prepare(vm: str, app: str, install: str, app_check: str, *, runner,
            taker=None, player=None) -> dict:
    """Install ``app`` on ``vm`` and save it as eris_lab_<app>. Blocking."""
    taker = taker or _default_taker
    snapshot = prepared_name(app)
    _update(vm, app, status="preparing", started=_now(), snapshot=snapshot, error="", notice=False)

    def fail(msg: str) -> dict:
        _update(vm, app, status="failed", finished=_now(), error=msg, notice=True)
        return {"ok": False, "msg": msg}

    try:
        restored = _as_dict(runner("vm_snapshot_restore", {"vm": vm, "network": "internet"}, player))
        if not restored.get("ok"):
            return fail(f"No pude preparar la VM: {restored.get('msg') or restored.get('stderr') or restored}")

        def installed() -> bool:
            out = _as_dict(runner("vm_exec", {"vm": vm, "cmd": app_check, "timeout": 60}, player))
            return out.get("exit_code") == 0

        if not installed():
            runner("vm_exec", {"vm": vm, "cmd": install, "timeout": _INSTALL_TIMEOUT}, player)
            if not installed():
                return fail(f"La instalación de {app} terminó pero la app no aparece en la VM.")
        err = taker(vm, snapshot)
        if err:
            return fail(err)
    except Exception as e:
        return fail(f"Falló la preparación de {app}: {e}")
    _update(vm, app, status="ready", finished=_now(), error="", notice=True)
    return {"ok": True, "snapshot": snapshot, "msg": f"{app} quedó instalada y guardada en {snapshot}."}


def start(vm: str, app: str, install: str, app_check: str, *, runner,
          taker=None, player=None) -> str:
    """Launch ``prepare`` in the background and answer at once."""
    if _running(vm):
        return (f"La VM {vm} ya se está preparando. Te aviso cuando termine; mientras tanto "
                "podés seguir con otra cosa.")
    thread = threading.Thread(
        target=prepare, args=(vm, app, install, app_check),
        kwargs={"runner": runner, "taker": taker, "player": player},
        name=f"gui-prepare-{vm}-{app}", daemon=True)
    with _LOCK:
        _JOBS[(vm, app)] = thread
    _update(vm, app, status="preparing", started=_now(), snapshot=prepared_name(app),
            error="", notice=False)
    thread.start()
    return (f"Empecé a preparar {app} en la VM {vm} en segundo plano (puede tardar varios "
            "minutos). Seguí con lo tuyo: cuando termine te aviso y los entrenamientos "
            "arrancan con la app ya instalada.")


def status(vm: str | None = None, *, mark_seen: bool = True) -> list[dict]:
    """Every prepared app (optionally for one VM). Marks finished notices seen.
    A 'preparing' entry with no live job (ERIS restarted) shows as interrupted."""
    data = _load()
    rows = []
    for v, apps in sorted(data.items()):
        if vm and v != vm:
            continue
        for app, entry in sorted((apps or {}).items()):
            state = entry.get("status", "")
            if state == "preparing" and not _running(v, app):
                state = "interrupted"
            rows.append({"vm": v, "app": app, "status": state,
                         "snapshot": entry.get("snapshot", ""), "error": entry.get("error", ""),
                         "finished": entry.get("finished", "")})
            if mark_seen and entry.get("notice"):
                _update(v, app, notice=False)
    return rows


def pending_hint() -> str:
    """One prompt line while a finished preparation was not reported yet; never raises."""
    try:
        data = _load()
        done = [(v, a, e.get("status")) for v, apps in data.items()
                for a, e in (apps or {}).items() if e.get("notice")]
    except Exception:
        return ""
    if not done:
        return ""
    parts = [f"{a} en {v}: {'lista' if s == 'ready' else 'falló'}" for v, a, s in done]
    return ("[APPS PREPARADAS EN SEGUNDO PLANO] Terminó la preparación de " + "; ".join(parts)
            + ". Avisale al dueño (herramienta gui_prepare_app, action=status).")
