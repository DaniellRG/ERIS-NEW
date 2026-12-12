"""
actions/vm_lab.py — Control de la VM de laboratorio VirtualBox para ERIS.
Funciones: snapshot_restore, exec, screenshot, file_exists, process_running, status.

SEGURIDAD: todas las operaciones contra la VM van por VBoxManage guestcontrol.
Ninguna tool de ERIS del host se ejecuta como parte del laboratorio.

CREDENCIALES GUEST (importante):
  Windows 11 bloquea el logon con password vacío (política "Limit local account
  use of blank passwords"), así que guestcontrol NO autentica con "".
  Hay que crear en la VM "WINDOWS 11" un usuario local, ej. desde una consola
  de administrador del guest:
      net user eris eris /add
      net localgroup Administradores eris /add   (o darle permisos de guestcontrol)
  El usuario y el password se leen de ERIS_VM_USER / ERIS_VM_PASS (default eris/eris).
"""
from __future__ import annotations

import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

_VBOXMANAGE = r"C:\Program Files\Oracle\VirtualBox\VBoxManage.exe"
_VM_NAME = "WINDOWS 11"
_SNAPSHOT_NAME = "baseline_limpio"
_VRDE_PORT = 3389
_BASE = Path(__file__).resolve().parent.parent
_SCREENSHOTS_DIR = _BASE / "data" / "training" / "screenshots"


def _guest_credentials() -> tuple[str, str]:
    """Usuario/password del guest, desde env con default eris/eris.

    shortcut: default fijo 'eris'/'eris'; cambiar via ERIS_VM_USER/ERIS_VM_PASS
    o creando ese usuario en la VM (ver docstring del módulo).
    """
    user = os.environ.get("ERIS_VM_USER", "eris") or "eris"
    password = os.environ.get("ERIS_VM_PASS", "eris")
    return user, password


def _vbox(*args, timeout: int = 60) -> subprocess.CompletedProcess:
    """Ejecuta VBoxManage con los args dados."""
    cmd = [_VBOXMANAGE] + list(args)
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _vm_is_off() -> bool:
    """True si la VM está apagada (o abortada)."""
    try:
        r = _vbox("showvminfo", _VM_NAME, "--machinereadable", timeout=15)
        if r.returncode != 0:
            return True
        for line in r.stdout.splitlines():
            if line.startswith("VMState="):
                return line.split("=", 1)[1].strip().strip('"') in ("poweroff", "aborted", "saved")
        return True
    except Exception:
        return True


def _guest_ready(timeout: int = 180) -> bool:
    """Chequeo REAL de guest ready: guestcontrol loguea y ejecuta cmd.

    No usa sleep fijo: reintenta `cmd /c exit 0` hasta que autentique y corra.
    """
    user, password = _guest_credentials()
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = _vbox(
                "guestcontrol", _VM_NAME, "run",
                "--exe", r"C:\Windows\System32\cmd.exe",
                "--username", user, "--password", password,
                "--wait-exit",
                "--",
                "/c", "exit 0",
                timeout=30,
            )
            if r.returncode == 0:
                return True
        except Exception:
            pass
        time.sleep(5)
    return False


# ── 1. vm_snapshot_restore ───────────────────────────────────────────────────

