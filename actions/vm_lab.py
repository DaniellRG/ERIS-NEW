"""
actions/vm_lab.py — ERIS's VirtualBox lab: the owner's VMs as a disposable sandbox.

Tools: vm_snapshot_restore, vm_exec, vm_screenshot, vm_file_exists,
vm_process_running, vm_status, vm_power_off. Every tool takes an optional
``vm`` ("windows" by default, or "kali"; see _VMS).

SAFETY: everything runs inside the VM through VBoxManage guestcontrol. No host
tool runs as part of the lab. Restoring discards only the VM's own state; the
lab snapshot is "eris_lab_limpio" (the owner's earlier state is kept in its own
snapshot, "antes_de_eris_2026-12-14").

GUEST CREDENTIALS: read from config/api_keys.json -> "vm_lab_credentials" ->
{"<VM name>": {"user": ..., "password": ...}}. ERIS_VM_USER / ERIS_VM_PASS, when
set, override them (default user eris). Windows 11 refuses a blank password.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

_VBOXMANAGE = r"C:\Program Files\Oracle\VirtualBox\VBoxManage.exe"
_LAB_SNAPSHOT = "eris_lab_limpio"
_VMS = {
    "windows": {"name": "WINDOWS 11", "os": "windows", "snapshot": _LAB_SNAPSHOT},
    "kali": {"name": "kalilinux12", "os": "linux", "snapshot": _LAB_SNAPSHOT},
}
_VM_ALIASES = {
    "": "windows", "windows": "windows", "win": "windows", "windows 11": "windows", "windows11": "windows",
    "win11": "windows", "kali": "kali", "kali linux": "kali", "kalilinux12": "kali", "linux": "kali",
}
# Kept for older callers: the default VM.
_VM_NAME = _VMS["windows"]["name"]
_SNAPSHOT_NAME = _LAB_SNAPSHOT
_VRDE_PORT = 3389
_OFF_WAIT = 120  # seconds to wait for a clean shutdown before forcing it
_BASE = Path(__file__).resolve().parent.parent
_CONFIG_PATH = _BASE / "config" / "api_keys.json"
_SCREENSHOTS_DIR = _BASE / "data" / "training" / "screenshots"
_WIN_CMD = r"C:\Windows\System32\cmd.exe"


def _target(parameters: dict | None) -> dict | None:
    """The VM the call is about, or None when the name is unknown."""
    key = str((parameters or {}).get("vm") or "").strip().lower()
    alias = _VM_ALIASES.get(key)
    if alias is None:
        alias = next((k for k, v in _VMS.items() if v["name"].lower() == key), None)
    return _VMS.get(alias) if alias else None


def _unknown_vm(parameters: dict) -> str:
    return "VM desconocida '{}'. Laboratorios: {}.".format(
        (parameters or {}).get("vm"), ", ".join(f"{k} ({v['name']})" for k, v in _VMS.items()))


def _guest_credentials(target: dict | None = None) -> tuple[str, str]:
    """Guest user and password: env override, else config, else eris/eris."""
    target = target or _VMS["windows"]
    saved = {}
    try:
        cfg = json.loads(Path(_CONFIG_PATH).read_text(encoding="utf-8"))
        saved = (cfg.get("vm_lab_credentials") or {}).get(target["name"]) or {}
    except Exception:
        saved = {}
    user = os.environ.get("ERIS_VM_USER") or saved.get("user") or "eris"
    if "ERIS_VM_PASS" in os.environ:
        password = os.environ["ERIS_VM_PASS"]
    else:
        password = saved.get("password", "eris")
    return user, password


def _decode(data) -> str:
    """Guest output: UTF-8 (Linux) or the console code page of a Spanish Windows
    (cp850), never an exception."""
    if isinstance(data, str) or data is None:
        return data or ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp850", errors="replace")


def _vbox(*args, timeout: int = 60) -> subprocess.CompletedProcess:
    """Run VBoxManage with a fixed argv (no shell); stdout/stderr as text."""
    r = subprocess.run([_VBOXMANAGE] + list(args), capture_output=True, timeout=timeout)
    return subprocess.CompletedProcess(r.args, r.returncode, _decode(r.stdout), _decode(r.stderr))


def _shell_argv(target: dict, command: str) -> list:
    """--exe and the process arguments that run ``command`` in the guest's shell.
    The arguments after '--' are the process arguments, without argv[0]."""
    if target["os"] == "linux":
        return ["--exe", "/bin/sh", "--", "-c", command]
    return ["--exe", _WIN_CMD, "--", "/c", command]


_GUEST_SCRATCH_WIN = "C:\\Users\\Public"


def _as_guest_batch(target: dict, command: str, user: str, password: str) -> str:
    """VBoxManage escapes inner double quotes as \\" and cmd.exe does not read
    that, so a command with quotes goes to the guest as a .cmd file that deletes
    itself. Returns the command that runs it."""
    import tempfile
    import uuid
    name = f"eris_cmd_{uuid.uuid4().hex[:12]}.cmd"
    body = ("@echo off\r\n" + command.replace("\r\n", "\n").replace("\n", "\r\n") + "\r\n"
)
    host_dir = tempfile.mkdtemp(prefix="eris_vm_")
    host_file = os.path.join(host_dir, name)
    try:
        with open(host_file, "w", encoding="cp850", errors="replace", newline="") as fh:
            fh.write(body)
        r = _vbox("guestcontrol", target["name"], "copyto", "--username", user, "--password", password,
                  # The trailing backslash matters: without it VirtualBox 7.2 treats the
                  # folder as the destination file and refuses ("already exists").
                  f"--target-directory={_GUEST_SCRATCH_WIN}\\", host_file, timeout=60)
        if r.returncode != 0:
            raise RuntimeError(f"no pude copiar el comando a la VM: {(r.stderr or '').strip()[:300]}")
    finally:
        try:
            os.remove(host_file)
            os.rmdir(host_dir)
        except OSError:
            pass
    return f"{_GUEST_SCRATCH_WIN}\\{name}"


def _guest_run(target: dict, command: str, timeout: int = 60, wait_output: bool = True):
    user, password = _guest_credentials(target)
    batch = ""
    if target["os"] == "windows" and '"' in command:
        batch = command = _as_guest_batch(target, command, user, password)
    argv = _shell_argv(target, command)
    sep = argv.index("--")
    # VirtualBox 7 `run` always waits for the process; --wait-exit no longer exists.
    flags = ["--wait-stdout", "--wait-stderr"] if wait_output else []
    try:
        return _vbox("guestcontrol", target["name"], "run", *argv[:sep],
                     "--username", user, "--password", password, *flags, *argv[sep:], timeout=timeout)
    finally:
        if batch:  # removed from outside: the command may have ended the batch early
            try:
                _vbox("guestcontrol", target["name"], "run", "--exe", _WIN_CMD, "--username", user,
                      "--password", password, "--", "/c", f"del {batch}", timeout=30)
            except Exception:
                pass


def _guest_exit_code(returncode: int) -> int:
    """VBoxManage reports a guest exit code N > 0 as 32 + N; give the guest's own."""
    return returncode - 32 if returncode > 32 else returncode