def vm_snapshot_restore(parameters: dict, player=None) -> dict:
    """Restaura la VM al snapshot baseline_limpio y la arranca.

    VBoxManage rechaza restore con la VM encendida, así que primero apaga:
    acpipowerbutton + espera a VMState=poweroff (si no baja, poweroff duro:
    el estado se descarta igual con el restore). Arranca headless y espera
    guest ready con chequeo real (guestcontrol ejecuta cmd), no sleep fijo.
    """
    try:
        # Apagar si está encendida
        if not _vm_is_off():
            r = _vbox("controlvm", _VM_NAME, "acpipowerbutton", timeout=30)
            _wait_off(deadline_s=120)
            if not _vm_is_off():
                # Apagado ACPI no funcionó: poweroff duro (el restore descarta el estado igual)
                r = _vbox("controlvm", _VM_NAME, "poweroff", timeout=60)
                if r.returncode != 0:
                    return {"ok": False, "msg": f"Error al apagar la VM: {r.stderr.strip()}"}
                _wait_off(deadline_s=60)
                if not _vm_is_off():
                    return {"ok": False, "msg": "La VM no se apagó tras poweroff"}

        # Restaurar snapshot
        r = _vbox("snapshot", _VM_NAME, "restore", _SNAPSHOT_NAME, timeout=300)
        if r.returncode != 0:
            return {"ok": False, "msg": f"Error al restaurar: {r.stderr.strip()}"}

        # Arrancar la VM headless
        r2 = _vbox("startvm", _VM_NAME, "--type", "headless", timeout=60)
        if r2.returncode != 0:
            if "already" not in r2.stderr.lower():
                return {"ok": False, "msg": f"Error al arrancar: {r2.stderr.strip()}"}

        # Esperar guest ready con chequeo real
        if not _guest_ready(timeout=240):
            return {
                "ok": False,
                "msg": "La VM arrancó pero el guest no responde a guestcontrol "
                       "(¿existe el usuario? ver ERIS_VM_USER/ERIS_VM_PASS en el docstring de vm_lab.py)",
            }
        return {"ok": True, "msg": "VM restaurada a baseline_limpio, guest listo"}

    except subprocess.TimeoutExpired:
        return {"ok": False, "msg": "Timeout al restaurar/arrancar la VM"}
    except FileNotFoundError:
        return {"ok": False, "msg": f"VBoxManage no encontrado en: {_VBOXMANAGE}"}
    except Exception as e:
        return {"ok": False, "msg": str(e)}


def _wait_off(deadline_s: int = 120) -> bool:
    """Espera (polling) a que la VM llegue a poweroff/saved/aborted."""
    deadline = time.time() + deadline_s
    while time.time() < deadline:
        if _vm_is_off():
            return True
        time.sleep(5)
    return _vm_is_off()


# ── 2. vm_exec ───────────────────────────────────────────────────────────────

def vm_exec(parameters: dict, player=None) -> dict:
    """Ejecuta un comando en la VM vía guestcontrol.

    Nota VBoxManage: --wait-exit/--wait-stdout/--wait-stderr van ANTES del
    separador '--'; después de '--' solo van argumentos del proceso, y si se
    ponen ahí el stdout no se captura (bug corregido acá).
    """
    cmd = parameters.get("cmd", "")
    timeout = int(parameters.get("timeout", 60))

    if not cmd:
        return {"ok": False, "stdout": "", "stderr": "Parámetro 'cmd' requerido", "exit_code": -1}

    user, password = _guest_credentials()
    if not password:
        return {
            "ok": False, "stdout": "", "exit_code": -1,
            "stderr": "ERIS_VM_PASS vacío: Win11 no autentica password en blanco. "
                      "Creá el usuario guest (ver docstring de actions/vm_lab.py).",
        }

    try:
        r = _vbox(
            "guestcontrol", _VM_NAME, "run",
            "--exe", r"C:\Windows\System32\cmd.exe",
            "--username", user,
            "--password", password,
            "--wait-exit",
            "--wait-stdout",
            "--wait-stderr",
            "--",
            "/c", cmd,
            timeout=timeout + 15,
        )
        return {
            "ok": r.returncode == 0,
            "stdout": r.stdout or "",
            "stderr": r.stderr or "",
            "exit_code": r.returncode,
        }

    except subprocess.TimeoutExpired:
        return {"ok": False, "stdout": "", "stderr": f"Timeout tras {timeout + 15}s", "exit_code": -1}
    except FileNotFoundError:
        return {"ok": False, "stdout": "", "stderr": f"VBoxManage no encontrado en: {_VBOXMANAGE}", "exit_code": -1}
    except Exception as e:
        # Sin fallback vboxapi: si guestcontrol falla, el resultado es fail.
        # (El fallback anterior retornaba ok sin datos — riesgo de aprobación falsa.)
        return {"ok": False, "stdout": "", "stderr": f"guestcontrol falló: {e}", "exit_code": -1}


# ── 3. vm_screenshot ─────────────────────────────────────────────────────────

def vm_screenshot(parameters: dict, player=None) -> dict:
    """Toma screenshot de la VM y lo guarda en data/training/screenshots/."""
    _SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = _SCREENSHOTS_DIR / f"screenshot_{timestamp}.png"

    try:
        r = _vbox("controlvm", _VM_NAME, "screenshotpng", str(path), timeout=30)
        ok = r.returncode == 0 and path.exists()
        return {"ok": ok, "path": str(path)}
    except subprocess.TimeoutExpired:
        return {"ok": False, "path": ""}
    except FileNotFoundError:
        return {"ok": False, "path": f"VBoxManage no encontrado: {_VBOXMANAGE}"}
    except Exception as e:
        return {"ok": False, "path": str(e)}


# ── 4. vm_file_exists ────────────────────────────────────────────────────────

def vm_file_exists(parameters: dict, player=None) -> dict:
    """Verifica si un archivo existe en la VM (guestcontrol stat)."""
    path = parameters.get("path", "")
    if not path:
        return {"exists": False, "msg": "Parámetro 'path' requerido"}

    user, password = _guest_credentials()

    try:
        r = _vbox(
            "guestcontrol", _VM_NAME, "stat",
            "--username", user,
            "--password", password,
            path,
            timeout=30,
        )
        # guestcontrol stat sale con 0 si existe, != 0 si no existe
        return {"exists": r.returncode == 0}
    except subprocess.TimeoutExpired:
        return {"exists": False, "msg": "Timeout"}
    except Exception:
        return {"exists": False}


# ── 5. vm_process_running ────────────────────────────────────────────────────

def vm_process_running(parameters: dict, player=None) -> dict:
    """Verifica si un proceso está corriendo en la VM (tasklist vía guestcontrol).

    Chequeo de idioma: un Windows en español dice 'INFO: no hay tareas...'
    y en inglés 'INFO: No tasks are running...' — se bloquean ambos.
    """
    process_name = parameters.get("process_name", "")
    if not process_name:
        return {"running": False, "pid": None}

    user, password = _guest_credentials()

    try:
        r = _vbox(
            "guestcontrol", _VM_NAME, "run",
            "--exe", r"C:\Windows\System32\cmd.exe",
            "--username", user,
            "--password", password,
            "--wait-exit",
            "--wait-stdout",
            "--",
            "/c", f'tasklist /FI "IMAGENAME eq {process_name}" /FO CSV /NH',
            timeout=30,
        )
        stdout = r.stdout or ""
        low = stdout.lower()
        no_tasks_msgs = ("no tasks", "no hay tareas")  # inglés y español
        if process_name.lower() in low and not any(m in low for m in no_tasks_msgs):
            # Parsear primera línea CSV: "nombre","pid",...
            for line in stdout.strip().splitlines():
                parts = line.strip('"').split('","')
                if len(parts) >= 2:
                    try:
                        pid = int(parts[1])
                        return {"running": True, "pid": pid}
                    except ValueError:
                        pass
            return {"running": True, "pid": None}
        return {"running": False, "pid": None}
    except subprocess.TimeoutExpired:
        return {"running": False, "pid": None}
    except Exception:
        return {"running": False, "pid": None}


# ── 6. vm_status ─────────────────────────────────────────────────────────────

def vm_status(parameters: dict, player=None) -> dict:
    """Retorna el estado actual de la VM."""
    try:
        r = _vbox("showvminfo", _VM_NAME, "--machinereadable", timeout=15)
        if r.returncode != 0:
            return {"state": "off", "vrde_port": _VRDE_PORT, "snapshot": _SNAPSHOT_NAME}

        state = "off"
        for line in r.stdout.splitlines():
            if line.startswith("VMState="):
                raw = line.split("=", 1)[1].strip().strip('"')
                if raw == "running":
                    state = "running"
                elif raw == "paused":
                    state = "paused"
                else:
                    state = "off"
                break

        return {"state": state, "vrde_port": _VRDE_PORT, "snapshot": _SNAPSHOT_NAME}

    except subprocess.TimeoutExpired:
        return {"state": "off", "vrde_port": _VRDE_PORT, "snapshot": _SNAPSHOT_NAME}
    except FileNotFoundError:
        return {"state": "off", "vrde_port": _VRDE_PORT, "snapshot": _SNAPSHOT_NAME}
    except Exception:
        return {"state": "off", "vrde_port": _VRDE_PORT, "snapshot": _SNAPSHOT_NAME}