def _vm_state(target: dict) -> str:
    try:
        r = _vbox("showvminfo", target["name"], "--machinereadable", timeout=15)
        if r.returncode != 0:
            return "poweroff"
        for line in (r.stdout or "").splitlines():
            if line.startswith("VMState="):
                return line.split("=", 1)[1].strip().strip('"')
    except Exception:
        pass
    return "poweroff"


def _vm_is_off(target: dict | None = None) -> bool:
    """True when the VM is powered off, aborted or saved."""
    return _vm_state(target or _VMS["windows"]) in ("poweroff", "aborted", "saved", "aborted-saved")


def _wait_off(target: dict | None = None, deadline_s: int = 120) -> bool:
    """Poll every 5 s until the VM is off."""
    target = target or _VMS["windows"]
    for _ in range(max(1, int(deadline_s // 5))):
        if _vm_is_off(target):
            return True
        time.sleep(5)
    return _vm_is_off(target)


def _guest_ready(target: dict | None = None, timeout: int = 180) -> bool:
    """Real readiness check: the guest logs the user in and runs a command."""
    target = target or _VMS["windows"]
    probe = "true" if target["os"] == "linux" else "exit 0"
    for _ in range(max(1, int(timeout // 10))):
        try:
            if _guest_run(target, probe, timeout=30, wait_output=False).returncode == 0:
                return True
        except Exception:
            pass
        time.sleep(5)
    return False


def _shut_down(target: dict) -> str:
    """Power the VM off: ACPI button, then a shutdown from inside (Linux login
    screens ignore the button), then a hard power off. "" when it is off."""
    if _vm_is_off(target):
        return ""
    _vbox("controlvm", target["name"], "acpipowerbutton", timeout=30)
    if _wait_off(target, deadline_s=_OFF_WAIT):
        return ""
    if target["os"] == "linux":
        try:
            _guest_run(target, "sudo -n systemctl poweroff", timeout=30, wait_output=False)
        except Exception:
            pass
        if _wait_off(target, deadline_s=60):
            return ""
    r = _vbox("controlvm", target["name"], "poweroff", timeout=60)
    if _wait_off(target, deadline_s=60):
        return ""
    return "No pude apagar la VM: {}".format((r.stderr or "").strip()[:300])


def _empty_missing_media(target: dict) -> None:
    """Eject install media whose file no longer exists, or the VM cannot start."""
    try:
        r = _vbox("showvminfo", target["name"], "--machinereadable", timeout=15)
    except Exception:
        return
    for line in (r.stdout or "").splitlines():
        if not line.startswith('"') or '"="' not in line:
            continue
        slot, medium = line[1:-1].split('"="', 1)
        parts = slot.rsplit("-", 2)
        if len(parts) != 3 or not medium.lower().endswith((".iso", ".viso")):
            continue
        if os.path.exists(medium.replace("\\\\", "\\")):
            continue
        ctl, port, device = parts
        _vbox("storageattach", target["name"], "--storagectl", ctl, "--port", port, "--device", device,
              "--type", "dvddrive", "--medium", "emptydrive", timeout=30)


# ── Isolation: the lab VMs live on their own internal network ───────────────

LAB_NETWORK = "eris_lab"
_OTHER_NICS = ("nic2", "nic3", "nic4", "nic5", "nic6", "nic7", "nic8")


def _isolate(target: dict) -> str:
    """Put the VM on the internal lab network (no host, no home network, no
    internet) with clipboard and drag-and-drop off. Returns an error or ""."""
    args = ["modifyvm", target["name"], "--nic1", "intnet", "--intnet1", LAB_NETWORK,
            "--cable-connected1", "on", "--clipboard-mode", "disabled", "--drag-and-drop", "disabled"]
    for nic in ("--nic2", "--nic3", "--nic4"):
        args += [nic, "none"]
    r = _vbox(*args, timeout=30)
    if r.returncode != 0:
        return "No pude aislar la red de la VM: {}".format((r.stderr or "").strip()[:300])
    return ""


def lab_isolated(vm: str | None) -> bool:
    """True only when the lab VM can reach nothing but the lab network: first
    adapter on the internal `eris_lab` network, no other adapter, no shared
    folder, clipboard and drag-and-drop off. Any doubt answers False."""
    target = _target({"vm": vm})
    if target is None:
        return False
    try:
        r = _vbox("showvminfo", target["name"], "--machinereadable", timeout=15)
    except Exception:
        return False
    if r.returncode != 0:
        return False
    info = {}
    for line in (r.stdout or "").splitlines():
        key, sep, value = line.partition("=")
        if sep:
            info[key.strip().strip('"')] = value.strip().strip('"')
    if info.get("nic1") != "intnet" or info.get("intnet1") != LAB_NETWORK:
        return False
    if any(info.get(nic, "none") != "none" for nic in _OTHER_NICS):
        return False
    if any(key.startswith("SharedFolder") for key in info):
        return False
    return info.get("clipboard") == "disabled" and info.get("draganddrop") == "disabled"


# ── vm_snapshot_restore ─────────────────────────────────────────────────────

def vm_snapshot_restore(parameters: dict, player=None) -> dict:
    """Restore the lab snapshot, start the VM headless and wait until the guest
    runs a command (not a fixed sleep)."""
    target = _target(parameters)
    if target is None:
        return {"ok": False, "msg": _unknown_vm(parameters)}
    snapshot = target["snapshot"]
    try:
        err = _shut_down(target)
        if err:
            return {"ok": False, "msg": err}
        r = _vbox("snapshot", target["name"], "restore", snapshot, timeout=300)
        if r.returncode != 0:
            return {"ok": False, "msg": f"Error al restaurar: {r.stderr.strip()}"}
        _empty_missing_media(target)
        err = _isolate(target)
        if err:
            return {"ok": False, "msg": err}
        r2 = _vbox("startvm", target["name"], "--type", "headless", timeout=60)
        if r2.returncode != 0 and "already" not in (r2.stderr or "").lower():
            return {"ok": False, "msg": f"Error al arrancar: {r2.stderr.strip()}"}
        if not _guest_ready(target, timeout=240):
            return {"ok": False,
                    "msg": "La VM arrancó pero el guest no responde a guestcontrol "
                           "(revisá usuario y contraseña en vm_lab_credentials de config/api_keys.json)"}
        return {"ok": True, "vm": target["name"], "msg": f"VM {target['name']} restaurada a {snapshot}, guest listo"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "msg": "Timeout al restaurar/arrancar la VM"}
    except FileNotFoundError:
        return {"ok": False, "msg": f"VBoxManage no encontrado en: {_VBOXMANAGE}"}
    except Exception as e:
        return {"ok": False, "msg": str(e)}


# ── vm_exec ─────────────────────────────────────────────────────────────────

def vm_exec(parameters: dict, player=None) -> dict:
    """Run a shell command inside the VM (cmd.exe on Windows, /bin/sh on Linux).

    VBoxManage: --wait-stdout/--wait-stderr go BEFORE '--' (--wait-exit is gone in 7.x); after
    '--' only the process arguments, or stdout is not captured.
    """
    cmd = parameters.get("cmd") or parameters.get("command") or ""
    timeout = int(parameters.get("timeout", 60))
    if not cmd:
        return {"ok": False, "stdout": "", "stderr": "Parámetro 'cmd' requerido", "exit_code": -1}
    target = _target(parameters)
    if target is None:
        return {"ok": False, "stdout": "", "stderr": _unknown_vm(parameters), "exit_code": -1}
    _user, password = _guest_credentials(target)
    if not password:
        return {"ok": False, "stdout": "", "exit_code": -1,
                "stderr": "Password del guest vacío: Windows 11 no autentica en blanco. "
                          "Guardala en vm_lab_credentials de config/api_keys.json."}
    try:
        r = _guest_run(target, cmd, timeout=timeout + 15)
        return {"ok": r.returncode == 0, "stdout": r.stdout or "", "stderr": r.stderr or "",
                "exit_code": _guest_exit_code(r.returncode)}
    except subprocess.TimeoutExpired:
        return {"ok": False, "stdout": "", "stderr": f"Timeout tras {timeout + 15}s", "exit_code": -1}
    except FileNotFoundError:
        return {"ok": False, "stdout": "", "stderr": f"VBoxManage no encontrado en: {_VBOXMANAGE}", "exit_code": -1}
    except Exception as e:
        # No fallback: a failed guestcontrol is a failed run (never a false success).
        return {"ok": False, "stdout": "", "stderr": f"guestcontrol falló: {e}", "exit_code": -1}


# ── vm_screenshot ───────────────────────────────────────────────────────────

def vm_screenshot(parameters: dict, player=None) -> dict:
    """Screenshot of the VM saved under data/training/screenshots/."""
    target = _target(parameters)
    if target is None:
        return {"ok": False, "path": "", "msg": _unknown_vm(parameters)}
    _SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = _SCREENSHOTS_DIR / f"screenshot_{timestamp}.png"
    try:
        r = _vbox("controlvm", target["name"], "screenshotpng", str(path), timeout=30)
        return {"ok": r.returncode == 0 and path.exists(), "path": str(path)}
    except subprocess.TimeoutExpired:
        return {"ok": False, "path": ""}
    except FileNotFoundError:
        return {"ok": False, "path": f"VBoxManage no encontrado: {_VBOXMANAGE}"}
    except Exception as e:
        return {"ok": False, "path": str(e)}


# ── vm_file_exists ──────────────────────────────────────────────────────────

def vm_file_exists(parameters: dict, player=None) -> dict:
    """Whether a file or folder exists in the VM (guestcontrol stat)."""
    path = parameters.get("path", "")
    if not path:
        return {"exists": False, "msg": "Parámetro 'path' requerido"}
    target = _target(parameters)
    if target is None:
        return {"exists": False, "msg": _unknown_vm(parameters)}
    user, password = _guest_credentials(target)
    try:
        r = _vbox("guestcontrol", target["name"], "stat", "--username", user, "--password", password,
                  path, timeout=30)
        return {"exists": r.returncode == 0}  # stat exits 0 only when it exists
    except subprocess.TimeoutExpired:
        return {"exists": False, "msg": "Timeout"}
    except Exception:
        return {"exists": False}


# ── vm_process_running ──────────────────────────────────────────────────────

def vm_process_running(parameters: dict, player=None) -> dict:
    """Whether a process runs in the VM (tasklist on Windows, pgrep on Linux).

    A Spanish Windows says 'INFO: no hay tareas...' and an English one
    'INFO: No tasks are running...': both mean not running.
    """
    process_name = parameters.get("process_name", "")
    if not process_name:
        return {"running": False, "pid": None}
    target = _target(parameters)
    if target is None:
        return {"running": False, "pid": None, "msg": _unknown_vm(parameters)}
    try:
        if target["os"] == "linux":
            safe = "".join(c for c in process_name if c.isalnum() or c in "._-")
            r = _guest_run(target, f"pgrep -x {safe}", timeout=30)
            pids = [int(p) for p in (r.stdout or "").split() if p.isdigit()]
            return {"running": bool(pids), "pid": pids[0] if pids else None}
        r = _guest_run(target, f'tasklist /FI "IMAGENAME eq {process_name}" /FO CSV /NH', timeout=30)
        stdout = r.stdout or ""
        low = stdout.lower()
        if process_name.lower() in low and not any(m in low for m in ("no tasks", "no hay tareas")):
            for line in stdout.strip().splitlines():
                parts = line.strip('"').split('","')
                if len(parts) >= 2:
                    try:
                        return {"running": True, "pid": int(parts[1])}
                    except ValueError:
                        pass
            return {"running": True, "pid": None}
        return {"running": False, "pid": None}
    except Exception:
        return {"running": False, "pid": None}


# ── vm_status ───────────────────────────────────────────────────────────────

def vm_status(parameters: dict, player=None) -> dict:
    """The VM's state: running, paused or off, with its lab snapshot."""
    target = _target(parameters)
    if target is None:
        return {"state": "unknown", "msg": _unknown_vm(parameters)}
    raw = _vm_state(target)
    state = raw if raw in ("running", "paused") else "off"
    return {"vm": target["name"], "state": state, "vrde_port": _VRDE_PORT, "snapshot": target["snapshot"]}


# ── vm_power_off ────────────────────────────────────────────────────────────

def vm_power_off(parameters: dict, player=None) -> dict:
    """Turn the VM off (frees its memory). Its disk keeps whatever was done in it
    until the next restore."""
    target = _target(parameters)
    if target is None:
        return {"ok": False, "msg": _unknown_vm(parameters)}
    try:
        err = _shut_down(target)
    except FileNotFoundError:
        return {"ok": False, "msg": f"VBoxManage no encontrado en: {_VBOXMANAGE}"}
    except Exception as e:
        return {"ok": False, "msg": str(e)}
    if err:
        return {"ok": False, "msg": err}
    return {"ok": True, "vm": target["name"], "msg": f"VM {target['name']} apagada"}
